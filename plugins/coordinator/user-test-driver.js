// Drive one plan's user test: take the run's locks, start detached tester sessions, settle their
// rounds, start the merger and advance the queue.
//
// The run state lives per plan worktree, so `/user-test continue`, `/user-test cancel` and
// `/tester-close` find it from any driver. The process-global maps live on the process, not the
// module: the service reloads a plugin whose files change, and a reloaded module must still see a
// run the previous load drives.

import { existsSync } from "node:fs"
import path from "node:path"

import { closeRunBrowser, closeTesterBrowser } from "../shared/browser-close.js"
import { lastRound, resolveAgent } from "../shared/session.js"
import { readLocks, releaseLock, resolveStore, takeLocks } from "./locks.js"
import {
  availableMemoryGiB,
  clearUserTest,
  clearUserTestFailure,
  freeTesterSlot,
  readUserTest,
  storyPairs,
  storyRoot,
  updateUserTest,
  userTestJobs,
  writeUserTest,
  writeUserTestFailure,
} from "./user-test.js"
import { readUserTestConfig } from "../shared/settings.js"

// The user tests this process drives. One process drives one run of one plan worktree at a time,
// and the key names the workspace root and the plan. The set lives on the process, not the module:
// the service reloads a plugin whose files change, and a reloaded module must still see a run the
// previous load is driving.
const DRIVING = Symbol.for("my-workflow.coordinator.user-test-driving")
const driving = (globalThis[DRIVING] ??= new Set())
// The round-end waiters, the round counts and the driver waiters of the user tests this process
// drives. They live on the process with `driving`, so a reload wakes the settlements the previous
// load started.
const ROUND_END_WAITERS = Symbol.for("my-workflow.coordinator.user-test-round-end-waiters")
const ROUND_COUNTS = Symbol.for("my-workflow.coordinator.user-test-round-counts")
const RESUMED_ROUNDS = Symbol.for("my-workflow.coordinator.user-test-resumed-rounds")
const ADVANCE_WAITERS = Symbol.for("my-workflow.coordinator.user-test-advance-waiters")
const runKey = (root, plan) => `${root}\n${plan}`

/** The error a user test raises when free memory is below `min_free_gib` with no tester running. */
class MemoryFloorError extends Error {}

// A settlement reads its session's last round and waits only when that round ended interrupted:
// the user's message started a new turn, which is no result. The round-end events the feed
// handles wake these waiters, so nothing polls the session.
const roundEnds = (globalThis[ROUND_END_WAITERS] ??= new Map())
// The round-end count per session. A `continue` prompt records the count, so its settlement
// accepts an outcome only from a round end that follows the prompt.
const rounds = (globalThis[ROUND_COUNTS] ??= new Map())
const wakeRoundEnd = (sessionID) => {
  const waiters = roundEnds.get(sessionID)
  if (!waiters) return
  roundEnds.delete(sessionID)
  for (const resolve of waiters) resolve()
}
// The round count when a resumed job received its `continue` prompt; its older round is not a
// result for that settlement.
const resumedAt = (globalThis[RESUMED_ROUNDS] ??= new Map())
// A /tester-close marks a job done while its run's driver waits for a settlement. The close
// wakes that driver to re-read the state, or drives the run itself when this process has none.
const advances = (globalThis[ADVANCE_WAITERS] ??= new Map())
const wakeAdvance = (key) => {
  const waiters = advances.get(key)
  if (!waiters) return
  advances.delete(key)
  for (const resolve of waiters) resolve()
}


/** Count a session's ended round and wake a settlement that waits for it. */
export function noteRoundEnd(sessionID) {
  if (rounds.has(sessionID)) rounds.set(sessionID, rounds.get(sessionID) + 1)
  wakeRoundEnd(sessionID)
}

/**
 * Build the user test driver for one plugin setup.
 *
 * The commands it returns close over the plugin's session service, its notice channel, the
 * session's workspace lookup, the lock stores and the helpers that release a lock and tell its new
 * holder.
 */
