// A plan's folder in the workspace root and the phase status table of its `full-plan.md`.
//
// The status table is the single source of truth for a plan's phases: its `Phase` column holds each
// phase id, which never changes once assigned, and its `Status` column the phase's status.

import { existsSync, readFileSync } from "node:fs"
import path from "node:path"

export function planDir(root, plan) {
  return path.join(root, "AGENT-INSTRUCTIONS", "PLANS", plan)
}

/** Read a plan's `full-plan.md`; a missing plan is an error. */
export function readPlan(root, plan) {
  const file = path.join(planDir(root, plan), "full-plan.md")
  if (!existsSync(file)) throw new Error(`no plan ${plan}: AGENT-INSTRUCTIONS/PLANS/${plan}/full-plan.md is missing`)
  return readFileSync(file, "utf8")
}

const cells = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim())

/**
 * Return each row of the status table, `{ phase id: { status, gate } }`, in table order: the first
 * Markdown table whose header starts with `Phase` and has a `Status` column. `gate` is the `Gate
 * level` cell, `-` for a cleanup row, or undefined when the table has no such column.
 */
export function phaseTable(root, plan) {
  const rows = readPlan(root, plan).split("\n")
  const header = rows.findIndex((row) => {
    const names = row.trim().startsWith("|") ? cells(row) : []
    return names[0] === "Phase" && names.includes("Status")
  })
  if (header === -1) throw new Error(`${plan}'s full-plan.md has no phase status table (a table whose header starts with | Phase | and has a Status column)`)
  const names = cells(rows[header])
  const status = names.indexOf("Status")
  const gate = names.indexOf("Gate level")
  const phases = {}
  for (const row of rows.slice(header + 2)) {
    if (!row.trim().startsWith("|")) break
    const values = cells(row)
    if (values[0]) phases[values[0]] = { status: values[status], gate: gate === -1 ? undefined : values[gate] }
  }
  return phases
}

/**
 * Return a plan's review debt, the whole number on the `**Review debt:**` line of its
 * `full-plan.md`, or null when the plan has no such line. Any other value on the line is an error.
 */
export function reviewDebt(root, plan) {
  const line = /^\*\*Review debt:\*\*(.*)$/m.exec(readPlan(root, plan))
  if (!line) return null
  const debt = line[1].trim()
  if (!/^\d+$/.test(debt)) throw new Error(`${plan}'s review debt is "${debt}", not a whole number`)
  return Number(debt)
}

/** Return each phase's status, `{ phase id: status }`, in table order. */
export function phaseStatuses(root, plan) {
  return Object.fromEntries(Object.entries(phaseTable(root, plan)).map(([id, row]) => [id, row.status]))
}
