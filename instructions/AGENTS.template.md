# AGENTS.md - agent bootstrap

This is the workspace's own copy of the workflow's `AGENTS.template.md`. Customize it for this workspace; later changes to the template do not reach this copy.

## The one rule that matters most

*NEVER* blindly trust built infrastructure or documents. This repository is new and
will evolve. If you find a problem during a session, surface it immediately and offer
clean solutions. Never silently defer or ignore a discovered problem.

**Do not tape things together.** Do not get something "just about working" by
hardcoding values, special-casing one input, copy-pasting near-duplicate logic,
catching-and-ignoring errors, fabricating data on fallbacks, or bypassing an existing
abstraction. A clean change that does less is better than a messy change that does
more. If you cannot do it cleanly, **stop and say so** instead of shipping a hack.

Concretely, these are forbidden unless the task explicitly asks for them:

- Hardcoding a model/provider name, API key/URL, a domain value, an identifier, a threshold,
  a limit, or a prompt version to make a code path work. Use validated configuration or
  parameters.
- Adding a second code path that does the same thing a slightly different way. Extend
  or reuse the existing one.
- `try/except: pass` (Python) or `catch {}` (JS) to silence a failure. Fail loudly or
  handle it deliberately.
- Mixing authoritative data with inferred analysis or presenting inferred data as authoritative.
- Faking/mocking real product behavior to make a test or demo pass.

When existing code solves part of the problem, use it. Search before writing.

**Read before you write.** Before editing or calling any file, function, table,
column, route, or import, open and read it. Never invent or guess a name, signature,
or schema from memory. A plan may name a future path that has not been created yet.
Treat such a path as a placeholder, not an existing contract: either create it in an
explicit scoped step or stop and ask. Never fabricate it.

## The Second rule

This is a *HOBBY* project, not a commercial or high-assurance system. Make every planned
feature work correctly for its intended use and *realistic* inputs, but keep robustness
proportional to actual risk. Do NOT recursively chase edge cases, speculative failure
modes, or hypothetical misuse unless a requirement, observed bug, likely data condition,
security boundary, or data-loss risk makes them *ACTUALLY* relevant. **Fail loudly** means errors
must not be swallowed or replaced with fabricated fallback behavior. It does *NOT* mean
every possible failure needs prevention, recovery logic, or a custom error path. An
uncommon unsupported case SHOULD raise a clear error and stop. ALWAYS prefer one simple,
authoritative path over defensive layers, duplicated checks, redundant abstractions, and
fallback branches. Test required behavior, likely boundaries, and regressions rather than
combinatorial theoretical cases. Ask before adding substantial complexity solely for
extra robustness.

## Project sources of truth

The workspace's own sources are named in `AGENT-INSTRUCTIONS/LOCAL/project.md`: the product
overview, the requirements, the repository map, the area documentation and any other file this
workflow treats as product-owned. Read the section a change touches before changing behavior,
and update a source in the same change that makes it wrong.

## Authority

Source, signatures and configuration are authoritative. Inspect the actual tree and source
directly. Agent instructions may point into the workspace's documentation set, and that set never
links to agent material.

## How the workflow reaches you

The workflow's rule files are the source of truth for what agents receive. They are not a reading
list. The workflow plugin delivers them:

- **Injected every request.** Each session receives its role's rules in the system prompt. The main
  chat agent receives the repository rules (`AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md`), the
  workspace's domain invariants and the scope fence. Each subagent receives its own sections, and a
  session started with `/plan` or `/release` also receives that orchestrator's procedure. Pasting a
  command's text does not start its role. Run the command.
- **Skills, on demand.** Procedures that only some work needs are skills whose content is the shared
  text itself: debugging, documentation style, documentation workflow, the root README guide, the
  logo, UI building, plan authoring, phase detailing, phase remediation, user stories, the shadow
  orchestrator and `my-workflow`. Load the matching skill when the work starts.
- **Held edits.** An edit to workflow material (the workflow repository, or a workspace's
  `AGENT-INSTRUCTIONS/` outside `PLANS/` or its `AGENTS.md`) is held until the session has loaded
  the `my-workflow` skill, which says what is shared, what the workspace owns and how a workflow
  change is made.

Working state is read, not injected: the plan named for the work (`AGENT-INSTRUCTIONS/PLANS/`, where
a completed plan moves to `PLANS/archive/`), and the canonical subagents and their allowed use in
`AGENT-INSTRUCTIONS/SUBAGENTS/README.md`. Writing subagents are forbidden except the named agents
and the sanctioned workflows defined there: the serial phase workflow, the release, and the plan's one
`user-story-writer` child.

Each plan works in its own Git worktree, on a branch named after the plan. `AGENT-INSTRUCTIONS/` is
a link to the workspace root, shared by every worktree, and is not part of the project repository:
never stage, commit or move plan files with Git from a worktree. The workflow plugin commits the
root as sessions work. Code edits stay inside the claimed scope of
`AGENT-INSTRUCTIONS/PLANS/<plan>/scope.md`. Documentation and planning edits remain allowed.
`AGENT-INSTRUCTIONS/PLANS/<plan>/handoff.md` is the plan orchestrator's living handoff. Child
agents do not read or edit it.

If a task conflicts with these instructions, stop and ask.

Resume an interrupted or unfinished subagent in its exact session when continuing its authorized
task. A subagent that skipped part of its own workflow is unfinished. No additional user approval is needed for that continuation. Resuming a fully finished
subagent requires explicit user approval. Otherwise use a fresh session for follow-up work.
Preserve user stop instructions, unresolved user-owned decisions, hard invariants and tool
boundaries. Report an actual tool refusal accurately instead of inventing one or silently
substituting a replacement child.
