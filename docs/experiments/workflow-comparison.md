# Workflow comparison

One plain session and the two halves of rt-deepseek-v4.1-flash-009 built the same toy product, with the parallel half finishing in half the serial time at nearly the same cost.

**Evidence status:** Observational, one baseline and one run pair with no controlled repetition. All three used DeepSeek V4.1 Flash on the `low` variant at off-peak rates. The baseline ran on 6 December 2026 and the pair rt-deepseek-v4.1-flash-009 ran on 9 December 2026.

Serial against parallel inside rt-deepseek-v4.1-flash-009 is the direct comparison. The baseline comparison crosses runs and carries the limits stated in [Methodology](/docs/experiments/methodology.md).

[Toy runs](/docs/experiments/toy-runs.md) lists every recorded run, and [Workflow end to end](/docs/experiments/workflow-end-to-end.md) narrates the pair.

## Results

| Measure | Baseline rt-baseline-deepseek-v4.1-flash-001 | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|:---|:---|:---|:---|
| Sessions | 1 | 57 | 61 |
| Wall clock | 0h 23m 28s | 2h 34m 37s | 1h 16m 38s |
| Uncached read | 164605 | 3527475 | 3399362 |
| Cached read | 7902464 | 51712640 | 57353344 |
| Uncached write | 79387 | 959976 | 984634 |
| Cached write | 0 | 0 | 0 |
| Cost | $0.0960 | $1.2602 | $1.2727 |
| Quality /100 | 91.0 | 94.3 | 96.0 |
| Tests on `main` | 27 | 23 | 24 |
| Phases closed as done | None, no plan status table | 14 | 14 |

Three differences stand out:

- The parallel half finished 78 minutes sooner than the serial half and cost $0.0125 more, about 1% more at off-peak rates.
- The workflow halves cost about 13 times the baseline cost.
- Their wall clocks were 6.6 times and 3.3 times the baseline wall clock in the serial and parallel halves.

No coordinator hold was armed in the parallel half. The timeline section states the investigation outcome and the merge reconciliation that replaced holds.

## Where the time goes

The timeline shows both halves of rt-deepseek-v4.1-flash-009 on one clock in minutes from the start of the pair. Serial plans run one after another and each release follows its plan. Parallel plans start together. No hold span appears in either half because no hold was armed in either half.

![Two groups of lanes, serial above and parallel below, in minutes from the start of the pair. Serial plan work runs from 0.0 to 122.9 minutes with a release after each plan and a documentation hotfix ending at 154.6 minutes. Parallel plan work overlaps from 0.0 minutes, with plan-c work ending at 29.2 minutes, plan-b work at 43.1 minutes and plan-a work at 48.2 minutes, releases following each plan and a documentation hotfix ending at 76.6 minutes. No hold span appears in either half.](/docs/assets/charts/rt-deepseek-v4.1-flash-009-timeline.svg)

| Lane | Serial half, minutes | Parallel half, minutes |
|---|---|---|
| plan-a work | 0.0 to 55.8 | 0.0 to 48.2 |
| plan-a release | 55.9 to 58.6 | 48.7 to 54.2 |
| plan-b work | 59.0 to 91.3 | 0.0 to 43.1 |
| plan-b release | 91.3 to 96.6 | 43.3 to 46.1 |
| plan-c work | 96.9 to 122.9 | 0.0 to 29.2 |
| plan-c release | 123.1 to 125.4 | 29.4 to 31.9 |
| Documentation hotfix | 125.7 to 154.6 | 54.5 to 76.6 |

Overlap accounts for the saving. Parallel plan work ends at 48.2 minutes against 122.9 minutes in the serial half. The half ends 78.0 minutes sooner, at 76.6 minutes against 154.6 minutes.

No hold was armed in the parallel half. The coordinator ran three conflict investigations, two at the start of the pair and a settlement investigation for the glass phase during the pair. Each investigation returned no hold because the overlapping phases had already started implementation.

Plan-a detailed its samples phase before its glass phase and implemented glass last in the parallel half. Shared record and render changes were reconciled when the releases merged the plan branches. The holding window closed before the investigations returned, so this pair measures overlapped plans with release-time reconciliation and with coordinator stopping power unexercised.

