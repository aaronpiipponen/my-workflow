# Workflow end to end

The workflow builds the toy project end to end, and it breaks in a held plan waiting for its partner and in a stalled user test start.

**Evidence status:** Observational, one run per comparison.

**Run dates:**

- rt-deepseek-v4.1-flash-001: 23 November 2026
- rt-deepseek-v4.1-flash-002: 23 to 24 November 2026
- rt-deepseek-v4.1-flash-003: 24 November 2026
- rt-deepseek-v4.1-flash-004: 24 November 2026
- rt-deepseek-v4.1-flash-005: 6 December 2026
- rt-deepseek-v4.1-flash-006: 6 December 2026
- rt-baseline-deepseek-v4.1-flash-001: 6 December 2026
- rt-deepseek-v4.1-flash-007: 8 December 2026
- rt-deepseek-v4.1-flash-008: 8 to 9 December 2026
- rt-deepseek-v4.1-flash-009: 9 December 2026

**The short version:**

- Three plans that rewrite the same code ran side by side, and every overlap the coordinator caught ended in one shared design that both branches reached.
- rt-deepseek-v4.1-flash-006, rt-deepseek-v4.1-flash-008 and rt-deepseek-v4.1-flash-009 finished both halves. Every earlier run found defects in the workflow messages, edge rules or driver.
- rt-deepseek-v4.1-flash-005 stalled when a held plan spent its replies waiting for its partner. rt-deepseek-v4.1-flash-007 stalled when a user test did not start, and only its run data survived.

This page tells what happened in each run and why. Four other pages hold the numbers and the measures:

- [Toy runs](/docs/experiments/toy-runs.md) lists the cost, tokens, sessions and time of every run.
- [Workflow comparison](/docs/experiments/workflow-comparison.md) sets rt-baseline-deepseek-v4.1-flash-001 against rt-deepseek-v4.1-flash-009's two halves.
- [Product quality](/docs/experiments/product-quality.md) scores what each run built.
- [Methodology](/docs/experiments/methodology.md) states the time parts, normalized time and coverage behind the numbers.

## The words this page uses

| Term | Meaning |
|---|---|
| Plan orchestrator | The long-lived session that owns one plan and starts a subagent for each phase. `/plan` starts one. |
| Phase | One step of a plan, such as A2, with its own detailing, implementation and review |
| Coordinator | The session that watches every linked plan and arms holds where two plans would change the same code |
| Hold, hold pair | A stop armed on one phase in each of two plans, so neither starts the overlapping work |
| Leader, partner | The two sides of a hold pair. The leader writes the shared design and closes the channel. |
| Channel | The link between the two orchestrators of a pair, open only while both are held |
| Shared design | The one agreed shape of the overlapping code, which both plans then build on their own branches |
| Resolution phase | The phase each held plan runs to reach the shared design, named after the held phase with an `r`, such as A2r |
| Release | The session that merges a finished plan into the integration branch and archives it |
| Documentation hotfix | The release at the end of a run that writes the program's README and documentation |
| Serial half, parallel half | The two halves of a toy run: the plans one at a time with no coordinator, and all three at once under the coordinator |
| Run command | The harness that creates a run, starts its sessions, answers them and records the result |
| Reply limit | The number of automatic answers one session may receive, 10, after which the run stops as stalled |

[Coordination](/docs/technical/coordination.md) describes the coordinator, the holds and the channel in full.

## The question

The workflow claims that several plan orchestrators can work on one codebase at the same time, each on its own branch. A coordinator sees their overlaps coming, stops both plans ahead of the overlapping work, and lets them agree on one design that both branches reach separately. If that holds, each plan's release merges into the integration branch with only textual conflicts, and the shared designs settle those.

A claim like that cannot be checked on a production project without risking it, so the workflow runs on a toy project first. Each run asks the same question: does the whole flow work end to end with real agents, and where does it break?

## The toy project

