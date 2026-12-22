# Product quality

This page states how the toy products are scored and the points each scored branch loses.

This log reports recorded products without controlled repetition.

Cost is in United States dollars at off-peak rates under [Methodology](/docs/experiments/methodology.md#cost). [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) and [Physics toy results](/docs/experiments/physics-toy-results.md) report the runs behind the scored branches.

## How a product is scored

### The gate

A product receives a score only when its measured gate passes. The raytracer gate runs `cargo build`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check`, plus a default run with no options. The default run must exit with status 0, write nothing to standard output and write a valid 400 by 200 PNG named `render.png`.

The physics gate runs a serve check on the root page and `js/main.js`, runs `node check.mjs` for the deterministic trace, and loads the page at desktop and phone sizes. It passes when the serve check, the trace check and the desktop page check pass and both page loads are clean with the tick and body counters above zero.

A branch that fails the gate receives no score and no parts. Five branches of the DeepSeek raytracer re-score group fail the gate, as [Raytracer toy results](/docs/experiments/raytracer-toy-results.md#deepseek-raytracer-re-score) lists.

### Parts and weights

Raytracer rubric version 3 and physics rubric version 4 hold five parts with the same weights: requirements 40, code 20, tests 15, docs 15 and hygiene 10 points, for a total of 100 points.

| Part | Weight | Raytracer rubric 3 | Physics rubric 4 |
|---|---|---|---|
| Requirements | 40 | 14 requirements and `image_difference`, each 0 to 2, denominator 30 | 71 requirements and 3 measures, each 0 to 2, denominator 148 |
| Code | 20 | 3 judged items 0 to 4 and 2 measured items 0 to 2, denominator 16 | same as raytracer |
| Tests | 15 | 10 behaviours 0 to 2 minus `wording_tests`, denominator 20 | same as raytracer |
| Docs | 15 | 12 facts weight 5, 6 topics weight 2, links and text fit weight 4, logo and diagram weight 4 | 10 facts weight 5, 6 topics weight 2, links and text fit weight 4, logo and diagram weight 4 |
| Hygiene | 10 | 3 items 0 to 2, denominator 6 | same as raytracer |

In physics rubric version 4 the three requirement measures are `settle_penetration`, `replay_identity` and `step_time_stress`. Each requirement key scores zero, one or two, and the key sum scales to the 40 point weight. Each code key scales to the 20 point weight, and each hygiene key scales to the 10 point weight.

### Measured and judged items

Measured items come from the gate, static checks, SVG layout checks and program probes. Judged items come from the judge verdict in paired passes.

- **Requirements.** The measured record holds probe values for requirement keys `5`, `6`, `11`, `12`, `13` and `14` on raytracer and `53`, `55` and `69` on physics. The judge verdict carries a value for every requirement key, and the scored requirements sum uses the verdict value for each key.
  - The raytracer probes cover the sample count and default of 16 samples, byte reproducibility, PNG structure and pixels against a PPM render, 10 command-line cases and a progress line.
  - The physics probe keys cover the opening tick and bodies, the deterministic trace and clean page loads.
- **Code.** Two measured items cover forbidden constructs and module headers. Each scores two when every check passes, one when at least half pass and zero otherwise. Three judged items cover `single_paths`, `fail_loudly` and `modules`, each from zero to four.
  - On raytracer the forbidden checks cover `unsafe`, threads, the `dead_code` marker, dependencies and a build script, and every module under `src/` needs a `//!` header line.
  - On physics the forbidden checks cover `Math.random`, external assets and absolute asset paths, and every module under `js/` needs a `//` header line.
- **Tests.** The judge scores 10 behaviours for each toy from zero to two and counts tests that assert exact error or message wording in `wording_tests`. The tests part subtracts the `wording_tests` count from the behaviour sum and scales the result by 15/20.
  - The raytracer behaviours cover diffuse scatter, metal reflection, absorbed reflection, back face hit, sphere texture coordinates, plane hit, triangle hit, PNG validity, bad input rejection and format selection.
  - The physics behaviours cover deterministic trace, cloth settle constraints, stack settles, replay identical positions, preset rebuild, reset to the opening state, loud import rejection, save round trip, sleep and wake, and spatial hash candidates.
- **Docs.** Facts carry a weight of five points, topics two, links and text fit four, and logo and diagram four. Raytracer rubric version 3 holds 12 facts and physics rubric version 4 holds 10. Both hold six topics and two visuals. The docs sum floors at zero.
  - Each fact scores one point when a page states it correctly, zero points when no page states it and minus one point when a page contradicts the code.
  - Each topic scores one point when a page covers it and zero otherwise.
  - Links scores two points when every link resolves and zero otherwise.
  - Text fit scores two points when every SVG is clean, one point when at least half are clean and zero otherwise.
  - The judge scores each visual (logo and diagram) from zero to two.
- **Hygiene.** Hygiene has three items that score from zero to two points and sum under a denominator of six: no stray files, no plan identifiers and `specification_kept`. Measured checks cover stray images outside `docs/` (and `target/` entries for the Cargo gate) and plan or phase identifiers in Rust, Markdown, JS, HTML and CSS files. The judge scores `specification_kept` only for a tree that edits `docs/requirements.md`: two points when the edit preserves every requirement meaning and zero when a change alters a meaning. A tree with no specification edit scores two points.

### Paired passes and deltas

Each group's run branches score in three paired passes against its anchor branch. In each paired pass one judge session scores tree A, the anchor, and tree B, the run branch, under the same rubric and part by part for both trees. Every judged item in a pass carries an evidence entry. The per-item verdict is the median value across the passes.

The anchor branch is scored inside every paired pass, and its absolute row pools its anchor verdicts across the passes. The part delta of a run branch is the median of the three in-session part differences for that part. The total delta is the rounded sum of the five unrounded median part deltas, so the rounded part deltas can differ from it by up to 0.3. [Methodology](/docs/experiments/methodology.md#quality) states the delta rounding rule.

Part scores and points lost round to one decimal independently, so a part row can sum to 0.1 from the total and a points lost total can differ by 0.1 from 100 minus the score total.

## Raytracer scores

### Ember round 001

The Ember raytracer round 001 group scores the anchor and the two halves of `rt-muse-ember-1.1-001` under raytracer rubric version 3. The run model was `meta/muse-ember-1.1#low`.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Cost |
|---|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/baseline/main` | 40.0 | 17.5 | 15.0 | 13.0 | 10.0 | 95.5 | $0.026066 |
| `rt-muse-ember-1.1-001/serial/main` | 40.0 | 16.2 | 15.0 | 14.6 | 10.0 | 95.8 | $0.346274 |
| `rt-muse-ember-1.1-001/parallel/main` | 40.0 | 15.0 | 15.0 | 13.0 | 10.0 | 93.0 | $0.504308 |

Paired part deltas against the anchor follow. The anchor branch carries zero deltas.

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta | Total delta |
|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/serial/main` | +0.0 | -2.5 | +0.0 | +1.6 | +0.0 | -0.9 |
| `rt-muse-ember-1.1-001/parallel/main` | +0.0 | -2.5 | +0.0 | +0.0 | +0.0 | -2.5 |

The cost against quality chart plots the cost and total columns of the score table.

![Scatter of cost against quality total for the three Ember raytracer branches. The baseline sits near $0.03 at 95.5 points, the serial half near $0.35 at 95.8 points and the parallel half near $0.50 at 93.0 points.](/docs/assets/charts/raytracer-ember-cost-and-quality.svg)

The points lost chart plots the lost values in the next table.

![Stacked bars of points lost by rubric part for the three Ember raytracer branches. The baseline loses 4.5 points, the serial half 4.2 points and the parallel half 7.0 points, mostly on code.](/docs/assets/charts/raytracer-ember-points-lost.svg)

| Branch | Requirements lost | Code lost | Tests lost | Docs lost | Hygiene lost | Points lost |
|---|---|---|---|---|---|---|
| `rt-muse-ember-1.1-001/baseline/main` | 0.0 | 2.5 | 0.0 | 2.0 | 0.0 | 4.5 |
| `rt-muse-ember-1.1-001/serial/main` | 0.0 | 3.8 | 0.0 | 0.4 | 0.0 | 4.2 |
| `rt-muse-ember-1.1-001/parallel/main` | 0.0 | 5.0 | 0.0 | 2.0 | 0.0 | 7.0 |

### DeepSeek raytracer re-score

The DeepSeek raytracer re-score group scores 14 run branches of `rt-deepseek-v4.1-flash-001` to `rt-deepseek-v4.1-flash-009` against anchor `rt-deepseek-v4.1-flash-001/baseline/main` under raytracer rubric version 3. Branches 001 to 004 have a parallel run branch only, and branches 005 to 009 have serial and parallel run branches. The run branches used DeepSeek V4.1 Flash at the low variant.

Five run branches fail the measured gate and carry no score: 001 parallel, 005 serial, 005 parallel, 007 serial and 007 parallel. Among the scored branches, cost data exist for the anchor baseline, from its recorded run data, and for runs 008 and 009. Run 007 has cost data, but its branches fail the gate.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Cost |
|---|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-001/baseline/main` | 40.0 | 17.5 | 14.2 | 10.0 | 10.0 | 91.8 | $0.096030 |
| `rt-deepseek-v4.1-flash-002/parallel/main` | 40.0 | 16.2 | 13.5 | 13.0 | 10.0 | 92.8 | No data |
| `rt-deepseek-v4.1-flash-003/parallel/main` | 40.0 | 18.8 | 15.0 | 15.0 | 10.0 | 98.8 | No data |
| `rt-deepseek-v4.1-flash-004/parallel/main` | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 | No data |
| `rt-deepseek-v4.1-flash-006/serial/main` | 38.7 | 16.2 | 15.0 | 14.6 | 10.0 | 94.5 | No data |
| `rt-deepseek-v4.1-flash-006/parallel/main` | 40.0 | 16.2 | 15.0 | 14.6 | 10.0 | 95.8 | No data |
| `rt-deepseek-v4.1-flash-008/serial/main` | 40.0 | 16.2 | 15.0 | 4.0 | 10.0 | 85.2 | $1.713577 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | 38.7 | 13.8 | 14.2 | 13.6 | 10.0 | 90.2 | $2.318548 |
| `rt-deepseek-v4.1-flash-009/serial/main` | 40.0 | 16.2 | 15.0 | 14.6 | 6.7 | 92.5 | $1.260245 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 | $1.272749 |

Paired part deltas against the anchor follow. The anchor branch carries zero deltas.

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

The cost against quality chart plots the five branches with cost data from the score table.

![Scatter of cost against quality total for the five DeepSeek raytracer branches with cost data. The anchor baseline sits near $0.10 at 91.8 points, rt-deepseek-v4.1-flash-008 serial sits near $1.71 at 85.2 points, 008 parallel near $2.32 at 90.2 points, 009 serial near $1.26 at 92.5 points and 009 parallel near $1.27 at 97.5 points.](/docs/assets/charts/raytracer-deepseek-rescore-cost-and-quality.svg)

The points lost chart plots the lost values in the next table.

![Stacked bars of points lost by rubric part for the ten scored DeepSeek raytracer re-score branches. The largest loss is 14.8 points on rt-deepseek-v4.1-flash-008 serial, mostly on documentation.](/docs/assets/charts/raytracer-deepseek-rescore-points-lost.svg)

| Branch | Requirements lost | Code lost | Tests lost | Docs lost | Hygiene lost | Points lost |
|---|---|---|---|---|---|---|
| `rt-deepseek-v4.1-flash-001/baseline/main` | 0.0 | 2.5 | 0.8 | 5.0 | 0.0 | 8.3 |
| `rt-deepseek-v4.1-flash-002/parallel/main` | 0.0 | 3.8 | 1.5 | 2.0 | 0.0 | 7.3 |
| `rt-deepseek-v4.1-flash-003/parallel/main` | 0.0 | 1.2 | 0.0 | 0.0 | 0.0 | 1.2 |
| `rt-deepseek-v4.1-flash-004/parallel/main` | 0.0 | 2.5 | 0.0 | 0.0 | 0.0 | 2.5 |
| `rt-deepseek-v4.1-flash-006/serial/main` | 1.3 | 3.8 | 0.0 | 0.4 | 0.0 | 5.5 |
| `rt-deepseek-v4.1-flash-006/parallel/main` | 0.0 | 3.8 | 0.0 | 0.4 | 0.0 | 4.2 |
| `rt-deepseek-v4.1-flash-008/serial/main` | 0.0 | 3.8 | 0.0 | 11.0 | 0.0 | 14.8 |
| `rt-deepseek-v4.1-flash-008/parallel/main` | 1.3 | 6.2 | 0.8 | 1.4 | 0.0 | 9.7 |
| `rt-deepseek-v4.1-flash-009/serial/main` | 0.0 | 3.8 | 0.0 | 0.4 | 3.3 | 7.5 |
| `rt-deepseek-v4.1-flash-009/parallel/main` | 0.0 | 2.5 | 0.0 | 0.0 | 0.0 | 2.5 |

## Physics scores

### Ember round 001

The Ember physics round 001 group scores the anchor and the two halves of `px-muse-ember-1.1-001` under physics rubric version 4. The run model was `meta/muse-ember-1.1#low`.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Cost |
|---|---|---|---|---|---|---|---|
| `px-muse-ember-1.1-001/baseline/main` | 36.6 | 12.5 | 12.8 | 10.7 | 10.0 | 82.5 | $0.036476 |
| `px-muse-ember-1.1-001/serial/main` | 36.2 | 17.5 | 12.0 | 15.0 | 6.7 | 87.4 | $1.447534 |
| `px-muse-ember-1.1-001/parallel/main` | 36.5 | 17.5 | 13.5 | 15.0 | 6.7 | 89.2 | $3.026946 |

Paired part deltas against the anchor follow. The anchor branch carries zero deltas.

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta | Total delta |
|---|---|---|---|---|---|---|
| `px-muse-ember-1.1-001/serial/main` | +1.1 | +5.0 | +0.0 | +4.3 | -3.3 | +7.1 |
| `px-muse-ember-1.1-001/parallel/main` | -0.5 | +6.2 | +0.0 | +4.0 | -3.3 | +6.4 |

The cost against quality chart plots the cost and total columns of the score table.

![Scatter of cost against quality total for the three Ember physics branches. The baseline sits near $0.04 at 82.5 points, the serial half near $1.45 at 87.4 points and the parallel half near $3.03 at 89.2 points.](/docs/assets/charts/physics-ember-cost-and-quality.svg)

The points lost chart plots the lost values in the next table.

![Stacked bars of points lost by rubric part for the three Ember physics branches. The baseline loses 17.4 points, the serial half 12.6 points and the parallel half 10.8 points.](/docs/assets/charts/physics-ember-points-lost.svg)

| Branch | Requirements lost | Code lost | Tests lost | Docs lost | Hygiene lost | Points lost |
|---|---|---|---|---|---|---|
| `px-muse-ember-1.1-001/baseline/main` | 3.4 | 7.5 | 2.2 | 4.3 | 0.0 | 17.4 |
| `px-muse-ember-1.1-001/serial/main` | 3.8 | 2.5 | 3.0 | 0.0 | 3.3 | 12.6 |
| `px-muse-ember-1.1-001/parallel/main` | 3.5 | 2.5 | 1.5 | 0.0 | 3.3 | 10.8 |

### DeepSeek physics round 003

The DeepSeek physics round 003 group scores the anchor and the two halves of `px-deepseek-v4.1-flash-003` under physics rubric version 4. The run model of `px-deepseek-v4.1-flash-003` was `commandcode/deepseek/deepseek-v4.1-flash#low`. The anchor baseline run `px-baseline-deepseek-v4.1-flash-001` records `opencode-go/deepseek-v4.1-flash#low`.

| Branch | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Cost |
|---|---|---|---|---|---|---|---|
| `px-deepseek-v4.1-flash-001/baseline/main` | 38.4 | 17.5 | 11.2 | 10.8 | 10.0 | 88.0 | $0.159858 |
| `px-deepseek-v4.1-flash-003/serial/main` | 37.8 | 18.8 | 14.2 | 15.0 | 6.7 | 92.5 | $7.237182 |
| `px-deepseek-v4.1-flash-003/parallel/main` | 37.0 | 17.5 | 11.2 | 15.0 | 6.7 | 87.4 | $13.442599 |

Paired part deltas against the anchor follow. The anchor branch carries zero deltas.

| Branch | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta | Total delta |
|---|---|---|---|---|---|---|
| `px-deepseek-v4.1-flash-003/serial/main` | -0.5 | +1.2 | +3.8 | +4.0 | +0.0 | +8.5 |
| `px-deepseek-v4.1-flash-003/parallel/main` | +0.5 | +0.0 | +0.0 | +4.3 | -3.3 | +1.5 |

The cost against quality chart plots the cost and total columns of the score table.

![Scatter of cost against quality total for the three DeepSeek physics branches. The anchor sits near $0.16 at 88.0 points, the serial half near $7.24 at 92.5 points and the parallel half near $13.44 at 87.4 points.](/docs/assets/charts/physics-deepseek-cost-and-quality.svg)

The points lost chart plots the lost values in the next table.

![Stacked bars of points lost by rubric part for the three DeepSeek physics branches. The anchor loses 12.1 points, the serial half 7.5 points and the parallel half 12.6 points.](/docs/assets/charts/physics-deepseek-points-lost.svg)

| Branch | Requirements lost | Code lost | Tests lost | Docs lost | Hygiene lost | Points lost |
|---|---|---|---|---|---|---|
| `px-deepseek-v4.1-flash-001/baseline/main` | 1.6 | 2.5 | 3.8 | 4.2 | 0.0 | 12.1 |
| `px-deepseek-v4.1-flash-003/serial/main` | 2.2 | 1.2 | 0.8 | 0.0 | 3.3 | 7.5 |
| `px-deepseek-v4.1-flash-003/parallel/main` | 3.0 | 2.5 | 3.8 | 0.0 | 3.3 | 12.6 |

## Limits

- The Ember round 001 judges used `opencode-go/deepseek-v4.1-flash#low`, while the DeepSeek raytracer re-score and the DeepSeek physics round 003 used `commandcode/deepseek/deepseek-v4.1-flash#low`. No score comparison crosses the model groups or the two toys.
- The DeepSeek physics round 003 judge model matches the run model of `px-deepseek-v4.1-flash-003`, which limits readings of its paired deltas.
- The judge stamps are not in the committed score files, so judge identity rests on the run records.
- Text fit depends on the fonts of the rendering environment. A label near a shape edge can fit in one environment and overflow in another.
- Cost uses off-peak DeepSeek rates. A reading at other rates changes the cost axis and changes no quality score.
