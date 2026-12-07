// The workflow RPC's notice channel, shared with the coordinator plugin so command results reach
// the terminal's existing toast listener. Each location keeps its own workflow RPC handle.

const senders = new Map()

/**
 * Register the workflow notice sender for one plugin location.
 *
 * Returns a cleanup that removes only the sender it registered, so an older plugin instance cannot
 * clear a newer one during a reload.
 */
export function setWorkflowNotice(location, send) {
  if (typeof send !== "function") {
    senders.delete(location)
    return () => {}
  }
  senders.set(location, send)
  return () => {
    if (senders.get(location) === send) senders.delete(location)
  }
}

/** Show one command result as a toast; false when this location has no workflow RPC. */
export async function workflowNotice(location, sessionID, message) {
  const send = senders.get(location)
  if (!send) return false
  await send(sessionID, message)
  return true
}
