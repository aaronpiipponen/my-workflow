// Shared building blocks for the plugin suites: the check counter, the session store and RPC
// capture a mock OpenCode context uses, the tool and command capture, an event stream, a Git
// fixture and a polling wait.

import { execFileSync } from "node:child_process"

/** The one check counter every suite prints with. */
export function checker() {
  let passed = 0
  let failed = 0
  const check = (name, condition, extra = "") => {
    if (condition) {
      passed++
      console.log("ok   " + name)
    } else {
      failed++
      console.log("FAIL " + name + (extra ? "  -> " + extra : ""))
    }
  }
  const report = () => {
    console.log(`\n${passed} passed, ${failed} failed`)
    process.exitCode = failed ? 1 : 0
  }
  return { check, report }
}

/** A mock `ctx.tool.transform` that records each registered tool by name. */
export function toolCapture({ onAdd } = {}) {
  const tools = {}
  const transform = async (edit) => {
    edit({
      add: (definition) => {
        tools[definition.name] = definition
        onAdd?.(definition)
      },
      namespace: () => {},
    })
    return { dispose: async () => {} }
  }
  return { tools, transform }
}

/** A mock `ctx.command.transform` that records each registered command by name. */
export function commandCapture({ onAdd } = {}) {
  const commands = {}
  const transform = async (edit) => {
    edit({
      add: (command) => {
        commands[command.name] = command
        onAdd?.(command)
      },
    })
    return { dispose: async () => {} }
  }
  return { commands, transform }
}

/** A mock `ctx.rpc.register` that records the handlers and every emitted event. */
export function rpcCapture() {
  const captured = { handlers: null, events: [] }
  const service = {
    register: async (_definition, handlers) => {
      captured.handlers = handlers
      return { events: { emit: async (name, data) => captured.events.push({ name, data }) } }
    },
  }
  return { service, captured }
}

/**
 * A mock `ctx.session` service over a Map, with the parts every suite shares.
 *
 * Each method can be replaced; the default create makes a `session-<n>` id, inherits a parent's
 * location and records the input. The returned `calls` collects prompts, notes, interrupts and
 * created inputs from the default methods.
 */
export function sessionCapture({ initial = [], create, get, update, prompt, interrupt, synthetic, wait, context, hook, switchAgent, prefix = "session" } = {}) {
  const sessions = new Map(initial.map((session) => [session.id, session]))
  const calls = { prompts: [], notes: [], interrupts: [], creates: [], hooks: [], waits: [] }
  const session = {
    get:
      get ??
      (async ({ sessionID }) => {
        const found = sessions.get(sessionID)
        if (!found) throw Object.assign(new Error(`Session not found: ${sessionID}`), { _tag: "SessionNotFoundError" })
        return found
      }),
    create:
      create ??
      (async (input) => {
        calls.creates.push(input)
        const id = `${prefix}-${calls.creates.length}`
        const parent = input.parentID && sessions.get(input.parentID)
        sessions.set(id, { id, ...input, location: input.location ?? parent?.location })
        return { id }
      }),
    update:
      update ??
      (async ({ sessionID, ...fields }) => {
        const found = sessions.get(sessionID)
        if (found) Object.assign(found, fields)
      }),
    prompt: prompt ?? (async (input) => calls.prompts.push(input)),
    interrupt: interrupt ?? (async ({ sessionID }) => calls.interrupts.push(sessionID)),
    synthetic: synthetic ?? (async (input) => calls.notes.push(input)),
    wait: wait ?? (async (input) => calls.waits.push(input)),
    context:
      context ??
      (async () => [
        { type: "assistant", content: [{ type: "text", text: "" }] },
        { type: "idle", outcome: "succeeded" },
      ]),
    hook:
      hook ??
      (async (name, callback) => {
        calls.hooks.push({ name, callback })
        return { dispose: async () => {} }
      }),
  }
  if (switchAgent) session.switchAgent = switchAgent
  return { sessions, session, calls }
}

/** A controllable event stream that, like OpenCode's, delivers every event to every subscriber. */
export function eventStream() {
  const subscribers = []
  return {
    emit: (event) => {
      for (const subscriber of subscribers) {
        if (subscriber.types && !subscriber.types.includes(event.type)) continue
        subscriber.queue.push(event)
        subscriber.wake?.()
      }
    },
    subscribe: ({ signal, types }) => {
      const subscriber = { queue: [], wake: null, types }
      subscribers.push(subscriber)
      return (async function* stream() {
        while (!signal.aborted) {
          while (subscriber.queue.length && !signal.aborted) yield subscriber.queue.shift()
          if (signal.aborted) return
          await new Promise((resolve) => (subscriber.wake = resolve))
        }
      })()
    },
  }
}

/** A Git runner with a fixed identity, so a test checkout commits without configuration. */
export function gitIn(cwd) {
  return (...args) =>
    execFileSync("git", ["-C", cwd, "-c", "user.email=t@t", "-c", "user.name=t", ...args], {
      encoding: "utf8",
    }).trim()
}

/** Poll until `predicate` holds; fail loudly instead of hanging on a handler that never ran. */
export async function waitFor(predicate, label, timeout = 3000) {
  const deadline = Date.now() + timeout
  while (!predicate()) {
    if (Date.now() > deadline) throw new Error(`${label} did not settle within ${timeout} ms`)
    await new Promise((resolve) => setTimeout(resolve, 5))
  }
}
