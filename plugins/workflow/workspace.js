// A workspace's plans and the creation of a new plan with its branch and worktree.
//
// A plan is a folder under `AGENT-INSTRUCTIONS/PLANS/` of the workspace root, a branch of the same
// name in `project.git`, and that branch's worktree in the root. `PLANS/archive/` holds closed plans
// and `PLANS/shared/` the designs two plans agreed on, so neither name is a plan.

import { execFile } from "node:child_process"
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs"
import path from "node:path"
import { promisify } from "node:util"

import { readSettings } from "../shared/settings.js"

const run = promisify(execFile)
const RESERVED = new Set(["archive", "shared"])
// The files a new plan starts with, filled from `PLANNING/plan-templates/` with `{plan}` replaced.
const PLAN_FILES = ["full-plan.md", "scope.md", "handoff.md"]
const KINDS = new Set(["plan", "shadow"])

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
  const project = path.join(root, "project.git")
  const { stdout: branches } = await run("git", ["-C", project, "branch", "--list", name])
  if (branches.trim()) throw new Error(`branch ${name} already exists; delete it before creating the plan`)
  const { integration } = readSettings(root)
  await run("git", ["-C", project, "worktree", "add", "-q", "-b", name, worktree, integration])
  try {
    await run("python3", [path.join(workflow, "setup", "setup-workspace.py"), root])
  } catch (error) {
    const failure = `setup-workspace.py could not link the worktree ${worktree}:\n${error.stdout ?? ""}${error.stderr ?? ""}`
    // Remove exactly what this call created, so a failed setup leaves no worktree or branch behind.
    try {
      await run("git", ["-C", project, "worktree", "remove", "--force", worktree])
      await run("git", ["-C", project, "branch", "-D", name])
    } catch (cleanup) {
      throw new Error(`${failure}\nremoving the worktree and branch failed:\n${cleanup.stdout ?? ""}${cleanup.stderr ?? ""}`)
    }
    throw new Error(failure)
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
