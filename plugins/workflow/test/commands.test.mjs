// Verify phase_new, /plan, /release and /shadow-plan.
import { existsSync, mkdirSync, mkdtempSync, readFileSync, symlinkSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { checker, gitIn } from "../../test-support/harness.mjs"
import plugin from "../index.js"
import { createPlan } from "../workspace.js"
import { harness, workspace } from "./fixtures.mjs"

const { check, report } = checker()

const roots = { main: workspace() }
const { ctx, captured } = harness(roots.main, { workspaces: [roots.main] })
await plugin.setup(ctx)

const phaseTool = captured.tools[0]
const created = await phaseTool.execute(
  { plan: "demo", id: "P1", title: "Wire the thing" },
  { sessionID: "s7", messageID: "m1", id: "t1" },
)
const phaseFile = path.join(roots.main, "AGENT-INSTRUCTIONS/PLANS/demo/phases/P1-wire-the-thing.md")
check("phase_new writes the phase document", readFileSync(phaseFile, "utf8").includes("## Phase P1 - Wire the thing"))
check("phase_new asks for edit permission on the target", captured.asserted.at(-1)?.resources.includes(phaseFile))

let duplicateThrew = false
try {
  await phaseTool.execute({ plan: "demo", id: "P1", title: "Wire the thing" }, { sessionID: "s7", messageID: "m2", id: "t2" })
} catch {
  duplicateThrew = true
}
check("phase_new refuses to overwrite an existing phase", duplicateThrew)

const refusesPhase = async (input) => {
  try {
    await phaseTool.execute(input, { sessionID: "s7", messageID: "m3", id: "t3" })
    return false
  } catch {
    return true
  }
}
check(
  "phase_new refuses a plan or id that is not one path segment, a missing plan and an empty title slug",
  (await refusesPhase({ plan: "../x", id: "P2", title: "T" })) &&
    (await refusesPhase({ plan: "demo", id: "a/b", title: "T" })) &&
    (await refusesPhase({ plan: "nope", id: "P2", title: "T" })) &&
    (await refusesPhase({ plan: "demo", id: "P2", title: "!!!" })),
)

// A workspace root with a project repository, the integration branch's worktree and the plan
// templates, for /plan-new and the /plan move.
const git = (cwd, ...args) => gitIn(cwd)(...args)
const space = mkdtempSync(path.join(tmpdir(), "wf-space-"))
const seed = path.join(space, "seed")
mkdirSync(seed)
git(seed, "init", "-q", "-b", "main")
writeFileSync(path.join(seed, "app.py"), "print(1)\n")
git(seed, "add", "app.py")
git(seed, "commit", "-q", "-m", "start")
git(space, "clone", "-q", "--bare", seed, "project.git")
const templates = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "..", "..", "instructions", "PLANNING", "plan-templates")
for (const name of ["full-plan.md", "scope.md", "handoff.md"].flatMap((file) => [file, `shadow/${file}`])) {
  const target = path.join(space, "AGENT-INSTRUCTIONS", "PLANNING", "plan-templates", name)
  mkdirSync(path.dirname(target), { recursive: true })
  writeFileSync(target, readFileSync(path.join(templates, name), "utf8"))
}
writeFileSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANNING", "README.md"), "planning\n")
for (const folder of ["archive", "shared"]) mkdirSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", folder), { recursive: true })
mkdirSync(path.join(space, "AGENT-INSTRUCTIONS", "LOCAL"), { recursive: true })
writeFileSync(
  path.join(space, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"),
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
const modelsFile = path.join(space, "AGENT-INSTRUCTIONS", "LOCAL", "models.json")
const sessionModels = {
  plan: { model: "prov/plan-model", variant: "high" },
  release: { model: "prov/team/release-model" },
  "shadow-implementer": { model: "prov/shadow-model", variant: "low" },
}
writeFileSync(modelsFile, JSON.stringify({ agents: {}, sessions: sessionModels }))
writeFileSync(path.join(space, ".gitignore"), "project.git/\nplan-*/\n")
git(space, "init", "-q", "-b", "workflow-root")
git(space, "config", "user.email", "test@example.com")
git(space, "config", "user.name", "Test")
git(space, "add", "AGENT-INSTRUCTIONS", ".gitignore")
git(space, "commit", "-q", "-m", "seed")

const spaced = harness(space)
await plugin.setup(spaced.ctx)
const planNew = (name) => spaced.captured.rpc.planNew({ directory: space, name })
const made = await planNew("plan-x")
check("plan-new creates the plan folder", existsSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "plan-x", "full-plan.md")), made.message)
check("plan-new commits the new plan folder at once", git(space, "log", "-1", "--format=%s") === "Create plan plan-x")
check("plan-new branches from the integration branch", git(path.join(space, "project.git"), "rev-parse", "plan-x") === git(path.join(space, "project.git"), "rev-parse", "main"))
check("plan-new checks the branch out in a worktree in the root", git(path.join(space, "plan-x"), "symbolic-ref", "--short", "HEAD") === "plan-x")
check("plan-new links the worktree through the setup script", readFileSync(path.join(space, "plan-x", "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"), "utf8").includes("main"))
const newPlan = (file) => readFileSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "plan-x", file), "utf8")
check("plan-new writes the starting files from the templates", newPlan("full-plan.md").startsWith("# plan-x\n") && newPlan("full-plan.md").includes("**Review debt:** 0\n\n| Phase | Title | Status | Gate level | Points |") && newPlan("handoff.md").includes("## Learned rules") && newPlan("scope.md").includes("`plan-x`"))
check("plan-new refuses an existing plan", !(await planNew("plan-x")).message.startsWith("Created"))
check("plan-new refuses a reserved name", !(await planNew("shared")).message.startsWith("Created"))
check("plan-new refuses an invalid branch name", !(await planNew("bad..name")).message.startsWith("Created"))
check("plan-new refuses a directory outside a workspace", !(await spaced.captured.rpc.planNew({ directory: tmpdir(), name: "y" })).message.startsWith("Created"))
git(path.join(space, "project.git"), "branch", "plan-stale")
const staleBranch = await planNew("plan-stale")
check(
  "plan-new refuses an existing branch name and creates nothing",
  staleBranch.message.includes("branch plan-stale already exists") &&
    !existsSync(path.join(space, "plan-stale")) &&
    !existsSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "plan-stale")),
)
const brokenWorkflow = mkdtempSync(path.join(tmpdir(), "wf-broken-"))
mkdirSync(path.join(brokenWorkflow, "setup"), { recursive: true })
writeFileSync(path.join(brokenWorkflow, "setup", "setup-workspace.py"), "import sys\nsys.exit(1)\n")
const setupFailed = await createPlan(space, "plan-broken", brokenWorkflow).then(
  () => null,
  (error) => error.message,
)
check(
  "plan-new removes the worktree and branch when the setup script fails",
  setupFailed?.startsWith("setup-workspace.py could not link the worktree") &&
    !existsSync(path.join(space, "plan-broken")) &&
    git(path.join(space, "project.git"), "branch", "--list", "plan-broken") === "",
)

