# Toy runs

This report asks whether parallel plan orchestrators under a coordinator can build one project together without merge conflicts, across every recorded test run.

**Evidence status:** Observational, one run per comparison and one baseline. **Run dates:** run001 23 November 2026, run002 23 to 24 November 2026, run003 24 November 2026, run004 24 November 2026, run005 6 December 2026, baseline 6 December 2026.

## The question

The parallel workflow claims that several plan orchestrators can work on one codebase at the same time, each on its own branch, and that a coordinator can see their overlaps coming, stop both plans before the overlapping work, and let them agree on one design that both branches then reach separately. If that holds, each plan's release merges into the integration branch with only textual conflicts that the shared designs already settle.

A claim like that cannot be checked on a production project without risking it, so the workflow runs on a toy project first. Each run asks the same question: does the whole flow work end to end with real agents, and where does it break?

## Setup

### The toy project

The toy project is a small Rust raytracer with no dependencies, described by fourteen requirements. It starts as a program that renders two spheres with flat shading to a PPM on standard output, with five tests. Three plans then extend it, each scoped so that they meet in the same files:

| Plan | Owns | Where it meets the others |
|---|---|---|
| plan-a, materials | Diffuse, metal and glass materials, a bounce loop, jittered samples per pixel | The hit record, the render loop and the scene |
| plan-b, geometry | Face side and texture coordinates on every hit, planes, triangles, bounding boxes | The hit record and the scene |
| plan-c, output | A PNG writer, the command line and a progress line | The render loop |

The plans collide on purpose: plan-a and plan-b both rewrite the hit record, plan-a and plan-c both rewrite the render loop, and plan-a and plan-b both rewrite the scene.

### The seed and the runs

The seed repository holds the start state on `seed/` branches, which no run writes: the project before any plan ran, and the workspace root with the three plans scoped. The first four runs began from that state. The seed also holds each plan's first phase detailed and audited, so a run can link the orchestrators at once. A run is one numbered pair, `run<n>/serial` and `run<n>/parallel`, each half recorded with its `main`, `plan-a`, `plan-b`, `plan-c` and `workflow` branches. run001 to run004 hold those branches directly under the run number. The baseline is its own recorded run as `baseline/main`, listed first in the runs table. From run002 on, the top-level sessions' transcripts are committed on the branch of the directory each ran in. run001 predates that convention and has none. The seed's `main` shows the latest run.

A run never sees an earlier run, so its agents cannot copy an earlier solution. `toy/run.py new` builds each half's workspace from the `seed/` branches only, removes the remotes after the fetch, and writes a configuration that denies file access outside the half. When the global OpenCode configuration already loads this repository's plugins, the half uses them as loaded. Otherwise the configuration loads them and denies the globally loaded copies of the same plugins. A shell command that deliberately searches the home directory can find the seed.

### The run and the baseline

`toy/run.py` creates, drives and records one run and the baseline from the same seed and the same model. Its driving code is `toy/drive.py`, an internal helper.

- A run is one pair. The serial half is the workflow with no coordinator. One plan runs, its release merges and archives it, and the next plan starts, in the order plan-a, plan-b, plan-c. The parallel half is the workflow with one `/plan` orchestrator per plan, linked to the coordinator, and its three releases in the order plan-c, plan-b, plan-a. Each half ends with its documentation hotfix.
- The baseline is one plain session with no workflow plugin. It works in a checkout of the seed's `seed/main` branch with `toy/baseline/AGENTS.md` and `toy/baseline/plans.md`. The roadmap covers the three areas of the raytracer, their tests, and one documentation and README release at the end. Its final message ends with the line `ALL PLANS COMPLETE`.

`python toy/run.py new` creates the pair and starts both halves in two threads so their sessions start in the same minute. After its releases each half starts its hotfix, answers it with the approval line and waits for `HOTFIX COMPLETE`. The command answers each idle plan orchestrator from the plan's status table: a plan with open phases gets one approval line, and a finished plan starts its release. It waits while any session below the orchestrator is still running, so a background subagent's result wakes its parent before the next reply, and it leaves a coordinator-held plan alone until the coordinator or the partner orchestrator resumes it. Each session has a reply limit from `toy/toy.json`, and the first session that reaches it stops both halves. The command writes both halves' `run-summary.md` after the hotfixes, or at the stall, with the wall clock, the uncached read, cached read, uncached write and cached write tokens, the cost, the session count and a per-session table. Each half's clock starts at the earliest session of either half and ends at its own hotfix. A stall gives both the same end and names the half, the session and its last message. The cost is calculated from the token counts with the four rates in `toy/costs.json`: uncached read, cached read, uncached write (output and reasoning) and cached write. DeepSeek prices both writes at the output price. The provider's cost field is ignored. A peak-hour run costs twice the configured rates. The command then records both halves and rebuilds the seed's `main` from the parallel half.

