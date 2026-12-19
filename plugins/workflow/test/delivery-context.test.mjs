// Verify instruction delivery, tool hiding, workspace registration and the hold on workflow material.
import { execFileSync } from "node:child_process"
import { mkdirSync, symlinkSync, writeFileSync } from "node:fs"
import path from "node:path"

import { checker } from "../../test-support/harness.mjs"
import plugin, {
  entriesFor,
  hiddenBuildTools,
  isPathPrefix,
  isWorkflowPath,
  renderCommand,
  renderPhase,
  selectSections,
  splitSections,
  workflowWorkspace,
} from "../index.js"
import { workflowNotice } from "../../shared/notify.js"
import { RULES, TEMPLATE, fakeWorkflowWorkspace, harness, workspace } from "./fixtures.mjs"

const { check, report } = checker()

const roots = {
  main: workspace(),
  other: workspace(),
}

const { ctx, captured } = harness(roots.main, { workspaces: [roots.main] })
await plugin.setup(ctx)
check("setup registers a context hook", typeof captured.hook === "function")
check("setup registers one tool", captured.tools.length === 1 && captured.tools[0].name === "phase_new")
await workflowNotice(roots.main, "notice-test", "hello")
check(
  "the workflow notice channel is registered for the location",
  captured.events.some((event) => event.name === "notice" && event.data.sessionID === "notice-test" && event.data.message === "hello"),
)
const run = async (sessionID, agent, directory = roots.main, tools = {}) => {
  const event = { sessionID, agent, system: [], messages: [], tools: { ...tools }, options: {} }
  const previous = ctx.session.get
  ctx.session.get = async () => ({ location: { directory } })
  await captured.hook(event)
  ctx.session.get = previous
  return event
}

const hideRoot = await run("hide-root", "build", roots.main, {
  hold_arm: {},
  lock_take: {},
  phase_subagent: {},
  tester_browser_text: {},
  tester_cli: {},
})
check(
  "hides the root build tools and the tester tools",
  !hideRoot.tools.hold_arm &&
    hideRoot.tools.lock_take &&
    !hideRoot.tools.phase_subagent &&
    !hideRoot.tools.tester_browser_text &&
    !hideRoot.tools.tester_cli,
)
await ctx.storage.set("role/hide-plan", "plan")
const hidePlan = await run("hide-plan", "build", roots.main, { hold_arm: {}, channel_send: {}, phase_subagent: {}, tester_browser_text: {}, tester_cli: {} })
check(
  "hides only the hold tools and the tester tools from a plan orchestrator",
  !hidePlan.tools.hold_arm &&
    hidePlan.tools.channel_send &&
    hidePlan.tools.phase_subagent &&
    !hidePlan.tools.tester_browser_text &&
    !hidePlan.tools.tester_cli,
)
await ctx.storage.set("role/hide-release", "release")
const hideRelease = await run("hide-release", "build", roots.main, { hold_arm: {}, channel_send: {}, phase_new: {}, lock_take: {}, tester_cli: {} })
check(
  "hides the hold, channel and tester tools from a release, phase tools stand",
  !hideRelease.tools.hold_arm &&
    !hideRelease.tools.channel_send &&
    hideRelease.tools.phase_new &&
    hideRelease.tools.lock_take &&
    !hideRelease.tools.tester_cli,
)
await ctx.storage.set("role/hide-shadow", "shadow-implementer")
const hideShadow = await run("hide-shadow", "build", roots.main, {
  hold_arm: {},
  channel_send: {},
  phase_new: {},
  lock_take: {},
  tester_cli: {},
})
check(
  "a shadow implementer build session hides the coordination tools and the tester tools",
  hiddenBuildTools("shadow-implementer") === hiddenBuildTools() &&
    !hideShadow.tools.hold_arm &&
    !hideShadow.tools.channel_send &&
    !hideShadow.tools.phase_new &&
    hideShadow.tools.lock_take &&
    !hideShadow.tools.tester_cli,
)
const shadowOrch = harness(roots.main)
await plugin.setup(shadowOrch.ctx)
shadowOrch.captured.metadata.set("so", { shadowOrchestrator: true })
const shadowOrchEvent = {
  sessionID: "so",
  agent: "build",
  system: [],
  messages: [],
  tools: { hold_arm: {}, channel_send: {}, phase_subagent: {}, phase_new: {}, lock_take: {}, tester_cli: {} },
  options: {},
}
await shadowOrch.captured.hook(shadowOrchEvent)
check(
  "a shadow orchestrator build session hides the coordination and implementer tools but keeps phase_new",
  !shadowOrchEvent.tools.hold_arm &&
    !shadowOrchEvent.tools.channel_send &&
    !shadowOrchEvent.tools.phase_subagent &&
    shadowOrchEvent.tools.phase_new &&
    shadowOrchEvent.tools.lock_take &&
    !shadowOrchEvent.tools.tester_cli,
)
const hideTester = await run("hide-tester", "user-tester", roots.main, { tester_browser_text: {}, tester_cli: {} })
check("keeps the tester tools for a tester", hideTester.tools.tester_browser_text && hideTester.tools.tester_cli)
mkdirSync(path.join(roots.main, ".opencode", "agents"), { recursive: true })
writeFileSync(
  path.join(roots.main, ".opencode", "agents", "ops-scout.md"),
  [
    "---",
    "description: Scout",
    "mode: subagent",
    "tools:",
    "  execute: false",
    "  subagent_foreground: false",
    "permissions:",
    '  - action: read',
    '    resource: "*"',
    "    effect: allow",
    "---",
    "",
  ].join("\n"),
)
const hideScout = await run("hide-scout", "ops-scout", roots.main, {
  execute: {},
  subagent_foreground: {},
  read: {},
  tester_browser_text: {},
})
check(
  "hides a stamped agent's tools and Code Mode from the request's tool list",
  !hideScout.tools.execute && !hideScout.tools.subagent_foreground && hideScout.tools.read && !hideScout.tools.tester_browser_text,
)

