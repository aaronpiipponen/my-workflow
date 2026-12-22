// Hold pairs: two plans stopped before their overlapping phases while the overlap is settled.
//
// One record per pair names the pair id, the leading plan, the reason, whether the pair's channel
// is open, and its two sides: each side's plan, the phase whose implementer may not start yet, and
// whether its orchestrator has reached the hold. Phases are named by the ids of each plan's status
// table. A side with no coding phase left at the overlap (`coding-done`) has no phase. It carries the
// status table as it was at arming instead, and is reached by the first status change after that
// or by any phase start. Records live in `holds.json` in the coordinator's state directory; the
// design a pair agrees on is `AGENT-INSTRUCTIONS/PLANS/shared/<pair>.md`.

import { existsSync } from "node:fs"
import path from "node:path"

import { phaseStatuses, phaseTable } from "./plans.js"
import { readState, stateDir, writeState } from "./state.js"

export const HELD_AGENT = "phase-implementer"
// The side a verdict names for a plan with no coding phase left at the overlap.
export const CODING_DONE = "coding-done"
// The release row has no future status change for a hold to wait on, so it never counts as work left.
const RELEASE_ROW = "REL"

export function holdsFile(root) {
  return path.join(stateDir(root), "holds.json")
}

/** Return the path of a pair's shared design, one file for both plans. */
export function sharedDesign(root, pair) {
  return path.join(root, "AGENT-INSTRUCTIONS", "PLANS", "shared", `${pair}.md`)
}

const nonEmpty = (value) => typeof value === "string" && value.trim() !== ""

/** Read and validate the workspace's hold pairs; a missing file holds nothing. */
export function readHolds(root) {
  const file = holdsFile(root)
  const pairs = readState(file, { pairs: [] }).pairs
  if (!Array.isArray(pairs)) throw new Error(`${file}: "pairs" must be an array`)
  for (const [index, record] of pairs.entries()) {
    const where = `${file}: pairs[${index}]`
    for (const field of ["pair", "leading", "reason"]) {
      if (!nonEmpty(record?.[field])) throw new Error(`${where}.${field} must be a non-empty string`)
    }
    if (typeof record.channel !== "boolean") throw new Error(`${where}.channel must be true or false`)
    if (!Array.isArray(record.sides) || record.sides.length !== 2) throw new Error(`${where}.sides must hold two sides`)
    for (const side of record.sides) {
      const codingDone = side?.phase === null && typeof side.snapshot === "object" && side.snapshot !== null
      if (!nonEmpty(side?.plan) || !(nonEmpty(side?.phase) || codingDone) || typeof side.reached !== "boolean") {
        throw new Error(`${where}.sides: each side needs a plan, a phase (or null with a snapshot) and reached true or false`)
      }
    }
  }
  return pairs
}

function writeHolds(root, pairs) {
  writeState(holdsFile(root), { pairs })
}

/** Return one plan's side of a pair and its partner's side. */
export function sidesOf(record, plan) {
  const self = record.sides.find((side) => side.plan === plan)
  return { self, partner: record.sides.find((side) => side !== self) }
}

/** Return the pair a plan takes part in, or undefined. */
export function pairOfPlan(pairs, plan) {
  return pairs.find((record) => record.sides.some((side) => side.plan === plan))
}

export function refusedFile(root) {
  return path.join(stateDir(root), "refused.json")
}

/** Return the specific reason a side cannot be held, or null when it can. */
function sideRefusal(table, side, startedPhases) {
  if (side.phase === CODING_DONE) {
    const left = Object.entries(table).some(([id, { status }]) => id !== RELEASE_ROW && (status === "planned" || status === "active"))
    return left
      ? null
      : `${side.plan} has no row left except the release, so no hold can be made on it; its overlap is settled by the release merge and the other plan continues`
  }
  const row = table[side.phase]
  if (!row) return `${side.plan}'s status table has no phase ${side.phase}; name a phase from the table, or ${CODING_DONE} when no coding phase is left`
  if (row.gate === "-") {
    return `phase ${side.phase} of ${side.plan} is a cleanup row with no implementer to hold; name the plan's next planned implementer phase, or ${CODING_DONE}`
  }
  if (row.status !== "planned") {
    return `phase ${side.phase} of ${side.plan} is ${row.status}, not planned; name the plan's next planned implementer phase, or ${CODING_DONE}`
  }
  if (startedPhases(side.plan).has(side.phase)) {
    return `the implementer of phase ${side.phase} of ${side.plan} has already started; name the plan's next planned implementer phase, or ${CODING_DONE}`
  }
  return null
}