`python toy/run.py <n>` resumes a stopped run and finishes it the same way. `python toy/run.py baseline` drives the baseline, writes its summary, records it as `baseline/main`, and adds its row first in the seed's runs table by refreshing only the published `README.md` on `main`. The baseline never becomes the seed's `main` code. `python toy/run.py discard <n>` and `python toy/run.py discard baseline` delete a test checkout without recording it.

### Models and roles

Every role ran DeepSeek V4.1 Flash on the `low` variant. run004's coordinator started on `max` because the plugin created the session without an explicit model, and the user switched it to `low` before the run's work. The other sessions ran `low`. No person typed an answer in run001 to run003. A driving agent started their sessions through the service API and answered the orchestrators, run003's documentation hotfix included. run004 was started by `toy/drive.py`, and the user answered its sessions. `toy/run.py` starts the sessions through its driving helper and answers each idle orchestrator from the state on disk. A question the approval line cannot settle stays in the session until the reply limit stops the run.

## Results

| Measure | run001 | run002 | run003 | run004 |
|---|---|---|---|---|
| Orchestrators | 2 plain chat sessions | 3 `/plan` | 3 `/plan`, autonomous mode | 3 `/plan`, autonomous mode |
| Hold pairs settled | 1, and a second armed | 1 | 3 | 3 |
| Releases merged into `main` | 0 | 3 | 3, then 1 documentation hotfix | 3, then 1 documentation hotfix |
| Root rounds recorded | 16 | 96 | 134, then 1 | 115, then 1 |
| Tests on `main` at the end | 5 | 23 | 23 | 20 |
| Phases closed as `done` | 2 | 13 | 17 | 14 |
| Root README written by the README guide | No | Yes, without a logo | Yes, with a logo | Yes, with a logo |

### Cost and time

The cost covers every session in the run, subagents and the coordinator included, priced at the off-peak DeepSeek V4.1 Flash rates in `toy/costs.json`. The wall clock runs from the first session to the run's end. Run005 ends at its stall.

| Run | Outcome | Sessions | Wall clock | Cost |
|---|---|---|---|---|
| run001 | done | 18 | 5h 18m 08s | $0.6981 |
| run002 | done | 114 | 2h 06m 32s | $2.6033 |
| run003 | done | 123 | 7h 20m 41s | $3.5036 |
| run004 | done | 109 | 2h 36m 12s | $2.9047 |
| run005 | stalled | 32 | 0h 19m 41s | $0.6636 |
| baseline | done | 1 | 0h 23m 28s | $0.0960 |

The run005 serial half cost $0.1797 over 8 sessions and the parallel half $0.4838 over 24. The run stopped at the parallel plan-a reply limit while that plan waited under a coordinator hold. A peak-hour run costs twice these rates.

### run001: plumbing

Two plain chat sessions, not `/plan` orchestrators, ran in the plan-a and plan-b worktrees, linked through `/coordinator-link` and prompted once each to start their first implementer.

The coordinator saw on the second link that both active phases change the hit record, started a conflict investigator on its own, received `HOOK SET` with a precise reason and armed the pair. Both implementer starts were refused, both holds were marked reached, and the coordinator opened the channel. The leader settled the overlap, wrote the shared design, had resolution phases written for both plans and closed the channel. plan-b implemented its resolution phase and finished its first phase, and the coordinator then investigated the next overlap and armed a second pair.

The run found two defects. An idle orchestrator never noticed a hold armed while it waited, so its partner would have waited forever, and `hold_arm` now messages both orchestrators. A second overlap between the same two plans reused the pair id and would have overwritten the first shared design, and pair ids now include the held phases.

Because the sessions were plain chats, they improvised from the bootstrap and the tool messages, and the run proved nothing about the `/plan` procedure, the releases or the locks.

### run002: three orchestrators and three releases