const implemented = await run("s1", "phase-implementer")
const injected = implemented.system.map((part) => part.text).join("\n")
check("injects the requested sections", injected.includes("method zero") && injected.includes("method three"))
check("omits sections that were not requested", !injected.includes("domain one") && !injected.includes("domain two"))
check("injects a whole file when no sections are named", injected.includes("verification rules"))
check("injects the scope of the branch's plan", injected.includes("<!-- role-context: AGENT-INSTRUCTIONS/PLANS/demo/scope.md -->\ncurrent scope"))
check("marks the source of each part", injected.includes("<!-- role-context: AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md -->"))
const brokenRoot = workspace()
writeFileSync(path.join(brokenRoot, "AGENT-INSTRUCTIONS/BUILDING/BROKEN.md"), "text <!-- open\n")
const broken = harness(brokenRoot, {
  agents: { build: [{ file: "AGENT-INSTRUCTIONS/BUILDING/BROKEN.md" }] },
})
await plugin.setup(broken.ctx)
let unterminatedThrew = false
let unterminatedNamed = false
try {
  await broken.captured.hook({ sessionID: "broken", agent: "build", system: [], messages: [], tools: {}, options: {} })
} catch (error) {
  unterminatedThrew = true
  unterminatedNamed = /BROKEN\.md: unterminated HTML comment/.test(error.message)
}
check("an unterminated comment in an entry fails naming its file", unterminatedThrew && unterminatedNamed)
let commandUnterminatedThrew = false
let commandUnterminatedNamed = false
try {
  renderCommand("Act <!-- open", "go", "commands/plan.md")
} catch (error) {
  commandUnterminatedThrew = true
  commandUnterminatedNamed = error.message === "commands/plan.md: unterminated HTML comment"
}
check("an unterminated comment in a command body fails naming its file", commandUnterminatedThrew && commandUnterminatedNamed)
execFileSync("git", ["-C", roots.other, "checkout", "-q", "-b", "no-plan"])
const planless = harness(roots.other)
await plugin.setup(planless.ctx)
const planlessEvent = { sessionID: "s-np", agent: "phase-implementer", system: [], messages: [], tools: {}, options: {} }
await planless.captured.hook(planlessEvent)
const planlessText = planlessEvent.system.map((part) => part.text).join("\n")
check("a branch without a plan folder gets no plan files", planlessText.includes("method zero") && !planlessText.includes("current scope"))

