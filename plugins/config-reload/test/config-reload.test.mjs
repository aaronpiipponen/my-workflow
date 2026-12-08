// Verify config-reload reuses its process state, rebuilds on a version change, and reloads each
// service only for the events it owns.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import os from "node:os"
import path from "node:path"

import { checker } from "../../test-support/harness.mjs"
import plugin from "../index.js"

const { check, report } = checker()
const STATE = Symbol.for("opencode.config-reload.v2.state")

const base = mkdtempSync(path.join(os.tmpdir(), "config-reload-"))
const dir = path.join(base, "opencode")
mkdirSync(path.join(dir, "agent"), { recursive: true })
process.env.XDG_CONFIG_HOME = base

function context(directory) {
  const calls = []
  const reload = (name) => async () => calls.push(name)
  return {
    calls,
    ctx: {
      location: { directory },
      provider: { reload: reload("provider") },
      model: { reload: reload("model") },
      agent: { reload: reload("agent") },
    },
  }
}

async function waitFor(condition) {
  const deadline = Date.now() + 4000
  while (Date.now() < deadline) {
    if (condition()) return true
    await new Promise((resolve) => setTimeout(resolve, 25))
  }
  return false
}

const first = context("one")
await plugin.setup(first.ctx)
const state = globalThis[STATE]
const watchers = state.watchers
const second = context("two")
const dispose = await plugin.setup(second.ctx)
dispose()
check(
  "a same-version setup reuses the state and its watchers",
  globalThis[STATE] === state && state.watchers === watchers && state.contexts.has(first.ctx) && !state.contexts.has(second.ctx),
)

for (const watcher of state.watchers) watcher.close()
const staleWatcher = { closed: false, close() { this.closed = true } }
const stale = {
  version: 0,
  contexts: new Set(),
  watchers: [staleWatcher],
  timer: null,
  firstPending: null,
  pending: { config: false, agents: false },
  running: false,
  queued: false,
}
globalThis[STATE] = stale
const third = context("three")
await plugin.setup(third.ctx)
const rebuilt = globalThis[STATE]
check(
  "a different STATE_VERSION closes the old watchers and starts fresh",
  rebuilt !== stale && staleWatcher.closed && rebuilt.watchers.length > 0 && rebuilt.contexts.size === 1 && rebuilt.contexts.has(third.ctx),
)

writeFileSync(path.join(dir, "opencode.json"), "{}\n")
const configLoaded = await waitFor(() => third.calls.includes("provider") && third.calls.includes("model"))
const agentAfterConfig = third.calls.includes("agent")
writeFileSync(path.join(dir, "agent", "extra.md"), "---\ndescription: Extra\n---\n")
const agentLoaded = await waitFor(() => third.calls.includes("agent"))
check(
  "a config change reloads provider and model, an agent file also the agent service",
  configLoaded && !agentAfterConfig && agentLoaded,
)

for (const watcher of rebuilt.watchers) watcher.close()
delete globalThis[STATE]
rmSync(base, { recursive: true, force: true })
report()