const planCommand = spaced.captured.commands.find((command) => command.name === "plan")
const releaseCommand = spaced.captured.commands.find((command) => command.name === "release")
const prompts = spaced.captured.prompts
const last = () => prompts.at(-1)
const runCommand = async (command, sessionID, text) => {
  try {
    await command.execute({ sessionID, prompt: { text }, delivery: "steer" })
    return null
  } catch (error) {
    return error.message
  }
}
const lastNotice = () => spaced.captured.events.filter((event) => event.name === "notice").at(-1)?.data.message ?? ""

check(
  "/plan without a name opens the plan picker",
  await (async () => {
    const result = await runCommand(planCommand, "p1", "")
    const event = spaced.captured.events.at(-1)
    return result === null && event?.name === "pickPlan" && event.data.action === "plan" && event.data.plans.join() === "plan-x" && !prompts.length
  })(),
)
const unknownPlan = await runCommand(planCommand, "p1", "plan-y")
check("/plan with an unknown plan reports a toast", unknownPlan === null && lastNotice().startsWith("/plan failed:") && !spaced.captured.created && !prompts.length)
const planned = await runCommand(planCommand, "p1", "plan-x build the thing")
check(
  "/plan in the root starts a new session in the plan's worktree",
  planned === null && spaced.captured.created === 1 && last().sessionID === "new-1" && spaced.captured.directories.get("new-1") === path.join(space, "plan-x"),
)
check("/plan sends the rest of the words to the new session", last().text === "Act as plan orchestrator for this repository. Your procedure is injected into this session. This plan: build the thing")
check("/plan records the plan role on the new session and leaves the root chat alone", spaced.captured.metadata.get("new-1")?.workflowRole === "plan" && !spaced.captured.metadata.get("p1"))
check("/plan opens the new session", spaced.captured.events.at(-1)?.name === "started" && spaced.captured.events.at(-1).data.sessionID === "new-1" && spaced.captured.events.at(-1).data.from === "p1")
check("/plan's new session runs on the workspace's plan model", JSON.stringify(spaced.captured.models.get("new-1")) === JSON.stringify({ providerID: "prov", id: "plan-model", variant: "high" }))
const secondPlan = await runCommand(planCommand, "new-1", "more")
check("/plan refuses a session that already runs a role with a toast", secondPlan === null && spaced.captured.created === 1 && lastNotice().startsWith("/plan failed:"))
spaced.captured.directories.set("p2", path.join(space, "plan-x"))
const here = await runCommand(planCommand, "p2", "more")
check("/plan in a plan's worktree runs in the session", here === null && spaced.captured.created === 1 && last().sessionID === "p2" && last().text === "Act as plan orchestrator for this repository. Your procedure is injected into this session. This plan: more")
spaced.captured.directories.set("p3", space)
spaced.captured.agents.set("p3", "coordinator")
const coord = await runCommand(planCommand, "p3", "plan-x")
check("/plan refuses the coordinator with a toast", coord === null && spaced.captured.created === 1 && lastNotice().startsWith("/plan failed:"))
spaced.captured.directories.set("p3s", path.join(space, "plan-x"))
spaced.captured.metadata.set("p3s", { shadowOrchestrator: true })
const shadowChat = await runCommand(releaseCommand, "p3s", "")
check("/release refuses a shadow orchestrator's session with a toast", shadowChat === null && lastNotice().startsWith("/release failed:") && !spaced.captured.metadata.get("p3s")?.workflowRole)