Three `/plan` orchestrators, the coordinator and three `/release` sessions ran, one release per plan in its worktree. The coordinator armed one pair, plan-a's A1 against plan-b's B2, with plan-b leading because its B1 was already committed. The pair wrote one shared design, plan-b ran its resolution phase B2r and plan-a its A1r, and A1 became `not applicable`. The coordinator parked further overlaps while a plan was paired, and judged the plan-a and plan-c render-loop overlap to be merge work once both sides were committed.

The releases ran one at a time, plan-c, then plan-b, then plan-a, each resolving its conflicts by the shared design and the done contracts. `main` ended with 23 tests, clean lints and a render that shows all three plans' work. The last release's document writer rewrote the root README by the README guide, without a logo because its brief named none. That release merged plan-a first and rewrote the README on `main` afterwards, so the README described the merged product. The release workflow brings the integration branch into the plan's branch before the audit instead, and reaches the same result from the other side. Afterwards a separate logo session drew four candidates, the driving session picked one, and the README header received it. The coordinator was told `PLAN CLOSED` for the archived plan-c. A hand test in the same workspace proved the resource locks: a refused contender, the lock list, the reminder to the holder's parent and the hand-over.

The run found and fixed seven defects in the workflow:

- `HOLD ARMED` named neither the partner nor the reason, and one orchestrator guessed wrong. It now names the partner phase, the reason and the leader.
- An orchestrator that knew its phase was held skipped the start call, so the hold never counted as reached. `HOLD ARMED` and `/plan` now say to make the call.
- Both orchestrators asked to move a commit from one plan branch into the other. `/plan` now forbids moving commits between plan branches.
- The partner had no way to tell the waiting leader that its resolution phase was ready, which `channel_notify` now covers.
- A pair was armed on a phase whose implementer was already running. The feed now reports `IMPLEMENTER STARTED`, `hold_arm` refuses such a phase, and that side leads.
- `hold_release` woke neither orchestrator, and now tells both.
- An archived plan stayed linked, and is now unlinked at its worktree's next round or plugin load.

The lock test also found that a child was refused the lock its parent held, which would block an implementer deploying under its orchestrator's lock. A child now works under an ancestor's lock.

### run003: the full test

run003 is the full test: three plan orchestrators, three releases and one hotfix release that writes the program's documentation and README, all in autonomous mode. The orchestrators took the decisions inside their plans' scope themselves, the driving agent answered only where a decision had to be the user's, and every result was accepted as reported. The orchestrators started through `/plan` from the workspace root, each in a new session in its plan's worktree.

The coordinator armed and settled three pairs, all around plan-a's first phase, which touched every shared file:

| Pair | Overlap | Leader | Resolution phases |
|---|---|---|---|
| A1 and B1 | Both rewrite the hit record and its single construction site | plan-b | A1r, B1r |
| A1 and C3 | The render loop that C1 already rewrote, and the progress line in it | plan-c | A1r2, C3r |
| A1 and B2 | Both rewrite the scene, and B3's box test builds on A1's hit record | plan-a | A1r3, B2r |

Every pair followed the protocol: both sides reached their holds through the refused start call, the channel opened only then, the leader wrote the shared design, and the leader closed the channel after both resolution phases passed its check. The B1 resolution phase carried B1's whole scope, so B1 became `not applicable`. A hand test of the resource locks ran in the root again.

The three releases merged in the order plan-c, plan-b, plan-a. The first two kept their plans open and handed the shared documentation items to plan-a's release, which merged last, resolved those items, and closed and archived all three plans. `main` ended with 20 unit tests and three command-line tests, and the final render shows the composed scene: a matte centre sphere, a glass sphere refracting a dull green triangle, a metal sphere and a grey ground plane.

The three plan releases did not write the root README, because no release brief asked for it and nothing in the release workflow requires a release to change the README. A documentation hotfix then ran on the run's recorded end state, started by `toy/drive.py` in the integration worktree. It wrote the root README by the README guide, six documentation pages and a render pipeline diagram, and named the new set in the workspace's documentation slots. It had four logo candidates drawn and chose one itself, recording the reason. It went straight to writing instead of proposing the page set first as its brief asked, and it put byte-level format detail on a technical page. Both were accepted as reported.

The driving session intervened twice in the plan rounds. An implementer of a documentation-only resolution phase ran a shell-check loop for over 20 minutes without a receipt, and its orchestrator was told to stop it with one narrow follow-up.

