# Toy runs

This page indexes every recorded toy run with its date, sessions, wall clock, cost, tokens, tests, outcome and quality.

**Evidence status:** Observational, recorded runs without controlled repetition. Every session used DeepSeek V4.1 Flash at the low variant, apart from the coordinator in `rt-deepseek-v4.1-flash-004`, which started at max and switched to low for the work.

- Fifteen records cover one baseline, four single runs and five serial and parallel pairs.
- Nine workflow records built a scored product. Their costs run from $1.2602 to $3.5036 and their wall clocks from 1h 16m 38s to 7h 20m 41s.
- `rt-deepseek-v4.1-flash-001` merged no release and built no product. `rt-deepseek-v4.1-flash-005` stalled before any release completed, and `rt-deepseek-v4.1-flash-007` stalled after its serial half released plan-a.
- The baseline cost $0.0960 and took 0h 23m 28s.

Three pages build on these numbers. [Workflow end to end](/docs/experiments/workflow-end-to-end.md) tells what happened in each run. [Workflow comparison](/docs/experiments/workflow-comparison.md) sets the baseline against the halves of `rt-deepseek-v4.1-flash-009`. [Product quality](/docs/experiments/product-quality.md) explains the quality scores. [Methodology](/docs/experiments/methodology.md) states the limits of the measurements behind every column.

## All records

The four single runs stand alone, and each pair contributes one row per half. Cost uses the off-peak DeepSeek rates, and a peak-hour run costs twice these rates. `rt-deepseek-v4.1-flash-003` overlaps peak windows, so a first-party peak bill for that run sits higher than the table value.

Phases done reads None for the baseline, because the baseline keeps no plan status table. Quality carries two columns, one for the first round and one for the anchor round, and the next section states the limit on comparing them.

| Run | Date | Sessions | Wall clock | Cost | Tests on main | Phases done | Outcome | Quality, first round | Quality, anchor round (median of three passes) |
|:---|:---|:---|:---|:---|:---|:---|:---|:---|:---|
| rt-baseline-deepseek-v4.1-flash-001 | 6 December 2026 | 1 | 0h 23m 28s | $0.0960 | 27 | None | Done | 92.0 | 91.0 |
| rt-deepseek-v4.1-flash-001 | 23 November 2026 | 18 | 5h 18m 08s | $0.6981 | 5 | 2 | Done | No product | Not scored |
| rt-deepseek-v4.1-flash-002 | 23 to 24 November 2026 | 114 | 2h 09m 34s | $2.6033 | 23 | 13 | Done | 91.3 | Not scored |
| rt-deepseek-v4.1-flash-003 | 24 November 2026 | 123 | 7h 20m 41s | $3.5036 | 23 | 17 | Done | 98.0 | Not scored |
| rt-deepseek-v4.1-flash-004 | 24 November 2026 | 109 | 2h 37m 35s | $2.9047 | 20 | 14 | Done | 94.3 | Not scored |
| rt-deepseek-v4.1-flash-005 serial | 6 December 2026 | 8 | 0h 19m 41s to the stall | $0.1797 | 5 | 1 | Stalled | No product | Not scored |
| rt-deepseek-v4.1-flash-005 parallel | 6 December 2026 | 24 | 0h 19m 41s to the stall | $0.4838 | 5 | 4 | Stalled | No product | Not scored |
| rt-deepseek-v4.1-flash-006 serial | 6 December 2026 | 66 | 2h 24m 12s | $1.3796 | 23 | 11 | Done | 92.7 | Not scored |
| rt-deepseek-v4.1-flash-006 parallel | 6 December 2026 | 83 | 1h 41m 12s | $2.0108 | 21 | 15 | Done | 95.3 | Not scored |
| rt-deepseek-v4.1-flash-007 serial | 8 December 2026 | 39 | 1h 17m 01s to the stall | $0.6277 | 12 | 6 | Stalled | Not scored | Not scored |
| rt-deepseek-v4.1-flash-007 parallel | 8 December 2026 | 83 | 1h 17m 01s to the stall | $1.4430 | 5 | 7 | Stalled | Not scored | Not scored |
| rt-deepseek-v4.1-flash-008 serial | 8 to 9 December 2026 | 99 | 3h 12m 16s | $1.7136 | 23 | 16 | Done | Not scored | 80.0 |
| rt-deepseek-v4.1-flash-008 parallel | 8 December 2026 | 110 | 1h 55m 49s | $2.3185 | 27 | 18 | Done | Not scored | 90.3 |
| rt-deepseek-v4.1-flash-009 serial | 9 December 2026 | 57 | 2h 34m 37s | $1.2602 | 23 | 14 | Done | Not scored | 94.3 |
| rt-deepseek-v4.1-flash-009 parallel | 9 December 2026 | 61 | 1h 16m 38s | $1.2727 | 24 | 14 | Done | Not scored | 96.0 |

No product means the run holds the starting program on its main branch, which fails the quality gate. `rt-deepseek-v4.1-flash-001` merged no release, and `rt-deepseek-v4.1-flash-005` completed no release. In `rt-deepseek-v4.1-flash-007` the serial half released plan-a before the pair stalled.

![Bars show the cost of every recorded run and half at off-peak rates. The baseline bar is the shortest at $0.10, and the longest bar belongs to rt-deepseek-v4.1-flash-003 at $3.50.](/docs/assets/charts/run-costs.svg)

## Quality scores

