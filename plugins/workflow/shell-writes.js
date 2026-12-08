// Detect the shell commands that write a path, and the ones that run the humanizer tool.
//
// The workflow plugin holds a shell write to workflow material and to the documentation root, so it
// has to read a command the way the shell would: quoted text stays whole, and a heredoc body is
// data while its substitutions expand.

/** The path of the humanizer tool inside the workspace's instruction tree. */
export const HUMANIZER_TOOL = "AGENT-INSTRUCTIONS/TOOLS/humanized"

// The interpreters whose first argument runs the tool as a script.
const RUNNERS = new Set(["node", "bash", "sh"])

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
export function writesPath(command, matches) {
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
export function runsHumanized(command) {
  for (const segment of segments(command)) {
    const tokens = words(segment)
    let start = 0
    while (start < tokens.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[start])) start += 1
    const [first, second] = tokens.slice(start)
    if (!first) continue
    if (isHumanizerPath(first)) return true
    if (RUNNERS.has(first) && second && isHumanizerPath(second)) return true
  }
  return false
}

/** Report whether a word names the humanizer tool, relative or absolute. */
function isHumanizerPath(word) {
  const clean = word.replace(/\/+$/, "")
  return clean === HUMANIZER_TOOL || clean === `./${HUMANIZER_TOOL}` || clean.endsWith(`/${HUMANIZER_TOOL}`)
}
