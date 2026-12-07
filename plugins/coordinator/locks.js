// Locks on the shared resources a workspace names, so parallel plans never use one at once.
//
// A lock names its resource, the holding session, that session's plan, a reason and when it was
// taken. Locks live in `locks.json` in the coordinator's state directory; the lockable resource
// names come from the workspace settings.

import path from "node:path"

import { readSettings } from "../shared/settings.js"
import { readState, stateDir, writeState } from "./state.js"

export function locksFile(root) {
  return path.join(stateDir(root), "locks.json")
}

export function readLocks(root) {
  const locks = readState(locksFile(root), { locks: [] }).locks
  if (!Array.isArray(locks)) throw new Error(`${locksFile(root)}: "locks" must be an array`)
  return locks
}

/** Validate a lock request against the workspace settings. */
function validateLock(root, resource, reason) {
  const { resources } = readSettings(root)
  if (!resources.includes(resource)) {
    throw new Error(`unknown resource "${resource}"; the workspace names: ${resources.join(", ") || "none"}`)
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
export function takeLock(root, { resource, holder, ancestors = [], plan, reason, userTest = null, now = new Date() }) {
  validateLock(root, resource, reason)
  const locks = readLocks(root)
  const held = locks.find((lock) => lock.resource === resource)
  if (held?.holder === holder || ancestors.includes(held?.holder)) {
    dropWaiter(root, locks, held, holder)
    return held
  }
  if (held) {
    const owner = held.userTest ? `user test ${held.userTest}` : `session ${held.holder}`
    throw new Error(
      `"${resource}" is locked by ${owner} (plan ${held.plan ?? "none"}) since ${held.since}: ${held.reason}. ` +
        `Wait for its release, or queue with lock_request for "${resource}" and continue when it is granted.`,
    )
  }
  const lock = newLock({ resource, holder, plan, reason, now, userTest })
  writeState(locksFile(root), { locks: [...locks, lock] })
  return lock
}

/** Return whether a lock belongs to a user test run rather than to a session. */
export function isUserTestLock(lock) {
  return Boolean(lock?.userTest)
}

/** Remove a session's queue entry when it already works under the lock it queued for. */
function dropWaiter(root, locks, held, holder) {
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const kept = waiters.filter((waiter) => waiter.holder !== holder)
  if (kept.length === waiters.length) return
  held.waiters = kept
  writeState(locksFile(root), { locks })
}

/**
 * Take a lock, or queue for it when another session holds it.
 *
 * A free lock is taken at once. A lock held by the caller or an ancestor is returned as held. Any
 * other holder puts the caller at the end of the lock's FIFO queue.
 */
export function requestLock(root, { resource, holder, ancestors = [], plan, reason, now = new Date() }) {
  validateLock(root, resource, reason)
  const locks = readLocks(root)
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) {
    const lock = newLock({ resource, holder, plan, reason, now })
    writeState(locksFile(root), { locks: [...locks, lock] })
    return { kind: "taken", lock }
  }
  if (held.holder === holder || ancestors.includes(held.holder)) {
    dropWaiter(root, locks, held, holder)
    return { kind: "held", lock: held }
  }
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const queued = waiters.find((waiter) => waiter.holder === holder)
  if (queued) return { kind: "queued", lock: held, position: waiters.indexOf(queued) + 1 }
  const waiter = { holder, plan: plan ?? null, reason: reason.trim(), since: now.toISOString() }
  held.waiters = [...waiters, waiter]
  writeState(locksFile(root), { locks: locks.map((lock) => (lock === held ? held : lock)) })
  return { kind: "queued", lock: held, position: held.waiters.length }
}

/**
 * Release a lock. The holder may release it, and `byAncestor` lets its lowest active ancestor
 * release it after the caller checked that relationship.
 *
 * `next` is the waiter that takes the lock next, and `waiters` the live queue behind it. `now` starts
 * the granted holder's reminder interval and records it in `holderSince`; `since` stays the original
 * lock's start. Without a next waiter the lock is removed.
 */
export function releaseLock(root, { resource, caller, byAncestor = false, next = null, waiters = [], now = new Date() }) {
  const locks = readLocks(root)
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) throw new Error(`"${resource}" is not locked`)
  if (held.holder !== caller && !byAncestor) {
    throw new Error(`"${resource}" is locked by session ${held.holder}; only it or one of its ancestors may release it`)
  }
  if (!next) {
    writeState(locksFile(root), { locks: locks.filter((lock) => lock !== held) })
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
  writeState(locksFile(root), { locks: locks.map((lock) => (lock === held ? granted : lock)) })
  return { released: held, granted }
}

/** Record when a lock's holder was last reminded, which spaces out its next reminder. */
export function markReminded(root, resource, now = new Date()) {
  const locks = readLocks(root)
  for (const lock of locks) if (lock.resource === resource) lock.reminded = now.toISOString()
  writeState(locksFile(root), { locks })
}

/** Record when the holder's ancestors were last reminded about a stopped child's lock. */
export function markAncestorReminded(root, resource, now = new Date()) {
  const locks = readLocks(root)
  for (const lock of locks) if (lock.resource === resource) lock.ancestorReminded = now.toISOString()
  writeState(locksFile(root), { locks })
}

/** One line per lock and its queue, or a note that none is held. */
export function describeLocks(locks) {
  if (!locks.length) return "No resource is locked."
  return locks
    .map((lock) => {
      const waiters = Array.isArray(lock.waiters) ? lock.waiters : []
      const queue = waiters.length ? `; queued: ${waiters.map((waiter) => waiter.holder).join(", ")}` : ""
      const owner = lock.userTest ? `user test ${lock.userTest}` : `session ${lock.holder}`
      return `${lock.resource}: ${owner} (plan ${lock.plan ?? "none"}) since ${lock.since}: ${lock.reason}${queue}`
    })
    .join("\n")
}
