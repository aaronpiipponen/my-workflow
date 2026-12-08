// Locks on shared resources, so parallel sessions never use one at once.
//
// A lock names its resource, the holding session, that session's plan, a reason and when it was
// taken, and it may carry the FIFO queue of sessions waiting for it. Locks live in one registry per
// store: a workspace's `.opencode/coordinator/locks.json`, and the machine-wide `locks.json` beside
// the coordinator's global config. A store also supplies the resource names, the locked shell
// commands and the reminder intervals it defines.

import path from "node:path"

import { readLockConfig, readSettings } from "../shared/settings.js"
import { readState, stateDir, writeState } from "./state.js"

/** The registry file of a workspace store. */
export function locksFile(root) {
  return path.join(stateDir(root), "locks.json")
}

/** The store of one workspace: its registry file and the settings that name its resources. */
export function workspaceStore(root) {
  return {
    scope: "workspace",
    configFile: path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "workspace.json"),
    file: locksFile(root),
    settings: readSettings(root),
  }
}

/** The machine-wide store beside the global lock config. A missing config names no resources. */
export function globalStore(configFile) {
  return {
    scope: "global",
    configFile,
    file: path.join(path.dirname(configFile), "locks.json"),
    settings: readLockConfig(configFile),
  }
}

/**
 * Build a workspace's store and the machine-wide one, refusing two stores that name one resource:
 * a resource name belongs to one store, so the lock of that name has one registry.
 */
export function stores(root, globalConfig) {
  const workspace = workspaceStore(root)
  const global = globalStore(globalConfig)
  for (const resource of workspace.settings.resources) {
    if (global.settings.resources.includes(resource)) {
      throw new Error(
        `resource "${resource}" is named in both ${workspace.configFile} and ${global.configFile}. A resource name belongs to one of them.`,
      )
    }
  }
  return { workspace, global }
}

/** Resolve a resource name to the store that names it. An unknown name lists both stores' names. */
export function resolveStore(resource, { workspace, global }) {
  if (workspace.settings.resources.includes(resource)) return workspace
  if (global.settings.resources.includes(resource)) return global
  throw new Error(
    `unknown resource "${resource}"\n${workspace.configFile} names: ${workspace.settings.resources.join(", ") || "none"}\n` +
      `${global.configFile} names: ${global.settings.resources.join(", ") || "none"}`,
  )
}

/** Read one store's lock registry. */
export function readLocks(store) {
  const locks = readState(store.file, { locks: [] }).locks
  if (!Array.isArray(locks)) throw new Error(`${store.file}: "locks" must be an array`)
  return locks
}

/** Name a lock's owner: a user test run, or a session. */
export function lockOwner(lock) {
  return lock.userTest ? `user test ${lock.userTest}` : `session ${lock.holder}`
}

/** Validate a lock request against the store's resource names. */
function validateLock(store, resource, reason) {
  if (!store.settings.resources.includes(resource)) {
    throw new Error(`unknown resource "${resource}"; ${store.configFile} names: ${store.settings.resources.join(", ") || "none"}`)
  }
  if (!reason?.trim()) throw new Error("a lock needs a reason")
}

/** Build the record of a newly taken lock. */
function newLock({ resource, holder, plan, reason, now, userTest = null }) {
  return {
    resource,
    holder,
    plan: plan ?? null,
    reason: reason.trim(),
    since: now.toISOString(),
    holderSince: now.toISOString(),
    ...(userTest ? { userTest } : {}),
  }
}

/**
 * Take a lock, or fail naming the current holder. Taking a lock one already holds is a no-op, and so
 * is taking a lock one of the caller's ancestors holds (`ancestors`, parent first): a child works
 * under its parent's lock. `userTest` names the run that owns the lock, which is then not tied to a
 * session.
 */
export function takeLock(store, { resource, holder, ancestors = [], plan, reason, userTest = null, now = new Date() }) {
  validateLock(store, resource, reason)
  const locks = readLocks(store)
  const held = locks.find((lock) => lock.resource === resource)
  if (held?.holder === holder || ancestors.includes(held?.holder)) {
    dropWaiter(store, locks, held, holder)
    return held
  }
  if (held) {
    throw new Error(
      `"${resource}" is locked by ${lockOwner(held)} (plan ${held.plan ?? "none"}) since ${held.since}: ${held.reason}. ` +
        `Wait for its release, or queue with lock_request for "${resource}" and continue when it is granted.`,
    )
  }
  const lock = newLock({ resource, holder, plan, reason, now, userTest })
  writeState(store.file, { locks: [...locks, lock] })
  return lock
}

/**
 * Take every named lock or none. A resource held by another session refuses the whole call and is
 * named with its holder. `entries` are `{ store, resource }`, so the locks may span both stores.
 */
