// Verify the humanizer's clean-checkout start, the documentation hold and the humanized record.
import { execFileSync } from "node:child_process"
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { checker, gitIn } from "../../test-support/harness.mjs"
import plugin from "../index.js"
import { paragraphHash, paragraphs, readRecord, recordMarkdown, writeRecord } from "../humanized.js"
import { harness, workspace } from "./fixtures.mjs"

const { check, report } = checker()

const humanizedTool = path.resolve(
  path.dirname(new URL(import.meta.url).pathname),
  "..",
  "..",
  "..",
  "instructions",
  "TOOLS",
  "humanized",
)

// The humanizer starts only on a clean checkout, and /humanize records a named file.
{
  const root = workspace()
  const git = gitIn(root)
  git("add", "-A")
  git("commit", "-m", "start")
  const human = harness(root)
  await plugin.setup(human.ctx)
  human.captured.directories.set("h1", root)
  human.captured.agents.set("h1", "document-humanizer")
  mkdirSync(path.join(root, "docs"), { recursive: true })
  writeFileSync(path.join(root, "docs", "a.md"), "# A\n\nOne.\n\nTwo.\n")
  let refused = false
  try {
    await human.captured.toolBefore({ sessionID: "h1", tool: "subagent", input: { agent: "document-humanizer" } })
  } catch {
    refused = true
  }
  check("refuses the humanizer on a dirty checkout", refused)
  git("add", "-A")
  git("commit", "-m", "humanize")
  let allowed = true
  try {
    await human.captured.toolBefore({ sessionID: "h1", tool: "subagent", input: { agent: "document-humanizer" } })
  } catch {
    allowed = false
  }
  check("allows the humanizer on a clean checkout", allowed)
  const humanize = human.captured.commands.find((command) => command.name === "humanize")
  writeFileSync(path.join(root, "docs", "c.md"), "# C\n\nLine.\n")
  const staleHash = paragraphHash("A paragraph that no longer exists.")
  writeRecord(root, { "docs/c.md": [staleHash] })
  await humanize.execute({ sessionID: "h1", prompt: { text: "docs/c.md" }, delivery: "steer" })
  await humanize.execute({ sessionID: "h1", prompt: { text: "docs/missing.md" }, delivery: "steer" })
  const recorded = readRecord(root)["docs/c.md"]
  const expected = paragraphs("# C\n\nLine.\n").map((block) => paragraphHash(block.text))
  check(
    "records a named file as fully humanized, keeps its old hashes and reports a bad path as a toast, never in the chat",
    recorded.includes(staleHash) &&
      expected.every((hash) => recorded.includes(hash)) &&
      recorded.length === expected.length + 1 &&
      human.captured.events.some(
        (event) => event.name === "notice" && event.data.message === "/humanize failed: docs/missing.md does not exist",
      ) &&
      human.captured.notes.length === 0,
  )
}

