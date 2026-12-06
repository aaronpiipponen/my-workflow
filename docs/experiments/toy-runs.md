# Toy runs

This page indexes every recorded run of the toy raytracer with its dates, sessions, tokens, cost, tests, outcome and product quality.

**Evidence status:** Observational, one run per comparison and one baseline. The run work used DeepSeek V4.1 Flash on the `low` variant. Run004's coordinator started on `max` and was switched to `low` for the work.

**The short version:**

- Nine recorded runs: the baseline, four single runs and two serial and parallel pairs.
- Six of them built a finished product. Run001 merged no release, and run005 stalled before any release.
- A finished workflow run or half costs $1.38 to $3.50 and takes 1 hour 41 minutes to 7 hours 21 minutes. The baseline costs $0.10 and takes 23 minutes.

Three pages build on these numbers:

- [Workflow end to end](/docs/experiments/workflow-end-to-end.md) tells what happened in each run.
- [Workflow comparison](/docs/experiments/workflow-comparison.md) sets the baseline against the run006 halves.
- [Product quality](/docs/experiments/product-quality.md) explains the quality scores.

## All runs

Run001 to run004 are single runs. Run005 and run006 are pairs, each with a serial and a parallel half, so each half has its own row.

| Run | Date | Sessions | Wall clock | Cost | Tests on `main` | Phases closed as `done` | Outcome | Quality /100 |
|---|---|---|---|---|---|---|---|---|
| baseline | 6 December 2026 | 1 | 0h 23m 28s | $0.0960 | 27 | None | Done | 92.0 |
| run001 | 23 November 2026 | 18 | 5h 18m 08s | $0.6981 | 5 | 2 | Done | No product |
| run002 | 23 to 24 November 2026 | 114 | 2h 06m 32s | $2.6033 | 23 | 13 | Done | 91.3 |
| run003 | 24 November 2026 | 123 | 7h 20m 41s | $3.5036 | 23 | 17 | Done | 98.0 |
| run004 | 24 November 2026 | 109 | 2h 36m 12s | $2.9047 | 20 | 14 | Done | 94.3 |
| run005 serial | 6 December 2026 | 8 | 0h 19m 41s to the stall | $0.1797 | 5 | 2 | Stalled | No product |
| run005 parallel | 6 December 2026 | 24 | 0h 19m 41s to the stall | $0.4838 | 5 | 5 | Stalled | No product |
| run006 serial | 6 December 2026 | 66 | 2h 24m 11s | $1.3796 | 23 | 12 | Done | 92.7 |
| run006 parallel | 6 December 2026 | 83 | 1h 41m 12s | $2.0108 | 21 | 16 | Done | 95.3 |

The columns need three notes:

- **Cost** uses the off-peak DeepSeek rates. A peak-hour run costs twice these rates. Run003 overlaps peak windows, so a first-party peak bill would be higher.
- **Phases closed** is "None" for the baseline because it keeps no plan status table.
- **No product** means the run's `main` holds the seed's program, which fails the quality gate. Run001 merged no release, and run005 stalled ahead of every release.

![Horizontal bars of each run's cost: baseline $0.10, run001 $0.70, run002 $2.60, run003 $3.50, run004 $2.90, run005 serial $0.18, run005 parallel $0.48, run006 serial $1.38 and run006 parallel $2.01.](/docs/assets/charts/run-costs.svg)

## Tokens

Cached write is 0 in every run.

| Run | Uncached read | Cached read | Uncached write |
|---|---|---|---|
| baseline | 164605 | 7902464 | 79387 |
| run001 | 1946823 | 24855424 | 552540 |
| run002 | 7580984 | 98762880 | 1949821 |
| run003 | 10257233 | 146077696 | 2544719 |
| run004 | 8313886 | 119747840 | 2163904 |
| run005 serial | 550192 | 5030016 | 136874 |
| run005 parallel | 1404909 | 16706048 | 371642 |
| run006 serial | 3839198 | 58119296 | 1049001 |
| run006 parallel | 5606412 | 89071360 | 1504312 |

## Each run

### baseline

One plain session, no workflow plugin. It ended with the root README and documentation pages.

Code: [baseline/main](https://github.com/aaronpiipponen/toy-raytracer/tree/baseline/main). README: [baseline README](https://github.com/aaronpiipponen/toy-raytracer/blob/baseline/main/README.md).

### run001

A single run with two plain chat sessions. It ended with no root README from the README guide.

Code: [run001/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run001/main). README: [run001 README](https://github.com/aaronpiipponen/toy-raytracer/blob/run001/main/README.md).

### run002

A single run with three `/plan` orchestrators and three releases. It ended with a root README by the README guide, without a logo.

Code: [run002/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run002/main). README: [run002 README](https://github.com/aaronpiipponen/toy-raytracer/blob/run002/main/README.md).

### run003

A single run with three `/plan` orchestrators in autonomous mode and three releases. It ended with a root README with a logo, documentation pages and a render pipeline diagram.

Code: [run003/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run003/main). README: [run003 README](https://github.com/aaronpiipponen/toy-raytracer/blob/run003/main/README.md).

### run004

A single run with three `/plan` orchestrators, three releases and a documentation hotfix. The coordinator started on `max` and was switched to `low` for the work. The 109 sessions include 101 subagents. It ended with a root README with a logo, behavior pages and a render-path diagram.

Code: [run004/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run004/main). README: [run004 README](https://github.com/aaronpiipponen/toy-raytracer/blob/run004/main/README.md).

### run005

A pair that stalled. The pair started both halves at 03:05:14 and stalled at 03:24:55, when the parallel plan-a reached the 10-reply limit while it waited under a coordinator hold for plan-b's `RESOLVED`. The serial half stopped with the pair.

At the stall, the serial half had closed A1 and was working on A2. The parallel half had closed A1, B1, C1 and C3, and A2 was held. The plan tables carry one plan-c phase the seed marks not applicable, so the table counts two serial and five parallel closed phases. No release or hotfix ran, so both halves end with the seed README only. The pair cost $0.6636 in total.

Code: [run005 serial/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run005/serial/main) and [run005 parallel/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run005/parallel/main). README: [run005 serial README](https://github.com/aaronpiipponen/toy-raytracer/blob/run005/serial/main/README.md) and [run005 parallel README](https://github.com/aaronpiipponen/toy-raytracer/blob/run005/parallel/main/README.md).

### run006

A pair that completed. The pair started both halves at 03:27:43. The serial hotfix ended at 05:51:55 and the parallel hotfix at 05:08:55, so the parallel half finished 42 minutes 59 seconds sooner and cost $0.6312 more. Both halves ended with a root README, documentation pages and a render pipeline diagram.

Code: [run006 serial/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run006/serial/main) and [run006 parallel/main](https://github.com/aaronpiipponen/toy-raytracer/tree/run006/parallel/main). README: [run006 serial README](https://github.com/aaronpiipponen/toy-raytracer/blob/run006/serial/main/README.md) and [run006 parallel README](https://github.com/aaronpiipponen/toy-raytracer/blob/run006/parallel/main/README.md).