/**
 * Arm one hold pair: both plans stop, one of them leading.
 *
 * Both plans must be linked. A side names a phase of its plan's status table that is planned, is no
 * cleanup row and has no started implementer (`startedPhases(plan)` lists those), or names
 * `coding-done` when the plan has a row other than the release left to do. A refusal from the
 * status tables is recorded with both tables, so the same verdict is refused at once until the
 * verdict or a table changes. A plan takes part in at most one armed pair; a second overlap waits
 * until the first is released.
 */
export function armPair(root, { first, second, leading, reason }, linkedPlans, startedPhases) {
  for (const side of [first, second]) {
    if (!side?.plan || !side?.phase) throw new Error("each side needs a plan and a phase")
    if (!linkedPlans.includes(side.plan)) throw new Error(`${side.plan} is not linked to the coordinator`)
  }
  if (first.plan === second.plan) throw new Error("a hold pair needs two different plans")
  if (leading !== first.plan && leading !== second.plan) throw new Error(`leading must be ${first.plan} or ${second.plan}`)
  if (!reason?.trim()) throw new Error("a hold pair needs a reason")
  const tables = [first, second].map((side) => phaseTable(root, side.plan))
  const verdict = JSON.stringify([[first.plan, first.phase], [second.plan, second.phase]].sort().concat([leading]))
  const tablesNow = JSON.stringify(tables)
  const refusals = readState(refusedFile(root), {})
  if (refusals[verdict]?.tables === tablesNow) {
    throw new Error(`this verdict was refused before and no status table changed: ${refusals[verdict].reason}. Name a different verdict.`)
  }
  for (const [index, side] of [first, second].entries()) {
    const refusal = sideRefusal(tables[index], side, startedPhases)
    if (refusal) {
      writeState(refusedFile(root), { ...refusals, [verdict]: { tables: tablesNow, reason: refusal } })
      throw new Error(refusal)
    }
  }
  const { [verdict]: settled, ...rest } = refusals
  if (settled) writeState(refusedFile(root), rest)
  const pairs = readHolds(root)
  for (const side of [first, second]) {
    const busy = pairOfPlan(pairs, side.plan)
    if (busy) throw new Error(`${side.plan} is already held in pair ${busy.pair}; release it first`)
  }
  // The held phases make the id unique, so a later overlap between the same plans gets its own
  // shared design.
  const pair = `${first.plan}-${first.phase}+${second.plan}-${second.phase}`
  if (existsSync(sharedDesign(root, pair))) throw new Error(`pair ${pair} was already settled; a new overlap needs different held phases`)
  const side = ({ plan, phase }, table) =>
    phase === CODING_DONE
      ? { plan, phase: null, reached: false, snapshot: Object.fromEntries(Object.entries(table).map(([id, row]) => [id, row.status])) }
      : { plan, phase, reached: false }
  writeHolds(root, [...pairs, { pair, leading, reason: reason.trim(), channel: false, sides: [side(first, tables[0]), side(second, tables[1])] }])
  return pair
}

function findPair(pairs, pair) {
  const record = pairs.find((candidate) => candidate.pair === pair)
  if (!record) throw new Error(`no armed pair ${pair}`)
  return record
}

/** Release one hold pair. */
export function releasePair(root, pair) {
  const pairs = readHolds(root)
  findPair(pairs, pair)
  writeHolds(root, pairs.filter((record) => record.pair !== pair))
}

/** Record that a plan's orchestrator reached its hold; returns whether this is the first time. */
export function markReached(root, plan) {
  const pairs = readHolds(root)
  const record = pairOfPlan(pairs, plan)
  const { self } = record ? sidesOf(record, plan) : {}
  if (!self || self.reached) return false
  self.reached = true
  writeHolds(root, pairs)
  return true
}

