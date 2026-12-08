// Read the workflow bindings file, which registers the workspaces and the delivery overrides.
//
// The file holds `workspaces`, the paths of the workspaces the plugins govern, and optional
// `agents` and `roles` overrides. The workflow plugin delivers by the overrides and the coordinator
// reads the workspace list for its lock wait graph. A missing file registers no workspace.

import { existsSync, readFileSync } from "node:fs"

/** Read a bindings file. A missing file registers no workspace and holds no overrides. */
export function readBindings(file) {
  if (!existsSync(file)) return { workspaces: [] }
  try {
    return JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
}

/** Read the registered workspace paths of a bindings file. */
export function readWorkspaces(file) {
  const bindings = readBindings(file)
  if (!Array.isArray(bindings.workspaces)) throw new Error(`${file}: "workspaces" must be a list of workspace paths`)
  return bindings.workspaces
}
