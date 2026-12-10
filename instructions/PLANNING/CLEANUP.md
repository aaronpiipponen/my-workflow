# CLEANUP.md - The cleanup stage: the closing survey and the user test

Read this file when cleanup starts. `PLAN-ORCHESTRATOR.md` keeps the implementation/cleanup trigger
and the short user-story line; `PLAN-AUTHORING-SCOPING.md` keeps the cleanup-stage table rule.

## The closing survey

- **Survey method (binding).** This method covers every survey: full, closing
  and delta. Follow it exactly; do not add steps.
  1. The orchestrator dispatches one independent read-only `ops-scout` per area, and the areas run
     in parallel.
  2. Then it dispatches ONE independent read-only `ops-scout` that cross-checks ALL findings
     together, claim by claim with evidence. Areas get no per-area checker.
  3. Then the orchestrator itself writes the dated survey note from the saved returns. No
     implementer or other child writes it.

  Scout scope:
  - A scout's scope is its assigned area or diff, and it reads whatever context outside that
    scope it needs to judge it.
  - If it notices a problem, or a possible problem, outside its scope, it does not investigate
    further. It must still report it, as an out-of-scope observation with the evidence it already
    has.
  - Dispatch prompts must not tell scouts to report only on the diff.
- **Survey rounds.** The second round is a full survey from the branch start; later rounds survey
  the previous round's diff. Fix clear defects and drift from the user's decisions in remediation
  rounds. A change is "big" only when that single change would need a whole phase of its own,
  judged against completed phases; ten medium changes that together fill a phase are not big. A big
  change that fixes broken behavior toward the intended state is made; a big change of correct
  behavior only to be cleaner, a fix that drifts from a requirement, and every user-owned decision
  go to the survey note's user-review list instead.
- **Survey loop stop.** A remediation made only of small, checked one-line
  fixes needs no further delta survey. When a round leaves only a couple of small documentation
  changes, make them and end the loop.
- **Status flips.** The orchestrator marks `SV` `active` when cleanup starts. `SV` returns to
  `planned` while a survey remediation phase runs, so the remediation phase is the sole `active`
  row. The orchestrator marks `SV` `done` only after the survey is accepted and its remediation
  phases are done.


## The user test

A plan that includes user tests carries the `UT` row when I ask for its user story suite: after the
survey row and its remediation, with status `ready`, gate level `-` and no phase file. It has no advancer and no
implementer; never detail it. When cleanup reaches it, start one `user-story-writer` child with the
`subagent` tool to write the suite under `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/`. The
`subagent` call returns when the child starts; wait for its completion message before you tell me the
suite is ready. The writer works from `full-plan.md` and the plan's scope, and the `user-stories`
skill holds the suite rules. Then tell me the suite is ready and that `/user-test` is mine to run;
wait. I run `/user-test` in this chat; the command runs the testers detached and leaves the merged
report at `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md`. It tells you nothing. I read that
report, approve or drop each problem and confirm its kind, and hand the approved list to you. Add a
remediation phase for each approved non-interactive problem; an approved UI-interactive problem is
mine to work in a separate shadow session, which you never start. When the report is approved and its
remediation phases are done, mark `UT` done.

## The stopping point

Cleanup ends after the release row. The release follows the survey and user-test rows and their
remediation. The plan closes only after the release, the user's acceptance of the survey (and of
the report, when `UT` ran), explicit user authorization to close, and `docs-pass.md` cleared or
every remaining item accepted by the user.
