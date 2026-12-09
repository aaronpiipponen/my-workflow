# EXPERIMENTS.md - Disposable experiment work

Read this file when a phase's gate level is `experiment`. `REPO-RULES.md` §0a keeps the one-line rule.

## 0a. Two kinds of work: product and experiment

Every phase and every piece of code is either **product** or **experiment**. Plans mark
experiment phases with the `experiment` gate level. When the kind is unclear, ask.

- **Product code** stays in the operating product or does real recurring work: everything in
  the product packages, command adapters, migrations, configuration and clients.
  Every rule in this file applies, proportionally to a hobby project.
- **Experiment code** answers one question for one user decision: measurement, tuning,
  prompt/model/ranking comparison, benchmarks, oracle generation, judging, sampling, one-off
  analysis. It is disposable and lives in the workspace's experiment directory, named in
  `AGENT-INSTRUCTIONS/LOCAL/repo-rules-domain.md`. It may import product code;
  product code never imports it. Hardcoded values, copy-paste, inline logic in the script,
  foreground or `nohup` runs, crashing on unexpected input, and no tests are all acceptable.
  Do not build validated config keys, strict DTO or replay frameworks, lifecycle commands,
  seam/config-index entries, permanent runbooks, or unit-test suites for it. Aim for working
  within about a day; if it needs several days of engineering, stop and ask whether the
  question can be answered more cheaply.
- **Rules that still bind experiments**, because breaking them makes the answer wrong or does
  real harm:
  1. Hidden labels: a target's official labels, and anything derived from them, never enter the
     model, prompt, or selection input of an experiment that measures inference quality.
  2. Honest results: record exactly what ran (inputs, model, settings, sample); never fabricate,
     tidy, or cherry-pick results; report failures as failures.
  3. No writes to product/final stores, and no overwriting authoritative data or evidence a
     decision relies on.
  4. No secrets printed, committed, logged, or transferred.
  5. Outputs a later decision depends on stay saved and unchanged.
- Results and decisions go into a dated note in the plan folder's `findings/` directory (for
  example `findings/<name>-<date>.md`). Permanent docs record only the accepted decision.
- An accepted result reaches the product through a product phase that rebuilds only the needed
  mechanic cleanly on existing seams. Never promote experiment code as-is, and never gold-plate
  an experiment in anticipation of promotion. When its scoped cleanup gate arrives, finished or
  no-longer-useful experiment code, with its temporary tests, moves, under the same file names, to
  the experiment archive named in `AGENT-INSTRUCTIONS/LOCAL/repo-rules-domain.md`; do not preempt a
  plan's scheduled transition. Files are archived
  exactly as they are at that moment: never edited, fixed, documented further or run afterwards.
  The archive's only documentation is its root `README.md`. Product and active experiment code
  never import or run anything inside the archive.
