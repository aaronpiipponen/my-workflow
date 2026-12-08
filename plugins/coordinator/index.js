// Coordinate plan orchestrators that work in parallel, each on its own worktree of one workspace.
//
// `/coordinator-link`, typed by the user in a plan orchestrator's chat, links that session to the
// workspace's coordinator session, starting the coordinator in the workspace root first when there
// is none; the terminal UI then opens the new session. The coordinator learns about linked plans
// only through messages appended to its conversation: each plan once when linked, then one feed
// message per finished orchestrator round with the orchestrator's message, its children's reports,
// the plan's changes and any hold it reached. In a plan, `phase_subagent` starts every phase
// implementer and records the phase on its session. The coordinator arms hold pairs that make
// `phase_subagent` refuse a held phase, opens a channel through which the leading orchestrator talks to its
// partner, and the leader closes it when the overlap is settled. Every session may lock the
// workspace's shared resources and the machine-wide ones a global config names. Workspace state
// lives in `<workspace root>/.opencode/coordinator/`. The machine-wide lock config and its registry
// live in the global config's directory.

import { existsSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

import { closeRunBrowser, closeTesterBrowser } from "../shared/browser-close.js"
import { readWorkspaces } from "../shared/bindings.js"
import { branchOf, planOf, rootOf } from "../shared/location.js"
import { workflowNotice } from "../shared/notify.js"
import { coordinatorModel, readSettings, readUserTestConfig } from "../shared/settings.js"
import { assertSubagentAllowed, assistantText, errorText, lastRound, resolveAgent } from "../shared/session.js"
import { planChanges, planSnapshot, reportSummary, unlistedFiles } from "./feed.js"
import {
  armPair,
  describeHolds,
  HELD_AGENT,
  holdFor,
  holdMessage,
  ledPair,
  markReached,
  openChannel,
  pairOfPlan,
  readHolds,
  releasePair,
  removedHolds,
  sharedDesign,
  sidesOf,
} from "./holds.js"
import { readInbox, writeInbox } from "./inbox.js"
import {
  describeLocks,
  isUserTestLock,
  lockOwner,
  readLocks,
  readYields,
  releaseLock,
  removeYield,
  requestLocks,
  resolveStore,
  stores,
  takeLocks,
  workspaceStore,
} from "./locks.js"
import { phaseStatuses, planDir } from "./plans.js"
import { LockReminders, lowestActiveAncestor, REMINDER_CHECK_MS } from "./reminders.js"
import { Coordinator } from "./rpc.js"
import { linkSession, readLinks, sessionOfPlan, unlinkSession } from "./state.js"
import {
  availableMemoryGiB,
  clearUserTest,
  freeTesterSlot,
  readUserTest,
  storyPairs,
  storyRoot,
  updateUserTest,
  userTestJobs,
  writeUserTest,
} from "./user-test.js"

// Both subagent tools start a child; in a plan, `phase_subagent` starts every phase implementer.
const SUBAGENT_TOOLS = new Set(["subagent", "subagent_foreground"])
const PHASE_TOOL = "phase_subagent"
const COORDINATOR_AGENT = "coordinator"
// The plugin directory holds the coordinator's machine-wide lock config and its registry.
const PLUGIN_DIR = path.dirname(fileURLToPath(import.meta.url))
const ROUND_ENDS = ["session.execution.succeeded", "session.execution.failed", "session.execution.interrupted"]
const FEED_EVENTS = ["session.created", "session.text.ended", "session.compaction.ended", ...ROUND_ENDS]
// How many of an orchestrator's latest user and assistant messages a refresh after compaction sends.
const REFRESH_MESSAGES = 20
const METADATA = { coordinator: true }
// The hint a queued lock request appends once: wait in the foreground, or keep working for the wake.
const WAIT_HINT =
  "If you can't do anything useful without it, call lock_wait; it returns when every lock you are queued for is yours. Otherwise keep working; you will be woken with LOCK GRANTED."
// How often lock_wait reads the registries while it waits.
const LOCK_WAIT_MS = 2000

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

export default {
  id: "coordinator",

  async setup(ctx) {
    // The terminal UI loads the same entry without these services; its part is tui.js.
    if (typeof ctx?.tool?.hook !== "function" || typeof ctx?.tool?.transform !== "function") return

    const location = ctx.location?.directory ?? ""
    const locationRoot = location ? rootOf(location) : null
    const locationPlan = locationRoot ? planOf(location) : null
    // The machine-wide lock config every registered workspace respects, and its registry beside it.
    const globalConfig = ctx.options?.config ?? path.join(PLUGIN_DIR, "config.json")
    const lockStores = (root) => stores(root, globalConfig)
    // The workflow plugin's workspace registry, which names every workspace the lock graph spans.
    const bindingsFile = ctx.options?.bindings ?? path.join(PLUGIN_DIR, "..", "workflow", "bindings.json")
    // The session's workspace, the machine-wide registry and every registered workspace's registry.
    // A registered path without LOCAL/workspace.json is no workspace and contributes no registry.
    const graphOf = (root) => {
      const storage = lockStores(root)
      const all = [storage.workspace, storage.global]
      const seen = new Set(all.map((store) => store.file))
      for (const registered of readWorkspaces(bindingsFile)) {
        const registeredRoot = path.resolve(registered)
        if (!existsSync(path.join(registeredRoot, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"))) continue
        const store = workspaceStore(registeredRoot)
        if (seen.has(store.file)) continue
        seen.add(store.file)
        all.push(store)
      }
      return { storage, stores: all }
    }

    const info = (sessionID) => ctx.session.get({ sessionID })
    const workspaceOf = async (sessionID) => {
      const session = await info(sessionID)
      const directory = session?.location?.directory
      const root = directory && rootOf(directory)
      if (!root) throw new Error("this session is not in a workspace")
      return { session, directory, root, plan: planOf(directory) }
    }
    // A note in a session's conversation that does not start a turn. The terminal shows only the
    // description, so it carries the note's first line. Agent-state notes only: command results
    // use notify, so they never enter a conversation.
    const note = (sessionID, text) =>
      ctx.session.synthetic({ sessionID, text, description: `coordinator: ${text.split("\n")[0]}`, resume: false })
    // A result for the person, shown as a toast by the terminal showing the session. The workflow
    // RPC channel already has that listener; the coordinator event is the fallback.
    const notify = async (sessionID, message) => {
      if (await workflowNotice(location, sessionID, message)) return
      if (rpc?.events?.emit) await rpc.events.emit("notice", { sessionID, message })
      else console.log(`coordinator: no terminal to show the notice for ${sessionID}: ${message}`)
    }
    // A message that starts or queues a turn.
    const tell = (sessionID, text) => ctx.session.prompt({ sessionID, text, metadata: METADATA })

    // A deleted session cannot be read and yields null; any other failure is thrown.
    const existing = async (sessionID) => {
      try {
        return await info(sessionID)
      } catch (error) {
        if (!/not ?found/i.test(`${error?._tag ?? ""} ${error?.message ?? ""}`)) throw error
        return null
      }
    }

    // A coordinator session that was deleted or archived is replaced on the next link.
    const liveCoordinator = async (root) => {
      const { coordinator } = readLinks(root)
      if (!coordinator) return null
      const session = await existing(coordinator)
      return session && !session.time?.archived ? coordinator : null
    }

    const requireCoordinator = async (sessionID) => {
      const workspace = await workspaceOf(sessionID)
      if (workspace.session?.agent !== COORDINATOR_AGENT) throw new Error("only the coordinator session may do this")
      return workspace.root
    }

    const linkedPlan = async (sessionID) => {
      const { root } = await workspaceOf(sessionID)
      const plan = readLinks(root).linked[sessionID]
      if (!plan) throw new Error("this session is not linked to the coordinator; the user links it with /coordinator-link")
      return { root, plan }
    }

    // What this location's linked orchestrator did in the current round, sent at the round's end.
    // It is kept on disk, so a plugin reload in the middle of a round loses no report.
    const inbox = locationPlan ? readInbox(locationRoot, locationPlan) : { pending: [], children: {}, lastText: {} }
    const save = () => locationPlan && writeInbox(locationRoot, locationPlan, inbox)
    const addPending = (text) => {
      inbox.pending.push(text)
      save()
    }

    // A closed plan's folder moves to `PLANS/archive/`, so its orchestrator leaves the coordinator.
    // Returns whether the plan was closed.
    const closeIfArchived = async (root, plan) => {
      if (existsSync(path.join(planDir(root, plan), "full-plan.md"))) return false
      const orchestrator = sessionOfPlan(readLinks(root), plan)
      if (!orchestrator) return true
      unlinkSession(root, orchestrator)
      const coordinator = await liveCoordinator(root)
      if (coordinator) await tell(coordinator, `PLAN CLOSED: ${plan} is archived and no longer linked; drop it from your picture.`)
      return true
    }

    const flush = async (root, plan) => {
      if (await closeIfArchived(root, plan)) {
        inbox.pending = []
        save()
        return
      }
      const coordinator = await liveCoordinator(root)
      if (!coordinator) throw new Error(`the coordinator of ${root} is gone; link a session again to restart it`)
      const changes = await planChanges(root, plan)
      const removed = removedHolds(root, readHolds(root), plan).map(
        ({ pair, phase }) => `HELD PHASE REMOVED: ${plan}'s status table no longer lists phase ${phase} as a phase to implement; it is held in pair ${pair}.`,
      )
      const parts = [`FEED from ${plan}`, ...inbox.pending, ...removed, changes].filter(Boolean)
      await tell(coordinator, parts.join("\n\n"))
      inbox.pending = []
      save()
    }

    // After the coordinator's conversation is compacted, each worktree's instance sends it its plan
    // again: the whole full plan, its touched-files blocks and the orchestrator's last messages.
    const refresh = async (coordinator) => {
      const orchestrator = sessionOfPlan(readLinks(locationRoot), locationPlan)
      if (!orchestrator) return
      // Only the text of user and assistant messages counts, so the window never starts at a tool result.
      const messages = (await ctx.session.context({ sessionID: orchestrator }))
        .flatMap((message) => {
          const text = message.type === "user" ? message.text?.trim() : message.type === "assistant" ? assistantText(message) : ""
          return text ? [`${message.type === "user" ? "User" : "Orchestrator"}: ${text}`] : []
        })
        .slice(-REFRESH_MESSAGES)
      await note(
        coordinator,
        [
          `REFRESH after compaction: ${locationPlan} (orchestrator session ${orchestrator})`,
          planSnapshot(locationRoot, locationPlan),
          `The orchestrator's last ${messages.length} messages:\n\n${messages.join("\n\n")}`,
          `Armed holds:\n${describeHolds(readHolds(locationRoot))}`,
        ].join("\n\n"),
      )
    }

    // A session that was deleted or archived can never release its lock, and only the holder or its
    // parent may. The queue's sessions that ended are skipped the same way.
    const gone = async (sessionID) => {
      const session = await existing(sessionID)
      return !session || Boolean(session.time?.archived)
    }
    const liveWaiters = async (held) => {
      const waiters = []
      for (const waiter of Array.isArray(held.waiters) ? held.waiters : []) {
        if (!(await gone(waiter.holder))) waiters.push(waiter)
      }
      return waiters
    }
    const grant = (lock) =>
      tell(lock.holder, `LOCK GRANTED: "${lock.resource}" is yours now (since ${lock.since}: ${lock.reason}). Release it with lock_release when done.`)

    // Release every lock whose holder session is gone, handing it to the first live waiter, before
    // any lock is read, so an abandoned lock never blocks its store.
    const releaseAbandoned = async (storage) => {
      for (const store of [storage.workspace, storage.global]) {
        for (const marker of readYields(store)) {
          if (await gone(marker.holder)) removeYield(store, marker.holder)
        }
        for (const held of readLocks(store)) {
          // A user test owns its locks under the run id, which is no session. Only its own success or
          // cancel path releases them.
          if (isUserTestLock(held)) continue
          if (!(await gone(held.holder))) continue
          const waiters = await liveWaiters(held)
          const next = waiters.shift() ?? null
          const { granted } = releaseLock(store, { resource: held.resource, caller: held.holder, next, waiters })
          if (granted) await grant(granted)
        }
      }
    }

    // A session's queue entries in its workspace and the machine-wide registry.
    const queuedLocks = (storage, holder) => {
      const queued = []
      for (const store of [storage.workspace, storage.global]) {
        for (const lock of readLocks(store)) {
          if ((Array.isArray(lock.waiters) ? lock.waiters : []).some((waiter) => waiter.holder === holder)) {
            queued.push({ store, lock })
          }
        }
      }
      return queued
    }
    // The foreground wait of a queued session: keep reading the registries until it is in no queue
    // and holds every lock it was queued for. An interrupted turn leaves the queues in place.
    const waitForLocks = async (sessionID) => {
      const { root } = await workspaceOf(sessionID)
      const storage = lockStores(root)
      const start = queuedLocks(storage, sessionID)
      await releaseAbandoned(storage)
      const initial = queuedLocks(storage, sessionID)
      if (!start.length && !initial.length) return "You are not queued for any lock."
      const wanted = [...new Set([...start, ...initial].map(({ lock }) => lock.resource))]
      while (true) {
        await releaseAbandoned(storage)
        const queued = queuedLocks(storage, sessionID)
        const held = []
        for (const resource of wanted) {
          const store = [storage.workspace, storage.global].find((candidate) =>
            readLocks(candidate).some((lock) => lock.resource === resource),
          )
          if (!store) continue
          const lock = readLocks(store).find((candidate) => candidate.resource === resource)
          if (lock?.holder === sessionID) held.push(lock)
        }
        if (!queued.length && held.length === wanted.length) {
          return held
            .map((lock) => `Locked "${lock.resource}" since ${lock.since}. Release it with lock_release when done.`)
            .join("\n")
        }
        const session = await existing(sessionID)
        // A tool call runs inside its session's turn, and the context carries no abort signal, so a
        // turn that ends (busy no longer above idle) is the interruption the wait notices.
        if (!session || !((session.time?.busy ?? 0) > (session.time?.idle ?? 0))) {
          const waiting = queued.map(({ lock }) => `"${lock.resource}"`).join(", ")
          return (
            `Stopped waiting; your queue entries are unchanged${waiting ? ` (${waiting})` : ""}. ` +
            "You will be woken with LOCK GRANTED when a lock is released to you."
          )
        }
        await new Promise((resolve) => setTimeout(resolve, LOCK_WAIT_MS))
      }
    }

    // A shell command whose pattern a workspace or the machine-wide config locks is refused until
    // the session, or one of its ancestors, holds the lock. The two comments in the config that
    // names the resource are the refusal text.
    const refusedShell = async (event) => {
      const command = event.input?.command
      if (typeof command !== "string" || !command.trim()) return
      // The session's own directory names its workspace, whichever location's instance runs this.
      const session = await info(event.sessionID)
      const directory = session?.location?.directory
      const root = directory && rootOf(directory)
      if (!root) return
      // A checkout of the workflow repository itself has an instruction tree but is no workspace.
      if (!existsSync(path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"))) return
      const storage = lockStores(root)
      const matched = []
      for (const store of [storage.workspace, storage.global]) {
        for (const [resource, entry] of Object.entries(store.settings.locked_commands ?? {})) {
          if (entry.shell.some((pattern) => new RegExp(pattern).test(command))) matched.push({ resource, entry })
        }
      }
      if (!matched.length) return
      const ancestors = []
      for (let parent = session?.parentID; parent; parent = (await info(parent))?.parentID) ancestors.push(parent)
      await releaseAbandoned(storage)
      const locks = new Map()
      for (const store of [storage.workspace, storage.global]) {
        for (const lock of readLocks(store)) locks.set(lock.resource, lock)
      }
      const refused = []
      let blocked = false
      for (const { resource, entry } of matched) {
        const held = locks.get(resource)
        if (held && (held.holder === event.sessionID || ancestors.includes(held.holder))) continue
        if (held) {
          blocked = true
          refused.push(
            `LOCK REQUIRED: "${resource}"\n${entry.comment_held}\nHeld by ${lockOwner(held)} (plan ${held.plan ?? "none"}) since ${held.since}: ${held.reason}.`,
          )
        } else {
          refused.push(`LOCK REQUIRED: "${resource}"\n${entry.comment_free}`)
        }
      }
      if (refused.length) {
        const names = JSON.stringify(matched.map(({ resource }) => resource))
        const call = blocked ? "lock_request" : "lock_take"
        refused.push(`Take every matched lock in one call with ${call} ${names} "<reason>", then run the command again.`)
      }
      if (refused.length) throw new Error(refused.join("\n\n"))
    }

    // In a plan every implementer starts through `phase_subagent`, which checks the holds and records
    // the phase on the child session. A plain subagent call may only send a follow-up to such a child.
    await ctx.tool.hook("execute.before", async (event) => {
      if (event.tool === "shell") {
        await refusedShell(event)
        return
      }
      if (!SUBAGENT_TOOLS.has(event.tool) || event.input?.agent !== HELD_AGENT) return
      const session = await info(event.sessionID)
      const directory = session?.location?.directory
      const root = directory && rootOf(directory)
      const plan = root && planOf(directory)
      if (!plan) return
      // A release session in the plan's worktree may start an implementer on the user's word; its
      // plan is closed, so no hold applies.
      if (session?.metadata?.workflowRole === "release") return
      const target = event.input.sessionID
      if (target && (await info(target))?.metadata?.phase) return
      // A thrown error refuses the call before the permission check; the caller reads the message.
      throw new Error(
        `start the phase-implementer of ${plan} with ${PHASE_TOOL} and the phase id; send further details ` +
          "to it afterwards with this tool and its sessionID.",
      )
    })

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

    // Each worktree's instance feeds its own plan and reminds its own sessions of their locks, so
    // no event is handled twice; every instance receives every session's events.
    const controller = new AbortController()
    const onEvent = async (event) => {
      const sessionID = event.data.sessionID
      const links = locationPlan ? readLinks(locationRoot) : { coordinator: null, linked: {} }
      const mine = links.linked[sessionID] === locationPlan
      if (event.type === "session.compaction.ended") {
        if (locationPlan && sessionID === links.coordinator) await refresh(sessionID)
        return
      }
      if (event.type === "session.created") {
        if (event.data.parentID && links.linked[event.data.parentID] === locationPlan) {
          inbox.children[sessionID] = { agent: event.data.agent, title: event.data.title, phase: event.data.metadata?.phase }
          save()
        }
        return
      }
      if (event.type === "session.text.ended") {
        if (mine || inbox.children[sessionID]) {
          inbox.lastText[sessionID] = event.data.text
          save()
        }
        return
      }
      const outcome = event.type.slice("session.execution.".length)
      // A settlement of this session may be waiting for its next round; the event itself is the
      // wake, and the feed handling below adds no result of its own. Only a resumed job's session
      // carries a count, so the map stays as small as the runs that need it.
      if (rounds.has(sessionID)) rounds.set(sessionID, rounds.get(sessionID) + 1)
      wakeRoundEnd(sessionID)
      const child = inbox.children[sessionID]
      if (child) {
        const report = inbox.lastText[sessionID] ?? "(no text)"
        const phase = child.phase ? ` for phase ${child.phase}` : ""
        inbox.pending.push(`Report from ${child.agent} "${child.title}"${phase} (${outcome}):\n${reportSummary(child.agent, report)}`)
        if (child.agent === "phase-implementer") {
          const unlisted = await unlistedFiles(locationRoot, locationPlan, location, report)
          if (unlisted?.length) {
            inbox.pending.push(`UNLISTED FILES: the ${locationPlan} implementer also changed ${unlisted.join(", ")}, which no touched-files block lists.`)
          }
        }
        delete inbox.lastText[sessionID]
        save()
      }
      if (mine) {
        inbox.pending.push(`The ${locationPlan} orchestrator ended its round (${outcome}) with:\n${inbox.lastText[sessionID] ?? "(no text)"}`)
        delete inbox.lastText[sessionID]
        save()
        await flush(locationRoot, locationPlan)
      }
    }
    let reminderTimer = null
    if (locationRoot) {
      const reminders = new LockReminders({
        stores: () => Object.values(lockStores(locationRoot)),
        location,
        existing,
        liveWaiters,
        note,
      })
      reminderTimer = setInterval(() => {
        reminders.tick().catch((error) => console.error(`coordinator: lock reminder failed: ${error.message}`))
      }, REMINDER_CHECK_MS)
      reminderTimer.unref?.()
    }
    // A worktree whose plan was archived while no round of its orchestrator ended still holds the
    // link; its instance, which no longer finds the plan, closes it when it loads.
    const branch = locationRoot && !locationPlan ? branchOf(location) : null
    if (branch && sessionOfPlan(readLinks(locationRoot), branch)) {
      await closeIfArchived(locationRoot, branch).catch((error) => console.error(`coordinator: closing ${branch} failed: ${error.message}`))
    }

    if (locationRoot && typeof ctx.event?.subscribe === "function") {
      ;(async () => {
        // One event at a time: a child's report must be in the feed before its parent's round ends
        // and sends it.
        for await (const event of ctx.event.subscribe({ types: FEED_EVENTS, signal: controller.signal })) {
          try {
            await onEvent(event)
          } catch (error) {
            console.error(`coordinator: ${event.type} failed: ${error.message}`)
          }
        }
      })().catch((error) => {
        if (!controller.signal.aborted) console.error(`coordinator: event stream ended: ${error.message}`)
      })
    }

    // The `/orchestrators` dialog lists the linked orchestrators and acts on one. Each method
    // returns its outcome as a message, because a thrown error reaches the terminal UI without its text.
    const orchestrators = async ({ directory }) => {
      const root = rootOf(directory)
      if (!root) return { message: `${directory} is not in a workspace`, orchestrators: [] }
      if (path.resolve(directory) !== path.resolve(root)) {
        return { message: "run /orchestrators from the workspace root, not from a plan's worktree", orchestrators: [] }
      }
      const pairs = readHolds(root)
      const rows = []
      for (const [sessionID, plan] of Object.entries(readLinks(root).linked)) {
        const session = await existing(sessionID)
        const pair = pairOfPlan(pairs, plan)
        const side = pair && sidesOf(pair, plan).self
        rows.push({
          sessionID,
          plan,
          title: session ? (session.title ?? "") : "(deleted session)",
          // A session is busy when its last round started after its last idle moment.
          running: (session?.time?.busy ?? 0) > (session?.time?.idle ?? 0),
          hold: side ? `held before ${side.phase} in ${pair.pair}${side.reached ? ", reached" : ""}` : "no hold",
        })
      }
      return { message: rows.length ? `${rows.length} linked orchestrators` : "No orchestrator is linked.", orchestrators: rows }
    }
    const orchestratorAction = async ({ directory, sessionID, action }) => {
      try {
        const root = rootOf(directory)
        if (!root) throw new Error(`${directory} is not in a workspace`)
        if (path.resolve(directory) !== path.resolve(root)) throw new Error("run /orchestrators from the workspace root")
        const plan = readLinks(root).linked[sessionID]
        if (!plan) throw new Error(`session ${sessionID} is not linked`)
        if (action === "interrupt") {
          await ctx.session.interrupt({ sessionID })
          return { message: `Interrupted the ${plan} orchestrator.` }
        }
        // An unlinked plan is never fed or held, so a plan in an armed pair keeps its link.
        const pair = pairOfPlan(readHolds(root), plan)
        if (pair) throw new Error(`${plan} is in the armed pair ${pair.pair}; the coordinator releases it first`)
        unlinkSession(root, sessionID)
        if (action === "archive") await ctx.session.update({ sessionID, archived: true })
        return { message: `${action === "archive" ? "Archived and unlinked" : "Unlinked"} the ${plan} orchestrator.` }
      } catch (error) {
        return { message: `The ${action} failed: ${error.message}` }
      }
    }

    let rpc
    if (typeof ctx.rpc?.register === "function") rpc = await ctx.rpc.register(Coordinator, { orchestrators, orchestratorAction })

    const link = async (sessionID) => {
      const { root, plan, session } = await workspaceOf(sessionID)
      if (!plan) throw new Error("this session's worktree branch has no plan folder; link a plan orchestrator's session")
      if (session?.agent === COORDINATOR_AGENT) throw new Error("the coordinator cannot link itself")
      if (session?.metadata?.workflowRole === "release") {
        throw new Error("this session is the plan's release, not its orchestrator; link the plan orchestrator's session")
      }
      if (session?.metadata?.shadowOrchestrator) {
        throw new Error("this session is a shadow orchestrator, not the plan orchestrator; link the plan orchestrator's session")
      }
      const linked = sessionOfPlan(readLinks(root), plan)
      if (linked && linked !== sessionID) {
        const current = await existing(linked)
        if (current && !current.time?.archived) {
          throw new Error(`${plan} is already linked to session ${linked}; unlink it with /orchestrators first`)
        }
      }
      const settings = readSettings(root)
      let coordinator = await liveCoordinator(root)
      let started = false
      if (!coordinator) {
        const model = coordinatorModel(root)
        const created = await ctx.session.create({ title: "Coordinator", agent: COORDINATOR_AGENT, model, location: { directory: root } })
        coordinator = created?.id
        if (!coordinator) throw new Error("the coordinator session was not created")
        started = true
      }
      linkSession(root, sessionID, plan, coordinator)
      const intro = started
        ? [
            `You coordinate the plans of the workspace ${root}. The integration branch is ` +
              `${settings.integration}. Linked plans arrive as LINKED messages and their progress as FEED messages.`,
          ]
        : []
      await tell(
        coordinator,
        [...intro, `LINKED ${plan} (orchestrator session ${sessionID})`, planSnapshot(root, plan), `Armed holds:\n${describeHolds(readHolds(root))}`].join("\n\n"),
      )
      if (started && rpc?.events?.emit) await rpc.events.emit("started", { sessionID: coordinator, from: sessionID })
      return `Linked plan ${plan} to the coordinator (session ${coordinator}${started ? ", started now" : ""}).`
    }

    await ctx.command.transform((editor) => {
      editor.add({
        name: "coordinator-link",
        description: "Link this plan orchestrator to the workspace's coordinator, starting the coordinator if needed",
        execute: async ({ sessionID }) => {
          let text
          try {
            text = await link(sessionID)
          } catch (error) {
            text = `The coordinator link failed: ${error.message}`
          }
          await notify(sessionID, text)
        },
      })
      editor.add({
        name: "user-test",
        description:
          "Run, resume or cancel this plan's user test. Without an argument it uses half of max_pairs, at least one pair.",
        execute: async ({ sessionID, prompt }) => {
          const argument = (prompt?.text ?? "").trim()
          const mode = argument.toLowerCase()
          let text
          try {
            if (mode === "continue") text = await continueUserTest({ sessionID })
            else if (mode === "cancel") text = await cancelUserTest({ sessionID })
            else text = await startUserTest(argument, { sessionID })
          } catch (error) {
            text = `The user test failed: ${error.message}`
          }
          await notify(sessionID, text)
        },
      })
      editor.add({
        name: "tester-close",
        description: "Close this tester job, close its browser and end its turn",
        execute: async ({ sessionID }) => {
          let text
          try {
            text = await closeTester(sessionID)
          } catch (error) {
            text = `The tester close failed: ${error.message}`
          }
          await notify(sessionID, text)
        },
      })
    })

    const side = {
      type: "object",
      properties: {
        plan: { type: "string", description: "Plan name: its branch and its folder under AGENT-INSTRUCTIONS/PLANS/." },
        phase: { type: "string", description: "Id of the phase, from the plan's status table, whose implementer may not start yet." },
      },
      required: ["plan", "phase"],
      additionalProperties: false,
    }
    // Direct tools, not Code Mode ones: the workflow plugin hides `execute` from most sessions, and
    // each role's hidden-tool list governs these tools by name instead.
    const tool = (name, description, properties, execute) => ({
      name,
      description,
      input: { type: "object", properties, required: Object.keys(properties), additionalProperties: false },
      options: { codemode: false },
      execute: async (input, context) => ({ content: await execute(input, context.sessionID) }),
    })

    // Start the implementer of one phase of this location's plan, in the background like the plain
    // subagent tool. The prompt is built here, so the recorded phase is always the phase implemented.
    const startPhase = async ({ phase }, context) => {
      const { root, plan, session } = await workspaceOf(context.sessionID)
      if (plan !== locationPlan) throw new Error(`${PHASE_TOOL} runs only in a plan's worktree`)
      if (session?.metadata?.workflowRole !== "plan") {
        throw new Error(`${PHASE_TOOL} is for a plan orchestrator; start one with /plan`)
      }
      const pairs = readHolds(root)
      const held = holdFor(pairs, plan, phase)
      if (held) {
        if (markReached(root, plan)) addPending(`HOLD REACHED: ${plan} stopped before phase ${phase} (pair ${held.pair}).`)
        throw new Error(holdMessage(held, plan))
      }
      const status = phaseStatuses(root, plan)[phase]
      if (status === undefined) throw new Error(`${plan}'s status table has no phase ${phase}`)
      if (status !== "active") throw new Error(`phase ${phase} of ${plan} is ${status}; only the active phase is implemented`)
      const child = await resolveAgent(ctx, HELD_AGENT)
      await assertSubagentAllowed(ctx, child, context)
      const created = await ctx.session.create({ parentID: context.sessionID, agent: child.id, title: `Implement phase ${phase}`, metadata: { phase } })
      if (!created?.id) throw new Error(`the ${HELD_AGENT} session for phase ${phase} was not created`)
      addPending(`IMPLEMENTER STARTED: ${plan} phase ${phase} (session ${created.id}); a hold can no longer stop this phase.`)
      await ctx.session.prompt({
        sessionID: created.id,
        text:
          `Implement phase ${phase} of ${plan}. Read current authoritative files; no inherited context. ` +
          "Never use the question tool; return USER DECISION REQUIRED or BLOCKED instead.",
      })
      return {
        content:
          `Started the ${HELD_AGENT} for phase ${phase} of ${plan} in session ${created.id}; its report arrives when it ` +
          `finishes. Send it any further detail or requirement with the subagent tool, agent ${HELD_AGENT} and sessionID ${created.id}.`,
        metadata: { sessionID: created.id, phase },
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
    const takeRunLocks = async (root, { names, plan, run }) => {
      const storage = lockStores(root)
      const entries = [...new Set(names)].sort().map((resource) => {
        if (!storage.workspace.settings.resources.includes(resource) && !storage.global.settings.resources.includes(resource)) {
          throw new Error(`"${resource}" from LOCAL/user-test.json is named by neither the workspace settings nor the machine-wide lock config`)
        }
        return { store: resolveStore(resource, storage), resource }
      })
      if (entries.find((entry) => entry.resource === "fleet")?.store !== storage.workspace) {
        throw new Error('"fleet" from LOCAL/user-test.json must be a resource of the workspace, not of the machine-wide config')
      }
      return takeLocks(entries, { holder: run, plan, reason: `user test ${run}`, userTest: run }).map((entry) => entry.resource)
    }
    const testerPrompt = (story, suffix, reportPath, config, plan) => {
      const lines = [
        `Test the ${suffix} version of the user story ${story.story} for the ${plan} plan.`,
        "",
        suffix === "A" ? story.a : story.b,
        "",
        `Base URL: ${config.base_url}`,
        ...(story.context.length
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
        .map((job) => (job.agent === "user-story-writer" ? "the merger" : `the ${job.variant} tester for ${job.story}`))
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
        readUserTest(root, plan)?.jobs.find((entry) => entry.agent === "user-story-writer")?.status === "running"
      const job = readUserTest(root, plan)?.jobs.find((entry) => entry.agent === "user-story-writer")
      if (job?.status !== "running") return
      const outcome = await settleSession(job.id, mergerRunning)
      if (!outcome) return
      updateUserTest(root, plan, (latest) => {
        const target = latest.jobs.find((entry) => entry.agent === "user-story-writer")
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
        const job = latest.jobs.find((entry) => entry.agent === "user-story-writer")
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
    const driveUserTest = async ({ root, plan, directory, config, state, stories, tester, writer }) => {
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
        const merger = state.jobs.find((job) => job.agent === "user-story-writer")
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
        if (merger.status === "queued") {
          await startMerger({ root, plan, directory, stories, report: report.relative, agent: writer })
          continue
        }
        if (merger.status === "paused") return { paused: true, state }
        if (merger.status === "running") {
          await driveOn(key, [watch(merger.id, () => settleMerger(root, plan))])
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
      const active = readUserTest(root, plan)
      if (active) {
        throw new Error(
          `a user test is already running for ${plan} (${active.run}, started ${active.started}); use /user-test continue or /user-test cancel`,
        )
      }
      const config = readUserTestConfig(root)
      const text = (argument ?? "").trim()
      const n = text ? Number(text) : Math.max(1, Math.floor(config.max_pairs / 2))
      if (!/^\d+$/.test(text || "1") || n < 1) {
        throw new Error('/user-test takes a story pair count, "continue" or "cancel"')
      }
      if (n > config.max_pairs) {
        throw new Error(`N=${n} is above max_pairs=${config.max_pairs} in LOCAL/user-test.json`)
      }
      const stories = storyPairs(root, plan)
      if (!stories.length) {
        throw new Error(`no user stories under ${storyRoot(root, plan)}; write <epic>/<story>/A.md and B.md first`)
      }
      const tester = await resolveAgent(ctx, "user-tester")
      const writer = await resolveAgent(ctx, "user-story-writer")
      const run = `ut-${Date.now()}`
      const names = [...new Set([...config.locks, "fleet"])]
      const locks = await takeRunLocks(root, { names, plan, run })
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
        await notify(context.sessionID, `User test ${run} started: ${pairCount}, ${storyCount}.`)
        const result = await driveUserTest({ root, plan, directory, config, state, stories, tester, writer })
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
      writer: await resolveAgent(ctx, "user-story-writer"),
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

    await ctx.tool.transform((editor) => {
      if (locationPlan) {
        editor.add({
          name: PHASE_TOOL,
          description:
            `Start the ${HELD_AGENT} of one phase of this plan in a background child session. Give only the phase id from the ` +
            "status table: the tool writes the implementer's prompt itself, and returns the child's sessionID. Send any further " +
            "detail, requirement or blocker context to the running or finished child afterwards with the subagent tool and that " +
            "sessionID. A coordinator hold refuses the start with a COORDINATOR HOLD error.",
          input: {
            type: "object",
            properties: { phase: { type: "string", description: "The active phase's id from the plan's status table, for example A2 or A2.1." } },
            required: ["phase"],
            additionalProperties: false,
          },
          options: { codemode: false },
          execute: startPhase,
        })
      }
      editor.add(
        tool(
          "hold_arm",
          "Coordinator only. Arm a hold pair from a HOOK SET verdict: both plans stop before their named phase's implementer starts. Both plans must be linked, each phase must be in its status table and not done, and a plan whose overlapping work is already implemented leads. Returns every armed hold.",
          {
            first: side,
            second: side,
            leading: { type: "string", description: "The leading plan, one of the two." },
            reason: { type: "string", description: "The verdict's reason, shown to both orchestrators." },
          },
          async (input, sessionID) => {
            const root = await requireCoordinator(sessionID)
            // The implementers each plan's worktree recorded starting, from that plan's inbox.
            const startedPhases = (plan) =>
              new Set(
                Object.values(readInbox(root, plan).children)
                  .filter((child) => child.agent === HELD_AGENT && child.phase)
                  .map((child) => child.phase),
              )
            const pair = armPair(root, input, Object.values(readLinks(root).linked), startedPhases)
            // Tell both orchestrators now: one that is idle would otherwise never reach its hold,
            // and the pair's channel opens only once both have.
            const links = readLinks(root)
            for (const [side, partner] of [
              [input.first, input.second],
              [input.second, input.first],
            ]) {
              const orchestrator = sessionOfPlan(links, side.plan)
              if (!orchestrator) continue
              await tell(
                orchestrator,
                `HOLD ARMED (pair ${pair}): phase ${side.phase} of ${side.plan} overlaps phase ${partner.phase} of ` +
                  `${partner.plan}: ${input.reason.trim()} ${input.leading === side.plan ? "You lead" : `${partner.plan} leads`} ` +
                  "the settlement. Continue your loop as usual up to the implementer start of your held phase and " +
                  "make that phase_subagent call even though you know it is held: its refusal records that you " +
                  "stopped, and the channel opens only once both plans did. Then follow the COORDINATOR HOLD message. " +
                  "This grants no decision authority.",
              )
            }
            return `Armed ${pair}; both orchestrators are told.\n${describeHolds(readHolds(root))}`
          },
        ),
      )
      editor.add(
        tool(
          "hold_release",
          "Coordinator only. Release one hold pair by its id. Returns every hold still armed.",
          { pair: { type: "string", description: "The pair id hold_arm returned." } },
          async ({ pair }, sessionID) => {
            const root = await requireCoordinator(sessionID)
            const record = readHolds(root).find((candidate) => candidate.pair === pair)
            releasePair(root, pair)
            // A held orchestrator waits for a message, so each side hears that its hold is gone.
            const links = readLinks(root)
            for (const side of record.sides) {
              const orchestrator = sessionOfPlan(links, side.plan)
              if (orchestrator) {
                await tell(orchestrator, `HOLD RELEASED (pair ${pair}): phase ${side.phase} of ${side.plan} is no longer held. Continue your loop.`)
              }
            }
            return `Released ${pair}; both orchestrators are told.\n${describeHolds(readHolds(root))}`
          },
        ),
      )
      editor.add(
        tool(
          "channel_open",
          "Coordinator only. Once both orchestrators of a pair reached their holds, open the pair's channel and tell the leading orchestrator to settle the overlap.",
          { pair: { type: "string", description: "The pair id." } },
          async ({ pair }, sessionID) => {
            const root = await requireCoordinator(sessionID)
            const record = openChannel(root, pair)
            const { self: leader, partner } = sidesOf(record, record.leading)
            const leaderSession = sessionOfPlan(readLinks(root), leader.plan)
            if (!leaderSession) throw new Error(`no session is linked for ${leader.plan}`)
            await tell(
              leaderSession,
              `CHANNEL OPEN (pair ${pair}): you lead the overlap between phase ${leader.phase} of ${leader.plan} and ` +
                `phase ${partner.phase} of ${partner.plan}: ${record.reason}. Settle it with the ${partner.plan} ` +
                `orchestrator through channel_send, write the agreed design to ${path.relative(root, sharedDesign(root, pair))}, ` +
                "follow the /plan resolution steps, and finish with channel_close.",
            )
            return `Opened the channel of ${pair}; ${leader.plan} leads.\n${describeHolds(readHolds(root))}`
          },
        ),
      )
      editor.add(
        tool(
          "channel_send",
          "Leading orchestrator of an open pair only. Send one message to the partner orchestrator and wait for its reply, which this call returns.",
          { text: { type: "string", description: "The message to the partner orchestrator." } },
          async ({ text }, sessionID) => {
            const { root, plan } = await linkedPlan(sessionID)
            const led = ledPair(readHolds(root), plan)
            if (!led) throw new Error("you lead no open channel; the coordinator opens one with CHANNEL OPEN")
            const { partner } = sidesOf(led, plan)
            const partnerSession = sessionOfPlan(readLinks(root), partner.plan)
            if (!partnerSession) throw new Error(`no session is linked for ${partner.plan}`)
            await tell(partnerSession, `CHANNEL from the ${plan} orchestrator (pair ${led.pair}). Answer in your reply:\n\n${text}`)
            await ctx.session.wait({ sessionID: partnerSession })
            const { idle, assistant } = lastRound(await ctx.session.context({ sessionID: partnerSession }))
            if (!idle || idle.outcome !== "succeeded") {
              throw new Error(`the ${partner.plan} orchestrator's round ended with ${idle?.outcome ?? "no outcome"}: ${errorText(idle?.error ?? assistant?.error)}`)
            }
            return assistantText(assistant) || "(the partner replied with no text)"
          },
        ),
      )
      editor.add(
        tool(
          "channel_notify",
          "Partner orchestrator of an open pair only. Send one message to the leading orchestrator without waiting for a reply, for example that your resolution phase file is ready or that I answered a question. The leader reads it in its next turn.",
          { text: { type: "string", description: "The message to the leading orchestrator." } },
          async ({ text }, sessionID) => {
            const { root, plan } = await linkedPlan(sessionID)
            const pairs = readHolds(root)
            const open = pairOfPlan(pairs, plan)
            if (!open?.channel || open.leading === plan) throw new Error("you are the partner of no open channel")
            const leaderSession = sessionOfPlan(readLinks(root), open.leading)
            if (!leaderSession) throw new Error(`no session is linked for ${open.leading}`)
            await tell(leaderSession, `CHANNEL NOTE from the ${plan} orchestrator (pair ${open.pair}):\n\n${text}`)
            return `Sent to the ${open.leading} orchestrator.`
          },
        ),
      )
      editor.add(
        tool(
          "channel_close",
          "Leading orchestrator of an open pair only. End the conflict once both resolution phase files passed your acceptance check: release the pair's holds and send the partner its RESOLVED message. The channel is gone afterwards.",
          { message: { type: "string", description: "For the partner: its resolution phase file and what to do next." } },
          async ({ message }, sessionID) => {
            const { root, plan } = await linkedPlan(sessionID)
            const led = ledPair(readHolds(root), plan)
            if (!led) throw new Error("you lead no open channel")
            const { pair } = led
            const { partner } = sidesOf(led, plan)
            // The leader's one advancer writes both resolution phases. Refuse to settle a pair that
            // only has one of them, so a leader cannot close while waiting on a partner that never
            // writes its own file.
            for (const side of led.sides) {
              const resolution = `${side.phase}r`
              const status = phaseStatuses(root, side.plan)[resolution]
              if (status !== "active" && status !== "done") {
                throw new Error(
                  `the ${side.plan} resolution phase ${resolution} is ${status ?? "missing"} in its status table; ` +
                    "the leader's one phase-advancer writes both resolution phases before channel_close",
                )
              }
            }
            const links = readLinks(root)
            releasePair(root, pair)
            const partnerSession = sessionOfPlan(links, partner.plan)
            if (partnerSession) await tell(partnerSession, `RESOLVED (pair ${pair}) by the ${plan} orchestrator:\n\n${message}`)
            const coordinator = await liveCoordinator(root)
            if (coordinator) await tell(coordinator, `PAIR RESOLVED: ${pair}, closed by ${plan}; its holds are released.\n${describeHolds(readHolds(root))}`)
            return `Closed ${pair}; both holds are released and ${partner.plan} has its RESOLVED message.`
          },
        ),
      )
      editor.add(
        tool(
          "lock_take",
          "Lock one or more shared resources before using them. Takes all of them or none: when another session holds any listed resource it takes none and names every holder; then queue with lock_request or wait.",
          {
            resources: {
              type: "array",
              items: { type: "string" },
              minItems: 1,
              description: "Resource names, from the workspace settings or the machine-wide lock config.",
            },
            reason: { type: "string", description: "What the locks are for." },
          },
          async ({ resources, reason }, sessionID) => {
            const { root, plan, session } = await workspaceOf(sessionID)
            const ancestors = []
            for (let parent = session?.parentID; parent; parent = (await info(parent))?.parentID) ancestors.push(parent)
            const storage = lockStores(root)
            await releaseAbandoned(storage)
            const entries = [...new Set(resources)].map((resource) => ({ store: resolveStore(resource, storage), resource }))
            const results = takeLocks(entries, { holder: sessionID, ancestors, plan, reason })
            return results
              .map(({ resource, lock, inherited }) =>
                inherited
                  ? `Granted: you may use "${resource}" now, under the lock your parent session ${lock.holder} holds. That session releases it.`
                  : `Locked "${resource}" since ${lock.since}. Release it with lock_release when done.`,
              )
              .join("\n")
          },
        ),
      )
      editor.add(
        tool(
          "lock_request",
          "Take one or more shared resources, or queue for each held one, in one call. A free lock is taken at once; a held one queues behind its holder. The lock transfers to the first waiting session when it is released, and that session is woken with LOCK GRANTED.",
          {
            resources: {
              type: "array",
              items: { type: "string" },
              minItems: 1,
              description: "Resource names, from the workspace settings or the machine-wide lock config.",
            },
            reason: { type: "string", description: "What the locks are for." },
          },
          async ({ resources, reason }, sessionID) => {
            const { root, plan, session } = await workspaceOf(sessionID)
            const ancestors = []
            for (let parent = session?.parentID; parent; parent = (await info(parent))?.parentID) ancestors.push(parent)
            const { storage, stores: graphStores } = graphOf(root)
            await releaseAbandoned(storage)
            const entries = [...new Set(resources)].map((resource) => ({ store: resolveStore(resource, storage), resource }))
            const results = requestLocks(entries, { holder: sessionID, ancestors, plan, reason, graphStores })
            const lines = results.map(({ resource, kind, lock, position }) => {
              if (kind === "taken") return `Locked "${resource}" since ${lock.since}. Release it with lock_release when done.`
              if (kind === "held") {
                if (lock.holder === sessionID) return `You already hold "${resource}" since ${lock.since}.`
                return `Granted: you may use "${resource}" now, under the lock your parent session ${lock.holder} holds. That session releases it.`
              }
              return (
                `Queued for "${resource}" behind ${lockOwner(lock)} (plan ${lock.plan ?? "none"}) since ${lock.since}: ${lock.reason}. ` +
                `You are position ${position}; you will be woken with LOCK GRANTED when it is released.`
              )
            })
            if (results.some(({ kind }) => kind === "queued")) lines.push(WAIT_HINT)
            return lines.join("\n")
          },
        ),
      )
      editor.add(
        tool(
          "lock_wait",
          "Wait in the foreground until every lock this session is queued for is granted, then return what it holds. With nothing queued it returns at once. An interrupted turn leaves the queue entries in place.",
          {},
          async (_input, sessionID) => waitForLocks(sessionID),
        ),
      )
      editor.add(
        tool(
          "lock_release",
          "Release a resource lock this session holds, or a lock held by an inactive descendant when this session is its lowest active ancestor. The first waiting session receives it.",
          { resource: { type: "string", description: "Resource name." } },
          async ({ resource }, sessionID) => {
            const { root } = await workspaceOf(sessionID)
            const storage = lockStores(root)
            await releaseAbandoned(storage)
            const store = [storage.workspace, storage.global].find((candidate) => readLocks(candidate).some((lock) => lock.resource === resource))
            if (!store) throw new Error(`"${resource}" is not locked`)
            const held = readLocks(store).find((lock) => lock.resource === resource)
            if (isUserTestLock(held)) {
              throw new Error(`"${resource}" belongs to user test ${held.userTest}; only the run's success or cancel releases it`)
            }
            let byAncestor = false
            if (held && held.holder !== sessionID) {
              const holder = await existing(held.holder)
              if (!holder) throw new Error(`the holder of "${resource}" is gone`)
              if ((holder.time?.busy ?? 0) > (holder.time?.idle ?? 0)) {
                throw new Error(`the holder of "${resource}" is still working; only it may release the lock`)
              }
              const holderSince = Date.parse(held.holderSince ?? held.since)
              if (!(Number(holder.time?.idle ?? 0) > holderSince)) {
                throw new Error(`the holder of "${resource}" has not ended a turn since taking the lock; only it may release the lock`)
              }
              const ancestor = await lowestActiveAncestor(holder, existing)
              if (!ancestor || ancestor.id !== sessionID) {
                throw new Error(`"${resource}" is held by an inactive descendant; only its lowest active ancestor may release it`)
              }
              byAncestor = true
            }
            const waiters = held ? await liveWaiters(held) : []
            const next = waiters.shift() ?? null
            const { granted } = releaseLock(store, { resource, caller: sessionID, byAncestor, next, waiters })
            if (!granted) return `Released "${resource}".`
            await grant(granted)
            return `Released "${resource}"; granted to session ${granted.holder}.`
          },
        ),
      )
      editor.add(
        tool("lock_list", "List the workspace's and the machine-wide resource locks.", {}, async (_input, sessionID) => {
          const { root } = await workspaceOf(sessionID)
          const storage = lockStores(root)
          await releaseAbandoned(storage)
          return describeLocks([
            ...readLocks(storage.workspace).map((lock) => ({ scope: "workspace", lock })),
            ...readLocks(storage.global).map((lock) => ({ scope: "global", lock })),
          ])
        }),
      )
    })

    return () => {
      controller.abort()
      if (reminderTimer) clearInterval(reminderTimer)
    }
  },
}
