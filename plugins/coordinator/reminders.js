// Time-based reminders for held resource locks.
//
// A lock's holder is reminded after its store's long interval when nobody waits, and after the short
// interval when a session waits. The store is the workspace or the machine-wide config. Once the
// holder stops, only the lowest ancestor that is working now gets reminders, every short interval,
// until the lock is released, and only that ancestor may release for the holder. A session is active
// while `busy > idle` and inactive when its turn ends. User-test locks carry their own run identity
// and are never reminded.

import { isUserTestLock, markAncestorReminded, markReminded, readLocks } from "./locks.js"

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
  constructor({ stores, location, existing, liveWaiters, note }) {
    this.stores = stores
    this.location = location
    this.existing = existing
    this.liveWaiters = liveWaiters
    this.note = note
  }

  /** Send every reminder due at `now` and record it on the lock. */
  async tick(now = new Date()) {
    const nowMs = now.getTime()
    const holders = new Map()
    const ancestors = new Map()
    const holderLocks = []
    const ancestorLocks = []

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
        if (Number.isFinite(lastOwn) && nowMs - lastOwn >= ownInterval) {
          const entry = holders.get(holder.id) ?? { resources: [], queued: 0 }
          entry.resources.push(lock.resource)
          entry.queued += waiters.length
          holders.set(holder.id, entry)
          holderLocks.push({ store, resource: lock.resource })
        }

        if ((holder.time?.busy ?? 0) > (holder.time?.idle ?? 0)) continue
        const stoppedAt = Number(holder.time?.idle ?? 0)
        if (!(stoppedAt > holderSince)) continue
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

    for (const { store, resource } of holderLocks) markReminded(store, resource, now)
    for (const { store, resource } of ancestorLocks) markAncestorReminded(store, resource, now)
  }

  /** The nearest ancestor session that is working now, or null when none is. */
  async lowestActiveAncestor(holder) {
    return lowestActiveAncestor(holder, this.existing)
  }
}
