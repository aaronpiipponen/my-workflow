// Verify the workflow plugin against a mock OpenCode context.
import { execFileSync } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, symlinkSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { checker, gitIn, mockContext, waitFor } from "../../test-support/harness.mjs"
import plugin, {
  commitRoot,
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
import { paragraphHash, paragraphs, readRecord, recordMarkdown, writeRecord } from "../humanized.js"
import { workflowNotice } from "../../shared/notify.js"

const { check, report } = checker()
const humanizedTool = path.resolve(
  path.dirname(new URL(import.meta.url).pathname),
  "..",
  "..",
  "..",
  "instructions",
  "TOOLS",
  "humanized",
)

const RULES = [
  "# Rules",
  "",
  "## 0. The one rule",
  "",
  "method zero",
  "",
  "## 1. What this repo is",
  "",
  "domain one",
  "",
  "## 2. Hard invariants",
  "",
  "domain two",
  "",
  "## 3. Code style",
  "",
  "method three",
  "",
].join("\n")

const TEMPLATE = [
  "# Phase template",
  "",
  "```markdown",
  "## Phase <id> - <short title>",
  "",
  "**Scope:** <exact boundary>.",
  "```",
  "",
  "## Experiment brief variant",
  "",
  "```markdown",
  "## Phase <id> - <short title>",
  "",
  "**Question:** <the one question>.",
  "```",
  "",
].join("\n")

// A Git checkout on branch `demo`, the plan whose folder holds the scope.
function workspace(shape = {}) {
  const root = mkdtempSync(path.join(tmpdir(), "wf-"))
  const files = {
    "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md": RULES,
    "AGENT-INSTRUCTIONS/BUILDING/VERIFICATION-COMMITS-DEPLOY.md": "verification rules\n",
    "AGENT-INSTRUCTIONS/PLANS/demo/full-plan.md": "# demo\n",
    "AGENT-INSTRUCTIONS/PLANS/demo/scope.md": "current scope\n",
    "AGENT-INSTRUCTIONS/PLANNING/phase-template.md": TEMPLATE,
    "AGENT-INSTRUCTIONS/LOCAL/workspace.json": JSON.stringify({
      integration: "main",
      docs_root: "docs",
      docs_private: "docs/private",
      commit_every_rounds: 1,
      resources: [],
      lock_reminder_minutes: 60,
      lock_reminder_short_minutes: 15,
      approval_gate: { words: ["go", "start"], scratch: "/tmp/scratch", shell: ["\\bgit\\s+commit\\b"] },
    }),
    ...shape,
  }
  for (const [relative, text] of Object.entries(files)) {
    const file = path.join(root, relative)
    mkdirSync(path.dirname(file), { recursive: true })
    writeFileSync(file, text)
  }
  execFileSync("git", ["-C", root, "init", "-q", "-b", "demo"])
  return root
}

// Build a workflow repository with one skill and one command, beside its workspace.
function workflowRepo() {
  const root = mkdtempSync(path.join(tmpdir(), "wf-repo-"))
  const files = {
    "instructions/BUILDING/DEBUGGING.md": "debugging loop text\n",
    "skills/debugging/SKILL.md":
      "---\nname: Debugging\ndescription: Diagnose bugs.\nsource: instructions/BUILDING/DEBUGGING.md\n---\n\nFollow the loop.\n",
    "commands/release.md": "---\ndescription: Release\nworktree: plan\n---\n\nAct as release orchestrator. $ARGUMENTS\n",
    "commands/plan.md": "---\ndescription: Plan\nworktree: plan\n---\n\nAct as plan orchestrator. This plan: $ARGUMENTS\n",
    // Links each worktree's `AGENT-INSTRUCTIONS` to the root, the part of the real setup script a
    // new plan needs; the real script also registers the workspace in the workflow repository.
    "setup/setup-workspace.py": [
      "import os, sys",
      "from pathlib import Path",
      "root = Path(sys.argv[1])",
      "for tree in root.iterdir():",
      "    link = tree / 'AGENT-INSTRUCTIONS'",
      "    if (tree / '.git').is_file() and not link.exists():",
      "        link.symlink_to(root / 'AGENT-INSTRUCTIONS')",
      "",
    ].join("\n"),
  }
  for (const [relative, text] of Object.entries(files)) {
    const file = path.join(root, relative)
    mkdirSync(path.dirname(file), { recursive: true })
    writeFileSync(file, text)
  }
  return root
}

// A workflow workspace: a bare `project.git` with two checkouts, and an unrelated plain clone.
function fakeWorkflowWorkspace() {
  const base = mkdtempSync(path.join(tmpdir(), "wf-workspace-"))
  const seed = path.join(base, "seed")
  mkdirSync(path.join(seed, "plugins"), { recursive: true })
  mkdirSync(path.join(seed, "instructions"), { recursive: true })
  writeFileSync(path.join(seed, "plugins", "x.js"), "export {}\n")
  writeFileSync(path.join(seed, "instructions", "README.md"), "# instructions\n")
  writeFileSync(path.join(seed, ".gitignore"), "node_modules/\n")
  const git = gitIn(seed)
  git("init", "-q", "-b", "main")
  git("add", "-A")
  git("commit", "-q", "-m", "seed")
  const root = path.join(base, "workspace")
  mkdirSync(root)
  const project = path.join(root, "project.git")
  execFileSync("git", ["clone", "-q", "--bare", seed, project])
  execFileSync("git", ["-C", project, "worktree", "add", "-q", path.join(root, "main"), "main"])
  execFileSync("git", ["-C", project, "worktree", "add", "-q", "-b", "plan-a", path.join(root, "plan-a"), "main"])
  const clone = path.join(base, "clone")
  execFileSync("git", ["clone", "-q", seed, clone])
  return { root, clone }
}

function harness(root, { workspaces = [root], agents, bindings } = {}) {
  const defaults = bindings ?? {
    agents: {
      "phase-implementer": [
        { file: "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md", sections: ["0", "3"] },
        { file: "AGENT-INSTRUCTIONS/BUILDING/VERIFICATION-COMMITS-DEPLOY.md" },
        { file: "AGENT-INSTRUCTIONS/PLANS/{plan}/scope.md", optional: true },
      ],
      "phase-advancer": [{ file: "AGENT-INSTRUCTIONS/BUILDING/MISSING.md" }],
      "finding-judge": [],
      ...agents,
    },
  }
  const defaultsFile = path.join(root, "bindings.default.json")
  const localFile = path.join(root, "bindings.json")
  writeFileSync(defaultsFile, JSON.stringify(defaults))
  writeFileSync(localFile, JSON.stringify({ workspaces }))

  const captured = {
    hook: null,
    prompt: null,
    tools: [],
    commands: [],
    messages: [],
    directories: new Map(),
    agents: new Map(),
    metadata: new Map(),
    models: new Map(),
    created: 0,
    moves: [],
  }
  const directories = captured.directories
  const mock = mockContext({
    directory: root,
    options: { bindings: localFile, defaults: defaultsFile, workflow: workflowRepo() },
    session: {
      get: async ({ sessionID }) => ({
        location: { directory: directories.get(sessionID) ?? root },
        agent: captured.agents.get(sessionID) ?? "build",
        metadata: captured.metadata.get(sessionID) ?? {},
      }),
      update: async ({ sessionID, metadata }) => captured.metadata.set(sessionID, metadata),
      create: async (input) => {
        captured.created += 1
        const id = `new-${captured.created}`
        captured.directories.set(id, input.location?.directory ?? root)
        captured.agents.set(id, input.agent ?? "build")
        captured.metadata.set(id, input.metadata ?? {})
        captured.models.set(id, input.model)
        return { id }
      },
      context: async () => captured.messages,
      hook: async (name, callback) => {
        if (name === "context") captured.hook = callback
        if (name === "prompt") captured.prompt = callback
        return { dispose: async () => {} }
      },
    },
    tool: { onAdd: (tool) => captured.tools.push(tool) },
    command: { onAdd: (command) => captured.commands.push(command) },
  })
  mock.sessions.session.move = async ({ sessionID, directory }) => {
    captured.moves.push({ sessionID, directory })
    directories.set(sessionID, directory)
  }
  captured.asserted = mock.permission.asserted
  captured.skills = mock.skill.skills
  captured.prompts = mock.sessions.calls.prompts
  captured.notes = mock.sessions.calls.notes
  captured.events = mock.rpc.captured.events
  Object.defineProperties(captured, {
    rpc: { get: () => mock.rpc.captured.handlers, configurable: true },
    toolBefore: { get: () => mock.tools.hooks["execute.before"], configurable: true },
    evaluate: { get: () => mock.permission.hooks.evaluate, configurable: true },
    skillReloads: { get: () => mock.skill.reloads, configurable: true },
  })
  return { ctx: mock.ctx, captured, emit: mock.event.emit }
}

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
})
check(
  "hides the root build tools and the visual browser tools",
  !hideRoot.tools.hold_arm &&
    hideRoot.tools.lock_take &&
    !hideRoot.tools.phase_subagent &&
    !hideRoot.tools.tester_browser_text,
)
await ctx.storage.set("role/hide-plan", "plan")
const hidePlan = await run("hide-plan", "build", roots.main, { hold_arm: {}, channel_send: {}, phase_subagent: {}, tester_browser_text: {} })
check(
  "hides only the hold tools and the removed test tool from a plan orchestrator",
  !hidePlan.tools.hold_arm && hidePlan.tools.channel_send && hidePlan.tools.phase_subagent && !hidePlan.tools.tester_browser_text,
)
await ctx.storage.set("role/hide-release", "release")
const hideRelease = await run("hide-release", "build", roots.main, { hold_arm: {}, channel_send: {}, phase_new: {}, lock_take: {} })
check(
  "hides the hold, channel and planning tools from a release",
  !hideRelease.tools.hold_arm && !hideRelease.tools.channel_send && !hideRelease.tools.phase_new && hideRelease.tools.lock_take,
)
await ctx.storage.set("role/hide-shadow", "shadow-implementer")
const hideShadow = await run("hide-shadow", "build", roots.main, {
  hold_arm: {},
  channel_send: {},
  phase_new: {},
  lock_take: {},
})
check(
  "a shadow implementer build session hides the coordination tools",
  hiddenBuildTools("shadow-implementer") === hiddenBuildTools() &&
    !hideShadow.tools.hold_arm &&
    !hideShadow.tools.channel_send &&
    !hideShadow.tools.phase_new &&
    hideShadow.tools.lock_take,
)
const hideTester = await run("hide-tester", "user-tester", roots.main, { tester_browser_text: {} })
check("keeps the visual browser tools for a tester", hideTester.tools.tester_browser_text)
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

