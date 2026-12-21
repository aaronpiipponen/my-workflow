# Toy runs

This page lists every recorded toy run on the raytracer and physics toys with its status, normalized time, sessions, cost and tokens.

**Evidence status:** Observational, recorded runs without controlled repetition.

The runs use Muse Ember 1.1 at the low variant for Ember round 001 and DeepSeek V4.1 Flash at the low variant for the DeepSeek runs. Normalized time replays each assistant message generation at 100 tokens per second on output and reasoning tokens, gives each tool its recorded duration, includes child sessions recursively and preserves overlapping work on the critical path, with provider waits at zero. Cost is in US dollars at the off-peak configured rates. [Methodology](/docs/experiments/methodology.md) states the definitions and the limits on comparing runs.

Related pages:

- [Physics toy results](/docs/experiments/physics-toy-results.md) gives the physics scores and the two DeepSeek stalls.
- [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) gives the raytracer scores and the re-score group.
- [Product quality](/docs/experiments/product-quality.md) explains how the quality scores are measured.

The tables list 11 toy runs: three baselines and eight runs with two halves, across 19 run-half rows. The [toy raytracer repository](https://github.com/aaronpiipponen/toy-raytracer) and the [toy physics repository](https://github.com/aaronpiipponen/toy-physics) list a branch for every recorded run named here. The DeepSeek raytracer re-score group also has score records for branches of runs 001 to 006, and those score records carry no time, cost or token data.

## Physics runs

### Muse Ember round 001

| Run and half | Status | Normalized time | Normalized time, minutes | Sessions | Cost |
|:---|:---|:---|:---|---:|---:|
| px-baseline-muse-ember-1.1-001 baseline | Complete | 0h 19m 29s | 19.5 | 1 | $0.0365 |
| px-muse-ember-1.1-001 serial | Complete | 4h 37m 37s | 277.6 | 229 | $1.4475 |
| px-muse-ember-1.1-001 parallel | Complete | 4h 24m 5s | 264.1 | 460 | $3.0269 |

### DeepSeek V4.1 Flash

| Run and half | Status | Normalized time | Normalized time, minutes | Sessions | Cost |
|:---|:---|:---|:---|---:|---:|
| px-baseline-deepseek-v4.1-flash-001 baseline | Complete | 0h 26m 52s | 26.9 | 1 | $0.1599 |
| px-deepseek-v4.1-flash-001 serial | Stalled with the parallel half, plan plan-e, reply limit | 2h 49m 1s | 169.0 | 45 | $1.2770 |
| px-deepseek-v4.1-flash-001 parallel | Stalled in the parallel half, plan plan-e, reply limit | 3h 26m 8s | 206.1 | 179 | $5.6992 |
| px-deepseek-v4.1-flash-002 serial | Stalled in the serial half, plan plan-a, no session ran in the serial half for 10 minutes | 1h 32m 29s | 92.5 | 22 | $0.7826 |
| px-deepseek-v4.1-flash-002 parallel | Stalled with the serial half, plan plan-a, no session ran in the serial half for 10 minutes | 2h 15m 2s | 135.0 | 103 | $3.4237 |
| px-deepseek-v4.1-flash-003 serial | Complete | 13h 43m 21s | 823.3 | 229 | $7.2372 |
| px-deepseek-v4.1-flash-003 parallel | Complete | 9h 0m 12s | 540.2 | 352 | $13.4426 |

The parallel half of `px-deepseek-v4.1-flash-001` counts 179 sessions because one recorded session was created after the [completion boundary](/docs/experiments/methodology.md#completion-boundary).

Both DeepSeek physics stalls are harness-caused and recorded as invalid attempts, not counted as workflow results. Each stalled run itself was not retried, and the fresh toy run `px-deepseek-v4.1-flash-003` ran after the harness fixes and is the counted DeepSeek physics run.

Cached write is zero in every record. Uncached write includes reasoning tokens.

| Run and half | Uncached read | Cached read | Uncached write |
|:---|---:|---:|---:|
| px-baseline-muse-ember-1.1-001 baseline | 94,558 | 4,925,436 | 57,160 |
| px-muse-ember-1.1-001 serial | 8,469,058 | 156,442,196 | 1,548,047 |
| px-muse-ember-1.1-001 parallel | 17,946,947 | 364,386,632 | 2,976,781 |
| px-baseline-deepseek-v4.1-flash-001 baseline | 173,209 | 15,513,856 | 145,558 |
| px-deepseek-v4.1-flash-001 serial | 3,646,815 | 39,049,472 | 1,021,315 |
| px-deepseek-v4.1-flash-001 parallel | 15,728,292 | 205,836,800 | 4,537,342 |
| px-deepseek-v4.1-flash-002 serial | 2,442,594 | 19,944,448 | 593,880 |
| px-deepseek-v4.1-flash-002 parallel | 11,181,289 | 84,450,560 | 2,488,595 |
| px-deepseek-v4.1-flash-003 serial | 22,205,014 | 251,200,128 | 5,254,720 |
| px-deepseek-v4.1-flash-003 parallel | 42,229,126 | 471,124,608 | 9,491,420 |

![Bars show cost in US dollars at off-peak rates for each physics run half. The chart lists the two baselines, Ember round 001 and DeepSeek runs 001, 002 and 003.](/docs/assets/charts/physics-cost-by-half.svg)

## Raytracer runs

### Muse Ember round 001

| Run and half | Status | Normalized time | Normalized time, minutes | Sessions | Cost |
|:---|:---|:---|:---|---:|---:|
| rt-baseline-muse-ember-1.1-001 baseline | Complete | 0h 8m 40s | 8.7 | 1 | $0.0261 |
| rt-muse-ember-1.1-001 serial | Complete | 0h 59m 25s | 59.4 | 60 | $0.3463 |
| rt-muse-ember-1.1-001 parallel | Complete | 1h 2m 16s | 62.3 | 86 | $0.5043 |

### DeepSeek V4.1 Flash

| Run and half | Status | Normalized time | Normalized time, minutes | Sessions | Cost |
|:---|:---|:---|:---|---:|---:|
| rt-deepseek-v4.1-flash-007 serial | Stalled with the parallel half, plan plan-c, user test did not start | None, run-data coverage | None | 39 | $0.6277 |
| rt-deepseek-v4.1-flash-007 parallel | Stalled in the parallel half, plan plan-c, user test did not start | None, run-data coverage | None | 83 | $1.4430 |
| rt-deepseek-v4.1-flash-008 serial | Complete | 3h 12m 0s | 192.0 | 99 | $1.7136 |
| rt-deepseek-v4.1-flash-008 parallel | Complete | 2h 5m 20s | 125.3 | 110 | $2.3185 |
| rt-deepseek-v4.1-flash-009 serial | Complete | 2h 23m 19s | 143.3 | 57 | $1.2602 |
| rt-deepseek-v4.1-flash-009 parallel | Complete | 1h 12m 29s | 72.5 | 61 | $1.2727 |

Run `rt-deepseek-v4.1-flash-007` has run-data coverage only, so its normalized time is absent. [Methodology](/docs/experiments/methodology.md#coverage) states this coverage.

Cached write is zero in every record. Uncached write includes reasoning tokens.

| Run and half | Uncached read | Cached read | Uncached write |
|:---|---:|---:|---:|
| rt-baseline-muse-ember-1.1-001 baseline | 76,776 | 2,919,168 | 42,439 |
| rt-muse-ember-1.1-001 serial | 2,208,977 | 31,890,436 | 365,322 |
| rt-muse-ember-1.1-001 parallel | 3,284,738 | 48,301,284 | 507,925 |
| rt-deepseek-v4.1-flash-007 serial | 1,953,143 | 25,112,448 | 432,381 |
| rt-deepseek-v4.1-flash-007 parallel | 4,126,463 | 55,820,544 | 1,094,294 |
| rt-deepseek-v4.1-flash-008 serial | 4,983,399 | 74,002,688 | 1,240,096 |
| rt-deepseek-v4.1-flash-008 parallel | 6,470,840 | 115,410,816 | 1,669,485 |
| rt-deepseek-v4.1-flash-009 serial | 3,527,475 | 51,712,640 | 959,976 |
| rt-deepseek-v4.1-flash-009 parallel | 3,399,362 | 57,353,344 | 984,634 |

![Bars show cost in US dollars at off-peak rates for each raytracer run half. The chart lists the Ember round 001 baseline and halves, and DeepSeek runs 007, 008 and 009.](/docs/assets/charts/run-costs.svg)

## DeepSeek raytracer runs 001 to 006

The score files hold quality for branches of runs 001 to 006 of the DeepSeek raytracer re-score group against the anchor `rt-deepseek-v4.1-flash-001/baseline/main`. The score files carry no time, cost or token data. Run 005 has no scored branch, and run 001 has only its anchor baseline branch scored, because its parallel branch failed the gate. The anchor branch `rt-deepseek-v4.1-flash-001/baseline/main` has recorded run data with sessions, wall clock, tokens and cost, but no analysis dataset, so it has no normalized time, time parts or pauses. [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) gives the group's rubric parts and limits, and runs 007 to 009 of the group appear in the raytracer table above. The group was judged by `commandcode/deepseek/deepseek-v4.1-flash#low`, and the committed score files carry no judge stamp, so judge identity rests on the run records.

| Run branch | Status as recorded | Quality outcome | Total /100 | Delta |
|:---|:---|:---|---:|---:|
| rt-deepseek-v4.1-flash-001/baseline/main | Complete baseline | Scored | 91.8 | +0.0 |
| rt-deepseek-v4.1-flash-001/parallel/main | Complete, no product | Gate failed | None | None |
| rt-deepseek-v4.1-flash-002/parallel/main | Complete | Scored | 92.8 | +0.2 |
| rt-deepseek-v4.1-flash-003/parallel/main | Complete | Scored | 98.8 | +9.0 |
| rt-deepseek-v4.1-flash-004/parallel/main | Complete | Scored | 97.5 | +5.8 |
| rt-deepseek-v4.1-flash-005/serial/main | Stalled with the parallel half, plan plan-a, reply limit | Gate failed | None | None |
| rt-deepseek-v4.1-flash-005/parallel/main | Stalled in the parallel half, plan plan-a, reply limit | Gate failed | None | None |
| rt-deepseek-v4.1-flash-006/serial/main | Complete | Scored | 94.5 | +2.7 |
| rt-deepseek-v4.1-flash-006/parallel/main | Complete | Scored | 95.8 | +5.1 |

A branch with Gate failed wrote no 400 by 200 PNG on its default run and carries no score. Runs 001 to 004 hold parallel run branches, the run 001 anchor baseline branch is also listed, and runs 005 and 006 hold serial and parallel run branches.
