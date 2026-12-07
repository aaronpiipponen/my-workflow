// Run one headless Chromium and one isolated browser context per user tester session.
//
// The tester drives a visual page: every snapshot lists the interactive elements with a stable ref,
// the screenshot draws those refs over the page, and click and type act on a ref or on a point. A
// context is keyed by its tester session id, opens from the story's Playwright storage state, and
// keeps document navigation on the configured base URL's origin.

import { readFileSync } from "node:fs"
import path from "node:path"

const TESTER = "user-tester"
// The coordinator's /tester-close closes the same context directly, so the browser does not depend
// on how that session's round happens to end.
const closers = new Map()
const GRACE_MS = 500
const NETWORK_QUIET_MS = 300
const DOM_QUIET_MS = 150
const DOM_CAP_MS = 1000
const SETTLE_CAP_MS = 3500
const ELEMENT_LIMIT = 80
const ACTION_TIMEOUT_MS = 5000
const INTERACTIVE = [
  "a[href]",
  "button",
  'input:not([type="hidden"])',
  "textarea",
  "select",
  '[role="button"]',
  '[role="link"]',
  '[role="tab"]',
  '[role="combobox"]',
  '[role="searchbox"]',
  '[role="menuitem"]',
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(", ")

/** Refuse every session that is not a user tester. */
export function assertTester(agent) {
  if (agent !== TESTER) throw new Error("the browser tools are available only to a user-tester session")
}

/** Close one tester's context from another plugin; a session with no context is already closed. */
export async function closeTesterBrowser(sessionID) {
  const close = closers.get(sessionID)
  if (close) await close()
}

/** Parse the configured base URL and return it. Only HTTP and HTTPS addresses are accepted. */
export function baseURL(value) {
  let url
  try {
    url = new URL(value)
  } catch {
    throw new Error(`base_url is not a valid address: ${value}`)
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`base_url must be an HTTP or HTTPS address: ${value}`)
  }
  return url
}

/** Resolve one navigation target, refusing an origin other than the base URL's. */
export function allowedURL(input, base) {
  let url
  try {
    url = new URL(input, base.href)
  } catch {
    throw new Error(`not a valid address: ${input}`)
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`only HTTP and HTTPS addresses open: ${url.href}`)
  }
  if (url.origin !== base.origin) {
    throw new Error(`navigation is restricted to ${base.origin}, and ${url.origin} is another origin`)
  }
  return url.href
}

/**
 * Return the Playwright storage state from a story's context files.
 *
 * A story has at most one JSON context file, and it is a storage-state object with `cookies` and
 * `origins` arrays. A story with no context file returns undefined.
 */
