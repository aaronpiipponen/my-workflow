// Verify the visual browser plugin's refs, origin guard, tester-only rule and cleanup.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { checker, eventStream, sessionCapture, toolCapture, waitFor } from "../../test-support/harness.mjs"
import { closeTesterBrowser } from "../../shared/browser-close.js"
import { createBrowserPlugin } from "../index.js"
import { storageState } from "../fleet.js"

const { check, report } = checker()

const ELEMENTS = [
  {
    ref: "e1",
    tag: "textarea",
    type: "",
    role: "",
    label: "Search by code, name or topic",
    x: 10,
    y: 20,
    w: 300,
    h: 40,
    inView: true,
    disabled: false,
  },
  {
    ref: "e2",
    tag: "button",
    type: "",
    role: "button",
    label: "Search",
    x: 320,
    y: 20,
    w: 80,
    h: 40,
    inView: true,
    disabled: false,
  },
]

function fakeBrowser() {
  const contexts = []
  const calls = { clicked: [], filled: [], typed: [], pressed: [], points: [], scrolls: [], timeouts: [], annotated: null, cleared: false, shots: 0 }
  let failClick = false
  const browser = {
    closed: false,
    contexts,
    on: () => {},
    newContext: async (options = {}) => {
      let current = "about:blank"
      const context = {
        options,
        closed: false,
        routes: [],
        page: null,
        route: async (pattern, handler) => context.routes.push({ pattern, handler }),
        newPage: async () => {
          const page = {
            url: () => current,
            title: async () => `Title of ${current}`,
            goto: async (url) => {
              current = url
              return { status: () => 200 }
            },
            goBack: async () => ({ status: () => 200 }),
            on: () => {},
            waitForLoadState: async () => {},
            waitForTimeout: async (ms) => calls.timeouts.push(ms),
            innerText: async () => "fixture body",
            screenshot: async () => {
              calls.shots++
              return Buffer.from("png")
            },
            evaluate: async (fn, arg) => {
              const source = String(fn)
              if (arg && typeof arg === "object" && "selector" in arg) {
                return {
                  url: current,
                  title: `Title of ${current}`,
                  scrollY: 0,
                  scrollHeight: 1200,
                  scroller: "results",
                  viewport: { width: 1280, height: 720 },
                  elements: ELEMENTS,
                }
              }
              if (Array.isArray(arg)) {
                calls.annotated = arg
                return undefined
              }
              if (source.includes("data-tester-scroller")) {
                calls.scrolls.push(arg)
                return undefined
              }
              if (source.includes("__tester_overlay")) {
                calls.cleared = true
                return undefined
              }
              return false
            },
            locator: (selector) => ({
              click: async () => {
                if (failClick) throw new Error("locator.click: Target closed")
                calls.clicked.push(selector)
              },
              fill: async (text) => {
                calls.filled.push({ selector, text })
              },
              evaluate: async () => false,
            }),
            mouse: {
              click: async (x, y) => calls.points.push({ x, y }),
              move: async (x, y) => calls.moved = { x, y },
              wheel: async (x, y) => calls.wheel.push({ x, y }),
            },
            viewportSize: () => ({ width: 1280, height: 720 }),
            keyboard: {
              type: async (text) => calls.typed.push(text),
              press: async (key) => calls.pressed.push(key),
            },
          }
          context.page = page
          return page
        },
        close: async () => {
          context.closed = true
        },
      }
      contexts.push(context)
      return context
    },
    close: async () => {
      browser.closed = true
    },
  }
  return { browser, calls, fail: (value) => (failClick = value) }
}

function workspace() {
  const root = mkdtempSync(path.join(tmpdir(), "browser-plugin-"))
  mkdirSync(path.join(root, "AGENT-INSTRUCTIONS", "LOCAL"), { recursive: true })
  writeFileSync(
    path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json"),
    JSON.stringify({ base_url: "http://127.0.0.1:8123", max_pairs: 2, min_free_gib: 1, locks: [] }),
  )
  return root
}