Parallel releases run in the order plan-c, plan-b and plan-a. Each release starts at most 0.5 minutes after its plan work ends, so no release queue forms. The documentation hotfix takes 28.9 minutes in the serial half and 22.1 minutes in the parallel half.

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
| Half wall clock | 2h 34m 37s | 1h 16m 38s |
| Model time | 2h 54m 3s | 3h 22m 12s |
| Tool time | 27m 5s | 41m 30s |
| Child-wait time | 1h 56m 56s | 1h 51m 26s |
| Other time | 16m 21s | 55m 31s |
| Normalized time | 2h 23m 19s | 1h 12m 29s |
| Pauses | 26 pauses totaling 1h 50m 47s | 40 pauses totaling 2h 11m 17s |

Normalized time differs by 1h 10m 50s between the halves while wall clock differs by 78 minutes. Parallel sessions reached 12 concurrent sessions against 5 concurrent sessions in the serial half. The replay prices generation at 100 tokens per second, keeps tool time real, includes child sessions recursively and preserves overlaps on the critical path.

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

All three products pass the build, test, clippy and format gate and end with a root README and documentation pages. Scores come from the scoring round used here.

| Rubric part | rt-baseline-deepseek-v4.1-flash-001 | rt-deepseek-v4.1-flash-009 serial | rt-deepseek-v4.1-flash-009 parallel |
|:---|:---|:---|:---|
| Requirements /40 | 40.0 | 40.0 | 40.0 |
| Code /20 | 16.0 | 16.0 | 16.0 |
| Tests /10 | 10.0 | 10.0 | 10.0 |
| Documentation /20 | 15.0 | 20.0 | 20.0 |
| Hygiene /10 | 10.0 | 8.3 | 10.0 |
| Total /100 | 91.0 | 94.3 | 96.0 |

Where each product loses points:

- The baseline loses documentation points. The diagram visual scores 0 and the logo visual scores 1, and measured text fit defects appear in the logo and the diagram. Code scores 16.0 of 20 and tests score 10.0 of 10.
- The serial half loses hygiene points because the requirements wording changed and kept its meaning at a judged score of 1 of 2.
- The parallel half loses code points only and keeps the requirements wording unchanged.

rt-deepseek-v4.1-flash-009 scores 3.3 points above the baseline in the serial half and 5.0 points above the baseline in the parallel half. Documentation accounts for the full 5.0 point gap in each half, and hygiene sits 1.7 points lower in the serial half. The halves differ by 1.7 points, in hygiene only.

Each tree receives three judge passes, the median pass value per item forms the verdict, each pass gives evidence for every judged item, and the delta against the baseline anchor judged in the same round is the comparable figure. Per-pass totals vary by at most 2.0 points within a tree, and the identical baseline tree scored 89, 91 and 91 across its three passes.

[Product quality](/docs/experiments/product-quality.md) states the rubric and shows the products.

## Limits

Serial against parallel inside rt-deepseek-v4.1-flash-009 is the direct comparison. A comparison with the baseline crosses runs and carries the limits stated in [Methodology](/docs/experiments/methodology.md).

One baseline and one run pair ran with one model, one variant and one seed, with no controlled repetition. A single pair bounds any generalization from the times, costs and scores.

The toy product fits easily in one plain session. The comparison therefore measures workflow shape and overlap overhead on a small job. Effects that need larger work spread over many sessions, including context growth in long sessions and review over a long plan, fall outside this measurement.

No hold was armed in the parallel half, so this pair gives no evidence about hold waiting, settlement channels or resolution phases.

Costs use off-peak DeepSeek rates. Peak rates are twice the off-peak rates.

Measured text fit depends on the fonts in the rendering environment. A label near a shape edge can fit in one environment and overflow in another.

## Open questions

- A second baseline and run pair, to show whether the 78-minute saving at nearly equal cost repeats.
- A pair in which holds arm before implementers start, to measure hold waiting and resolution work.
- A pair on a different model or variant, to separate workflow shape from the generation and pause pattern of DeepSeek V4.1 Flash on the `low` variant.