export function storageState(files) {
  const json = files.filter((file) => path.extname(file).toLowerCase() === ".json")
  if (json.length > 1) {
    throw new Error(`the story has more than one JSON context file: ${json.join(", ")}`)
  }
  if (!json.length) return undefined
  const [file] = json
  let state
  try {
    state = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file} is not readable JSON: ${error.message}`)
  }
  if (!state || typeof state !== "object" || !Array.isArray(state.cookies) || !Array.isArray(state.origins)) {
    throw new Error(`${file} is not a Playwright storage-state file with cookies and origins arrays`)
  }
  return state
}

// A document request outside the base origin is refused before the page loads it.
async function blockNavigation(route, origin) {
  const request = route.request()
  if (!request.isNavigationRequest()) return route.continue()
  let target
  try {
    target = new URL(request.url())
  } catch {
    return route.abort("blockedbyclient")
  }
  if (target.origin !== origin) return route.abort("blockedbyclient")
  return route.continue()
}

/** Every interactive element with a stable ref and its viewport box. */
async function inspect(page) {
  return page.evaluate(
    ({ selector, limit }) => {
      document.querySelectorAll("[data-tester-ref]").forEach((node) => node.removeAttribute("data-tester-ref"))
      const visible = (element) => {
        const style = getComputedStyle(element)
        const rect = element.getBoundingClientRect()
        return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0
      }
      const nodes = [...document.querySelectorAll(selector)].filter(visible).slice(0, limit)
      const elements = nodes.map((element, index) => {
        const ref = `e${index + 1}`
        element.setAttribute("data-tester-ref", ref)
        const rect = element.getBoundingClientRect()
        const raw =
          element.getAttribute("aria-label") ||
          element.getAttribute("placeholder") ||
          element.innerText ||
          element.value ||
          element.getAttribute("name") ||
          element.getAttribute("title") ||
          ""
        return {
          ref,
          tag: element.tagName.toLowerCase(),
          type: element.getAttribute("type") || "",
          role: element.getAttribute("role") || "",
          label: String(raw).replace(/\s+/g, " ").trim().slice(0, 100),
          x: Math.round(rect.x),
          y: Math.round(rect.y),
          w: Math.round(rect.width),
          h: Math.round(rect.height),
          inView: rect.bottom > 0 && rect.top < innerHeight && rect.right > 0 && rect.left < innerWidth,
          disabled: Boolean(element.disabled) || element.getAttribute("aria-disabled") === "true",
        }
      })
      // The product may scroll an inner panel, not the document. Report the largest visible
      // scrollable container; the small incidental panel under the pointer is not the page.
      document.querySelectorAll("[data-tester-scroller]").forEach((node) => node.removeAttribute("data-tester-scroller"))
      const scrollables = [document.scrollingElement, ...document.querySelectorAll("*")].filter(
        (element, index) =>
          element &&
          (index === 0 || (element !== document.documentElement && element !== document.body)) &&
          element.scrollHeight > element.clientHeight + 1 &&
          visible(element),
      )
      scrollables.sort((left, right) => right.scrollHeight - left.scrollHeight)
      const scroller = scrollables[0] ?? document.scrollingElement
      if (scroller && scroller !== document.scrollingElement) scroller.setAttribute("data-tester-scroller", "main")
      return {
        url: location.href,
        title: document.title,
        scrollY: Math.round(scroller?.scrollTop ?? 0),
        scrollHeight: Math.round(scroller?.scrollHeight ?? document.documentElement.scrollHeight),
        scroller: scroller === document.scrollingElement ? "document" : scroller?.getAttribute("aria-label") || scroller?.id || scroller?.tagName?.toLowerCase() || "document",
        viewport: { width: innerWidth, height: innerHeight },
        elements,
      }
    },
    { selector: INTERACTIVE, limit: ELEMENT_LIMIT },
  )
}

/** Draw each visible ref over the page for the screenshot. */
async function annotate(page, elements) {
  await page.evaluate((items) => {
    document.getElementById("__tester_overlay")?.remove()
    const layer = document.createElement("div")
    layer.id = "__tester_overlay"
    layer.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483647"
    for (const item of items) {
      if (!item.inView) continue
      const box = document.createElement("div")
      box.style.cssText = `position:fixed;left:${item.x}px;top:${item.y}px;width:${item.w}px;height:${item.h}px;border:2px solid #ff2d95;box-sizing:border-box;`
      const tag = document.createElement("div")
      tag.textContent = item.ref
      tag.style.cssText = `position:fixed;left:${item.x}px;top:${Math.max(0, item.y - 17)}px;background:#ff2d95;color:#fff;font:bold 12px monospace;padding:1px 4px;`
      layer.append(box, tag)
    }
    document.body.append(layer)
  }, elements)
}

async function clearAnnotation(page) {
  await page.evaluate(() => document.getElementById("__tester_overlay")?.remove()).catch(() => {})
}

/** The snapshot as text the model reads. */
export function snapshotText(snapshot) {
  const lines = [
    `Page: ${snapshot.title || "(no title)"} — ${snapshot.url}`,
    `Scroll: ${snapshot.scrollY} of ${snapshot.scrollHeight} in ${snapshot.scroller ?? "document"}, viewport ${snapshot.viewport.width}x${snapshot.viewport.height}`,
    "Interactive elements (use a ref with tester_browser_click or tester_browser_type):",
  ]
  if (!snapshot.elements.length) {
    lines.push("- no interactive element is visible")
  }
  for (const element of snapshot.elements) {
    const kind = `${element.tag}${element.type ? `[${element.type}]` : ""}${element.role ? ` role=${element.role}` : ""}`
    const state = element.disabled ? ", disabled" : ""
    const place = element.inView ? "" : ", off-screen"
    lines.push(`- ${element.ref}: ${kind} "${element.label}" at (${element.x},${element.y}) ${element.w}x${element.h}${state}${place}`)
  }
  return lines.join("\n")
}