function setupContext(root, stream) {
  const captured = toolCapture()
  const store = sessionCapture({
    initial: [
      ["ses_a", "user-tester"],
      ["ses_b", "user-tester"],
      ["ses_c", "user-tester"],
      ["ses_build", "build"],
    ].map(([id, agent]) => ({ id, agent, location: { directory: root }, metadata: {}, time: {} })),
  })
  const ctx = {
    location: { directory: root },
    tool: { transform: captured.transform },
    session: store.session,
    event: { subscribe: stream.subscribe },
  }
  return { ctx, tools: captured.tools, sessions: store.sessions }
}

const call = async (tools, name, input, sessionID) => {
  try {
    return (await tools[name].execute(input, { sessionID, agent: "user-tester", messageID: "msg", id: "call" })).content
  } catch (error) {
    return { error }
  }
}

const root = workspace()
const fake = fakeBrowser()
const browser = fake.browser
const stream = eventStream()
const errors = []
let launches = 0
const plugin = createBrowserPlugin({
  launch: async () => {
    launches++
    return browser
  },
  log: { error: (...parts) => errors.push(parts.join(" ")) },
})
const { ctx, tools, sessions } = setupContext(root, stream)
const cleanup = await plugin.setup(ctx)

check(
  "registers the visual browser tools",
  [
    "tester_browser_navigate",
    "tester_browser_click",
    "tester_browser_type",
    "tester_browser_screenshot",
    "tester_browser_text",
    "tester_browser_key",
    "tester_browser_scroll",
    "tester_browser_back",
  ].every((name) => tools[name]),
)

const first = await call(tools, "tester_browser_navigate", { url: "/first" }, "ses_a")
const firstText = String(first)
check("opens a same-origin address", firstText.startsWith("Page: Title of http://127.0.0.1:8123/first"), firstText)
check("lists the interactive elements with refs", firstText.includes("e1: textarea") && firstText.includes("Search by code, name or topic") && firstText.includes("e2: button"), firstText)
check("reports the scrolled container, not only the document", firstText.includes("Scroll: 0 of 1200 in results"), firstText)
check("waits for the page to settle before returning a snapshot", fake.calls.timeouts.some((ms) => ms >= 500))

const text = await call(tools, "tester_browser_text", {}, "ses_a")
check("returns the page text and the element list", String(text).startsWith("fixture body") && String(text).includes("e1: textarea"), String(text))

const shot = await call(tools, "tester_browser_screenshot", {}, "ses_a")
check(
  "returns the annotated screenshot as a PNG file part",
  shot[1]?.type === "file" && shot[1].mime === "image/png" && shot[1].uri.startsWith("data:image/png;base64,"),
  JSON.stringify(shot),
)
check("draws the element refs over the page", fake.calls.annotated?.length === 2 && fake.calls.cleared)

const clicked = await call(tools, "tester_browser_click", { ref: "e1" }, "ses_a")
check("clicks an element by its ref", fake.calls.clicked.at(-1) === '[data-tester-ref="e1"]' && String(clicked).includes("e1: textarea"))
await call(tools, "tester_browser_click", { x: 40, y: 50 }, "ses_a")
check("clicks a point too", fake.calls.points.at(-1)?.x === 40 && fake.calls.points.at(-1)?.y === 50)

fake.fail(true)
const missed = await call(tools, "tester_browser_click", { ref: "e2" }, "ses_a")
fake.fail(false)
check("a click that does not land returns the reason and the current list", String(missed).includes("did not land") && String(missed).includes("e2: button"), String(missed))

await call(tools, "tester_browser_type", { ref: "e1", text: "data structures" }, "ses_a")
check("types into an element by its ref", fake.calls.filled.at(-1)?.selector === '[data-tester-ref="e1"]' && fake.calls.filled.at(-1)?.text === "data structures")
await call(tools, "tester_browser_type", { ref: "e1", text: "x", submit: true }, "ses_a")
check("presses Enter after typing", fake.calls.pressed.at(-1) === "Enter")
await call(tools, "tester_browser_type", { x: 5, y: 6, text: "point text" }, "ses_a")
check("types into a point", fake.calls.points.at(-1)?.x === 5 && fake.calls.typed.at(-1) === "point text")

