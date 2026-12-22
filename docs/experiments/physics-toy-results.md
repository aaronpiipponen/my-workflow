# Physics toy results

This page reports the physics toy results for Muse Ember round 001, DeepSeek V4.1 Flash round 003 and two stalled DeepSeek attempts.

This log reports recorded runs without controlled repetition.

The Muse Ember round 001 halves both have positive total delta against their [anchor baseline](/docs/toy.md#score-the-products). The DeepSeek V4.1 Flash round 003 halves also have positive total delta against their anchor baseline. The two recorded DeepSeek physics stalls carry no quality score.

The physics toy is a static soft-body, cloth and rigid-body playground built from plain files at the repository root. It has 71 numbered requirements and five seed plans, and each plan runs browser user tests. The five seed plans extend a small starting program, one plan for each subject:

- particle core, cloth, soft bodies and ropes
- rigid bodies and collision
- interaction and presentation
- scenarios, persistence and replay
- performance, accessibility and polish

The product gate serves the page, runs the deterministic trace check and loads the page at desktop and phone sizes.

Normalized time replays each assistant message generation at 100 tokens per second on its output and reasoning tokens. It gives each tool its recorded duration, includes child sessions recursively and preserves overlapping work on the critical path, with provider waits at zero. Cost is in US dollars at the off-peak configured rates.

Scores use physics rubric version 4, which weights requirements 40, code 20, tests 15, docs 15 and hygiene 10. Each score comes from three paired passes against the anchor baseline. The total score sums a branch's median part scores, and the total delta sums the five medians of the per-pass part differences. [Toy runs](/docs/experiments/toy-runs.md) lists every recorded run, and [Methodology](/docs/experiments/methodology.md) states the measurement definitions and limits.

## Muse Ember round 001

Muse Ember 1.1 ran the baseline `px-baseline-muse-ember-1.1-001` and one toy run `px-muse-ember-1.1-001` with serial and parallel halves, at the low variant. The anchor is `px-muse-ember-1.1-001/baseline/main`, scored from the run `px-baseline-muse-ember-1.1-001`. The paired passes were judged by `opencode-go/deepseek-v4.1-flash#low`, a different model from the run model `meta/muse-ember-1.1#low`.

### Normalized time and cost

| Measure | px-baseline-muse-ember-1.1-001 baseline | px-muse-ember-1.1-001 serial | px-muse-ember-1.1-001 parallel |
|:---|:---|:---|:---|
| Status | Complete | Complete | Complete |
| Normalized time | 0h 19m 29s | 4h 37m 37s | 4h 24m 5s |
| Normalized time, minutes | 19.5 | 277.6 | 264.1 |
| Sessions | 1 | 229 | 460 |
| Cost | $0.0365 | $1.4475 | $3.0269 |
| Uncached read | 94,558 | 8,469,058 | 17,946,947 |
| Cached read | 4,925,436 | 156,442,196 | 364,386,632 |
| Uncached write | 57,160 | 1,548,047 | 2,976,781 |
| Cached write | 0 | 0 | 0 |

The parallel half's normalized time is 13m 32s shorter than the serial half's, and its cost is $1.5794 higher.

### Quality scores

| Quality measure | px-muse-ember-1.1-001/baseline/main | px-muse-ember-1.1-001/serial/main | px-muse-ember-1.1-001/parallel/main |
|:---|---:|---:|---:|
| Total /100 | 82.5 | 87.4 | 89.2 |
| Total delta | +0.0 | +7.1 | +6.4 |

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta |
|:---|---:|---:|---:|---:|---:|
| px-muse-ember-1.1-001/baseline/main | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| px-muse-ember-1.1-001/serial/main | +1.1 | +5.0 | 0.0 | +4.3 | -3.3 |
| px-muse-ember-1.1-001/parallel/main | -0.5 | +6.2 | 0.0 | +4.0 | -3.3 |

Serial has a total score of 87.4 and a total delta of +7.1. Parallel has a total score of 89.2 and a total delta of +6.4. Serial scores 1.8 below parallel.

## DeepSeek V4.1 Flash round 003

DeepSeek V4.1 Flash ran the anchor baseline `px-baseline-deepseek-v4.1-flash-001` and one toy run `px-deepseek-v4.1-flash-003` with serial and parallel halves. The anchor is `px-deepseek-v4.1-flash-001/baseline/main`, scored from the run `px-baseline-deepseek-v4.1-flash-001`. Both halves completed with no stall.

### Normalized time and cost

| Measure | px-baseline-deepseek-v4.1-flash-001 baseline | px-deepseek-v4.1-flash-003 serial | px-deepseek-v4.1-flash-003 parallel |
|:---|:---|:---|:---|
| Status | Complete | Complete | Complete |
| Normalized time | 0h 26m 52s | 13h 43m 21s | 9h 0m 12s |
| Normalized time, minutes | 26.9 | 823.3 | 540.2 |
| Sessions | 1 | 229 | 352 |
| Cost | $0.1599 | $7.2372 | $13.4426 |
| Uncached read | 173,209 | 22,205,014 | 42,229,126 |
| Cached read | 15,513,856 | 251,200,128 | 471,124,608 |
| Uncached write | 145,558 | 5,254,720 | 9,491,420 |
| Cached write | 0 | 0 | 0 |

The parallel half's normalized time is 4h 43m 9s shorter than the serial half's, and its cost is $6.2054 higher.

### Quality scores

| Quality measure | px-deepseek-v4.1-flash-001/baseline/main | px-deepseek-v4.1-flash-003/serial/main | px-deepseek-v4.1-flash-003/parallel/main |
|:---|---:|---:|---:|
| Total /100 | 88.0 | 92.5 | 87.4 |
| Total delta | +0.0 | +8.5 | +1.5 |

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta |
|:---|---:|---:|---:|---:|---:|
| px-deepseek-v4.1-flash-001/baseline/main | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| px-deepseek-v4.1-flash-003/serial/main | -0.5 | +1.2 | +3.8 | +4.0 | 0.0 |
| px-deepseek-v4.1-flash-003/parallel/main | +0.5 | 0.0 | 0.0 | +4.3 | -3.3 |

Serial has a total score of 92.5 and a total delta of +8.5. Parallel has a total score of 87.4 and a total delta of +1.5. Serial scores 5.1 above parallel.

The paired passes were judged by `commandcode/deepseek/deepseek-v4.1-flash#low`. The run model of `px-deepseek-v4.1-flash-003` was `commandcode/deepseek/deepseek-v4.1-flash#low`, the same as the judge model, while the anchor baseline run `px-baseline-deepseek-v4.1-flash-001` records `opencode-go/deepseek-v4.1-flash#low`. The committed score files carry no judge stamp, so judge identity rests on the run records. The shared model of the judge and the 003 run limits the reading of the paired deltas.

## DeepSeek stalls

The recorded DeepSeek V4.1 Flash physics stalls are runs `px-deepseek-v4.1-flash-001` and `px-deepseek-v4.1-flash-002`. A stall stops both halves at the stall. Neither record carries a quality score.

| Run and half | Status | Normalized time | Normalized time, minutes | Sessions | Cost |
|:---|:---|:---|:---|---:|---:|
| px-deepseek-v4.1-flash-001 serial | Stalled with the parallel half, plan plan-e, reply limit | 2h 49m 1s | 169.0 | 45 | $1.2770 |
| px-deepseek-v4.1-flash-001 parallel | Stalled in the parallel half, plan plan-e, reply limit | 3h 26m 8s | 206.1 | 179 | $5.6992 |
| px-deepseek-v4.1-flash-002 serial | Stalled in the serial half, plan plan-a, no session ran in the serial half for 10 minutes | 1h 32m 29s | 92.5 | 22 | $0.7826 |
| px-deepseek-v4.1-flash-002 parallel | Stalled with the serial half, plan plan-a, no session ran in the serial half for 10 minutes | 2h 15m 2s | 135.0 | 103 | $3.4237 |

The parallel half of `px-deepseek-v4.1-flash-001` counts 179 sessions because one recorded session was created after the [completion boundary](/docs/experiments/methodology.md#completion-boundary).

Both DeepSeek physics stalls are harness-caused:

- In `px-deepseek-v4.1-flash-001` the driver left a reply limit unanswered around the plan's user test.
- In `px-deepseek-v4.1-flash-002` the driver's user-test stage handling left the serial half idle.

Both stalls come from the toy harness's driver, not from the agent or the product, so the runs are recorded as invalid attempts and not counted as workflow results. Each stalled run itself was not retried, and the fresh toy run `px-deepseek-v4.1-flash-003` ran after the harness fixes and is the counted DeepSeek physics run.

## Normalized time and cost by half

Each chart plots values from the tables above. Rows group the Muse Ember round 001 baseline and halves, the DeepSeek V4.1 Flash round 003 baseline and halves, and the two DeepSeek stalls.

![Bars show normalized time in minutes for each physics run half. Muse Ember round 001 takes 19.5, 277.6 and 264.1 minutes for the baseline and the serial and parallel halves. DeepSeek V4.1 Flash takes 26.9, 823.3 and 540.2 minutes for the round 003 baseline and halves, while the two stalls take 169.0, 206.1, 92.5 and 135.0 minutes.](/docs/assets/charts/physics-normalized-time-by-half.svg)

![Bars show cost in US dollars at off-peak rates for each physics run half. The chart lists the two baselines, the Ember round 001 halves, the DeepSeek round 003 halves and the two DeepSeek stalls.](/docs/assets/charts/physics-cost-by-half.svg)

## Limits

Serial against parallel inside one run is the direct comparison. A comparison of a baseline and a toy run crosses runs and carries the limits in [Methodology](/docs/experiments/methodology.md). Each model has one scored baseline and one scored toy run on the physics toy, with no controlled repetition. The two DeepSeek stalls are not scored. The stalled values cover the work recorded before the stall. The committed score files carry no judge stamp, so judge identity rests on the run records.
