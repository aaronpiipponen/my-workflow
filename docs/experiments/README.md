# Development logs

These pages are the development logs of the toy runs that exercise my-workflow, with the architecture notes the runs informed.

Each log records one recorded run or one round of runs, measured from the run data, so every change to the workflow and its agents starts from what the recorded runs showed.

The logs are:

- [Toy runs](/docs/experiments/toy-runs.md) lists every recorded toy run on both toys with its status, normalized time, sessions, cost and tokens.
- [Physics toy results](/docs/experiments/physics-toy-results.md) reports the Muse Ember round 001 and DeepSeek V4.1 Flash physics toy runs, with their quality scores and the two DeepSeek stalls.
- [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) reports the Muse Ember round 001 and DeepSeek V4.1 Flash raytracer toy runs, and the DeepSeek re-score group with its limits.
- [Workflow end to end](/docs/experiments/workflow-end-to-end.md) asks whether the workflow builds the toy project end to end, and where it breaks.
- [Workflow comparison](/docs/experiments/workflow-comparison.md) compares the baseline with the serial and parallel halves of rt-deepseek-v4.1-flash-009 on normalized time, tokens, cost and quality.
- [Product quality](/docs/experiments/product-quality.md) explains how the rubrics score each product and what each scored branch loses.
- [Injected context cuts](/docs/experiments/context-cuts.md) shows how much text each role receives before and after the workflow's injected context was trimmed. It also compares the full toy run before and after that trimming.
- [Methodology](/docs/experiments/methodology.md) defines the completion boundary, time parts, normalized time, pause rule, cost basis, quality source and coverage, and states the limits of comparing runs.