// Wait until the page has stopped changing before returning a snapshot from a page-changing
// action. The request tracker catches a fetch that starts after the action; the quiet window
// waits for it to finish and for the render that follows. Every wait is capped, so a page that
// never settles still returns.
async function settle(page, record) {
  const started = Date.now()
  await page.waitForTimeout(record.settleMs ?? GRACE_MS).catch(() => {})
  while (Date.now() - started < SETTLE_CAP_MS) {
    const { pending, last } = record.activity
    if (pending === 0 && Date.now() - last >= NETWORK_QUIET_MS) break
    await page.waitForTimeout(50).catch(() => {})
  }
  await page
    .evaluate(
      ({ quietMs, capMs }) =>
        new Promise((resolve) => {
          if (!document.body) {
            resolve()
            return
          }
          let quiet
          let cap
          const observer = new MutationObserver(() => {
            clearTimeout(quiet)
            quiet = setTimeout(done, quietMs)
          })
          const done = () => {
            clearTimeout(quiet)
            clearTimeout(cap)
            observer.disconnect()
            resolve()
          }
          quiet = setTimeout(done, quietMs)
          cap = setTimeout(done, capMs)
          observer.observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true })
        }),
      { quietMs: DOM_QUIET_MS, capMs: DOM_CAP_MS },
    )
    .catch(() => {})
}

function actionError(error) {
  return String(error?.message ?? error)
    .split("\n")[0]
    .replace(/^[\w.]+:\s*/, "")
}

/** One Chromium process and one context per user tester session. */
export class BrowserFleet {
  constructor({ launch, log = console }) {
    this.launchBrowser = launch
    this.log = log
    this.browser = null
    this.contexts = new Map()
  }

  /** Return the one Chromium process, starting it on the first call. */
  async ensureBrowser() {
    if (this.browser) return this.browser
    this.browser = await this.launchBrowser()
    if (typeof this.browser.on === "function") {
      this.browser.on("disconnected", () => {
        this.browser = null
        this.contexts.clear()
      })
    }
    return this.browser
  }

  /**
   * Return the session's context, creating it on the first call.
   *
   * The session carries the tester's agent, base URL and context files. A failed first navigation
   * closes the context instead of leaving it half-open.
   */
  async open({ sessionID, agent, baseURL: address, settleMs = GRACE_MS, contextFiles = [] }) {
    assertTester(agent)
    const existing = this.contexts.get(sessionID)
    if (existing) return existing
    const base = baseURL(address)
    const state = storageState(contextFiles)
    const browser = await this.ensureBrowser()
    const context = await browser.newContext(state ? { storageState: state } : {})
    await context.route("**/*", (route) => blockNavigation(route, base.origin))
    const page = await context.newPage()
    const activity = { pending: 0, last: Date.now() }
    const touch = () => {
      activity.last = Date.now()
    }
    page.on("request", () => {
      activity.pending += 1
      touch()
    })
    page.on("requestfinished", () => {
      activity.pending = Math.max(0, activity.pending - 1)
      touch()
    })
    page.on("requestfailed", () => {
      activity.pending = Math.max(0, activity.pending - 1)
      touch()
    })
    const record = { context, page, base, origin: base.origin, activity, settleMs }
    this.contexts.set(sessionID, record)
    closers.set(sessionID, () => this.close(sessionID))
    try {
      await page.goto(base.href, { waitUntil: "domcontentloaded" })
      await settle(page, record)
    } catch (error) {
      await this.close(sessionID)
      throw error
    }
    return record
  }

  /** Open one allowed address and return the page's snapshot. */
  async navigate(session, address) {
    const record = await this.open(session)
    await record.page.goto(allowedURL(address, record.base), { waitUntil: "domcontentloaded" })
    await settle(record.page, record)
    return inspect(record.page)
  }

  /** Go back one history entry and return the page's snapshot. */
  async back(session) {
    const record = await this.open(session)
    const response = await record.page.goBack({ waitUntil: "domcontentloaded" }).catch(() => null)
    await settle(record.page, record)
    return { snapshot: await inspect(record.page), moved: Boolean(response) }
  }

