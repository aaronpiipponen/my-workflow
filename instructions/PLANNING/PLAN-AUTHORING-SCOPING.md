# PLAN-AUTHORING-SCOPING.md - How to turn requirements into a scoped phase list

This guide is for the first planning conversation. Its job is **not** to create a
fully implementable plan. Its job is to help the user and agent turn requirements
into small, ordered, reviewable phases that are intentionally still a little vague.

Use this when the user gives requirements and wants to discuss scope, feature areas,
or phase boundaries. Use `PLAN-PHASE-DETAILING.md` later, when one phase is selected
for implementation-grade detail.

## Hobby-project proportionality

Follow REPO-RULES §0 (simplicity, no legacy support) and §3a (test budget). They override any
'enumerate every' wording below: enumerate what the phase changes, not every conceivable case.

> **Output target:** a plan *folder* `AGENT-INSTRUCTIONS/PLANS/<slug>/` whose
> `full-plan.md` holds strong top matter, design rules, implementation rules,
> gates, and a phase status table, with phases written as scoped TODOs rather than
> exhaustive instructions. Per-phase implementation files are added later, one at a
> time, by `PLAN-PHASE-DETAILING.md`.

---

## 0. Plan folder layout

A plan is a folder `AGENT-INSTRUCTIONS/PLANS/<slug>/`, never a single monolith file; the layout and the load/compress
rules are owned by `../PLANS/README.md`. `full-plan.md` stays small and never grows into implementation detail: it is
the map and the single source of truth for phase status. Do not pre-write phase files; a phase is detailed only when
selected (see `PLAN-PHASE-DETAILING.md`).

---

## 1. Planning conversation mode

Do not jump from requirements to a full detailed plan. First make the scope legible:

1. Ask short questions only for unresolved user-owned product, scope, major architecture/tooling,
   irreversible data, security/privacy, or material cost/operations decisions. Research
   discoverable facts and resolve small mechanical choices from repository conventions.
2. Identify feature areas and natural seams in the current system.
3. Break the work into coherent phases that can each be discussed, rewritten, or deleted.
4. Keep each phase detailed enough to show intent, dependencies, and gates.
5. Leave exact signatures, call sites, schema columns, and test names for the later detailed-phase document.

The conversation should feel like shaping a TODO list with constraints, not handing
over a build script. Phases should be small enough to implement safely, but not
artificially tiny: a cohesive vertical slice may span multiple files when it has one
clear outcome and one verification story.

Do not write `full-plan.md` before the user approves the suggested shape, and do not detail a phase before the user asks for it.

### 1a. Research pass for fuzzy ideas

Use a research pass before writing `full-plan.md` when the user gives an idea rather
than settled requirements. The output is a short requirements note, not a plan.

Use research when:

- the request names a goal but not actors, workflows, or success criteria;
- several product directions are possible and phase boundaries would be arbitrary;
- user-visible behavior, privacy boundaries, or operational constraints need decisions;
- the work might change how authoritative and derived data are kept apart, user data, external
  data ingestion, or an expensive offline model or compute policy.

Skip research and write the scoped plan directly when:

- the user already supplied clear requirements and non-goals;
- the task is a small bug fix or mechanical change;
- an existing plan or active phase already defines the scope.

Research protocol:

1. Ask short questions until purpose, actors, context, boundaries, needs, risks, and non-goals are clear.
2. read the sources §2 names first.
3. Record decisions, open questions, constraints, and obvious non-goals.
4. Stop before exact implementation detail. Do not name signatures, migrations, or caller lists unless already central and verified.
5. Convert the research note into `full-plan.md` once user-owned decisions are answered or explicitly deferred and the user approves the suggested shape. Do not require confirmation for agent-owned detailing choices.

Suggested research note shape:

Copy the research note shape from `plan-templates/shapes.md`.

---

## 2. Read enough code, not every implementation detail

Read before writing, but calibrate depth to this document's purpose:

