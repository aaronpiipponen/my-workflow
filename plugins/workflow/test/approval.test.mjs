// Verify the shadow implementer's approval gate and the refusals that protect shared text and tester agents.
import path from "node:path"

import { checker } from "../../test-support/harness.mjs"
import plugin from "../index.js"
import { harness, workspace } from "./fixtures.mjs"

const { check, report } = checker()

const roots = { main: workspace() }
const { ctx, captured } = harness(roots.main, { workspaces: [roots.main] })
await plugin.setup(ctx)

const evaluate = async (sessionID, command, directory = roots.main) => {
  const event = { sessionID, action: "shell", resources: [command], effect: "allow" }
  const previous = ctx.session.get
  ctx.session.get = async () => ({ location: { directory } })
  await captured.evaluate(event)
  ctx.session.get = previous
  return event
}

// A shadow implementer's edits and changing commands wait for the person's approval word, which
// lasts until their next message; scratch files and probing commands do not wait.
{
  const gated = harness(roots.main)
  await plugin.setup(gated.ctx)
  gated.captured.metadata.set("si", { shadowWorkingSession: true })
  const ask = async (action, resource) => {
    const event = { sessionID: "si", action, resources: [resource], effect: "allow" }
    await gated.captured.evaluate(event)
    return event.effect
  }
  const say = (text, metadata) => gated.captured.prompt({ sessionID: "si", messageID: "m", prompt: { text }, metadata, delivery: "steer" })
  await say("ok, fix it")
  const before = [
    await ask("edit", path.join(roots.main, "app.py")),
    await ask("edit", "/tmp/scratch/probe.mjs"),
    await ask("shell", "git commit -m x"),
    await ask("shell", "node /tmp/scratch/probe.mjs"),
    await ask("write", path.join(roots.main, "app.py")),
  ]
  await say("Go")
  await say("LOCK GRANTED", { coordinator: true })
  const approved = [
    await ask("edit", path.join(roots.main, "app.py")),
    await ask("shell", "git commit -m x"),
    await ask("write", path.join(roots.main, "app.py")),
  ]
  await gated.captured.commands.find((command) => command.name === "approval-cancel").execute({ sessionID: "si" })
  const cancelled = await ask("edit", path.join(roots.main, "app.py"))
  check(
    "a shadow implementer edits only between its approval word and the person's next message, told by toast and not in the chat",
    before.join() === "deny,allow,deny,allow,deny" &&
      approved.join() === "allow,allow,allow" &&
      cancelled === "deny" &&
      gated.captured.events.some((event) => event.name === "notice" && event.data.message.startsWith("Edits approved")) &&
      gated.captured.notes.length === 0,
  )
}

const denied = await evaluate("s10", "sed -i 's/a/b/' AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md")
check("denies an in-place edit of shared text and names the symlink", denied.effect === "deny" && /symlink/.test(denied.message ?? ""))
check("allows a plain read", (await evaluate("s13", "sed -n '1,20p' AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md")).effect === "allow")
check("denies an in-place edit of AGENTS.md", (await evaluate("s16", "sed -i 's/a/b/' AGENTS.md")).effect === "deny")
check("allows an in-place edit of product code", (await evaluate("s17", "sed -i 's/a/b/' src/foo.py")).effect === "allow")
// Every subagent tool reaches a child through the permission service, so refusing the action here
// covers the plain tool, subagent_foreground and Code Mode.
const subagent = async (sessionID, resource, directory = roots.main) => {
  const event = { sessionID, action: "subagent", resources: [resource], effect: "allow" }
  const previous = ctx.session.get
  ctx.session.get = async () => ({ location: { directory } })
  await captured.evaluate(event)
  ctx.session.get = previous
  return event
}
const testerStart = await subagent("s30", "user-tester")
const mergerStart = await subagent("s30", "user-report-merger")
check(
  "no session may start a user tester or report merger as a subagent",
  testerStart.effect === "deny" &&
    mergerStart.effect === "deny" &&
    /\/user-test/.test(testerStart.message ?? "") &&
    (await subagent("s30", "phase-implementer")).effect === "allow",
)
// The guard judges the write target, not any instruction path the command's text mentions.
check(
  "allows a command that only mentions an instruction path",
  (await evaluate("s21", "cat > AGENT-INSTRUCTIONS/PLANS/demo/notes.md <<'E'\nsee AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py\nE")).effect === "allow",
)

report()