  /** Click a ref, or a viewport point, and return the page's snapshot and any failure reason. */
  async click(session, { ref, x, y }) {
    const record = await this.open(session)
    let error = null
    try {
      if (ref) {
        if (!/^e\d+$/.test(ref)) throw new Error(`"${ref}" is not an element ref; call tester_browser_text to see the current refs`)
        await record.page.locator(`[data-tester-ref="${ref}"]`).click({ timeout: ACTION_TIMEOUT_MS })
      } else if (Number.isFinite(x) && Number.isFinite(y)) {
        await record.page.mouse.click(x, y)
      } else {
        throw new Error("give an element ref, or both x and y")
      }
      await settle(record.page, record)
    } catch (failure) {
      error = actionError(failure)
    }
    return { snapshot: await inspect(record.page), error }
  }

  /** Type into a ref or a clicked point, optionally pressing Enter, and return the snapshot. */
  async type(session, { ref, x, y, text, submit = false }) {
    const record = await this.open(session)
    let error = null
    try {
      if (ref) {
        if (!/^e\d+$/.test(ref)) throw new Error(`"${ref}" is not an element ref; call tester_browser_text to see the current refs`)
        const target = record.page.locator(`[data-tester-ref="${ref}"]`)
        const editable = await target.evaluate((element) => element.isContentEditable).catch(() => false)
        if (editable) {
          await target.click({ timeout: ACTION_TIMEOUT_MS })
          await record.page.keyboard.type(text)
        } else {
          await target.fill(text, { timeout: ACTION_TIMEOUT_MS })
        }
      } else if (Number.isFinite(x) && Number.isFinite(y)) {
        await record.page.mouse.click(x, y)
        await record.page.keyboard.type(text)
      } else {
        throw new Error("give an element ref, or both x and y")
      }
      if (submit) await record.page.keyboard.press("Enter")
      await settle(record.page, record)
    } catch (failure) {
      error = actionError(failure)
    }
    return { snapshot: await inspect(record.page), error }
  }

  /** Press one key and return the page's snapshot. */
  async key(session, key) {
    const record = await this.open(session)
    let error = null
    try {
      await record.page.keyboard.press(key)
      await settle(record.page, record)
    } catch (failure) {
      error = actionError(failure)
    }
    return { snapshot: await inspect(record.page), error }
  }

  /** Scroll the page and return its snapshot. */
  async scroll(session, { direction, amount = 600 }) {
    const record = await this.open(session)
    const delta = direction === "up" ? -Math.abs(amount) : Math.abs(amount)
    // The first inspect marks the largest visible scrollable container; scroll that same one.
    await inspect(record.page)
    await record.page
      .evaluate((step) => {
        const target = document.querySelector('[data-tester-scroller="main"]') ?? document.scrollingElement
        target?.scrollBy(0, step)
      }, delta)
      .catch(() => {})
    await settle(record.page, record)
    return inspect(record.page)
  }

  /** Return the page's visible text with the interactive elements. */
  async text(session) {
    const record = await this.open(session)
    const snapshot = await inspect(record.page)
    const body = await record.page.innerText("body")
    return `${body || "(the page body has no text)"}\n\n${snapshotText(snapshot)}`
  }

  /** Return an annotated PNG screenshot and the element list. */
  async screenshot(session) {
    const record = await this.open(session)
    const snapshot = await inspect(record.page)
    await annotate(record.page, snapshot.elements)
    let image
    try {
      image = await record.page.screenshot({ type: "png" })
    } finally {
      await clearAnnotation(record.page)
    }
    return { image, url: record.page.url(), text: snapshotText(snapshot) }
  }

  /** Close one session's context. A missing context is already closed. */
  async close(sessionID) {
    closers.delete(sessionID)
    const record = this.contexts.get(sessionID)
    if (!record) return
    this.contexts.delete(sessionID)
    await record.context.close()
  }

  /** Close every context and the Chromium process, logging a cleanup failure. */
  async closeAll() {
    closers.clear()
    for (const sessionID of [...this.contexts.keys()]) {
      try {
        await this.close(sessionID)
      } catch (error) {
        this.log.error(`browser: closing the context of ${sessionID} failed: ${error.message}`)
      }
    }
    if (!this.browser) return
    const browser = this.browser
    this.browser = null
    try {
      await browser.close()
    } catch (error) {
      this.log.error(`browser: closing Chromium failed: ${error.message}`)
    }
  }
}