const judge = await run("s2", "finding-judge")
check("an agent with no entries gets no context", judge.system.length === 0)

const unknown = await run("s3", "seam-scout")
check("an agent absent from the matrix gets no context", unknown.system.length === 0)

const outsider = await run("s4", "phase-implementer", roots.other)
check("a workspace outside the bindings gets no context", outsider.system.length === 0)

const beforeMove = await run("s-move", "phase-implementer", roots.main)
const afterMove = await run("s-move", "phase-implementer", roots.other)
check("a moved session follows its new directory", beforeMove.system.length > 0 && afterMove.system.length === 0)

// Check that a workspace registered while the service runs takes effect on the next request.
const late = harness(roots.main, { workspaces: [] })
await plugin.setup(late.ctx)
const before = await (async () => {
  const event = { sessionID: "s-late", agent: "phase-implementer", system: [], messages: [], tools: {}, options: {} }
  await late.captured.hook(event)
  return event.system.length
})()
check("an unregistered workspace gets nothing", before === 0)
writeFileSync(
  path.join(roots.main, "bindings.json"),
  JSON.stringify({ workspaces: [roots.main] }),
)
const after = await (async () => {
  const event = { sessionID: "s-late", agent: "phase-implementer", system: [], messages: [], tools: {}, options: {} }
  await late.captured.hook(event)
  return event.system.length
})()
check("a workspace registered while running is picked up without a restart", after > 0)

// Check that an edit reaches a fresh session at once, but a snapshotted one only on reload.
const snapRoot = workspace()
const snap = harness(snapRoot, {
  agents: { build: [{ file: "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md", sections: ["0"] }] },
})
await plugin.setup(snap.ctx)
const snapRun = async (sessionID) => {
  const event = { sessionID, agent: "build", system: [], messages: [], tools: {}, options: {} }
  await snap.captured.hook(event)
  return event.system.map((part) => part.text).join("\n")
}
const initial = await snapRun("snap-a")
await snapRun("snap-other")
check("a session snapshots the injected text", initial.includes("method zero"))
snap.ctx.session.get = async () => ({ location: { directory: snapRoot } })
writeFileSync(path.join(snapRoot, "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md"), "# Rules\n\n## 0. Changed\n\nnew method\n")
check("an edit does not change an existing session's prefix", (await snapRun("snap-a")).includes("method zero"))
check("a fresh session reads the edited file", (await snapRun("snap-b")).includes("new method"))
check("no skill reload happened on ordinary requests", snap.captured.skillReloads === 0)
const reloadCommand = snap.captured.commands.find((command) => command.name === "workflow-reload")
check("registers /workflow-reload", typeof reloadCommand?.execute === "function")
await reloadCommand.execute({ sessionID: "snap-a" })
check("/workflow-reload reloads the skill registry once", snap.captured.skillReloads === 1)
check("/workflow-reload updates the existing session", (await snapRun("snap-a")).includes("new method"))
check("/workflow-reload leaves every other session's snapshot alone", (await snapRun("snap-other")).includes("method zero"))

