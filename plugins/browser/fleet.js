// Run one headless Chromium per user-test run and one isolated browser context per tester session.
//
// The tester drives a visual page: every snapshot lists the interactive elements with a stable ref,
// the screenshot draws those refs over the page, and click and type act on a ref or on a point. Only
// elements the page actually paints count, so a control a closed panel hides is neither listed nor
// drawn. A context is keyed by its tester session id inside its run, opens empty, and keeps document
// navigation on the configured base URL's origin. A run's Chromium closes when the run ends.

import path from "node:path"

import {
  registerBrowserCloser,
  registerRunCloser,
  unregisterBrowserCloser,
  unregisterRunCloser,
} from "../shared/browser-close.js"

const TESTER = "user-tester"
const NETWORK_QUIET_MS = 300
const DOM_QUIET_MS = 150
const DOM_CAP_MS = 1000
const NETWORK_CAP_MS = 3500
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

// Mark the page's largest visible scrollable container and describe its position. The product may
// scroll an inner panel, not the document, so the tester's scroll action moves the reported one.
function markScroller() {
  const visible = (element) => {
    const style = getComputedStyle(element)
    const rect = element.getBoundingClientRect()
    return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0
  }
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
    scrollY: Math.round(scroller?.scrollTop ?? 0),
    scrollHeight: Math.round(scroller?.scrollHeight ?? document.documentElement.scrollHeight),
    scroller:
      scroller === document.scrollingElement
        ? "document"
        : scroller?.getAttribute("aria-label") || scroller?.id || scroller?.tagName?.toLowerCase() || "document",
  }
}

