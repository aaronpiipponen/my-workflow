// Verify the foreground subagent tool against a mock OpenCode context.
import { checker, mockContext } from "../../test-support/harness.mjs"
import plugin from "../index.js"

const { check, report } = checker()

const SUCCESS = [
  { type: "assistant", content: [{ type: "text", text: "the report" }] },
  { type: "idle", outcome: "succeeded" },
]

const CONTEXT = {
  sessionID: "ses_parent",
  agent: "builder",
  messageID: "msg_1",
  id: "tool_1",
}

const INPUT = {
  agent: "reviewer",
  description: "Review the change",
  prompt: "Audit the change and report findings.",
}

function mock({ messages = SUCCESS, allow = true } = {}) {
  const switched = []
  const creates = []
  const h = mockContext({
    session: {
      create: async (input) => {
        creates.push(input)
        return { id: "ses_child" }
      },
      get: async ({ sessionID }) => ({ id: sessionID, agent: "reviewer", time: {} }),
      switchAgent: async (input) => {
        switched.push(input)
      },
      context: async () => messages,
    },
    agents: [{ id: "reviewer", name: "Reviewer" }],
    permission: { deny: !allow },
  })
  return {
    ctx: h.ctx,
    calls: {
      assert: h.permission.asserted,
      create: creates,
      switchAgent: switched,
      prompt: h.sessions.calls.prompts,
      wait: h.sessions.calls.waits,
    },
    tool: () => h.tools.tools.subagent_foreground,
  }
}

async function run(h, input = INPUT) {
  return h.tool().execute(input, CONTEXT)
}

// The setup registers the tool and returns the child's report with its session id.
{
  const h = mock()
  await plugin.setup(h.ctx)
  check("registers subagent_foreground", h.tool()?.name === "subagent_foreground")

  const result = await run(h)
  check("returns the child's text", result.content.startsWith("the report"))
  check("reports the child session id", result.content.endsWith("sessionID: ses_child"))
  check("reports the child agent", result.metadata.agent === "reviewer")
  check("creates the child under the calling session", h.calls.create[0]?.parentID === "ses_parent")
  check("waits for the child", h.calls.wait[0]?.sessionID === "ses_child")
}

// The permission resource is the resolved child agent id.
{
  const h = mock()
  await plugin.setup(h.ctx)
  await run(h, { ...INPUT, agent: "Reviewer" })
  const request = h.calls.assert[0]
  check("authorizes the child agent", request?.action === "subagent")
  check("uses the child id as the resource", request?.resources?.[0] === "reviewer")
}

// A denied child never creates a session.
{
  const h = mock({ allow: false })
  await plugin.setup(h.ctx)
  let error = null
  await run(h).catch((caught) => {
    error = caught
  })
  check("rejects a denied child", error !== null && h.calls.create.length === 0)
}

// A failed child returns its own error, never text.
{
  const h = mock({
    messages: [{ type: "idle", outcome: "failed", error: { type: "provider", message: "boom" } }],
  })
  await plugin.setup(h.ctx)
  let error = null
  await run(h).catch((caught) => {
    error = caught
  })
  check("throws the child's failure", error !== null)
}

// Continuing a session switches it to the named agent.
{
  const h = mock()
  h.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, agent: "other", time: {} })
  await plugin.setup(h.ctx)
  await run(h, { ...INPUT, sessionID: "ses_existing" })
  check(
    "switches a continued session to the named agent",
    h.calls.switchAgent[0]?.sessionID === "ses_existing" &&
      h.calls.switchAgent[0]?.agent === "reviewer",
  )
  check("creates no session when continuing", h.calls.create.length === 0)
}

report()
