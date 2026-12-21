// Drive one served physics page for live judge evidence and print the collected evidence as JSON.
// Usage: node toy/judge-live.mjs --url URL --out DIR [--click LABEL] [--wait MS]
//     [--shot NAME] [--phone]
// `--url` names the served page.
// `--out` names the screenshot directory.
// `--click` starts one click drive group naming the control label or select option.
// `--wait` sets milliseconds to wait after the click, a whole number 0 or more, default 1000.
// `--shot` names the screenshot file of the click drive group.
// `--phone` selects phone width for the click drive group in progress, or every group before the
// first `--click`.
// Each `--click` group needs a `--shot` name.

import { mkdirSync } from "node:fs"
import { createRequire } from "node:module"
import { basename, join, resolve } from "node:path"

const require = createRequire(new URL("../plugins/browser/index.js", import.meta.url))
const { chromium } = require("playwright")

const CONTROL_SELECTOR = "button, input, select, [role=\"button\"], [tabindex]"
const WIDTHS = [
  { width: 960, height: 540, prefix: "desktop" },
  { width: 390, height: 844, prefix: "phone" },
]

/** Parse the driver arguments into the page address, the output directory and the click groups. */
function parseArgs(argv) {
  const parsed = { url: null, out: null, clicks: [] }
  let phoneDefault = false
  for (let index = 0; index < argv.length; index++) {
    const token = argv[index]
    const value = () => {
      if (index + 1 >= argv.length) throw new Error(`${token} needs an argument`)
      return argv[++index]
    }
    if (token === "--url") parsed.url = value()
    else if (token === "--out") parsed.out = value()
    else if (token === "--phone") {
      if (parsed.clicks.length) parsed.clicks[parsed.clicks.length - 1].phone = true
      else phoneDefault = true
    } else if (token === "--click") {
      parsed.clicks.push({ label: value(), wait: 1000, shot: null, phone: phoneDefault })
    } else if (token === "--wait") {
      if (!parsed.clicks.length) throw new Error("--wait needs a preceding --click")
      const wait = Number(value())
      if (!Number.isInteger(wait) || wait < 0) throw new Error("--wait needs whole milliseconds, 0 or more")
      parsed.clicks[parsed.clicks.length - 1].wait = wait
    } else if (token === "--shot") {
      if (!parsed.clicks.length) throw new Error("--shot needs a preceding --click")
      parsed.clicks[parsed.clicks.length - 1].shot = value()
    } else {
      throw new Error(`unknown argument ${token}`)
    }
  }
  if (!parsed.url) throw new Error("--url is required")
  if (!parsed.out) throw new Error("--out is required")
  for (const click of parsed.clicks) {
    if (!click.shot) throw new Error(`--click ${click.label} needs a --shot name`)
  }
  return parsed
}

/** Collect the visible text, the HUD values and the interactive controls of one page. */
async function collect(page) {
  return page.evaluate((selector) => {
    const clean = (text) => (text || "").trim().replace(/\s+/g, " ")
    const hud = []
    const seen = new Set()
    for (const el of document.querySelectorAll("[id^=\"counter-\"]")) {
      seen.add(el)
      hud.push({ id: el.getAttribute("id") || "", text: clean(el.textContent) })
    }
    for (const el of document.querySelectorAll("*")) {
      if (seen.has(el)) continue
      const text = clean(el.textContent)
      if (/^-?\d[\d,]*(\.\d+)?$/.test(text)) hud.push({ id: el.getAttribute("id") || "", text })
    }
    const controls = [...document.querySelectorAll(selector)].map((el) => {
      const rect = el.getBoundingClientRect()
      return {
        tag: el.tagName.toLowerCase(),
        label: clean(el.innerText || el.textContent || el.value || ""),
        ariaLabel: clean(el.getAttribute("aria-label") || ""),
        rect: {
          x: Math.round(rect.x),
          y: Math.round(rect.y),
          width: Math.round(rect.width),
          height: Math.round(rect.height),
        },
      }
    })
    return { text: document.body.innerText, hud, controls }
  }, CONTROL_SELECTOR)
}