const evaluate = async (sessionID, command, directory = roots.main) => {
  const event = { sessionID, action: "shell", resources: [command], effect: "allow" }
  const previous = ctx.session.get
  ctx.session.get = async () => ({ location: { directory } })
  await captured.evaluate(event)
  ctx.session.get = previous
  return event
}

// A shadow implementer's edits and changing commands wait for the person's approval word, which
// lasts until their next message; scratch files and probing commands do not wait.
{
  const gated = harness(roots.main)
  await plugin.setup(gated.ctx)
  gated.captured.metadata.set("si", { shadowWorkingSession: true })
  const ask = async (action, resource) => {
    const event = { sessionID: "si", action, resources: [resource], effect: "allow" }
    await gated.captured.evaluate(event)
    return event.effect
  }
  const say = (text, metadata) => gated.captured.prompt({ sessionID: "si", messageID: "m", prompt: { text }, metadata, delivery: "steer" })
  await say("ok, fix it")
  const before = [
    await ask("edit", path.join(roots.main, "app.py")),
    await ask("edit", "/tmp/scratch/probe.mjs"),
    await ask("shell", "git commit -m x"),
    await ask("shell", "node /tmp/scratch/probe.mjs"),
    await ask("write", path.join(roots.main, "app.py")),
  ]
  await say("Go")
  await say("LOCK GRANTED", { coordinator: true })
  const approved = [
    await ask("edit", path.join(roots.main, "app.py")),
    await ask("shell", "git commit -m x"),
    await ask("write", path.join(roots.main, "app.py")),
  ]
  await gated.captured.commands.find((command) => command.name === "approval-cancel").execute({ sessionID: "si" })
  const cancelled = await ask("edit", path.join(roots.main, "app.py"))
  check(
    "a shadow implementer edits only between its approval word and the person's next message, told by toast and not in the chat",
    before.join() === "deny,allow,deny,allow,deny" &&
      approved.join() === "allow,allow,allow" &&
      cancelled === "deny" &&
      gated.captured.events.some((event) => event.name === "notice" && event.data.message.startsWith("Edits approved")) &&
      gated.captured.notes.length === 0,
  )
}