// The documentation hold requires the style skill and one humanized-tool run, except for the
// humanizer and an agent whose injected rules already carry the guide's page-writing section.
{
  const root = workspace()
  mkdirSync(path.join(root, "docs"), { recursive: true })
  writeFileSync(path.join(root, "docs", "guide.md"), "# Guide\n\nText.\n")
  const held = harness(root, {
    agents: {
      "doc-writer": [{ file: "AGENT-INSTRUCTIONS/BUILDING/DOCUMENTATION-STYLE-GUIDE.md" }],
      "code-writer": [
        {
          file: "AGENT-INSTRUCTIONS/BUILDING/DOCUMENTATION-STYLE-GUIDE.md",
          sections: ["Content rules", "Code documentation"],
        },
      ],
    },
  })
  await plugin.setup(held.ctx)
  held.captured.directories.set("d1", root)
  const touch = async (sessionID, agent, action) => {
    const event = { sessionID, agent, action, resources: [path.join(root, "docs", "guide.md")], effect: "allow" }
    await held.captured.evaluate(event)
    return event.effect
  }
  const edit = (sessionID, agent) => touch(sessionID, agent, "edit")
  const shell = async (sessionID, command) => {
    const event = { sessionID, agent: "build", action: "shell", resources: [command], effect: "allow" }
    await held.captured.evaluate(event)
    return event.effect
  }
  check(
    "holds a documentation edit and a write until the style skill and the humanized tool run",
    (await edit("d1", "build")) === "deny" && (await touch("d1", "build", "write")) === "deny",
  )
  const d11 = {
    sessionID: "d11",
    agent: "code-writer",
    action: "edit",
    resources: [path.join(root, "docs", "guide.md")],
    effect: "allow",
  }
  await held.captured.evaluate(d11)
  check(
    "requires the documentation-style skill for a style-guide carry without the page-writing section",
    d11.effect === "deny" && d11.message.includes("documentation-style"),
  )
  held.captured.messages.push({ type: "skill", skill: "documentation-style" })
  check("still holds the edit until the humanized tool runs", (await edit("d1", "build")) === "deny")
  held.captured.messages.push({
    type: "assistant",
    content: [
      {
        type: "tool",
        name: "shell",
        state: { status: "completed", input: { command: "AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md" } },
      },
    ],
  })
  check("allows the edit once both requirements are met", (await edit("d1", "build")) === "allow")
  check("exempts the humanizer from the documentation hold", (await edit("d2", "document-humanizer")) === "allow")
  held.captured.messages.length = 0
  check(
    "requires the humanized tool for an agent that already receives the style guide",
    (await edit("d3", "doc-writer")) === "deny",
  )
  held.captured.messages.push({
    type: "assistant",
    content: [
      {
        type: "tool",
        name: "shell",
        state: { status: "completed", input: { command: "AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md" } },
      },
    ],
  })
  check("allows the style-guide agent once it runs the humanized tool", (await edit("d3", "doc-writer")) === "allow")
  held.captured.messages.length = 0
  const empty = await shell("d4", "echo x >> docs/guide.md")
  check("holds a shell write under the documentation root", empty === "deny")
  const elsewhere = path.join(tmpdir(), "other-repository", "docs", "page.md")
  const outside = [
    { sessionID: "d5", agent: "build", action: "edit", resources: [elsewhere], effect: "allow" },
    { sessionID: "d5", agent: "build", action: "shell", resources: [`echo x >> ${elsewhere}`], effect: "allow" },
  ]
  for (const outsideEvent of outside) await held.captured.evaluate(outsideEvent)
  check("leaves a docs folder outside the checkout's documentation root alone", outside.every((entry) => entry.effect === "allow"))

  const python = await shell("d6", `python3 -c "open('docs/guide.md','w').write('x')"`)
  const source = await shell("d6", `python3 -c "open('src/a.py','w')"`)
  const substitution = await shell("d6", `echo "$(cp a.md docs/x.md)"`)
  const quoted = await shell("d6", `echo '$(cp a.md docs/x.md)'`)
  const heredoc = await shell("d6", "cat <<EOF\ntext $(cp a.md docs/h.md)\nEOF")
  const quotedHeredoc = await shell("d6", "cat <<'EOF'\ntext $(cp a.md docs/h.md)\nEOF")
  check(
    "a python one-liner and a command substitution writing a docs file are held",
    python === "deny" &&
      source === "allow" &&
      substitution === "deny" &&
      quoted === "allow" &&
      heredoc === "deny" &&
      quotedHeredoc === "allow",
  )

  held.captured.messages.push({ type: "skill", skill: "documentation-style" })
  for (const command of ["cat AGENT-INSTRUCTIONS/TOOLS/humanized", "sed -n '1,5p' AGENT-INSTRUCTIONS/TOOLS/humanized"]) {
    held.captured.messages.push({
      type: "assistant",
      content: [{ type: "tool", name: "shell", state: { status: "completed", input: { command } } }],
    })
  }
  const reads = await edit("d7", "build")
  const runner = async (sessionID, command) => {
    held.captured.messages.length = 0
    held.captured.messages.push({ type: "skill", skill: "documentation-style" })
    held.captured.messages.push({
      type: "assistant",
      content: [{ type: "tool", name: "shell", state: { status: "completed", input: { command } } }],
    })
    return edit(sessionID, "build")
  }
  check(
    "reading the humanized tool does not satisfy the docs hold, while node, bash and sh runs do and another interpreter does not",
    reads === "deny" &&
      (await runner("d7", "node AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md")) === "allow" &&
      (await runner("d8", "bash AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md")) === "allow" &&
      (await runner("d9", "sh AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md")) === "allow" &&
      (await runner("d10", "python3 AGENT-INSTRUCTIONS/TOOLS/humanized docs/guide.md")) === "deny",
  )
}