// Check that a rebuilt core assembly does not reach a session holding a context snapshot.
const coreRun = async (sessionID, coreText, tools) => {
  const event = { sessionID, agent: "build", system: [{ type: "text", text: coreText }], messages: [], tools: { ...tools }, options: {} }
  await snap.captured.hook(event)
  return event
}
const coreTextOf = (event) => event.system.map((part) => part.text).join("\n")
const snapHeld = await coreRun("snap-core", "core zero", { alpha: { description: "alpha zero", input: {} } })
check(
  "a session snapshots the assembled system text and tool definitions",
  coreTextOf(snapHeld).includes("core zero") && snapHeld.tools.alpha?.description === "alpha zero",
)
const rebuilt = await coreRun("snap-core", "core one", {
  alpha: { description: "alpha one", input: {} },
  beta: { description: "beta", input: {} },
})
check(
  "a rebuilt core assembly does not reach a snapshotted session",
  coreTextOf(rebuilt).includes("core zero") &&
    !coreTextOf(rebuilt).includes("core one") &&
    rebuilt.tools.alpha?.description === "alpha zero" &&
    !rebuilt.tools.beta,
)
const fresh = await coreRun("snap-fresh", "core one", { alpha: { description: "alpha one", input: {} } })
check(
  "a session without a snapshot reads the rebuilt assembly",
  coreTextOf(fresh).includes("core one") && fresh.tools.alpha?.description === "alpha one",
)
await reloadCommand.execute({ sessionID: "snap-core" })
const reloaded = await coreRun("snap-core", "core two", { alpha: { description: "alpha two", input: {} } })
check(
  "/workflow-reload rebaselines the assembled text and tool definitions",
  coreTextOf(reloaded).includes("core two") && reloaded.tools.alpha?.description === "alpha two",
)

let missingThrew = false
const missing = harness(roots.main, {
  agents: { "phase-implementer": [{ file: "AGENT-INSTRUCTIONS/BUILDING/NOPE.md" }] },
})
await plugin.setup(missing.ctx)
try {
  await missing.captured.hook({
    sessionID: "s5",
    agent: "phase-implementer",
    system: [],
    messages: [],
    tools: {},
    options: {},
  })
} catch {
  missingThrew = true
}
check("a missing required file fails loudly", missingThrew)

const optional = harness(roots.main, {
  agents: { "phase-implementer": [{ file: "AGENT-INSTRUCTIONS/BUILDING/NOPE.md", optional: true }] },
})
await plugin.setup(optional.ctx)
const optionalEvent = { sessionID: "s6", agent: "phase-implementer", system: [], messages: [], tools: {}, options: {} }
await optional.captured.hook(optionalEvent)
check("a missing optional file is skipped", optionalEvent.system.length === 0)

mkdirSync(path.join(roots.main, "AGENT-INSTRUCTIONS", "LOCAL"), { recursive: true })
writeFileSync(path.join(roots.main, "AGENT-INSTRUCTIONS", "LOCAL", "emptied.md"), "\n")
const emptied = harness(roots.main, {
  agents: { "phase-implementer": [{ file: "AGENT-INSTRUCTIONS/LOCAL/emptied.md", optional: true, sections: ["1"] }] },
})
await plugin.setup(emptied.ctx)
const emptiedEvent = { sessionID: "s6e", agent: "phase-implementer", system: [], messages: [], tools: {}, options: {} }
await emptied.captured.hook(emptiedEvent)
check("an emptied slot injects nothing, even where sections are selected", emptiedEvent.system.length === 0)

// Check that a workflow command marks its session for role file delivery.
const roled = harness(roots.main, {
  bindings: {
    agents: { build: [{ file: "AGENT-INSTRUCTIONS/PLANS/{plan}/scope.md" }] },
    roles: {
      release: [
        { file: "AGENT-INSTRUCTIONS/PLANS/{plan}/scope.md" },
        { file: "AGENT-INSTRUCTIONS/BUILDING/VERIFICATION-COMMITS-DEPLOY.md" },
      ],
    },
  },
})
await plugin.setup(roled.ctx)
// A release runs in a worktree, not in the workspace root.
const releaseTree = path.join(roots.main, "main")
mkdirSync(releaseTree, { recursive: true })
symlinkSync(path.join(roots.main, "AGENT-INSTRUCTIONS"), path.join(releaseTree, "AGENT-INSTRUCTIONS"))
roled.captured.directories.set("r1", releaseTree)
const release = roled.captured.commands.find((command) => command.name === "release")
check("registers the workflow commands", release?.description === "Release")
const ask = async (sessionID) => {
  const event = { sessionID, agent: "build", system: [], messages: [], tools: {}, options: {} }
  await roled.captured.hook(event)
  return event.system.map((part) => part.text).join("\n")
}
check("a plain session gets no role files", !(await ask("r1")).includes("verification rules"))
await release.execute({ sessionID: "r1", prompt: { text: "for plan x" }, delivery: "steer" })
check("the command sends its prompt with the arguments", roled.captured.prompts.at(-1)?.text === "Act as release orchestrator. for plan x")
const roleText = await ask("r1")
check("a marked session gets the role files", roleText.includes("verification rules"))
check("a file the agent already gets is not repeated", roleText.split("current scope").length === 2)