The second intervention exposed a gap in the `/plan` text. In the first pair, the leader assumed it wrote only its own resolution phase, and the partner's advancer started the other. The driving session then stated what the workflow means and `/plan` leaves implicit: the leader's `DETAIL RESOLUTION` advancer writes one file in each plan. The advancer's own instructions say so, and the leader's do not, so a leader can start with the wrong picture.

### run004: the new sessions and the release boundary

run004 ran the three `/plan` orchestrators, the coordinator and the three `/release` sessions through `toy/drive.py`, with the user answering the sessions. It started from the seed with each plan's first phase detailed and audited. The coordinator armed three pairs:

| Pair | Overlap | Leader | Resolution phases |
|---|---|---|---|
| A2 and B2 | The hit record and its construction site, after B1 had landed the face side and texture coordinates | plan-a | A2r, B2r |
| A3 and Z1 (plan-b) | The render loop and the scene after plan-b's B3 | plan-a | A3r, Z1r |
| A3 and Z1 (plan-c) | The render loop and plan-c's progress line | plan-c | A3r, Z1r |

The run found four defects:

- The coordinator session started on `max` reasoning even though `LOCAL/models.json` and the stamped `coordinator.md` both name `low`. The plugin created it without an explicit model, so the session default won. It now passes `opencode.coordinator` explicitly and has a regression test.
- In both pairs, the leader's `DETAIL RESOLUTION` advancer wrote only its own plan's resolution phase. The partner then waited for `RESOLVED` while the leader waited for the partner's file. The user had to tell the leader to write both. `/plan` and `phase-advancer.md` now say the leader's one advancer writes both files, the partner writes none, and `channel_close` refuses unless both `<held-id>r` rows exist.
- The driver's release briefs told plan-c and plan-b to keep their plans open until plan-a's last release, which made plan-a's release close all three and contradicted independent plan closure. Each release now merges and archives its own plan and hands any later plan's docs-pass item forward.
- The driver waited for the last release to close every plan before starting the hotfix; it now waits for each release to close its own plan. The hotfix runs after all three.

The three releases merged in the order plan-c, plan-b, plan-a, and the documentation hotfix wrote the root README, behaviour pages, a logo and a render-path diagram. `main` ended with 20 tests (17 in `src/`, three command-line tests), and the final image shows the composed scene. All three plan folders were archived.

## Interpretation

The coordination protocol works with real orchestrators on a small model. Across run002 to run004, seven hold pairs were armed at the right phases, both sides stopped where the protocol says, the channels opened only after both stops, and every pair ended in one shared design and a resolution phase per plan. Every release merged with its conflicts settled by the shared designs, and no plan branch ever received another plan's commits.

The defects the runs found were in the workflow's messages and edge rules, not in the protocol's shape. Each one, from a hold that never woke an idle orchestrator to a child refused its parent's lock, was fixed and did not recur in a later run.

The releases do only what their briefs and the release workflow ask. run003's three releases left the README untouched until a separate hotfix was briefed to write it, so a test run needs a step that owns the documentation, and the driver now ends every run with that hotfix.

## Limits

- One run per comparison and one baseline. Each result is one observation with one model, and a different model or a different seed may behave differently.
- The user's role was played. In every run an agent answered the orchestrators, run003's hotfix included, and accepted their results, so no human judged the product decisions or the acceptances.
- The driving session intervened twice in run003's plan rounds, and run004 needed the user to correct the leader's resolution ownership and to close plan-c and plan-b. Neither run shows the resolution or release steps without help.
- run001 has no committed transcripts, so its narrative rests on the run record. Its cost and time come from the service's session records.
- The toy project is small. Three plans in about 1,000 lines of Rust meet in a few files, and a larger project may produce overlaps that touched-files blocks and investigators judge less reliably.
- The documentation hotfix ran later, on run003's recorded end state, not in the same sitting as the plan rounds.
- Costs are recorded per session in the transcripts from run002 on. The cost and time table prices every session with the off-peak rates in `toy/costs.json`. A peak-hour run costs twice those rates.

## Open questions

- A run with every answer given in the chats by a person, which would show the flow with no agent playing the user and no intervention.
- A run on a different model for the orchestrators, which would separate the workflow's robustness from DeepSeek V4.1 Flash's.
- A larger project, where overlaps hide in callers and contracts rather than in shared files.
- The cost and time of a full run, per role.
