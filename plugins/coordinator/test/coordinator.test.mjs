// Verify the coordinator plugin against a real workspace layout and a mock OpenCode context.
import { execFileSync } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, symlinkSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

import { checker, eventStream, gitIn, mockContext, rpcCapture, sessionCapture, waitFor } from "../../test-support/harness.mjs"
import { registerBrowserCloser, registerRunCloser } from "../../shared/browser-close.js"
import plugin from "../index.js"
import { holdsFile, readHolds } from "../holds.js"
import { readInbox } from "../inbox.js"
import { readLocks, readYields, releaseLock, takeLock, workspaceStore } from "../locks.js"
import { LockReminders } from "../reminders.js"
import { Coordinator } from "../rpc.js"
import { readLinks } from "../state.js"
import { storyPairs, userTestJobs } from "../user-test.js"

const { check, report } = checker()

// A loopback server answers every request, so the browser user tests in this suite reach a
// live base URL on a free port.
const liveServer = createServer((request, response) => {
  response.writeHead(200, { "content-type": "text/plain" })
  response.end("ok")
})
await new Promise((resolve) => liveServer.listen(0, "127.0.0.1", resolve))
liveServer.unref()
const liveBaseUrl = `http://127.0.0.1:${liveServer.address().port}`

// A workspace root with three plans, its settings and one worktree per branch.
const root = mkdtempSync(path.join(tmpdir(), "coord-"))
const write = (relative, text) => {
  const file = path.join(root, relative)
  mkdirSync(path.dirname(file), { recursive: true })
  writeFileSync(file, text)
}
// The machine-wide lock config each instance reads. A temporary file keeps the suite off the
// machine's own config and its registry, and one resource proves a lock crosses workspaces.
const globalConfig = path.join(mkdtempSync(path.join(tmpdir(), "coord-global-")), "config.json")
writeFileSync(
  globalConfig,
  JSON.stringify({
    resources: ["machine"],
    locked_commands: {
      machine: {
        comment_free: 'The machine lock is free. Take it with lock_take ["machine"] "<reason>", then run the command again.',
        comment_held: 'The machine lock is held by another session. Queue with lock_request ["machine"] "<reason>".',
        shell: ["machine-deploy"],
      },
    },
    lock_reminder_minutes: 60,
    lock_reminder_short_minutes: 15,
  }),
)
// A full plan with a phase status table of [phase id, status, gate level] rows; the gate level is
// `standard` unless a row names one, and the cleanup rows name `-`.
const plan = (name, rows) =>
  write(
    `AGENT-INSTRUCTIONS/PLANS/${name}/full-plan.md`,
    `# ${name}\n\n## Phase status\n\n| Phase | Title | Status | Gate level | Phase file |\n|---|---|---|---|---|\n` +
      rows.map(([phase, status, gate = "standard"]) => `| ${phase} | Work | ${status} | ${gate} | - |`).join("\n") +
      "\n\n## Binding design rules\n\n- One rule.\n",
  )
