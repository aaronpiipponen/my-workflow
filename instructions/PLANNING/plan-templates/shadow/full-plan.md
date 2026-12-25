# {plan}

> **Status:** shadow plan, created with `/shadow-plan` on branch `{plan}`.
> **Scope:** the behavior the user builds and accepts interactively on this branch, one checklist
> item at a time, and the cleanup that brings that accepted work up to the repository's standards.
> **Out of scope:** any behavior the user has not accepted, and any change to accepted behavior.
> **Target:** production-grade cleanup of accepted behavior.
>
> **How to use this plan:** the user works interactively in this worktree and commits each item
> whose behavior they accept. The shadow orchestrator, registered with `/shadow-register` in the
> user's working session, keeps phase S1 implementation-ready after every accepted item. When the
> user stops, a plan orchestrator (`/plan {plan}`) runs S1 through the serial phase workflow, and
> the release follows.

## Phase status

**Review debt:** 0

| Phase | Title | Status | Gate level | Points | Depends on | Phase file | Exit state | Move-on gate |
|---|---|---|---|---|---|---|---|---|
| S1 | Cleanup of the accepted interactive work | active | full | - | - | - | All accepted behavior meets the repository's standards and behaves as accepted, apart from S1's listed deliberate changes | Implementation review clean, every gate green, the user's checks of the accepted behavior pass |

## Design rules (binding)

1. The accepted behavior is the contract: what each item does, what it says, its layout and its flow,
   as the user accepted them. S1 may change incidental details (motion, timing, spacing, styling,
   internal structure) where bringing the work up to the repository's standards needs it, following
   the consolidation rules of `BUILDING/UI-BUILDING.md` §1, and each item still looks and feels the
   same to the user. S1 never adds or removes what the user can do or read, and keeps the accepted
   wording.
2. Where the standards and an accepted detail conflict, the shadow decides, by default for the
   standards and the existing reference component, and records the decision in S1 as a deliberate
   change: what changes, from what, to what, and the rule that requires it. Nobody watches the
   shadow session, so the shadow never asks the user a question there. Accepted behavior that
   contradicts a hard invariant or a stated requirement becomes a flagged item in S1 for the plan
   orchestrator to raise at the handover. A change that would need a new design decision goes to
   `suggestions.md`, and S1 leaves that item's look as it is.
3. S1 always describes the current tree: an item that a later commit reworked or removed is revised
   or dropped, never kept as history.
4. S1's review rounds stand in for the closing survey (`PLAN-AUTHORING-SCOPING.md` §3b): the plan
   has no separate survey phase.
5. S1 is built in test stops. Its build steps are grouped by area into numbered stops, each a
   coherent slice the user can check on its own. Each stop lists its acceptance test: numbered steps for
   every accepted item in the stop, and for everything else that shares the changed code (other
   surfaces using the same component, style or hook, the phone and desktop widths, reduced motion,
   and keyboard use where the change touches them). At the end of each stop the implementer runs
   that stop's fast checks, commits, deploys the stop's commit where the workspace's deploy page
   allows a live check, and returns its stop report. The plan orchestrator gives the user that
   stop's test list and resumes the same implementer for the next stop only after the user accepts.
   A failure found at a stop is fixed inside that stop before the next one starts. The phase's
   acceptance is that every stop passed. A stop is a user gate the phase asks for, so
   `BUILDING/VERIFICATION-COMMITS-DEPLOY.md` §3 does not turn it into an agent-run check.

## Starting state

The branch starts from the integration branch at the commit `/shadow-plan` created it from.

## Carry-overs and deferred

None yet.