- read the sources §2 names first.
- Read the architecture docs for touched subsystems.
- Open enough current files to know where the work belongs and whether named seams exist.
- Do not fabricate APIs, routes, tables, or config keys.
- Do not spend the scoping pass enumerating every caller or exact before/after signature.

If a requirement appears to require a missing subsystem or a new abstraction, mark that
as an open scoping question instead of inventing it.

---

## 3. Plan anatomy

**Preserve discussed intent.** Record the definitions, decisions and reasons discussed with the
user. Each scoped phase carries its discussed findings, not merely a title. For intended behavior,
a plan agreed with the user takes precedence over stale requirements or documentation; its first
phase brings affected documentation into line. Current source remains the authority for what the
implementation actually does.

Keep the non-phase parts operationally strict:

1. **Top matter** - status, date/branch if relevant, target bar, scope/non-scope, and how to use the plan.
2. **Phase status table** - the single source of truth for what is done/active/next. One row per phase (see 3a-bis).
3. **How to implement this plan** - general rules for later implementers: read map/files, never invent, commits whenever useful (no squashing, no per-phase limit), expand a phase right before coding, config-not-code, run verification, fail loudly.
4. **Binding design rules** - subsystem-specific invariants and repo invariants that must not be violated.
5. **Starting state** - the state before implementation starts, verified enough to anchor the scope, including limitations and known gaps. It stays unchanged for the life of the plan.
6. **Scoped phases** - small TODO-like phases using the template below.
7. **Carry-overs/deferred** - explicit list of things intentionally not included.

This first-pass plan should be useful for discussion and sequencing. It should not be
enough for a weak model to implement without expansion.

### 3a. Top matter template

Every scoped plan starts with a clear status block and use instructions. Copy this
shape and fill it with the current work:

Copy the top matter shape from `plan-templates/shapes.md`.

Rules for top matter:

- Name scope and non-scope explicitly so nearby features do not get pulled in.
- State whether the bar is production-grade or exploratory, and mark each experiment phase
  individually with gate level `experiment` (REPO-RULES §0a): a plan may mix both kinds.
- Split into parts only when parts help discussion; otherwise use one phase list.
- Mention implementation only as a later expansion step, not as detailed instructions.

### 3a-bis. Phase status table (single source of truth)

Right after top matter, `full-plan.md` carries one table that records, for every
phase, its status and the gate that lets work move on. This is the first thing an
implementer reads to learn what is done and what is next. Keep it current — it, not
prose scattered through the file, is authoritative.

The table shape is in `plan-templates/shapes.md`.

Statuses: `done`, `active`, `next`, `planned`, `blocked`, `deferred`, `not applicable`. The user
milestone `ready` marks a phase the user runs, such as a plan's user-test phase. It is an
operator-owned milestone, not permission for another active implementation phase. One active phase
at a time while work is selected; zero active phases is valid when waiting on a user
milestone/decision or after completion.

Rules:

- A phase id never changes once assigned, and no phase is renumbered: a retitled phase keeps its
  id, a split phase's children take `<id>.<n>` (`PLAN-PHASE-DETAILING.md`), a resolution phase of
  a parallel-plan overlap takes `<held id>r`, and a dropped phase stays as a `not applicable` row.
  Holds between parallel plans and the implementer sessions name phases by these ids.
- At most one phase is `active`. Do not start another until the active one's move-on gate passes;
  zero active phases is valid while waiting on a user milestone/decision or after completion.
- `Phase file` points at `phases/<id>-<title>.md` once the active phase has been detailed,
  `phases/done/<id>-<title>.md` once compressed, and `-` while still only scoped. In serial orchestration,
  initial `full-plan.md` marks first phase `active` with `-`. Then `phase-advancer` creates its
  detail and fills the path before implementation.
- `Gate level` is a first-pass expectation (`experiment`, `minimal`, `standard`, `full`, or
  `security`); the detailed phase must confirm or change it using `PLAN-PHASE-DETAILING.md`.
  `experiment` marks disposable experiment work; every other level is product work.