/**
 * Check a coding-done side against its snapshot. A row that was not in the snapshot joins it
 * silently, because a row appearing is no status change, but its subsequent changes are. The first
 * row whose status differs returns `{ pair, leader, row, from, to }` on every check until
 * `markReached` records delivery.
 */
export function statusChange(root, plan) {
  const pairs = readHolds(root)
  const record = pairOfPlan(pairs, plan)
  const { self } = record ? sidesOf(record, plan) : {}
  if (!self?.snapshot || self.reached) return null
  let change = null
  let grew = false
  for (const [id, status] of Object.entries(phaseStatuses(root, plan))) {
    if (!(id in self.snapshot)) {
      self.snapshot[id] = status
      grew = true
    } else if (!change && self.snapshot[id] !== status) {
      change = { pair: record.pair, leader: record.leading === plan, row: id, from: self.snapshot[id], to: status }
    }
  }
  if (change || grew) writeHolds(root, pairs)
  return change
}

/** Describe one side for a message: its held phase, or the finished work of a coding-done plan. */
export function sideText(side) {
  return side.phase === null ? `the finished work of ${side.plan}` : `phase ${side.phase} of ${side.plan}`
}

/** Open a pair's channel once both orchestrators reached their holds; returns the pair. */
export function openChannel(root, pair) {
  const pairs = readHolds(root)
  const record = findPair(pairs, pair)
  const waiting = record.sides.filter((side) => !side.reached).map((side) => side.plan)
  if (waiting.length) throw new Error(`${waiting.join(" and ")} has not reached its hold yet`)
  record.channel = true
  writeHolds(root, pairs)
  return record
}

/** Return the open pair a plan leads, or undefined. */
export function ledPair(pairs, plan) {
  return pairs.find((record) => record.leading === plan && record.channel)
}

/** Return the pair that holds this phase of this plan, or undefined. */
export function holdFor(pairs, plan, phase) {
  return pairs.find((record) => record.sides.some((side) => side.plan === plan && side.phase === phase))
}

/** Return each held phase of one plan that its status table no longer lists or marks not applicable. */
export function removedHolds(root, pairs, plan) {
  const statuses = phaseStatuses(root, plan)
  return pairs
    .map((record) => ({ pair: record.pair, phase: sidesOf(record, plan).self?.phase }))
    .filter(({ phase }) => phase && (statuses[phase] === undefined || statuses[phase] === "not applicable"))
}

/** Return the refusal the held orchestrator reads as the tool's error. */
export function holdMessage(record, plan) {
  const { self, partner } = sidesOf(record, plan)
  const start =
    self.phase === null
      ? `${plan} has no coding phase left at the overlap, so no phase may start. Its work overlaps ${sideText(partner)}`
      : `phase ${self.phase} of ${plan} may not start yet. It overlaps ${sideText(partner)}`
  return (
    `COORDINATOR HOLD: ${start}: ${record.reason}. Stop here: start no other phase and ` +
    "no other implementer, and do not retry this call. Tell the user in one line that the plan is " +
    "held and why, then end your turn. The coordinator or the partner orchestrator will message you " +
    "when the overlap is settled."
  )
}

/** The message that stops a coding-done orchestrator at its first status change. */
export function stopMessage(change) {
  return `STOP WORK. You are the ${change.leader ? "leader" : "partner"} of conflict pair ${change.pair}. Do no further work on this plan until the coordinator or the other plan's orchestrator messages you about this pair.`
}

/** Return a one-line-per-side summary the coordinator reads after each change. */
export function describeHolds(pairs) {
  if (!pairs.length) return "No holds are armed."
  return pairs
    .flatMap((record) =>
      record.sides.map((side) => {
        const notes = [record.leading === side.plan && "leading", side.reached && "reached", record.channel && "channel open"].filter(Boolean)
        const where = side.phase === null ? "coding-done (stops at its next status change or phase start)" : `held before phase ${side.phase}`
        return `${record.pair}: ${side.plan} ${where}${notes.length ? ` (${notes.join(", ")})` : ""}`
      }),
    )
    .join("\n")
}
