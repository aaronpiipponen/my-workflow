// The user test's run state, its settings and a plan's user story suite.
//
// One run belongs to one plan worktree and lives at
// `<workspace root>/.opencode/coordinator/user-test/<plan>.json`. Its `jobs` list is the whole
// queue: every story's A and B tester job, then the merger job. The settings come from
// `LOCAL/user-test.json`, and the stories come from
// `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/<epic>/<story>/`, where each story holds `A.md` and
// `B.md`.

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

/** Delete one plan worktree's run state. */
export function clearUserTest(root, plan) {
  const file = userTestFile(root, plan)
  if (existsSync(file)) unlinkSync(file)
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
  if (typeof settings.base_url !== "string" || !settings.base_url.trim()) {
    throw new Error(`${file}: "base_url" must name the address under test`)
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
  if (
    settings.settle_ms !== undefined &&
    (!Number.isInteger(settings.settle_ms) || settings.settle_ms < 0 || settings.settle_ms > 10_000)
  ) {
    throw new Error(`${file}: "settle_ms" must be a whole number of milliseconds from 0 to 10000`)
  }
  return settings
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
  jobs.push({ agent: "user-story-writer", id: null, status: "queued" })
  return jobs
}

/** Return `MemAvailable` from Linux `/proc/meminfo`, in GiB. */
export function availableMemoryGiB(file = "/proc/meminfo") {
  const line = readFileSync(file, "utf8").split("\n").find((row) => row.startsWith("MemAvailable:"))
  if (!line) throw new Error(`${file} has no MemAvailable line`)
  const kib = Number(line.split(/\s+/)[1])
  if (!Number.isFinite(kib)) throw new Error(`${file}: MemAvailable is not a number`)
  return kib / 1024 / 1024
}
