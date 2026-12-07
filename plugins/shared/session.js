// A child session's outcome and the permission check that starts it, for the plugins that run
// subagents.
//
// The coordinator starts phase implementers, user testers and the story writer through these
// helpers, and the subagent-foreground tool reads its child's last round and authorizes the agent
// it starts.

// Scan backwards for the last message of one type, so the newest round wins when a continued
// session holds several.
function lastIndex(messages, type, before = messages.length) {
  for (let index = before - 1; index >= 0; index -= 1) {
    if (messages[index]?.type === type) return index
  }
  return -1
}

// The idle message closes the child's last round and carries its outcome. The last assistant
// message before it carries the text of that round. The coordinator's channel reads a partner
// orchestrator's reply the same way.
export function lastRound(messages) {
  const idleIndex = lastIndex(messages, "idle")
  if (idleIndex === -1) return {}
  return {
    idle: messages[idleIndex],
    assistant: messages[lastIndex(messages, "assistant", idleIndex)],
  }
}

export function assistantText(message) {
  const content = Array.isArray(message?.content) ? message.content : []
  return content
    .filter((part) => part?.type === "text" && typeof part.text === "string")
    .map((part) => part.text)
    .join("\n")
    .trim()
}

// Render a structured error as one line, so the caller sees the provider's own message.
export function errorText(error) {
  if (!error) return "no error detail"
  const message = typeof error.message === "string" && error.message ? error.message : "no error message"
  return typeof error.type === "string" && error.type ? `${error.type}: ${message}` : message
}

// The permission resource is the child agent id, so the configured agent is resolved from the
// agent catalog first. A display name resolves too, the way the built-in subagent tool resolves
// the agent it starts.
export async function resolveAgent(ctx, requested) {
  const { data: agents } = await ctx.agent.list()
  const catalog = Array.isArray(agents) ? agents : []
  const child =
    catalog.find((candidate) => candidate?.id === requested) ??
    catalog.find((candidate) => candidate?.name === requested)
  if (!child) throw new Error(`subagent_foreground: unknown agent ${requested}`)
  return child
}

// Apply the calling agent's `subagent` permission for the child, with the built-in tool's action,
// resource and tool source. ctx.permission.assert prompts the user on an ask and rejects on a
// deny or a rejection; either way the caller gets a message naming itself and the requested agent.
export async function assertSubagentAllowed(ctx, child, context) {
  try {
    await ctx.permission.assert({
      sessionID: context.sessionID,
      agent: context.agent,
      source: { type: "tool", messageID: context.messageID, id: context.id },
      action: "subagent",
      resources: [child.id],
      save: [child.id],
    })
  } catch (error) {
    throw new Error(
      `subagent_foreground: agent ${context.agent} may not start agent ${child.id}: ${errorText(error)}`,
      { cause: error },
    )
  }
}