const skill = roled.captured.skills.find((entry) => entry.id === "debugging")
check("a skill carries its guidance and the shared text", skill?.content.includes("Follow the loop.") && skill.content.includes("debugging loop text"))

// Check that instruction edits are held until the my-workflow skill is loaded.
const edit = async (sessionID, file) => {
  const event = { sessionID, action: "edit", resources: [file], effect: "allow" }
  await roled.captured.evaluate(event)
  return event
}
const held = await edit("e1", path.join(roots.main, "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md"))
check("holds an instruction edit before the skill is loaded", held.effect === "deny" && /my-workflow/.test(held.message))
check("leaves plan files editable", (await edit("e1", path.join(roots.main, "AGENT-INSTRUCTIONS/PLANS/x/full-plan.md"))).effect === "allow")
check("leaves user-story files editable", (await edit("e1", path.join(roots.main, "AGENT-INSTRUCTIONS/USER-STORIES/archive/plan-x/B.md"))).effect === "allow")
check("holds an edit named through the root's real folder", await isWorkflowPath("/r/AGENT-INSTRUCTIONS/LOCAL/gates.md", "/r/plan-a", "/w", "/r"))
check(
  "leaves workspace user-story files editable",
  !(await isWorkflowPath("/r/AGENT-INSTRUCTIONS/USER-STORIES/archive/plan-x/B.md", "/r/plan-a", "/w", "/r")),
)
check("leaves product files editable", (await edit("e1", path.join(roots.main, "src/app.py"))).effect === "allow")
roled.captured.messages.push({
  type: "assistant",
  content: [{ type: "tool", name: "skill", state: { status: "completed", input: { id: "my-workflow" } } }],
})
check("allows the edit once the model has loaded the skill", (await edit("e1", path.join(roots.main, "AGENTS.md"))).effect === "allow")
check("allows the edit in a session whose user attached the skill", (await (async () => {
  roled.captured.messages.splice(0, roled.captured.messages.length, { type: "skill", skill: "my-workflow" })
  return edit("e2", path.join(roots.main, "AGENTS.md"))
})()).effect === "allow")

check("orders entries star, agent, role", entriesFor({ agents: { "*": [{ file: "a" }], x: [{ file: "b" }] }, roles: { r: [{ file: "c" }] } }, "x", "r").map((e) => e.file).join() === "a,b,c")
check("appends arguments when the body names no place", renderCommand("Body", "extra") === "Body\n\nextra")
const fake = fakeWorkflowWorkspace()
const fakeRoot = await workflowWorkspace(path.join(fake.root, "main"))
check(
  "treats the workflow checkout's instructions as workflow material",
  await isWorkflowPath(path.join(fake.root, "main", "instructions", "README.md"), fake.root, fakeRoot),
)
check(
  "leaves the workflow checkout's user-story files editable",
  !(await isWorkflowPath(
    path.join(fake.root, "AGENT-INSTRUCTIONS", "USER-STORIES", "archive", "plan-x", "B.md"),
    fake.root,
    fakeRoot,
  )),
)
check(
  "holds a workflow checkout file and spares one its Git ignores",
  (await isWorkflowPath(path.join(fake.root, "main", "plugins", "x.js"), fake.root, fakeRoot)) &&
    !(await isWorkflowPath(path.join(fake.root, "main", "node_modules", "x.js"), fake.root, fakeRoot)),
)
check(
  "holds another worktree's file and spares an unrelated clone",
  (await isWorkflowPath(path.join(fake.root, "plan-a", "plugins", "x.js"), fake.root, fakeRoot)) &&
    !(await isWorkflowPath(path.join(fake.clone, "plugins", "x.js"), fake.root, fakeRoot)),
)

