// Build a direct tool definition whose result is a `{ content }` value.
//
// A direct tool sets `codemode: false`, so a session with no Code Mode execute still sees it and
// the tool runs on its own input instead.

/**
 * Build a direct tool that runs `execute(input, sessionID)` and returns its result as `content`.
 *
 * The schema requires every property.
 */
export function directTool(name, description, properties, execute) {
  return {
    name,
    description,
    input: { type: "object", properties, required: Object.keys(properties), additionalProperties: false },
    options: { codemode: false },
    execute: async (input, context) => ({ content: await execute(input, context.sessionID) }),
  }
}
