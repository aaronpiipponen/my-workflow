// Verify the visual browser plugin's refs, origin guard, run isolation and coordinator-owned close.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { checker, eventStream, mockContext } from "../../test-support/harness.mjs"
import { closeTesterBrowser } from "../../shared/browser-close.js"
import { createBrowserPlugin } from "../index.js"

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
  const calls = { clicked: [], filled: [], typed: [], pressed: [], points: [], scrolls: [], uploads: [], timeouts: [], domQuiet: [], annotated: null, cleared: false, shots: 0 }
  let failClick = false
  let backMode = "ok"
  let realWaits = false
  const browser = {
    closed: false,
    contexts,
    on: () => {},
    newContext: async () => {
      let current = "about:blank"
      const handlers = {}
      const context = {
        closed: false,
        routes: [],
        handlers,
        page: null,
        route: async (pattern, handler) => context.routes.push({ pattern, handler }),
        newPage: async () => {
          const page = {
            url: () => current,
            goto: async (url) => {
              current = url
              return { status: () => 200 }
            },
            goBack: async () => {
              if (backMode === "throw") throw new Error("page.goBack: navigation failed")
              if (backMode === "none") return null
              return { status: () => 200 }
            },
            on: (name, handler) => {
              ;(handlers[name] ??= []).push(handler)
            },
            waitForTimeout: async (ms) => {
              calls.timeouts.push(ms)
              if (realWaits) await new Promise((resolve) => setTimeout(resolve, ms))
            },
            innerText: async () => "fixture body",
            screenshot: async () => {
              calls.shots++
              return Buffer.from("png")
            },
            evaluate: async (fn, arg) => {
              const source = String(fn)
              if (Array.isArray(arg)) {
                calls.annotated = arg
                return undefined
              }
              if (arg && typeof arg === "object" && "quietMs" in arg) {
                calls.domQuiet.push(arg)
                if (!realWaits) return undefined
                // A mutation lands early in the quiet window, so the snapshot waits the window from it.
                await new Promise((resolve) => setTimeout(resolve, arg.quietMs + 60))
                return undefined
              }
              if (source.includes("scrollBy")) {
                calls.scrolls.push(arg)
                return undefined
              }
              if (arg && typeof arg === "object" && "selector" in arg) {
                return {
                  url: current,
                  title: `Title of ${current}`,
                  scrollY: arg.place.scrollY,
                  scrollHeight: arg.place.scrollHeight,
                  scroller: arg.place.scroller,
                  viewport: { width: 1280, height: 720 },
                  elements: ELEMENTS,
                  more: 0,
                }
              }
              if (source.includes("data-tester-scroller")) return { scrollY: 0, scrollHeight: 1200, scroller: "results" }
              if (source.includes("__tester_overlay")) {
                calls.cleared = true
                return undefined
              }
              // The visible-text walk reads only painted text; the fixture body is its answer.
              if (source.includes("checkVisibility")) return "fixture body"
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
              setInputFiles: async (file) => {
                calls.uploads.push({ selector, file })
              },
              // `e1` is a file input; any other ref is a button that opens the file picker.
              evaluate: async (fn) => String(fn).includes('"file"') && selector === '[data-tester-ref="e1"]',
            }),
            waitForEvent: async (name) => {
              if (name !== "filechooser") throw new Error(`unexpected wait for ${name}`)
              return { setFiles: async (file) => calls.uploads.push({ selector: "file chooser", file }) }
            },
            mouse: {
              click: async (x, y) => calls.points.push({ x, y }),
            },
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
  return {
    browser,
    calls,
    fail: (value) => (failClick = value),
    back: (value) => (backMode = value),
    realWaits: (value) => (realWaits = value),
  }
}

function workspace() {
  const root = mkdtempSync(path.join(tmpdir(), "browser-plugin-"))
  mkdirSync(path.join(root, "AGENT-INSTRUCTIONS", "LOCAL"), { recursive: true })
  writeFileSync(
    path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json"),
    JSON.stringify({ base_url: "http://127.0.0.1:8123", max_pairs: 2, min_free_gib: 1, settle_ms: 700, locks: [] }),
  )
  return root
}

function setupContext(root, stream) {
  const mock = mockContext({
    directory: root,
    event: stream,
    session: {
      initial: [
        ["ses_a", "user-tester", "ut-a"],
        ["ses_b", "user-tester", "ut-a"],
        ["ses_c", "user-tester", "ut-a"],
        ["ses_d", "user-tester", "ut-b"],
        ["ses_e", "user-tester", "ut-b"],
        ["ses_build", "build", "ut-a"],
        ["ses_norun", "user-tester", null],
      ].map(([id, agent, run]) => ({
        id,
        agent,
        location: { directory: root },
        metadata: run ? { userTestRun: run } : {},
        time: {},
      })),
    },
  })
  return { ctx: mock.ctx, tools: mock.tools.tools, sessions: mock.sessions.sessions }
}

const call = async (tools, name, input, sessionID) => {
  try {
    return (await tools[name].execute(input, { sessionID, agent: "user-tester", messageID: "msg", id: "call" })).content
  } catch (error) {
    return { error }
  }
}

const root = workspace()
const storyFile = path.join(root, "story", "cv.pdf")
mkdirSync(path.dirname(storyFile), { recursive: true })
writeFileSync(storyFile, "%PDF-1.4\n")

const launched = []
const stream = eventStream()
const errors = []
const plugin = createBrowserPlugin({
  launch: async () => {
    const fake = fakeBrowser()
    launched.push(fake)
    return fake.browser
  },
  log: { error: (...parts) => errors.push(parts.join(" ")) },
})
const { ctx, tools, sessions } = setupContext(root, stream)
sessions.get("ses_c").metadata.userTestContext = [storyFile]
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
    "tester_browser_upload",
  ].every((name) => tools[name]),
)

const firstPage = await call(tools, "tester_browser_navigate", { url: "/first" }, "ses_a")
const first = launched[0]
const firstText = String(firstPage)
check("opens a same-origin address", firstText.startsWith("Page: Title of http://127.0.0.1:8123/first"), firstText)
check("lists the interactive elements with refs", firstText.includes("e1: textarea") && firstText.includes("Search by code, name or topic") && firstText.includes("e2: button"), firstText)
check("reports the scrolled container, not only the document", firstText.includes("Scroll: 0 of 1200 in results"), firstText)
check("waits for the page to settle with the configured grace", first.calls.timeouts.includes(700))

const text = await call(tools, "tester_browser_text", {}, "ses_a")
check("returns the page text and the element list", String(text).startsWith("fixture body") && String(text).includes("e1: textarea"), String(text))

const shot = await call(tools, "tester_browser_screenshot", {}, "ses_a")
check(
  "returns the annotated screenshot as a PNG file part",
  shot[1]?.type === "file" && shot[1].mime === "image/png" && shot[1].uri.startsWith("data:image/png;base64,"),
  JSON.stringify(shot),
)
check("draws the element refs over the page", first.calls.annotated?.length === 2 && first.calls.cleared)

const clicked = await call(tools, "tester_browser_click", { ref: "e1" }, "ses_a")
check("clicks an element by its ref", first.calls.clicked.at(-1) === '[data-tester-ref="e1"]' && String(clicked).includes("e1: textarea"))
await call(tools, "tester_browser_click", { x: 40, y: 50 }, "ses_a")
check("clicks a point too", first.calls.points.at(-1)?.x === 40 && first.calls.points.at(-1)?.y === 50)

first.fail(true)
const missed = await call(tools, "tester_browser_click", { ref: "e2" }, "ses_a")
first.fail(false)
check("a click that does not land returns the reason and the current list", String(missed).includes("did not land") && String(missed).includes("e2: button"), String(missed))

await call(tools, "tester_browser_type", { ref: "e1", text: "data structures" }, "ses_a")
check("types into an element by its ref", first.calls.filled.at(-1)?.selector === '[data-tester-ref="e1"]' && first.calls.filled.at(-1)?.text === "data structures")
await call(tools, "tester_browser_type", { ref: "e1", text: "x", submit: true }, "ses_a")
check("presses Enter after typing", first.calls.pressed.at(-1) === "Enter")
await call(tools, "tester_browser_type", { x: 5, y: 6, text: "point text" }, "ses_a")
check("types into a point", first.calls.points.at(-1)?.x === 5 && first.calls.typed.at(-1) === "point text")

await call(tools, "tester_browser_key", { key: "Tab" }, "ses_a")
check("presses one key", first.calls.pressed.at(-1) === "Tab")
const scrollTimeouts = first.calls.timeouts.length
await call(tools, "tester_browser_scroll", { direction: "down", amount: 300 }, "ses_a")
check("scrolls the largest visible scroll container", first.calls.scrolls.at(-1) === 300)
check("scroll waits for the settled page", first.calls.timeouts.slice(scrollTimeouts).includes(700))
const back = await call(tools, "tester_browser_back", {}, "ses_a")
first.back("none")
const noHistory = await call(tools, "tester_browser_back", {}, "ses_a")
first.back("throw")
const failedBack = await call(tools, "tester_browser_back", {}, "ses_a")
first.back("ok")
check(
  "goes back, and reports missing history and a failed navigation as their own results",
  String(back).startsWith("Went back.") &&
    String(noHistory).startsWith("There is no earlier page.") &&
    String(failedBack).includes("Going back did not land: navigation failed") &&
    !String(failedBack).includes("There is no earlier page."),
  JSON.stringify({ noHistory, failedBack }),
)

const refused = await call(tools, "tester_browser_navigate", { url: "http://other.example/" }, "ses_a")
check("refuses another origin", /restricted to http:\/\/127\.0\.0\.1:8123/.test(refused.error?.message ?? ""))
const refusedBuild = await call(tools, "tester_browser_text", {}, "ses_build")
const refusedRun = await call(tools, "tester_browser_text", {}, "ses_norun")
check(
  "refuses a session without the user test run and an agent that is not the user tester",
  /only to a user-tester session/.test(refusedBuild.error?.message ?? "") &&
    /need the user test run/.test(refusedRun.error?.message ?? ""),
)
check("creates no context for a refused session", first.browser.contexts.length === 1)

await call(tools, "tester_browser_text", {}, "ses_b")
check("keys one context per session", first.browser.contexts.length === 2)
await call(tools, "tester_browser_text", {}, "ses_a")
check("reuses an existing session context", first.browser.contexts.length === 2)
check("reuses one Chromium for a run's testers", launched.length === 1)

const parallel = await Promise.all([
  call(tools, "tester_browser_text", {}, "ses_d"),
  call(tools, "tester_browser_text", {}, "ses_d"),
  call(tools, "tester_browser_text", {}, "ses_e"),
])
const second = launched[1]
check(
  "two runs get their own Chromium and parallel first calls launch one per run and one context per tester",
  launched.length === 2 &&
    first.browser !== second?.browser &&
    second?.browser.contexts.length === 2 &&
    parallel.every((answer) => String(answer).includes("e1: textarea")),
  `${launched.length} launched, ${second?.browser.contexts.length} contexts`,
)

const route = first.browser.contexts[0].routes[0]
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

const uploaded = await call(tools, "tester_browser_upload", { ref: "e1", file: "cv.pdf" }, "ses_c")
const uploadCall = first.calls.uploads.at(-1)
const outsideStory = await call(tools, "tester_browser_upload", { ref: "e1", file: "notes.txt" }, "ses_c")
const clicksBeforeChooser = first.calls.clicked.length
const chosen = await call(tools, "tester_browser_upload", { ref: "e2", file: "cv.pdf" }, "ses_c")
const chooserCall = first.calls.uploads.at(-1)
check(
  "upload sets a story context file on the file input or through the file picker and refuses a file outside the story",
  uploadCall?.selector === '[data-tester-ref="e1"]' &&
    uploadCall?.file === storyFile &&
    String(uploaded).includes("Uploaded cv.pdf to e1.") &&
    String(uploaded).includes("e1: textarea") &&
    !String(uploaded).includes("did not land") &&
    String(outsideStory).includes("not one of the story's context files") &&
    String(outsideStory).includes("cv.pdf") &&
    String(outsideStory).includes("e1: textarea") &&
    chooserCall?.selector === "file chooser" &&
    chooserCall?.file === storyFile &&
    first.calls.clicked.slice(clicksBeforeChooser).join() === '[data-tester-ref="e2"]' &&
    !String(chosen).includes("did not land") &&
    first.calls.uploads.length === 2,
  JSON.stringify({ uploaded, outsideStory, chosen }),
)

// A request is still pending when the grace ends, and a DOM mutation keeps the quiet window open.
// Skipping either wait returns the snapshot before this check's floor.
const settledContext = first.browser.contexts[1]
let requestFinished = false
for (const handler of settledContext.handlers.request) handler()
setTimeout(() => {
  requestFinished = true
  for (const handler of settledContext.handlers.requestfinished) handler()
}, 800)
const domQuiets = first.calls.domQuiet.length
first.realWaits(true)
const startedAt = Date.now()
const delayed = await call(tools, "tester_browser_click", { ref: "e2" }, "ses_b")
const elapsed = Date.now() - startedAt
first.realWaits(false)
// The grace (700 ms) plus the network quiet window and the DOM quiet window take at least 1250 ms.
// Skipping the network wait leaves the grace and the DOM wait (about 910 ms); skipping the DOM
// wait leaves the grace and the network wait (about 1100 ms).
check(
  "a pending request and a DOM change delay the returned snapshot",
  requestFinished && first.calls.domQuiet.length === domQuiets + 1 && elapsed >= 1250 && String(delayed).includes("e2: button"),
  `${elapsed} ms`,
)

// The coordinator closes a tester's context directly, independent of how the round ends.
await closeTesterBrowser("ses_a")
check("closeTesterBrowser closes the browser directly", first.browser.contexts[0].closed)

// The plugin subscribes to no round event: the coordinator owns every close.
stream.emit({ type: "session.execution.succeeded", data: { sessionID: "ses_c" } })
stream.emit({ type: "session.execution.interrupted", data: { sessionID: "ses_b" } })
await new Promise((resolve) => setTimeout(resolve, 20))
check("leaves every context to the coordinator when a round event arrives", !first.browser.contexts[1].closed && !first.browser.contexts[2].closed)

await cleanup()
check("closes Chromium on plugin unload", launched.length === 2 && launched.every((fake) => fake.browser.closed))
check("closes every remaining context on plugin unload", launched.every((fake) => fake.browser.contexts.every((context) => context.closed)))
check("logs no cleanup failure", errors.length === 0, errors.join("\n"))

// This configuration omits the base URL and lists one CLI command. tester_cli runs the listed command
// and refuses an unlisted one, and the browser tool refuses without a base URL.
writeFileSync(
  path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json"),
  JSON.stringify({ max_pairs: 2, min_free_gib: 1, settle_ms: 700, locks: [], cli: ["printf cli-ok"], cli_timeout_ms: 5000 }),
)
const cliOk = await call(tools, "tester_cli", { command: "printf cli-ok" }, "ses_a")
const cliRefused = await call(tools, "tester_cli", { command: "printf nope" }, "ses_a")
const noBaseURL = await call(tools, "tester_browser_text", {}, "ses_a")
check(
  "runs a listed CLI command, refuses an unlisted one, and refuses the browser without a base URL",
  String(cliOk).startsWith("Exit code: 0") &&
    String(cliOk).includes("cli-ok") &&
    /not one of the commands/.test(cliRefused.error?.message ?? "") &&
    /has no base_url in AGENT-INSTRUCTIONS\/LOCAL\/user-test\.json/.test(noBaseURL.error?.message ?? ""),
  JSON.stringify({ cliOk, refused: cliRefused.error?.message, browser: noBaseURL.error?.message }),
)

writeFileSync(
  path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json"),
  JSON.stringify({
    max_pairs: 2,
    min_free_gib: 1,
    settle_ms: 700,
    locks: [],
    cli: ["printf to-stdout; printf to-stderr >&2; exit 3", "head -c 1048577 /dev/zero"],
    cli_timeout_ms: 5000,
  }),
)
const cliFailed = await call(tools, "tester_cli", { command: "printf to-stdout; printf to-stderr >&2; exit 3" }, "ses_a")
check(
  "returns a listed command that exits non-zero as its exit code and output",
  String(cliFailed).startsWith("Exit code: 3") && String(cliFailed).includes("to-stdout") && String(cliFailed).includes("to-stderr") && !cliFailed.error,
  JSON.stringify(cliFailed),
)
const cliOversized = await call(tools, "tester_cli", { command: "head -c 1048577 /dev/zero" }, "ses_a")
check(
  "reports output over the 1 MiB buffer as the oversized-output result",
  String(cliOversized).startsWith("The command output exceeded the 1 MiB buffer:") && !cliOversized.error,
  String(cliOversized).slice(0, 200),
)

writeFileSync(
  path.join(root, "AGENT-INSTRUCTIONS", "LOCAL", "user-test.json"),
  JSON.stringify({ max_pairs: 2, min_free_gib: 1, settle_ms: 700, locks: [], cli: ["sleep 2"], cli_timeout_ms: 100 }),
)
const cliTimedOut = await call(tools, "tester_cli", { command: "sleep 2" }, "ses_a")
check(
  "reports a command past the configured timeout as the timeout result",
  String(cliTimedOut).startsWith("The command timed out after 100 milliseconds.") && !cliTimedOut.error,
  String(cliTimedOut),
)

rmSync(root, { recursive: true, force: true })
report()
