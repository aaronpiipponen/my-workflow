# Plan and phase shapes

Copy the shape a section of `PLAN-AUTHORING-SCOPING.md` names; each shape's rules stay in that guide.

## Research note

```markdown
# <Feature / Problem> Research

## Goal
- <user-visible outcome>

## Actors / workflows
- <who does what>

## Boundaries / non-goals
- <what is intentionally excluded>

## Current system anchors
- `<doc or source path>` - <verified existing seam or constraint>

## Decisions
- <settled decision>

## Open questions before planning
- <question that affects scope or safety>

## Plan recommendation
- <recommended phase shape at a high level>
```

## Top matter

```markdown
# <Project / Feature Area> Plan

> **Status:** scoped forward plan - revised <date> on branch <branch if relevant>.
> **Scope:** <what systems/features this plan covers>.
> **Out of scope:** <nearby systems/features intentionally excluded>.
> **Target:** <production-grade / prototype / internal-only / migration-only>.
>
> **Parts:**
> - **Part 0 - Groundwork.** Behavior-neutral setup, migrations, seams, or cleanup the rest depends on.
> - **Part A - Core behavior.** Backend/domain/runtime changes that create the capability.
> - **Part B - Product/UI.** User-facing screens, interactions, or browser-verifiable behavior.
> - **Part C - Hardening/deferred.** Follow-up reliability, observability, cleanup, or operator surfaces.
>
> **How to use this plan:** discuss and edit phase boundaries first. When implementing,
> first shape the selected vague phase (outcome, boundaries, tradeoffs, open questions),
> then expand exactly one settled phase into an implementation-grade phase from current code before coding.
```

## Phase status table

```markdown
## Phase status

**Review debt:** 3

| Phase | Title | Status | Gate level | Points | Depends on | Phase file | Exit state | Move-on gate |
|---|---|---|---|---|---|---|---|---|
| P0 | Groundwork | done | standard | 3 | - | `phases/done/P0-groundwork.md` | seams/migrations in place | tests green, committed |
| P1 | Read service | active | full | 6 | P0 | `phases/P1-read-service.md` | store reads/writes via existing seam | tests + acceptance pass |
| P2 | Read views | next | security | 8 | P1 | - (detail when selected) | - | - |
| P3 | UI surface | planned | full | 5 | P2 | - | - | - |
```

## How to implement this plan

```markdown
## How to implement this plan

1. Read the workspace's product and architecture documentation, its repository map (named in `AGENT-INSTRUCTIONS/LOCAL/project.md`) and the actual tree, then every file
   named by the selected phase.
2. Never invent a signature, column, table, route, config key, or import. If it does not exist, stop and report drift.
3. One phase at a time; implementers commit whenever useful, with no squashing and no per-phase commit limit. Only one phase is `active` in the status table.
4. Before coding, discuss/scope the selected vague phase, then expand it into its own `phases/<id>-<title>.md` file from current code: paths, signatures, callers, migrations, tests, acceptance test steps, docs. Load only `full-plan.md` (top matter + design rules + status table) and that one phase file while implementing.
5. Do exactly the phase scope. Do not pull later TODOs forward.
6. Product code: config, not code: model names, provider names, prices, thresholds, budgets, prompt pack ids, and policy knobs belong in config. Experiment phases (gate `experiment`) may hardcode them (REPO-RULES §0a).
7. Run targeted/fast checks and only conditional gates affected by phase. Full suite belongs at
   plan milestones or before merge, not every phase; each slow gate has one execution owner.
8. Fail loudly. No swallowed errors, fabricated fallback data, or fake provider answers.
```

## Starting state

```markdown
## Starting state (before implementation starts)

- `<stable doc or source path>` - <responsibility / behavior at the start>.
- `<source path>` - <known seam likely to be extended>.
- `<source path>` - <limitation, bug, or missing capability that motivates work>.

What later phases inherit:
- <API/schema/config/seam that should be reused>.
- <known constraint or limitation to preserve>.
```

## Design rules

```markdown
## Design rules (binding)

1. Existing permission/session boundaries stay authoritative.
2. Extend existing service/store/tool seams before creating new ones.
3. User-visible state comes from backend-owned durable state, not frontend-only inference.
4. Config owns policy knobs; code owns mechanics.
5. Fail closed on ambiguous identity, ownership, or visibility.
6. UI phases require objective browser verification; stop for user only when acceptance
   needs unavailable access or subjective visual/interaction judgment.
```

## Done phase stub

```markdown
## Phase <id> - <area> [DONE]

Implemented and verified. Build instructions retired. Later phases consume these
frozen contracts:

- `<path>` now owns <capability>; callers use <real method/route/config key>.
- `<schema/config>` now contains <real field/key>; downstream phases must not invent a replacement.
- Known carry-over: <gap intentionally folded into later phase>.
```

## Scoped phase

```markdown
## Phase <id> - <short title>

**Status:** planned.
**Depends on:** <real prerequisite phase(s) whose contracts this phase consumes, or none>.
**Scope:** <one paragraph: what this phase makes possible>.
**Expected gate level:** <experiment | minimal | standard | full | security>.
**Points:** <1 to 10, or - for an experiment> - <why this score fits>.

**Starting state / reason:**
- <verified fact or user problem>
- <known limitation or risk>

**Likely areas to touch:**
- `<path or subsystem>` - <why it is likely involved>
- `<path or subsystem>` - <why it is likely involved>

**TODOs:**
1. <small outcome-level task, not exact code instructions>
2. <small outcome-level task>
3. <small outcome-level task>

**Must not:**
- <invariant or shortcut to avoid>
- <out-of-scope feature>

**Verification shape:**
- <targeted/fast checks plus affected conditional gates; flag likely slow gates and milestone owner>
- <separate acceptance category, or `none beyond automated tests`>

**Exit:** <observable state at phase boundary>.
**Move-on gate:** <what must pass - automated tests + acceptance test, and user-only test when required - before next phase starts>.
```

## User-test phase entry

```markdown
## Phase UT - User test

**Status:** ready.
**Scope:** <the user-visible coverage the stories exercise: controls, flows and presentation a user
operates and judges that automated tests do not prove>.
**Gate level:** -
**Depends on:** <closing survey and any remediation phases>.
**Exit:** <the user-visible outcomes accepted>.
**Move-on gate:** <the user accepts the merged report and its approved remediation is done>.
```

The `UT` row sits after the closing survey and its remediation and has no phase file, advancer or
implementer. Its plan-body entry is scoped like any other phase's.