Two scoring rounds produced the quality columns, and the rounds stay separate. The first round scored the baseline and five records from `rt-deepseek-v4.1-flash-002` to `rt-deepseek-v4.1-flash-006` (`rt-deepseek-v4.1-flash-002`, `-003`, `-004` and both halves of `-006`). The anchor round scored the baseline and the four halves of `rt-deepseek-v4.1-flash-008` and `rt-deepseek-v4.1-flash-009`. A cell reading Not scored marks a record outside that round. Single-pass December figures are not shown.

The baseline tree carries identical bytes in both rounds. The first round scored it at 92.0 points and the anchor round at 91.0 points, with passes of 89, 91 and 91. Per-pass totals vary by at most 2.0 points within a tree in the anchor round. [Methodology](/docs/experiments/methodology.md) states the measurement limits behind both rounds, and [Product quality](/docs/experiments/product-quality.md) gives the score parts.

## Token counts

Cached write is zero in every record. Uncached write includes reasoning tokens.

| Run | Uncached read | Cached read | Uncached write |
|---|---|---|---|
| rt-baseline-deepseek-v4.1-flash-001 | 164605 | 7902464 | 79387 |
| rt-deepseek-v4.1-flash-001 | 1946823 | 24855424 | 552540 |
| rt-deepseek-v4.1-flash-002 | 7580984 | 98762880 | 1949821 |
| rt-deepseek-v4.1-flash-003 | 10257233 | 146077696 | 2544719 |
| rt-deepseek-v4.1-flash-004 | 8313886 | 119747840 | 2163904 |
| rt-deepseek-v4.1-flash-005 serial | 550192 | 5030016 | 136874 |
| rt-deepseek-v4.1-flash-005 parallel | 1404909 | 16706048 | 371642 |
| rt-deepseek-v4.1-flash-006 serial | 3839198 | 58119296 | 1049001 |
| rt-deepseek-v4.1-flash-006 parallel | 5606412 | 89071360 | 1504312 |
| rt-deepseek-v4.1-flash-007 serial | 1953143 | 25112448 | 432381 |
| rt-deepseek-v4.1-flash-007 parallel | 4126463 | 55820544 | 1094294 |
| rt-deepseek-v4.1-flash-008 serial | 4983399 | 74002688 | 1240096 |
| rt-deepseek-v4.1-flash-008 parallel | 6470840 | 115410816 | 1669485 |
| rt-deepseek-v4.1-flash-009 serial | 3527475 | 51712640 | 959976 |
| rt-deepseek-v4.1-flash-009 parallel | 3399362 | 57353344 | 984634 |

## Each run

The [toy raytracer repository](https://github.com/aaronpiipponen/toy-raytracer) lists a branch for every run in the table.

### rt-baseline-deepseek-v4.1-flash-001

One plain session ran with no workflow plugin. The run ended with a root README and documentation pages.

### rt-deepseek-v4.1-flash-001

A single run used two plain chat sessions in place of plan orchestrators. The run merged no release and ended with no root README from the README guide.

### rt-deepseek-v4.1-flash-002

A single run used three plan orchestrators and three releases. The run ended with a root README with a logo.

### rt-deepseek-v4.1-flash-003

A single run used three plan orchestrators in autonomous mode and three releases. The run ended with a root README with a logo, documentation pages and a render pipeline diagram.

### rt-deepseek-v4.1-flash-004

A single run used three plan orchestrators, three releases and a documentation hotfix. The coordinator started at max and switched to low for the work, and the 109 sessions include 100 subagents. The run ended with a root README with a logo, behavior pages and a render path diagram.

### rt-deepseek-v4.1-flash-005

A pair stalled. Both halves started at 03:05:14 and stopped at 03:24:55, when the parallel plan-a session reached its reply limit while a coordinator hold kept it waiting for the shared design agreement. The serial half stopped with the pair.

At the stall, the serial half had closed A1 and was working on A2. The parallel half had closed A1, B1, C1 and C3, and A2 sat under a hold. No release or hotfix ran, so both halves end with the starting program and neither half built a product. The pair cost $0.6636 in total.

### rt-deepseek-v4.1-flash-006

A pair completed. Both halves started at 03:27:43. The serial hotfix ended at 05:51:55 and the parallel hotfix at 05:08:55, so the parallel half finished 43 minutes sooner and cost $0.6312 more. Both halves ended with a root README, documentation pages and a render pipeline diagram.

### rt-deepseek-v4.1-flash-007

A pair stalled at 21:01:28 on 8 December 2026, 1h 17m 01s after both halves started. The record holds session counts, token counts and cost for each half and carries no quality score, because no scoring round covers this pair. The serial half had released plan-a and advanced into plan-b. The parallel half stopped during plan-c, and the serial half stopped with it. Neither half completed the pair, and the pair cost $2.0707 in total.

### rt-deepseek-v4.1-flash-008

A pair completed with releases and a documentation hotfix in each half. The session records for this pair were recovered from the session database after the run, because the run recorded no sessions at the time. This pair ran with the instruction files in place before the cuts that [Context cuts](/docs/experiments/context-cuts.md) measures, and its halves scored 80.0 and 90.3 points in the anchor round.

### rt-deepseek-v4.1-flash-009

A pair completed with releases and a documentation hotfix in each half. This pair ran with the changed instruction files, and its halves scored 94.3 and 96.0 points in the anchor round. The documentation hotfix in each half needed one manual answer and a permission fix for its documentation writers. One writer round was blocked in each half and the hotfix work ran through the writers a second time, so the hotfix used more tokens than the intended writer flow.
