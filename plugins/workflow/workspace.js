// A workspace's settings, its plans, and the creation of a new plan with its branch and worktree.
//
// A plan is a folder under `AGENT-INSTRUCTIONS/PLANS/` of the workspace root, a branch of the same
// name in `project.git`, and that branch's worktree in the root. `PLANS/archive/` holds closed plans
// and `PLANS/shared/` the designs two plans agreed on, so neither name is a plan.

import { execFile } from "node:child_process"
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs"
import path from "node:path"
import { promisify } from "node:util"

const run = promisify(execFile)
const RESERVED = new Set(["archive", "shared"])
// The files a new plan starts with, filled from `PLANNING/plan-templates/` with `{plan}` replaced.
const PLAN_FILES = ["full-plan.md", "scope.md", "handoff.md"]
const KINDS = new Set(["plan", "shadow"])

/**
 * Read the workspace settings: the integration branch, the lockable resources and their reminder
 * interval, how often the root is committed, and the shadow implementer's approval gate.
 */
export function readSettings(root) {
  const file = path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json")
  if (!existsSync(file)) throw new Error(`${file} is missing; copy it from setup/local.example/workspace.json`)
  let settings
  try {
    settings = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
  if (typeof settings.integration !== "string" || !settings.integration.trim()) {
    throw new Error(`${file}: "integration" must name the integration branch`)
  }
  for (const key of ["docs_root", "docs_private"]) {
    if (typeof settings[key] !== "string" || !settings[key].trim() || path.isAbsolute(settings[key])) {
      throw new Error(`${file}: "${key}" must name a directory relative to the checkout`)
    }
    settings[key] = settings[key].replace(/\/+$/, "")
  }
  if (!settings.docs_private.startsWith(`${settings.docs_root}/`)) {
    throw new Error(`${file}: "docs_private" must be inside "docs_root"`)
  }
  if (!Array.isArray(settings.resources) || settings.resources.some((name) => typeof name !== "string" || !name.trim())) {
    throw new Error(`${file}: "resources" must be a list of resource names`)
  }
  const locked = settings.locked_commands ?? {}
  if (!locked || typeof locked !== "object" || Array.isArray(locked)) {
    throw new Error(`${file}: "locked_commands" must map a resource to its shell matches and comments`)
  }
  for (const [resource, entry] of Object.entries(locked)) {
    if (!settings.resources.includes(resource)) {
      throw new Error(`${file}: "locked_commands" names "${resource}", which is not in "resources"`)
    }
    for (const field of ["comment_free", "comment_held"]) {
      if (typeof entry?.[field] !== "string" || !entry[field].trim()) {
        throw new Error(`${file}: "${resource}" needs a non-empty "${field}"`)
      }
    }
    if (!Array.isArray(entry.shell) || !entry.shell.length) {
      throw new Error(`${file}: "${resource}" needs at least one shell pattern`)
    }
    for (const pattern of entry.shell) {
      if (typeof pattern !== "string" || !pattern.trim()) {
        throw new Error(`${file}: "${resource}" has an empty shell pattern`)
      }
      try {
        new RegExp(pattern)
      } catch (error) {
        throw new Error(`${file}: "${resource}" has an invalid shell pattern: ${error.message}`)
      }
    }
  }
  if (!Number.isInteger(settings.commit_every_rounds) || settings.commit_every_rounds < 1) {
    throw new Error(`${file}: "commit_every_rounds" must be a whole number of rounds, 1 or more`)
  }
  for (const key of ["lock_reminder_minutes", "lock_reminder_short_minutes"]) {
    if (typeof settings[key] !== "number" || !(settings[key] > 0)) {
      throw new Error(`${file}: "${key}" must be a number of minutes above 0`)
    }
  }
  if (settings.lock_reminder_short_minutes >= settings.lock_reminder_minutes) {
    throw new Error(`${file}: "lock_reminder_short_minutes" must be shorter than "lock_reminder_minutes"`)
  }
  const gate = settings.approval_gate
  if (!gate || typeof gate !== "object" || Array.isArray(gate)) {
    throw new Error(`${file}: "approval_gate" must hold "words", "scratch" and "shell"`)
  }
  if (!Array.isArray(gate.words) || !gate.words.length || gate.words.some((word) => typeof word !== "string" || !/^\w+$/.test(word))) {
    throw new Error(`${file}: "approval_gate"."words" must list one or more single words`)
  }
  if (typeof gate.scratch !== "string" || !path.isAbsolute(gate.scratch)) {
    throw new Error(`${file}: "approval_gate"."scratch" must be an absolute directory`)
  }
  if (!Array.isArray(gate.shell)) throw new Error(`${file}: "approval_gate"."shell" must be a list of patterns`)
  for (const pattern of gate.shell) {
    try {
      new RegExp(pattern)
    } catch (error) {
      throw new Error(`${file}: "approval_gate" has an invalid shell pattern: ${error.message}`)
    }
  }
  return settings
}

/** Read the workspace's `LOCAL/models.json`, or fail naming the file. */
function readModels(root) {
  const file = path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "models.json")
  if (!existsSync(file)) throw new Error(`${file} is missing; copy it from setup/local.example/models.json`)
  try {
    return { file, models: JSON.parse(readFileSync(file, "utf8")) }
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
}

/** Turn one `{ model, variant }` assignment into the service's model reference. */
function modelRef(file, table, name, entry) {
  if (!entry) throw new Error(`${file} has no "${table}" model for "${name}"; add one as setup/local.example/models.json shows`)
  // The agent table also accepts the short string form gen_agents.py accepts.
  if (typeof entry === "string") entry = { model: entry }
  // The provider is the first segment; a model id may itself contain slashes.
  const slash = typeof entry.model === "string" ? entry.model.indexOf("/") : -1
  if (slash < 1 || slash === entry.model.length - 1) {
    throw new Error(`${file}: "${table}"."${name}"."model" must be "<provider>/<model>"`)
  }
  if (entry.variant !== undefined && (typeof entry.variant !== "string" || !entry.variant.trim())) {
    throw new Error(`${file}: "${table}"."${name}"."variant" must be a non-empty string when present`)
  }
  return { providerID: entry.model.slice(0, slash), id: entry.model.slice(slash + 1), ...(entry.variant ? { variant: entry.variant } : {}) }
}

/**
 * The model of a session the workflow opens for `role` (`plan`, `release` or `shadow-implementer`), from the
 * `sessions` table of the workspace's `LOCAL/models.json`, as the service's model reference. These
 * roles have no stamped agent persona; their procedure is the command text.
 */
export function sessionModel(root, role) {
  const { file, models } = readModels(root)
  return modelRef(file, "sessions", role, models.sessions?.[role])
}

/** The model of a session the coordinator plugin starts: one `sessions` entry, like the orchestrators'. */
export function coordinatorModel(root) {
  return sessionModel(root, "coordinator")
}

/** List the plans of a workspace: the folders under `PLANS/`, sorted. */
export function listPlans(root) {
  const plans = path.join(root, "AGENT-INSTRUCTIONS", "PLANS")
  if (!existsSync(plans)) return []
  return readdirSync(plans, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !RESERVED.has(entry.name))
    .map((entry) => entry.name)
    .sort()
}

/**
 * Create a plan: its branch from the integration branch, its worktree in the root linked like
 * every worktree, and its plan folder with the starting files.
 *
 * `workflow` is the workflow repository, whose `setup/setup-workspace.py` links the worktree.
 * `kind` picks the starting files: `plan` the empty templates, `shadow` the filled one-phase
 * templates of `plan-templates/shadow/`, whose `scope.md` also receives the workspace's own
 * `LOCAL/shadow-scope.md` unless that slot is missing or empty.
 */
export async function createPlan(root, name, workflow, kind = "plan") {
  if (!KINDS.has(kind)) throw new Error(`unknown plan kind "${kind}"`)
  if (!name) throw new Error("a plan needs a name")
  if (RESERVED.has(name)) throw new Error(`"${name}" is reserved under PLANS/; choose another name`)
  try {
    await run("git", ["check-ref-format", "--branch", name])
  } catch {
    throw new Error(`"${name}" is not a valid branch name`)
  }
  const folder = path.join(root, "AGENT-INSTRUCTIONS", "PLANS", name)
  const worktree = path.join(root, name)
  if (existsSync(folder)) throw new Error(`a plan named ${name} already exists`)
  if (existsSync(worktree)) throw new Error(`${worktree} already exists`)
  const { integration } = readSettings(root)
  await run("git", ["-C", path.join(root, "project.git"), "worktree", "add", "-q", "-b", name, worktree, integration])
  try {
    await run("python3", [path.join(workflow, "setup", "setup-workspace.py"), root])
  } catch (error) {
    throw new Error(`setup-workspace.py could not link the worktree ${worktree}:\n${error.stdout ?? ""}${error.stderr ?? ""}`)
  }
  const base = path.join(root, "AGENT-INSTRUCTIONS", "PLANNING", "plan-templates")
  const templates = kind === "shadow" ? path.join(base, "shadow") : base
  const localScope = path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "shadow-scope.md")
  mkdirSync(folder, { recursive: true })
  for (const file of PLAN_FILES) {
    let text = readFileSync(path.join(templates, file), "utf8")
    const fence = kind === "shadow" && file === "scope.md" && existsSync(localScope) ? readFileSync(localScope, "utf8").trim() : ""
    if (fence) text = `${text.trimEnd()}\n\n${fence}\n`
    writeFileSync(path.join(folder, file), text.replaceAll("{plan}", name))
  }
  return { folder, worktree, integration }
}
