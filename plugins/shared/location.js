// Where a session's workspace, plan and branch are, read from the checkout and its links.
//
// The workflow, coordinator and browser plugins each read the location here, so one checkout has
// one reading of its root, branch and plan.

import { execFileSync } from "node:child_process"
import { existsSync, realpathSync } from "node:fs"
import path from "node:path"

/**
 * Return the plan a directory works on: its checked-out branch, when the workspace has a plan
 * folder of that name. The release's `main` worktree and the root itself have no plan.
 */
export function planOf(directory) {
  const branch = branchOf(directory)
  return branch && existsSync(path.join(directory, "AGENT-INSTRUCTIONS", "PLANS", branch)) ? branch : null
}

/** Return a directory's checked-out branch, or null outside Git or on a detached HEAD. */
export function branchOf(directory) {
  try {
    return (
      execFileSync("git", ["-C", directory, "symbolic-ref", "--short", "-q", "HEAD"], {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      }).trim() || null
    )
  } catch {
    // Not a Git checkout, or a detached HEAD: neither names a branch.
    return null
  }
}

/** Return the workspace root: the real directory the session's `AGENT-INSTRUCTIONS` link names. */
export function rootOf(directory) {
  const instructions = path.join(directory, "AGENT-INSTRUCTIONS")
  return existsSync(instructions) ? path.dirname(realpathSync(instructions)) : null
}