export function takeLocks(entries, { holder, ancestors = [], plan, reason, userTest = null, now = new Date() }) {
  for (const { store, resource } of entries) validateLock(store, resource, reason)
  const existed = new Set()
  const blocked = []
  for (const { store, resource } of entries) {
    const held = readLocks(store).find((lock) => lock.resource === resource)
    if (held) existed.add(`${store.file}\n${resource}`)
    if (held && held.holder !== holder && !ancestors.includes(held.holder)) blocked.push({ resource, held })
  }
  if (blocked.length) {
    const named = blocked
      .map(
        ({ resource, held }) =>
          `"${resource}" is locked by ${lockOwner(held)} (plan ${held.plan ?? "none"}) since ${held.since}: ${held.reason}`,
      )
      .join("\n")
    throw new Error(`${named}\nNone of the locks was taken. Wait for the release, or queue with lock_request for these resources.`)
  }
  const taken = []
  const created = new Set()
  try {
    for (const { store, resource } of entries) {
      const lock = takeLock(store, { resource, holder, ancestors, plan, reason, userTest, now })
      const key = `${store.file}\n${resource}`
      if (!existed.has(key)) created.add(key)
      taken.push({ store, resource, lock, inherited: lock.holder !== holder })
    }
  } catch (error) {
    // A holder that appeared between the check and a write leaves the earlier locks taken. Release
    // only the locks this call created, never one the caller already held.
    for (const { store, resource } of taken) {
      if (created.has(`${store.file}\n${resource}`)) releaseLock(store, { resource, caller: holder })
    }
    throw error
  }
  return taken
}

/** Return whether a lock belongs to a user test run rather than to a session. */
export function isUserTestLock(lock) {
  return Boolean(lock?.userTest)
}

/** Remove a session's queue entry when it already works under the lock it queued for. */
function dropWaiter(store, locks, held, holder) {
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const kept = waiters.filter((waiter) => waiter.holder !== holder)
  if (kept.length === waiters.length) return
  held.waiters = kept
  writeState(store.file, { locks })
}

/**
 * Take a lock, or queue for it when another session holds it.
 *
 * A free lock is taken at once. A lock held by the caller or an ancestor is returned as held. Any
 * other holder puts the caller at the end of the lock's FIFO queue.
 */
export function requestLock(store, { resource, holder, ancestors = [], plan, reason, now = new Date() }) {
  validateLock(store, resource, reason)
  const locks = readLocks(store)
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) {
    const lock = newLock({ resource, holder, plan, reason, now })
    writeState(store.file, { locks: [...locks, lock] })
    return { kind: "taken", lock }
  }
  if (held.holder === holder || ancestors.includes(held.holder)) {
    dropWaiter(store, locks, held, holder)
    return { kind: "held", lock: held }
  }
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const queued = waiters.find((waiter) => waiter.holder === holder)
  if (queued) return { kind: "queued", lock: held, position: waiters.indexOf(queued) + 1 }
  const waiter = { holder, plan: plan ?? null, reason: reason.trim(), since: now.toISOString() }
  held.waiters = [...waiters, waiter]
  writeState(store.file, { locks: locks.map((lock) => (lock === held ? held : lock)) })
  return { kind: "queued", lock: held, position: held.waiters.length }
}

/**
 * Take every free named lock and queue for every held one, in one call. `entries` are
 * `{ store, resource }`, so a call may mix workspace and machine-wide resources.
 */
export function requestLocks(entries, { holder, ancestors = [], plan, reason, now = new Date() }) {
  // The wait-cycle refusal belongs in this gap: it must inspect every queue the call would join
  // before the first store is written, so a request that closes a cycle queues nothing.
  return entries.map(({ store, resource }) => ({ store, resource, ...requestLock(store, { resource, holder, ancestors, plan, reason, now }) }))
}

/**
 * Release a lock. The holder may release it, and `byAncestor` lets its lowest active ancestor
 * release it after the caller checked that relationship.
 *
 * `next` is the waiter that takes the lock next, and `waiters` the live queue behind it. `now` starts
 * the granted holder's reminder interval and records it in `holderSince`; `since` stays the original
 * lock's start. Without a next waiter the lock is removed.
 */
export function releaseLock(store, { resource, caller, byAncestor = false, next = null, waiters = [], now = new Date() }) {
  const locks = readLocks(store)
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) throw new Error(`"${resource}" is not locked`)
  if (held.holder !== caller && !byAncestor) {
    throw new Error(`"${resource}" is locked by session ${held.holder}; only it or one of its ancestors may release it`)
  }
  if (!next) {
    writeState(store.file, { locks: locks.filter((lock) => lock !== held) })
    return { released: held, granted: null }
  }
  const granted = {
    ...held,
    holder: next.holder,
    plan: next.plan ?? null,
    reason: next.reason,
    since: held.since,
    holderSince: now.toISOString(),
    reminded: undefined,
    ancestorReminded: undefined,
    userTest: undefined,
    waiters,
  }
  writeState(store.file, { locks: locks.map((lock) => (lock === held ? granted : lock)) })
  return { released: held, granted }
}

/** Record when a lock's holder was last reminded, which spaces out its next reminder. */
export function markReminded(store, resource, now = new Date()) {
  const locks = readLocks(store)
  for (const lock of locks) if (lock.resource === resource) lock.reminded = now.toISOString()
  writeState(store.file, { locks })
}

/** Record when the holder's ancestors were last reminded about a stopped child's lock. */
export function markAncestorReminded(store, resource, now = new Date()) {
  const locks = readLocks(store)
  for (const lock of locks) if (lock.resource === resource) lock.ancestorReminded = now.toISOString()
  writeState(store.file, { locks })
}

/** One line per lock, its store and its queue, or a note that none is held. */
export function describeLocks(entries) {
  if (!entries.length) return "No resource is locked."
  return entries
    .map(({ scope, lock }) => {
      const waiters = Array.isArray(lock.waiters) ? lock.waiters : []
      const queue = waiters.length ? `; queued: ${waiters.map((waiter) => waiter.holder).join(", ")}` : ""
      return `${lock.resource} (${scope}): ${lockOwner(lock)} (plan ${lock.plan ?? "none"}) since ${lock.since}: ${lock.reason}${queue}`
    })
    .join("\n")
}