The toy project is a small Rust raytracer with no dependencies, described by fourteen requirements. It starts as a program that renders two spheres with flat shading to a PPM on standard output, with five tests. Three plans then extend it, each scoped so that they meet in the same files.

| Plan | Owns | Where it meets the others |
|---|---|---|
| plan-a, materials | Diffuse, metal and glass materials, a bounce loop, jittered samples per pixel | The hit record, the render loop and the scene |
| plan-b, geometry | Face side and texture coordinates on every hit, planes, triangles, bounding boxes | The hit record and the scene |
| plan-c, output | A PNG writer, the command line and a progress line | The render loop |

The plans collide on purpose. Plan-a and plan-b both rewrite the hit record, plan-a and plan-c both rewrite the render loop, and plan-a and plan-b both rewrite the scene. Plan-a touches all three shared parts, so every overlap in the runs involves plan-a.

![Plan-b on the left joins the scene and the hit record, plan-c on the left joins the render loop, and plan-a on the right joins all three shared parts.](/docs/assets/diagrams/toy-plan-overlaps.svg)

## The seed and the runs

The seed repository holds the start state, which no run writes. The start state holds the project as it stood with no plan run, and the workspace root with the three plans scoped. Each plan's first phase is already detailed and audited, so a run can link the orchestrators at once.

Each run's halves are kept apart from every other run. A run never sees an earlier run, so its agents cannot copy an earlier solution. From rt-deepseek-v4.1-flash-002 on, the record of each half holds transcripts of the top-level sessions that ran in it. rt-deepseek-v4.1-flash-001 has no transcripts.

The run command builds each half's workspace from the start state only, removes the remotes after the fetch, and writes a configuration that denies file access outside the half. When the global OpenCode configuration already loads this repository's plugins, the half uses them as loaded. Otherwise the configuration loads them and denies the globally loaded copies of the same plugins. A shell command that deliberately searches the home directory can find the seed.

## How a run works

### The two halves

The two halves run the same plans in two shapes:

- The serial half is the workflow with no coordinator. One plan runs, its release merges and archives it, and the next plan starts, in the order plan-a, plan-b, plan-c.
- The parallel half is the workflow with one `/plan` orchestrator per plan, linked to the coordinator. Its three releases run in the order plan-c, plan-b, plan-a.

Each half ends with its documentation hotfix.

The run command creates the run folder and starts both halves in two threads, so their sessions start in the same minute. It then answers the sessions the way a person would:

- An idle plan orchestrator with open phases gets one approval line, and a finished plan starts its release.
- The command waits while any session below the orchestrator runs, so a background subagent's result wakes its parent ahead of the next reply.
- Once its releases finish, each half starts its hotfix, answers it with the approval line and waits for the completion line.
- Each session has a reply limit of 10. The first session that reaches it stops both halves.

The command writes a record for both halves once both hotfixes finish, or at the stall. A record holds the wall clock, the uncached read, cached read, uncached write and cached write tokens, the cost, the session count and a per-session table.

A stall gives both halves the same end and names the half and the session where the run stopped. The command then records both halves.

### rt-baseline-deepseek-v4.1-flash-001

rt-baseline-deepseek-v4.1-flash-001 is one plain session with no workflow plugin. It works in a checkout of the seed start state with a standalone instruction file and a plan file that holds the three toy plans. The plan covers the three areas of the raytracer, their tests, and one documentation and README release at the end. Its final message carries a completion line marking all plans complete.

### Holds, channels and locks

A hold pair runs through the same steps every time:

