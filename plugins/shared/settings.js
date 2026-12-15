// The workspace settings, the machine-wide lock config and the model tables the plugins read.
//
// `LOCAL/workspace.json` supplies the integration branch, the lockable resources and the approval
// gate. The coordinator's global config supplies the machine-wide locks. `LOCAL/models.json`
// supplies the model of each session a plugin opens. `LOCAL/user-test.json` supplies the browser
// address, the pair limit, the memory floor, the locks and the CLI command list of a user test.

import { existsSync, readFileSync } from "node:fs"
import path from "node:path"

/**
 * Validate the lock settings a workspace's `workspace.json` and the coordinator's global config
 * share: the resource names, the locked shell commands and the two reminder intervals.
 */
function validateLockSettings(file, settings) {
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
  for (const key of ["lock_reminder_minutes", "lock_reminder_short_minutes"]) {
    if (typeof settings[key] !== "number" || !(settings[key] > 0)) {
      throw new Error(`${file}: "${key}" must be a number of minutes above 0`)
    }
  }
  if (settings.lock_reminder_short_minutes >= settings.lock_reminder_minutes) {
    throw new Error(`${file}: "lock_reminder_short_minutes" must be shorter than "lock_reminder_minutes"`)
  }
  return settings
}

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
  if (!settings || typeof settings !== "object" || Array.isArray(settings)) {
    throw new Error(`${file}: must hold one JSON object`)
  }
  if (typeof settings.integration !== "string" || !settings.integration.trim()) {
    throw new Error(`${file}: "integration" must name the integration branch`)
  }
  for (const key of ["docs_root", "docs_private"]) {
    if (typeof settings[key] !== "string" || !settings[key].trim() || path.isAbsolute(settings[key])) {
      throw new Error(`${file}: "${key}" must name a directory relative to the checkout`)
    }
    if (settings[key].split(/[\\/]/).includes("..")) {
      throw new Error(`${file}: "${key}" must not contain a ".." segment`)
    }
    settings[key] = settings[key].replace(/\/+$/, "")
  }
  if (!settings.docs_private.startsWith(`${settings.docs_root}/`)) {
    throw new Error(`${file}: "docs_private" must be inside "docs_root"`)
  }
  validateLockSettings(file, settings)
  if (!Number.isInteger(settings.commit_every_rounds) || settings.commit_every_rounds < 1) {
    throw new Error(`${file}: "commit_every_rounds" must be a whole number of rounds, 1 or more`)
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
    if (typeof pattern !== "string" || !pattern.trim()) {
      throw new Error(`${file}: "approval_gate" has an empty shell pattern`)
    }
    try {
      new RegExp(pattern)
    } catch (error) {
      throw new Error(`${file}: "approval_gate" has an invalid shell pattern: ${error.message}`)
    }
  }
  return settings
}

/**
 * Read the coordinator's machine-wide lock config, which holds the same lock keys as a workspace's
 * settings. A missing file means the machine names no global resource.
 */
export function readLockConfig(file) {
  if (!existsSync(file)) {
    // No resource is named, so no machine-wide lock exists and the intervals never apply.
    return { resources: [], locked_commands: {}, lock_reminder_minutes: 180, lock_reminder_short_minutes: 60 }
  }
  let settings
  try {
    settings = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
  if (!settings || typeof settings !== "object" || Array.isArray(settings)) {
    throw new Error(`${file}: must hold "resources", "locked_commands" and the two reminder intervals`)
  }
  return validateLockSettings(file, settings)
}

/** Read the workspace's `LOCAL/models.json`, or fail naming the file. */
function readModels(root) {
  const file = path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "models.json")
  if (!existsSync(file)) throw new Error(`${file} is missing; copy it from setup/local.example/models.json`)
  let models
  try {
    models = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
  if (!models || typeof models !== "object" || Array.isArray(models)) {
    throw new Error(`${file}: must hold one JSON object`)
  }
  return { file, models }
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
 * `sessions` table of the workspace's `LOCAL/models.json`, as the service's model reference. A role
 * with no named entry uses the table's `default` entry. These roles carry no stamped agent persona
 * and their procedure arrives through the bindings map's role delivery.
 */
export function sessionModel(root, role) {
  const { file, models } = readModels(root)
  return modelRef(file, "sessions", role, models.sessions?.[role] ?? models.sessions?.default)
}

/** The model of a session the coordinator plugin starts: one `sessions` entry, like the orchestrators'. */
export function coordinatorModel(root) {
  return sessionModel(root, "coordinator")
}

/** Read and validate `LOCAL/user-test.json`. */
export function readUserTestConfig(root) {
  const file = path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json")
  if (!existsSync(file)) {
    throw new Error(`${file} is missing; copy it from setup/local.example/user-test.json`)
  }
  let settings
  try {
    settings = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
  if (!settings || typeof settings !== "object" || Array.isArray(settings)) {
    throw new Error(`${file}: must hold one JSON object`)
  }
  // The browser address is optional: a CLI-only suite leaves it out and its browser tools refuse.
  if (settings.base_url !== undefined && (typeof settings.base_url !== "string" || !settings.base_url.trim())) {
    throw new Error(`${file}: "base_url" must name the address under test when it is present`)
  }
  if (!Number.isInteger(settings.max_pairs) || settings.max_pairs < 1) {
    throw new Error(`${file}: "max_pairs" must be a whole number of story pairs, one or more`)
  }
  if (typeof settings.min_free_gib !== "number" || !(settings.min_free_gib > 0)) {
    throw new Error(`${file}: "min_free_gib" must be a number of GiB above 0`)
  }
  if (!Array.isArray(settings.locks) || settings.locks.some((name) => typeof name !== "string" || !name.trim())) {
    throw new Error(`${file}: "locks" must be a list of resource names`)
  }
  if (settings.cli === undefined) settings.cli = []
  if (!Array.isArray(settings.cli) || settings.cli.some((command) => typeof command !== "string" || !command.trim())) {
    throw new Error(`${file}: "cli" must be a list of exact command strings`)
  }
  if (settings.cli_timeout_ms === undefined) settings.cli_timeout_ms = 120000
  if (!Number.isInteger(settings.cli_timeout_ms) || settings.cli_timeout_ms <= 0) {
    throw new Error(`${file}: "cli_timeout_ms" must be a whole number of milliseconds above 0`)
  }
  if (settings.settle_ms === undefined) settings.settle_ms = 1000
  if (!Number.isInteger(settings.settle_ms) || settings.settle_ms < 0 || settings.settle_ms > 10_000) {
    throw new Error(`${file}: "settle_ms" must be a whole number of milliseconds from 0 to 10000`)
  }
  if (!settings.base_url && !settings.cli.length) {
    throw new Error(`${file}: a user test needs "base_url" or a non-empty "cli" list`)
  }
  return settings
}
