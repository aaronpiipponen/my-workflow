# PLANS

Working plans live here. A plan is a **folder**, not a single file.

## Folder convention

```
PLANS/shared/<pair>.md  # an overlap design two parallel plans agreed on, one copy for both
PLANS/<slug>/         # <slug> is the plan's branch and worktree name; never `shared` or `archive`
  full-plan.md        # scope, design rules, review debt and the phase status table (single source of truth)
  scope.md            # the plan's work fence, injected into every agent working on the plan
  handoff.md          # the plan orchestrator's living handoff; children never read it
  autonomous-decisions.md  # orchestrator-only working record, created when a decision needs recording
  docs-pass.md        # items explicitly deferred to the release, kept until the release clears them
  phases/<id>-<title>.md      # one detailed, implementation-grade phase, created only when that phase is active
  phases/done/<id>-<title>.md # a completed phase compressed to its frozen contract
  findings/<name>-<YYYY-MM-DD>.md  # dated findings: experiment, run, survey and scout notes
  user-stories/<epic>/<story>/     # A.md, B.md and optional context files, written just before the user-test run
  user-stories/report.md           # the merged list a user test run writes
```

At plan closure, in the workspace root, the release moves the plan's `user-stories/` folder with
`git mv` to `AGENT-INSTRUCTIONS/USER-STORIES/archive/<slug>/`, which workspace setup creates, and
then archives the plan. A writer for another plan reads that archive and copies what applies.

- `/plan-new` creates the plan folder with its starting `full-plan.md`, `scope.md` and
  `handoff.md`, together with the plan's branch and worktree. `/shadow-plan` does the same from the
  filled shadow templates in `../PLANNING/plan-templates/shadow/`.
- Author `full-plan.md` first (see `../PLANNING/PLAN-AUTHORING-SCOPING.md`). Phases stay
  scoped/vague there. The status table marks one phase `active` at a time.
- Plan and phase files hold current state only. Superseded text is replaced, not annotated with history.
- Expand the active phase into one `phases/<id>-<title>.md` file just before building it (see
  `../PLANNING/PLAN-PHASE-DETAILING.md`). In serial orchestration, `phase-advancer` owns
  this work, including initial phase detail. The file carries exact steps, tests and a
  `Acceptance test` section. The agent runs that test unless the section names a capability that only
  the user has.
- An implementer loads `full-plan.md` (top matter + design rules + status table) plus the
  one active phase file, never a monolith. That bound is what stops a weak model from
  forgetting and hallucinating.
- On completion, compress `phases/<id>-<title>.md` into `phases/done/<id>-<title>.md` (frozen
  contract only) and flip the status table row to `done`.
- The user-test phase (`UT`) has no phase file. Its row stays `ready` until the report is approved
  and its remediation is done.
- If a phase lands but fails its retest, re-detail the same `phases/<id>-<title>.md` in place per
  `../PLANNING/PLAN-PHASE-REMEDIATION.md` (keep working parts, fix steps at full grade). The row
  stays `active` until the retest passes.

- Dated experiment results, benchmark and run records, acceptance-run notes, survey notes and scout
  findings with file:line evidence go in `findings/`, never the plan root or `phases/`. They are
  frozen evidence: cite them from `full-plan.md` as `findings/<note>.md` and from `phases/done/` as
  `../../findings/<note>.md`. Plan-scope working documents that are not dated records (for example a
  scope/review note for a split phase) stay at the plan root.

- Every plan runs the same lifecycle: detail and implement every implementation phase, then run cleanup:
the survey row, the `UT` row when the plan has one, and the release row, with a normal
remediation phase after the survey or the user test when needed. A plan with user tests then runs them after the survey: the orchestrator
  starts the suite writer when the phase is reached, the user runs `/user-test`, and approved
  non-interactive problems become remediation phases. Then the release (`../BUILDING/RELEASE-WORKFLOW.md`, the `/release` command) runs and ends with
  closure. A shadow plan, which `/shadow-plan` creates with its one cleanup phase S1 already filled
  in, has no survey phase: S1's review rounds stand in for it (`../PLANNING/PLAN-AUTHORING-SCOPING.md` §3b).
- Phases update every page their change touches and may create new pages. Splitting existing pages
  belongs to the release. `docs-pass.md` lists only the items explicitly deferred to the release
  instead, each with its file or page and what is wrong. The
  orchestrator creates it at the first deferral and adds each one as soon as a phase document, a
  child report or the user makes it. Items are never parked only
  in a `phases/done/` contract, a phase file or the chat. The release reads it as input and
  deletes each item it resolves. The plan closes only with the list empty or every remaining item
  accepted by the user.
- `autonomous-decisions.md` is created in the active plan's root only when the orchestrator needs
  to record a decision. It holds each autonomous decision, its reason and how to undo it. It is
  orchestrator-only context, never read or edited by children or copied into their briefs.

Execution rules: `../BUILDING/WORKING-FROM-PLANS.md`.

## Archive

A plan whose every phase is `done` or `not applicable`, with no open milestone, the user's acceptance
of its closing survey results, or of S1 for a shadow plan (`../PLANNING/PLAN-AUTHORING-SCOPING.md` §3b), a finished release
(`../BUILDING/RELEASE-WORKFLOW.md`) with its `docs-pass.md` list cleared or accepted, and explicit user
authorization to close it, is complete. The release archives it. After the plan's `user-stories/`
folder moves out to `AGENT-INSTRUCTIONS/USER-STORIES/archive/<slug>/`, the plan folder moves with a
plain `mv` to `PLANS/archive/<slug>/`, and the workflow plugin commits the workspace root. The move
changes no other file content, so a moved record keeps any path that names the plan's working
location. The coordinator links and the session references are what close, not the archived text.
Archived plans are frozen: they are never edited and never loaded in a work session. Read one only
when the current phase explicitly names an old contract in it
(`PLANS/archive/<slug>/phases/done/<id>-<title>.md`). Plans that are active or have an open milestone
stay at `PLANS/<slug>/`.

Archived text records the contract at completion, not the current implementation. Consult current
source and permanent docs for current truth. Archived files carry their actual archive date. Archive
metadata is not permission to correct or modernize historical contents.