- `Points` is the phase's score, and the `**Review debt:**` line above the table is the plan's tally of
  completed, unreviewed points (§9).
- The `Move-on gate` column is concrete "when to move to next phase" answer: it names
  automated/agent acceptance plus user-only verification when actually required.
- The table's row order is the working order. `Depends on` names only the real prerequisite phases
  whose landed contracts the phase consumes, or `-`; it never restates the working order by naming
  the previous row. When a decision blocks the next phase in the working order, the next phase whose
  prerequisites are done runs instead.
- When a phase completes, flip its row to `done` and repoint its file to `phases/done/`.
- Every product phase identifies the public behaviors/data integrity its tests protect
  (REPO-RULES §3a). A plan sets no numeric code/test/document line limits or suite/package
  test-count gates.
A plan's status table ends with two cleanup rows after its last implementation phase, and a third when it includes user tests:

| SV | Closing survey | planned | - | - | - | - | the survey note is accepted, or its remediation is done | the user accepts the survey results and its remediation is done |
| UT | User test | ready | - | - | - | - | the user ran `/user-test` and the report is approved, or its remediation is done | the user approves the report and its remediation is done |
| REL | Release | ready | - | - | - | - | the release is complete and the plan is archived | the user runs `/release` and it completes |

The `UT` row is omitted when the plan has no user tests. The rows run in table order: `SV`, then its remediation when needed, then `UT` when present, then its remediation when needed, then `REL`. A remediation row takes the next free normal phase id (`P<n>`), sits directly after its gate, and is a normal advancer/implementer phase. The `cleanup` skill holds the survey and user-test instructions. `SV` returns to `planned` while a survey remediation phase runs, so the remediation phase is the sole `active` row.

The UT entry is scoped in the plan body like other phases, in a short entry without a phase file: it names the user-visible coverage the stories will exercise — operating controls and seeing their effects and state, layout and readability at real sizes, finished presentation — that automated tests do not prove. A UT entry naming no such coverage is incomplete scoping, however many stories the suite later contains.

The user milestone `ready` marks a cleanup stop point: the user test and the release. `SV` is
planned orchestrator work the plan orchestrator runs. `ready` is a trigger for that stage, not
permission for another active implementation phase.

### 3b. Phase boundaries

For multi-phase work, the plan states where `phase-advancer` judges finished behavior and updates
plan state, and where later phases are rewritten after earlier phases become real.

Handoff unit = one coherent phase per implementation task. Before implementation, the
selected phase is discussed/scoped, then expanded from current code into a detailed phase spec.
Later phases stay scoped until their dependencies are real.

Boundary rules:

- A boundary is not decoration. It is where `phase-advancer` judges finished behavior and updates
  plan state; orchestrator checks only big-picture intent and order.
- The `phases/done/<id>-<title>.md` contract of a completed phase holds the real names and shapes it created. Detail
  later phases from those contracts.
- If a later phase needs an API/schema from an earlier phase, keep it vague until the earlier gate passes.
- Do not create child phases reflexively. Split when boundaries are genuinely separate;
  keep moderate multi-file slices together when they share one outcome and gate. Never split to
  evade the test cap (`REPO-RULES.md` §3a).
- **Cleanup stage (binding).** The plan status table ends with the cleanup stage rows: a survey row, then the `UT` row when the plan includes user tests, then a release row. The survey and the user test, when their findings need work, are followed by a remediation row. The orchestrator adds that row, the advancer details it, and it is a normal advancer/implementer phase. The `cleanup` skill holds the survey and user-test instructions and the stopping point; the first full-plan is authored from this rule without loading it. A shadow plan has no survey row; a shadow-built S1's review rounds stand in for the closing survey.
- **No artificial run caps.** Phases and prompts set no browser-launch or
  rerun limits.
  - Implementers fix their own test or harness mistakes and rerun until the check is valid,
    disclosing each rerun.
  - They fix product bugs within their phase's scope, including ones they introduced.
  - They stop only when a fix exceeds their scope.
  - Never weaken an assertion just to pass.
