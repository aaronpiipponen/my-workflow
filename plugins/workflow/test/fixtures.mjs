// Build the suite's fixtures: a workspace checkout, a workflow repository and a mock context harness.
import { execFileSync } from "node:child_process"
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { gitIn, mockContext } from "../../test-support/harness.mjs"

export const RULES = [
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

export const TEMPLATE = [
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
export function workspace(shape = {}) {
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
export function workflowRepo() {
  const root = mkdtempSync(path.join(tmpdir(), "wf-repo-"))
  const files = {
    "instructions/BUILDING/DEBUGGING.md": "debugging loop text\n",
    "skills/debugging/SKILL.md":
      "---\nname: Debugging\ndescription: Diagnose bugs.\nsource: instructions/BUILDING/DEBUGGING.md\n---\n\nFollow the loop.\n",
    "commands/release.md": "---\ndescription: Release\nworktree: plan\n---\n\nAct as release orchestrator. $ARGUMENTS\n",
    "commands/plan.md": "---\ndescription: Plan\nworktree: plan\n---\n\nAct as plan orchestrator for this repository. Your procedure is injected into this session. This plan: $ARGUMENTS\n",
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
export function fakeWorkflowWorkspace() {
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

export function harness(root, { workspaces = [root], agents, bindings } = {}) {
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
