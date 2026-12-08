// Open a newly started coordinator session in the terminal UI, and run the `/orchestrators` dialog.
import { sessionDirectory } from "../shared/session-directory.js"
import { Coordinator, ORCHESTRATOR_ACTIONS } from "./rpc.js"

// List the workspace's linked orchestrators, then act on the one the user picks.
async function manageOrchestrators(context) {
  const rpc = context.client.rpc(Coordinator)
  const directory = await sessionDirectory(context)
  const options = { location: { directory } }
  try {
    const { message, orchestrators } = await rpc.orchestrators({ directory }, options)
    if (!orchestrators.length) {
      context.ui.toast.show({ message })
      return
    }
    const sessionID = await context.ui.dialog.select({
      title: "Linked orchestrators",
      options: orchestrators.map((row) => ({
        value: row.sessionID,
        title: `${row.plan}: ${row.running ? "running" : "idle"}, ${row.hold}`,
        description: `${row.title} (${row.sessionID})`,
      })),
    })
    if (!sessionID) return
    const action = await context.ui.dialog.select({ title: "Orchestrator action", options: ORCHESTRATOR_ACTIONS })
    if (!action) return
    const result = await rpc.orchestratorAction({ directory, sessionID, action }, options)
    context.ui.toast.show({ message: result.message })
  } catch (error) {
    context.ui.toast.show({ message: `The orchestrators dialog failed: ${error?.message ?? error}` })
  }
}

export default {
  id: "coordinator.tui",
  setup(context) {
    if (typeof context?.client?.rpc !== "function" || typeof context?.ui?.router?.navigate !== "function") return
    if (typeof context.keymap?.layer === "function" && typeof context.ui.dialog?.select === "function") {
      context.keymap.layer(() => ({
        mode: "global",
        commands: [
          {
            id: "coordinator.orchestrators",
            title: "Manage the linked plan orchestrators",
            slash: { name: "orchestrators" },
            run: () => manageOrchestrators(context),
          },
        ],
      }))
    }
    const started = context.client.rpc(Coordinator).events.on("started", (event) => {
      const { sessionID, from } = event?.data ?? {}
      const route = context.ui.router.current()
      // Only the terminal showing the linking session follows the event.
      if (!sessionID || route?.type !== "session" || route.sessionID !== from) return
      context.ui.router.navigate({ type: "session", sessionID })
    })
    // Only the terminal showing the session a notice is about shows it.
    const notices = context.client.rpc(Coordinator).events.on("notice", (event) => {
      const { sessionID, message } = event?.data ?? {}
      const route = context.ui.router.current()
      if (sessionID && message && route?.type === "session" && route.sessionID === sessionID) context.ui.toast.show({ message })
    })
    return () => {
      started()
      notices()
    }
  },
}
