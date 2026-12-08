# Workflow comparison

The baseline finished fastest and cheapest, and run006's parallel half finished 42 minutes 59 seconds sooner than its serial half, cost $0.6312 more and scored higher.

**Evidence status:** Comparative, one baseline and one run pair. All three ran DeepSeek V4.1 Flash on the `low` variant on 6 December 2026, off-peak.

**The short version:**

- One plain session built the whole toy product in 23 minutes for $0.10.
- The workflow took 1.7 to 2.4 hours and $1.38 to $2.01 for a product of about the same quality.
- Running the three plans at once under the coordinator saved 43 minutes against running them one after another. It cost 63 cents more, nearly all of it in the plans' own work, which included four extra resolution phases.
- The toy is far too small to show what the workflow is for, so these numbers say that the workflow works, not that it pays off.

The baseline is one plain session with no workflow plugin. The two workflow halves are run006's serial and parallel halves, built from the same seed. Each run's figures are in [Toy runs](/docs/experiments/toy-runs.md#all-runs), the method and the run narrative in [Workflow end to end](/docs/experiments/workflow-end-to-end.md), and the quality rubric in [Product quality](/docs/experiments/product-quality.md).

## Results

| Measure | Baseline | run006 serial | run006 parallel |
|:---|:---|:---|:---|
| Sessions | 1 | 66 | 83 |
| Wall clock | 0h 23m 28s | 2h 24m 11s | 1h 41m 12s |
| Uncached read | 164605 | 3839198 | 5606412 |
| Cached read | 7902464 | 58119296 | 89071360 |
| Uncached write | 79387 | 1049001 | 1504312 |
| Cached write | 0 | 0 | 0 |
| Cost | $0.0960 | $1.3796 | $2.0108 |
| Quality /100 | 92.0 | 92.7 | 95.3 |
| Tests on `main` | 27 | 23 | 21 |
| Phases closed as `done` | None, no plan status table | 11 | 15 |
| Documentation | Root README and documentation pages | Root README and documentation pages | Root README and documentation pages |

These figures are the reference for a follow-up with the same seed and model.

## Where the time goes

The timeline shows both halves of run006 on one clock. In the serial half each plan waits for the one before it and its release. In the parallel half all three plans start at once, and the coordinator holds plan-a twice while it settles an overlap with plan-b and then with plan-c.

![Two groups of lanes, serial above and parallel below, on a clock from 0 to 150 minutes. In the serial half the plans run one after another, each followed by a short release, and the hotfix ends at about 144 minutes. In the parallel half the three plans start together, dashed outlines mark plan-a's two holds and the partner holds of plan-b and plan-c, the releases follow in the order plan-c, plan-b, plan-a, and the hotfix ends at about 101 minutes.](/docs/assets/charts/run006-timeline.svg)

| Lane | Serial half, minutes | Parallel half, minutes |
|---|---|---|
| plan-a work | 0.0 to 39.8 | 0.0 to 73.9 |
| plan-a held | None | 3.5 to 26.8 and 28.0 to 55.9 |
| plan-a release | 40.2 to 41.9 | 84.1 to 89.5 |
| plan-b work | 42.2 to 82.9 | 0.0 to 80.2 |
| plan-b held | None | 3.5 to 26.8 |
| plan-b release | 83.4 to 89.6 | 80.4 to 83.9 |
| plan-c work | 90.0 to 122.7 | 0.0 to 60.3 |
| plan-c held | None | 28.0 to 55.9 |
| plan-c release | 123.1 to 126.0 | 60.6 to 63.3 |
| Documentation hotfix | 126.2 to 144.2 | 89.7 to 101.2 |

Three things stand out:

- **The parallel plans take longer each, but they overlap.** Plan-a's work spans 74 minutes in the parallel half against 40 in the serial half, and plan-b's 80 against 41. Running side by side still ends the plan work at 80 minutes instead of 123.
- **A hold stops only the held phase.** Plan-a sat under a hold for about 51 of its 74 minutes, and its subagents still returned work during both holds.
- **The release order costs waiting time.** The parallel releases run in the order plan-c, plan-b, plan-a, so plan-a finished its work at 73.9 minutes and waited until 84.1 for its release to start.

Each release takes 2 to 6 minutes in either half. The hotfix takes 18 minutes in the serial half and 11.5 in the parallel half.

## Where the money goes

Each session works under one top-level session: a plan orchestrator, the coordinator, a plan release or the documentation hotfix. Adding each session's cost to its top-level session shows where each half spent its money.

![Two stacked bars. The serial half spends $1.08 under the plan orchestrators, nothing under a coordinator, $0.10 under the releases and $0.20 under the hotfix, for $1.38. The parallel half spends $1.63 under the plan orchestrators, $0.08 under the coordinator, $0.09 under the releases and $0.21 under the hotfix, for $2.01.](/docs/assets/charts/run006-cost-by-owner.svg)

| Top-level session | run006 serial | run006 parallel |
|---|---|---|
| Plan orchestrators and their subagents | $1.0846 | $1.6320 |
| Coordinator and its conflict investigators | None | $0.0784 |
| Plan releases and their subagents | $0.0997 | $0.0935 |
| Documentation hotfix and its subagents | $0.1953 | $0.2069 |
| Total | $1.3796 | $2.0108 |

The plans' own work explains $0.55 of the $0.63 gap. The parallel half closed 15 phases against the serial half's 11, and four of its closed phases are the resolution phases A2r, B2r, A3r and Z1r that the holds produced.

The coordinator and its two conflict investigators cost 8 cents.

## Product quality

All three products meet every requirement and end with a passing test suite, a root README and documentation pages. The scores differ in the code, the tests and the documentation:

- **The baseline scores 92.0.** Its logo clips the last letter of the project name, its diagram has text outside a box and a label across a border, and one test misses a check. It is the only one of the three that puts a plane in the scene.
- **The serial half scores 92.7.** It builds a plane the scene never uses, its diagram leaves out the bounce loop and the sky branch, its pages never say that standard output stays empty, and it rewords `docs/requirements.md`.
- **The parallel half scores 95.3.** It builds a plane the scene never uses, and its pages never say that standard output stays empty.

[Product quality](/docs/experiments/product-quality.md#what-separates-the-products) shows the logos and diagrams side by side.

## Reading the comparison

The baseline is not a workflow result. One plain session with no coordinator, no plan status table, no releases and no hotfix built the whole product. Its 23 minutes and $0.0960 are a reference for the product, not a measure of workflow overhead.

The two halves are one run pair from the same seed. The serial half runs the plans one at a time. The parallel half runs all three under the coordinator, which holds overlapping work and has the plans agree on shared designs. The parallel half finished sooner, cost more and scored 2.6 points higher. One pair cannot show whether that quality difference repeats.

## Limits

- **The toy is too small for the workflow.** About 1,000 lines of Rust in three plans fit easily in one session's context. That hides what the workflow exists to handle on a real project: plans that outgrow one session, the context rot of a single long session that loses track of earlier decisions, and reviews that catch what one session misses. The comparison shows the workflow's overhead and none of those benefits.
- **A bigger toy per run is too expensive.** A toy large enough to show those effects would cost many times more per run. The workflow is in active use on real projects, where its quality is reviewed continuously. The toy runs are extra evidence that the workflow does what it claims, end to end, with real agents.
- One baseline and one run pair, with one model, one seed and one day. A second pair or a different model may move the times, the costs and the scores.
- The costs are off-peak DeepSeek prices. A peak-hour run costs twice these rates.
- The quality scores come from one judging pass, and a second pass disagreed on a few items. Score differences of one to three points are within that disagreement.

## Open questions

- A second baseline and run pair, to show whether the 43-minute gain, the 63-cent extra cost and the quality difference repeat.
- A pair on a different orchestrator model, to separate the workflow's cost from DeepSeek V4.1 Flash's.