const denied = await evaluate("s10", "sed -i 's/a/b/' AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md")
check("denies an in-place edit of shared text and names the symlink", denied.effect === "deny" && /symlink/.test(denied.message ?? ""))
check("allows a plain read", (await evaluate("s13", "sed -n '1,20p' AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md")).effect === "allow")
check("denies an in-place edit of AGENTS.md", (await evaluate("s16", "sed -i 's/a/b/' AGENTS.md")).effect === "deny")
check("allows an in-place edit of product code", (await evaluate("s17", "sed -i 's/a/b/' src/foo.py")).effect === "allow")
// Every subagent tool reaches a child through the permission service, so refusing the action here
// covers the plain tool, subagent_foreground and Code Mode.
const subagent = async (sessionID, resource, directory = roots.main) => {
  const event = { sessionID, action: "subagent", resources: [resource], effect: "allow" }
  const previous = ctx.session.get
  ctx.session.get = async () => ({ location: { directory } })
  await captured.evaluate(event)
  ctx.session.get = previous
  return event
}
const testerStart = await subagent("s30", "user-tester")
check(
  "no session may start a user tester as a subagent",
  testerStart.effect === "deny" &&
    /\/user-test/.test(testerStart.message ?? "") &&
    (await subagent("s30", "phase-implementer")).effect === "allow",
)
// The guard judges the write target, not any instruction path the command's text mentions.
check(
  "allows a command that only mentions an instruction path",
  (await evaluate("s21", "cat > AGENT-INSTRUCTIONS/PLANS/demo/notes.md <<'E'\nsee AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py\nE")).effect === "allow",
)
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
check("holds an edit named through the root's real folder", await isWorkflowPath("/r/AGENT-INSTRUCTIONS/LOCAL/gates.md", "/r/plan-a", "/w", "/r"))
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

