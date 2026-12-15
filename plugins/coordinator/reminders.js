// Time-based reminders for held resource locks.
//
// A lock's holder is reminded after its store's long interval when nobody waits, and after the short
// interval when a session waits, but only while the holder is working: a note sent to a stopped
// session would queue and reach it all at once at its next turn. The store is the workspace or the
// machine-wide config. Once the holder stops, only the lowest ancestor that is working now gets
// reminders, every short interval, until the lock is released, and only that ancestor may release
// for the holder. A session is active while `busy > idle` and inactive when its turn ends. User-test
// locks carry their own run identity and are never reminded.
//
// A stopped holder's lock also wakes the holder and the root of its session tree once, one short
// interval after the holder stopped, with a message that starts a turn. The wake is recorded on the
// lock and sent again only after the lock changes hands. It releases nothing.

import { isUserTestLock, markAncestorReminded, markReminded, markWoken, readLocks } from "./locks.js"

/** How often the coordinator checks the locks for a due reminder. */
export const REMINDER_CHECK_MS = 30_000

/** The nearest ancestor session that is working now, or null when none is. */
export async function lowestActiveAncestor(holder, existing) {
  for (let parentID = holder.parentID; parentID; ) {
    const parent = await existing(parentID)
    if (!parent) return null
    if ((parent.time?.busy ?? 0) > (parent.time?.idle ?? 0)) return parent
    parentID = parent.parentID
  }
  return null
}

/** Time-based reminders for held resource locks. */
export class LockReminders {
  constructor({ stores, location, existing, liveWaiters, note, wake }) {
    this.stores = stores
    this.location = location
    this.existing = existing
    this.liveWaiters = liveWaiters
    this.note = note
    this.wake = wake
  }

  /** Send every reminder due at `now` and record it on the lock. */
  async tick(now = new Date()) {
    const nowMs = now.getTime()
    const holders = new Map()
    const ancestors = new Map()
    const holderLocks = []
    const ancestorLocks = []
    const woken = new Map()

    for (const store of this.stores()) {
      const { lock_reminder_minutes: longMinutes, lock_reminder_short_minutes: shortMinutes } = store.settings
      const longMs = longMinutes * 60_000
      const shortMs = shortMinutes * 60_000
      for (const lock of readLocks(store)) {
        if (isUserTestLock(lock)) continue
        const holder = await this.existing(lock.holder)
        if (!holder || holder.time?.archived) continue
        if (holder.location?.directory !== this.location) continue
        const waiters = await this.liveWaiters(lock)
        const holderSince = Date.parse(lock.holderSince ?? lock.since)
        const lastOwn = Date.parse(lock.reminded ?? lock.holderSince ?? lock.since)
        const ownInterval = waiters.length ? shortMs : longMs
        const running = (holder.time?.busy ?? 0) > (holder.time?.idle ?? 0)
        if (running && Number.isFinite(lastOwn) && nowMs - lastOwn >= ownInterval) {
          const entry = holders.get(holder.id) ?? { resources: [], queued: 0 }
          entry.resources.push(lock.resource)
          entry.queued += waiters.length
          holders.set(holder.id, entry)
          holderLocks.push({ store, resource: lock.resource })
        }

        if (running) continue
        const stoppedAt = Number(holder.time?.idle ?? 0)
        if (!(stoppedAt > holderSince)) continue
        if (!lock.woken && nowMs - stoppedAt >= shortMs) {
          const entry = woken.get(holder.id) ?? { holder, locks: [], queued: 0 }
          entry.locks.push({ store, resource: lock.resource })
          entry.queued += waiters.length
          woken.set(holder.id, entry)
        }
        const ancestor = await this.lowestActiveAncestor(holder)
        if (!ancestor) continue
        const lastAncestor = lock.ancestorReminded ? Date.parse(lock.ancestorReminded) : 0
        if (nowMs - Math.max(stoppedAt, lastAncestor) < shortMs) continue
        const children = ancestors.get(ancestor.id) ?? new Map()
        const resources = children.get(holder.id) ?? []
        resources.push(lock.resource)
        children.set(holder.id, resources)
        ancestors.set(ancestor.id, children)
        ancestorLocks.push({ store, resource: lock.resource })
      }
    }

    for (const [holder, entry] of holders) {
      const names = entry.resources.map((resource) => `"${resource}"`).join(", ")
      const waiting = entry.queued ? ` ${entry.queued} session(s) are queued; releasing grants the first.` : ""
      await this.note(
        holder,
        `LOCK REMINDER: You still hold ${names}. Release each with lock_release as soon as the work that needs it is done.${waiting}`,
      )
    }
    for (const [ancestor, children] of ancestors) {
      const held = [...children]
        .map(([child, resources]) => `${resources.map((resource) => `"${resource}"`).join(", ")} by child ${child}`)
        .join("; ")
      await this.note(
        ancestor,
        `LOCK REMINDER: ${held} stopped. Release each with lock_release as soon as the work that needs it is done.`,
      )
    }

    for (const { holder, locks, queued } of woken.values()) {
      const names = locks.map(({ resource }) => `"${resource}"`).join(", ")
      const one = locks.length === 1
      const tail = queued ? ` ${queued} session(s) wait for ${one ? "it" : "them"}.` : ""
      const running =
        "If the resource is still running, check that its finishing will wake you, or the agent that can release the lock, and remember to release it then."
      await this.wake(
        holder.id,
        `LOCK WAITING: you still hold ${names}.${tail} If the work that needs ${one ? "it" : "them"} is finished, stop anything you started for ${one ? "it" : "them"} and release ${one ? "it" : "each"} with lock_release. ${running}`,
      )
      const root = await this.root(holder)
      if (root) {
        await this.wake(
          root.id,
          `LOCK WAITING: your child session ${holder.id} stopped but still holds ${names}.${tail} You may release ${one ? "it" : "each"} with lock_release. First check that nothing it started for ${one ? "the lock" : "the locks"} still runs. ${running}`,
        )
      }
      for (const { store, resource } of locks) markWoken(store, resource, now)
    }
    for (const { store, resource } of holderLocks) markReminded(store, resource, now)
    for (const { store, resource } of ancestorLocks) markAncestorReminded(store, resource, now)
  }

  /** The top session of the holder's tree, or null when the holder is the top or the top is gone. */
  async root(holder) {
    let top = holder
    for (let parentID = holder.parentID; parentID; ) {
      const parent = await this.existing(parentID)
      if (!parent) return null
      top = parent
      parentID = parent.parentID
    }
    return top.id === holder.id || top.time?.archived ? null : top
  }

  /** The nearest ancestor session that is working now, or null when none is. */
  async lowestActiveAncestor(holder) {
    return lowestActiveAncestor(holder, this.existing)
  }
}
