// The `started` and `notice` event schemas the workflow and coordinator RPCs both define.
//
// `started` names a session a command opened and the session that asked for it, so the terminal
// can open the new session. `notice` carries a result for the person, which the terminal showing
// the session shows as a toast.

/** The `started` event schema, naming the opened session and the session that asked for it. */
export const startedSchema = {
  type: "object",
  properties: { sessionID: { type: "string" }, from: { type: "string" } },
  required: ["sessionID", "from"],
  additionalProperties: false,
}

/** The `notice` event schema, naming the session and the message to show. */
export const noticeSchema = {
  type: "object",
  properties: { sessionID: { type: "string" }, message: { type: "string" } },
  required: ["sessionID", "message"],
  additionalProperties: false,
}