/** Every interactive element with a stable ref and its viewport box. */
async function inspect(page) {
  const place = await page.evaluate(markScroller)
  return page.evaluate(
    ({ selector, limit, place }) => {
      document.querySelectorAll("[data-tester-ref]").forEach((node) => node.removeAttribute("data-tester-ref"))
      // A control a closed disclosure hides still has a layout box, so a nonzero rect is not
      // enough: the element must be painted (opacity and visibility included) and not clipped
      // away by a scrolling or overflow-hidden ancestor.
      const visible = (element) => {
        const style = getComputedStyle(element)
        const rect = element.getBoundingClientRect()
        if (style.display === "none" || style.visibility === "hidden" || rect.width <= 0 || rect.height <= 0) return false
        if (typeof element.checkVisibility === "function" && !element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false
        let left = rect.left
        let top = rect.top
        let right = rect.right
        let bottom = rect.bottom
        for (let parent = element.parentElement; parent; parent = parent.parentElement) {
          const parentStyle = getComputedStyle(parent)
          const clipsX = parentStyle.overflowX !== "visible"
          const clipsY = parentStyle.overflowY !== "visible"
          if (!clipsX && !clipsY) continue
          const box = parent.getBoundingClientRect()
          if (clipsX) {
            left = Math.max(left, box.left)
            right = Math.min(right, box.right)
          }
          if (clipsY) {
            top = Math.max(top, box.top)
            bottom = Math.min(bottom, box.bottom)
          }
          if (right - left <= 0 || bottom - top <= 0) return false
        }
        return true
      }
      const matched = [...document.querySelectorAll(selector)].filter(visible)
      const nodes = matched.slice(0, limit)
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
      return {
        url: location.href,
        title: document.title,
        scrollY: place.scrollY,
        scrollHeight: place.scrollHeight,
        scroller: place.scroller,
        viewport: { width: innerWidth, height: innerHeight },
        elements,
        more: matched.length - nodes.length,
      }
    },
    { selector: INTERACTIVE, limit: ELEMENT_LIMIT, place },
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
  if (snapshot.more > 0) {
    lines.push(`- ... ${snapshot.more} more interactive elements not listed; scroll to see them`)
  }
  return lines.join("\n")
}

// Wait until the page has stopped changing before returning a snapshot from a page-changing
// action. The configured grace runs first, then a network quiet window with its own cap, then a DOM
// quiet window with its own cap, so a page that never settles still returns.
async function settle(page, record) {
  // A navigation can tear the page down mid-wait, and the following read reports the new page.
  await page.waitForTimeout(record.settleMs).catch(() => {})
  const started = Date.now()
  while (Date.now() - started < NETWORK_CAP_MS) {
    const { pending, last } = record.activity
    if (pending === 0 && Date.now() - last >= NETWORK_QUIET_MS) break
    // A navigation can tear the page down mid-wait, and the following read reports the new page.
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
    // A navigation can tear the page down mid-wait, and the following read reports the new page.
    .catch(() => {})
}

function actionError(error) {
  return String(error?.message ?? error)
    .split("\n")[0]
    .replace(/^[\w.]+:\s*/, "")
}

/** One Chromium per user-test run and one context per tester session inside its run. */
export class BrowserFleet {
  constructor({ launch, log = console }) {
    this.launchBrowser = launch
    this.log = log
    this.runs = new Map()
  }

  /** The bookkeeping of one run: its Chromium, its in-flight launch and its contexts. */
  runEntry(run) {
    let entry = this.runs.get(run)
    if (!entry) {
      entry = { browser: null, launching: null, contexts: new Map(), opening: new Map() }
      this.runs.set(run, entry)
    }
    return entry
  }

  /** Return the run's Chromium, starting one launch for parallel first calls. */
  async ensureBrowser(run) {
    const entry = this.runEntry(run)
    if (entry.browser) return entry.browser
    if (entry.launching) return entry.launching
    entry.launching = (async () => {
      const browser = await this.launchBrowser()
      entry.browser = browser
      registerRunCloser(run, () => this.closeRun(run))
      if (typeof browser.on === "function") browser.on("disconnected", () => this.dropRun(run))
      return browser
    })()
    try {
      return await entry.launching
    } finally {
      entry.launching = null
    }
  }

  /**
   * Return the session's context, creating it on the first call.
   *
   * The session carries its run, agent, base URL, settle grace and context files. Two parallel
   * first calls open one context. A failed first navigation closes the context instead of leaving
   * it half-open.
   */
  async open(session) {
    assertTester(session.agent)
    const entry = this.runEntry(session.run)
    const existing = entry.contexts.get(session.sessionID)
    if (existing) return existing
    const pending = entry.opening.get(session.sessionID) ?? this.createContext(entry, session)
    entry.opening.set(session.sessionID, pending)
    try {
      return await pending
    } finally {
      entry.opening.delete(session.sessionID)
    }
  }

  /** Open one session's empty context inside its run and load the base address. */
  async createContext(entry, session) {
    const base = baseURL(session.baseURL)
    const browser = await this.ensureBrowser(session.run)
    const context = await browser.newContext()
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
    const record = { context, page, base, activity, settleMs: session.settleMs }
    entry.contexts.set(session.sessionID, record)
    registerBrowserCloser(session.sessionID, () => this.close(session.run, session.sessionID))
    try {
      await page.goto(base.href, { waitUntil: "domcontentloaded" })
      await settle(page, record)
    } catch (error) {
      await this.close(session.run, session.sessionID)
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

  /** Go back one history entry and return the page's snapshot and any failure reason. */
  async back(session) {
    const record = await this.open(session)
    let moved = false
    let error = null
    try {
      moved = (await record.page.goBack({ waitUntil: "domcontentloaded" })) !== null
    } catch (failure) {
      error = actionError(failure)
    }
    await settle(record.page, record)
    return { snapshot: await inspect(record.page), moved, error }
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

  /**
   * Put one of the story's context files into a file input and return the snapshot.
   *
   * The ref names either the file input itself, or the control that opens the file picker: a
   * product often hides its real input behind a "Choose file" button, which then has the only ref.
   */
  async upload(session, { ref, file }) {
    const record = await this.open(session)
    let error = null
    try {
      if (!/^e\d+$/.test(ref)) throw new Error(`"${ref}" is not an element ref; call tester_browser_text to see the current refs`)
      const name = path.basename(file)
      const available = session.contextFiles ?? []
      const match = available.find((candidate) => path.basename(candidate) === name)
      if (!match) {
        const names = available.map((candidate) => path.basename(candidate))
        throw new Error(
          names.length
            ? `"${file}" is not one of the story's context files; available: ${names.join(", ")}`
            : `"${file}" is not one of the story's context files, and the story has none`,
        )
      }
      const target = record.page.locator(`[data-tester-ref="${ref}"]`)
      const fileInput = await target.evaluate((element) => element instanceof HTMLInputElement && element.type === "file", undefined, {
        timeout: ACTION_TIMEOUT_MS,
      })
      if (fileInput) {
        await target.setInputFiles(match, { timeout: ACTION_TIMEOUT_MS })
      } else {
        const [chooser] = await Promise.all([
          record.page.waitForEvent("filechooser", { timeout: ACTION_TIMEOUT_MS }),
          target.click({ timeout: ACTION_TIMEOUT_MS }),
        ])
        await chooser.setFiles(match)
      }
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

  /** Scroll the page and return its snapshot and any failure reason. */
  async scroll(session, { direction, amount = 600 }) {
    const record = await this.open(session)
    const delta = direction === "up" ? -Math.abs(amount) : Math.abs(amount)
    let error = null
    try {
      await record.page.evaluate(markScroller)
      await record.page.evaluate((step) => {
        const target = document.querySelector('[data-tester-scroller="main"]') ?? document.scrollingElement
        target?.scrollBy(0, step)
      }, delta)
      await settle(record.page, record)
    } catch (failure) {
      error = actionError(failure)
    }
    return { snapshot: await inspect(record.page), error }
  }

  /** Return the page's visible text with the interactive elements. */
  async text(session) {
    const record = await this.open(session)
    const snapshot = await inspect(record.page)
    const body = await record.page.evaluate(() => {
      const skipped = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG"])
      const parts = []
      const walk = (node) => {
        if (node.nodeType === Node.TEXT_NODE) {
          const value = node.textContent.trim()
          if (value) parts.push(value)
          return
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return
        const element = node
        if (skipped.has(element.tagName)) return
        // A closed disclosure keeps its text in the DOM at opacity 0; only painted text is read.
        if (
          typeof element.checkVisibility === "function" &&
          !element.checkVisibility({ opacityProperty: true, visibilityProperty: true })
        )
          return
        for (const child of element.childNodes) walk(child)
      }
      walk(document.body)
      return parts.join("\n")
    })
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

  /** Close one session's context inside its run. A missing context is already closed. */
  async close(run, sessionID) {
    unregisterBrowserCloser(sessionID)
    const entry = this.runs.get(run)
    const record = entry?.contexts.get(sessionID)
    if (!record) return
    entry.contexts.delete(sessionID)
    await record.context.close()
  }

  /** Forget a run whose Chromium disconnected: its contexts and their closers are gone with it. */
  dropRun(run) {
    const entry = this.runs.get(run)
    if (!entry) return
    for (const sessionID of entry.contexts.keys()) unregisterBrowserCloser(sessionID)
    entry.contexts.clear()
    entry.browser = null
    unregisterRunCloser(run)
  }

  /** Close one run's contexts and its Chromium. A missing run is already closed. */
  async closeRun(run) {
    unregisterRunCloser(run)
    const entry = this.runs.get(run)
    if (!entry) return
    this.runs.delete(run)
    let failure = null
    for (const [sessionID, record] of [...entry.contexts]) {
      unregisterBrowserCloser(sessionID)
      entry.contexts.delete(sessionID)
      try {
        await record.context.close()
      } catch (error) {
        failure ??= error
      }
    }
    const browser = entry.browser
    entry.browser = null
    if (browser) {
      try {
        await browser.close()
      } catch (error) {
        failure ??= error
      }
    }
    if (failure) throw failure
  }

  /**
   * Close every run's Chromium and its contexts, logging a cleanup failure. Each run's close
   * removes only this fleet's own closers; another location's fleet keeps its entries.
   */
  async closeAll() {
    for (const run of [...this.runs.keys()]) {
      try {
        await this.closeRun(run)
      } catch (error) {
        this.log.error(`browser: closing the browser of ${run} failed: ${error.message}`)
      }
    }
  }
}