export function createUserTestDriver({ ctx, notify, workspaceOf, lockStores, liveWaiters, grant }) {
    // A browser user test needs its base URL answering before any run state or lock exists. A CLI
    // suite carries no base URL and skips the probe.
    const requireBaseUrl = async (config) => {
      if (!config.base_url) return
      let response
      try {
        response = await fetch(config.base_url, { signal: AbortSignal.timeout(3000) })
      } catch {
        throw new Error(`the user test base URL ${config.base_url} does not answer; start the server there before /user-test`)
      }
      if (!response.ok) {
        throw new Error(`the user test base URL ${config.base_url} does not answer; start the server there before /user-test`)
      }
    }
    // A user test takes the run's locks, starts detached tester sessions, waits for them and has the
    // report merged. The state lives per plan worktree, so `continue` and `cancel` find the run.
    const releaseRunLocks = async (root, holder, resources) => {
      const storage = lockStores(root)
      for (const resource of [...resources].reverse()) {
        const store = [storage.workspace, storage.global].find((candidate) =>
          readLocks(candidate).some((lock) => lock.resource === resource && lock.holder === holder),
        )
        if (!store) continue
        const held = readLocks(store).find((lock) => lock.resource === resource)
        const waiters = await liveWaiters(held)
        const next = waiters.shift() ?? null
        const { granted } = releaseLock(store, { resource, caller: holder, next, waiters })
        if (granted) await grant(granted)
      }
    }
    // Take every named lock in sorted order under the run's identity, from the store that names it.
    // The run owns them, so no session can release or transfer them.
    const takeRunLocks = async (root, { names, plan, run, forceFrom = null }) => {
      const storage = lockStores(root)
      const entries = [...new Set(names)].sort().map((resource) => {
        if (!storage.workspace.settings.resources.includes(resource) && !storage.global.settings.resources.includes(resource)) {
          throw new Error(`"${resource}" from LOCAL/user-test.json is named by neither the workspace settings nor the machine-wide lock config`)
        }
        return { store: resolveStore(resource, storage), resource }
      })
      const options = { holder: run, plan, reason: `user test ${run}`, userTest: run }
      if (forceFrom) options.forceFrom = forceFrom
      const taken = takeLocks(entries, options)
      return {
        resources: taken.map((entry) => entry.resource),
        forced: taken.filter((entry) => entry.forcedFrom).map((entry) => ({ resource: entry.resource, holder: entry.forcedFrom })),
      }
    }
    const testerPrompt = (story, suffix, reportPath, config, plan) => {
      const lines = [
        `Test the ${suffix} version of the user story ${story.story} for the ${plan} plan.`,
        "",
        suffix === "A" ? story.a : story.b,
        ...(config.base_url ? ["", `Base URL: ${config.base_url}`] : []),
        ...(config.cli.length
          ? ["", `You may run these CLI commands with tester_cli:\n${config.cli.map((command) => `- ${command}`).join("\n")}`]
          : []),
        ...(config.base_url && story.context.length
          ? [
              "",
              `Files you can upload with tester_browser_upload:\n${story.context.map((file) => `- ${path.basename(file)}`).join("\n")}`,
            ]
          : []),
        "",
        `Write your report to \`${reportPath}\`, relative to this worktree.`,
      ]
      return lines.join("\n")
    }
    // The queue is one flat `jobs` list. The scheduler fills free tester slots from it, pauses on a
    // failed job, starts the merger once every tester is done, and ends when the merger is done.
    const jobWorktree = async (sessionID) => {
      const workspace = await workspaceOf(sessionID)
      if (!workspace.plan) throw new Error("/user-test runs only in a plan's worktree")
      return workspace
    }
    // The merged report's absolute and worktree-relative paths, and one story report's relative
    // path, so the prompts, the result messages and the finished check name the same files.
    const mergedReport = (root, plan) => {
      const file = path.join(storyRoot(root, plan), "report.md")
      return { file, relative: path.relative(root, file) }
    }
    const storyReport = (root, plan, story, variant) =>
      path.relative(root, path.join(storyRoot(root, plan), story, `report-${variant}.md`))
    const mergerPrompt = (root, plan, stories, report) => {
      const reports = stories.flatMap((story) => [
        `- ${story.story} A: ${storyReport(root, plan, story.story, "A")}`,
        `- ${story.story} B: ${storyReport(root, plan, story.story, "B")}`,
      ])
      return [
        `Merge the user test reports for the ${plan} plan into ${report}.`,
        "",
        "Report files:",
        ...reports,
        "",
        "Read each report. Write the merged list exactly as the injected user-stories guidance shows.",
      ].join("\n")
    }
    const pauseResult = (state, error) => {
      const paused = state.jobs
        .filter((job) => job.status === "paused")
        .map((job) => (job.agent === "user-report-merger" ? "the merger" : `the ${job.variant} tester for ${job.story}`))
      const reason = error ? `: ${error.message}` : paused.length ? `: ${paused.join(", ")} ended with an error` : ""
      return `User test ${state.run} paused${reason}. The run keeps its state and locks; run /user-test continue after the problem is fixed, or stop it with /user-test cancel.`
    }
    // One round has ended: success is done and frees the slot; any error is paused and keeps it. A
    // manual close already wrote done, so its recorded status wins and the round changes nothing.
    // The coordinator owns every close, so a done tester's context closes here and a paused tester
    // keeps its browser for continue.
    const closeTesterContext = async (id) => {
      try {
        await closeTesterBrowser(id)
      } catch (error) {
        console.error(`coordinator: closing the tester browser of ${id} failed: ${error.message}`)
      }
    }
    // A settlement reads its session's last round once, and again after each of its round-end
    // events, until that round ended succeeded or failed. A running round, an interrupted turn, or
    // no round yet is no result, so it waits for the next event rather than polling. A resumed
    // job's previous round is not a result either: its settlement accepts an outcome only from the
    // first round end after its `continue` prompt. `wanted` stops a settlement whose job a
    // /tester-close finished.
    const roundEnded = (sessionID) => {
      let wake
      const promise = new Promise((resolve) => (wake = resolve))
      const waiters = roundEnds.get(sessionID) ?? new Set()
      waiters.add(wake)
      roundEnds.set(sessionID, waiters)
      return {
        promise,
        forget: () => {
          waiters.delete(wake)
          if (!waiters.size && roundEnds.get(sessionID) === waiters) roundEnds.delete(sessionID)
        },
      }
    }
    const settleSession = async (sessionID, wanted) => {
      const resumedAtRound = resumedAt.get(sessionID)
      resumedAt.delete(sessionID)
      while (true) {
        // Register before reading, so a round end that arrives during the read wakes it.
        const { promise, forget } = roundEnded(sessionID)
        try {
          const { idle } = lastRound(await ctx.session.context({ sessionID }))
          const fresh = resumedAtRound === undefined || (rounds.get(sessionID) ?? 0) > resumedAtRound
          if (fresh && idle?.outcome === "succeeded") return "succeeded"
          if (fresh && idle?.outcome === "failed") return "failed"
          if (!wanted()) return null
          await promise
        } finally {
          forget()
        }
      }
    }
    const testerRunning = (root, plan, id) =>
      readUserTest(root, plan)?.jobs.find((entry) => entry.id === id)?.status === "running"
    const settleTester = async (root, plan, id) => {
      if (!testerRunning(root, plan, id)) return
      const outcome = await settleSession(id, () => testerRunning(root, plan, id))
      if (!outcome) return
      let closed = false
      updateUserTest(root, plan, (latest) => {
        const job = latest.jobs.find((entry) => entry.id === id)
        if (job?.status !== "running") return
        if (outcome === "succeeded") {
          job.status = "done"
          job.slot = null
          closed = true
        } else {
          job.status = "paused"
        }
      })
      if (closed) {
        rounds.delete(id)
        resumedAt.delete(id)
        await closeTesterContext(id)
      }
    }
    const settleMerger = async (root, plan) => {
      const mergerRunning = () =>
        readUserTest(root, plan)?.jobs.find((entry) => entry.agent === "user-report-merger")?.status === "running"
      const job = readUserTest(root, plan)?.jobs.find((entry) => entry.agent === "user-report-merger")
      if (job?.status !== "running") return
      const outcome = await settleSession(job.id, mergerRunning)
      if (!outcome) return
      updateUserTest(root, plan, (latest) => {
        const target = latest.jobs.find((entry) => entry.agent === "user-report-merger")
        if (target?.status !== "running") return
        target.status = outcome === "succeeded" ? "done" : "paused"
      })
      if (outcome === "succeeded") {
        rounds.delete(job.id)
        resumedAt.delete(job.id)
      }
    }
    // Every started job has one waiting round; the scheduler waits on a race of them, so one settle
    // never overwrites another's read of the state file.
    const waits = new Map()
    const watch = (id, settle) => {
      if (waits.has(id)) return waits.get(id)
      const promise = settle().finally(() => waits.delete(id))
      waits.set(id, promise)
      return promise
    }
    // The driver waits for a settlement, and a /tester-close of another job of its run wakes it to
    // re-read the state instead of leaving it on a job that is done.
    const driveOn = async (key, promises) => {
      let wake
      const woken = new Promise((resolve) => (wake = resolve))
      const waiters = advances.get(key) ?? new Set()
      waiters.add(wake)
      advances.set(key, waiters)
      try {
        await Promise.race([...promises, woken])
      } finally {
        waiters.delete(wake)
        if (!waiters.size && advances.get(key) === waiters) advances.delete(key)
      }
    }
    // Forget a run's resume marks and round counts; its jobs are done, gone or cancelled.
    const forgetResumed = (state) => {
      for (const job of state?.jobs ?? []) {
        if (!job.id) continue
        rounds.delete(job.id)
        resumedAt.delete(job.id)
      }
    }
    // Pause a resumed job whose `continue` prompt failed; it keeps its id and, for a tester, its slot.
    const pauseStarted = (root, plan, id) =>
      updateUserTest(root, plan, (latest) => {
        const job = latest.jobs.find((entry) => entry.id === id)
        if (job?.status === "running") job.status = "paused"
      })
    // A job whose first prompt failed never received its story or instructions, so a later
    // `continue` could not resume it. It goes back to the queue, frees its slot, and the empty
    // session is archived; the next drive starts the job in a new session.
    const requeueStarted = async (root, plan, id) => {
      updateUserTest(root, plan, (latest) => {
        const job = latest.jobs.find((entry) => entry.id === id)
        if (job?.status !== "running") return
        job.id = null
        job.status = "queued"
        if (job.agent === "user-tester") job.slot = null
      })
      await ctx.session.update({ sessionID: id, archived: true })
    }
    // Stop a session whose run was cancelled between its start and the write of its job.
    const abandon = (id) =>
      ctx.session
        .interrupt({ sessionID: id })
        .catch((error) => console.error(`coordinator: stopping the session ${id} of a cancelled user test failed: ${error.message}`))
    // Start one queued tester into a free slot. The session is created first because its id is what
    // the job records: a failure before it exists leaves the job queued, and a failed first prompt
    // puts the job back in the queue.
    const startTester = async ({ root, plan, directory, config, run, job, story, agent }) => {
      const created = await ctx.session.create({
        agent: agent.id,
        location: { directory },
        title: `User test ${job.variant}: ${job.story}`,
        metadata: { userTestContext: story.context, userTestRun: run },
      })
      if (!created?.id) throw new Error(`the ${job.variant} tester session for ${job.story} was not created`)
      const updated = updateUserTest(root, plan, (latest) => {
        const entry = latest.jobs.find(
          (candidate) => candidate.agent === "user-tester" && candidate.story === job.story && candidate.variant === job.variant,
        )
        const slot = freeTesterSlot(latest)
        if (slot === null) throw new Error(`user test ${latest.run} has no free tester slot`)
        entry.id = created.id
        entry.status = "running"
        entry.slot = slot
      })
      if (!updated) return abandon(created.id)
      try {
        await ctx.session.prompt({
          sessionID: created.id,
          text: testerPrompt(story, job.variant, storyReport(root, plan, job.story, job.variant), config, plan),
        })
      } catch (error) {
        await requeueStarted(root, plan, created.id)
        throw error
      }
      watch(created.id, () => settleTester(root, plan, created.id))
    }
    const startMerger = async ({ root, plan, directory, stories, report, agent }) => {
      const created = await ctx.session.create({ agent: agent.id, location: { directory }, title: `User test merge: ${plan}` })
      if (!created?.id) throw new Error("the merger session was not created")
      const updated = updateUserTest(root, plan, (latest) => {
        const job = latest.jobs.find((entry) => entry.agent === "user-report-merger")
        job.id = created.id
        job.status = "running"
      })
      if (!updated) return abandon(created.id)
      try {
        await ctx.session.prompt({ sessionID: created.id, text: mergerPrompt(root, plan, stories, report) })
      } catch (error) {
        await requeueStarted(root, plan, created.id)
        throw error
      }
      watch(created.id, () => settleMerger(root, plan))
    }
    const driveUserTest = async ({ root, plan, directory, config, state, stories, tester, merger }) => {
      const key = runKey(root, plan)
      const byName = new Map(stories.map((story) => [story.story, story]))
      const report = mergedReport(root, plan)
      while (true) {
        // A done tester frees its slot here, including one a manual /tester-close marked done.
        state = updateUserTest(root, plan, (latest) => {
          for (const job of latest.jobs) {
            if (job.agent === "user-tester" && job.status === "done") job.slot = null
          }
        })
        if (!state) return { cancelled: true }

        // Fill every free slot with the next queued tester in suite order. A paused tester keeps
        // its slot and its browser; a slot another tester frees takes the next queued tester.
        while (true) {
          state = readUserTest(root, plan)
          if (!state) return { cancelled: true }
          const next = state.jobs.find((job) => job.agent === "user-tester" && job.status === "queued")
          if (!next || freeTesterSlot(state) === null) break
          if (availableMemoryGiB() < config.min_free_gib) {
            if (state.jobs.some((job) => job.agent === "user-tester" && job.status === "running")) break
            throw new MemoryFloorError(`MemAvailable is below min_free_gib (${config.min_free_gib} GiB); free memory before the user test`)
          }
          const story = byName.get(next.story)
          if (!story) throw new Error(`user test job names no story: ${next.story}`)
          await startTester({ root, plan, directory, config, run: state.run, job: next, story, agent: tester })
        }

        const testers = state.jobs.filter((job) => job.agent === "user-tester")
        const mergerJob = state.jobs.find((job) => job.agent === "user-report-merger")
        const running = testers.filter((job) => job.status === "running")
        if (running.length) {
          await driveOn(
            key,
            running.map((job) => watch(job.id, () => settleTester(root, plan, job.id))),
          )
          continue
        }
        // Nothing runs: a queued tester left means every slot is held by a paused tester.
        if (testers.some((job) => job.status === "queued" || job.status === "paused")) return { paused: true, state }
        if (mergerJob.status === "queued") {
          await startMerger({ root, plan, directory, stories, report: report.relative, agent: merger })
          continue
        }
        if (mergerJob.status === "paused") return { paused: true, state }
        if (mergerJob.status === "running") {
          await driveOn(key, [watch(mergerJob.id, () => settleMerger(root, plan))])
          continue
        }
        if (!existsSync(report.file)) throw new Error(`the user test merger finished without writing ${report.file}`)
        await releaseRunLocks(root, state.run, state.locks ?? [])
        const failure = await closeRunContext(state.run)
        forgetResumed(state)
        clearUserTest(root, plan)
        return { report: report.file, failure }
      }
    }
    // Close one run's Chromium from the coordinator. The returned text names a failure so the
    // command's result carries it, and an empty string means the browser closed.
    const closeRunContext = async (run) => {
      try {
        await closeRunBrowser(run)
        return ""
      } catch (error) {
        console.error(`coordinator: closing the browser of user test ${run} failed: ${error.message}`)
        return ` The browser of user test ${run} could not be closed.`
      }
    }
    // Stop every started job of a run and close its testers' browsers. One failure does not stop
    // the rest; the returned text names every session or browser that would not stop, and is empty
    // when all of them did.
    const stopRunJobs = async (state) => {
      const uninterrupted = []
      const unclosed = []
      for (const job of state.jobs) {
        if (!job.id || (job.status !== "running" && job.status !== "paused")) continue
        try {
          await ctx.session.interrupt({ sessionID: job.id })
        } catch (error) {
          uninterrupted.push(job.id)
          console.error(`coordinator: interrupting ${job.id} failed: ${error.message}`)
        }
      }
      for (const job of state.jobs) {
        if (job.agent !== "user-tester" || !job.id || (job.status !== "running" && job.status !== "paused")) continue
        try {
          await closeTesterBrowser(job.id)
        } catch (error) {
          unclosed.push(job.id)
          console.error(`coordinator: closing the tester browser of ${job.id} failed: ${error.message}`)
        }
      }
      return [
        uninterrupted.length ? ` Sessions that could not be interrupted: ${uninterrupted.join(", ")}.` : "",
        unclosed.length ? ` Tester browsers that could not be closed: ${unclosed.join(", ")}.` : "",
      ].join("")
    }
    // Stop every started job, release the run's locks and delete its state after a scheduler error;
    // the reports written so far stay beside the stories. The error names any session or browser
    // that would not stop, so the command's failure message carries it.
    const failUserTest = async (root, plan, state, error) => {
      const current = readUserTest(root, plan) ?? state
      const failures = [await stopRunJobs(current), await closeRunContext(current.run)].join("")
      await releaseRunLocks(root, current.run, current.locks ?? [])
      forgetResumed(current)
      clearUserTest(root, plan)
      if (failures) error.message = `${error.message}.${failures}`
    }
    // The /user-test command has no tool message context, so it resolves its child agents directly.
    const startUserTest = async (argument, context) => {
      const { root, directory, plan } = await jobWorktree(context.sessionID)
      clearUserTestFailure(root, plan)
      const active = readUserTest(root, plan)
      if (active) {
        throw new Error(
          `a user test is already running for ${plan} (${active.run}, started ${active.started}); use /user-test continue or /user-test cancel`,
        )
      }
      const config = readUserTestConfig(root)
      await requireBaseUrl(config)
      const text = (argument ?? "").trim()
      const tokens = text ? text.split(/\s+/) : []
      const forceForm = (tokens[0] ?? "").toLowerCase() === "force"
      let countText = ""
      if (forceForm) countText = tokens[1] ?? ""
      else countText = tokens[0] ?? ""
      if (tokens.length > (forceForm ? 2 : 1)) {
        throw new Error('/user-test takes a story pair count, "force", "force <N>", "continue" or "cancel"')
      }
      const n = countText ? Number(countText) : Math.max(1, Math.floor(config.max_pairs / 2))
      if (!/^\d+$/.test(countText || "1") || n < 1) {
        throw new Error('/user-test takes a story pair count, "force", "force <N>", "continue" or "cancel"')
      }
      const forceFrom = forceForm ? context.sessionID : null
      if (n > config.max_pairs) {
        throw new Error(`N=${n} is above max_pairs=${config.max_pairs} in LOCAL/user-test.json`)
      }
      const stories = storyPairs(root, plan)
      if (!stories.length) {
        throw new Error(`no user stories under ${storyRoot(root, plan)}; write <epic>/<story>/A.md and B.md first`)
      }
      const tester = await resolveAgent(ctx, "user-tester")
      const merger = await resolveAgent(ctx, "user-report-merger")
      const run = `ut-${Date.now()}`
      const names = config.locks
      const { resources: locks, forced } = await takeRunLocks(root, { names, plan, run, forceFrom })
      const state = {
        run,
        plan,
        worktree: directory,
        holder: context.sessionID,
        started: new Date().toISOString(),
        locks,
        n,
        jobs: userTestJobs(stories),
      }
      const key = runKey(root, plan)
      let written = false
      driving.add(key)
      try {
        writeUserTest(root, plan, state)
        written = true
        const pairCount = `${n} pair${n === 1 ? "" : "s"} in flight`
        const storyCount = `${stories.length} stor${stories.length === 1 ? "y" : "ies"} queued`
        const forcedText = forced.length
          ? ` Force-taken locks: ${forced.map((entry) => `"${entry.resource}" from session ${entry.holder}`).join(", ")}.`
          : ""
        await notify(context.sessionID, `User test ${run} started: ${pairCount}, ${storyCount}.${forcedText}`)
        const result = await driveUserTest({ root, plan, directory, config, state, stories, tester, merger })
        if (result.cancelled) return `User test ${run} was cancelled. Its partial reports stay beside the stories.`
        if (result.paused) return pauseResult(readUserTest(root, plan) ?? state)
        return `User test ${run} finished. Report: ${mergedReport(root, plan).relative}${result.failure ?? ""}`
      } catch (error) {
        // Only a run that never reached its state file, or one that lost its memory floor, leaves
        // nothing behind; any other error keeps the run and its browsers for continue.
        if (!written || error instanceof MemoryFloorError) {
          await failUserTest(root, plan, state, error)
          throw error
        }
        return pauseResult(readUserTest(root, plan) ?? state, error)
      } finally {
        driving.delete(key)
      }
    }
    // Everything one drive of a plan's run needs: its worktree, its config, its story pairs and the
    // two child agents. `/user-test continue` and `/tester-close` both advance a run with it.
    const userTestDrive = async (root, plan, directory) => ({
      root,
      plan,
      directory,
      config: readUserTestConfig(root),
      stories: storyPairs(root, plan),
      tester: await resolveAgent(ctx, "user-tester"),
      merger: await resolveAgent(ctx, "user-report-merger"),
    })
    // Continue every paused job and drive the queue again after an error, a memory stop, or a
    // restart that left jobs `running`.
    const continueUserTest = async (context) => {
      const { root, directory, plan } = await jobWorktree(context.sessionID)
      const key = runKey(root, plan)
      if (driving.has(key)) throw new Error(`this process is already driving the ${plan} user test; wait for it to pause or finish`)
      const state = readUserTest(root, plan)
      if (!state) throw new Error(`no user test is running for ${plan}; start one with /user-test`)
      const cancelled = () => `User test ${state.run} was cancelled. Its partial reports stay beside the stories.`
      await requireBaseUrl(readUserTestConfig(root))
      // Register before resolving the agents, so a /tester-close in the meantime sees this driver.
      driving.add(key)
      try {
        // Resolve the drive before any job is resumed, so a failed agent or config read leaves
        // every paused job paused and resumable.
        const drive = await userTestDrive(root, plan, directory)
        // A job whose `continue` fails stays paused; the others resume and the queue is driven, so
        // no resumed job is left running without a driver.
        let resumeError = null
        for (const candidate of state.jobs.filter((entry) => entry.status === "paused")) {
          // A /tester-close may have finished this job while the drive setup above ran.
          const job = readUserTest(root, plan)?.jobs.find((entry) => entry.id === candidate.id)
          if (job?.status !== "paused") continue
          const marked = updateUserTest(root, plan, (latest) => {
            const entry = latest.jobs.find((candidate) => candidate.id === job.id)
            if (entry?.status === "paused") entry.status = "running"
          })
          if (!marked) return cancelled()
          // The job's previous round ended failed; only a round end after this prompt is its result.
          const mark = rounds.get(job.id) ?? 0
          rounds.set(job.id, mark)
          resumedAt.set(job.id, mark)

          try {
            await ctx.session.prompt({ sessionID: job.id, text: "continue" })
          } catch (error) {
            resumedAt.delete(job.id)
            pauseStarted(root, plan, job.id)
            resumeError ??= error
          }
        }
        const result = await driveUserTest({ ...drive, state })
        if (result.cancelled) return cancelled()
        if (result.paused) return pauseResult(readUserTest(root, plan) ?? state, resumeError)
        return `User test ${state.run} finished. Report: ${mergedReport(root, plan).relative}${result.failure ?? ""}`
      } catch (error) {
        if (error instanceof MemoryFloorError) {
          await failUserTest(root, plan, state, error)
          throw error
        }
        return pauseResult(readUserTest(root, plan) ?? state, error)
      } finally {
        driving.delete(key)
      }
    }
    const cancelUserTest = async (context) => {
      const { root, plan } = await jobWorktree(context.sessionID)
      const state = readUserTest(root, plan)
      if (!state) throw new Error(`no user test is running for ${plan}`)
      let failures = ""
      try {
        failures = [await stopRunJobs(state), await closeRunContext(state.run)].join("")
      } finally {
        await releaseRunLocks(root, state.run, state.locks ?? [])
        forgetResumed(state)
        clearUserTest(root, plan)
      }
      return `Cancelled user test ${state.run}; its partial reports stay beside the stories.${failures}`
    }
    // Advance a run after one of its jobs ended without a round end. A driver that waits
    // re-reads the state; otherwise this process drives the next queued tester or the merger.
    // Returns the drive's result text when it drove and null when it only woke the running driver.
    const advanceUserTest = async (root, plan, directory) => {
      const key = runKey(root, plan)
      if (driving.has(key)) {
        wakeAdvance(key)
        return null
      }
      const state = readUserTest(root, plan)
      if (!state) return null
      driving.add(key)
      try {
        const result = await driveUserTest({ ...(await userTestDrive(root, plan, directory)), state })
        if (result.cancelled) return `User test ${state.run} was cancelled. Its partial reports stay beside the stories.`
        if (result.paused) return pauseResult(readUserTest(root, plan) ?? state)
        return `User test ${state.run} finished. Report: ${mergedReport(root, plan).relative}${result.failure ?? ""}`
      } catch (error) {
        if (error instanceof MemoryFloorError) {
          await failUserTest(root, plan, state, error)
          throw error
        }
        return pauseResult(readUserTest(root, plan) ?? state, error)
      } finally {
        driving.delete(key)
      }
    }
    // The user's /tester-close command calls this directly. No tester tool exists, so a tester
    // cannot close itself.
    const closeTester = async (sessionID) => {
      const { root, directory, plan, session } = await workspaceOf(sessionID)
      if (session?.agent !== "user-tester") throw new Error("/tester-close runs only in a user-tester session")
      if (!plan) throw new Error("/tester-close runs only in a plan's worktree")
      const state = readUserTest(root, plan)
      if (!state) throw new Error(`no user test is running for ${plan}`)
      const job = state.jobs.find((entry) => entry.agent === "user-tester" && entry.id === sessionID)
      if (!job) throw new Error("this tester session is not a job of the run")
      // A second close on a finished job is a no-op, not another interrupt of an idle session.
      if (job.status === "done") {
        await closeTesterContext(sessionID)
        return `The ${job.variant} tester for ${job.story} is already closed.`
      }
      updateUserTest(root, plan, (latest) => {
        const entry = latest.jobs.find((candidate) => candidate.agent === "user-tester" && candidate.id === sessionID)
        if (entry) entry.status = "done"
      })
      rounds.delete(sessionID)
      resumedAt.delete(sessionID)
      await closeTesterContext(sessionID)
      // A settlement that waited for this tester's next round stops; the close is its result.
      wakeRoundEnd(sessionID)
      // The command itself runs outside the tester's model turn. End a busy turn after the command
      // result is delivered; a paused tester has no turn left to end.
      if ((session?.time?.busy ?? 0) > (session?.time?.idle ?? 0)) {
        setTimeout(() => {
          ctx.session
            .interrupt({ sessionID })
            .catch((error) => console.error(`coordinator: ending the closed tester ${sessionID} failed: ${error.message}`))
        }, 0)
      }
      // The run moves on from wherever it is: a running driver re-reads the state, and otherwise
      // this close drives the next queued tester or the merger.
      const advanced = await advanceUserTest(root, plan, directory)
      const closed = `Closed the ${job.variant} tester for ${job.story}`
      return advanced ? `${closed}. ${advanced}` : `${closed}; the run continues.`
    }

    // A command's failure reaches the person only as a notice, so its reason is kept for a reader
    // that has no terminal. A session outside a workspace or a plan worktree has no run to record
    // it for.
    const recordFailure = async (sessionID, message) => {
      let workspace
      try {
        workspace = await workspaceOf(sessionID)
      } catch (error) {
        if (error.message === "this session is not in a workspace") return
        throw error
      }
      if (workspace.plan) writeUserTestFailure(workspace.root, workspace.plan, message)
    }

  return { startUserTest, continueUserTest, cancelUserTest, closeTester, recordFailure }
}