const sections = splitSections(RULES)
check("splits numbered sections", ["0", "1", "2", "3"].every((id) => sections.sections.has(id)))
check("keeps the preamble out of the sections", sections.preamble.includes("# Rules"))
check("selects in the requested order", selectSections(RULES, ["3", "0"]).indexOf("method three") < selectSections(RULES, ["3", "0"]).indexOf("method zero"))
let unknownSectionThrew = false
try {
  selectSections(RULES, ["9"], "rules")
} catch {
  unknownSectionThrew = true
}
check("an unknown section fails loudly", unknownSectionThrew)
check("selects a section by its title too", selectSections(RULES, ["code style"]).includes("method three"))
let unknownTitleThrew = false
try {
  selectSections(RULES, ["no such section"], "rules")
} catch {
  unknownTitleThrew = true
}
check("an unknown title fails loudly", unknownTitleThrew)

check("matches whole path segments", isPathPrefix(["/a", "b"], ["/a", "b", "c"]) && !isPathPrefix(["/a", "b"], ["/a", "bc"]))
check("renders the product skeleton by default", renderPhase(TEMPLATE, { id: "P1", title: "Thing" }).includes("**Scope:**"))
check("renders the experiment skeleton on request", renderPhase(TEMPLATE, { id: "E1", title: "Thing", kind: "experiment" }).includes("**Question:**"))
check("substitutes the id and title", renderPhase(TEMPLATE, { id: "P1", title: "Thing" }).includes("## Phase P1 - Thing"))

const commentedRoot = workspace()
writeFileSync(
  path.join(commentedRoot, "AGENT-INSTRUCTIONS/BUILDING/COMMENTED.md"),
  "kept before <!-- entry note --> kept after\n",
)
const commented = harness(commentedRoot, {
  agents: { build: [{ file: "AGENT-INSTRUCTIONS/BUILDING/COMMENTED.md" }] },
})
await plugin.setup(commented.ctx)
const commentedEvent = { sessionID: "commented", agent: "build", system: [], messages: [], tools: {}, options: {} }
await commented.captured.hook(commentedEvent)
const commentedText = commentedEvent.system.map((part) => part.text).join("\n")
const entryStripped =
  !commentedText.includes("entry note") &&
  commentedText.includes("kept before") &&
  commentedText.includes("kept after") &&
  commentedText.includes("<!-- role-context: AGENT-INSTRUCTIONS/BUILDING/COMMENTED.md -->")
const firstSkill = roled.captured.skills.find((entry) => entry.id === "debugging")
const skillWorkflowRoot = path.resolve(path.dirname(firstSkill.path), "..", "..")
writeFileSync(path.join(skillWorkflowRoot, "instructions/BUILDING/DEBUGGING.md"), "debugging loop text <!-- skill note -->\n")
const skillsBefore = roled.captured.skills.length
await plugin.setup(roled.ctx)
const strippedSkill = roled.captured.skills.slice(skillsBefore).find((entry) => entry.id === "debugging")
const skillStripped =
  strippedSkill?.content.includes("debugging loop text") &&
  !strippedSkill?.content.includes("skill note") &&
  strippedSkill?.content.includes("<!-- skill-source: instructions/BUILDING/DEBUGGING.md -->")
const commandStripped = renderCommand("Act <!-- command note --> $ARGUMENTS", "go", "commands/plan.md") === "Act  go"
const literalRendered = renderCommand(
  "Act `<!-- partial: id -->` and `<!-- open` <!-- command note -->\n```\n<!-- partial: id -->\n```\n$ARGUMENTS",
  "go",
  "commands/plan.md",
)
const literalKept =
  literalRendered.includes("`<!-- partial: id -->`") &&
  literalRendered.includes("`<!-- open`") &&
  literalRendered.includes("```\n<!-- partial: id -->\n```") &&
  !literalRendered.includes("command note") &&
  literalRendered.endsWith("go")
check(
  "delivered entry, skill and command text strip prose HTML comments and keep literal examples",
  entryStripped && skillStripped && commandStripped && literalKept,
)

report()
