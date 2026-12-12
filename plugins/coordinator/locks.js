// Locks on shared resources, so parallel sessions never use one at once.
//
// A lock names its resource, the holding session, that session's plan, a reason and when it was
// taken, and it may carry the FIFO queue of sessions waiting for it. Locks live in one registry per
// store: a workspace's `.opencode/coordinator/locks.json`, and the machine-wide `locks.json` beside
// the coordinator's global config. A store also supplies the resource names, the locked shell
// commands and the reminder intervals it defines.
//
// A request that would close a wait cycle is refused before anything is queued. The refusal records
// a yield marker in each registry whose lock the cycle runs through, so the refused session's next
// request including that lock joins its queue at the front.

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

/** Read one store's registry: its locks and the yield markers of refused requests. */
function readRegistry(store) {
  const registry = readState(store.file, { locks: [], yields: [] })
  if (!Array.isArray(registry.locks)) throw new Error(`${store.file}: "locks" must be an array`)
  if (registry.yields !== undefined && !Array.isArray(registry.yields)) throw new Error(`${store.file}: "yields" must be an array`)
  const yields = registry.yields ?? []
  for (const marker of yields) {
    if (typeof marker?.holder !== "string" || !Array.isArray(marker.resources)) {
      throw new Error(`${store.file}: each yield marker needs a "holder" and its "resources"`)
    }
  }
  return { ...registry, locks: registry.locks, yields }
}

/** Write one store's registry, keeping its locks and yield markers together. */
function writeRegistry(store, registry) {
  writeState(store.file, { ...registry, locks: registry.locks, yields: registry.yields ?? [] })
}

/** Read one store's lock registry. */
export function readLocks(store) {
  return readRegistry(store).locks
}

/** Read one store's yield markers, which a refused request records for its next request. */
export function readYields(store) {
  return readRegistry(store).yields
}

/** Remove one session's yield marker from a store. */
export function removeYield(store, holder) {
  const registry = readRegistry(store)
  const yields = registry.yields.filter((marker) => marker.holder !== holder)
  if (yields.length === registry.yields.length) return
  writeRegistry(store, { ...registry, yields })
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
  const registry = readRegistry(store)
  const locks = registry.locks
  const held = locks.find((lock) => lock.resource === resource)
  if (held?.holder === holder || ancestors.includes(held?.holder)) {
    dropWaiter(store, registry, held, holder)
    return held
  }
  if (held) {
    throw new Error(
      `"${resource}" is locked by ${lockOwner(held)} (plan ${held.plan ?? "none"}) since ${held.since}: ${held.reason}. ` +
        `Wait for its release, or queue with lock_request for "${resource}" and continue when it is granted.`,
    )
  }
  const lock = newLock({ resource, holder, plan, reason, now, userTest })
  writeRegistry(store, { ...registry, locks: [...locks, lock] })
  return lock
}

/**
 * Take every named lock or none. A resource held by another session refuses the whole call and is
 * named with its holder. `entries` are `{ store, resource }`, so the locks may span both stores.
 * `forceFrom` names a holder whose session locks transfer to the caller instead of blocking the
 * call, and a user test lock never transfers.
 */