/** Click the control whose trimmed label or aria-label equals `wanted`, or select the matching option in a select control, and report the match. */
async function clickControl(page, wanted) {
  return page.evaluate(
    ({ selector, label: wantedLabel }) => {
      const clean = (text) => (text || "").trim().replace(/\s+/g, " ")
      const nodes = [...document.querySelectorAll(selector)]
      const control = nodes.find((node) => {
        if (node.tagName === "SELECT") return false
        const aria = clean(node.getAttribute("aria-label") || "")
        const label = clean(node.innerText || node.textContent || node.value || "")
        return aria === wantedLabel || label === wantedLabel
      })
      if (control) {
        control.click()
        return true
      }
      for (const select of nodes) {
        if (select.tagName !== "SELECT") continue
        const option = [...select.options].find(
          (item) =>
            (item.textContent || "").trim() === wantedLabel || (item.value || "").trim() === wantedLabel,
        )
        if (!option) continue
        select.value = option.value
        select.dispatchEvent(new Event("input", { bubbles: true }))
        select.dispatchEvent(new Event("change", { bubbles: true }))
        return true
      }
      return false
    },
    { selector: CONTROL_SELECTOR, label: wanted },
  )
}

/** Return the screenshot path for one shot name under the output directory. */
function shotPath(outDir, name) {
  const base = basename(name.endsWith(".png") ? name.slice(0, -4) : name)
  return join(outDir, `${base}.png`)
}

const args = parseArgs(process.argv.slice(2))
const outDir = resolve(args.out)
mkdirSync(outDir, { recursive: true })
const result = { pages: {}, clicks: [], errors: [] }
let browser = null
try {
  browser = await chromium.launch({ headless: true })
  const pages = {}
  for (const { width, height, prefix } of WIDTHS) {
    const key = `${width}x${height}`
    const entry = { width, height, shots: {} }
    result.pages[key] = entry
    const page = await browser.newPage({ viewport: { width, height } })
    pages[key] = page
    try {
      await page.goto(args.url, { waitUntil: "load", timeout: 30_000 })
      await page.waitForTimeout(2_000)
      entry.shots.load = shotPath(outDir, `${prefix}-load`)
      await page.screenshot({ path: entry.shots.load })
      entry.load = await collect(page)
      await page.waitForTimeout(6_000)
      entry.shots.settled = shotPath(outDir, `${prefix}-settled`)
      await page.screenshot({ path: entry.shots.settled })
      entry.settled = await collect(page)
    } catch (error) {
      entry.error = error.message
      result.errors.push(`${key}: ${error.message}`)
    }
  }
  for (const click of args.clicks) {
    const spec = click.phone ? WIDTHS[1] : WIDTHS[0]
    const key = `${spec.width}x${spec.height}`
    const entry = { label: click.label, shot: click.shot, phone: click.phone, width: spec.width, height: spec.height, found: false }
    result.clicks.push(entry)
    const page = pages[key]
    if (!page) {
      entry.error = `no page at ${key}`
      result.errors.push(`${key}: no page for click ${click.label}`)
      continue
    }
    try {
      entry.found = await clickControl(page, click.label)
      if (!entry.found) result.errors.push(`${key}: no control labelled ${click.label}`)
      await page.waitForTimeout(click.wait)
      entry.path = shotPath(outDir, click.shot)
      await page.screenshot({ path: entry.path })
      Object.assign(entry, await collect(page))
    } catch (error) {
      entry.error = error.message
      result.errors.push(`${key}: click ${click.label}: ${error.message}`)
    }
  }
} catch (error) {
  result.errors.push(error.message)
} finally {
  if (browser) await browser.close().catch(() => {})
}
console.log(JSON.stringify(result))
if (result.errors.length) process.exitCode = 1
