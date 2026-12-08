// Verify the workspace root's round commits and the forced plan and phase transition commits.
import { execFileSync } from "node:child_process"
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs"
import path from "node:path"

import { checker, gitIn, waitFor } from "../../test-support/harness.mjs"
import plugin, { commitRoot } from "../index.js"
import { harness, workspace } from "./fixtures.mjs"

const { check, report } = checker()

// Check that the workspace root's changes are committed, and an unchanged root makes no commit.
const commitDir = workspace()
execFileSync("git", ["-C", commitDir, "config", "user.email", "test@example.com"])
execFileSync("git", ["-C", commitDir, "config", "user.name", "Test"])
check("commits a changed root", await commitRoot(commitDir, "Record a round of test"))
const subject = execFileSync("git", ["-C", commitDir, "log", "-1", "--format=%s"], { encoding: "utf8" }).trim()
check("names the round in the commit", subject === "Record a round of test")
check("makes no commit when nothing changed", !(await commitRoot(commitDir, "Record a round of test")))

// A plan or phase transition forces a commit at the round that crosses it, regardless of the
// batch count, and the Git HEAD comparison keeps the trigger across a restart.
const transitionRoot = workspace({
  "AGENT-INSTRUCTIONS/LOCAL/workspace.json": JSON.stringify({
    integration: "main",
    docs_root: "docs",
    docs_private: "docs/private",
    commit_every_rounds: 4,
    resources: [],
    lock_reminder_minutes: 60,
    lock_reminder_short_minutes: 15,
    approval_gate: { words: ["go", "start"], scratch: "/tmp/scratch", shell: [] },
  }),
})
const tg = gitIn(transitionRoot)
tg("config", "user.email", "test@example.com")
tg("config", "user.name", "Test")
tg("add", "AGENT-INSTRUCTIONS")
tg("commit", "-qm", "seed")
const newest = () => tg("log", "-1", "--format=%s")
const appendScope = () =>
  writeFileSync(
    path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/scope.md"),
    readFileSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/scope.md"), "utf8") + "one more line\n",
  )
const transitions = harness(transitionRoot)
const stopTransitions = await plugin.setup(transitions.ctx)
const transitionRound = async (h = transitions) => {
  h.emit({ type: "session.execution.succeeded", data: { sessionID: "transition" } })
  await new Promise((resolve) => setTimeout(resolve, 100))
}
const forcedRound = async (label, h = transitions) => {
  const before = newest()
  await transitionRound(h)
  await waitFor(() => newest() !== before, label, 3000)
}
for (let index = 0; index < 3; index += 1) {
  appendScope()
  await transitionRound()
}
check("unrelated rounds wait for the commit batch", newest() === "seed")
appendScope()
await transitionRound()
await waitFor(() => newest() !== "seed", "the batched commit", 3000)
check("the batch commits after its configured rounds", newest().startsWith("Record 4 rounds"))
mkdirSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/newplan"), { recursive: true })
writeFileSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/newplan/full-plan.md"), "# newplan\n")
await forcedRound("the plan creation commit")
check("a plan folder added commits at once", newest().includes("plan creation"), newest())
mkdirSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases"), { recursive: true })
writeFileSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases/P1-one.md"), "## Phase P1\n")
await forcedRound("the phase creation commit")
check("a phase file added commits at once", newest().includes("phase creation"), newest())
mkdirSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases/done"), { recursive: true })
renameSync(
  path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases/P1-one.md"),
  path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases/done/P1-one.md"),
)
await forcedRound("the phase compaction commit")
check("a phase file moved to done commits at once", newest().includes("phase compaction"), newest())
mkdirSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/archive"), { recursive: true })
renameSync(
  path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/newplan"),
  path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/archive/newplan"),
)
await forcedRound("the plan closure commit")
check("a plan folder archived commits at once", newest().includes("plan closure"), newest())
writeFileSync(path.join(transitionRoot, "AGENT-INSTRUCTIONS/PLANS/demo/phases/P2-two.md"), "## Phase P2\n")
stopTransitions()
delete globalThis[Symbol.for("opencode.workflow.state")]
const restarted = harness(transitionRoot)
const stopRestarted = await plugin.setup(restarted.ctx)
await transitionRound(restarted)
check("a phase transition after a restart still commits", newest().includes("phase creation"), newest())
stopRestarted()

report()