// The humanizer starts only on a clean checkout, and /humanize records a named file.
{
  const root = workspace()
  const git = gitIn(root)
  git("add", "-A")
  git("commit", "-m", "start")
  const human = harness(root)
  await plugin.setup(human.ctx)
  human.captured.directories.set("h1", root)
  human.captured.agents.set("h1", "document-humanizer")
  mkdirSync(path.join(root, "docs"), { recursive: true })
  writeFileSync(path.join(root, "docs", "a.md"), "# A\n\nOne.\n\nTwo.\n")
  let refused = false
  try {
    await human.captured.toolBefore({ sessionID: "h1", tool: "subagent", input: { agent: "document-humanizer" } })
  } catch {
    refused = true
  }
  check("refuses the humanizer on a dirty checkout", refused)
  git("add", "-A")
  git("commit", "-m", "humanize")
  let allowed = true
  try {
    await human.captured.toolBefore({ sessionID: "h1", tool: "subagent", input: { agent: "document-humanizer" } })
  } catch {
    allowed = false
  }
  check("allows the humanizer on a clean checkout", allowed)
  const humanize = human.captured.commands.find((command) => command.name === "humanize")
  writeFileSync(path.join(root, "docs", "c.md"), "# C\n\nLine.\n")
  const staleHash = paragraphHash("A paragraph that no longer exists.")
  writeRecord(root, { "docs/c.md": [staleHash] })
  await humanize.execute({ sessionID: "h1", prompt: { text: "docs/c.md" }, delivery: "steer" })
  await humanize.execute({ sessionID: "h1", prompt: { text: "docs/missing.md" }, delivery: "steer" })
  const recorded = readRecord(root)["docs/c.md"]
  const expected = paragraphs("# C\n\nLine.\n").map((block) => paragraphHash(block.text))
  check(
    "records a named file as fully humanized, keeps its old hashes and reports a bad path as a toast, never in the chat",
    recorded.includes(staleHash) &&
      expected.every((hash) => recorded.includes(hash)) &&
      recorded.length === expected.length + 1 &&
      human.captured.events.some(
        (event) => event.name === "notice" && event.data.message === "/humanize failed: docs/missing.md does not exist",
      ) &&
      human.captured.notes.length === 0,
  )
}

