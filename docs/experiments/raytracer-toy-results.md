# Raytracer toy results

This page reports the recorded raytracer toy runs and their product quality scores.

This log reports recorded runs without controlled repetition.

Cost is in United States dollars at off-peak rates under [Methodology](/docs/experiments/methodology.md#cost). Tokens are whole counts, and each time figure is normalized time under [Normalized time](/docs/experiments/methodology.md#normalized-time).

## Ember round 001

The Ember raytracer toy run is `rt-muse-ember-1.1-001`, a serial and parallel run. Its anchor is `rt-muse-ember-1.1-001/baseline/main`, built by run `rt-baseline-muse-ember-1.1-001`. The run model was `meta/muse-ember-1.1#low`, and the score uses raytracer rubric version 3.

| Branch | Normalized time | Sessions | Cost | Cached read | Uncached read | Uncached write | Cached write |
|---|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/baseline/main` | 0h 8m 40s | 1 | $0.026066 | 2,919,168 | 76,776 | 42,439 | 0 |
| `rt-muse-ember-1.1-001/serial/main` | 0h 59m 25s | 60 | $0.346274 | 31,890,436 | 2,208,977 | 365,322 | 0 |
| `rt-muse-ember-1.1-001/parallel/main` | 1h 2m 16s | 86 | $0.504308 | 48,301,284 | 3,284,738 | 507,925 | 0 |

The serial and parallel halves hold 146 sessions together and cost $0.850582 together. The anchor branch holds one session and costs $0.026066.

The quality scores come from three paired passes against the anchor. Parts and totals are the merged verdict, and the delta columns are the paired-pass deltas under [Quality](/docs/experiments/methodology.md#quality).

The part delta is the median in-session difference, so it can differ from the difference between two median part scores. Part scores and totals round independently to one decimal.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 |
|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/baseline/main` | 40.0 | 17.5 | 15.0 | 13.0 | 10.0 | 95.5 |
| `rt-muse-ember-1.1-001/serial/main` | 40.0 | 16.2 | 15.0 | 14.6 | 10.0 | 95.8 |
| `rt-muse-ember-1.1-001/parallel/main` | 40.0 | 15.0 | 15.0 | 13.0 | 10.0 | 93.0 |

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta | Total delta |
|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/baseline/main` | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |
| `rt-muse-ember-1.1-001/serial/main` | +0.0 | -2.5 | +0.0 | +1.6 | +0.0 | -0.9 |
| `rt-muse-ember-1.1-001/parallel/main` | +0.0 | -2.5 | +0.0 | +0.0 | +0.0 | -2.5 |

The serial half sits 0.9 points below the anchor, and the parallel half sits 2.5 points below the anchor. In both halves the code part carries a delta of -2.5 points, and the serial half adds a documentation delta of +1.6 points.

## DeepSeek runs

Runs `rt-deepseek-v4.1-flash-007`, `rt-deepseek-v4.1-flash-008` and `rt-deepseek-v4.1-flash-009` have datasets. Each run model was DeepSeek V4.1 Flash at the low variant.

Run 007 has run-data coverage and no normalized time, so its normalized time is `null`. Runs 008 and 009 have exports coverage. [Methodology](/docs/experiments/methodology.md#coverage) states the two coverage kinds.

| Branch | Normalized time | Sessions | Cost | Cached read | Uncached read | Uncached write | Cached write |
|---|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-007/serial/main` | `null` | 39 | $0.627733 | 25,112,448 | 1,953,143 | 432,381 | 0 |
| `rt-deepseek-v4.1-flash-007/parallel/main` | `null` | 83 | $1.443009 | 55,820,544 | 4,126,463 | 1,094,294 | 0 |
| `rt-deepseek-v4.1-flash-008/serial/main` | 3h 12m 0s | 99 | $1.713577 | 74,002,688 | 4,983,399 | 1,240,096 | 0 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | 2h 5m 20s | 110 | $2.318548 | 115,410,816 | 6,470,840 | 1,669,485 | 0 |
| `rt-deepseek-v4.1-flash-009/serial/main` | 2h 23m 19s | 57 | $1.260245 | 51,712,640 | 3,527,475 | 959,976 | 0 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | 1h 12m 29s | 61 | $1.272749 | 57,353,344 | 3,399,362 | 984,634 | 0 |

Run 007 totals 122 sessions and $2.070742 across its two halves. Run 008 totals 209 sessions and $4.032125, and run 009 totals 118 sessions and $2.532994.

Runs 008 and 009 carry re-score quality under raytracer rubric version 3 against anchor `rt-deepseek-v4.1-flash-001/baseline/main` at 91.8 points. The part deltas for these branches appear in the next section.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Total delta |
|---|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-008/serial/main` | 40.0 | 16.2 | 15.0 | 4.0 | 10.0 | 85.2 | -5.8 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | 38.7 | 13.8 | 14.2 | 13.6 | 10.0 | 90.2 | -0.5 |
| `rt-deepseek-v4.1-flash-009/serial/main` | 40.0 | 16.2 | 15.0 | 14.6 | 6.7 | 92.5 | +0.7 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 | +6.5 |

Both branches of run 007 fail the measured gate and carry no score.

## DeepSeek raytracer re-score

The DeepSeek raytracer re-score group scores 14 run branches of `rt-deepseek-v4.1-flash-001` to `rt-deepseek-v4.1-flash-009` against anchor `rt-deepseek-v4.1-flash-001/baseline/main` at 91.8 points under raytracer rubric version 3. Branches 001 to 004 have a parallel run branch only, and branches 005 to 009 have serial and parallel run branches. The run branches used DeepSeek V4.1 Flash at the low variant.

Nine run branches carry a score. The anchor row and their parts and totals follow.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 |
|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-001/baseline/main` | 40.0 | 17.5 | 14.2 | 10.0 | 10.0 | 91.8 |
| `rt-deepseek-v4.1-flash-002/parallel/main` | 40.0 | 16.2 | 13.5 | 13.0 | 10.0 | 92.8 |
| `rt-deepseek-v4.1-flash-003/parallel/main` | 40.0 | 18.8 | 15.0 | 15.0 | 10.0 | 98.8 |
| `rt-deepseek-v4.1-flash-004/parallel/main` | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 |
| `rt-deepseek-v4.1-flash-006/serial/main` | 38.7 | 16.2 | 15.0 | 14.6 | 10.0 | 94.5 |
| `rt-deepseek-v4.1-flash-006/parallel/main` | 40.0 | 16.2 | 15.0 | 14.6 | 10.0 | 95.8 |
| `rt-deepseek-v4.1-flash-008/serial/main` | 40.0 | 16.2 | 15.0 | 4.0 | 10.0 | 85.2 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | 38.7 | 13.8 | 14.2 | 13.6 | 10.0 | 90.2 |
| `rt-deepseek-v4.1-flash-009/serial/main` | 40.0 | 16.2 | 15.0 | 14.6 | 6.7 | 92.5 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 |

Deltas against the anchor follow for the nine scored run branches. The anchor branch carries zero deltas.

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta | Total delta |
|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-002/parallel/main` | +0.0 | -1.2 | -1.5 | +3.0 | +0.0 | +0.2 |
| `rt-deepseek-v4.1-flash-003/parallel/main` | +0.0 | +2.5 | +1.5 | +5.0 | +0.0 | +9.0 |
| `rt-deepseek-v4.1-flash-004/parallel/main` | +0.0 | +0.0 | +0.8 | +5.0 | +0.0 | +5.8 |
| `rt-deepseek-v4.1-flash-006/serial/main` | -1.3 | -1.2 | +0.8 | +4.6 | +0.0 | +2.7 |
| `rt-deepseek-v4.1-flash-006/parallel/main` | +0.0 | +0.0 | +1.5 | +3.6 | +0.0 | +5.1 |
| `rt-deepseek-v4.1-flash-008/serial/main` | +0.0 | -1.2 | +1.5 | -6.0 | +0.0 | -5.8 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | -1.3 | -2.5 | +0.8 | +2.6 | +0.0 | -0.5 |
| `rt-deepseek-v4.1-flash-009/serial/main` | +0.0 | -1.2 | +0.8 | +4.6 | -3.3 | +0.7 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | +0.0 | +0.0 | +1.5 | +5.0 | +0.0 | +6.5 |

Five of the 14 run branches fail the measured gate and carry no score:

- `rt-deepseek-v4.1-flash-001/parallel/main`
- `rt-deepseek-v4.1-flash-005/serial/main`
- `rt-deepseek-v4.1-flash-005/parallel/main`
- `rt-deepseek-v4.1-flash-007/serial/main`
- `rt-deepseek-v4.1-flash-007/parallel/main`

Each of the five branches wrote no 400 by 200 PNG in its default run, which fails the gate under [Product quality](/docs/experiments/product-quality.md#the-gate).

### Re-score group limits

- The re-score group was judged by `commandcode/deepseek/deepseek-v4.1-flash#low`, while Ember round 001 was judged by `opencode-go/deepseek-v4.1-flash#low`. The two groups are separate, and no score comparison crosses them.
- The judge stamps are not in the committed score files, so judge identity rests on the run records.
- Branches of runs `rt-deepseek-v4.1-flash-001` to `rt-deepseek-v4.1-flash-006` have score records only, with no time, cost or token data. Run 005 has no scored branch, and run 001 has only its anchor baseline branch scored, because its parallel branch failed the gate. Of the DeepSeek raytracer runs, only 007, 008 and 009 have analysis datasets.
- The anchor branch `rt-deepseek-v4.1-flash-001/baseline/main` has recorded run data with sessions, wall clock, tokens and cost, but no analysis dataset, so it has no normalized time, time parts or pauses.
