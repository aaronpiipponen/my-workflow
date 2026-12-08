// Deliver the workflow's instruction text, commands and phase scaffolding to agents.
//
// A workspace root holds `AGENT-INSTRUCTIONS/` and one Git worktree per plan; each worktree links
// `AGENT-INSTRUCTIONS` and `AGENTS.md` to the root, so paths resolve the same from every worktree.
// A worktree's branch names its plan, and a binding path containing `{plan}` resolves to that plan.
// The context hook builds each agent's injected text once per session and reuses it byte-for-byte,
// so a file edit reaches the session only on `/workflow-reload`. A session started with `/plan` or
// `/release` also receives that role's files, and so does a shadow implementer: the working session
// beside a shadow orchestrator, whose edits and writes wait for the person's approval word. The
// plugin registers commands and skills, holds edits and writes to workflow material until the
// session has loaded the `my-workflow` skill, holds documentation edits and writes until the
// `documentation-style` skill and the humanizer tool have run, refuses shell writes to the
// instruction tree, refuses a user tester subagent, refuses a humanizer start on a dirty checkout,
// grows the humanized record at a
// humanizer's round end, and commits the workspace root every few rounds that changed it. The
// helpers the test suite reads are exported.

import { execFile, execFileSync } from "node:child_process"
import { existsSync, mkdirSync, readdirSync, readFileSync, realpathSync, statSync, writeFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

import { readBindings } from "../shared/bindings.js"
import { branchOf, planOf, rootOf } from "../shared/location.js"
import { setWorkflowNotice } from "../shared/notify.js"
import { readSettings, sessionModel } from "../shared/settings.js"
import { insideDocs, paragraphHash, paragraphs, readRecord, recordMarkdown, unionHashes, writeRecord } from "./humanized.js"
import { Workflow } from "./rpc.js"
import { createPlan, listPlans } from "./workspace.js"

const PLUGIN_DIR = path.dirname(fileURLToPath(import.meta.url))
const WORKFLOW_DIR = path.resolve(PLUGIN_DIR, "..", "..")
const STATE_KEY = Symbol.for("opencode.workflow.state")
// Bump when a change to the shape below makes a previous load's state unsafe to read.
const STATE_VERSION = 2
const ROUND_ENDS = ["session.execution.succeeded", "session.execution.failed", "session.execution.interrupted"]
const run = promisify(execFile)
const WORKFLOW_SKILL = "my-workflow"
const COORDINATOR_AGENT = "coordinator"
const SHADOW_IMPLEMENTER = "shadow-implementer"
const HUMANIZER_AGENT = "document-humanizer"
const DOCS_SKILL = "documentation-style"
const HUMANIZER_TOOL = "AGENT-INSTRUCTIONS/TOOLS/humanized"
const STYLE_GUIDE_FILE = "AGENT-INSTRUCTIONS/BUILDING/DOCUMENTATION-STYLE-GUIDE.md"
const SUBAGENT_TOOLS = new Set(["subagent", "subagent_foreground"])
const SHELL_TOOLS = new Set(["shell", "bash"])
// The permission actions that name files the tool writes, whose targets every hold judges alike.
const EDIT_ACTIONS = new Set(["edit", "write"])
const HOLD_TOOLS = ["hold_arm", "hold_release"]
const CHANNEL_TOOLS = ["channel_open", "channel_send", "channel_notify", "channel_close"]
const PHASE_TOOLS = ["phase_subagent", "phase_new"]
// The workflow tools a build session does not see, by the role it runs.
const HIDDEN_BUILD_TOOLS = {
  root: new Set([...HOLD_TOOLS, ...CHANNEL_TOOLS, ...PHASE_TOOLS, "execute"]),
  plan: new Set([...HOLD_TOOLS, "execute"]),
  release: new Set([...HOLD_TOOLS, ...CHANNEL_TOOLS, ...PHASE_TOOLS, "execute"]),
}

/** The tools a build session with `role` does not see. */
export function hiddenBuildTools(role) {
  if (!role || role === SHADOW_IMPLEMENTER) return HIDDEN_BUILD_TOOLS.root
  if (role === "plan") return HIDDEN_BUILD_TOOLS.plan
  if (role === "release") return HIDDEN_BUILD_TOOLS.release
  throw new Error(`no hidden build tools are defined for role "${role}"`)
}

const hiddenToolsCache = new Map()

/** The tools a stamped agent's generated `tools:` list hides, read from its agent file. */
function hiddenToolsForAgent(root, agent) {
  if (!agent) return new Set()
  const file = path.join(root, ".opencode", "agents", `${agent}.md`)
  if (!existsSync(file)) return new Set()
  const stat = statSync(file)
  const key = `${file}:${stat.mtimeMs}:${stat.size}`
  if (hiddenToolsCache.has(key)) return hiddenToolsCache.get(key)
  const text = readFileSync(file, "utf8")
  const block = /^tools:\n([\s\S]*?)^(?:permissions:|---)/m.exec(text)?.[1] ?? ""
  const tools = new Set()
  for (const line of block.split("\n")) {
    const match = /^  "?([^":]+)"?: false$/.exec(line)
    if (match) tools.add(match[1])
  }
  hiddenToolsCache.set(key, tools)
  return tools
}
const FRONTMATTER = /^---\n([\s\S]*?)\n---\n?/
const SECTION_HEADING = /^##\s+(.+)$/
const NUMBERED_HEADING = /^(\d+[a-z]?)\.\s+(.*)$/
const PHASE_FENCE = /```markdown\n([\s\S]*?)```/g
// The edit tool writes through the shared-text symlinks and holds an edit to workflow material
// until the session has loaded the `my-workflow` skill: the workspace's own bootstrap and
// instruction tree, and every file of the workflow workspace that Git does not ignore. A shell
// command that names an instruction file or writes into the workflow checkout's `instructions/`
// tree is refused. A command that reaches such a file through the tool's workdir without naming it
// is left to `setup-workspace.py --check`. The plan folders, each holding its plan's scope and
// handoff, are working state.
const WORKING_STATE = /^PLANS$/
const INSTRUCTION_FILE = /AGENT-INSTRUCTIONS\/(?!PLANS\/)[\w.-]|(?:^|[\s"'=/])AGENTS\.md\b/
// A redirection or `tee` writes only its target; other writers are judged by their own operands.
const REDIRECT_TARGET = /(?:^|[^<>0-9&])>>?\s*(['"]?)([^\s'";|&<>]+)\1|\btee\b((?:\s+-[a-z-]+)*\s+[^|;&]+)/g
const IN_PLACE = /\s(?:-[a-zA-Z]*i|--in-place)\b/
const WRITE_CODE =
  /\bwrite(?:_text)?\b|\bopen\s*\([^)]*['"][wax+]|\bunlink\b|\brename\b|\b(?:write|append)File\w*\b|\bshutil\.(?:copy|copy2|copyfile|move|rmtree)\b|\bos\.(?:remove|rename|unlink)\b/
// The operand each writer rewrites: its destination, every operand, or an `of=` target.
const OPERAND_WRITERS = {
  cp: "last",
  mv: "last",
  ln: "last",
  install: "last",
  rm: "all",
  rmdir: "all",
  truncate: "all",
  touch: "all",
  dd: "of",
}
// `mv` also destroys its source, so a move of instruction text out of the tree is refused.
const SOURCE_WRITERS = new Set(["mv"])
// A heredoc body is data written to the redirection's target, not further commands.
const HEREDOC = /<<-?\s*(['"]?)([A-Za-z_][\w-]*)\1[^\n]*\n([\s\S]*?)\n\2(?=\n|$)/g
const INTERPRETER = /^(?:python3?|node|ruby|perl)$/

/** Split a shell command at the operators that begin another command, keeping quoted text whole. */
function segments(command) {
  const parts = []
  let current = ""
  let quote = null
  for (let index = 0; index < command.length; index += 1) {
    const character = command[index]
    if (quote) {
      current += character
      if (character === quote) quote = null
      continue
    }
    if (character === "'" || character === '"') {
      quote = character
      current += character
      continue
    }
    const pair = command.slice(index, index + 2)
    if (pair === "&&" || pair === "||") {
      parts.push(current)
      current = ""
      index += 1
      continue
    }
    if (character === ";" || character === "|" || character === "\n") {
      parts.push(current)
      current = ""
      continue
    }
    current += character
  }
  parts.push(current)
  return parts
}

/** Split one segment into words, dropping the quotes around a path. */
function words(segment) {
  const found = []
  let current = ""
  let quote = null
  for (const character of segment) {
    if (quote) {
      if (character === quote) quote = null
      else current += character
      continue
    }
    if (character === "'" || character === '"') {
      quote = character
      continue
    }
    if (/\s/.test(character)) {
      if (current) found.push(current)
      current = ""
      continue
    }
    current += character
  }
  if (current) found.push(current)
  return found
}

/** Return the first path one command segment rewrites that matches, or null. */
function segmentWrites(segment, matches) {
  for (const match of segment.matchAll(REDIRECT_TARGET)) {
    const target = match[2] ?? match[3] ?? ""
    if (matches(target)) return target
  }
  const tokens = words(segment)
  const verb = tokens.findIndex((token) => token in OPERAND_WRITERS)
  if (verb >= 0) {
    const operands = tokens.slice(verb + 1).filter((token) => !token.startsWith("-"))
    const name = tokens[verb]
    const targets =
      OPERAND_WRITERS[name] === "last"
        ? operands.slice(-1)
        : OPERAND_WRITERS[name] === "of"
          ? operands.filter((token) => token.startsWith("of=")).map((token) => token.slice(3))
          : operands
    const target = targets.find((candidate) => matches(candidate))
    if (target) return target
    return SOURCE_WRITERS.has(name) ? (operands.find((operand) => matches(operand)) ?? null) : null
  }
  const inPlace = tokens.some((token) => token === "sed" || token === "perl") && IN_PLACE.test(` ${segment}`)
  if (inPlace) {
    return tokens.slice(1).find((token) => !token.startsWith("-") && matches(token)) ?? null
  }
  const interpreter = tokens.some((token) => INTERPRETER.test(token))
  if (!interpreter || !WRITE_CODE.test(segment)) return null
  const literals = [
    ...[...segment.matchAll(/'([^']*)'/g)].map((match) => match[1]),
    ...[...segment.matchAll(/"([^"]*)"/g)].map((match) => match[1]),
  ]
  return literals.concat(tokens).find((candidate) => matches(candidate)) ?? null
}

/** Collect the text of every `$( ... )` and backtick substitution the shell expands. */
function substitutions(command) {
  const found = []
  let quote = null
  for (let index = 0; index < command.length; index += 1) {
    const character = command[index]
    if (quote === "'") {
      if (character === "'") quote = null
      continue
    }
    if (quote === '"') {
      if (character === '"') {
        quote = null
        continue
      }
    } else if (character === "'" || character === '"') {
      quote = character
      continue
    }
    if (character === "$" && command[index + 1] === "(") {
      const end = closingParen(command, index + 2)
      if (end < 0) continue
      found.push(command.slice(index + 2, end))
      index = end
      continue
    }
    if (character === "`") {
      const end = command.indexOf("`", index + 1)
      if (end < 0) continue
      found.push(command.slice(index + 1, end))
      index = end
    }
  }
  return found
}

/** Return the index of the `)` that closes a substitution opening before `start`, or -1. */
function closingParen(command, start) {
  let depth = 1
  let quote = null
  for (let index = start; index < command.length; index += 1) {
    const character = command[index]
    if (quote) {
      if (character === quote) quote = null
      continue
    }
    if (character === "'" || character === '"') {
      quote = character
      continue
    }
    if (character === "(") depth += 1
    else if (character === ")") {
      depth -= 1
      if (depth === 0) return index
    }
  }
  return -1
}

/** Return the first path a shell command writes that matches, or null. */
function writesPath(command, matches) {
  // An unquoted heredoc body expands its substitutions when the shell reads it.
  for (const match of command.matchAll(HEREDOC)) {
    const [, quote, , body] = match
    if (quote) continue
    for (const inner of substitutions(body)) {
      const target = writesPath(inner, matches)
      if (target) return target
    }
  }
  // Judge the commands, not the heredoc bodies they feed to a redirection.
  const commands = command.replace(HEREDOC, (match, quote, name, body) => match.replace(body, ""))
  for (const inner of substitutions(commands)) {
    const target = writesPath(inner, matches)
    if (target) return target
  }
  for (const segment of segments(commands)) {
    const target = segmentWrites(segment, matches)
    if (target) return target
  }
  return null
}

/** Report whether a shell command runs the humanizer tool. */
function runsHumanized(command) {
  for (const segment of segments(command)) {
    const tokens = words(segment)
    let start = 0
    while (start < tokens.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[start])) start += 1
    const [first, second] = tokens.slice(start)
    if (!first) continue
    if (isHumanizerPath(first)) return true
    if (first === "node" && second && isHumanizerPath(second)) return true
  }
  return false
}

/** Report whether a word names the humanizer tool, relative or absolute. */
function isHumanizerPath(word) {
  const clean = word.replace(/\/+$/, "")
  return clean === HUMANIZER_TOOL || clean === `./${HUMANIZER_TOOL}` || clean.endsWith(`/${HUMANIZER_TOOL}`)
}

/**
 * Split a rule document into its preamble and level-two sections, keeping the headings.
 *
 * A section is addressable by its number when it has one ("3a") and by its title otherwise
 * ("Content rules").
 */
export function splitSections(text) {
  const preamble = []
  const sections = new Map()
  let current = null
  const index = (heading) => {
    const numbered = NUMBERED_HEADING.exec(heading)
    const title = (numbered ? numbered[2] : heading).trim().toLowerCase()
    return [title, ...(numbered ? [numbered[1]] : [])]
  }
  for (const line of text.split("\n")) {
    const match = SECTION_HEADING.exec(line)
    if (match) {
      const keys = index(match[1])
      current = keys
      const block = [line]
      for (const key of keys) sections.set(key, block)
    } else if (current !== null) {
      sections.get(current[0]).push(line)
    } else {
      preamble.push(line)
    }
  }
  return { preamble, sections }
}

/** Return the requested sections in the order asked for. */
export function selectSections(text, ids, file) {
  const { preamble, sections } = splitSections(text)
  const body = [...preamble]
  for (const id of ids) {
    const lines = sections.get(id.toLowerCase())
    if (!lines) throw new Error(`${file}: no section "${id}"`)
    body.push(...lines)
  }
  return body.join("\n").trim()
}

/** Extract the fenced skeleton from a phase template; the product shape is first. */
export function renderPhase(template, { id, title, kind }) {
  const blocks = [...template.matchAll(PHASE_FENCE)].map((match) => match[1])
  const skeleton = kind === "experiment" ? blocks[1] : blocks[0]
  if (!skeleton) throw new Error(`phase template has no ${kind ?? "product"} skeleton`)
  return skeleton.replaceAll("<id>", id).replaceAll("<short title>", title).trim() + "\n"
}

function readJson(file) {
  try {
    return JSON.parse(readFileSync(file, "utf8"))
  } catch (error) {
    throw new Error(`${file}: ${error.message}`)
  }
}

function pathSegments(value) {
  return path.resolve(value).split(path.sep).filter(Boolean)
}

/** Compare whole path segments, so /projects-two never matches a /projects entry. */
export function isPathPrefix(prefix, target) {
  if (prefix.length > target.length) return false
  return prefix.every((segment, index) => segment === target[index])
}

/**
 * Return the bindings that apply to an agent and role, in delivery order.
 *
 * The "*" entries come first, the agent's next and the role's last. An entry that an earlier list
 * names with the same sections is delivered once.
 */
export function entriesFor(bindings, agent, role) {
  const lists = [
    ["*", bindings.agents?.["*"] ?? []],
    [agent, bindings.agents?.[agent] ?? []],
    [`role ${role}`, role ? (bindings.roles?.[role] ?? []) : []],
  ]
  const seen = new Set()
  const entries = []
  for (const [name, list] of lists) {
    if (!Array.isArray(list)) throw new Error(`bindings: "${name}" must be an array`)
    for (const entry of list) {
      const key = JSON.stringify([entry.file, entry.sections ?? null])
      if (seen.has(key)) continue
      seen.add(key)
      entries.push(entry)
    }
  }
  return entries
}

/** Split a workflow Markdown file into its flat front matter and its body. */
function parseFrontmatter(text, file) {
  const match = FRONTMATTER.exec(text)
  if (!match) throw new Error(`${file}: no front matter`)
  const fields = {}
  for (const line of match[1].split("\n")) {
    if (!line.trim()) continue
    const colon = line.indexOf(":")
    if (colon < 1) throw new Error(`${file}: front matter line "${line}" is not "key: value"`)
    fields[line.slice(0, colon).trim()] = line.slice(colon + 1).trim()
  }
  return { fields, body: text.slice(match[0].length).trim() }
}

/** Return the refusal for an edit or a shell write under the documentation root. */
function docsRefusal(file, needsSkill, needsTool) {
  const steps = []
  if (needsSkill) steps.push(`load the \`${DOCS_SKILL}\` skill`)
  if (needsTool) steps.push(`run \`${HUMANIZER_TOOL}\` once`)
  return `${file} is under the documentation root. ${steps.join(" and ")}, then retry.`
}

/** Report whether a message holds one of the approval words as a whole word, in any case. */
function approves(text, words) {
  return new RegExp(`\\b(?:${words.join("|")})\\b`, "i").test(text ?? "")
}

/** Place a command's arguments at `$ARGUMENTS`, or append them when it names no place. */
export function renderCommand(body, args) {
  const text = (args ?? "").trim()
  if (body.includes("$ARGUMENTS")) return body.replaceAll("$ARGUMENTS", text)
  return text ? `${body}\n\n${text}` : body
}

/** Resolve a path to its real path, joining the segments of a path that does not exist yet. */
function realPathOf(file) {
  const missing = []
  let current = path.resolve(file)
  while (!existsSync(current)) {
    const parent = path.dirname(current)
    if (parent === current) break
    missing.unshift(path.basename(current))
    current = parent
  }
  return path.join(realpathSync(current), ...missing)
}

/** Report whether Git ignores a real path in the repository that contains it. */
async function gitIgnored(file) {
  let directory = file
  while (!(existsSync(directory) && statSync(directory).isDirectory())) {
    const parent = path.dirname(directory)
    if (parent === directory) return false
    directory = parent
  }
  try {
    await run("git", ["check-ignore", "-q", "--", file], { cwd: directory })
    return true
  } catch {
    // Exit 1 means Git does not ignore the path, and a failed lookup is no reason to spare it.
    return false
  }
}

/**
 * Return the workflow workspace root: the checkout's parent when that directory holds `project.git`
 * and the checkout's Git common dir is that repository, otherwise the checkout's own real path.
 */
export async function workflowWorkspace(workflow) {
  const checkout = realPathOf(workflow)
  const parent = path.dirname(checkout)
  const project = path.join(parent, "project.git")
  if (!existsSync(project)) return checkout
  try {
    const { stdout } = await run("git", ["-C", checkout, "rev-parse", "--git-common-dir"])
    return realPathOf(path.resolve(checkout, stdout.trim())) === realPathOf(project) ? parent : checkout
  } catch {
    return checkout
  }
}

/**
 * Report whether an edit target is workflow material: the workspace's own bootstrap and instruction
 * tree, or a file of the workflow workspace except `PLANS/` and the files Git ignores.
 */
export async function isWorkflowPath(file, workspace, workflowRoot, root = workspace) {
  const target = path.resolve(file)
  const real = realPathOf(target)
  const workspaceMaterial = (base, candidate) => {
    const relative = path.relative(base, candidate).split(path.sep)
    if (relative.length === 1 && relative[0] === "AGENTS.md") return true
    return relative[0] === "AGENT-INSTRUCTIONS" && relative.length > 1 && !WORKING_STATE.test(relative[1])
  }
  if ([workspace, root].some((base) => workspaceMaterial(base, target) || workspaceMaterial(base, real))) return true
  if (!isPathPrefix(pathSegments(workflowRoot), pathSegments(real))) return false
  const relative = path.relative(workflowRoot, real).split(path.sep)
  if (relative[0] === "AGENT-INSTRUCTIONS" && relative[1] === "PLANS") return false
  return !(await gitIgnored(real))
}

/** Read every workflow skill: its front matter, guidance and source file. */
function readSkills(workflow) {
  const root = path.join(workflow, "skills")
  return readdirSync(root, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => {
      const file = path.join(root, entry.name, "SKILL.md")
      const { fields, body } = parseFrontmatter(readFileSync(file, "utf8"), file)
      if (!fields.name || !fields.description || !fields.source) {
        throw new Error(`${file}: front matter needs name, description and source`)
      }
      return { id: entry.name, file, ...fields, body, sourceFile: path.join(workflow, fields.source) }
    })
}

/** Report whether a message loaded a skill, as an attachment or a completed tool call. */
function loadsSkill(message, id) {
  if (message.type === "skill") return message.skill === id
  if (message.type !== "assistant") return false
  return (message.content ?? []).some(
    (part) =>
      part.type === "tool" &&
      part.name === "skill" &&
      part.state?.status === "completed" &&
      part.state.input?.id === id,
  )
}

/** Return a skill's guidance followed by its source file's text. */
function skillContent(skill) {
  const source = readFileSync(skill.sourceFile, "utf8").trim()
  return `${skill.body}\n\n<!-- skill-source: ${skill.source} -->\n${source}`
}

/**
 * Resolve one binding entry to its injected text, relative to the workspace.
 *
 * A path containing `{plan}` names a file of the session's plan; a session without a plan skips it.
 */
function loadEntry(workspace, entry, plan = null) {
  if (entry.file.includes("{plan}") && !plan) return null
  const file = path.resolve(workspace, entry.file.replaceAll("{plan}", plan))
  if (!existsSync(file)) {
    if (entry.optional) return null
    throw new Error(`bindings: ${entry.file} is missing in ${workspace}`)
  }
  const text = readFileSync(file, "utf8")
  // An emptied slot is one the workspace does not use; it has no sections to select.
  if (!text.trim()) return null
  if (!entry.sections) return text.trim()
  return selectSections(text, entry.sections, file)
}

/** Every tracked or untracked file under the workspace's plan folder, as repository paths. */
function planTree(root) {
  const files = new Set()
  const walk = (directory, prefix) => {
    if (!existsSync(directory)) return
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const relative = `${prefix}/${entry.name}`
      if (entry.isDirectory()) walk(path.join(directory, entry.name), relative)
      else if (entry.isFile()) files.add(relative)
    }
  }
  walk(path.join(root, "AGENT-INSTRUCTIONS", "PLANS"), "AGENT-INSTRUCTIONS/PLANS")
  return files
}

/** The files under the plan folder at Git HEAD; an unborn HEAD holds none. */
function headPlanTree(root) {
  try {
    execFileSync("git", ["-C", root, "rev-parse", "--verify", "-q", "HEAD"], { stdio: "ignore" })
  } catch {
    return new Set()
  }
  const output = execFileSync("git", ["-C", root, "ls-tree", "-r", "--name-only", "HEAD", "--", "AGENT-INSTRUCTIONS/PLANS"], {
    encoding: "utf8",
  })
  return new Set(output.split("\n").filter(Boolean))
}

/**
 * The plan and phase transitions between Git HEAD and the working tree.
 *
 * A plan folder added, a plan folder archived, a phase file added and a phase file moved to
 * `done/` each force a root commit. Comparing with HEAD keeps the trigger after a service restart.
 */
function planTransitions(root) {
  const head = headPlanTree(root)
  const work = planTree(root)
  const planName = (file) => /^AGENT-INSTRUCTIONS\/PLANS\/([^/]+)\//.exec(file)?.[1] ?? null
  const planNames = (files) =>
    new Set([...files].map(planName).filter((name) => name && name !== "archive" && name !== "shared"))
  const headPlans = planNames(head)
  const workPlans = planNames(work)
  const phaseName = (file) => /^AGENT-INSTRUCTIONS\/PLANS\/([^/]+)\/phases\/([^/]+)\.md$/.exec(file)
  const doneName = (file) => /^AGENT-INSTRUCTIONS\/PLANS\/([^/]+)\/phases\/done\/([^/]+)\.md$/.exec(file)
  const phases = (files) => {
    const result = new Set()
    for (const file of files) {
      const match = phaseName(file)
      if (match && match[1] !== "archive" && match[1] !== "shared") result.add(`${match[1]}/${match[2]}`)
    }
    return result
  }
  const done = (files) => {
    const result = new Set()
    for (const file of files) {
      const match = doneName(file)
      if (match && match[1] !== "archive" && match[1] !== "shared") result.add(`${match[1]}/${match[2]}`)
    }
    return result
  }
  const transitions = []
  if ([...workPlans].some((name) => !headPlans.has(name))) transitions.push("plan creation")
  if ([...headPlans].some((name) => !workPlans.has(name) && work.has(`AGENT-INSTRUCTIONS/PLANS/archive/${name}/full-plan.md`))) {
    transitions.push("plan closure")
  }
  const headPhases = phases(head)
  const workPhases = phases(work)
  if ([...workPhases].some((phase) => !headPhases.has(phase))) transitions.push("phase creation")
  const workDone = done(work)
  if ([...headPhases].some((phase) => !workPhases.has(phase) && workDone.has(phase))) transitions.push("phase compaction")
  return transitions
}

/**
 * Commit every change in the workspace root, which keeps the plans' history.
 *
 * Returns whether a commit was made. The root's own `.gitignore` keeps the project repository,
 * the worktrees and the workflow links out.
 */
export async function commitRoot(root, message) {
  await run("git", ["-C", root, "add", "-A"])
  try {
    await run("git", ["-C", root, "diff", "--cached", "--quiet"])
    return false
  } catch (error) {
    // `diff --quiet` exits 1 when something is staged; anything else is a real failure.
    if (error.code !== 1) throw error
  }
  await run("git", ["-C", root, "commit", "-q", "-m", message])
  return true
}

/**
 * Process-wide state that a reloaded build must find and read safely.
 *
 * OpenCode reloads this plugin whenever its files change, and the state below outlives that
 * reload. A previous load may have stored a shape this code cannot read, so every field is
 * validated: a field with the wrong shape is replaced, and the injection snapshots are adopted
 * whenever they validate, because dropping them would rebuild every running session's prompt.
 */
function processState() {
  const previous = globalThis[STATE_KEY]
  const usable = previous?.version === STATE_VERSION
  const next = {
    version: STATE_VERSION,
    roles: usable && previous.roles instanceof Map ? previous.roles : new Map(),
    workflowSkills: usable && previous.workflowSkills instanceof Set ? previous.workflowSkills : new Set(),
    docsSkills: usable && previous.docsSkills instanceof Set ? previous.docsSkills : new Set(),
    humanizedRuns: usable && previous.humanizedRuns instanceof Set ? previous.humanizedRuns : new Set(),
    injections: previous?.injections instanceof Map ? previous.injections : new Map(),
    commits: previous?.commits instanceof Map ? previous.commits : new Map(),
    rounds: previous?.rounds instanceof Map ? previous.rounds : new Map(),
  }
  globalThis[STATE_KEY] = next
  return next
}

export default {
  id: "workflow",

  async setup(ctx) {
    if (typeof ctx?.session?.hook !== "function" || typeof ctx?.tool?.transform !== "function") return

    const bindingsFile = ctx.options?.bindings ?? path.join(PLUGIN_DIR, "bindings.json")
    const defaultFile = ctx.options?.defaults ?? path.join(PLUGIN_DIR, "bindings.default.json")
    const workflow = ctx.options?.workflow ?? WORKFLOW_DIR
    const workflowRoot = await workflowWorkspace(workflow)
    const logFile = ctx.options?.logFile

    const log = (line) => {
      if (!logFile) return
      try {
        writeFileSync(logFile, `${new Date().toISOString()} workflow: ${line}\n`, { flag: "a" })
      } catch {
        // A failed log write has no other channel to report through.
      }
    }

    // The local file holds the governed workspaces and optional overrides. Both files are read on
    // each change so a workspace that `setup-workspace.py` adds while the service runs takes effect.
    const stampOf = (file) => {
      try {
        const stat = statSync(file)
        return `${stat.mtimeMs}:${stat.size}`
      } catch {
        return "missing"
      }
    }
    let cached = null
    const settings = () => {
      const stamp = `${stampOf(defaultFile)}|${stampOf(bindingsFile)}`
      if (cached?.stamp === stamp) return cached
      const defaults = readJson(defaultFile)
      const local = readBindings(bindingsFile)
      cached = {
        stamp,
        workspaces: (local.workspaces ?? []).map(pathSegments),
        agents: { ...(defaults.agents ?? {}), ...(local.agents ?? {}) },
        roles: { ...(defaults.roles ?? {}), ...(local.roles ?? {}) },
      }
      return cached
    }

    const state = processState()
    const roles = state.roles
    const workflowSkillLoaded = state.workflowSkills
    const docsLoaded = state.docsSkills
    const humanizedRuns = state.humanizedRuns
    const injections = state.injections

    // Read on every call: a session can move to another directory, and a cached directory would
    // keep applying the old workspace's rules and edit guard.
    const workspaceOf = async (sessionID) => {
      const info = await ctx.session.get({ sessionID })
      return info?.location?.directory ?? ""
    }

    const governs = (directory) => {
      const target = pathSegments(directory)
      return settings().workspaces.some((prefix) => isPathPrefix(prefix, target))
    }

    // A workflow command marks its session's role durably, preserving those files across a restart.
    // The shadow-orchestrator plugin marks the working session it registers from; that session is a
    // shadow implementer.
    const roleOf = async (sessionID) => {
      if (roles.has(sessionID)) return roles.get(sessionID)
      const stored = await ctx.storage.get(`role/${sessionID}`)
      const role =
        typeof stored === "string"
          ? stored
          : (await ctx.session.get({ sessionID }))?.metadata?.shadowWorkingSession
            ? SHADOW_IMPLEMENTER
            : undefined
      if (role) roles.set(sessionID, role)
      return role
    }

    // A result for the person, shown as a toast by the terminal showing the session. Written into the
    // session instead, it would stay in the model's context.
    let rpc
    const notify = async (sessionID, message) => {
      if (rpc?.events?.emit) await rpc.events.emit("notice", { sessionID, message })
      else log(`no terminal to show the notice for ${sessionID}: ${message}`)
    }

    /** Wrap a command's execute so its failure reaches the person as a toast instead of a thrown error. */
    const commandFailure = (name, execute) => async (input) => {
      try {
        return await execute(input)
      } catch (error) {
        await notify(input.sessionID, `/${name} failed: ${error.message}`)
        return undefined
      }
    }

    // A shadow implementer edits only after the person's approval word, which lasts until their next
    // message. A plugin's prompt carries metadata and is not the person's message.
    const approvalKey = (sessionID) => `approval/${sessionID}`
    await ctx.session.hook("prompt", async (event) => {
      if (event.metadata && Object.keys(event.metadata).length) return
      if ((await roleOf(event.sessionID)) !== SHADOW_IMPLEMENTER) return
      const root = rootOf(await workspaceOf(event.sessionID))
      if (!root) return
      if (approves(event.prompt.text, readSettings(root).approval_gate.words)) {
        await ctx.storage.set(approvalKey(event.sessionID), true)
        await notify(event.sessionID, "Edits approved until your next message. /approval-cancel withdraws the approval.")
      } else {
        await ctx.storage.remove(approvalKey(event.sessionID))
      }
    })

    // The shadow implementer a session works for, itself or an ancestor, while its edits wait for
    // approval; null when no gate applies.
    const unapprovedImplementer = async (sessionID) => {
      for (let current = sessionID; current; ) {
        if ((await roleOf(current)) === SHADOW_IMPLEMENTER) {
          return (await ctx.storage.get(approvalKey(current))) === true ? null : current
        }
        current = (await ctx.session.get({ sessionID: current }))?.parentID
      }
      return null
    }
    const GATE_MESSAGE =
      "Edits wait for the user's approval. Stop and tell the user, in plain English without jargon: " +
      "the cause of the problem, how you understand what they want and the end state they want, and " +
      "how you plan to fix it. Ask about anything unclear. Then wait: the user approves with one of " +
      "the words "
    // A blocked edit or write outside the scratch directory, or a blocked shell command; null when allowed.
    const gateRefusal = async (event, directory) => {
      const isEdit = EDIT_ACTIONS.has(event.action)
      if (!isEdit && event.action !== "shell") return null
      if (!(await unapprovedImplementer(event.sessionID))) return null
      const root = rootOf(directory)
      if (!root) return null
      const gate = readSettings(root).approval_gate
      const words = gate.words.map((word) => `"${word}"`).join(" or ")
      if (isEdit) {
        const outside = event.resources.some((file) => !isPathPrefix(pathSegments(gate.scratch), pathSegments(path.resolve(directory, file))))
        return outside ? `${GATE_MESSAGE}${words}. Scratch files for probing may go in ${gate.scratch}.` : null
      }
      const blocked = event.resources.some((command) => gate.shell.some((pattern) => new RegExp(pattern).test(command)))
      return blocked ? `${GATE_MESSAGE}${words}. This command changes the work, so it waits too.` : null
    }

    // The skill registry changes on `/workflow-reload` only: a source edit alone would change the
    // system prompt and void the cache. A malformed skill fails that reload, not the plugin load.
    await ctx.session.hook("context", async (event) => {
      const directory = await workspaceOf(event.sessionID)
      if (!directory || !governs(directory)) return
      const role = await roleOf(event.sessionID)
      // The tool list is built per request; hide the tools this agent and role do not use.
      if (event.tools) {
        const root = rootOf(directory)
        const hidden = event.agent === "build" ? hiddenBuildTools(role) : root ? hiddenToolsForAgent(root, event.agent) : new Set()
        for (const name of Object.keys(event.tools)) {
          if (name.startsWith("tester_browser_") && event.agent !== "user-tester") delete event.tools[name]
          else if (hidden.has(name)) delete event.tools[name]
        }
      }
      const key = `${event.sessionID}|${directory}|${event.agent}|${role ?? ""}`
      let parts = injections.get(key)
      if (!parts) {
        parts = []
        const plan = planOf(directory)
        for (const entry of entriesFor(settings(), event.agent, role)) {
          const text = loadEntry(directory, entry, plan)
          const source = plan ? entry.file.replaceAll("{plan}", plan) : entry.file
          if (text && text.trim()) parts.push({ type: "text", text: `<!-- role-context: ${source} -->\n${text}` })
        }
        injections.set(key, parts)
      }
      if (parts.length) event.system.push(...parts)
    })

    // Hold edits to workflow material until the session has loaded the `my-workflow` skill, and
    // documentation edits until it has loaded `documentation-style` and run the humanizer tool.
    const hasSkill = async (sessionID, id, loaded) => {
      if (loaded.has(sessionID)) return true
      const messages = await ctx.session.context({ sessionID })
      const found = messages.some((message) => loadsSkill(message, id))
      if (found) loaded.add(sessionID)
      return found
    }
    const hasWorkflowSkill = (sessionID) => hasSkill(sessionID, WORKFLOW_SKILL, workflowSkillLoaded)
    const hasDocsSkill = (sessionID) => hasSkill(sessionID, DOCS_SKILL, docsLoaded)
    const hasRunHumanized = async (sessionID) => {
      if (humanizedRuns.has(sessionID)) return true
      const messages = await ctx.session.context({ sessionID })
      const found = messages.some(
        (message) =>
          message.type === "assistant" &&
          (message.content ?? []).some(
            (part) =>
              part.type === "tool" &&
              SHELL_TOOLS.has(part.name) &&
              part.state?.status === "completed" &&
              typeof part.state.input?.command === "string" &&
              runsHumanized(part.state.input.command),
          ),
      )
      if (found) humanizedRuns.add(sessionID)
      return found
    }
    // A role whose injected rules already carry the documentation style guide reads it every turn.
    const hasStyleGuide = (agent, role) =>
      entriesFor(settings(), agent, role).some((entry) => entry.file === STYLE_GUIDE_FILE)

    // A humanizer starts only on a clean checkout, so every change during its run is its own.
    await ctx.tool.hook("execute.before", async (event) => {
      if (!SUBAGENT_TOOLS.has(event.tool) || event.input?.agent !== HUMANIZER_AGENT) return
      const directory = await workspaceOf(event.sessionID)
      if (!directory) return
      const { stdout } = await run("git", ["-C", directory, "status", "--porcelain"])
      if (!stdout.trim()) return
      throw new Error(
        `the ${HUMANIZER_AGENT} starts in a clean checkout; commit the changes in ${directory} first, then start it again.`,
      )
    })

    await ctx.permission.hook("evaluate", async (event) => {
      // A user tester starts only from the user's `/user-test` command. The plain subagent tool,
      // `subagent_foreground` and Code Mode all reach a child through this permission service.
      if (event.action === "subagent" && event.resources.includes("user-tester")) {
        const directory = await workspaceOf(event.sessionID)
        if (!directory || !governs(directory)) return
        event.effect = "deny"
        event.message =
          "A user tester starts only from the user's `/user-test` command. No agent starts one as a subagent."
        return
      }
      if (EDIT_ACTIONS.has(event.action) || event.action === "shell") {
        const directory = await workspaceOf(event.sessionID)
        const refusal = directory && governs(directory) ? await gateRefusal(event, directory) : null
        if (refusal) {
          event.effect = "deny"
          event.message = refusal
          return
        }
      }
      if (EDIT_ACTIONS.has(event.action)) {
        const directory = await workspaceOf(event.sessionID)
        if (!directory || !governs(directory)) return
        const root = rootOf(directory) ?? directory
        const files = event.resources.map((file) => path.resolve(directory, file))
        let held = false
        for (const file of files) {
          if (await isWorkflowPath(file, directory, workflowRoot, root)) {
            held = true
            break
          }
        }
        if (held && !(await hasWorkflowSkill(event.sessionID))) {
          event.effect = "deny"
          event.message =
            `Load the \`${WORKFLOW_SKILL}\` skill before editing workflow material, then retry this edit. ` +
            "It says what is shared, what the workspace owns and how workflow changes are made."
          return
        }
        const docsRoot = readSettings(root).docs_root
        const docsFiles = files.filter((file) => insideDocs(file, directory, docsRoot))
        if (!docsFiles.length) return
        const agent = event.agent ?? (await ctx.session.get({ sessionID: event.sessionID }))?.agent
        if (agent === HUMANIZER_AGENT) return
        const role = await roleOf(event.sessionID)
        const needsSkill = !hasStyleGuide(agent, role) && !(await hasDocsSkill(event.sessionID))
        const needsTool = !(await hasRunHumanized(event.sessionID))
        if (!needsSkill && !needsTool) return
        event.effect = "deny"
        event.message = docsRefusal(docsFiles[0], needsSkill, needsTool)
        return
      }
      if (event.action !== "shell") return
      const directory = await workspaceOf(event.sessionID)
      if (!directory || !governs(directory)) return
      // A rename over a symlink detaches the workspace from the workflow while the text looks right.
      // The tracked tree's new name is reached by a target that resolves into it.
      const instructionTree = path.join(workflow, "instructions")
      const instructionTarget = (target) => {
        const file = path.resolve(directory, target)
        return (
          INSTRUCTION_FILE.test(target) ||
          isPathPrefix(pathSegments(instructionTree), pathSegments(file)) ||
          isPathPrefix(pathSegments(realPathOf(instructionTree)), pathSegments(realPathOf(file)))
        )
      }
      for (const command of event.resources) {
        const instruction = writesPath(command, instructionTarget)
        if (instruction) {
          event.effect = "deny"
          // Name the missing skill so the retry does not need a second refusal.
          const skill = (await hasWorkflowSkill(event.sessionID))
            ? `The \`${WORKFLOW_SKILL}\` skill says what is shared, what the workspace owns and how workflow changes are made. `
            : `Load the \`${WORKFLOW_SKILL}\` skill first; it says what is shared, what the workspace owns and how workflow changes are made, and the edit tool holds workflow-material edits until it is loaded. `
          event.message =
            "Write workflow instruction files with the edit tool, not the shell. " +
            skill +
            "Then retry with the edit tool. " +
            "The shared text is delivered as symlinks that a shell writer can replace with a regular " +
            "file. Plan folders, with their scope and handoff, and product code are not restricted."
          continue
        }
        const root = rootOf(directory) ?? directory
        const docsRoot = readSettings(root).docs_root
        const target = writesPath(command, (candidate) => insideDocs(candidate, directory, docsRoot))
        if (!target) continue
        const agent = event.agent ?? (await ctx.session.get({ sessionID: event.sessionID }))?.agent
        if (agent === HUMANIZER_AGENT) continue
        const role = await roleOf(event.sessionID)
        const needsSkill = !hasStyleGuide(agent, role) && !(await hasDocsSkill(event.sessionID))
        const needsTool = !(await hasRunHumanized(event.sessionID))
        if (!needsSkill && !needsTool) continue
        event.effect = "deny"
        event.message = docsRefusal(target, needsSkill, needsTool)
      }
    })

    const location = ctx.location?.directory ?? ""

    // Every plugin instance receives every session's events, so each counts only the sessions in its
    // own location. The root is committed on every Nth round that changed it, and at once when the
    // round crosses a plan or phase transition. Commits to one root run one at a time, since
    // worktrees share the root; the count is per root for the same reason.
    const commits = state.commits
    const rounds = state.rounds
    const recordRound = async (sessionID) => {
      const directory = await workspaceOf(sessionID)
      if (directory !== location || !governs(directory)) return
      const root = rootOf(directory)
      if (!root) return
      const { stdout } = await run("git", ["-C", root, "status", "--porcelain"])
      if (!stdout.trim()) return
      const transitions = planTransitions(root)
      const count = (rounds.get(root) ?? 0) + 1
      if (!transitions.length && count < readSettings(root).commit_every_rounds) {
        rounds.set(root, count)
        return
      }
      rounds.set(root, 0)
      const info = await ctx.session.get({ sessionID })
      const title = info?.title || sessionID
      const detail = transitions.length ? ` (${transitions.join(", ")})` : ""
      const message =
        count === 1 ? `Record a round of ${title}${detail}` : `Record ${count} rounds, the last of ${title}${detail}`
      const previous = commits.get(root) ?? Promise.resolve()
      const next = previous.then(() => commitRoot(root, message))
      // The chain only orders commits; this round's failure is reported through `await next`.
      commits.set(root, next.catch(() => {}))
      if (await next) log(`committed ${root}: ${message}`)
    }
    // A humanizer's round end records every paragraph of the Markdown it changed, whatever tool it
    // used. The checkout is clean when the run starts, so each change is its own.
    const recordHumanized = async (sessionID) => {
      const session = await ctx.session.get({ sessionID })
      if (session?.agent !== HUMANIZER_AGENT) return
      const directory = session?.location?.directory
      if (!directory || directory !== location) return
      const root = rootOf(directory)
      if (!root) return
      if (recordMarkdown(root, directory, readSettings(root).docs_root)) log(`recorded humanized Markdown in ${root}`)
    }
    const controller = new AbortController()
    if (location && typeof ctx.event?.subscribe === "function") {
      ;(async () => {
        for await (const event of ctx.event.subscribe({ types: ROUND_ENDS, signal: controller.signal })) {
          const { sessionID } = event.data
          // The record is written before the root commit stages it.
          await recordHumanized(sessionID).catch((error) => log(`humanized record failed: ${error.message}`))
          recordRound(sessionID).catch((error) => log(`root commit failed: ${error.message}`))
        }
      })().catch((error) => {
        if (!controller.signal.aborted) log(`event stream ended: ${error.message}`)
      })
    }

    await ctx.skill.transform((editor) => {
      if (!location || !governs(location)) return
      for (const skill of readSkills(workflow)) {
        editor.add({
          id: skill.id,
          name: skill.name,
          description: skill.description,
          path: skill.file,
          content: skillContent(skill),
        })
      }
    })

    // `/plan-new` and `/shadow-plan`, typed in the terminal UI, create a plan; the method answers
    // with a message, because a thrown error reaches the terminal UI without its text. A shadow plan
    // also opens the user's working session in its worktree, where they register the shadow.
    let clearNotice = null
    if (typeof ctx.rpc?.register === "function") {
      rpc = await ctx.rpc.register(Workflow, {
        planNew: async ({ directory, name, kind = "plan" }) => {
          const command = kind === "shadow" ? "shadow-plan" : "plan-new"
          try {
            const root = rootOf(directory)
            if (!root || !governs(directory)) throw new Error(`${directory} is not in a workspace`)
            // Read before anything is created, so a missing model leaves no half-made plan.
            const model = kind === "shadow" ? sessionModel(root, SHADOW_IMPLEMENTER) : null
            const created = await createPlan(root, name.trim(), workflow, kind)
            await commitRoot(root, `Create plan ${name.trim()}`)
            log(`${kind} ${name} created in ${created.worktree}`)
            const made = `branch ${name} from ${created.integration}, worktree ${created.worktree}`
            if (kind !== "shadow") return { message: `Created plan ${name}: ${made}. Start it with /plan ${name}.` }
            const session = await ctx.session.create({ title: `Shadow ${name}`, agent: "build", model, location: { directory: created.worktree } })
            if (!session?.id) throw new Error(`created ${made}, but its working session was not created`)
            await setRole(session.id, SHADOW_IMPLEMENTER)
            return { message: `Created shadow plan ${name}: ${made}. Run /shadow-register in its new session.`, sessionID: session.id }
          } catch (error) {
            return { message: `/${command} failed: ${error.message}` }
          }
        },
      })
      if (rpc?.events?.emit) {
        clearNotice = setWorkflowNotice(location, (sessionID, message) => rpc.events.emit("notice", { sessionID, message }))
      }
    }

    /**
     * Move a session that runs a `worktree: plan` command into its plan's worktree, before any
     * rule is injected or the command body is submitted. A session already in a plan's worktree
     * stays; in the root, the first word of the arguments names the plan, and without it the
     * terminal UI offers the plans. Returns the arguments left for the body, or null to stop.
     */
    // The plan a command names, or null after offering the picker.
    const choosePlan = async (sessionID, text, command) => {
      const root = rootOf(await workspaceOf(sessionID))
      const [, name, rest] = /^\s*(\S*)\s*([\s\S]*)$/.exec(text ?? "")
      if (!name) {
        const plans = listPlans(root)
        if (!plans.length) throw new Error("this workspace has no plan yet; create one with /plan-new")
        if (rpc?.events?.emit) await rpc.events.emit("pickPlan", { sessionID, plans, action: command })
        return null
      }
      const worktree = path.join(root, name)
      if (!listPlans(root).includes(name) || !existsSync(worktree) || planOf(worktree) !== name) {
        throw new Error(`${name} is not a plan with its own worktree; create it with /plan-new`)
      }
      return { name, rest, worktree }
    }
    // Where a command runs: in this session when it is already in a plan's worktree, otherwise in
    // a new session in the chosen plan's worktree. From the integration worktree, `/release` is a
    // hotfix with no plan. A picker returns null.
    const commandTarget = async (sessionID, text, command) => {
      const session = await ctx.session.get({ sessionID })
      if (session?.agent === COORDINATOR_AGENT) throw new Error(`the coordinator cannot run /${command}; open a plan's worktree session`)
      // The shadow-orchestrator plugin marks its session; it keeps its own role.
      if (session?.metadata?.shadowOrchestrator) throw new Error(`a shadow orchestrator cannot run /${command}; open a new chat for it`)
      const existing = await roleOf(sessionID)
      if (existing) throw new Error(`this session already runs the ${existing} role; open a new chat for /${command}`)
      const directory = await workspaceOf(sessionID)
      const root = rootOf(directory)
      if (!root) throw new Error("this session is not in a workspace")
      if (planOf(directory)) return { directory, args: text, here: true }
      const atRoot = path.resolve(directory) === path.resolve(root)
      const atIntegration = branchOf(directory) === readSettings(root).integration
      if (command === "release" && atIntegration) return { directory, args: text, here: false, hotfix: true }
      if (!atRoot && !atIntegration) throw new Error(`run /${command} from the workspace root, the integration worktree or a plan's worktree`)
      const plan = await choosePlan(sessionID, text, command)
      return plan && { directory: plan.worktree, args: plan.rest, here: false }
    }
    // The role is kept in the plugin's storage for injection and on the session's metadata so the
    // coordinator plugin can tell a plan orchestrator from a release session.
    const setRole = async (sessionID, role) => {
      await ctx.storage.set(`role/${sessionID}`, role)
      roles.set(sessionID, role)
      const session = await ctx.session.get({ sessionID })
      await ctx.session.update({ sessionID, metadata: { ...(session?.metadata ?? {}), workflowRole: role } })
    }
    // A command typed in the root or the integration worktree starts its own session there, so the
    // chat it was typed in keeps its own role and directory. The new session runs on the model the
    // workspace names for the role.
    const startSession = async (sourceID, role, target, body, delivery) => {
      const source = await ctx.session.get({ sessionID: sourceID })
      const model = sessionModel(rootOf(target.directory), role)
      const title = target.hotfix ? "Release hotfix" : `${role === "plan" ? "Plan" : "Release"} ${path.basename(target.directory)}`
      const created = await ctx.session.create({
        title,
        agent: source?.agent ?? "build",
        model,
        location: { directory: target.directory },
      })
      const sessionID = created?.id
      if (!sessionID) throw new Error("the new session was not created")
      await setRole(sessionID, role)
      await ctx.session.prompt({ sessionID, text: renderCommand(body, target.args), delivery })
      log(`started ${role} in ${target.directory} as ${sessionID}`)
      if (rpc?.events?.emit) await rpc.events.emit("started", { sessionID, from: sourceID })
      return sessionID
    }

    // Register the orchestrator commands from their prompt files.
    await ctx.command.transform((editor) => {
      if (!location || !governs(location)) return
      const root = path.join(workflow, "commands")
      for (const name of readdirSync(root).filter((file) => file.endsWith(".md"))) {
        const file = path.join(root, name)
        const command = name.slice(0, -".md".length)
        const { fields } = parseFrontmatter(readFileSync(file, "utf8"), file)
        editor.add({
          name: command,
          description: fields.description,
          execute: commandFailure(command, async ({ sessionID, prompt, delivery }) => {
            const { body, fields } = parseFrontmatter(readFileSync(file, "utf8"), file)
            if (fields.worktree !== "plan") {
              const existing = await roleOf(sessionID)
              if (existing) throw new Error(`this session already runs the ${existing} role; open a new chat for /${command}`)
              await setRole(sessionID, command)
              await ctx.session.prompt({ ...prompt, sessionID, text: renderCommand(body, prompt.text), delivery })
              return
            }
            const target = await commandTarget(sessionID, prompt.text, command)
            if (!target) return
            if (target.here) {
              await setRole(sessionID, command)
              log(`role ${command} for ${sessionID}`)
              await ctx.session.prompt({ sessionID, text: renderCommand(body, target.args), delivery })
            } else {
              await startSession(sessionID, command, target, body, delivery)
            }
          }),
        })
      }
      // Apply a batch of edits once: both actions change the system prompt and void its cache.
      editor.add({
        name: "workflow-reload",
        description: "Apply workflow instruction edits from disk now, instead of on the next session.",
        // Only the invoking session's injected snapshot is dropped. The skill reload applies to
        // every session, because the skill registry is shared.
        execute: commandFailure("workflow-reload", async ({ sessionID }) => {
          for (const key of injections.keys()) if (key.startsWith(`${sessionID}|`)) injections.delete(key)
          await ctx.skill.reload()
          log(`injection reloaded for ${sessionID}; skills reloaded`)
          await notify(sessionID, "Workflow instructions and skills reloaded for this session.")
        }),
      })
      editor.add({
        name: "approval-cancel",
        description: "Withdraw the approval word you gave this shadow implementer session.",
        execute: commandFailure("approval-cancel", async ({ sessionID }) => {
          if ((await roleOf(sessionID)) !== SHADOW_IMPLEMENTER) {
            await notify(sessionID, "This session is not a shadow implementer; it has no approval to withdraw.")
            return
          }
          await ctx.storage.remove(approvalKey(sessionID))
          await notify(sessionID, "Approval withdrawn. Edits wait for your next approval word.")
        }),
      })
      editor.add({
        name: "humanize",
        description: "Record one documentation file as fully humanized, without starting an agent.",
        execute: commandFailure("humanize", async ({ sessionID, prompt }) => {
          const text = (prompt?.text ?? "").trim()
          if (!text) {
            await notify(sessionID, "usage: /humanize <docs file>")
            return
          }
          const directory = await workspaceOf(sessionID)
          const root = rootOf(directory)
          if (!root) throw new Error("this session is not in a workspace")
          const workspaceSettings = readSettings(root)
          const absolute = path.resolve(directory, text)
          if (!insideDocs(absolute, directory, workspaceSettings.docs_root)) {
            throw new Error(`${text} is outside the documentation root ${workspaceSettings.docs_root}`)
          }
          if (!absolute.endsWith(".md")) throw new Error(`${text} is not a Markdown file`)
          if (!existsSync(absolute)) throw new Error(`${text} does not exist`)
          const key = path.relative(directory, absolute).split(path.sep).join("/")
          const record = readRecord(root)
          const hashes = paragraphs(readFileSync(absolute, "utf8")).map((block) => paragraphHash(block.text))
          record[key] = unionHashes(record[key] ?? [], hashes)
          writeRecord(root, record)
          log(`humanized ${key}`)
          await notify(sessionID, `Recorded ${key} as fully humanized.`)
        }),
      })
    })

    await ctx.tool.transform((editor) => {
      editor.add({
        name: "phase_new",
        description:
          "Create one phase document from the repository's phase template, with every required section present.",
        input: {
          type: "object",
          properties: {
            plan: { type: "string", description: "Plan slug under AGENT-INSTRUCTIONS/PLANS/." },
            id: { type: "string", description: "Phase id, for example P3 or S1-R2." },
            title: { type: "string", description: "Short phase title." },
            kind: {
              type: "string",
              enum: ["product", "experiment"],
              description: "Skeleton to use. Defaults to product.",
            },
          },
          required: ["plan", "id", "title"],
          additionalProperties: false,
        },
        // A direct tool: the planning sessions that use it have no Code Mode `execute`.
        options: { codemode: false },
        execute: async (input, context) => {
          const directory = await workspaceOf(context.sessionID)
          if (!governs(directory)) throw new Error("this workspace has no workflow bindings")
          const segment = (name, value) => {
            if (typeof value !== "string" || !value || value === "." || value === ".." || /[/\\]/.test(value)) {
              throw new Error(`"${name}" must be one path segment, not "${value}"`)
            }
          }
          segment("plan", input.plan)
          segment("id", input.id)
          const planFile = path.join(directory, "AGENT-INSTRUCTIONS", "PLANS", input.plan, "full-plan.md")
          if (!existsSync(planFile)) {
            throw new Error(`${input.plan} has no plan folder: ${path.relative(directory, planFile)} is missing`)
          }
          const template = path.join(directory, "AGENT-INSTRUCTIONS", "PLANNING", "phase-template.md")
          const slug = input.title
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "-")
            .replace(/^-|-$/g, "")
          if (!slug) throw new Error(`the title "${input.title}" has no slug; use letters or digits`)
          const target = path.join(
            directory,
            "AGENT-INSTRUCTIONS",
            "PLANS",
            input.plan,
            "phases",
            `${input.id}-${slug}.md`,
          )
          if (existsSync(target)) throw new Error(`${path.relative(directory, target)} already exists`)
          await ctx.permission.assert({
            sessionID: context.sessionID,
            source: { type: "tool", messageID: context.messageID, id: context.id },
            action: "edit",
            resources: [target],
          })
          const body = renderPhase(readFileSync(template, "utf8"), input)
          mkdirSync(path.dirname(target), { recursive: true })
          writeFileSync(target, body)
          log(`phase_new ${path.relative(directory, target)}`)
          return { content: `Created ${path.relative(directory, target)}` }
        },
      })
    })

    return () => {
      controller.abort()
      clearNotice?.()
    }
  },
}