plan("plan-a", [["A1", "active"], ["A2", "planned"], ["A3", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
plan("plan-b", [["B1", "active"], ["B2", "planned"]])
plan("plan-c", [["C1", "active"]])
write(
  "AGENT-INSTRUCTIONS/PLANS/plan-a/phases/A2-x.md",
  "## Phase A2\n\n**Touched files:**\n<!-- touched-files:start -->\n- `hit.py` - changed: material\n<!-- touched-files:end -->\n",
)
write(
  "AGENT-INSTRUCTIONS/LOCAL/models.json",
  JSON.stringify({
    agents: {},
    sessions: { coordinator: { model: "prov/coordinator-model", variant: "low" } },
  }),
)
write(
  "AGENT-INSTRUCTIONS/LOCAL/workspace.json",
  JSON.stringify({
    integration: "main",
    docs_root: "docs",
    docs_private: "docs/private",
    commit_every_rounds: 1,
    resources: ["private instance", "worker", "fleet", "site"],
    lock_reminder_minutes: 60,
    lock_reminder_short_minutes: 15,
    approval_gate: { words: ["go"], scratch: "/tmp/scratch", shell: [] },
    locked_commands: {
      "private instance": {
        comment_free: 'The private instance lock is free. Take it with lock_take "private instance" "<reason>", then run the command again.',
        comment_held: 'The private instance lock is held by another session. Queue with lock_request "private instance" "<reason>".',
        shell: ["deploy-private-instance"],
      },
      worker: {
        comment_free: 'The worker lock is free. Take it with lock_take "worker" "<reason>", then run the command again.',
        comment_held: 'The worker lock is held by another session. Queue with lock_request "worker" "<reason>".',
        shell: ["deploy-private-instance"],
      },
    },
  }),
)
write(
  "AGENT-INSTRUCTIONS/LOCAL/user-test.json",
  JSON.stringify({ base_url: liveBaseUrl, max_pairs: 2, min_free_gib: 0.0001, locks: ["site", "fleet"] }),
)
// The workspace lock store the direct fixtures below read and write.
const workspaceLockStore = workspaceStore(root)
for (const [story, a, b] of [
  ["search/find-course", "Goal: find a course by name.", "Run search ai and expect a result."],
  ["search/find-teacher", "Goal: find a teacher by name.", "Run search teacher and expect a result."],
]) {
  write(`AGENT-INSTRUCTIONS/PLANS/plan-a/user-stories/${story}/A.md`, `${a}\n`)
  write(`AGENT-INSTRUCTIONS/PLANS/plan-a/user-stories/${story}/B.md`, `${b}\n`)
}
write(
  "AGENT-INSTRUCTIONS/PLANS/plan-a/user-stories/search/find-teacher/session.json",
  JSON.stringify({ cookies: [], origins: [] }),
)

const worktree = (branch) => {
  const directory = path.join(root, branch)
  mkdirSync(directory)
  gitIn(directory)("init", "-q", "-b", branch)
  symlinkSync(path.join(root, "AGENT-INSTRUCTIONS"), path.join(directory, "AGENT-INSTRUCTIONS"))
  return directory
}
const directories = { "plan-a": worktree("plan-a"), "plan-b": worktree("plan-b"), "plan-c": worktree("plan-c"), main: worktree("main"), root }
// A checkout of the workflow repository itself: an instruction tree, but no workspace settings.
const workflowCheckout = mkdtempSync(path.join(tmpdir(), "workflow-checkout-"))
mkdirSync(path.join(workflowCheckout, "instructions"))
directories.repo = workflowCheckout
// A second workspace, so a machine-wide lock visibly crosses workspace boundaries.
const otherRoot = mkdtempSync(path.join(tmpdir(), "coord-other-"))
mkdirSync(path.join(otherRoot, "AGENT-INSTRUCTIONS", "LOCAL"), { recursive: true })
writeFileSync(
  path.join(otherRoot, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"),
  JSON.stringify({
    integration: "main",
    docs_root: "docs",
    docs_private: "docs/private",
    commit_every_rounds: 1,
    resources: [],
    lock_reminder_minutes: 60,
    lock_reminder_short_minutes: 15,
    approval_gate: { words: ["go"], scratch: "/tmp/scratch", shell: [] },
  }),
)
directories.other = otherRoot
// The workflow plugin's workspace registry, listing this suite's workspaces and one checkout with
// no workspace settings, which the lock wait graph skips.
const bindingsFile = path.join(mkdtempSync(path.join(tmpdir(), "coord-bindings-")), "bindings.json")
writeFileSync(bindingsFile, JSON.stringify({ workspaces: [root, otherRoot, directories.repo] }))

// The review debt overview reads each plan's debt line and orders the plans of a workspace by it.
{
  const debtRoot = mkdtempSync(path.join(tmpdir(), "coord-debt-"))
  for (const [name, line] of [["low", "**Review debt:** 4\n"], ["unscored", ""], ["high", "**Review debt:** 27\n"]]) {
    const folder = path.join(debtRoot, "AGENT-INSTRUCTIONS", "PLANS", name)
    mkdirSync(folder, { recursive: true })
    writeFileSync(path.join(folder, "full-plan.md"), `# ${name}\n\n${line}`)
  }
  const tool = fileURLToPath(new URL("../../../instructions/TOOLS/review-debt", import.meta.url))
  const listed = execFileSync(process.execPath, [tool, debtRoot], { encoding: "utf8" }).trim().split("\n")
  const order = listed.map((entry) => entry.trim().replace(`${path.basename(debtRoot)}/`, "").split(/\s{2,}/).join("|"))
  check("the review debt overview lists plans by debt with unscored plans last", order.join() === "27|high,4|low,not scored|unscored", order.join())
}

const stream = eventStream()
const emit = stream.emit
// Wait for the round-end handler. A check that reads what the handler sent passes the state it
// waits for, so the wait never depends on how fast the runner is; without one it is a short drain.
const settle = async (done) => {
  if (!done) {
    await new Promise((resolve) => setTimeout(resolve, 50))
    return
  }
  await waitFor(done, "the round-end handler", 3000)
}
const feedsFrom = (plan) => prompts.filter((prompt) => prompt.text.startsWith(`FEED from ${plan}`))

const replies = new Map()
const contexts = new Map()
// Each created tester records its session's close and its run's close, so the suite sees which
// round ends close a browser.
const testerCloses = []
const runClosers = new Map()
let created = 0
// A tester session's next round: `usage` fails on the provider's limit, `succeed` finishes. The
// merger uses its own mode, so a failed merge can pause the run after every tester is done.
let testerMode = "succeed"
// `steer` starts the first created tester on a turn the user interrupted and records its id.
let steeredID = null
let createMode = "ok"
// `fail-tester-once` fails the next tester's first prompt, as a provider refusing the admission.
let promptMode = "ok"
// `fail-stop-once` fails the next STOP WORK prompt to orch-a, as a refused message.
let stopPromptMode = "ok"
const failedStops = []
let mergeMode = "succeed"
let store
const captured = sessionCapture({
  create: async (input) => {
    if (createMode === "fail-tester" && input.agent === "user-tester") {
      throw new Error("the tester session could not be created")
    }
    const id = `${input.parentID ? "child" : "coord"}-${++created}`
    const parent = input.parentID && store.sessions.get(input.parentID)
    store.sessions.set(id, { id, ...input, location: input.location ?? parent?.location })
    const run = input.metadata?.userTestRun
    if (input.agent === "user-tester") {
      registerBrowserCloser(id, async () => testerCloses.push(id))
      if (run && !runClosers.has(run)) {
        const record = { closed: false }
        runClosers.set(run, record)
        registerRunCloser(run, async () => {
          record.closed = true
        })
      }
    }
    const failFirstStory = testerMode === "fail-a" && input.title === "User test A: search/find-course"
    if (input.agent === "user-tester" && (testerMode === "usage" || failFirstStory)) {
      contexts.set(id, [
        { type: "assistant", content: [{ type: "text", text: "The provider reports a rate limit." }] },
        { type: "idle", outcome: "failed", error: { type: "rate_limit", message: "Rate limit exceeded" } },
      ])
    }
    if (input.agent === "user-tester" && testerMode === "steer") {
      contexts.set(id, [
        { type: "assistant", content: [{ type: "text", text: "The user typed a new message." }] },
        { type: "idle", outcome: "interrupted" },
      ])
      steeredID = id
      testerMode = "succeed"
    }
    return { id }
  },
  prompt: async (input) => {
    if (promptMode === "fail-tester-once" && store.sessions.get(input.sessionID)?.agent === "user-tester") {
      promptMode = "ok"
      throw new Error("the tester prompt was refused")
    }
    if (stopPromptMode === "fail-stop-once" && input.sessionID === "orch-a" && input.text.startsWith("STOP WORK")) {
      stopPromptMode = "ok"
      failedStops.push(input)
      throw new Error("the stop message was refused")
    }
    store.calls.prompts.push(input)
    if (store.sessions.get(input.sessionID)?.agent !== "user-report-merger") return
    if (mergeMode === "fail") {
      contexts.set(input.sessionID, [
        { type: "assistant", content: [{ type: "text", text: "The provider failed." }] },
        { type: "idle", outcome: "failed", error: { type: "provider", message: "The provider failed" } },
      ])
      return
    }
    writeFileSync(reportFile, "# User test: plan-a\n")
  },
  update: async ({ sessionID, archived }) =>
    Object.assign(store.sessions.get(sessionID), { time: { ...store.sessions.get(sessionID).time, archived: archived ? 1 : undefined } }),
  context: async ({ sessionID }) =>
    contexts.get(sessionID) ?? [
      { type: "assistant", content: [{ type: "text", text: replies.get(sessionID) ?? "" }] },
      { type: "idle", outcome: "succeeded" },
    ],
})
store = captured
const sessions = store.sessions
const prompts = store.calls.prompts
const notes = store.calls.notes
const interrupted = store.calls.interrupts
const rpc = rpcCapture()
const emitted = rpc.captured.events
const session = (id, where, extra = {}) => sessions.set(id, { id, agent: "build", location: { directory: directories[where] }, ...extra })

const setup = async (where, options = {}) => {
  const mock = mockContext({
    directory: directories[where],
    options: { config: globalConfig, bindings: bindingsFile, ...options },
    event: stream,
    rpc,
    sessions: store,
    agents: [{ id: "phase-implementer" }, { id: "phase-advancer" }, { id: "user-tester" }, { id: "user-report-merger" }],
  })
  const dispose = await plugin.setup(mock.ctx)
  const tools = mock.tools.tools
  const commands = mock.commands.commands
  const call = async (name, input, sessionID) => {
    try {
      return (await tools[name].execute(input, { sessionID, agent: "plan", messageID: "msg", id: "call" })).content
    } catch (error) {
      return `ERROR ${error.message}`
    }
  }
  const start = async (sessionID, input, tool = "subagent") => {
    try {
      await mock.tools.hooks["execute.before"]({ tool, sessionID, input })
      return null
    } catch (error) {
      return error.message
    }
  }
  return { tools, commands, call, start, dispose, permission: mock.permission }
}

session("orch-a", "plan-a", { metadata: { workflowRole: "plan" } })
session("orch-b", "plan-b", { metadata: { workflowRole: "plan" } })
session("orch-c", "plan-c", { metadata: { workflowRole: "plan" } })
session("plain-a", "plan-a")
session("rel-a", "plan-a", { metadata: { workflowRole: "release" } })
session("shadow-a", "plan-a", { metadata: { shadowOrchestrator: true } })
session("release", "main")
const a = await setup("plan-a", { holdWatchMs: 50 })
const b = await setup("plan-b")
// The checks read the permission requests the actions on `a`'s context raise.
const permissions = a.permission.asserted
check(
  "registers the link, user-test and tester-close commands and every coordinator tool",
  a.commands["coordinator-link"] &&
    a.commands["user-test"] &&
    a.commands["tester-close"] &&
    ["phase_subagent", "hold_arm", "hold_release", "channel_open", "channel_send", "channel_notify", "channel_close", "lock_take", "lock_release", "lock_list", "lock_wait"].every((name) => a.tools[name]),
)
check(
  "the coordinator RPC defines the notice event for command results",
  Coordinator.events.notice?.schema?.required?.includes("message"),
)
const rootInstance = await setup("root")
check("offers phase_subagent only in a plan's worktree", !rootInstance.tools.phase_subagent && rootInstance.tools.hold_arm)
rootInstance.dispose()

// The link creates no session until the model for it resolves, so a workspace whose models.json has
// no coordinator entry fails at the link, naming the table, and leaves nothing linked.
plan("plan-c", [["C1", "active"], ["C2", "planned"]])
write(
  "AGENT-INSTRUCTIONS/LOCAL/models.json",
  JSON.stringify({ agents: {}, sessions: {} }),
)
session("orch-d", "plan-c")
const d = await setup("plan-c")
await d.commands["coordinator-link"].execute({ sessionID: "orch-d" })
check(
  "a missing coordinator model fails the link and links nothing",
  readLinks(root).coordinator === null && [...sessions.values()].every((entry) => entry.agent !== "coordinator"),
)
write(
  "AGENT-INSTRUCTIONS/LOCAL/models.json",
  JSON.stringify({
    agents: {},
    sessions: { coordinator: { model: "prov/coordinator-model", variant: "low" } },
  }),
)

// Linking.
await a.commands["coordinator-link"].execute({ sessionID: "orch-a" })
const coordinator = readLinks(root).coordinator
check("the first link starts a coordinator in the root", sessions.get(coordinator)?.agent === "coordinator" && sessions.get(coordinator).location.directory === root)
check("the coordinator starts on its configured model", JSON.stringify(sessions.get(coordinator)?.model) === JSON.stringify({ providerID: "prov", id: "coordinator-model", variant: "low" }))
check("the terminal UI is told to open it", emitted.some((event) => event.name === "started" && event.data.sessionID === coordinator && event.data.from === "orch-a"))
const linkedMessage = prompts.at(-1)
check(
  "the coordinator receives the plan, its touched files and the integration branch",
  linkedMessage.sessionID === coordinator &&
    linkedMessage.text.includes("plan-a") &&
    linkedMessage.text.includes("`hit.py`") &&
    linkedMessage.text.includes("main"),
)
check("the orchestrator is linked", readLinks(root).linked["orch-a"] === "plan-a" && emitted.at(-1)?.name === "notice" && emitted.at(-1)?.data.sessionID === "orch-a")
await b.commands["coordinator-link"].execute({ sessionID: "orch-b" })
check("a second link reuses the coordinator", readLinks(root).coordinator === coordinator && emitted.filter((event) => event.name === "started").length === 1)
await a.commands["coordinator-link"].execute({ sessionID: "release" })
check("a session without a plan cannot be linked", !readLinks(root).linked["release"])

// The feed: one message per orchestrator round, with child reports and plan changes.
const before = prompts.length
emit({ type: "session.created", data: { sessionID: "child-1", parentID: "orch-a", agent: "phase-advancer", title: "Detail A3" } })
emit({ type: "session.text.ended", data: { sessionID: "child-1", text: "DETAIL READY for A3" } })
emit({ type: "session.execution.succeeded", data: { sessionID: "child-1" } })
await settle()
check("a child's report waits for its orchestrator's round", prompts.length === before)
plan("plan-a", [["A1", "done"], ["A2", "active"], ["A3", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
write(
  "AGENT-INSTRUCTIONS/PLANS/plan-a/phases/A3-y.md",
  "## Phase A3\n\n**Touched files:**\n<!-- touched-files:start -->\n- `render.py` - changed: scatter\n<!-- touched-files:end -->\n",
)
emit({ type: "session.text.ended", data: { sessionID: "orch-a", text: "Phase A3 is detailed; starting its implementer." } })
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => prompts.slice(before).some((prompt) => prompt.text.startsWith("FEED from plan-a")))
const feeds = prompts.slice(before).filter((prompt) => prompt.text.startsWith("FEED from plan-a"))
check("plan-a's worktree sends one feed per round", feeds.length === 1, prompts.slice(before).map((prompt) => prompt.text.slice(0, 30)).join(" | "))
const feed = feeds[0]?.text ?? ""
check("the feed carries the child's report and the orchestrator's message", feed.includes("DETAIL READY for A3") && feed.includes("starting its implementer"))
check(
  "the feed carries the plan diff and only the new touched-files block, not the whole plan",
  feed.includes("-| A1 | Work | active | standard | - |") &&
    feed.includes("+| A1 | Work | done | standard | - |") &&
    feed.includes("`render.py` - changed: scatter") &&
    !feed.includes("`hit.py`") &&
    !feed.includes("Full plan of"),
)
const feedsBefore = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > feedsBefore)
check("an unchanged plan adds no plan section", !prompts.at(-1).text.includes("Change to the full plan"))

// Shortened reports and files no touched-files block lists.
const g = gitIn(directories["plan-a"])
writeFileSync(path.join(directories["plan-a"], "render.py"), "base\n")
g("add", "render.py")
g("commit", "-q", "-m", "base")
const base = g("rev-parse", "HEAD")
writeFileSync(path.join(directories["plan-a"], "render.py"), "changed\n")
writeFileSync(path.join(directories["plan-a"], "lib.rs"), "mod x;\n")
g("add", "render.py", "lib.rs")
g("commit", "-q", "-m", "head")
const head = g("rev-parse", "HEAD")
const receipt = [
  "Summary of the work, long narration the coordinator does not need.",
  "VERIFICATION RECEIPT",
  `REVISION: ${base}..${head}`,
  "TEST BUDGET: 1/0",
  "PASS: cargo test - 9 passed",
  "REVIEW: 1 - abc - no real finding",
  "",
  "RELEVANT COMMENTS FOR ADVANCER",
  "Changed the scatter signature.",
  "",
  "USER-SPECIFIC TEST",
  "NOT REQUIRED",
].join("\n")
const verdict = ["MODE: REVIEW AND ADVANCE", "PHASE VERDICT: COMPLETE", "FINISHED PHASE: A3 done", "NEXT UNIT: Z1", "VERIFICATION ACTION: REUSED receipt", "ORCHESTRATOR COMMENTS: NONE"].join("\n")
const childRound = (id, agent, text, metadata) => {
  emit({ type: "session.created", data: { sessionID: id, parentID: "orch-a", agent, title: id, metadata } })
  emit({ type: "session.text.ended", data: { sessionID: id, text } })
  emit({ type: "session.execution.succeeded", data: { sessionID: id } })
}
childRound("impl-1", "phase-implementer", receipt, { phase: "A2" })
childRound("adv-1", "phase-advancer", verdict)
childRound("scout-1", "ops-scout", "a long map of the code")
const reportsBefore = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > reportsBefore)
const shortFeed = feedsFrom("plan-a").at(-1).text
check(
  "a report names the phase recorded on its session, or none",
  shortFeed.includes('phase-implementer "impl-1" for phase A2') && shortFeed.includes('phase-advancer "adv-1" (succeeded)'),
)
check("an implementer report keeps its revision, comments and user test", shortFeed.includes(`REVISION: ${base}..${head}`) && shortFeed.includes("Comments: Changed the scatter signature.") && shortFeed.includes("User test: NOT REQUIRED"))
check("an implementer report drops its narration and test lines", !shortFeed.includes("long narration") && !shortFeed.includes("cargo test"))
check("an advancer report keeps its verdict fields only", shortFeed.includes("PHASE VERDICT: COMPLETE") && shortFeed.includes("NEXT UNIT: Z1") && !shortFeed.includes("VERIFICATION ACTION"))
check("a scout report is only named", shortFeed.includes('Report from ops-scout "scout-1" (succeeded):\n(report not forwarded)') && !shortFeed.includes("long map"))
check("reports a changed file no touched-files block lists", shortFeed.includes("UNLISTED FILES: the plan-a implementer also changed lib.rs,"))
check("a listed file is not reported", !/UNLISTED FILES[^\n]*render\.py/.test(shortFeed))

// Implementer starts: phase_subagent records the phase on the child; a plain start is refused.
const plain = { agent: "phase-implementer", description: "x", prompt: "Implement phase A2 of plan-a." }
check("refuses a plain implementer start in a plan", (await a.start("orch-a", plain)) !== null)
check("refuses a plain start through the waiting subagent tool too", (await a.start("orch-a", plain, "subagent_foreground")) !== null)
check("lets other roles start plainly", (await a.start("orch-a", { agent: "phase-advancer", prompt: "DETAIL ACTIVE: phase A3 of plan-a" })) === null)
check("does not refuse a session without a plan", (await a.start("release", plain)) === null)
const started = await a.call("phase_subagent", { phase: "A2" }, "orch-a")
const implementer = [...sessions.values()].find((entry) => entry.parentID === "orch-a" && entry.metadata?.phase === "A2")
check("starts the active phase's implementer as a child with the phase on its session", implementer?.agent === "phase-implementer" && started.includes(`session ${implementer.id}`), started)
check("writes the implementer's prompt from the phase id", prompts.at(-1).sessionID === implementer?.id && prompts.at(-1).text.startsWith("Implement phase A2 of plan-a."))
const startedBefore = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > startedBefore)
check("the next feed reports the started implementer", prompts.at(-1).text.includes(`IMPLEMENTER STARTED: plan-a phase A2 (session ${implementer?.id})`))
check("authorizes the child like the subagent tool", permissions.at(-1)?.action === "subagent" && permissions.at(-1).resources[0] === "phase-implementer")
check("lets a follow-up reach a child phase_subagent started", (await a.start("orch-a", { ...plain, sessionID: implementer?.id })) === null)
check("refuses a follow-up to a session without a recorded phase", (await a.start("orch-a", { ...plain, sessionID: "orch-b" })) !== null)
check("refuses phase_subagent from a session without the plan role", (await a.call("phase_subagent", { phase: "A2" }, "plain-a")).startsWith("ERROR"))
const relStarted = await a.call("phase_subagent", { phase: "A2" }, "rel-a")
const relImplementer = [...sessions.values()].find((entry) => entry.parentID === "rel-a" && entry.metadata?.phase === "A2")
check("starts the active phase's implementer from the release session as a child with the phase on its session", relImplementer?.agent === "phase-implementer" && relStarted.includes(`session ${relImplementer.id}`), relStarted)
check("a release session may start a plain implementer", (await a.start("rel-a", plain)) === null)
check("a session without a role may not", (await a.start("plain-a", plain)) !== null)
check("refuses to link the release session as the orchestrator", (await a.commands["coordinator-link"].execute({ sessionID: "rel-a" }), !readLinks(root).linked["rel-a"]))
check("refuses to link a shadow orchestrator session", (await a.commands["coordinator-link"].execute({ sessionID: "shadow-a" }), !readLinks(root).linked["shadow-a"]))
check("refuses a phase the status table does not list", (await a.call("phase_subagent", { phase: "A9" }, "orch-a")).startsWith("ERROR"))
check("refuses a phase that is not active", (await a.call("phase_subagent", { phase: "A3" }, "orch-a")).startsWith("ERROR"))

// Holds and the channel. A hold names a planned phase, so plan-b has not activated B1 yet.
plan("plan-b", [["B1", "planned"], ["B2", "planned"]])
const arm = { first: { plan: "plan-a", phase: "A3" }, second: { plan: "plan-b", phase: "B1" }, leading: "plan-a", reason: "both change the hit record" }
check("an orchestrator cannot arm a hold", (await a.call("hold_arm", arm, "orch-a")).startsWith("ERROR") && readHolds(root).length === 0)
check("refuses a plan that is not linked", (await a.call("hold_arm", { ...arm, second: { plan: "plan-c", phase: "C1" } }, coordinator)).startsWith("ERROR"))
check("refuses a phase the status table does not list", (await a.call("hold_arm", { ...arm, first: { plan: "plan-a", phase: "A9" } }, coordinator)).startsWith("ERROR"))
check("refuses a done phase", (await a.call("hold_arm", { ...arm, first: { plan: "plan-a", phase: "A1" } }, coordinator)).startsWith("ERROR"))
check("refuses a not applicable phase", (await a.call("hold_arm", { ...arm, first: { plan: "plan-a", phase: "A5" } }, coordinator)).startsWith("ERROR"))
const armed = await a.call("hold_arm", arm, coordinator)
check("the coordinator arms a pair", readHolds(root)[0]?.leading === "plan-a" && readHolds(root)[0]?.sides.some((side) => side.phase === "A3"), armed)
check("stores one record per pair", readHolds(root).length === 1 && readHolds(root)[0].sides.length === 2)
const told = prompts.slice(-2)
check("arming tells both orchestrators, waking an idle one", told.map((prompt) => prompt.sessionID).sort().join() === "orch-a,orch-b" && told.every((prompt) => prompt.text.startsWith("HOLD ARMED")))
check(
  "the hold message names the partner phase, the reason and the leader",
  told.find((prompt) => prompt.sessionID === "orch-b")?.text.includes("phase B1 of plan-b overlaps phase A3 of plan-a: both change the hit record plan-a leads"),
)
plan("plan-a", [["A1", "done"], ["A2", "done"], ["A3", "active"], ["A4", "planned"], ["A5", "not applicable"]])
const refused = await a.call("phase_subagent", { phase: "A3" }, "orch-a")
check("refuses the held phase's implementer and records its hold", refused.startsWith("ERROR") && readHolds(root)[0].sides.some((side) => side.plan === "plan-a" && side.reached), refused)
check("cannot open the channel before both stopped", (await a.call("channel_open", { pair: "plan-a-A3+plan-b-B1" }, coordinator)).startsWith("ERROR") && !readHolds(root)[0].channel)
const reachedBefore = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > reachedBefore)
check("the next feed reports the reached hold", prompts.at(-1).text.includes("HOLD REACHED: plan-a stopped before phase A3"))
await b.call("phase_subagent", { phase: "B1" }, "orch-b")
const opened = await a.call("channel_open", { pair: "plan-a-A3+plan-b-B1" }, coordinator)
check("opens the channel once both stopped", readHolds(root)[0].channel && prompts.at(-1).sessionID === "orch-a", opened)
check("the leader is told the one shared design file", prompts.at(-1).text.includes("AGENT-INSTRUCTIONS/PLANS/shared/plan-a-A3+plan-b-B1.md"))
check(
  "refuses to release a pair whose channel is open",
  (await a.call("hold_release", { pair: "plan-a-A3+plan-b-B1" }, coordinator)).startsWith("ERROR") && readHolds(root).length === 1,
)
check("the partner cannot use the channel", (await b.call("channel_send", { text: "hi" }, "orch-b")).startsWith("ERROR"))
replies.set("orch-b", "B1 keeps uv on the record; add material after it.")
const reply = await a.call("channel_send", { text: "Which fields does B1 need?" }, "orch-a")
check("the leader's message reaches the partner", prompts.at(-1).sessionID === "orch-b" && prompts.at(-1).text.includes("Which fields does B1 need?"))
check("the leader gets the partner's reply", reply === "B1 keeps uv on the record; add material after it.", reply)
check("the leader cannot notify itself", (await a.call("channel_notify", { text: "x" }, "orch-a")).startsWith("ERROR"))
const notified = await b.call("channel_notify", { text: "B1r is detailed." }, "orch-b")
check("the partner notifies the leader without waiting", !notified.startsWith("ERROR") && prompts.at(-1).sessionID === "orch-a" && prompts.at(-1).text.includes("B1r is detailed."))
const premature = await a.call("channel_close", { message: "Implement phases/B1r-shared-hit-record.md." }, "orch-a")
check("refuses to close without both resolution phases", premature.startsWith("ERROR") && readHolds(root).length === 1, premature)
plan("plan-a", [["A1", "done"], ["A2", "done"], ["A3", "active"], ["A3r", "active"], ["A4", "planned"], ["A5", "not applicable"]])
plan("plan-b", [["B1", "active"], ["B1r", "active"], ["B2", "planned"]])
const closed = await a.call("channel_close", { message: "Implement phases/B1r-shared-hit-record.md." }, "orch-a")
check("closing releases both holds", !closed.startsWith("ERROR") && readHolds(root).length === 0, closed)
check("the partner gets its RESOLVED message", prompts.some((prompt) => prompt.sessionID === "orch-b" && prompt.text.startsWith("RESOLVED")))
check("the coordinator hears the pair resolved", prompts.at(-1).sessionID === coordinator)
check("the channel is gone afterwards", (await a.call("channel_send", { text: "hi" }, "orch-a")).startsWith("ERROR"))
check("a released hold lets the phase start", (await a.call("phase_subagent", { phase: "A3" }, "orch-a")).startsWith("Started the phase-implementer"))

plan("plan-a", [["A1", "done"], ["A2", "done"], ["A3", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
plan("plan-b", [["B1", "planned"], ["B2", "planned"]])
await a.commands["coordinator-link"].execute({ sessionID: "orch-c" })
await a.call("hold_arm", arm, coordinator)
check("refuses a second pair for a held plan", (await a.call("hold_arm", { ...arm, second: { plan: "plan-c", phase: "C1" } }, coordinator)).startsWith("ERROR"))
check("refuses an unknown plan", (await a.call("hold_arm", { ...arm, first: { plan: "plan-x", phase: "X1" } }, coordinator)).startsWith("ERROR"))
plan("plan-a", [["A1", "done"], ["A2", "done"], ["A3.1", "active"], ["A3.2", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
const removedBefore = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > removedBefore)
check("reports a held phase that left the status table", prompts.at(-1).text.includes("HELD PHASE REMOVED: plan-a's status table no longer lists phase A3"), prompts.at(-1).text)
check("the coordinator releases a pair", !(await a.call("hold_release", { pair: "plan-a-A3+plan-b-B1" }, coordinator)).startsWith("ERROR") && readHolds(root).length === 0)
check(
  "releasing tells both orchestrators",
  prompts.slice(-2).map((prompt) => prompt.sessionID).sort().join() === "orch-a,orch-b" && prompts.slice(-2).every((prompt) => prompt.text.startsWith("HOLD RELEASED (pair plan-a-A3+plan-b-B1)")),
)
check("releasing an unknown pair fails", (await a.call("hold_release", { pair: "plan-a-A3+plan-b-B1" }, coordinator)).startsWith("ERROR"))
plan("plan-a", [["A1", "done"], ["A2", "done"], ["A3", "active"], ["A3.2.1", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
write("AGENT-INSTRUCTIONS/PLANS/shared/plan-a-A3+plan-b-B1.md", "design\n")
check("a settled pair cannot be armed again", (await a.call("hold_arm", arm, coordinator)).startsWith("ERROR"))
check("holds a nested split phase", !(await a.call("hold_arm", { ...arm, first: { plan: "plan-a", phase: "A3.2.1" } }, coordinator)).startsWith("ERROR") && readHolds(root)[0]?.sides.some((side) => side.phase === "A3.2.1"))
await a.call("hold_release", { pair: "plan-a-A3.2.1+plan-b-B1" }, coordinator)

// A side with no coding phase left: plan-a only has its cleanup rows, plan-b holds B1.
const doneArm = { first: { plan: "plan-a", phase: "coding-done" }, second: { plan: "plan-b", phase: "B1" }, leading: "plan-a", reason: "both change the hit record" }
const donePair = "plan-a-coding-done+plan-b-B1"
plan("plan-a", [["A1", "done"], ["REL", "planned", "-"]])
const relOnly = await a.call("hold_arm", doneArm, coordinator)
check("refuses coding-done when only the release is left, naming why", relOnly.startsWith("ERROR") && relOnly.includes("no row left except the release") && readHolds(root).length === 0, relOnly)
check("a refused verdict is not retried while no status table changed", (await a.call("hold_arm", doneArm, coordinator)).includes("refused before"))
plan("plan-a", [["A1", "done"], ["SV", "active", "-"], ["UT", "planned", "-"], ["REL", "planned", "-"]])
check("refuses a cleanup row as the named phase", (await a.call("hold_arm", { ...doneArm, first: { plan: "plan-a", phase: "SV" } }, coordinator)).includes("cleanup row"))
check("refuses a phase that is not planned", (await a.call("hold_arm", { ...doneArm, second: { plan: "plan-b", phase: "at-release" } }, coordinator)).includes("has no phase at-release"))
const doneArmed = await a.call("hold_arm", doneArm, coordinator)
const doneSide = readHolds(root)[0]?.sides.find((side) => side.plan === "plan-a")
check("arms a coding-done side with its status table as the snapshot", doneArmed.startsWith("Armed") && doneSide?.phase === null && doneSide.snapshot.SV === "active" && !doneSide.reached, doneArmed)
check("the coding-done orchestrator is told it stops at its next status change", prompts.some((prompt) => prompt.sessionID === "orch-a" && prompt.text.includes("do not stop or wait on your own") && prompt.text.includes("stops you at your next status change or phase start")))
const stops = interrupted.length
plan("plan-a", [["A1", "done"], ["SV", "active", "-"], ["SVr", "planned"], ["UT", "planned", "-"], ["REL", "planned", "-"]])
await waitFor(() => readHolds(root)[0].sides.find((side) => side.plan === "plan-a").snapshot.SVr === "planned", "the new row to join the snapshot", 3000)
check("a row appearing is no status change", !readHolds(root)[0].sides.find((side) => side.plan === "plan-a").reached && interrupted.length === stops)
sessions.get("orch-a").time = { busy: 20, idle: 10 }
stopPromptMode = "fail-stop-once"
plan("plan-a", [["A1", "done"], ["SV", "active", "-"], ["SVr", "active"], ["UT", "planned", "-"], ["REL", "planned", "-"]])
await waitFor(() => failedStops.length === 1, "the failed stop delivery", 3000)
check(
  "a failed stop delivery leaves the side unreached and records no reach line",
  !readHolds(root)[0].sides.find((side) => side.plan === "plan-a").reached &&
    !prompts.some((prompt) => prompt.sessionID === "orch-a" && prompt.text.startsWith("STOP WORK")) &&
    !readInbox(root, "plan-a").pending.some((line) => line.startsWith("HOLD REACHED")),
)
await waitFor(() => readHolds(root)[0].sides.find((side) => side.plan === "plan-a").reached, "the retried stop delivery", 3000)
await settle(() => prompts.some((prompt) => prompt.sessionID === "orch-a" && prompt.text.startsWith("STOP WORK")))
const stopPrompts = prompts.filter((prompt) => prompt.sessionID === "orch-a" && prompt.text.startsWith("STOP WORK"))
const stopFeeds = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > stopFeeds)
const stopFeed = feedsFrom("plan-a").at(-1).text
check(
  "a status change of a row that appears later force-stops the session and retries a failed stop message on the next tick",
  interrupted.length === stops + 2 &&
    interrupted.slice(-2).every((id) => id === "orch-a") &&
    stopPrompts.length === 1 &&
    stopPrompts[0].text.includes(`conflict pair ${donePair}`) &&
    stopFeed.includes("HOLD REACHED: plan-a was stopped at a status change, row SVr went from planned to active"),
  stopPrompts[0]?.text,
)
check(
  "the stop message says when to resume without promising a channel-open message to a partner",
  !stopPrompts[0].text.includes("channel-open message") &&
    stopPrompts[0].text.includes("until the coordinator or the other plan's orchestrator messages you about this pair"),
  stopPrompts[0]?.text,
)
delete sessions.get("orch-a").time
check("the stopped plan's orchestrator is listed as coding-done", (await rpc.captured.handlers.orchestrators({ directory: root })).orchestrators.find((row) => row.plan === "plan-a").hold.startsWith("coding-done"))
await a.call("hold_release", { pair: donePair }, coordinator)
await a.call("hold_arm", doneArm, coordinator)
const refusedStart = await a.call("phase_subagent", { phase: "SVr" }, "orch-a")
check("a phase start is refused as a normal hold, records the hold and interrupts nothing", refusedStart.startsWith("ERROR COORDINATOR HOLD") && readHolds(root)[0].sides.find((side) => side.plan === "plan-a").reached && interrupted.length === stops + 2, refusedStart)
await b.call("phase_subagent", { phase: "B1" }, "orch-b")
const doneOpened = await a.call("channel_open", { pair: donePair }, coordinator)
check("the channel opens once both sides reached and the leader is told the finished work", readHolds(root)[0].channel && prompts.at(-1).sessionID === "orch-a" && prompts.at(-1).text.includes("the finished work of plan-a"), doneOpened)
plan("plan-b", [["B1", "active"], ["B1r", "active"], ["B2", "planned"]])
check("closing needs no resolution phase for the coding-done side", !(await a.call("channel_close", { message: "Implement B1r." }, "orch-a")).startsWith("ERROR") && readHolds(root).length === 0)
plan("plan-a", [["A1", "done"], ["A3", "active"], ["A3.2.1", "planned"], ["A4", "planned"], ["A5", "not applicable"]])
plan("plan-b", [["B1", "planned"], ["B2", "planned"]])

// Locks.
session("impl-a", "plan-a", { parentID: "orch-a", agent: "phase-implementer" })
check("refuses a resource the workspace does not name", (await a.call("lock_take", { resources: ["gpu"], reason: "x" }, "impl-a")).startsWith("ERROR"))
await a.call("lock_take", { resources: ["private instance"], reason: "deploy A3" }, "impl-a")
check("takes a free resource", (await a.call("lock_list", {}, "impl-a")).includes("private instance (workspace): session impl-a"))
session("impl-a-child", "plan-a", { parentID: "impl-a", agent: "ops-scout" })
await a.call("lock_take", { resources: ["private instance"], reason: "check" }, "impl-a-child")
check("a child works under its parent's lock", (await a.call("lock_list", {}, "impl-a-child")).includes("private instance (workspace): session impl-a"))
check("refuses a held resource", (await b.call("lock_take", { resources: ["private instance"], reason: "deploy B1" }, "orch-b")).startsWith("ERROR"))
const reminders = () => notes.filter((entry) => entry.text.startsWith("LOCK REMINDER"))
const beforeRounds = reminders().length
emit({ type: "session.execution.succeeded", data: { sessionID: "impl-a" } })
await settle()
check("a round end sends no lock reminder", reminders().length === beforeRounds)

session("top-a", "plan-a")
sessions.get("orch-a").parentID = "top-a"
const wakes = []
const reminderEngine = new LockReminders({
  stores: () => [workspaceLockStore],
  location: directories["plan-a"],
  existing: async (sessionID) => sessions.get(sessionID) ?? null,
  liveWaiters: async (lock) => (lock.waiters ?? []).filter((waiter) => sessions.has(waiter.holder)),
  note: async (sessionID, text) => notes.push({ sessionID, text, description: `coordinator: ${text.split("\n")[0]}` }),
  wake: async (sessionID, text) => wakes.push({ sessionID, text }),
})
const held = () => readLocks(workspaceLockStore).find((lock) => lock.resource === "private instance")
const lockBase = new Date(held().since)
const lockAt = (minutes) => new Date(lockBase.getTime() + minutes * 60_000)
sessions.get("orch-a").time = { busy: lockBase.getTime() + 1, idle: lockBase.getTime() }
sessions.get("top-a").time = { busy: lockBase.getTime(), idle: lockBase.getTime() + 1 }
sessions.get("impl-a").time = { busy: lockBase.getTime() + 60_000, idle: lockBase.getTime() }
await reminderEngine.tick(lockAt(0))
check("a new lock sends no reminder before its interval", reminders().length === 0)
await reminderEngine.tick(lockAt(61))
check(
  "the holder gets the long-interval reminder while it runs",
  reminders().length === 1 && reminders()[0].sessionID === "impl-a" && reminders()[0].description.startsWith("coordinator: LOCK REMINDER"),
)
check("no ancestor is reminded while the child runs", !reminders().some((entry) => entry.sessionID === "orch-a" || entry.sessionID === "top-a"))
check("no ancestor can release while the child runs", (await a.call("lock_release", { resource: "private instance" }, "top-a")).startsWith("ERROR"))

sessions.get("impl-a").time = { busy: lockBase.getTime() - 1000, idle: lockBase.getTime() - 2000 }
await reminderEngine.tick(lockAt(70))
check(
  "an ancestor is not reminded before the holder ends a turn after taking the lock",
  !reminders().some((entry) => entry.sessionID === "orch-a" || entry.sessionID === "top-a"),
)

const stopped = lockBase.getTime() + 62 * 60_000
sessions.get("impl-a").time = { busy: stopped - 60_000, idle: stopped }
sessions.get("orch-a").time = { busy: stopped, idle: stopped - 60_000 }
await reminderEngine.tick(lockAt(61 + 14))
check("no ancestor is reminded before the short interval after the stop", !reminders().some((entry) => entry.sessionID === "orch-a" || entry.sessionID === "top-a"))
await reminderEngine.tick(lockAt(61 + 14))
check("nobody is woken before the short interval after the stop", wakes.length === 0)
await reminderEngine.tick(lockAt(61 + 16))
check(
  "the stopped holder and the root are woken once, each with its own message",
  wakes.length === 2 &&
    wakes[0].sessionID === "impl-a" &&
    wakes[0].text.startsWith('LOCK WAITING: you still hold "private instance".') &&
    !wakes[0].text.includes("wait for") &&
    wakes[1].sessionID === "top-a" &&
    wakes[1].text.startsWith('LOCK WAITING: your child session impl-a stopped but still holds "private instance".') &&
    wakes.every((wake) => wake.text.includes("remember to release it then")),
)
check(
  "only the lowest active ancestor is reminded after the child stops",
  reminders().some((entry) => entry.sessionID === "orch-a" && entry.text.includes("impl-a") && entry.text.includes("private instance")) &&
    !reminders().some((entry) => entry.sessionID === "top-a"),
)

sessions.get("orch-a").time = { busy: stopped - 60_000, idle: stopped + 1 }
sessions.get("top-a").time = { busy: lockAt(92).getTime(), idle: lockAt(91).getTime() }
await reminderEngine.tick(lockAt(61 + 31))
check(
  "the next active ancestor is reminded when the lowest has ended",
  reminders().some((entry) => entry.sessionID === "top-a" && entry.text.includes("impl-a")),
)
check("a lock is woken only once", wakes.length === 2)

await b.call("lock_request", { resources: ["private instance"], reason: "wait for the holder" }, "orch-b")
await reminderEngine.tick(lockAt(61 + 17))
check(
  "a stopped holder gets no reminder even when a waiter queues",
  !reminders().some((entry) => entry.sessionID === "impl-a" && entry.text.includes("queued")),
)
sessions.get("impl-a").time = { busy: lockAt(61 + 18).getTime(), idle: stopped }
await reminderEngine.tick(lockAt(61 + 19))
check(
  "a queued waiter brings the holder's short-interval reminder once it runs again",
  reminders().some((entry) => entry.sessionID === "impl-a" && entry.text.includes("queued")),
)
sessions.get("impl-a").time = { busy: stopped - 60_000, idle: stopped }

const userTest = takeLock(workspaceLockStore, { resource: "worker", holder: "ut-run", plan: "plan-a", reason: "user test", userTest: "ut-run", now: lockBase })
const userTestRefusal = (await a.start("orch-a", { command: "deploy-private-instance" }, "shell")) ?? ""
check("a user-test lock is named as a user test", userTestRefusal.includes("Held by user test ut-run"))
await reminderEngine.tick(lockAt(1000))
check(
  "a user-test lock sends no reminder",
  !reminders().some((entry) => entry.text.includes("worker") || entry.text.includes("ut-run")),
)
releaseLock(workspaceLockStore, { resource: userTest.resource, caller: "ut-run" })

check("a session that is not an ancestor cannot release", (await b.call("lock_release", { resource: "private instance" }, "orch-b")).startsWith("ERROR"))
const beforeGrant = held()
await a.call("lock_release", { resource: "private instance" }, "top-a")
const afterGrant = held()
check(
  "the lowest active ancestor releases and the granted lock keeps its original since",
  afterGrant?.holder === "orch-b" &&
    afterGrant.since === beforeGrant.since &&
    afterGrant.holderSince !== beforeGrant.since &&
    Date.parse(afterGrant.holderSince) >= Date.parse(beforeGrant.since),
)
await b.call("lock_release", { resource: "private instance" }, "orch-b")
check("the granted waiter releases it", !readLocks(workspaceLockStore).some((lock) => lock.resource === "private instance"))
check("lists no locks afterwards", (await a.call("lock_list", {}, "orch-a")) === "No resource is locked.")

// Locked shell commands and the queue.
const shell = (sessionID, command) => a.start(sessionID, { command }, "shell")
// The closing line of a locked-command refusal, which suggests the call that takes the locks.
const suggestionOf = (text) => text.split("\n\n").at(-1)
// A command no lock guards skips the ancestor walk and the abandoned-lock cleanup: a lock whose
// holder session ended stays until a guarded command or a lock tool runs the cleanup.
session("hold-gone", "plan-c")
await a.call("lock_take", { resources: ["worker"], reason: "left behind" }, "hold-gone")
sessions.delete("hold-gone")
const unguarded = await shell("orch-a", "echo hello")
const keptAfterUnguarded = readLocks(workspaceLockStore).some((lock) => lock.resource === "worker" && lock.holder === "hold-gone")
await a.call("lock_list", {}, "orch-a")
check(
  "a shell command that matches no locked pattern runs no abandoned-lock cleanup",
  unguarded === null && keptAfterUnguarded && !readLocks(workspaceLockStore).some((lock) => lock.resource === "worker"),
)
session("repo-a", "repo")
const repoInstance = await setup("repo")
check(
  "allows a shell command in a workflow checkout that is no workspace",
  (await repoInstance.start("repo-a", { command: "deploy-private-instance" }, "shell")) === null,
)
repoInstance.dispose()
const refuses = (await shell("orch-a", "deploy-private-instance --now")) ?? ""
const refusedSuggestion = suggestionOf(refuses)
check(
  "refuses a locked command while both locks are free",
  refusedSuggestion.includes("lock_take") && ["private instance", "worker"].every((name) => refusedSuggestion.includes(name)),
)
await a.call("lock_take", { resources: ["private instance"], reason: "deploy a" }, "orch-a")
const partialSuggestion = suggestionOf((await shell("orch-a", "deploy-private-instance")) ?? "")
check(
  "still refuses while one of two matched locks is free",
  partialSuggestion.includes("lock_take") && ["private instance", "worker"].every((name) => partialSuggestion.includes(name)),
)
await a.call("lock_take", { resources: ["worker"], reason: "deploy a" }, "orch-a")
check("allows the holder of every matched lock", (await shell("orch-a", "deploy-private-instance")) === null)
check("allows a child under the holder", (await shell("impl-a", "deploy-private-instance")) === null)
const heldRefusal = (await shell("orch-b", "deploy-private-instance")) ?? ""
const heldSuggestion = suggestionOf(heldRefusal)
check(
  "names the holder and the queue command",
  heldSuggestion.includes("lock_request") &&
    ["private instance", "worker"].every((name) => heldSuggestion.includes(name)) &&
    heldRefusal.includes("Held by session orch-a"),
)
await a.call("lock_request", { resources: ["worker"], reason: "deploy b" }, "orch-b")
check("queues a request behind the holder", readLocks(workspaceLockStore).find((lock) => lock.resource === "worker")?.waiters.length === 1)
await a.call("lock_release", { resource: "worker" }, "orch-a")
check(
  "transfers the lock and wakes the waiter",
  prompts.at(-1).sessionID === "orch-b" &&
    prompts.at(-1).text.startsWith("LOCK GRANTED") &&
    readLocks(workspaceLockStore).find((lock) => lock.resource === "worker")?.holder === "orch-b",
)
check("the granted session owns the lock", (await a.call("lock_list", {}, "orch-b")).includes("worker (workspace): session orch-b"))
await a.call("lock_release", { resource: "private instance" }, "orch-a")
await a.call("lock_request", { resources: ["private instance"], reason: "deploy b" }, "orch-b")
check("the granted session runs the command once it holds every match", (await shell("orch-b", "deploy-private-instance")) === null)
await a.call("lock_release", { resource: "worker" }, "orch-b")
await a.call("lock_release", { resource: "private instance" }, "orch-b")

// A waiter whose session ended is dropped when the lock is released.
session("wait-dead", "plan-c")
await a.call("lock_take", { resources: ["worker"], reason: "deploy a" }, "orch-a")
check(
  "queues a second waiter",
  !(await a.call("lock_request", { resources: ["worker"], reason: "deploy c" }, "wait-dead")).startsWith("ERROR") &&
    readLocks(workspaceLockStore).find((lock) => lock.resource === "worker")?.waiters.length === 1,
)
sessions.delete("wait-dead")
await a.call("lock_release", { resource: "worker" }, "orch-a")
check("drops a waiter whose session ended", !readLocks(workspaceLockStore).some((lock) => lock.resource === "worker"))
check("no lock remains after the dead waiter is dropped", (await a.call("lock_list", {}, "orch-a")) === "No resource is locked.")

// A lock whose holder session ended is released, to the first live waiter if any.
session("hold-dead", "plan-c")
await a.call("lock_take", { resources: ["worker"], reason: "deploy c" }, "hold-dead")
await a.call("lock_request", { resources: ["worker"], reason: "deploy b" }, "orch-b")
sessions.delete("hold-dead")
check("grants a dead holder's lock to the first waiter", (await a.call("lock_list", {}, "orch-a")).includes("worker (workspace): session orch-b") && prompts.at(-1).sessionID === "orch-b")
await a.call("lock_release", { resource: "worker" }, "orch-b")
session("hold-archived", "plan-c")
await a.call("lock_take", { resources: ["worker"], reason: "deploy c" }, "hold-archived")
sessions.get("hold-archived").time = { archived: 1 }
await a.call("lock_take", { resources: ["worker"], reason: "deploy a" }, "orch-a")
check("an archived holder's lock is free to take", (await a.call("lock_list", {}, "orch-a")).includes("worker (workspace): session orch-a"))
const deadHolderRefusal = (await shell("orch-a", "deploy-private-instance")) ?? ""
const deadHolderSuggestion = suggestionOf(deadHolderRefusal)
check(
  "a locked command no longer waits for a dead holder",
  deadHolderSuggestion.includes("lock_take") &&
    ["private instance", "worker"].every((name) => deadHolderSuggestion.includes(name)) &&
    !deadHolderRefusal.includes("Held by"),
)
await a.call("lock_release", { resource: "worker" }, "orch-a")

// A machine-wide lock crosses workspaces: one session's global lock refuses its locked command in
// another workspace, and lock_list marks it global.
session("global-holder", "plan-a")
session("other-a", "other")
await a.call("lock_take", { resources: ["machine"], reason: "run the shared machine" }, "global-holder")
const machineRefusal = (await a.start("other-a", { command: "machine-deploy" }, "shell")) ?? ""
check(
  "a global lock refuses its locked command in another workspace's session and shows as global",
  machineRefusal.includes("Held by session global-holder") &&
    ((await a.call("lock_list", {}, "other-a")).includes("machine (global): session global-holder")),
)
await a.call("lock_release", { resource: "machine" }, "global-holder")

// A multi-lock take is all or nothing: one held resource refuses the call and takes nothing else.
session("take-holder", "plan-c")
await a.call("lock_take", { resources: ["worker"], reason: "keep worker" }, "take-holder")
const takeBoth = await a.call("lock_take", { resources: ["site", "worker"], reason: "deploy both" }, "orch-a")
const afterTakeBoth = await a.call("lock_list", {}, "orch-a")
check(
  "a multi-lock take of a free and a held resource takes neither and names the holder",
  takeBoth.startsWith("ERROR") && takeBoth.includes("session take-holder") && !afterTakeBoth.includes("site"),
)
await a.call("lock_release", { resource: "worker" }, "take-holder")

// A request that would close a wait cycle is refused, and nothing of it is queued.
session("cycle-a", "plan-a")
session("cycle-b", "plan-a")
await a.call("lock_take", { resources: ["private instance"], reason: "hold the first lock" }, "cycle-a")
await a.call("lock_take", { resources: ["worker"], reason: "hold the second lock" }, "cycle-b")
await a.call("lock_request", { resources: ["worker"], reason: "wait for the second lock" }, "cycle-a")
const deadlock = await a.call("lock_request", { resources: ["private instance"], reason: "wait for the first lock" }, "cycle-b")
check(
  "refuses a request that would close a wait cycle, naming both sessions and queuing nothing",
  deadlock.startsWith("ERROR") &&
    deadlock.includes("would deadlock") &&
    deadlock.includes("cycle-a") &&
    deadlock.includes("cycle-b") &&
    !readLocks(workspaceLockStore).some((lock) => lock.resource === "private instance" && (lock.waiters ?? []).some((waiter) => waiter.holder === "cycle-b")),
  deadlock,
)

// The refused session releases its lock and its next request joins that queue at the front.
await a.call("lock_release", { resource: "worker" }, "cycle-b")
session("earlier-waiter", "plan-a")
await a.call("lock_request", { resources: ["worker"], reason: "queued before the refused session returns" }, "earlier-waiter")
const rejoined = await a.call("lock_request", { resources: ["private instance", "worker"], reason: "break the cycle and retry" }, "cycle-b")
const workerQueue = readLocks(workspaceLockStore).find((lock) => lock.resource === "worker")?.waiters.map((waiter) => waiter.holder) ?? []
check(
  "a refused session rejoins the front of the queue once it releases its lock",
  !rejoined.startsWith("ERROR") &&
    workerQueue[0] === "cycle-b" &&
    workerQueue.indexOf("earlier-waiter") > 0 &&
    readYields(workspaceLockStore).every((marker) => marker.holder !== "cycle-b"),
  JSON.stringify({ rejoined, workerQueue }),
)
for (const id of ["cycle-a", "cycle-b", "earlier-waiter"]) sessions.delete(id)
await a.call("lock_list", {}, "orch-a")

// lock_wait returns at once with nothing queued, and otherwise when every queued lock is granted.
session("wait-free", "plan-a")
const noQueue = await a.call("lock_wait", {}, "wait-free")
session("wait-holder", "plan-a")
session("wait-queued", "plan-a")
sessions.get("wait-queued").time = { busy: 1, idle: 0 }
await a.call("lock_take", { resources: ["worker"], reason: "hold for the waiter" }, "wait-holder")
await a.call("lock_request", { resources: ["worker"], reason: "wait for the released lock" }, "wait-queued")
const waiting = a.call("lock_wait", {}, "wait-queued")
await new Promise((resolve) => setTimeout(resolve, 100))
await a.call("lock_release", { resource: "worker" }, "wait-holder")
const waited = await waiting
check(
  "lock_wait returns at once with no queue and returns the granted locks after a release",
  noQueue === "You are not queued for any lock." &&
    waited.includes('Locked "worker"') &&
    readLocks(workspaceLockStore).find((lock) => lock.resource === "worker")?.holder === "wait-queued",
  JSON.stringify({ noQueue, waited }),
)
await a.call("lock_release", { resource: "worker" }, "wait-queued")

// A queued child whose ancestor is granted the lock while it waits counts that lock as held.
session("wait-ancestor", "plan-a")
session("wait-child", "plan-a", { parentID: "wait-ancestor" })
session("wait-other", "plan-a")
sessions.get("wait-child").time = { busy: 1, idle: 0 }
await a.call("lock_take", { resources: ["worker"], reason: "hold for the child" }, "wait-other")
await a.call("lock_request", { resources: ["worker"], reason: "ancestor queues first" }, "wait-ancestor")
await a.call("lock_request", { resources: ["worker"], reason: "child queues behind it" }, "wait-child")
const childWaiting = a.call("lock_wait", {}, "wait-child")
await new Promise((resolve) => setTimeout(resolve, 100))
await a.call("lock_release", { resource: "worker" }, "wait-other")
const childWaited = await childWaiting
check(
  "lock_wait counts a lock held by an ancestor as held",
  childWaited.includes("under the lock your ancestor session wait-ancestor holds"),
  childWaited,
)
await a.call("lock_release", { resource: "worker" }, "wait-ancestor")
for (const id of ["wait-free", "wait-holder", "wait-queued", "wait-ancestor", "wait-child", "wait-other"]) sessions.delete(id)
await a.call("lock_list", {}, "orch-a")

// A resource the machine and a workspace both name is an error naming both configuration files.
const collisionConfig = path.join(path.dirname(globalConfig), "collision.json")
writeFileSync(
  collisionConfig,
  JSON.stringify({ resources: ["site"], locked_commands: {}, lock_reminder_minutes: 60, lock_reminder_short_minutes: 15 }),
)
const collided = await setup("plan-a", { config: collisionConfig })
const collision = await collided.call("lock_list", {}, "orch-a")
check(
  "a resource named by both the machine config and a workspace is an error naming both files",
  collision.startsWith("ERROR") && collision.includes("workspace.json") && collision.includes("collision.json"),
)
collided.dispose()

// The user test: one flat queue, independent A and B jobs, the error pause, continue, cancel and
// the manual close. The command reports through a toast and never writes a conversation note.
const stateFile = path.join(root, ".opencode", "coordinator", "user-test", "plan-a.json")
const failureFile = path.join(root, ".opencode", "coordinator", "user-test", "plan-a.failure.json")
const reportFile = path.join(root, "AGENT-INSTRUCTIONS", "PLANS", "plan-a", "user-stories", "report.md")
const runUserTest = async (argument, sessionID = "orch-a") => {
  await a.commands["user-test"].execute({ sessionID, prompt: { text: argument }, delivery: "steer" })
  return emitted.at(-1)?.data?.message ?? ""
}
const testers = () => [...sessions.values()].filter((entry) => entry.agent === "user-tester")
const mergerSession = () => [...sessions.values()].find((entry) => entry.agent === "user-report-merger")
const runState = () => JSON.parse(readFileSync(stateFile, "utf8"))
const runLocks = () => readLocks(workspaceLockStore).filter((lock) => lock.userTest)

// A session outside a workspace receives the failure notice and writes no failure file.
const outsideMessage = await runUserTest("", "repo-a")
check(
  "a user-test failure outside a workspace reaches the toast and writes no failure file",
  outsideMessage.includes("The user test failed: this session is not in a workspace") &&
    emitted.at(-1)?.name === "notice" &&
    !existsSync(failureFile),
  outsideMessage,
)

await a.call("lock_take", { resources: ["site"], reason: "hold the site" }, "orch-b")
await runUserTest("1")
check("a held run lock refuses the user test and takes none", !existsSync(stateFile) && runLocks().length === 0)
check(
  "the refusal's reason is kept for a reader without a terminal",
  existsSync(failureFile) && JSON.parse(readFileSync(failureFile, "utf8")).message.includes("site"),
)
await a.call("lock_release", { resource: "site" }, "orch-b")

await a.call("lock_take", { resources: ["site"], reason: "hold the site" }, "orch-b")
const forceOtherSession = await runUserTest("force", "orch-a")
check(
  "a force start refuses a lock held by another session and transfers nothing",
  forceOtherSession.includes('"site"') &&
    forceOtherSession.includes("session orch-b") &&
    !existsSync(stateFile) &&
    runLocks().length === 0 &&
    readLocks(workspaceLockStore).find((lock) => lock.resource === "site")?.holder === "orch-b",
  forceOtherSession,
)
await a.call("lock_release", { resource: "site" }, "orch-b")

takeLock(workspaceLockStore, { resource: "fleet", holder: "ut-other", plan: "plan-a", reason: "user test ut-other", userTest: "ut-other" })
const forceOtherRun = await runUserTest("force 1", "orch-a")
const otherRunEntry = readLocks(workspaceLockStore).find((lock) => lock.resource === "fleet")
check(
  "a force start refuses a lock held by another run and leaves its entry intact",
  forceOtherRun.includes("user test ut-other") &&
    !existsSync(stateFile) &&
    otherRunEntry?.holder === "ut-other" &&
    otherRunEntry?.userTest === "ut-other",
  forceOtherRun,
)
releaseLock(workspaceLockStore, { resource: "fleet", caller: "ut-other" })

// A plain session in the plan worktree may run it; it needs no workflow role. The first tester's
// turn is interrupted by a message the user types, and its next turn succeeds: the interruption is
// no result, so the run keeps that tester and settles it from the next round.
const notesBeforeRun = notes.length
const permissionsBeforeRun = permissions.length
testerMode = "steer"
const firstRunPending = runUserTest("", "plain-a")
await waitFor(() => {
  if (!existsSync(stateFile)) return false
  const state = runState()
  return (
    steeredID &&
    state.jobs.filter((job) => job.agent === "user-tester").length === 4 &&
    state.jobs.filter((job) => job.agent === "user-tester" && job.status === "done").length === 3 &&
    state.jobs.find((job) => job.id === steeredID)?.status === "running"
  )
}, "the steered tester's only running turn")
contexts.delete(steeredID)
emit({ type: "session.execution.succeeded", data: { sessionID: steeredID } })
const firstRun = await firstRunPending
const firstMerger = mergerSession()
check(
  "the default run runs from a session without a role, settles a steered tester on its next successful round and names the finished report",
  firstRun.includes("finished") &&
    firstRun.includes("AGENT-INSTRUCTIONS/PLANS/plan-a/user-stories/report.md") &&
    testerCloses.includes(steeredID) &&
    firstMerger !== undefined,
  firstRun,
)
check(
  "the user-test command reports through a toast and adds no note",
  emitted.at(-1)?.name === "notice" && emitted.at(-1)?.data?.sessionID === "plain-a" && notes.length === notesBeforeRun,
)
check(
  "the queue starts four detached tester jobs in the plan worktree",
  testers().length === 4 &&
    testers().every((entry) => !entry.parentID) &&
    testers().every((entry) => entry.location.directory === directories["plan-a"]),
)
const firstPrompts = prompts.filter((prompt) => testers().some((entry) => entry.id === prompt.sessionID))
check(
  "the queue runs the first story's A then B before the next story",
  firstPrompts.map((prompt) => (prompt.text.includes("search/find-course") ? "course" : "teacher")).join() ===
    "course,course,teacher,teacher",
)
check(
  "the A and B prompts carry their own story text, the base URL, their report path and their uploadable files",
  firstPrompts.some((prompt) => prompt.text.includes("Goal: find a course by name.") && prompt.text.includes(`Base URL: ${liveBaseUrl}`) && prompt.text.includes("report-A.md")) &&
    firstPrompts.some((prompt) => prompt.text.includes("Run search ai and expect a result.") && prompt.text.includes("report-B.md")) &&
    firstPrompts
      .filter((prompt) => prompt.text.includes("search/find-teacher"))
      .every(
        (prompt) =>
          prompt.text.includes("Files you can upload with tester_browser_upload:\n- session.json") &&
          !prompt.text.includes("already loaded"),
      ) &&
    firstPrompts.filter((prompt) => prompt.text.includes("search/find-course")).every((prompt) => !prompt.text.includes("Files you can upload")),
)
check(
  "each tester session records its story's context files and its run",
  testers()
    .filter((entry) => entry.title?.endsWith("search/find-teacher"))
    .every((entry) => entry.metadata?.userTestContext?.some((file) => file.endsWith("session.json"))) &&
    testers().every((entry) => entry.metadata?.userTestRun && firstRun.includes(entry.metadata.userTestRun)),
)
const merger = mergerSession()
const mergePrompt = prompts.find((prompt) => prompt.sessionID === merger?.id)?.text ?? ""
check("the merger is one detached writer job", merger && !merger.parentID && merger.location.directory === directories["plan-a"])
check(
  "the merger prompt names the report and every report path, relative to the worktree",
  mergePrompt.includes("user-stories/report.md") && mergePrompt.includes("report-A.md") && mergePrompt.includes("report-B.md") && !mergePrompt.includes("A done"),
)
const firstRunId = testers()[0].metadata.userTestRun
check(
  "a finished run deletes its state, releases every lock and closes its browser",
  !existsSync(stateFile) && (await a.call("lock_list", {}, "orch-a")) === "No resource is locked." && runClosers.get(firstRunId)?.closed === true,
)
check(
  "the run starts the tester and the merger without asking for permission",
  permissions.length === permissionsBeforeRun,
)

const beforeFour = testers().length
const twoPairs = await runUserTest("2")
check("N=2 runs four tester jobs at once and names the finished report", twoPairs.includes("finished") && testers().length === beforeFour + 4)
check("a started user test clears the earlier failure", !existsSync(failureFile))
await runUserTest("3")
check("N above max_pairs fails before any session", emitted.at(-1)?.name === "notice" && testers().length === beforeFour + 4)
check("that failure is kept too", JSON.parse(readFileSync(failureFile, "utf8")).message.includes("max_pairs"))

testerMode = "usage"
await runUserTest("1")
const pausedState = runState()
const pausedTesters = pausedState.jobs.filter((job) => job.agent === "user-tester" && job.status === "paused")
check(
  "an error pauses the run and keeps the state, slots and locks, closing no browser",
  pausedState.jobs.filter((job) => job.agent === "user-tester").length === 4 &&
    pausedTesters.length === 2 &&
    pausedTesters.every((job) => Number.isInteger(job.slot)) &&
    pausedTesters.every((job) => !testerCloses.includes(job.id)) &&
    runClosers.get(pausedState.run)?.closed !== true &&
    pausedState.jobs.filter((job) => job.status === "queued").every((job) => job.id === null && (job.agent === "user-report-merger" || job.slot === null)) &&
    pausedState.jobs.find((job) => job.agent === "user-report-merger").status === "queued" &&
    (await a.call("lock_list", {}, "orch-a")).includes("fleet"),
)
check(
  "the run owns its locks under its run identity",
  pausedState.run &&
    !("lockHolder" in pausedState) &&
    !("status" in pausedState) &&
    runLocks().length === 2 &&
    runLocks().every((lock) => lock.holder === pausedState.run && lock.userTest === pausedState.run),
  JSON.stringify(runLocks()),
)
await a.call("lock_release", { resource: "fleet" }, "plain-a")
check("the starting session cannot release a run-owned lock", runLocks().length === 2)
const queuedWaiter = await b.call("lock_request", { resources: ["fleet"], reason: "wait for the run" }, "orch-b")
check("another session queues behind a run-owned lock", queuedWaiter.includes("Queued for") && readLocks(workspaceLockStore).find((lock) => lock.userTest && lock.resource === "fleet")?.waiters.length === 1)
const activeTesters = testers().length
await runUserTest("1")
check("a start refuses while a run is active", testers().length === activeTesters && existsSync(stateFile))

// The user's /tester-close command writes done, closes the browser, ends a busy turn and advances
// the run to its next queued testers without prompting the closed one. A second close is a no-op,
// and a non-tester session is refused.
const closedJob = pausedTesters[0]
sessions.get(closedJob.id).time = { busy: 2, idle: 1 }
const closedPrompts = prompts.filter((prompt) => prompt.sessionID === closedJob.id).length
const beforeClosedTesters = testers().length
testerMode = "succeed"
await a.commands["tester-close"].execute({ sessionID: closedJob.id, prompt: { text: "" }, delivery: "steer" })
await new Promise((resolve) => setTimeout(resolve, 0))
const afterClose = runState().jobs.find((job) => job.id === closedJob.id)
check(
  "the tester-close command writes done, closes the browser, sends the tester no prompt and starts the next queued testers",
  afterClose.status === "done" &&
    afterClose.slot === null &&
    testerCloses.includes(closedJob.id) &&
    testers().length === beforeClosedTesters + 2 &&
    prompts.filter((prompt) => prompt.sessionID === closedJob.id).length === closedPrompts,
  JSON.stringify({ afterClose, started: testers().length - beforeClosedTesters }),
)
check("the tester-close command ends the busy tester's turn", interrupted.includes(closedJob.id))
const interruptions = interrupted.length
await a.commands["tester-close"].execute({ sessionID: closedJob.id, prompt: { text: "" }, delivery: "steer" })
await new Promise((resolve) => setTimeout(resolve, 0))
check("a second close does not interrupt an idle session", interrupted.length === interruptions && runState().jobs.find((job) => job.id === closedJob.id).status === "done")
const beforeRefusedClose = interrupted.length
await a.commands["tester-close"].execute({ sessionID: "orch-a", prompt: { text: "" }, delivery: "steer" })
check("the tester-close command refuses a session that is not a tester", interrupted.length === beforeRefusedClose && runState().jobs.find((job) => job.id === closedJob.id).status === "done")

// The resumed tester's previous round ended failed; its settlement accepts only the round the
// `continue` prompt starts, so the old failure does not pause it again.
const beforeContinue = testers().length
testerMode = "succeed"
const continuedRun = runUserTest("continue", "plain-a")
await waitFor(
  () => prompts.some((prompt) => prompt.sessionID === pausedTesters[1].id && prompt.text === "continue"),
  "the resumed tester's continue prompt",
)
contexts.delete(pausedTesters[1].id)
emit({ type: "session.execution.succeeded", data: { sessionID: pausedTesters[1].id } })
const continued = await continuedRun
check(
  "continue resumes the paused job, settles it from the round after its prompt, finishes the queue and the merger and closes the succeeded tester",
  continued.includes("finished") && testers().length === beforeContinue && prompts.some((prompt) => prompt.text === "continue") && testerCloses.includes(pausedTesters[1].id),
)
check(
  "a finished run releases its locks and grants the first waiter",
  !existsSync(stateFile) &&
    prompts.some((prompt) => prompt.sessionID === "orch-b" && prompt.text.startsWith('LOCK GRANTED: "fleet"')) &&
    (await a.call("lock_list", {}, "orch-a")).includes("fleet (workspace): session orch-b"),
)
check("the waiting session releases the granted lock", (await b.call("lock_release", { resource: "fleet" }, "orch-b")) === 'Released "fleet".')

// A force start transfers the starting session's own locks to the run, names them in the start toast
// and keeps the run release semantics: the starting session cannot release the run entry and the
// release changes nothing. With no lock held, force behaves as a plain start.
testerMode = "usage"
await a.call("lock_take", { resources: ["site", "fleet"], reason: "hold the served instance" }, "orch-a")
const plainOwnHeld = await runUserTest("", "orch-a")
check(
  "a plain start refuses a lock held by the starting session itself",
  plainOwnHeld.includes('"site"') && plainOwnHeld.includes("session orch-a") && !existsSync(stateFile),
  plainOwnHeld,
)
const forceEmittedFrom = emitted.length
await runUserTest("force", "orch-a")
const forceSlice = emitted.slice(forceEmittedFrom).map((entry) => entry.data?.message ?? "").join("\n")
const forcedState = runState()
check(
  "a force start takes the starting session's locks, names them in the start toast and pauses with them run owned",
  forceSlice.includes("Force-taken locks:") &&
    forceSlice.includes('"site" from session orch-a') &&
    forceSlice.includes('"fleet" from session orch-a') &&
    existsSync(stateFile) &&
    runLocks().length === 2 &&
    runLocks().every((lock) => lock.holder === forcedState.run && lock.userTest === forcedState.run),
  forceSlice,
)
const starterRelease = await a.call("lock_release", { resource: "site" }, "orch-a")
check(
  "the session that held a transferred lock cannot release the run entry",
  starterRelease.includes(`user test ${forcedState.run}`) &&
    runLocks().length === 2 &&
    runLocks().every((lock) => lock.holder === forcedState.run),
  starterRelease,
)
await runUserTest("cancel", "orch-a")
check(
  "cancel after a force start deletes the state and releases every lock",
  !existsSync(stateFile) && (await a.call("lock_list", {}, "orch-a")) === "No resource is locked.",
)
testerMode = "succeed"
const plainForceEmittedFrom = emitted.length
const plainForce = await runUserTest("force", "orch-a")
check(
  "a force start with no lock held finishes without naming force-taken locks",
  plainForce.includes("finished") &&
    !emitted.slice(plainForceEmittedFrom).some((entry) => (entry.data?.message ?? "").includes("Force-taken locks:")),
  plainForce,
)

// A paused tester holds its slot and its browser, so a success in the other slot frees it for the
// next queued tester. Closing that paused tester advances the run to the merger.
testerMode = "fail-a"
const beforePausedSlot = testers().length
const slotPaused = await runUserTest("1")
const slotJobs = runState().jobs.filter((job) => job.agent === "user-tester")
const slotPausedJob = slotJobs.find((job) => job.status === "paused")
const slotPrompts = prompts.filter((prompt) => prompt.sessionID === slotPausedJob.id).length
const mergersBeforeClose = [...sessions.values()].filter((entry) => entry.agent === "user-report-merger").length
testerMode = "succeed"
await a.commands["tester-close"].execute({ sessionID: slotPausedJob.id, prompt: { text: "" }, delivery: "steer" })
const mergersAfterClose = [...sessions.values()].filter((entry) => entry.agent === "user-report-merger").length
check(
  "a free slot takes the next queued tester while another tester is paused, and closing that tester advances the run to one merger without prompting it",
  slotPaused.includes("paused") &&
    slotJobs.filter((job) => job.status === "paused").length === 1 &&
    slotJobs.filter((job) => job.status === "done").length === 3 &&
    testers().length === beforePausedSlot + 4 &&
    !existsSync(stateFile) &&
    mergersAfterClose === mergersBeforeClose + 1 &&
    prompts.filter((prompt) => prompt.sessionID === slotPausedJob.id).length === slotPrompts,
)

// A merger that fails is paused like a tester and resumes on continue.
mergeMode = "fail"
await runUserTest("1")
const mergePausedState = runState()
const pausedMerger = mergePausedState.jobs.find((job) => job.agent === "user-report-merger")
check(
  "a failed merger pauses the run with its state and locks",
  pausedMerger.status === "paused" && pausedMerger.id && (await a.call("lock_list", {}, "orch-a")).includes("fleet"),
)
contexts.delete(pausedMerger.id)
mergeMode = "succeed"
const mergerContinue = runUserTest("continue")
await waitFor(
  () => prompts.some((prompt) => prompt.sessionID === pausedMerger.id && prompt.text === "continue"),
  "the resumed merger's continue prompt",
)
emit({ type: "session.execution.succeeded", data: { sessionID: pausedMerger.id } })
const mergerContinued = await mergerContinue
check("continue finishes a paused merger", mergerContinued.includes("finished") && !existsSync(stateFile))

// A tester session that cannot start pauses the run instead of failing it: the state, the locks
// and the queued job stay, and continue drives the queue.
createMode = "fail-tester"
const beforeStartFailure = testers().length
const startFailed = await runUserTest("1")
const pausedByStart = runState()
const pausedByStartLocks = runLocks().length
createMode = "ok"
const resumedStart = await runUserTest("continue")
// A tester whose first prompt fails never got its story: the job goes back to the queue, its
// empty session is archived, and continue starts it again in a new session with the story.
promptMode = "fail-tester-once"
const beforePromptFailure = testers().length
const promptFailed = await runUserTest("1")
const refusedTester = testers().at(beforePromptFailure)
const pausedByPrompt = runState()
const resumedPrompt = await runUserTest("continue")
const storyPromptsForRefused = prompts.filter((prompt) => prompt.sessionID === refusedTester?.id)
check(
  "a session start failure pauses the run and keeps its state and locks, and continue resumes it",
  startFailed.includes("paused") &&
    startFailed.includes("the tester session could not be created") &&
    pausedByStart.jobs
      .filter((job) => job.agent === "user-tester")
      .every((job) => job.status === "queued" && job.id === null && job.slot === null) &&
    pausedByStartLocks === 2 &&
    resumedStart.includes("finished") &&
    testers().length === beforeStartFailure + 4 + 5 &&
    promptFailed.includes("the tester prompt was refused") &&
    pausedByPrompt.jobs.every((job) => job.id !== refusedTester?.id) &&
    pausedByPrompt.jobs.filter((job) => job.agent === "user-tester" && job.status === "queued").length === 4 &&
    refusedTester?.time?.archived === 1 &&
    storyPromptsForRefused.length === 0 &&
    resumedPrompt.includes("finished") &&
    !existsSync(stateFile),
  JSON.stringify({ promptFailed, resumedPrompt, total: testers().length - beforeStartFailure }),
)

testerMode = "usage"
await runUserTest("1")
const cancelState = runState()
const cancelIDs = cancelState.jobs.filter((job) => job.status === "running" || job.status === "paused").map((job) => job.id)
const closes = []
for (const id of cancelIDs) registerBrowserCloser(id, async () => closes.push(id))
registerBrowserCloser(closedJob.id, async () => closes.push(closedJob.id))
registerBrowserCloser("other-session", async () => closes.push("other-session"))
await runUserTest("cancel", "plain-a")
check(
  "cancel interrupts every running or paused tester and the merger, closes its testers' and run's browsers and no other session's, releases the locks and deletes the state",
  cancelIDs.every((id) => interrupted.includes(id)) &&
    cancelIDs.every((id) => closes.includes(id)) &&
    !closes.includes(closedJob.id) &&
    !closes.includes("other-session") &&
    runClosers.get(cancelState.run)?.closed === true &&
    !existsSync(stateFile) &&
    (await a.call("lock_list", {}, "orch-a")) === "No resource is locked.",
)
await runUserTest("cancel")
check("cancel refuses when no run is active", !existsSync(stateFile))

const configFile = "AGENT-INSTRUCTIONS/LOCAL/user-test.json"
const writeConfig = (floor) =>
  write(configFile, JSON.stringify({ base_url: liveBaseUrl, max_pairs: 2, min_free_gib: floor, locks: ["site", "fleet"] }))

// A paused tester holds its slot, so a run with queued testers and no free slot starts nothing and
// stays paused below the floor. Closing the paused testers frees their slots, so the next continue
// tries a queued tester and fails the run below the floor. A run that cannot start its first tester
// fails at once.
writeConfig(0.0001)
await runUserTest("1")
const queuedPaused = runState()
check("a paused run can keep queued testers", queuedPaused.jobs.some((job) => job.agent === "user-tester" && job.status === "queued"))
writeConfig(1_000_000_000)
const floorContinue = runUserTest("continue")
await waitFor(
  () =>
    existsSync(stateFile) &&
    runState().jobs.filter((job) => job.agent === "user-tester" && job.status === "running").length === 2,
  "the resumed testers' turns",
)
for (const job of runState().jobs.filter((job) => job.agent === "user-tester" && job.status === "running")) {
  emit({ type: "session.execution.failed", data: { sessionID: job.id } })
}
await floorContinue
check(
  "a paused run whose slots are all held by paused testers stays paused below the memory floor",
  existsSync(stateFile) &&
    runLocks().length === 2 &&
    runState().jobs.filter((job) => job.agent === "user-tester" && job.status === "paused").length === 2 &&
    runClosers.get(queuedPaused.run)?.closed !== true,
)
// Closing one paused tester frees its slot, and the close drives the queued tester below the
// memory floor, which fails the run rather than leaving it paused.
const [floorPaused] = runState().jobs.filter((job) => job.agent === "user-tester" && job.status === "paused")
await a.commands["tester-close"].execute({ sessionID: floorPaused.id, prompt: { text: "" }, delivery: "steer" })
check(
  "a close that frees a slot for a queued tester below the memory floor fails the run, closes its browser and releases its locks",
  !existsSync(stateFile) && runLocks().length === 0 && runClosers.get(queuedPaused.run)?.closed === true,
)
writeConfig(0.0001)
await runUserTest("2")
const pausedOnly = runState()
const pausedOnlyJobs = pausedOnly.jobs.filter((job) => job.agent === "user-tester" && job.status === "paused")
const interruptedOnly = pausedOnlyJobs[0]
const mergersBeforeDriver = [...sessions.values()].filter((entry) => entry.agent === "user-report-merger").length
contexts.set(interruptedOnly.id, [
  { type: "assistant", content: [{ type: "text", text: "The user typed a new message." }] },
  { type: "idle", outcome: "interrupted" },
])
for (const job of pausedOnlyJobs.slice(1)) contexts.delete(job.id)
const drivenContinue = runUserTest("continue")
await waitFor(
  () =>
    existsSync(stateFile) &&
    runState().jobs.filter((job) => job.agent === "user-tester" && job.status === "running").length === 4,
  "the resumed testers' turns",
)
for (const job of pausedOnlyJobs.slice(1)) {
  emit({ type: "session.execution.succeeded", data: { sessionID: job.id } })
}
await waitFor(() => {
  const state = runState()
  return (
    state.jobs.filter((job) => job.agent === "user-tester" && job.status === "done").length === 3 &&
    state.jobs.filter((job) => job.agent === "user-tester" && job.status === "running").length === 1
  )
}, "the driven run to wait on one tester")
await a.commands["tester-close"].execute({ sessionID: interruptedOnly.id, prompt: { text: "" }, delivery: "steer" })
const drivenResult = await drivenContinue
const mergersAfterDriver = [...sessions.values()].filter((entry) => entry.agent === "user-report-merger").length
check(
  "a paused run can have no queued tester, and a close while the run is driven advances it through exactly one merger",
  !pausedOnly.jobs.some((job) => job.agent === "user-tester" && job.status === "queued") &&
    drivenResult.includes("finished") &&
    !existsSync(stateFile) &&
    mergersAfterDriver === mergersBeforeDriver + 1,
)

writeConfig(1_000_000_000)
await runUserTest("1")
check(
  "a run below the memory floor with no tester running fails, releases its locks and leaves no state",
  !existsSync(stateFile) && !(await a.call("lock_list", {}, "orch-a")).includes("fleet"),
)

// A CLI-only run takes exactly the locks its configuration lists and puts the commands in the
// tester prompt instead of a base URL. An empty locks list takes no resource.
write(configFile, JSON.stringify({ max_pairs: 1, min_free_gib: 0.0001, locks: [], cli: ["cargo test"], cli_timeout_ms: 5000 }))
testerMode = "usage"
const beforeCliRun = testers().length
const cliPausedRun = await runUserTest("1")
const cliState = runState()
const cliPrompts = prompts.filter((prompt) => testers().slice(beforeCliRun).some((entry) => entry.id === prompt.sessionID))
check(
  "a CLI-only run takes exactly its configured locks and its tester prompt carries the commands without a base URL",
  cliPausedRun.includes("paused") &&
    cliState.locks.length === 0 &&
    cliPrompts.length === 2 &&
    cliPrompts.every(
      (prompt) =>
        !prompt.text.includes("Base URL:") && prompt.text.includes("You may run these CLI commands with tester_cli:\n- cargo test"),
    ) &&
    !readLocks(workspaceLockStore).some((lock) => lock.userTest && lock.resource === "fleet"),
  JSON.stringify({ cliPausedRun, locks: cliState.locks }),
)
await runUserTest("cancel")
testerMode = "succeed"
writeConfig(0.0001)

// An unreachable base URL refuses the run before any state or lock exists, and the reason lands
// in the plan failure file. The live address then starts a run again, and cancel clears it.
const deadServer = createServer((request, response) => response.end("ok"))
await new Promise((resolve) => deadServer.listen(0, "127.0.0.1", resolve))
const deadBaseUrl = `http://127.0.0.1:${deadServer.address().port}`
await new Promise((resolve) => deadServer.close(resolve))
write(configFile, JSON.stringify({ base_url: deadBaseUrl, max_pairs: 2, min_free_gib: 0.0001, locks: ["site", "fleet"] }))
await runUserTest("1")
const refusalMessage = existsSync(failureFile) ? JSON.parse(readFileSync(failureFile, "utf8")).message : ""
check(
  "an unreachable base URL refuses the user test with no run state, no run lock and the reason in the failure file",
  !existsSync(stateFile) && runLocks().length === 0 && refusalMessage.includes("does not answer") && refusalMessage.includes(deadBaseUrl),
  refusalMessage,
)
writeConfig(0.0001)
testerMode = "usage"
await runUserTest("1")
const restartedState = existsSync(stateFile)
await runUserTest("cancel")
check(
  "the live base URL starts a run again after the refusal, and cancel clears it",
  restartedState && !existsSync(stateFile) && runLocks().length === 0,
)
testerMode = "succeed"
writeConfig(0.0001)

// A run whose process restarted with a tester job marked `running` settles it from that session's
// last round: continue watches it, starts the queued testers and runs the merger.
testerMode = "succeed"
const restartJobs = userTestJobs(storyPairs(root, "plan-a"))
restartJobs[0].id = "restarted-a"
restartJobs[0].status = "running"
restartJobs[0].slot = 0
sessions.set("restarted-a", {
  id: "restarted-a",
  agent: "user-tester",
  location: { directory: directories["plan-a"] },
  title: "User test A: search/find-course",
})
writeFileSync(
  stateFile,
  JSON.stringify({
    run: "ut-restart",
    plan: "plan-a",
    worktree: directories["plan-a"],
    holder: "plain-a",
    started: new Date().toISOString(),
    locks: [],
    n: 1,
    jobs: restartJobs,
  }),
)
const firstStoryJobs = () => testers().filter((entry) => entry.title === "User test A: search/find-course").length
const restartedA = firstStoryJobs()
const restartedInstance = await setup("plan-a")
await restartedInstance.commands["user-test"].execute({ sessionID: "plain-a", prompt: { text: "continue" }, delivery: "steer" })
const restartedRun = emitted.at(-1)?.data?.message ?? ""
check(
  "continue drives a run whose jobs were left running by a restart",
  restartedRun.includes("finished") && !existsSync(stateFile) && firstStoryJobs() === restartedA,
)
restartedInstance.dispose()

// The /orchestrators dialog's methods.
sessions.get("orch-a").time = { busy: 20, idle: 10 }
sessions.get("orch-b").time = { busy: 10, idle: 20 }
const laterArm = { ...arm, first: { plan: "plan-a", phase: "A4" } }
check("arms a later overlap of the same plans as its own pair", (await a.call("hold_arm", laterArm, coordinator)).startsWith("Armed plan-a-A4+plan-b-B1"))
check("refuses the orchestrators list outside the workspace root", (await rpc.captured.handlers.orchestrators({ directory: directories["plan-a"] })).message.startsWith("run /orchestrators from the workspace root"))
check("refuses an orchestrator action outside the workspace root", (await rpc.captured.handlers.orchestratorAction({ directory: directories["plan-a"], sessionID: "orch-a", action: "unlink" })).message.includes("run /orchestrators from the workspace root"))
const listed = await rpc.captured.handlers.orchestrators({ directory: root })
const rowA = listed.orchestrators.find((row) => row.plan === "plan-a")
check("lists every linked orchestrator", listed.orchestrators.map((row) => row.plan).sort().join() === "plan-a,plan-b,plan-c", listed.message)
check("shows whether an orchestrator runs and its hold", rowA?.running === true && rowA.hold === "held before A4 in plan-a-A4+plan-b-B1" && listed.orchestrators.find((row) => row.plan === "plan-b").running === false)
const action = (sessionID, name) => rpc.captured.handlers.orchestratorAction({ directory: root, sessionID, action: name })
check("interrupts an orchestrator", (await action("orch-a", "interrupt")).message === "Interrupted the plan-a orchestrator." && interrupted.at(-1) === "orch-a")
check("keeps a plan in an armed pair linked", readLinks(root).linked["orch-a"] === "plan-a" && (await action("orch-a", "unlink")).message.startsWith("The unlink failed"))
await a.call("hold_release", { pair: "plan-a-A4+plan-b-B1" }, coordinator)
emit({ type: "session.created", data: { sessionID: "impl-a4", parentID: "orch-a", agent: "phase-implementer", title: "Implement phase A4", metadata: { phase: "A4" } } })
await settle()
check("refuses a phase whose implementer already started", (await a.call("hold_arm", laterArm, coordinator)).startsWith("ERROR") && readHolds(root).length === 0)
check("unlinks an orchestrator", (await action("orch-c", "unlink")).message === "Unlinked the plan-c orchestrator." && !readLinks(root).linked["orch-c"])
check("an unlinked session cannot be acted on", (await action("orch-c", "archive")).message.startsWith("The archive failed"))
await a.commands["coordinator-link"].execute({ sessionID: "orch-c" })
check("archives and unlinks an orchestrator", (await action("orch-c", "archive")).message === "Archived and unlinked the plan-c orchestrator." && sessions.get("orch-c").time.archived && !readLinks(root).linked["orch-c"])

// A reload in the middle of a round keeps the reports collected so far.
childRound("adv-2", "phase-advancer", verdict)
await settle(() => readInbox(root, "plan-a").pending.some((line) => line.includes("adv-2")))
a.dispose()
const reloaded = await setup("plan-a")
const reloadFed = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > reloadFed)
const afterReload = feedsFrom("plan-a").at(-1).text
check("a reloaded instance sends the report collected before the reload", afterReload.includes('Report from phase-advancer "adv-2" (succeeded)'))
const reloadFeeds = feedsFrom("plan-a").length
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-a" } })
await settle(() => feedsFrom("plan-a").length > reloadFeeds)
check("a sent report is not sent again", !prompts.at(-1).text.includes("adv-2"))

// A compacted coordinator receives each linked plan again.
const toolOnly = { type: "assistant", content: [{ type: "tool", id: "t", name: "read" }] }
contexts.set("orch-a", [
  ...Array.from({ length: 12 }, (_, index) => [{ type: "user", text: `question ${index}` }, toolOnly, { type: "assistant", content: [{ type: "text", text: `answer ${index}` }] }]).flat(),
  { type: "idle", outcome: "succeeded" },
])
const notesBefore = notes.length
emit({ type: "session.compaction.ended", data: { sessionID: coordinator } })
await settle()
const refreshes = notes.slice(notesBefore).filter((entry) => entry.sessionID === coordinator && entry.text.startsWith("REFRESH after compaction"))
check("each linked plan's worktree refreshes the compacted coordinator", refreshes.map((entry) => entry.text.split("\n")[0].split(": ")[1].split(" ")[0]).sort().join() === "plan-a,plan-b")
const refreshA = refreshes.find((entry) => entry.text.includes("REFRESH after compaction: plan-a"))?.text ?? ""
check("a refresh carries the whole full plan", refreshA.includes("Full plan of plan-a") && refreshA.includes("| A3 | Work | active | standard | - |"))
check("a refresh carries the last 20 text messages and no tool result", refreshA.includes("The orchestrator's last 20 messages:\n\nUser: question 2\n\nOrchestrator: answer 2") && refreshA.includes("Orchestrator: answer 11") && !refreshA.includes("question 1\n"))
emit({ type: "session.compaction.ended", data: { sessionID: "orch-a" } })
await settle()
check("an orchestrator's own compaction sends no refresh", notes.length === notesBefore + 2)

writeFileSync(holdsFile(root), JSON.stringify({ pairs: [{ pair: "x", leading: "plan-a", reason: "r", channel: false, sides: [{ plan: "plan-a", phase: "A3" }] }] }))
check("a malformed hold file fails loudly", (await reloaded.call("phase_subagent", { phase: "A3" }, "orch-a")).startsWith("ERROR"))

// A closed plan leaves the coordinator: at its worktree's next round end, or when an instance loads
// in a worktree whose plan is already archived.
writeFileSync(holdsFile(root), JSON.stringify({ pairs: [] }))
const archive = (plan) => {
  mkdirSync(path.join(root, "AGENT-INSTRUCTIONS/PLANS/archive"), { recursive: true })
  renameSync(path.join(root, "AGENT-INSTRUCTIONS/PLANS", plan), path.join(root, "AGENT-INSTRUCTIONS/PLANS/archive", plan))
}
archive("plan-b")
emit({ type: "session.execution.succeeded", data: { sessionID: "orch-b" } })
await settle()
check("a round end in an archived plan unlinks it", !readLinks(root).linked["orch-b"] && prompts.at(-1).text.includes("plan-b"))
session("orch-c2", "plan-c")
await reloaded.commands["coordinator-link"].execute({ sessionID: "orch-c2" })
archive("plan-c")
const closedInstance = await setup("plan-c")
check("an instance loading in an archived plan's worktree unlinks it", !readLinks(root).linked["orch-c2"] && prompts.at(-1).text.includes("plan-c"))
closedInstance.dispose()

reloaded.dispose()
b.dispose()
report()