// The documentation hold requires the style skill and one humanized-tool run, except for the
// humanizer and an agent whose injected rules already carry the style guide.
{
  const root = workspace()
  mkdirSync(path.join(root, "docs"), { recursive: true })
  writeFileSync(path.join(root, "docs", "guide.md"), "# Guide\n\nText.\n")
  const held = harness(root, {
    agents: { "doc-writer": [{ file: "AGENT-INSTRUCTIONS/BUILDING/DOCUMENTATION-STYLE-GUIDE.md" }] },
  })
  await plugin.setup(held.ctx)
  held.captured.directories.set("d1", root)
  const touch = async (sessionID, agent, action) => {
    const event = { sessionID, agent, action, resources: [path.join(root, "docs", "guide.md")], effect: "allow" }
    await held.captured.evaluate(event)
    return event.effect
  }
  const edit = (sessionID, agent) => touch(sessionID, agent, "edit")
  const shell = async (sessionID, command) => {
    const event = { sessionID, agent: "build", action: "shell", resources: [command], effect: "allow" }
    await held.captured.evaluate(event)
    return event.effect
  }
  check(
    "holds a documentation edit and a write until the style skill and the humanized tool run",
    (await edit("d1", "build")) === "deny" && (await touch("d1", "build", "write")) === "deny",
  )
  held.captured.messages.push({ type: "skill", skill: "documentation-style" })
  check("still holds the edit until the humanized tool runs", (await edit("d1", "build")) === "deny")
  held.captured.messages.push({
    type: "assistant",
    content: [
      {
        type: "tool",
        name: "shell",
        state: { status: "completed", input: { command: "AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md" } },
      },
    ],
  })
  check("allows the edit once both requirements are met", (await edit("d1", "build")) === "allow")
  check("exempts the humanizer from the documentation hold", (await edit("d2", "document-humanizer")) === "allow")
  held.captured.messages.length = 0
  check(
    "requires the humanized tool for an agent that already receives the style guide",
    (await edit("d3", "doc-writer")) === "deny",
  )
  held.captured.messages.push({
    type: "assistant",
    content: [
      {
        type: "tool",
        name: "shell",
        state: { status: "completed", input: { command: "AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md" } },
      },
    ],
  })
  check("allows the style-guide agent once it runs the humanized tool", (await edit("d3", "doc-writer")) === "allow")
  held.captured.messages.length = 0
  const empty = await shell("d4", "echo x >> docs/guide.md")
  check("holds a shell write under the documentation root", empty === "deny")
  const elsewhere = path.join(tmpdir(), "other-repository", "docs", "page.md")
  const outside = [
    { sessionID: "d5", agent: "build", action: "edit", resources: [elsewhere], effect: "allow" },
    { sessionID: "d5", agent: "build", action: "shell", resources: [`echo x >> ${elsewhere}`], effect: "allow" },
  ]
  for (const outsideEvent of outside) await held.captured.evaluate(outsideEvent)
  check("leaves a docs folder outside the checkout's documentation root alone", outside.every((entry) => entry.effect === "allow"))

  const python = await shell("d6", `python3 -c "open('docs/guide.md','w').write('x')"`)
  const source = await shell("d6", `python3 -c "open('src/a.py','w')"`)
  const substitution = await shell("d6", `echo "$(cp a.md docs/x.md)"`)
  const quoted = await shell("d6", `echo '$(cp a.md docs/x.md)'`)
  const heredoc = await shell("d6", "cat <<EOF\ntext $(cp a.md docs/h.md)\nEOF")
  const quotedHeredoc = await shell("d6", "cat <<'EOF'\ntext $(cp a.md docs/h.md)\nEOF")
  check(
    "a python one-liner and a command substitution writing a docs file are held",
    python === "deny" &&
      source === "allow" &&
      substitution === "deny" &&
      quoted === "allow" &&
      heredoc === "deny" &&
      quotedHeredoc === "allow",
  )

  held.captured.messages.push({ type: "skill", skill: "documentation-style" })
  for (const command of ["cat AGENT-INSTRUCTIONS/TOOLS/humanized", "sed -n '1,5p' AGENT-INSTRUCTIONS/TOOLS/humanized"]) {
    held.captured.messages.push({
      type: "assistant",
      content: [{ type: "tool", name: "shell", state: { status: "completed", input: { command } } }],
    })
  }
  const reads = await edit("d7", "build")
  held.captured.messages.push({
    type: "assistant",
    content: [
      {
        type: "tool",
        name: "shell",
        state: { status: "completed", input: { command: "node AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md" } },
      },
    ],
  })
  check(
    "reading the humanized tool does not satisfy the docs hold, running it does",
    reads === "deny" && (await edit("d7", "build")) === "allow",
  )
}