// The humanized check names every file the release gate needs humanized and skips the private set.
{
  const root = workspace()
  mkdirSync(path.join(root, "docs", "private"), { recursive: true })
  writeFileSync(path.join(root, "docs", "public.md"), "# Public\n\nOne.\n\nTwo.\n")
  writeFileSync(path.join(root, "docs", "private", "secret.md"), "# Private\n\nNot humanized.\n")
  const runTool = (...args) => {
    try {
      return { code: 0, output: execFileSync(humanizedTool, args, { cwd: root, encoding: "utf8" }) }
    } catch (error) {
      return { code: error.status, output: String(error.stdout ?? "") }
    }
  }
  const first = runTool("--check")
  check(
    "fails the release gate for a file that is not fully humanized",
    first.code !== 0 && first.output.includes("docs/public.md"),
  )
  check("skips the private documentation set", !first.output.includes("docs/private"))
  const publicText = readFileSync(path.join(root, "docs", "public.md"), "utf8")
  writeRecord(root, { "docs/public.md": paragraphs(publicText).map((block) => paragraphHash(block.text)) })
  const textRun = runTool("docs/public.md")
  const jsonRun = runTool("--json", "docs/public.md")
  check(
    "passes the release gate and reports a named file as text and as JSON",
    runTool("--check").code === 0 &&
      textRun.output.trim() === "docs/public.md: fully humanized" &&
      JSON.stringify(JSON.parse(jsonRun.output)) === JSON.stringify({ "docs/public.md": [[1, 1], [3, 3], [5, 5]] }),
  )
}

// The humanized record only grows, and --prune drops the hashes no workspace checkout still holds.
{
  const root = mkdtempSync(path.join(tmpdir(), "wf-prune-"))
  const instructions = path.join(root, "AGENT-INSTRUCTIONS")
  mkdirSync(path.join(instructions, "LOCAL"), { recursive: true })
  mkdirSync(path.join(instructions, "PLANS", "plan-x"), { recursive: true })
  writeFileSync(
    path.join(instructions, "LOCAL", "workspace.json"),
    JSON.stringify({
      integration: "main",
      docs_root: "docs",
      docs_private: "docs/private",
      commit_every_rounds: 1,
      resources: [],
      lock_reminder_minutes: 60,
      lock_reminder_short_minutes: 15,
      approval_gate: { words: ["go"], scratch: "/tmp/scratch", shell: [] },
    }),
  )
  const checkout = (directory, branch, page) => {
    mkdirSync(path.join(directory, "docs"), { recursive: true })
    execFileSync("git", ["-C", directory, "init", "-q", "-b", branch])
    writeFileSync(path.join(directory, "docs", "page.md"), page)
    writeFileSync(path.join(directory, "note.md"), "# Outside docs\n")
    symlinkSync(instructions, path.join(directory, "AGENT-INSTRUCTIONS"))
  }
  const integration = path.join(root, "main")
  const plan = path.join(root, "plan-x")
  const alpha = "# Alpha\n\nSame.\n\nSame.\n"
  const beta = "# Beta\n\nOnly beta.\n"
  checkout(integration, "main", alpha)
  checkout(plan, "plan-x", beta)
  const alphaHashes = [...new Set(paragraphs(alpha).map((block) => paragraphHash(block.text)))]
  const betaHashes = [...new Set(paragraphs(beta).map((block) => paragraphHash(block.text)))]
  recordMarkdown(root, integration, "docs")
  recordMarkdown(root, plan, "docs")
  const grown = readRecord(root)
  writeRecord(root, { ...grown, "docs/gone.md": [paragraphHash("Gone.")] })
  rmSync(path.join(plan, "docs", "page.md"))
  const output = execFileSync(humanizedTool, ["--prune"], { cwd: plan, encoding: "utf8" })
  const pruned = readRecord(root)
  check(
    "the humanized record keeps both versions of a page, treats a code fence as one paragraph, and --prune drops hashes no checkout still has",
    grown["docs/page.md"].length === alphaHashes.length + betaHashes.length &&
      grown["note.md"] === undefined &&
      paragraphs("```\n\n```js\n\n```\n").length === 1 &&
      pruned["docs/page.md"].length === alphaHashes.length &&
      alphaHashes.every((hash) => pruned["docs/page.md"].includes(hash)) &&
      betaHashes.every((hash) => !pruned["docs/page.md"].includes(hash)) &&
      pruned["docs/gone.md"] === undefined &&
      output.trim() === "removed 3 hashes and 1 key",
  )
}

report()
