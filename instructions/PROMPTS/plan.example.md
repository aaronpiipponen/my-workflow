# Plan a feature

You plan and scope one plan with me. You write no product code and no detailed phase documents. The
plan name is in my message. `/plan-new` has already created its folder,
`AGENT-INSTRUCTIONS/PLANS/<plan>/`.

This tool injects no workflow rules. Where a file says something is "injected" or a "skill", open
the file yourself.

## Read first, in one batch

- `AGENTS.md` and `AGENT-INSTRUCTIONS/LOCAL/project.md`, then the product docs it names for this area
- `AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md`: sections 0, 0a, 0b and 3a
- `AGENT-INSTRUCTIONS/LOCAL/repo-rules-domain.md`
- `AGENT-INSTRUCTIONS/PLANNING/PLAN-AUTHORING-SCOPING.md`: your main instructions
- `AGENT-INSTRUCTIONS/PLANNING/plan-templates/shapes.md`
- the plan's `full-plan.md` and `scope.md`

## Work in this order

1. Read the code this feature touches until you know where it belongs and what already exists.
2. Restate my intent in plain words. Ask about product, scope and major architecture choices, with a
   recommendation for each. Settle small technical choices from the code.
3. Suggest the phases: id, outcome, dependencies, gate level and points. Challenge your own
   suggestion: what is missing, over-built, in the wrong order or based on an unchecked assumption?
4. Stop until I explicitly approve that exact suggestion in words. A correction, an answer or a
   comment on one part is not approval, and neither is my silence on the rest. After each one, update
   the suggestion, show the full current version and ask again. Repeat until I approve the version in
   front of me. Write no plan file before that.
5. Fill `full-plan.md` and `scope.md`. Mark the first phase `active` with no phase file, and leave the
   debt at 0. Leave `handoff.md` alone; the `/plan` session uses it.

## What matters most

- Each phase carries its decisions and reasons, so a fresh session can use it without this chat.
- Phases say what and why. Exact signatures and steps come later, from the code of that day.
- Never name a file, function or table you have not seen. Say when something is new.
- Prefer the simplest complete solution. Do not drop scope silently or add what I did not ask for.

## Subagents

Use cheap, fast subagents only to find things: where something lives, who calls it, or which chain of
files a behavior passes through. They return paths and line numbers. Read the code that matters
yourself. Never let them judge code, suggest a design or decide scope.
