# Workflow comparison

One plain session and the two halves of rt-deepseek-v4.1-flash-009 built the same toy product, with the parallel half 1h 10m 50s shorter in normalized time at nearly the same cost.

This log reports one baseline and one toy run without controlled repetition.

All three used DeepSeek V4.1 Flash on the `low` variant at off-peak rates. The baseline ran on 6 December 2026 and the toy run rt-deepseek-v4.1-flash-009 ran on 9 December 2026.

Serial against parallel inside rt-deepseek-v4.1-flash-009 is the direct comparison. The baseline comparison crosses runs and carries the limits stated in [Methodology](/docs/experiments/methodology.md).

[Toy runs](/docs/experiments/toy-runs.md) lists every recorded run, and [Workflow end to end](/docs/experiments/workflow-end-to-end.md) narrates the toy run.

## Results

| Measure | Baseline rt-baseline-deepseek-v4.1-flash-001 | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|:---|:---|:---|:---|
| Sessions | 1 | 57 | 61 |
| Recorded wall clock | 0h 23m 28s | 2h 34m 37s | 1h 16m 38s |
| Normalized time | Not measured | 2h 23m 19s | 1h 12m 29s |
| Uncached read | 164605 | 3527475 | 3399362 |
| Cached read | 7902464 | 51712640 | 57353344 |
| Uncached write | 79387 | 959976 | 984634 |
| Cached write | 0 | 0 | 0 |
| Cost | $0.0960 | $1.2602 | $1.2727 |
| Quality /100 (re-score) | 91.8 | 92.5 | 97.5 |
| Tests on `main` | 27 | 23 | 24 |
| Phases closed as done | None, no plan status table | 14 | 14 |

The baseline quality is the re-score of the baseline tree as anchor branch rt-deepseek-v4.1-flash-001/baseline/main at 91.8 points. The rt-deepseek-v4.1-flash-009 serial half carries a delta of +0.7 and the parallel half a delta of +6.5 against that anchor.

Two differences stand out:

- The parallel half is 1h 10m 50s shorter than the serial half in normalized time and costs $0.0125 more, about 1% more at off-peak rates.
- The workflow halves cost about 13 times the baseline cost.

No coordinator hold was armed in the parallel half. The section on where the time goes states the investigation outcome and the merge reconciliation used when holds do not arm.

## Where the time goes

Normalized time replays each assistant message generation at 100 tokens per second on its output and reasoning tokens, gives each tool its recorded duration, includes child sessions recursively, preserves overlapping work on the critical path, and gives provider waits and pauses zero time. The replay prices generation at a fixed external reference of 100 tokens per second, independent of the run's generation speed. [Methodology](/docs/experiments/methodology.md) states the full definitions.

The serial half runs plan-a, plan-b and plan-c one after another, each followed by its release, and ends with its documentation hotfix. The parallel half runs the three plans at once under the coordinator, releases in the order plan-c, plan-b and plan-a, and ends with its documentation hotfix. Parallel plan work overlaps, and the replay keeps that overlap on the critical path, so the parallel half's normalized time is 1h 12m 29s against 2h 23m 19s in the serial half, 1h 10m 50s shorter.

No hold was armed in the parallel half. The coordinator ran three conflict investigations, two at the start of the run and a settlement investigation for the glass phase during the run. Each investigation returned no hold because the overlapping phases had already started implementation.

Plan-a detailed its samples phase before its glass phase and implemented glass last in the parallel half. Shared record and render changes were reconciled when the releases merged the plan branches. The holding window closed before the investigations returned, so this run measures overlapped plans with release-time reconciliation and with coordinator stopping power unexercised.

## Where session time goes

Session records divide wall time into four parts:

- Model time covers generation intervals.
- Tool time covers tool intervals.
- Child-wait time covers waiting for direct child sessions.
- Other time is the remainder of session wall time.

Normalized time replays each assistant message generation at 100 tokens per second on its output and reasoning tokens, gives each tool its recorded duration, includes child sessions recursively, preserves overlapping work on the critical path, and gives provider waits and pauses zero time.

A pause is a gap of at least 60 seconds between generation intervals with no overlapping tool interval. Pause totals are compatible with provider rate limits and are not proof of rate limits. [Methodology](/docs/experiments/methodology.md) states the full definitions.

| Time measure | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|:---|:---|:---|
| Recorded wall clock | 2h 34m 37s | 1h 16m 38s |
| Model time | 2h 54m 3s | 3h 22m 12s |
| Tool time | 27m 5s | 41m 30s |
| Child-wait time | 1h 56m 56s | 1h 51m 26s |
| Other time | 16m 21s | 55m 31s |
| Normalized time | 2h 23m 19s | 1h 12m 29s |
| Pauses | 26 pauses totaling 1h 50m 47s | 40 pauses totaling 2h 11m 17s |

Normalized time is 2h 23m 19s in the serial half and 1h 12m 29s in the parallel half, a difference of 1h 10m 50s. Parallel sessions reached 12 concurrent sessions against 5 concurrent sessions in the serial half. The replay prices generation at 100 tokens per second, keeps tool time real, includes child sessions recursively and preserves overlaps on the critical path.

