// The registry through which the coordinator closes a tester's browser context directly.
//
// The browser plugin registers one closer per open context and removes it on close, and the
// coordinator's /tester-close reaches that context through the same entry.

const closers = new Map()

/** Register the close of one tester's context under its session id. */
export function registerBrowserCloser(sessionID, close) {
  closers.set(sessionID, close)
}

/** Forget one tester's closer; a session with no context is already closed. */
export function unregisterBrowserCloser(sessionID) {
  closers.delete(sessionID)
}

/** Forget every tester's closer, after the fleet has closed its contexts. */
export function clearBrowserClosers() {
  closers.clear()
}

/** Close one tester's context from another plugin; a session with no context is already closed. */
export async function closeTesterBrowser(sessionID) {
  const close = closers.get(sessionID)
  if (close) await close()
}