// The humanized check names every file the release gate needs humanized and skips the private set.
{
  const root = workspace()
  mkdirSync(path.join(root, "docs", "private"), { recursive: true })
  writeFileSync(path.join(root, "docs", "public.md"), "# Public\n\nOne.\n\nTwo.\n")
  writeFileSync(path.join(root, "docs", "private", "secret.md"), "# Private\n\nNot humanized.\n")
  const runTool = (...args) => {
    try {
      return { code: 0, output: execFileSync(humanizedTool, args, { cwd: root, encoding: "utf8" }) }
    } catch (error) {
      return { code: error.status, output: String(error.stdout ?? "") }
    }
  }
  const first = runTool("--check")
  check(
    "fails the release gate for a file that is not fully humanized",
    first.code !== 0 && first.output.includes("docs/public.md"),
  )
  check("skips the private documentation set", !first.output.includes("docs/private"))
  const publicText = readFileSync(path.join(root, "docs", "public.md"), "utf8")
  writeRecord(root, { "docs/public.md": paragraphs(publicText).map((block) => paragraphHash(block.text)) })
  const textRun = runTool("docs/public.md")
  const jsonRun = runTool("--json", "docs/public.md")
  check(
    "passes the release gate and reports a named file as text and as JSON",
    runTool("--check").code === 0 &&
      textRun.output.trim() === "docs/public.md: fully humanized" &&
      JSON.stringify(JSON.parse(jsonRun.output)) === JSON.stringify({ "docs/public.md": [[1, 1], [3, 3], [5, 5]] }),
  )
}

