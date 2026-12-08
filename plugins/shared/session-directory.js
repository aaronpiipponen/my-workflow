// Resolve the project directory of the session the terminal UI is showing.
//
// The RPC lives in the project of the session's directory, which differs from the terminal's
// location when a session was opened with Ctrl+O from another folder. The session store holds the
// current project's sessions, so another project's session is read from the API.

/** Return the directory of the session in the current route, or the terminal's own directory. */
export async function sessionDirectory(context) {
  const route = context.ui.router.current()
  const sessionID = route?.type === "session" ? route.sessionID : undefined
  const known = sessionID ? context.data.session.get(sessionID) : undefined
  if (known?.location?.directory) return known.location.directory
  if (!sessionID) return context.location.directory
  try {
    const session = await context.client.session.get({ sessionID }, { location: { directory: context.location.directory } })
    return session?.location?.directory ?? context.location.directory
  } catch {
    return context.location.directory
  }
}