const mainTree = path.join(space, "main")
git(path.join(space, "project.git"), "worktree", "add", "-q", "../main", "main")
symlinkSync(path.join(space, "AGENT-INSTRUCTIONS"), path.join(mainTree, "AGENT-INSTRUCTIONS"))
spaced.captured.directories.set("p4", mainTree)
const fromMain = await runCommand(planCommand, "p4", "plan-x")
check(
  "/plan in the integration worktree starts a new session in the plan's worktree",
  fromMain === null && spaced.captured.created === 2 && last().sessionID === "new-2" && spaced.captured.directories.get("new-2") === path.join(space, "plan-x"),
)

spaced.captured.directories.set("p5", space)
const releasePicker = await runCommand(releaseCommand, "p5", "")
check(
  "/release without a name opens the release picker",
  releasePicker === null && spaced.captured.events.at(-1)?.name === "pickPlan" && spaced.captured.events.at(-1).data.action === "release",
)
const released = await runCommand(releaseCommand, "p5", "plan-x close it")
check(
  "/release from the root starts a new session in the plan's worktree",
  released === null && spaced.captured.created === 3 && last().sessionID === "new-3" && spaced.captured.directories.get("new-3") === path.join(space, "plan-x"),
)
check("/release sends its words to the new session", last().text === "Act as release orchestrator. close it")
check("/release records the release role on the new session", spaced.captured.metadata.get("new-3")?.workflowRole === "release")
spaced.captured.directories.set("p6", path.join(space, "plan-x"))
const releaseHere = await runCommand(releaseCommand, "p6", "")
check("/release in a plan's worktree runs in the session", releaseHere === null && spaced.captured.created === 3 && last().sessionID === "p6")

check(
  "registers no user-test model command",
  spaced.captured.commands.every((command) => command.name !== "user-test"),
)
spaced.captured.directories.set("p7", mainTree)
const hotfix = await runCommand(releaseCommand, "p7", "")
check(
  "/release in the integration worktree starts a hotfix session there",
  hotfix === null && spaced.captured.created === 4 && last().sessionID === "new-4" && spaced.captured.directories.get("new-4") === mainTree && spaced.captured.metadata.get("new-4")?.workflowRole === "release",
)
check("a hotfix runs on the release model, whose id keeps its slashes", JSON.stringify(spaced.captured.models.get("new-4")) === JSON.stringify({ providerID: "prov", id: "team/release-model" }))
const otherTree = path.join(space, "other")
git(path.join(space, "project.git"), "worktree", "add", "-q", "-b", "other", "../other", "main")
symlinkSync(path.join(space, "AGENT-INSTRUCTIONS"), path.join(otherTree, "AGENT-INSTRUCTIONS"))
spaced.captured.directories.set("p8", otherTree)
const random = await runCommand(releaseCommand, "p8", "")
check("/release refuses a worktree that is neither with a toast", random === null && lastNotice().startsWith("/release failed:") && spaced.captured.created === 4)

