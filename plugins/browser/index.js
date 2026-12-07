// Register the visual browser tools for detached user tester sessions.
//
// One headless Chromium serves each user-test run, and each tester session gets a context keyed by
// its session id inside that run. A snapshot lists the interactive elements with a stable ref and
// the screenshot draws those refs over the page, so the tester acts on what it sees instead of
// guessing CSS selectors. Navigation stays on the origin of base_url in LOCAL/user-test.json. The
// coordinator closes a tester's context when its round becomes done, and closes the run's Chromium
// when the run finishes, is cancelled or fails; a paused tester keeps its browser.

import { rootOf } from "../shared/location.js"
import { readUserTestConfig } from "../shared/settings.js"
import { BrowserFleet, snapshotText } from "./fleet.js"

// The plugin's own loader keeps Playwright out of the module graph, so a machine without the
// dependency loads every other plugin and reports the missing browser on the first browser call.
async function launchChromium() {
  const { chromium } = await import("playwright")
  return chromium.launch({ headless: true })
}

function actionText(result, what) {
  const snapshot = snapshotText(result.snapshot)
  return result.error ? `${what} did not land: ${result.error}\n\n${snapshot}` : `${what}\n\n${snapshot}`
}

/**
 * Build the browser plugin with a selectable Chromium launcher.
 *
 * The launcher returns a Playwright browser. It is injectable so the plugin test can exercise the
 * tools without a browser installation.
 */
export function createBrowserPlugin({ launch = launchChromium, log = console } = {}) {
  return {
    id: "browser",

    async setup(ctx) {
      // The terminal UI loads the same entry without session or tool services.
      if (typeof ctx?.tool?.transform !== "function" || typeof ctx?.session?.get !== "function") {
        return
      }

      const fleet = new BrowserFleet({ launch, log })
      const testerSession = async (sessionID) => {
        const session = await ctx.session.get({ sessionID })
        const directory = session?.location?.directory
        const root = directory && rootOf(directory)
        if (!root) throw new Error("the browser tools run only in a workspace")
        const run = session.metadata?.userTestRun
        if (typeof run !== "string" || !run) throw new Error("the browser tools need the user test run of this tester session")
        const config = readUserTestConfig(root)
        const contextFiles = Array.isArray(session.metadata?.userTestContext) ? session.metadata.userTestContext : []
        return {
          sessionID,
          run,
          agent: session.agent,
          baseURL: config.base_url,
          settleMs: config.settle_ms,
          contextFiles,
        }
      }
      const tool = (name, description, properties, execute, required = Object.keys(properties)) => ({
        name,
        description,
        input: { type: "object", properties, required, additionalProperties: false },
        options: { codemode: false },
        execute: async (input, context) => ({ content: await execute(input, context.sessionID) }),
      })

      await ctx.tool.transform((editor) => {
        editor.add(
          tool(
            "tester_browser_navigate",
            "Open an address in this tester's visual browser. The address must stay on the configured site. Returns the page title, address and the interactive elements with their refs.",
            { url: { type: "string", description: "An absolute address or a path on the configured site." } },
            async ({ url }, sessionID) => {
              const snapshot = await fleet.navigate(await testerSession(sessionID), url)
              return snapshotText(snapshot)
            },
          ),
        )
        editor.add(
          tool(
            "tester_browser_screenshot",
            "Take an annotated PNG screenshot of this tester's page. Each interactive element is boxed and labelled with its ref. Returns the image and the element list.",
            {},
            async (_input, sessionID) => {
              const shot = await fleet.screenshot(await testerSession(sessionID))
              return [
                { type: "text", text: `Screenshot of ${shot.url}.\n\n${shot.text}` },
                {
                  type: "file",
                  uri: `data:image/png;base64,${shot.image.toString("base64")}`,
                  mime: "image/png",
                  name: "screenshot.png",
                },
              ]
            },
          ),
        )
        editor.add(
          tool(
            "tester_browser_text",
            "Return the page's visible text and the interactive elements with their refs. Call this or take a screenshot before clicking or typing, then use a ref.",
            {},
            async (_input, sessionID) => fleet.text(await testerSession(sessionID)),
          ),
        )
        editor.add(
          tool(
            "tester_browser_click",
            "Click one element by its ref from the latest snapshot, or by a point. Returns the new page state and element list; a click that does not land returns the reason and the current list instead of a tool error.",
            {
              ref: { type: "string", description: "Element ref from the latest snapshot, for example e3." },
              x: { type: "number", description: "Viewport x for a point click, with y." },
              y: { type: "number", description: "Viewport y for a point click, with x." },
            },
            async (input, sessionID) => actionText(await fleet.click(await testerSession(sessionID), input), `Clicked ${input.ref ?? `(${input.x}, ${input.y})`}.`),
            [],
          ),
        )
        editor.add(
          tool(
            "tester_browser_type",
            "Type into one element by its ref from the latest snapshot, or into a point. Set submit to press Enter afterwards. Returns the new page state and element list; a failed target returns the reason and the current list instead of a tool error.",
            {
              ref: { type: "string", description: "Element ref from the latest snapshot, for example e3." },
              x: { type: "number", description: "Viewport x for a point, with y." },
              y: { type: "number", description: "Viewport y for a point, with x." },
              text: { type: "string", description: "The text to type." },
              submit: { type: "boolean", description: "Whether to press Enter after typing." },
            },
            async (input, sessionID) =>
              actionText(await fleet.type(await testerSession(sessionID), input), `Typed into ${input.ref ?? `(${input.x}, ${input.y})`}${input.submit ? " and pressed Enter" : ""}.`),
            ["text"],
          ),
        )
        editor.add(
          tool(
            "tester_browser_upload",
            "Put one of the story's context files into a file input on the page, by the ref of the input or of the control that opens the file picker. Returns the new page state and element list; an unknown file or a failed target returns the reason and the current list instead of a tool error.",
            {
              ref: { type: "string", description: "The ref of the file input, or of the control that opens the file picker, from the latest snapshot, for example e3." },
              file: { type: "string", description: "The file name of one of the story's context files." },
            },
            async (input, sessionID) => actionText(await fleet.upload(await testerSession(sessionID), input), `Uploaded ${input.file} to ${input.ref}.`),
          ),
        )
        editor.add(
          tool(
            "tester_browser_key",
            "Press one key, such as Enter, Tab, Escape or ArrowDown. Returns the new page state and element list.",
            { key: { type: "string", description: "A Playwright key name." } },
            async ({ key }, sessionID) => actionText(await fleet.key(await testerSession(sessionID), key), `Pressed ${key}.`),
          ),
        )
        editor.add(
          tool(
            "tester_browser_scroll",
            "Scroll the page up or down and return its state and element list.",
            {
              direction: { type: "string", enum: ["up", "down"], description: "The scroll direction." },
              amount: { type: "number", description: "Pixels to scroll; defaults to 600." },
            },
            async ({ direction, amount }, sessionID) => actionText(await fleet.scroll(await testerSession(sessionID), { direction, amount }), `Scrolled ${direction}.`),
            ["direction"],
          ),
        )
        editor.add(
          tool(
            "tester_browser_back",
            "Go back one history entry and return the page state and element list.",
            {},
            async (_input, sessionID) => {
              const result = await fleet.back(await testerSession(sessionID))
              const what = result.error ? `Going back did not land: ${result.error}` : result.moved ? "Went back." : "There is no earlier page."
              return `${what}\n\n${snapshotText(result.snapshot)}`
            },
          ),
        )
      })

      return async () => {
        await fleet.closeAll()
      }
    },
  }
}

export default createBrowserPlugin()