export function takeLocks(
  entries,
  { holder, ancestors = [], plan, reason, userTest = null, now = new Date(), forceFrom = null },
) {
  for (const { store, resource } of entries) validateLock(store, resource, reason)
  const transferable = (held) => Boolean(forceFrom && held && held.holder === forceFrom && !held.userTest)
  const existed = new Set()
  const blocked = []
  for (const { store, resource } of entries) {
    const held = readLocks(store).find((lock) => lock.resource === resource)
    if (held) existed.add(`${store.file}\n${resource}`)
    if (held && held.holder !== holder && !ancestors.includes(held.holder) && !transferable(held))
      blocked.push({ resource, held })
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
  const transferred = []
  try {
    for (const { store, resource } of entries) {
      const heldNow = readLocks(store).find((lock) => lock.resource === resource)
      let forcedFrom = null
      if (transferable(heldNow)) {
        const prior = { ...heldNow }
        const moved = {
          ...heldNow,
          holder,
          plan: plan ?? null,
          reason: reason.trim(),
          holderSince: now.toISOString(),
          reminded: undefined,
          ancestorReminded: undefined,
        }
        if (userTest) moved.userTest = userTest
        else delete moved.userTest
        const registry = readRegistry(store)
        writeRegistry(store, {
          ...registry,
          locks: registry.locks.map((lock) => (lock.resource === resource ? moved : lock)),
        })
        transferred.push({ store, resource, prior })
        forcedFrom = prior.holder
      }
      const lock = takeLock(store, { resource, holder, ancestors, plan, reason, userTest, now })
      const key = `${store.file}\n${resource}`
      if (!existed.has(key)) created.add(key)
      taken.push({ store, resource, lock, inherited: lock.holder !== holder, forcedFrom })
    }
  } catch (error) {
    // A holder that appeared between the check and a write leaves the earlier locks taken. Release
    // only the locks this call created, never one the caller already held.
    for (const { store, resource } of taken) {
      if (created.has(`${store.file}\n${resource}`)) releaseLock(store, { resource, caller: holder })
    }
    for (const { store, resource, prior } of transferred) {
      const registry = readRegistry(store)
      writeRegistry(store, {
        ...registry,
        locks: registry.locks.map((lock) => (lock.resource === resource ? prior : lock)),
      })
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
function dropWaiter(store, registry, held, holder) {
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const kept = waiters.filter((waiter) => waiter.holder !== holder)
  if (kept.length === waiters.length) return
  held.waiters = kept
  writeRegistry(store, registry)
}

/**
 * Take a lock, or queue for it when another session holds it.
 *
 * A free lock is taken at once. A lock held by the caller or an ancestor is returned as held. Any
 * other holder puts the caller at the end of the lock's FIFO queue, or at its front when `front`
 * marks a session's next request after a refused cycle.
 */
export function requestLock(store, { resource, holder, ancestors = [], plan, reason, now = new Date(), front = false }) {
  validateLock(store, resource, reason)
  const registry = readRegistry(store)
  const locks = registry.locks
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) {
    const lock = newLock({ resource, holder, plan, reason, now })
    writeRegistry(store, { ...registry, locks: [...locks, lock] })
    return { kind: "taken", lock }
  }
  if (held.holder === holder || ancestors.includes(held.holder)) {
    dropWaiter(store, registry, held, holder)
    return { kind: "held", lock: held }
  }
  const waiters = Array.isArray(held.waiters) ? held.waiters : []
  const queued = waiters.find((waiter) => waiter.holder === holder)
  if (queued) return { kind: "queued", lock: held, position: waiters.indexOf(queued) + 1 }
  const waiter = { holder, plan: plan ?? null, reason: reason.trim(), since: now.toISOString() }
  held.waiters = front ? [waiter, ...waiters] : [...waiters, waiter]
  writeRegistry(store, { ...registry, locks: locks.map((lock) => (lock === held ? held : lock)) })
  return { kind: "queued", lock: held, position: front ? 1 : held.waiters.length }
}

/** Return the stores of a wait graph without reading one registry file twice. */
function uniqueStores(stores) {
  const seen = new Set()
  return stores.filter((store) => {
    if (seen.has(store.file)) return false
    seen.add(store.file)
    return true
  })
}

/**
 * Build the wait edges of every store's queues: each waiter waits for the lock's holder, and for
 * every session ahead of it in that queue.
 */
function waitEdges(stores) {
  const edges = new Map()
  const add = (from, to, resource, store, kind) => {
    if (!from || !to || from === to) return
    const list = edges.get(from) ?? []
    list.push({ from, to, resource, store, kind })
    edges.set(from, list)
  }
  for (const store of stores) {
    for (const lock of readLocks(store)) {
      const waiters = Array.isArray(lock.waiters) ? lock.waiters : []
      waiters.forEach((waiter, index) => {
        add(waiter.holder, lock.holder, lock.resource, store, "holder")
        for (const ahead of waiters.slice(0, index)) add(waiter.holder, ahead.holder, lock.resource, store, "ahead")
      })
    }
  }
  return edges
}

/** Return the edges from `start` to one of `targets`, or null when no path reaches one. */
function pathTo(edges, start, targets) {
  if (targets.has(start)) return []
  const queue = [start]
  const seen = new Set([start])
  const parent = new Map()
  while (queue.length) {
    const from = queue.shift()
    for (const edge of edges.get(from) ?? []) {
      if (seen.has(edge.to)) continue
      parent.set(edge.to, { from, edge })
      if (targets.has(edge.to)) {
        const path = []
        for (let node = edge.to; node !== start; ) {
          const step = parent.get(node)
          path.unshift(step.edge)
          node = step.from
        }
        return path
      }
      seen.add(edge.to)
      queue.push(edge.to)
    }
  }
  return null
}

/**
 * Return the cycle a request would close, or null. A lock held by the caller or an ancestor is the
 * caller's, so a path from a new wait back to the caller or an ancestor closes it. With `front`,
 * the request waits only for each lock's holder, not for the sessions behind it.
 */
function closesCycle(entries, { holder, ancestors, stores, front }) {
  const targets = new Set([holder, ...ancestors])
  const edges = waitEdges(stores)
  const fresh = []
  for (const { store, resource } of entries) {
    const held = readLocks(store).find((lock) => lock.resource === resource)
    if (!held) continue
    if (held.holder === holder || ancestors.includes(held.holder)) continue
    const waiters = Array.isArray(held.waiters) ? held.waiters : []
    if (waiters.some((waiter) => waiter.holder === holder)) continue
    const add = (to, kind) => {
      if (!to || to === holder || ancestors.includes(to)) return
      const edge = { from: holder, to, resource, store, kind }
      fresh.push(edge)
      const list = edges.get(holder) ?? []
      list.push(edge)
      edges.set(holder, list)
    }
    add(held.holder, "holder")
    if (front) {
      // The front position puts every session already queued for the lock behind the caller.
      for (const waiter of waiters) {
        if (!waiter.holder || waiter.holder === holder || ancestors.includes(waiter.holder)) continue
        const edge = { from: waiter.holder, to: holder, resource, store, kind: "ahead" }
        const list = edges.get(waiter.holder) ?? []
        list.push(edge)
        edges.set(waiter.holder, list)
      }
    } else {
      for (const waiter of waiters) add(waiter.holder, "ahead")
    }
  }
  for (const edge of fresh) {
    const path = pathTo(edges, edge.to, targets)
    if (path) return { edges: [edge, ...path] }
  }
  return null
}

/** Return the sentence that names who holds a resource of the cycle. */
function holderName(holder, ancestors, id) {
  if (id === holder) return `you (session ${holder})`
  return ancestors.includes(id) ? `your ancestor session ${id}` : `session ${id}`
}

/** Name a cycle hop by hop, so the caller reads who holds what and waits for what. */
function cycleChain(cycle, holder, ancestors) {
  const family = new Set([holder, ...ancestors])
  const [first, ...rest] = cycle.edges
  const parts = []
  let actor = first.to
  let text =
    first.kind === "holder"
      ? `session ${actor} holds "${first.resource}"`
      : `session ${actor} is ahead of you in the queue for "${first.resource}"`
  for (const edge of rest) {
    if (edge.from !== actor) {
      parts.push(text)
      actor = edge.from
      text = `session ${actor}`
    }
    const target = holderName(holder, ancestors, edge.to)
    const action =
      edge.kind === "holder"
        ? family.has(edge.to)
          ? `waits for "${edge.resource}", which ${holderName(holder, ancestors, edge.to)} ${edge.to === holder ? "hold" : "holds"}`
          : `waits for "${edge.resource}", held by session ${edge.to}`
        : `is behind ${target} in the queue for "${edge.resource}"`
    text += text === `session ${actor}` ? ` ${action}` : ` and ${action}`
    if (family.has(edge.to)) {
      parts.push(text)
      text = null
      break
    }
    parts.push(text)
    actor = edge.to
    text = edge.kind === "holder" ? `session ${actor} holds "${edge.resource}"` : `session ${actor}`
  }
  if (text) parts.push(text)
  return parts.map((part, index) => (index ? part[0].toUpperCase() + part.slice(1) : part)).join(". ") + "."
}

/** The refusal text: the cycle hop by hop, then how the caller breaks it and rejoins first. */
function cycleMessage(holder, ancestors, cycle, requested) {
  const family = new Set([holder, ...ancestors])
  const direct = []
  const inherited = []
  const ahead = []
  const holders = new Set()
  for (const edge of cycle.edges) {
    if (!family.has(edge.to)) continue
    if (edge.kind === "ahead") {
      if (!ahead.includes(edge.resource)) ahead.push(edge.resource)
      continue
    }
    const list = edge.to === holder ? direct : inherited
    if (!list.includes(edge.resource)) list.push(edge.resource)
    holders.add(edge.to)
  }
  const needs = direct.length ? direct : inherited.length ? inherited : ahead
  const quoted = needs.map((resource) => `"${resource}"`).join(" and ")
  const together = [...new Set([...direct, ...inherited, ...requested])]
  let release
  if (direct.length) {
    release = `Finish what needs ${quoted}, release ${needs.length > 1 ? "them" : "it"} with lock_release, then request ${JSON.stringify(together)} together with lock_request; you go first in line for them.`
  } else if (inherited.length) {
    const releasers = [...holders].map((id) => `session ${id}`).join(" and ")
    release = `Finish what needs ${quoted}, have ${releasers} release ${needs.length > 1 ? "them" : "it"} with lock_release, then request ${JSON.stringify(together)} together with lock_request; you go first in line for them.`
  } else {
    release = `Finish what needs ${quoted} when it is granted, release ${needs.length > 1 ? "them" : "it"} with lock_release, then request ${JSON.stringify(requested)} again with lock_request.`
  }
  return `Waiting for "${cycle.edges[0].resource}" would deadlock: ${cycleChain(cycle, holder, ancestors)} ${release}`
}

/** Record that a refused session may join these locks' queues at the front on its next request. */
function recordCycleYields(cycle, holder, ancestors) {
  const family = new Set([holder, ...ancestors])
  const byStore = new Map()
  for (const edge of cycle.edges) {
    if (!family.has(edge.to) || edge.kind !== "holder") continue
    const entry = byStore.get(edge.store.file) ?? { store: edge.store, resources: [] }
    if (!entry.resources.includes(edge.resource)) entry.resources.push(edge.resource)
    byStore.set(edge.store.file, entry)
  }
  for (const { store, resources } of byStore.values()) {
    const registry = readRegistry(store)
    const marker = registry.yields.find((candidate) => candidate.holder === holder)
    if (marker) {
      for (const resource of resources) if (!marker.resources.includes(resource)) marker.resources.push(resource)
    } else {
      registry.yields.push({ holder, resources: [...resources] })
    }
    writeRegistry(store, registry)
  }
}

/**
 * Take every free named lock and queue for every held one, in one call. `entries` are
 * `{ store, resource }`, so a call may mix workspace and machine-wide resources. `graphStores` are
 * the registries the wait graph spans, including every registered workspace's registry.
 *
 * A request that would close a wait cycle queues nothing and throws, naming the cycle. The refusal
 * records a yield marker for each lock the cycle runs through, so the session's next request that
 * includes one of those locks joins its queues at the front.
 */
export function requestLocks(entries, { holder, ancestors = [], plan, reason, now = new Date(), graphStores = [] }) {
  const stores = uniqueStores([...entries.map(({ store }) => store), ...graphStores])
  const used = new Map()
  for (const { store, resource } of entries) {
    const marker = readYields(store).find((candidate) => candidate.holder === holder && candidate.resources.includes(resource))
    if (marker) used.set(store.file, { store, marker })
  }
  let front = used.size > 0
  if (front && closesCycle(entries, { holder, ancestors, stores, front: true })) front = false
  const cycle = closesCycle(entries, { holder, ancestors, stores, front })
  if (cycle) {
    recordCycleYields(cycle, holder, ancestors)
    throw new Error(cycleMessage(holder, ancestors, cycle, [...new Set(entries.map(({ resource }) => resource))]))
  }
  const results = entries.map(({ store, resource }) => ({
    store,
    resource,
    ...requestLock(store, { resource, holder, ancestors, plan, reason, now, front }),
  }))
  for (const { store } of used.values()) removeYield(store, holder)
  return results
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
  const registry = readRegistry(store)
  const locks = registry.locks
  const held = locks.find((lock) => lock.resource === resource)
  if (!held) throw new Error(`"${resource}" is not locked`)
  if (held.holder !== caller && !byAncestor) {
    throw new Error(`"${resource}" is locked by session ${held.holder}; only it or one of its ancestors may release it`)
  }
  if (!next) {
    writeRegistry(store, { ...registry, locks: locks.filter((lock) => lock !== held) })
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
    woken: undefined,
    userTest: undefined,
    waiters,
  }
  writeRegistry(store, { ...registry, locks: locks.map((lock) => (lock === held ? granted : lock)) })
  return { released: held, granted }
}

/** Record when a lock's holder was last reminded, which spaces out its next reminder. */
export function markReminded(store, resource, now = new Date()) {
  const registry = readRegistry(store)
  for (const lock of registry.locks) if (lock.resource === resource) lock.reminded = now.toISOString()
  writeRegistry(store, registry)
}

/** Record when the holder's ancestors were last reminded about a stopped child's lock. */
export function markAncestorReminded(store, resource, now = new Date()) {
  const registry = readRegistry(store)
  for (const lock of registry.locks) if (lock.resource === resource) lock.ancestorReminded = now.toISOString()
  writeRegistry(store, registry)
}

/** Record that a stopped holder and its root were woken about a lock, which happens once per holding. */
export function markWoken(store, resource, now = new Date()) {
  const registry = readRegistry(store)
  for (const lock of registry.locks) if (lock.resource === resource) lock.woken = now.toISOString()
  writeRegistry(store, registry)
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