// /shadow-plan: the filled one-phase templates, the workspace's own fence, and the working session.
writeFileSync(path.join(space, "AGENT-INSTRUCTIONS", "LOCAL", "shadow-scope.md"), "## This workspace's shadow plan rules\n\nNever edit TODO.md.\n")
const eventsBeforeShadow = spaced.captured.events.length
const shadowMade = await spaced.captured.rpc.planNew({ directory: space, name: "shadow-x", kind: "shadow" })
const shadowPlan = (file) => readFileSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "shadow-x", file), "utf8")
check("shadow-plan creates the plan and its session", existsSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "shadow-x", "full-plan.md")), shadowMade.message)
check("shadow-plan writes one active cleanup phase", /\| S1 \| [^|]+ \| active \|/.test(shadowPlan("full-plan.md")) && shadowPlan("full-plan.md").startsWith("# shadow-x\n"))
check("shadow-plan appends the workspace's own fence to the scope", shadowPlan("scope.md").includes("`shadow-x`") && shadowPlan("scope.md").trimEnd().endsWith("Never edit TODO.md."))
check(
  "shadow-plan opens a shadow implementer session in the worktree",
  shadowMade.sessionID === `new-${spaced.captured.created}` &&
    spaced.captured.directories.get(shadowMade.sessionID) === path.join(space, "shadow-x") &&
    spaced.captured.metadata.get(shadowMade.sessionID)?.workflowRole === "shadow-implementer" &&
    !spaced.captured.events.slice(eventsBeforeShadow).some((event) => event.name === "started"),
)
check("shadow-plan's session runs on the shadow model", JSON.stringify(spaced.captured.models.get(`new-${spaced.captured.created}`)) === JSON.stringify({ providerID: "prov", id: "shadow-model", variant: "low" }))
writeFileSync(modelsFile, JSON.stringify({ agents: {}, sessions: { plan: sessionModels.plan, release: sessionModels.release } }))
const noShadowModel = await spaced.captured.rpc.planNew({ directory: space, name: "shadow-y", kind: "shadow" })
check(
  "shadow-plan without a shadow implementer model fails before creating anything",
  !noShadowModel.message.startsWith("Created") && !existsSync(path.join(space, "shadow-y")) && !existsSync(path.join(space, "AGENT-INSTRUCTIONS", "PLANS", "shadow-y")),
)
writeFileSync(modelsFile, JSON.stringify({ agents: {}, sessions: { release: sessionModels.release } }))
spaced.captured.directories.set("p9", space)
const createdBefore = spaced.captured.created
const noPlanModel = await runCommand(planCommand, "p9", "plan-x")
check("/plan without a plan model reports a toast", noPlanModel === null && spaced.captured.created === createdBefore && lastNotice().startsWith("/plan failed:"))
writeFileSync(modelsFile, JSON.stringify({ agents: {}, sessions: { ...sessionModels, plan: { model: "no-provider" } } }))
check(
  "a model without a provider reports a toast",
  (await runCommand(planCommand, "p9", "plan-x")) === null &&
    spaced.captured.created === createdBefore &&
    lastNotice().startsWith("/plan failed:"),
)
check("shadow-plan refuses an unknown kind", !(await spaced.captured.rpc.planNew({ directory: space, name: "z", kind: "other" })).message.startsWith("Created"))
writeFileSync(modelsFile, JSON.stringify({ agents: {}, sessions: { default: { model: "prov/default-model", variant: "low" } } }))
spaced.captured.directories.set("p10", space)
const createdBeforeDefault = spaced.captured.created
const defaulted = await runCommand(planCommand, "p10", "plan-x")
check(
  "a role with no named entry runs on the default entry",
  defaulted === null &&
    spaced.captured.created === createdBeforeDefault + 1 &&
    JSON.stringify(spaced.captured.models.get(`new-${spaced.captured.created}`)) ===
      JSON.stringify({ providerID: "prov", id: "default-model", variant: "low" }),
)

const workflowRoot = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "..", "..")
const realBindings = JSON.parse(readFileSync(path.join(workflowRoot, "plugins/workflow/bindings.default.json"), "utf8"))
const orchestratorFile = readFileSync(path.join(workflowRoot, "instructions/PLANNING/PLAN-ORCHESTRATOR.md"), "utf8")
const shadowFile = readFileSync(path.join(workflowRoot, "instructions/PLANNING/SHADOW.md"), "utf8")
const commandBody = readFileSync(path.join(workflowRoot, "commands/plan.md"), "utf8")
check(
  "the plan and shadow orchestrators take their procedures from the bindings map, and the plan command carries only its trigger",
  realBindings.roles.plan[0].file === "AGENT-INSTRUCTIONS/PLANNING/PLAN-ORCHESTRATOR.md" &&
    realBindings.roles["shadow-orchestrator"][0].file === "AGENT-INSTRUCTIONS/PLANNING/SHADOW.md" &&
    orchestratorFile.includes("**Start.**") &&
    orchestratorFile.includes("**User stories and the user test.**") &&
    shadowFile.startsWith("# SHADOW.md") &&
    commandBody.includes("Act as plan orchestrator for this repository. Your procedure is injected into this session. This plan: $ARGUMENTS") &&
    !["**Start.**", "**Subagents.**", "**Before every implementer**", "**User stories and the user test.**"].some((text) => commandBody.includes(text)),
)

report()