Other time in the parallel half includes 39m 41s recorded in the coordinator session. Pause totals sum across sessions and sessions overlap in the parallel half, so pause totals compare as recorded session totals and exceed elapsed wall clock.

## Where the money goes

Each session works under one top-level session. The groups are the plan orchestrators, the coordinator, the plan releases and the documentation hotfix, each with subagents.

![Two stacked bars priced at off-peak rates. The serial half spends $0.9189 under the plan orchestrators, $0.0000 under the coordinator, $0.0773 under the plan releases and $0.2641 under the documentation hotfix. The parallel half spends $0.9226 under the plan orchestrators, $0.0712 under the coordinator, $0.0777 under the plan releases and $0.2012 under the documentation hotfix.](/docs/assets/charts/rt-deepseek-v4.1-flash-009-cost-by-owner.svg)

| Top-level session | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|---|---|---|
| Plan orchestrators and their subagents | $0.9189 | $0.9226 |
| Coordinator and its conflict investigators | $0.0000 | $0.0712 |
| Plan releases and their subagents | $0.0773 | $0.0777 |
| Documentation hotfix and its subagents | $0.2641 | $0.2012 |
| Total | $1.2602 | $1.2727 |

Owner values round independently at four decimals, so the rounded serial values differ from the serial total by $0.0001.

Plans cost nearly the same in both halves because both halves closed the same 14 phases and neither half added resolution phases.

In the parallel half, the coordinator adds $0.0712, plans add $0.0037 more and releases add $0.0005 more, while the hotfix spends $0.0629 less. The net difference is $0.0125.

The coordinator cost covers the coordinator session and three conflict investigator sessions. No hold and no channel resulted from those investigations.

The hotfix cost includes extra writer work in both halves. A documentation writer was blocked from running a required documentation check by a permission setting in the toy workspace and asked a question that was answered manually. The writer round ran again after the permission setting was fixed in each half. One blocked writer round plus the rerun therefore sits inside the hotfix totals of $0.2641 and $0.2012 and exceeds the intended writer flow.

## Product quality

All three products pass the build, test, clippy and format gate and end with a root README and documentation pages. Scores come from the pre-plan DeepSeek raytracer re-score under raytracer rubric version 3. Parts are rounded to one decimal, and totals round from the unrounded part scores.

| Rubric part | Anchor rt-deepseek-v4.1-flash-001/baseline/main | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|:---|:---|:---|:---|
| Requirements /40 | 40.0 | 40.0 | 40.0 |
| Code /20 | 17.5 | 16.2 | 17.5 |
| Tests /15 | 14.2 | 15.0 | 15.0 |
| Documentation /15 | 10.0 | 14.6 | 15.0 |
| Hygiene /10 | 10.0 | 6.7 | 10.0 |
| Total /100 | 91.8 | 92.5 | 97.5 |

Against the anchor at 91.8 points, the rt-deepseek-v4.1-flash-009 serial half scores 92.5 points, a delta of +0.7, and the parallel half scores 97.5 points, a delta of +6.5. The serial half's paired part deltas are +4.6 documentation, +0.8 tests, -1.2 code and -3.3 hygiene. The parallel half's paired part deltas are +5.0 documentation and +1.5 tests, with zero on the other parts.

Each branch receives three paired passes against the anchor tree, each pass carries evidence for every judged item, and the median in-session part difference forms each part delta. The judge model is configured separately from the run model. The judge model of the pre-plan DeepSeek raytracer re-score is `commandcode/deepseek/deepseek-v4.1-flash#low`, a different judge from Ember round 001 at `opencode-go/deepseek-v4.1-flash#low`. The committed score files carry no judge stamps, so judge identity rests on the run records.

[Raytracer toy results](/docs/experiments/raytracer-toy-results.md) reports the full re-score group, and [Product quality](/docs/experiments/product-quality.md) states the rubric and lists each scored branch's scores and points lost.

## Limits

Serial against parallel inside rt-deepseek-v4.1-flash-009 is the direct comparison. A comparison with the baseline crosses runs and carries the limits stated in [Methodology](/docs/experiments/methodology.md).

One baseline and one toy run ran with one model, one variant and one seed, with no controlled repetition. A single toy run bounds any generalization from the times, costs and scores.

The toy product fits in one plain session. The comparison therefore measures workflow shape and overlap overhead on a small job. Effects that need larger work spread over many sessions, including context growth in long sessions and review over a long plan, fall outside this measurement.

No hold was armed in the parallel half, so this run gives no evidence about hold waiting, settlement channels or resolution phases.

Costs use off-peak DeepSeek rates. Peak rates are twice the off-peak rates.

Measured text fit depends on the fonts in the rendering environment. A label near a shape edge can fit in one environment and overflow in another.

The pre-plan DeepSeek raytracer re-score is a separate group, judged by `commandcode/deepseek/deepseek-v4.1-flash#low`. The committed score files carry no judge stamps, so judge identity rests on the run records.

## Open questions

- A second baseline and toy run, to show whether the 1h 10m 50s normalized-time difference at nearly equal cost repeats.
- A toy run in which holds arm before implementers start, to measure hold waiting and resolution work.
- A toy run on a different model or variant, to separate workflow shape from the generation and pause pattern of DeepSeek V4.1 Flash on the `low` variant.
