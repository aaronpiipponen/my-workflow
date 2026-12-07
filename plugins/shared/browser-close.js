// The registry through which the coordinator closes a tester's browser directly.
//
// The browser plugin registers one closer per open context and one per launched run, and removes
// each on close. The coordinator's /tester-close reaches a context through the session entry, and
// a run's finish, cancel or failure reaches its Chromium through the run entry. The registry lives
// on the process, not the module: every location loads its own copy of the plugins, and the
// service reloads a plugin whose files change, so all of them must reach the same entries.

const REGISTRY = Symbol.for("my-workflow.shared.browser-closers")
const { closers, runClosers } = (globalThis[REGISTRY] ??= { closers: new Map(), runClosers: new Map() })

/** Register the close of one tester's context under its session id. */
export function registerBrowserCloser(sessionID, close) {
  closers.set(sessionID, close)
}

/** Forget one tester's closer; a session with no context is already closed. */
export function unregisterBrowserCloser(sessionID) {
  closers.delete(sessionID)
}

/** Close one tester's context from another plugin; a session with no context is already closed. */
export async function closeTesterBrowser(sessionID) {
  const close = closers.get(sessionID)
  if (close) await close()
}

/** Register the close of one user-test run's Chromium under its run id. */
export function registerRunCloser(run, close) {
  runClosers.set(run, close)
}

/** Forget one run's closer; a run with no browser is already closed. */
export function unregisterRunCloser(run) {
  runClosers.delete(run)
}

/** Close one run's Chromium from another plugin; a run with no browser is already closed. */
export async function closeRunBrowser(run) {
  const close = runClosers.get(run)
  if (close) await close()
}