- UI-bearing phases require working-state commit before any user-only verification.
  Available browser tooling runs objective checks directly; user verifies only behavior
  requiring unavailable access or subjective visual/interaction judgment.

### 3c. How-to-implement section content

Scoped plans still need implementation rules, but they should be general and repeated
inside the plan so implementers do not chase separate guidance. Include a section like:

The how-to-implement shape is in `plan-templates/shapes.md`.

This section is not a substitute for the detailed-phase document. It is a guardrail
that keeps scoped phases from being misread as permission to guess.

### 3d. Starting state section

Every scoped plan needs a grounded summary of the state before implementation starts. It can be
shorter than a detailed implementation plan, but it must be real. It is written once and stays
unchanged while phases complete: the starting point of the plan is a durable fact, and the
`phases/done/<id>-<title>.md` contracts of completed phases hold what the plan has actually built.

Use this shape:

The starting-state shape is in `plan-templates/shapes.md`.

Rules:

- Include honest limitations, not just happy path.
- Name likely owning subsystems but avoid exact caller lists.
- If the starting state is uncertain, make that an open question.
- Do not mark something verified unless it was read in current docs/code.
- Do not update this section as phases complete.

### 3e. Design rules section

Use numbered, binding design rules. They should be concrete enough to reject bad
implementations later.

Example shape:

The design-rules shape is in `plan-templates/shapes.md`.

Add subsystem-specific rules from stable architecture docs and current code.

### 3f. Implemented compression section

When a phase completes, its detailed `phases/<id>-<title>.md` file is compressed into a
`phases/done/<id>-<title>.md` stub holding only the frozen contract later phases consume. The
detailed build instructions are retired so they cannot mislead future detailing. The
`full-plan.md` status table row flips to `done` and repoints at the stub, and the completed phase's
description in `full-plan.md` is replaced by a pointer to that stub. Keep future scope, binding
decisions and standing rules, and remove only finished execution detail.

Use this shape for `phases/done/<id>-<title>.md`:

The done-stub shape is in `plan-templates/shapes.md`.

Keep only the frozen contract. Do not keep obsolete build steps.

---

## 4. Scoped phase template

Use this lighter template for each phase:

Use the scoped-phase shape in `plan-templates/shapes.md`.

When this phase is selected for build, it is expanded into its own
`phases/<id>-<title>.md` per `PLAN-PHASE-DETAILING.md`. The scoped entry here stays as
the map; exact steps live in the phase file. The user-test phase is the one row written as a short
scoped entry (coverage areas and move-on gate) without a phase file, as the table rules state.

Good scoped TODO:

- "Expose the active item's scope through the existing search service without adding a second read path."

Too detailed for this document:

- "Change the existing `SearchService.search(...)` signature and enumerate its callers" — illustrative, not a promised change.

Too vague:

- "Fix search."

---

## 5. Detail level rules

Include:

- phase purpose and dependencies;
- likely files/subsystems, if verified;
- intended phase boundary and non-goals, especially when the phase could be sliced several ways;
- important invariants and forbidden shortcuts;
- broad TODOs in implementation order;
- whether migration, full suite, frontend build, live source, full catalogue, or separate
  acceptance is likely, and which phase milestone owns any slow gate;
- expected gate level and why that level fits the risk;
- points and why that score fits (§9);
- open questions that must be answered before detailing.

Avoid in this document:

- exact function signatures unless already central to a known seam;
- path:line caller lists;
- exact migration filenames;
- exhaustive test names;
- full prompts or config schemas;
- checklist boxes detailed enough for implementation.

Those belong in the detailed-phase expansion.