await call(tools, "tester_browser_key", { key: "Tab" }, "ses_a")
check("presses one key", fake.calls.pressed.at(-1) === "Tab")
const scrollTimeouts = fake.calls.timeouts.length
await call(tools, "tester_browser_scroll", { direction: "down", amount: 300 }, "ses_a")
check("scrolls the largest visible scroll container", fake.calls.scrolls.at(-1) === 300)
check("scroll waits for the settled page", fake.calls.timeouts.slice(scrollTimeouts).some((ms) => ms >= 500))
const back = await call(tools, "tester_browser_back", {}, "ses_a")
check("goes back", String(back).startsWith("Went back."), String(back))

const refused = await call(tools, "tester_browser_navigate", { url: "http://other.example/" }, "ses_a")
check("refuses another origin", /restricted to http:\/\/127\.0\.0\.1:8123/.test(refused.error?.message ?? ""))
const refusedBuild = await call(tools, "tester_browser_text", {}, "ses_build")
check("refuses an agent that is not the user tester", /only to a user-tester session/.test(refusedBuild.error?.message ?? ""))
check("creates no context for a refused session", browser.contexts.length === 1)

await call(tools, "tester_browser_text", {}, "ses_b")
check("keys one context per session", browser.contexts.length === 2)
await call(tools, "tester_browser_text", {}, "ses_a")
check("reuses an existing session context", browser.contexts.length === 2)
check("starts one Chromium process", launches === 1)

const route = browser.contexts[0].routes[0]
let aborted = null
let continued = null
await route.handler({
  request: () => ({ isNavigationRequest: () => true, url: () => "http://other.example/" }),
  abort: async (reason) => (aborted = reason),
  continue: async () => (continued = "other"),
})
await route.handler({
  request: () => ({ isNavigationRequest: () => true, url: () => "http://127.0.0.1:8123/page" }),
  abort: async (reason) => (aborted = reason),
  continue: async () => (continued = "same"),
})
check("blocks a cross-origin document navigation", aborted === "blockedbyclient")
check("allows a same-origin document navigation", continued === "same")

const stateFile = path.join(root, "state.json")
writeFileSync(stateFile, JSON.stringify({ cookies: [], origins: [] }))
const stateState = storageState([stateFile])
check("reads a Playwright storage state", stateState.cookies.length === 0 && stateState.origins.length === 0)
sessions.get("ses_c").metadata.userTestContext = [stateFile]
await call(tools, "tester_browser_text", {}, "ses_c")
check("opens a context from the story's storage state", browser.contexts[2]?.options.storageState?.origins?.length === 0)
const duplicate = path.join(root, "second.json")
writeFileSync(duplicate, JSON.stringify({ cookies: [], origins: [] }))
let duplicateError = null
try {
  storageState([stateFile, duplicate])
} catch (error) {
  duplicateError = error
}
check("refuses more than one JSON context file", /more than one JSON context file/.test(duplicateError?.message ?? ""))

// The close tool closes the context itself, independent of how the round ends.
await closeTesterBrowser("ses_a")
check("closeTesterBrowser closes the browser directly", browser.contexts[0].closed)

// A succeeded round closes the context; a failed round keeps it for continue; an interrupted
// round closes it.
stream.emit({ type: "session.execution.succeeded", data: { sessionID: "ses_c" } })
await waitFor(() => browser.contexts[2].closed, "the succeeded tester's context")
check("closes the context of a succeeded tester", browser.contexts[2].closed)
stream.emit({ type: "session.execution.failed", data: { sessionID: "ses_b" } })
await new Promise((resolve) => setTimeout(resolve, 20))
check("keeps the context of a failed tester for continue", !browser.contexts[1].closed)
stream.emit({ type: "session.execution.interrupted", data: { sessionID: "ses_b" } })
await waitFor(() => browser.contexts[1].closed, "the interrupted tester's context")
check("closes the context of an interrupted tester", browser.contexts[1].closed)

await cleanup()
check("closes Chromium on plugin unload", browser.closed)
check("closes every remaining context on plugin unload", browser.contexts.every((context) => context.closed))
check("logs no cleanup failure", errors.length === 0, errors.join("\n"))

rmSync(root, { recursive: true, force: true })
report()
