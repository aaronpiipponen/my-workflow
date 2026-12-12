// The user test's run state and a plan's user story suite.
//
// One run belongs to one plan worktree and lives at
// `<workspace root>/.opencode/coordinator/user-test/<plan>.json`. Its `jobs` list is the whole
// queue: every story's A and B tester job, then the merger job. The stories come from
// `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/<epic>/<story>/`, where each story holds `A.md` and
// `B.md`. The reason the last `/user-test` command failed is kept beside the run state, in
// `<plan>.failure.json`, because the command reports a failure only as a notice.

import { existsSync, readdirSync, readFileSync, unlinkSync } from "node:fs"
import path from "node:path"

import { planDir } from "./plans.js"
import { readState, stateDir, writeState } from "./state.js"

/** The file that holds one plan worktree's run state. */
export function userTestFile(root, plan) {
  return path.join(stateDir(root), "user-test", `${plan}.json`)
}

/** Read one plan worktree's run state; a missing file means no run is active. */
export function readUserTest(root, plan) {
  return readState(userTestFile(root, plan), null)
}

/** Write one plan worktree's run state whole. */
export function writeUserTest(root, plan, state) {
  writeState(userTestFile(root, plan), state)
}

/**
 * Apply one change to a plan worktree's run state and write it back in one synchronous step.
 *
 * `change` mutates the state read from disk and must stay synchronous: an `await` between the read
 * and the write lets another change overwrite this one, so a settle and a `/tester-close` never
 * overwrite each other. Returns the written state, or null when the run is gone.
 */
export function updateUserTest(root, plan, change) {
  const state = readUserTest(root, plan)
  if (!state) return null
  change(state)
  writeUserTest(root, plan, state)
  return state
}

/** Delete one plan worktree's run state. */
export function clearUserTest(root, plan) {
  const file = userTestFile(root, plan)
  if (existsSync(file)) unlinkSync(file)
}

/** The file that holds the reason the last `/user-test` command of a plan worktree failed. */
export function userTestFailureFile(root, plan) {
  return path.join(stateDir(root), "user-test", `${plan}.failure.json`)
}

/** Record why a `/user-test` command failed. */
export function writeUserTestFailure(root, plan, message) {
  writeState(userTestFailureFile(root, plan), { at: new Date().toISOString(), message })
}

/** Delete the recorded failure of a plan worktree's last `/user-test` command. */
export function clearUserTestFailure(root, plan) {
  const file = userTestFailureFile(root, plan)
  if (existsSync(file)) unlinkSync(file)
}

/** The directory that holds one plan's user story suite. */
export function storyRoot(root, plan) {
  return path.join(planDir(root, plan), "user-stories")
}

/**
 * Read a plan's story pairs in folder order.
 *
 * A pair is an epic folder holding a story folder with both `A.md` and `B.md`; a folder missing
 * either file is not a story. `context` lists the other files beside them.
 */
export function storyPairs(root, plan) {
  const base = storyRoot(root, plan)
  if (!existsSync(base)) return []
  const found = []
  for (const epic of readdirSync(base, { withFileTypes: true })) {
    if (!epic.isDirectory()) continue
    const epicDir = path.join(base, epic.name)
    for (const story of readdirSync(epicDir, { withFileTypes: true })) {
      if (!story.isDirectory()) continue
      const directory = path.join(epicDir, story.name)
      const aFile = path.join(directory, "A.md")
      const bFile = path.join(directory, "B.md")
      if (!existsSync(aFile) || !existsSync(bFile)) continue
      const context = readdirSync(directory, { withFileTypes: true })
        .filter((entry) => entry.isFile() && !["A.md", "B.md", "report-A.md", "report-B.md"].includes(entry.name))
        .map((entry) => path.join(directory, entry.name))
        .sort()
      found.push({
        story: `${epic.name}/${story.name}`,
        directory,
        a: readFileSync(aFile, "utf8").trim(),
        b: readFileSync(bFile, "utf8").trim(),
        context,
      })
    }
  }
  return found.sort((left, right) => left.story.localeCompare(right.story))
}

/**
 * Build one run's whole queue in suite order.
 *
 * Each story contributes an A job then a B job; one merger job follows every tester. A job starts
 * queued with no session and no slot, and the scheduler records both when it starts the job.
 */
export function userTestJobs(stories) {
  const jobs = []
  for (const story of stories) {
    for (const variant of ["A", "B"]) {
      jobs.push({ story: story.story, variant, agent: "user-tester", id: null, status: "queued", slot: null })
    }
  }
  jobs.push({ agent: "user-report-merger", id: null, status: "queued" })
  return jobs
}

/**
 * Return the lowest tester slot no job holds, or null when every slot is taken.
 *
 * A running or paused tester holds its slot and its browser, so the run has `2 * n` slots in all.
 */
export function freeTesterSlot(state) {
  const used = new Set(state.jobs.filter((job) => job.agent === "user-tester" && job.slot !== null).map((job) => job.slot))
  for (let slot = 0; slot < 2 * state.n; slot += 1) {
    if (!used.has(slot)) return slot
  }
  return null
}

/** Return `MemAvailable` from Linux `/proc/meminfo`, in GiB. */
export function availableMemoryGiB(file = "/proc/meminfo") {
  const line = readFileSync(file, "utf8").split("\n").find((row) => row.startsWith("MemAvailable:"))
  if (!line) throw new Error(`${file} has no MemAvailable line`)
  const kib = Number(line.split(/\s+/)[1])
  if (!Number.isFinite(kib)) throw new Error(`${file}: MemAvailable is not a number`)
  return kib / 1024 / 1024
}