// The humanized record only grows, and --prune drops the hashes no workspace checkout still holds.
{
  const root = mkdtempSync(path.join(tmpdir(), "wf-prune-"))
  const instructions = path.join(root, "AGENT-INSTRUCTIONS")
  mkdirSync(path.join(instructions, "LOCAL"), { recursive: true })
  mkdirSync(path.join(instructions, "PLANS", "plan-x"), { recursive: true })
  writeFileSync(
    path.join(instructions, "LOCAL", "workspace.json"),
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
  const checkout = (directory, branch, page) => {
    mkdirSync(path.join(directory, "docs"), { recursive: true })
    execFileSync("git", ["-C", directory, "init", "-q", "-b", branch])
    writeFileSync(path.join(directory, "docs", "page.md"), page)
    writeFileSync(path.join(directory, "note.md"), "# Outside docs\n")
    symlinkSync(instructions, path.join(directory, "AGENT-INSTRUCTIONS"))
  }
  const integration = path.join(root, "main")
  const plan = path.join(root, "plan-x")
  const alpha = "# Alpha\n\nSame.\n\nSame.\n"
  const beta = "# Beta\n\nOnly beta.\n"
  checkout(integration, "main", alpha)
  checkout(plan, "plan-x", beta)
  const alphaHashes = [...new Set(paragraphs(alpha).map((block) => paragraphHash(block.text)))]
  const betaHashes = [...new Set(paragraphs(beta).map((block) => paragraphHash(block.text)))]
  recordMarkdown(root, integration, "docs")
  recordMarkdown(root, plan, "docs")
  const grown = readRecord(root)
  writeRecord(root, { ...grown, "docs/gone.md": [paragraphHash("Gone.")] })
  rmSync(path.join(plan, "docs", "page.md"))
  const output = execFileSync(humanizedTool, ["--prune"], { cwd: plan, encoding: "utf8" })
  const pruned = readRecord(root)
  check(
    "the humanized record keeps both versions of a page, treats a code fence as one paragraph, and --prune drops hashes no checkout still has",
    grown["docs/page.md"].length === alphaHashes.length + betaHashes.length &&
      grown["note.md"] === undefined &&
      paragraphs("```\n\n```js\n\n```\n").length === 1 &&
      pruned["docs/page.md"].length === alphaHashes.length &&
      alphaHashes.every((hash) => pruned["docs/page.md"].includes(hash)) &&
      betaHashes.every((hash) => !pruned["docs/page.md"].includes(hash)) &&
      pruned["docs/gone.md"] === undefined &&
      output.trim() === "removed 3 hashes and 1 key",
  )
}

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
check("plan-new writes the starting files from the templates", newPlan("full-plan.md").startsWith("# plan-x\n") && newPlan("full-plan.md").includes("| Phase | Title | Status |") && newPlan("handoff.md").includes("## Learned rules") && newPlan("scope.md").includes("`plan-x`"))
check("plan-new refuses an existing plan", !(await planNew("plan-x")).message.startsWith("Created"))
check("plan-new refuses a reserved name", !(await planNew("shared")).message.startsWith("Created"))
check("plan-new refuses an invalid branch name", !(await planNew("bad..name")).message.startsWith("Created"))
check("plan-new refuses a directory outside a workspace", !(await spaced.captured.rpc.planNew({ directory: tmpdir(), name: "y" })).message.startsWith("Created"))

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
check("/plan sends the rest of the words to the new session", last().text === "Act as plan orchestrator. This plan: build the thing")
check("/plan records the plan role on the new session and leaves the root chat alone", spaced.captured.metadata.get("new-1")?.workflowRole === "plan" && !spaced.captured.metadata.get("p1"))
check("/plan opens the new session", spaced.captured.events.at(-1)?.name === "started" && spaced.captured.events.at(-1).data.sessionID === "new-1" && spaced.captured.events.at(-1).data.from === "p1")
check("/plan's new session runs on the workspace's plan model", JSON.stringify(spaced.captured.models.get("new-1")) === JSON.stringify({ providerID: "prov", id: "plan-model", variant: "high" }))
const secondPlan = await runCommand(planCommand, "new-1", "more")
check("/plan refuses a session that already runs a role with a toast", secondPlan === null && spaced.captured.created === 1 && lastNotice().startsWith("/plan failed:"))
spaced.captured.directories.set("p2", path.join(space, "plan-x"))
const here = await runCommand(planCommand, "p2", "more")
check("/plan in a plan's worktree runs in the session", here === null && spaced.captured.created === 1 && last().sessionID === "p2" && last().text === "Act as plan orchestrator. This plan: more")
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