Scoped is not thin: each phase section carries its intent and decisions in enough detail to be used
from a completely fresh context without reopening them. A one-sentence description of a big phase
is not adequate.

---

## 6. Design rules and invariants

Every scoped plan should restate the relevant hard rules in the plan itself, plus any
subsystem rules. Do not make implementers chase another document for the rules that
decide whether a phase is safe.

Name in each scoped product phase's `Must not` the REPO-RULES §0 and domain rules' §2 items it can plausibly
break; do not copy the lists. Experiment phases name only the REPO-RULES §0a binding rules.

---

## 7. Open questions are first-class

If user-owned requirement is not settled, write it as open question near relevant phase.
Do not silently choose major product/architecture/tooling/safety decisions. Resolve small
implementation/detailing choices from requirements, current code, and repository conventions.

Good open question:

- "Should the result list include items whose entry conditions are not enabled? Decide before detailing."

Bad open question:

- "Figure out backend."

When the user answers, update the scoped phase. Do not expand to implementation detail
until the user selects that phase for detailing.

---

## 8. Done for this scoping document

Before handing over a scoped plan, check:

- [ ] Plan is a folder `PLANS/<slug>/` with `full-plan.md`; no monolith.
- [ ] A phase status table exists and marks exactly one `active` phase (or all `planned` if not started).
- [ ] Every phase has points by §9, and the review debt line stands above the table.
- [ ] User goal, non-goals, and target bar are stated.
- [ ] The starting state is grounded in real docs/code, with no invented APIs.
- [ ] Work is split into coherent, manageable phases with dependencies, exit state, and a move-on gate each.
- [ ] Phase TODOs are specific enough to discuss but not enough to implement blindly.
- [ ] Non-phase sections carry enough operational discipline for a weaker implementer.
- [ ] Slow/full/live/manual gates are milestone-scoped with one owner, not duplicated per phase.
- [ ] Closure belongs to the release (`../BUILDING/RELEASE-WORKFLOW.md`) after the closing survey
      and, for a plan with user tests, the user test and its remediation. The release's input
      includes the plan's `docs-pass.md` list.
- [ ] The plan status table ends with the cleanup rows: `SV` always, `UT` when the plan includes user tests, and `REL` always, with a remediation row after the survey or the user test when needed; the `cleanup` skill holds the survey and user-test instructions.
- [ ] A plan that includes user tests carries the `UT` row after the closing survey, and closure waits
      for its report approval and remediation too.
- [ ] The UT entry scopes user-visible coverage automated tests do not prove, and no UT coverage
      area merely restates a headless or unit check.
- [ ] Open questions are explicit.
- [ ] Later detailed expansion is delegated to `PLAN-PHASE-DETAILING.md`.

---

## 9. Phase points and review debt

Points rate how much a strong fresh reviewer could catch in a phase: its complexity, reach and risk,
not its number of lines or files. Score every phase when scoping the plan.

| Points | Phase |
|---|---|
| 1 | docs, boilerplate or a couple of lines with no real logic |
| 2-3 | a small change that follows an existing pattern |
| 4-5 | normal new behavior in one area |
| 6-7 | crosses areas, or changes a contract other code uses |
| 8-9 | a migration, stored data, auth, concurrency or a large refactor |
| 10 | a complex change across several systems |

- `SV`, `UT`, `REL` and experiment phases get `-`. Remediation, resolution and `MR` phases are scored
  by whoever adds them.
- The advancer may move a score by 1 when it first details the phase. In a split it divides the
  parent's points over the children, then may move each child by 1. No score goes below 1 or above 10.
- A shadow plan's S1 is scored at the handover, for the interactive work and its cleanup together.
- Re-detailing and in-place remediation do not change a score. A `done` phase's score is final.
- Whoever marks a phase `done` adds its points to `**Review debt:**` in the same edit. Only the user
  lowers or resets the debt.
- About 25 points is worth a review. The debt is information for the user: it never blocks, delays or
  reorders work, and no agent asks for a review because of it.