![The coordinator arms a hold on one phase of each plan and opens the channel once both orchestrators have stopped. The leader settles the overlap with the partner and writes one shared design, from which the leader has a resolution phase written into each plan. When both pass the leader's check, the leader closes the channel and both holds are released.](/docs/assets/diagrams/hold-pair.svg)

These are the parts of the protocol the runs exercise:

- When two plans may touch the same code, the coordinator starts a conflict investigator and arms a hold pair. `HOLD ARMED` names the partner phase, the reason and the leader.
- Each side reaches its hold through a refused phase start call. The channel opens only after both holds are reached.
- The leader writes one shared design, and the leader's `DETAIL RESOLUTION` advancer writes one resolution phase file in each plan. `channel_close` refuses until both `<held-id>r` rows exist.
- A plan takes part in one pair at a time, and a pair is not armed on a phase whose implementer has started.
- `channel_notify` lets either side signal readiness, and `hold_release` messages both orchestrators.
- An archived plan unlinks at its worktree's next round or plugin load.
- A child works under an ancestor's lock.

### Models and roles

Every role ran DeepSeek V4.1 Flash on the `low` variant. rt-deepseek-v4.1-flash-004's coordinator started on `max` because the plugin created the session without an explicit model, and the run's work used `low`.

Who answered the sessions differs by run:

| Runs | Started by | Answered by |
|---|---|---|
| rt-deepseek-v4.1-flash-001 to rt-deepseek-v4.1-flash-003 | A driving agent, through the service API | The driving agent, rt-deepseek-v4.1-flash-003's documentation hotfix included. No person typed an answer. |
| rt-deepseek-v4.1-flash-004 | The driver | A person, by hand in the chat |
| rt-deepseek-v4.1-flash-005 and rt-deepseek-v4.1-flash-006 | The run command | The run command |
| rt-deepseek-v4.1-flash-007 | The run command | The run command |
| rt-deepseek-v4.1-flash-008 | The run command | The run command until the driver stopped during the serial documentation hotfix |
| rt-deepseek-v4.1-flash-009 | The run command | The run command, with one documentation hotfix question answered by hand |

A question the approval line cannot settle stays in the session until the reply limit stops the run.

## Results

These are the process measures for rt-deepseek-v4.1-flash-001 to rt-deepseek-v4.1-flash-004. The cost and time of every run stand in [Toy runs](/docs/experiments/toy-runs.md). Measured results for the raytracer and physics toys stand in [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) and [Physics toy results](/docs/experiments/physics-toy-results.md).

| Measure | rt-deepseek-v4.1-flash-001 | rt-deepseek-v4.1-flash-002 | rt-deepseek-v4.1-flash-003 | rt-deepseek-v4.1-flash-004 |
|:---|:---|:---|:---|:---|
| Orchestrators | 2 plain chat sessions | 3 `/plan` | 3 `/plan`, autonomous mode | 3 `/plan`, autonomous mode |
| Hold pairs settled | 1, and a second armed | 1 | 3 | 3 |
| Releases merged into `main` | 0 | 3 | 3, then 1 documentation hotfix | 3, then 1 documentation hotfix |
| Root rounds recorded | 16 | 96 | 134, then 1 | 115, then 1 |
| Tests on `main` at the end | 5 | 23 | 23 | 20 |
| Phases closed as `done` | 2 | 13 | 17 | 14 |
| Root README written by the README guide | No | Yes, with a logo | Yes, with a logo | Yes, with a logo |

Each run also found something, and the sections below describe each finding:

| Run | Found | What it was |
|---|---|---|
| rt-deepseek-v4.1-flash-001 | 2 defects | Hold messages and pair ids: an idle orchestrator missed its hold, and a second pair reused the first pair's id |
| rt-deepseek-v4.1-flash-002 | 8 gaps | Messages and edge rules: holds, channels, plan links and a child's access to its parent's lock |
| rt-deepseek-v4.1-flash-003 | 1 gap, 2 interventions | The `/plan` text leaves implicit that the leader's advancer writes both resolution phases |
| rt-deepseek-v4.1-flash-004 | 4 gaps | The same resolution ownership gap, the coordinator's model, and two driver rules about release order |
| rt-deepseek-v4.1-flash-005 | 1 stall | A held plan reached the reply limit while it waited for its partner |
| rt-deepseek-v4.1-flash-006 | None | Both halves completed |
| rt-deepseek-v4.1-flash-007 | 1 stall | A user test did not start in the parallel half and the command to the plan-c session timed out. Only run data survived |
| rt-deepseek-v4.1-flash-008 | Recovery after completion | Both halves completed. The recording was recovered afterwards from the session database and snapshots after the driver stopped and the run folder was removed |
| rt-deepseek-v4.1-flash-009 | 1 blocked hotfix | The documentation hotfix blocked in both halves on a missing writer permission. A hand answer, a permission fix in the halves and a rerun through writers completed it |

## rt-deepseek-v4.1-flash-001: plumbing

Two plain chat sessions, not `/plan` orchestrators, ran in the plan-a and plan-b worktrees. They were linked through `/coordinator-link` and prompted once each to start their first implementer.

The protocol ran through once. The coordinator saw on the second link that both active phases change the hit record, started a conflict investigator on its own, received `HOOK SET` with a precise reason and armed the pair. Both implementer starts were refused, both holds were marked reached, and the coordinator opened the channel. The leader settled the overlap, wrote the shared design, had resolution phases written for both plans and closed the channel. Plan-b implemented its resolution phase and finished its first phase. The coordinator then investigated the next overlap and armed a second pair.

The run observed two defects:

- An idle orchestrator did not notice a hold armed while it waited, so its partner would have waited indefinitely.
- A second overlap between the same two plans reused the pair id and would have overwritten the first shared design.

Because the sessions were plain chats, they improvised from the bootstrap and the tool messages. The run proved nothing about the `/plan` procedure, the releases or the locks.

## rt-deepseek-v4.1-flash-002: three orchestrators and three releases

Three `/plan` orchestrators, the coordinator and three `/release` sessions ran, one release per plan in its worktree.

The coordinator armed one pair, plan-a's A1 against plan-b's B2, with plan-b leading because its B1 was committed. The pair wrote one shared design, plan-b ran its resolution phase B2r and plan-a its A1r, and A1 became `not applicable`. The coordinator parked further overlaps while a plan was paired. It judged the plan-a and plan-c render-loop overlap to be merge work once both sides were committed.

The releases ran one at a time, plan-c, then plan-b, then plan-a, each resolving its conflicts by the shared design and the done contracts. `main` ended with 23 tests, clean lints and a render that shows all three plans' work.

The README came last. The last release's document writer rewrote the root README by the README guide, without a logo because its brief named none. That release merged plan-a first and then rewrote the README on `main`, so the README described the merged product. The release workflow reaches the same result from the other side: it brings the integration branch into the plan's branch ahead of the audit. A separate logo session then drew four candidates, the driving session picked one, and the README header received it.

Two more checks ran. The coordinator was told `PLAN CLOSED` for the archived plan-c. A hand test in the same workspace proved the resource locks: a refused contender, the lock list, the reminder to the holder's parent and the hand-over.

The run observed eight gaps:

- `HOLD ARMED` named neither the partner nor the reason, and one orchestrator guessed wrong.
- An orchestrator that knew its phase was held skipped the start call, so the hold never counted as reached.
- Both orchestrators asked to move a commit from one plan branch into the other.
- The partner had no way to tell the waiting leader that its resolution phase was ready.
- A pair was armed on a phase whose implementer was already running.
- `hold_release` woke neither orchestrator.
- An archived plan stayed linked.
- A child was refused the lock its parent held, which would block an implementer deploying under its orchestrator's lock.

## rt-deepseek-v4.1-flash-003: the full test

rt-deepseek-v4.1-flash-003 is the full test: three plan orchestrators, three releases and one hotfix release that writes the program's documentation and README, all in autonomous mode. The orchestrators started through `/plan` from the workspace root, each in a session in its plan's worktree.

The orchestrators took the decisions inside their plans' scope themselves, and the driving agent answered only decisions outside that scope. Every result was accepted as reported.

The coordinator armed and settled three pairs, all around plan-a's first phase, which touched every shared file:

| Pair | Overlap | Leader | Resolution phases |
|---|---|---|---|
| A1 and B1 | Both rewrite the hit record and its single construction site | plan-b | A1r, B1r |
| A1 and C3 | The render loop that C1 already rewrote, and the progress line in it | plan-c | A1r2, C3r |
| A1 and B2 | Both rewrite the scene, and B3's box test builds on A1's hit record | plan-a | A1r3, B2r |

Every pair followed the protocol. Both sides reached their holds through the refused start call, the channel opened only then, the leader wrote the shared design, and the leader closed the channel after both resolution phases passed its check. The B1 resolution phase carried B1's whole scope, so B1 became `not applicable`. A hand test of the resource locks ran in the root again.

The three releases merged in the order plan-c, plan-b, plan-a. The first two kept their plans open and handed the shared documentation items to plan-a's release. That release merged last, resolved those items, and closed and archived all three plans. `main` ended with 20 unit tests and three command-line tests. The final render shows the composed scene: a matte center sphere, a glass sphere refracting a dull green triangle, a metal sphere and a gray ground plane.

The three plan releases did not write the root README, because no release brief asked for it and nothing in the release workflow requires a release to change the README. A documentation hotfix then ran on the run's recorded end state, started by the driver in the integration worktree. It wrote:

- the root README by the README guide,
- six documentation pages and a render pipeline diagram,
- the names of that set in the workspace's documentation slots.

It had four logo candidates drawn and chose one itself, recording the reason. It went straight to writing instead of proposing the page set first as its brief asked, and it put byte-level format detail on a technical page. Both were accepted as reported.

The driving session intervened twice in the plan rounds:

1. An implementer of a documentation-only resolution phase ran a shell-check loop for over 20 minutes of recorded wall clock without a receipt. Its orchestrator was told to stop it with one narrow follow-up.
2. In the first pair, the leader assumed it wrote only its own resolution phase, and the partner's advancer started the other. The driving session then stated what the workflow means and `/plan` leaves implicit: the leader's `DETAIL RESOLUTION` advancer writes one file in each plan. This exposed a gap in the `/plan` text. The advancer's own instructions say so, and the leader's do not, so a leader can start with the wrong picture.

## rt-deepseek-v4.1-flash-004: sessions and the release boundary

rt-deepseek-v4.1-flash-004 ran the three `/plan` orchestrators, the coordinator and the three `/release` sessions, with its sessions answered in the chat by hand. It started from the seed with each plan's first phase detailed and audited. The coordinator armed three pairs:

| Pair | Overlap | Leader | Resolution phases |
|:---|:---|:---|:---|
| A2 and B2 | The hit record and its construction site, once B1 had landed the face side and texture coordinates | plan-a | None, amended in place |
| A3 and Z1 (plan-b) | The render loop and the scene once plan-b's B3 had landed | plan-a | A3r |
| A3 and Z1 (plan-c) | The render loop and plan-c's progress line | plan-c | A3r, Z1r |

The run observed four gaps:

- The coordinator session started on `max` reasoning even though the configuration named `low`. The plugin created it without an explicit model, so the session default won.
- In both pairs around A3, the leader's `DETAIL RESOLUTION` advancer wrote only its own plan's resolution phase. The partner then waited for `RESOLVED` while the leader waited for the partner's file, and the driving session told the leader to write both.
- The driver's release briefs told plan-c and plan-b to keep their plans open until plan-a's last release. That made plan-a's release close all three and contradicted independent plan closure.
- The driver waited for the last release to close every plan ahead of the hotfix.

The run then finished as follows.

The three releases merged in the order plan-c, plan-b, plan-a. The documentation hotfix wrote the root README, behavior pages, a logo and a render-path diagram. `main` ended with 20 tests, 17 tests in the program source and three command-line tests, and the final image shows the composed scene. All three plan folders were archived. The 109 sessions include 100 subagents.

## rt-deepseek-v4.1-flash-005: the run that stalled

rt-deepseek-v4.1-flash-005 is the first recorded toy run with two halves. Both halves started at 03:05:14 on 6 December 2026, and the run stalled at 03:24:55, a recorded wall clock of 0h 19m 41s. The serial half ran 8 sessions and the parallel half 24.

No release or hotfix ran, so the run did not pass and neither half built a product.

The stall came from a held plan. The recorded wall-clock timeline, in minutes from the start:

- 3: The coordinator held plan-a's A2 and plan-b's B2.
- 12.7: The run command saw plan-a idle and began answering it with the approval line every 30 to 60 seconds. Plan-a answered each time that it was still holding, that no shared design existed yet and that only a coordinator or plan-b orchestrator message would resume it.
- 13.9: The coordinator opened the channel to plan-b.
- 16.4: Plan-b settled the shared design with plan-a and started writing the A2r resolution phase.
- 19.1: The tenth answer went to plan-a, before plan-b had sent `RESOLVED`.
- 19.7: The run stopped.

Plan-a's last answer reported the shared design in place, plan-b writing the A2r resolution phase and no `RESOLVED` sent yet, with A2's implementer still refused.

![A sequence over four lifelines, the run command, plan-a, the coordinator and plan-b, shows the recorded wall-clock timeline from the start. The coordinator sends HOLD ARMED to both plans at 3 minutes, the run command sends replies 1 to 6 to plan-a from 12.7 minutes, the coordinator opens the channel at 13.9 minutes and plan-b settles the design with plan-a at 16.4 minutes. Replies 7 to 10 follow from 17.5 minutes until the run command reaches the reply limit at 19.1 minutes and stops both halves while plan-b writes A2r with no RESOLVED sent.](/docs/assets/diagrams/toy-run-stall.svg)

At the stall, the serial half had closed A1 and was working on A2. The parallel half had closed A1, B1, C1 and C3, and A2 was held.

The run cost $0.6636 in total, $0.1797 for the serial half and $0.4838 for the parallel half.

This is the break the runs found. The hold protocol left the waiting plan's turns to reach the reply limit ahead of the partner's resolution phase, so the stall stopped both halves ahead of either release. The run is not a quality or time comparison.

## rt-deepseek-v4.1-flash-006: the run that completed

rt-deepseek-v4.1-flash-006 is the second recorded toy run with two halves, and both halves completed. Both started at 03:27:43 on 6 December 2026. The serial hotfix ended at 05:51:55, a recorded wall clock of 2h 24m 12s, and the parallel hotfix at 05:08:55, a recorded wall clock of 1h 41m 12s. The serial half ran 66 sessions and the parallel half 83.

The two halves ran the same plans in their two shapes:

- The serial half ran one plan at a time, plan-a, plan-b and plan-c, each with its release in the same order, and ended with its documentation hotfix.
- The parallel half ran the three plans at once under the coordinator. It held pairs around plan-a's A2 and A3, wrote resolution phases A2r, B2r, A3r and Z1r, released in the order plan-c, plan-b, plan-a, and ended with its documentation hotfix.

The serial half ended with 23 tests and 11 closed phases, and the parallel half with 21 tests and 15 closed phases. Both ended with the program's root README and documentation pages.

The parallel half cost $0.6312 more. [Workflow comparison](/docs/experiments/workflow-comparison.md) sets the rt-deepseek-v4.1-flash-009 halves against rt-baseline-deepseek-v4.1-flash-001.

## rt-deepseek-v4.1-flash-007: a stalled partial record

rt-deepseek-v4.1-flash-007 started both halves at 19:44:27 on 8 December 2026 and stalled at 21:01:28, a recorded wall clock of 1h 17m 1s. The serial half ran 39 sessions and cost $0.627733. The parallel half ran 83 sessions and cost $1.443009.

The stall stopped the run in the parallel half. The plan-c session there stalled when its user test did not start and the command sent to it timed out. The serial half had released plan-a and was in plan-b's first phase.

No documentation hotfix completed in either half, and plan-b and plan-c had no release in either half.

Only run data survived for rt-deepseek-v4.1-flash-007. Session records hold no messages, so model time, tool time and child-wait time cannot be computed for the run. Token totals and recorded session costs stand in the data that survived. [Methodology](/docs/experiments/methodology.md) states the coverage result for the run.

## rt-deepseek-v4.1-flash-008: completed and then recovered

rt-deepseek-v4.1-flash-008 started both halves at 21:05:23 on 8 December 2026. The parallel documentation hotfix completed at 23:01:12, a recorded wall clock of 1h 55m 49s. The serial documentation hotfix completed at 00:17:39 on 9 December 2026, a recorded wall clock of 3h 12m 16s. The serial half ran 99 sessions and cost $1.713577. The parallel half ran 110 sessions and cost $2.318548.

Both halves completed the three plans, their releases and their documentation hotfixes. The parallel half settled the plan-a and plan-b overlap through resolution phases A1r and B2r and released in the order plan-c, plan-b and plan-a. The serial half ran the plans one at a time and released each plan in turn.

The run was not recorded at the time. The driver stopped after the parallel half had finished and while the serial hotfix was still running, and the run folder was removed. The serial hotfix continued in the service and completed at 00:17:39.

The missing piece was the recording step, so sessions and final trees were recovered afterwards from the session database and snapshots:

- The recovered trees match the snapshot content for the nine snapshot worktrees.
- The serial half root had no snapshot and was reconstructed from completed writes, edits and moves.
- The serial hotfix writes completed before the folder removal were recovered. Later shared-tree updates after the removal did not happen.

## rt-deepseek-v4.1-flash-009: completed on the changed instructions

rt-deepseek-v4.1-flash-009 started both halves at 19:59:26 on 9 December 2026 and completed both halves with no stall. The parallel half ran a recorded wall clock of 1h 16m 38s and 61 sessions at a cost of $1.272749. The serial half ran a recorded wall clock of 2h 34m 37s and 57 sessions at a cost of $1.260245. The run measured the changed workflow instructions.

The serial half ran plan-a, plan-b and plan-c one at a time, released each plan in turn and ended with its documentation hotfix. The parallel half ran the three plans at once under the coordinator, released in the order plan-c, plan-b and plan-a and ended with its documentation hotfix.

The documentation hotfix blocked in both halves. The documentation writer permissions in the toy halves lacked the humanized-paragraph tool, so the documentation writers' edits were held and a writer asked a question that the run command could not answer.

The recovery ran in three steps: the question was answered by hand, the permissions were fixed in the halves, and the hotfix work was rerun through documentation writers, which completed the hotfix. The hotfix tokens include the blocked writer round and the rerun.

## Interpretation

### What the runs show

rt-deepseek-v4.1-flash-006 completed both halves with the same model and the same seed, and rt-deepseek-v4.1-flash-005 stalled. rt-deepseek-v4.1-flash-008 and rt-deepseek-v4.1-flash-009 also completed both halves, rt-deepseek-v4.1-flash-009 on the changed workflow instructions. rt-deepseek-v4.1-flash-007 stalled with no documentation hotfix completed in either half.

Across rt-deepseek-v4.1-flash-002 to rt-deepseek-v4.1-flash-004, seven hold pairs were armed at the right phases, and both sides stopped where the protocol says. The channels opened only after both stops, and every pair ended in one shared design that each plan reached through a resolution phase or an amendment of its held phase. Every release merged with its conflicts settled by the shared designs, and no plan branch ever received another plan's commits.

The releases do only what their briefs and the release workflow ask. rt-deepseek-v4.1-flash-003's three releases left the README untouched until a separate hotfix was briefed to write it.

### What that suggests

The coordination protocol works with real orchestrators on a small model. The failures observed across the runs are in the harness's messages, edge rules and driver, not in the protocol's shape.

rt-deepseek-v4.1-flash-005 shows the cost of a hold that leaves the waiting plan replying until the partner's resolution phase arrives. That is the design point a longer parallel run has to survive.

rt-deepseek-v4.1-flash-007 shows a separate driver failure in the user test stage. rt-deepseek-v4.1-flash-009 shows the documentation hotfix failing on toy workspace writer permissions and completing after a permission fix and a rerun through writers.

A test run needs a step that owns the documentation, and the harness ends every run with that hotfix.

## Limits

- One run per comparison and one run for rt-baseline-deepseek-v4.1-flash-001. Each result is one observation with one model, and a different model or a different seed may behave differently.
- The operator's role was played in every run:
  - In rt-deepseek-v4.1-flash-001 to rt-deepseek-v4.1-flash-003 an agent answered the orchestrators, rt-deepseek-v4.1-flash-003's hotfix included, and accepted their results.
  - In rt-deepseek-v4.1-flash-004 the sessions were answered in the chat.
  - The run command answered rt-deepseek-v4.1-flash-005, rt-deepseek-v4.1-flash-006 and rt-deepseek-v4.1-flash-007.
  - In rt-deepseek-v4.1-flash-008 the run command answered until the driver stopped during the serial hotfix.
  - In rt-deepseek-v4.1-flash-009 the run command answered with one documentation hotfix question answered by hand.
  - No human judged the product decisions or the acceptances in rt-deepseek-v4.1-flash-001 to rt-deepseek-v4.1-flash-003, rt-deepseek-v4.1-flash-005, rt-deepseek-v4.1-flash-006, rt-deepseek-v4.1-flash-007 and rt-deepseek-v4.1-flash-008.
- The driving session intervened twice in rt-deepseek-v4.1-flash-003's plan rounds, and rt-deepseek-v4.1-flash-004 needed the leader's resolution ownership corrected and plan-c and plan-b closed by hand. Neither run shows the resolution or release steps without help.
- rt-deepseek-v4.1-flash-001 has no transcripts in its record, so its narrative rests on the run record. Its cost and time come from the service session records.
- The recovered record for rt-deepseek-v4.1-flash-008 holds final trees and transcripts. Branch histories from the run folder did not survive, and the serial half root was reconstructed without a snapshot.
- The toy project is small. Three plans in about 1,000 lines of Rust meet in a few files, and a larger project may produce overlaps that touched-files blocks and investigators judge less reliably.
- The documentation hotfix ran on rt-deepseek-v4.1-flash-003's recorded end state, not in the same sitting as the plan rounds.
- Session costs stand as recorded in run data for rt-deepseek-v4.1-flash-007. In rt-deepseek-v4.1-flash-008 costs were computed from stored token counts at the configured rates because the session database held no cost values.
- The cost and time table prices every session with the off-peak rates. A peak-hour run costs twice those rates, and rt-deepseek-v4.1-flash-003 overlaps some peak windows.
- rt-deepseek-v4.1-flash-005 and rt-deepseek-v4.1-flash-007 are stalls, not quality or time comparisons. Their recorded wall clocks end at the stall. Only run data survived for rt-deepseek-v4.1-flash-007.

## Open questions

- A run with every answer given in the chats by a person, which would show the flow with no agent playing the operator and no intervention.
- A run on a different model for the orchestrators, which would separate the workflow's robustness from DeepSeek V4.1 Flash's.
- A larger project, where overlaps hide in callers and contracts rather than in shared files.
- The cost and time of a full run, per role.
- A hold rule or driver rule that stops a waiting plan from spending its reply budget ahead of the partner's resolution phase. Untested.
- Whether the parallel half's extra cost of $0.63 in rt-deepseek-v4.1-flash-006 is worth the overlap it buys. [Product quality](/docs/experiments/product-quality.md) scores what each half built.
