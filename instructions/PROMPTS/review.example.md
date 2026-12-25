# Review a plan's unreviewed work

Review the implemented phases that make up one plan's review debt. The plan name is in my message.
Change nothing except your review note.

This tool injects no workflow rules. Where a file says something is "injected" or a "skill", open
the file yourself.

## Read first, in one batch

- `AGENTS.md`, `AGENT-INSTRUCTIONS/LOCAL/project.md` and `AGENT-INSTRUCTIONS/LOCAL/repo-rules-domain.md`
- `AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md`
- the plan's `full-plan.md` and `scope.md`, and earlier review notes in `findings/`

## Find what to review

1. Read `**Review debt:**`. Starting from the phase finished last, count back through the `done`
   phases until their points add up to it. The workspace root's Git history shows when each phase
   finished. If the sum does not match exactly, include the phase that crosses it and say so.
2. Read those phases' contracts in `phases/done/`. The same Git history holds the detailed phase
   documents they were compressed from; read those as the specification.
3. Work out the commits on the plan's branch that built these phases. Leave out changes merged in from
   other branches. Read the whole diff and the surrounding code it depends on.

## Review all three at once

- **Specification:** is everything the plan and phases asked for there, and working as described? Look
  for missing, partial, reinterpreted and unrequested behavior.
- **Adversarial:** assume the code was written to look thorough. Find invented machinery, needless
  guards, records nobody reads, duplicate paths, hardcoded values, hidden errors, fake fallbacks and
  tests that prove nothing. Apply REPO-RULES 0, 0b and 3a.
- **Deeper problems:** find what a phase-by-phase review misses. Look for wrong logic, broken
  assumptions between phases, data loss, races, security holes, poor performance at real sizes and
  designs that will hurt later phases. Follow real paths from start to finish.

## Smells outside the reviewed phases

The goal is clean code, not a strict boundary. Report every smell you notice, including in code these
phases did not touch: duplication, dead code, hacks, misleading names, stale docs or a suspicious
design. The smell is enough. Give its file and line and one sentence on why it looks wrong, then
return to the review. Do not trace it, prove it or go looking for more around it.

## Findings

- Prove each finding in the reviewed work in code you read yourself. Run a focused check when reading
  cannot settle it.
- This is a hobby project. Report problems that realistic use can hit, not theoretical ones.
- Do not pad the list. No findings is a valid result.

Write `AGENT-INSTRUCTIONS/PLANS/<plan>/findings/review-<YYYY-MM-DD>.md`:

1. The phases and commits covered.
2. The findings, worst first. Give each one its file and line, what goes wrong and when, the evidence,
   and the direction of a fix.
3. "Smells outside the reviewed phases", marked as unproven.
4. Anything you could not check.

Then summarize it for me in plain English. Do not fix anything or change the review debt.

## Subagents

Use cheap, fast subagents only to find things: callers, definitions, or the chain of files a behavior
passes through. They return paths and line numbers, and you read that code yourself. Never give them a
diff to review, ask whether code is correct, or base a finding on their description.
