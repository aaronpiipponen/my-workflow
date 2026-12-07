// Track which Markdown paragraphs a documentation readability pass has rewritten.
//
// A paragraph is a block separated from the next by a blank line, and a fenced code block is one
// paragraph whatever blank lines it holds. A record maps a documentation path to every paragraph
// hash ever recorded for it; it grows at each humanizer round end and only a prune drops hashes.

import { createHash } from "node:crypto"
import { execFileSync } from "node:child_process"
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs"
import path from "node:path"

/**
 * Report whether a file, absolute or relative to the checkout, lies inside the checkout's
 * documentation root. A `docs` folder in any other place, such as another repository, is outside.
 */
export function insideDocs(file, checkout, docsRoot) {
  const relative = path.relative(path.resolve(checkout, docsRoot), path.resolve(checkout, file))
  return relative !== "" && !relative.startsWith("..") && !path.isAbsolute(relative)
}

/**
 * Split Markdown text into its paragraph blocks, each with its 1-based line range.
 *
 * A fenced code block is one block, whatever blank lines it holds.
 */
export function paragraphs(text) {
  const lines = text.split("\n")
  const blocks = []
  let current = null
  let fence = null
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    const marker = /^\s*(`{3,}|~{3,})/.exec(line)
    if (fence !== null) {
      current.lines.push(line)
      const close = /^\s*(`{3,}|~{3,})\s*$/.exec(line)
      if (close && close[1][0] === fence.char && close[1].length >= fence.length) fence = null
      continue
    }
    if (marker) {
      if (current === null) current = { start: index + 1, lines: [] }
      current.lines.push(line)
      fence = { char: marker[1][0], length: marker[1].length }
      continue
    }
    if (!line.trim()) {
      if (current !== null) {
        blocks.push({ start: current.start, end: index, text: current.lines.join("\n") })
        current = null
      }
      continue
    }
    if (current === null) current = { start: index + 1, lines: [] }
    current.lines.push(line)
  }
  if (current !== null) {
    blocks.push({ start: current.start, end: lines.length, text: current.lines.join("\n") })
  }
  return blocks
}

/** Return the SHA-256 of a paragraph with every line's trailing whitespace trimmed. */
export function paragraphHash(text) {
  const normalized = text
    .split("\n")
    .map((line) => line.replace(/\s+$/u, ""))
    .join("\n")
  return createHash("sha256").update(normalized).digest("hex")
}

/** Return the 1-based inclusive line ranges of the paragraphs whose hash is in the record. */
export function humanizedLines(text, hashes) {
  const recorded = new Set(hashes)
  return paragraphs(text)
    .filter((block) => recorded.has(paragraphHash(block.text)))
    .map((block) => [block.start, block.end])
}

/** Return the record file of a workspace root. */
export function recordPath(root) {
  return path.join(root, "AGENT-INSTRUCTIONS", "humanized.json")
}

/** Read a workspace root's record, returning an empty record when the file is absent. */
export function readRecord(root) {
  const file = recordPath(root)
  if (!existsSync(file)) return {}
  let record
  try {
    record = JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    throw new Error(`${file}: expected an object of file paths to paragraph hashes`)
  }
  return record
}

/** Write a workspace root's record, ordered by file path. */
export function writeRecord(root, record) {
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    throw new Error("humanized record must map file paths to paragraph hashes")
  }
  const ordered = Object.fromEntries(Object.keys(record).sort().map((key) => [key, record[key]]))
  const file = recordPath(root)
  mkdirSync(path.dirname(file), { recursive: true })
  writeFileSync(file, `${JSON.stringify(ordered, null, 2)}\n`)
}

/** Return the existing hashes followed by each new hash, without duplicating any hash. */
export function unionHashes(existing, hashes) {
  const seen = new Set(existing)
  const added = []
  for (const hash of hashes) {
    if (seen.has(hash)) continue
    seen.add(hash)
    added.push(hash)
  }
  return [...existing, ...added]
}

/**
 * Add the paragraph hashes of the Markdown files a humanizer changed in a checkout.
 *
 * Reads the working tree against HEAD, so a change made through any tool counts. Only files under
 * `docsRoot` are recorded. The record only grows: a hash or a key is never removed, and a rename's
 * source and a deleted file keep their entry. Returns whether the record changed.
 */
export function recordMarkdown(root, directory, docsRoot) {
  const status = execFileSync(
    "git",
    ["-C", directory, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
    { encoding: "utf8" },
  )
  const record = readRecord(root)
  let touched = false
  const parts = status.split("\0")
  for (let index = 0; index < parts.length; index += 1) {
    const entry = parts[index]
    if (!entry) continue
    const code = entry.slice(0, 2)
    const pathname = entry.slice(3)
    // A rename or copy names its source next; the source keeps its own entry.
    if (code[0] === "R" || code[0] === "C") index += 1
    if (!pathname.endsWith(".md")) continue
    if (code.includes("D")) continue
    const file = path.join(directory, pathname)
    if (!existsSync(file) || !insideDocs(file, directory, docsRoot)) continue
    const existing = record[pathname] ?? []
    const hashes = paragraphs(readFileSync(file, "utf8")).map((block) => paragraphHash(block.text))
    const union = unionHashes(existing, hashes)
    if (union.length === existing.length) continue
    record[pathname] = union
    touched = true
  }
  if (touched) writeRecord(root, record)
  return touched
}

