# Run a toy test

This page covers creating, driving, recording and scoring a toy run of the workflow on the toy raytracer for a person testing the workflow.

The toy project is a small Rust raytracer in a separate seed repository. One run plays the workflow on it in two halves, the serial half and the parallel half. The baseline plays a plain session without the workflow. [Toy runs](/docs/experiments/toy-runs.md) describes the recorded runs and their results.

## The seed and the run folder

The seed repository holds the starting state on `seed/` branches and a record of every finished run. `new` creates the next numbered pair beside the seed, never from another run. Numbering counts recorded pair runs of the current toy model only. The baseline run name is `rt-baseline-<model>-001`.

A run folder `rt-<model>-<n>` holds two complete workspaces, `serial` and `parallel`. Each half has its own root, a `project.git` with one worktree per project branch, and an `AGENT-INSTRUCTIONS/` folder. Neither half can reach an earlier run. Each root is a clone of only `seed/workflow`, its project repository receives only the project branches, and both lose their link to the seed.

![A run folder with a serial and a parallel workspace, each holding a project repository and an AGENT-INSTRUCTIONS folder, and a record step that fetches both halves' project branches and workflow roots into the seed repository and rebuilds main from the parallel half.](/docs/assets/diagrams/toy-run-layout.svg)

`record_half` fetches each half's project branches and its workflow root into the seed as `rt-<model>-<n>/<half>/<branch>` and `rt-<model>-<n>/<half>/workflow`. The command writes each half's `run-summary.md` and `run-data.json` into that half's `AGENT-INSTRUCTIONS/` folder, beside `PLANS/`.

## Settings

Two settings files start from tracked examples with placeholder values. Copy each, fill every value, and leave the copy untracked, because Git ignores both.

- `toy/toy.example.json` becomes `toy/toy.json`. A missing or mistyped key stops the command with a message naming the key.
- `toy/profile.example.json` holds the context profiler settings and becomes `toy/profile.json`.

The keys of `toy/toy.json` are:

| Key | Holds |
|---|---|
| `seed` | The seed repository |
| `runs` | The folder that holds each test checkout |
| `public_repo` | The public repository address used in the seed's run links |
| `denied_plugins` | The plugin directories the run must deny |
| `scratch` | The shared scratch directory a run may use |
| `model` | The model every driven session starts on, as `provider/model#variant` |
| `auto_replies` | How many automatic replies one session may receive before the run stops as stalled |

The project branches are fixed: `main`, `plan-a`, `plan-b` and `plan-c`. The serial order, the parallel release order and the recording all name `plan-a`, `plan-b` and `plan-c`.

`denied_plugins` applies when the global OpenCode configuration loads the workflow from another checkout. The run then loads this repository's plugins and denies the copies the global configuration loads. When the global configuration loads this repository's plugins, the run uses them as loaded and adds no plugin entry.

A global configuration that loads only some of the workflow, subagent-foreground, coordinator and browser plugins stops the run with a message naming the missing plugins.

Every driven session starts on `model`. The coordinator and the documentation hotfix, which the plugins open, run on the `sessions` table of the half's `AGENT-INSTRUCTIONS/LOCAL/models.json`, and the seed sets those entries to the same model. A recording stops unless its sessions report one model, with a message naming each model it finds and the sessions that report it, so `model` and the seed's session entries must name one model.

The seed `workflow` branch's `AGENT-INSTRUCTIONS/LOCAL/workflow.toml` grants `shell.docs` and `shell.reports` the pattern `AGENT-INSTRUCTIONS/TOOLS/humanized *`. Its `shell.reports` also grants `python toy/chart.py *` and `python .github/scripts/check-links.py*`.

### Costs

`toy/costs.json` holds four rates for each `provider/model`, in dollars per million tokens: uncached read 0.15, cached read 0.003, uncached write 0.60 and cached write 0.60. DeepSeek prices both writes at the output price. These are the off-peak rates, and peak is twice them. A model with no entry stops the summary with a message naming the key. `off_peak: true` adds the off-peak note to each summary and labels the charts with off-peak rates. The provider's own cost field is ignored.

## Check a seed workflow side

`toy/refresh_seed.py` checks the workflow side of one seed repository against explicit arguments. The arguments name the seed repository, the expected model, the test kind and the expected plans. A browser test names a port and each lock in `--lock` arguments. A CLI test refuses `--port`. The script reads no settings file and no project configuration.

```bash
python toy/refresh_seed.py --seed <seed-repository> --model <provider>/<model>#<variant> \
    --test-kind browser --port <port> --lock <lock> --plan <plan>
```

Check mode is the default mode and writes nothing to the seed repository. The script prints one `PASS` or `FAIL` line for each of nine items. A `FAIL` line names the defect that breaks a first run. The command exits 0 when every item passes, 1 when any item fails and 2 for a usage refusal or a missing prerequisite.

With `--apply` and `--scratch`, the script clones branch `seed/workflow` into the scratch directory. The clone receives the instruction snapshot from this repository, a `selection.py` created from the publishing example when the seed lacks one, and the model entries, lock lists and browser address named by the arguments. The script prints the clone status and diff summary and then the check report for the scratch clone. The script commits nothing and pushes nothing. A person commits a refresh from the scratch clone in the seed repository after a review.

## The serial and parallel halves

One run compares the two workflow shapes. The serial half has no coordinator and runs the plans in the order plan-a, plan-b, plan-c, each followed by its own release. The parallel half has the coordinator and runs all three plans together, then the releases in the order plan-c, plan-b, plan-a. Both halves end with the documentation hotfix, so one run records both shapes through the same end.

## Create and drive a run

```bash
python toy/run.py new
```

`new` refuses while the runs folder holds a pair run folder or a baseline run folder, and names the folder to finish or discard.

Before it starts a session, the command clears the service's cached locations of each half and waits until the `plan` and `release` commands are registered. A run path reused after a discard then boots with the workspace registered.

Both halves run in two threads so their sessions start in the same minute.

- The serial half starts one plan at a time, and each plan starts its release once its cleanup rows before `REL` are done.
- The parallel half starts one `/plan` session per plan, links each to the coordinator, and starts each release once the earlier releases have merged and archived their plans and that plan's cleanup rows before `REL` are done.

After its releases each half starts its documentation hotfix, answers it with the same approval line and waits for its `HOTFIX COMPLETE` line.

Each session counts its automatic replies against `auto_replies`. A pending question form on a session receives a first-option answer through `new_output`, counted as one automatic reply. A form with an external field, or a field type outside the service form union, stalls the pair, naming the session and the form. Held-plan and user-test stage suppression stands before form handling, so a suppressed session receives no form answer and no stall.

The seed plans carry `SV` and `REL` only, and no standing `MR` row, so the run starts no user test. The driver starts one only for a plan that carries a `UT` row, as the next section describes.

A release that decides a merge-resolution pass inserts an `MR` row directly before `REL` at its sync step. With no `MR` row, releases start as they do with every other row finished. With an unfinished `MR` row standing before a release starts, `release_due` returns false, so the driver does not start or restart the release. A row inserted after the release session starts does not stop that session, because `answer_releases` keeps answering a running release through the pass.

### User tests in a run

The three seed plans carry `SV` (closing survey) and `REL` (release) cleanup rows and no `UT` row, so a run starts no user test. The driver still supports a plan that carries a `UT` row: it starts the writer, runs `/user-test`, and sends the report's problems back for one remediation phase. The seed's `AGENT-INSTRUCTIONS/LOCAL/user-test.json` holds exact `cargo` commands and no locks.

For such a plan, the driver follows this order:

1. It never starts the suite writer itself and never polls the suite folder. It waits for the writer's session to end and for the orchestrator's turn after it, so the first suite files alone do not start the test. Then it tells the orchestrator that it started the user test and that it must wait for the merged report. If no suite writer session exists at the first driver check at or after 120 seconds after the writing stage starts, the driver stalls the pair.
2. It runs `/user-test` in the orchestrator's session and reads `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md` once the run ends.
3. It sends every listed problem to the orchestrator for one remediation phase. It starts no shadow session.

The writer and the merger run on the toy model.

A paused user test stalls the pair with that state, and a resumed pair stalls on it again, because the driver has no automatic recovery for it.

### Recording

After both halves finish, or one stalls, the command exports every session of each half once, subagents included, writes the summaries and records the run. A completed run is recorded as `rt-<model>-<n>/serial/*` and `rt-<model>-<n>/parallel/*`, its runs table gets one row for the run linking both halves, and the folder is deleted. A stalled run is recorded on its run branches, leaves the seed's `main` unchanged, and its stall record names the stalled half, its session and its reason. Nothing is pushed.

`run-summary.md` holds the wall clock, the uncached read, cached read, uncached write and cached write tokens, the cost, the session count and a per-session table with each session's role. The per-session table includes any user-test writer, testers, merger and remediation sessions a plan with a `UT` row adds. `run-data.json` holds the run's `started` and `ended` times, one entry per session with its `created` and `ended` times, tokens and cost, and the coordinator events the plans received (`HOLD ARMED`, `CHANNEL OPEN`, `RESOLVED` and `PAIR RESOLVED`) with their times and pairs. The report charts read it.

Each half's clock starts at the earliest session of either half and ends at its own hotfix. On a stall both halves use the stall end.

### What a completed run publishes

The seed's `main` is rebuilt from the parallel half. The parallel half's README becomes `README-RUN.md`, `toy/public-readme.md` becomes `README.md`, and the runs table in it lists every recorded run. The baseline row comes first.

## Resume, read or discard a run

### Resume a stopped run

```bash
python toy/run.py 4
```

The command reads each half's `.opencode/toy-drive.json`, drives whatever remains, writes any missing summary, records both halves the same way, and deletes the folder.

### Read a stalled run

The command replies to three kinds of idle session:

- a plan orchestrator with open phases or cleanup rows
- a release whose plan is not archived yet
- a hotfix without its completion line

A session is idle for the command only when it and every session below it have stopped, so a background subagent's result wakes its parent before the next reply. A plan the coordinator holds before an overlapping phase is left alone. The coordinator or the partner orchestrator resumes it with the settlement. A paused user test stalls the pair with that state.

Each session counts those replies, up to `auto_replies` in `toy/toy.json`. When a session in either half reaches the limit, the whole run stops. The command starts no new work, interrupts every running session in both halves, ends the clock at the stall, writes both summaries with the stalled half, its session, its reason and its last message, and records the run as stalled.

### Discard a run

```bash
python toy/run.py discard 4
```

The command deletes both halves without recording them, so the next `new` reuses the number.

### Salvage a run that was not recorded

A run that stopped before recording has its sessions in the OpenCode session database. The salvage command archives those sessions under `toy/raw/` in the layout the analysis reads, with each half's export files, `run-data.json` and an entry in the sessions index for each session. A run whose pair folder is gone gets its worktrees rebuilt from the database with the `--reconstruct` option.

```bash
python toy/salvage.py 4
python toy/salvage.py 4 --reconstruct
```

The command reads the seed, the runs folder and the model from `toy/toy.json`, and the session database in read-only mode. It groups the sessions of the run by half and worktree from their directories under the pair folder, `serial` and `parallel`, checks the pair name folder and the `run<n>` folder, and exports each session through the OpenCode command line. The command fails with a message naming the run when the database holds no session for the run or for a half.

When a half's `project.git` folder exists on disk, the command writes the half's `run-summary.md` and `run-data.json` in the half, archives the run and records the half's seed branches. Git operations use the identity in the user Git configuration. A half without a `project.git` folder gets its sessions archived, without seed branches at the archive stage, and the command prints that outcome for the half.

The command leaves the pair folder in place. Delete the pair folder by hand after a salvage that records both halves from surviving worktrees.

With `--reconstruct`, the command continues from the archived exports. It derives the seed base trees at the run start, the `seed/workflow` commit for a half root and the `seed/main` commit for a project worktree. It replays completed `write`, `edit` and `read` calls and simple shell move, copy and delete commands in timestamp order onto the base trees. It writes the replayed trees under `toy/raw/<run>/reconstructed/<half>/<worktree>/` and recovers exact bytes for snapshot indexed paths.

Exact bytes come from a content store with snapshot objects, seed base blobs, setup template files and recorded writes and reads, matched by git blob hash from the snapshot index. The snapshot repository for a worktree comes from the session project id and the session directory in the database.

A half root with no snapshot gets its plan archive moves, `LOCAL` setup slots from the other half and `TOOLS` symlink from the finishing stage. Both roots get a run summary and run data written from the exports.

The command prints a verification report per half with exact, replayed-only, missing and mismatched counts, and names each missing or mismatched path:

- A file counts exact when a snapshot index names it and its bytes carry the indexed hash.
- A file without snapshot coverage counts replayed-only and carries replayed contents. Shell commands beyond the replayed move, copy and delete forms do not change replayed contents.
- An indexed file with no matching bytes in the store stops the command with a message naming the run, the half and the path, after the trees and the report are written.

The command then records `<run>/<half>/<branch>` branches in the seed from the reconstructed trees, each project branch with the transcripts of its top-level sessions, and `<run>/<half>/workflow` from the tracked root paths. It leaves the seed `main` branch in place.

## Run the baseline

The baseline is one plain session in a checkout of the project with no workflow. It reads `toy/baseline/AGENTS.md` and `toy/baseline/plans.md`, a single plan for the whole job: the three areas of the raytracer, their tests, and the documentation and README release at the end.

`toy/baseline-physics/` holds the physics toy baseline template in the same shape, with `AGENTS.md`, a five-stage pre-made roadmap in `plans.md`, and `prompt.txt`. The baseline run command reads `toy/baseline/`.

```bash
python toy/run.py baseline
```

The command refuses while the runs folder holds a pair run folder. It creates or resumes `<runs>/rt-baseline-<model>-001` from the seed's `seed/main` branch, adds the two files, and sends the prompt in `toy/baseline/prompt.txt` to the session on the model in `toy/toy.json`. It replies `Continue until every plan is complete.` whenever the session goes idle without `ALL PLANS COMPLETE` as the last line, up to the same reply limit. The checkout loads none of this repository's plugins.

The command then writes `run-summary.md` and `run-data.json`. It records the run under the baseline run name's `main` branch, and adds its row first in the seed's runs table by refreshing only the published `README.md` on the seed's `main`.

The baseline never becomes the seed's `main` code, which stays the code of the run the seed publishes. A baseline session that is already complete is finalized without a model turn. Recording a baseline replaces the recorded baseline `main` branch.

`python toy/run.py discard baseline` deletes a test checkout without recording it. The template in `toy/baseline/` is the rerunnable input. To repeat the baseline by hand, copy `toy/baseline/` into a checkout of the project, open OpenCode there and send the prompt text.

## Score the products

`toy/score.py` rates what each recorded run built. [Product quality](/docs/experiments/product-quality.md) describes the rubric. Scoring needs Python 3.11 or later, a Rust toolchain with `cargo`, `clippy` and `rustfmt` on the `PATH`, and the Chromium headless shell that Playwright installs.

A branch passes the gate when the four Cargo checks pass and its default run exits with status 0, writes nothing to standard output, and writes a valid 400 by 200 PNG named `render.png`.

1. Measure every recorded `main` in the seed, or name branches after the file to measure only those. The examples write their output to a `scores/` folder at the repository root, and Git ignores that folder. The score records behind the published reports are committed under `toy/scores/`.

   ```bash
   python toy/score.py measure --out scores/measured.json
   ```

   The command checks each branch out in a temporary worktree, runs the four Cargo checks and the default render, probes the built program, and lays out every SVG to find labels that leave their shape, cross another shape's edge or overlap another label. It writes one JSON entry per branch, and it keeps each default render under `toy-score-renders/` in the scratch directory named in `toy/toy.json`.

2. Export the products that passed the gate for the judge.

   ```bash
   python toy/score.py export scores/trees --measured scores/measured.json rt-baseline-deepseek-v4.1-flash-001/main rt-deepseek-v4.1-flash-001/main
   ```

   The folder holds one copy per branch under a shuffled label, `T1` to `T<n>`, without `transcripts/`, `AGENTS.md`, `plans.md`, `run-summary.md` and `run-data.json`. Each copy holds the default render as `render.png`, every SVG rendered to a PNG under `rendered/`, and any edit of `docs/requirements.md` as `requirements.diff`. The label key is written beside the folder as `trees-key.json`, where a judge reading the folder does not see it.

3. Judge the anchor tree for the product model and each exported copy in three independent passes with the `product-judge` subagent. The brief for each pass names one exported tree and `toy/judge-prompt.md`. The prompt carries a `Rubric version: 1` line and the definitions of the rubric's judged items. Each pass follows that prompt and records an `evidence` entry for every judged item it scores, giving a `path:line` citation plus a short quote or exact observation. Map each label back through the key and save the passes as JSON keyed by branch.

4. Print the score table.

   ```bash
   python toy/score.py total scores/measured.json scores/judged.json <anchor-branch>
   ```

   A branch that failed the gate shows `gate failed`. A branch without judged scores shows `not judged`. The command stops with an error when a branch edited `docs/requirements.md` and its judged scores carry no `hygiene.specification_kept`.

The command also stops with an error naming the branch and item when a pass verdict lacks evidence for a judged item, and with an error naming the anchor when the anchor branch has no score. The optional anchor argument prints, after the main table, the total and per-part delta of each scored branch against the anchor judged in the same round.

One anchor tree for a product model is judged in every scoring round with the trees scored in that round. A round's judged file holds the anchor branch and the branches scored in that round, and branches outside that round keep their stored verdicts. The delta against the anchor in the same round is the comparable figure across rounds. A rubric change triggers re-judging recorded trees, and the anchor bridges the rubric versions.

## Build the report charts and images

`toy/report.py` draws the charts the [toy run reports](/docs/experiments/toy-runs.md) show from the seed's recorded `run-data.json` files and the measured and judged score files of the previous section. It composes the product images from the judge export and its label key.

1. Build the charts.

   ```bash
   python toy/report.py charts docs/assets/charts scores/measured.json scores/judged.json
   ```

   The command reads each recorded run's `run-data.json` from the seed named in `toy/toy.json`, and the product scores from the measured and judged files named as arguments. It writes each chart's data as JSON into the directory and draws its SVG beside it. `run-costs` holds the cost of every recorded run and half. `cost-and-quality` holds each scored product's cost against its quality score. `points-lost` holds the points each scored product lost by rubric part. `<run>-timeline` holds one pair's two halves over time, with each plan's work, holds and release, and the hotfix. `<run>-cost-by-owner` holds that pair's cost by the top-level session each session works under.

   The `<run>` prefix in the timeline and cost-by-owner names is the run name of the last pair in sorted order that records both halves, returned by `latest_pair` in `toy/report.py`. A name such as `rt-deepseek-v4.1-flash-009-timeline` follows that form. The command writes the two files for that pair and leaves files for other pair runs in place, so only the files with that prefix match the seed's data. The `run-costs`, `cost-and-quality` and `points-lost` row and point labels are the run names from the seed runs. A pair half label adds the half name after the run name, as in `<run> serial`.

   `toy/report.py` derives each axis range from the plotted data. `axis_max` returns the smallest multiple of the step at or above the value, and at least one step. `axis_min` returns the largest multiple of the step at or below the value, and one step below the value when the value is on a multiple. Each axis takes its value and step from the data:

   | Axis | Value | Step |
   |---|---|---|
   | Cost of `run-costs` and of `cost-and-quality` | The highest recorded run cost, through `axis_max` | $0.50 |
   | Cost-by-owner | The larger half total for that pair | $0.50 |
   | `points-lost` | The largest total lost by one scored product | 2 points |
   | Timeline | The largest span end in both halves | 30 minutes |

   The quality axis of `cost-and-quality` ends at 100 and steps by 2 points. Its minimum is `axis_min` of the lowest plotted quality score, so the axis starts below the lowest score.

   `toy/chart.py` sizes the label column of bar and timeline charts from the longest label, with `label_column`. Bar charts use row labels at font size 14. The timeline chart uses group labels at font size 16 and lane labels at font size 14. The left plot edge is 24 units plus the widest label width plus 16 units.

2. Compose the product images from the judge's export.

   ```bash
   python toy/report.py images docs/assets/products scores/trees
   ```

   The command reads the export folder passed as an argument and the label key beside it, named `<export>-key.json` after the export folder. It writes `product-renders.png` with the default render of each exported product that the seed runs name, at 280 pixels wide. `logos.png` shows the baseline product's logo beside the parallel product's logo for the pair named in the timeline charts. `diagrams.png` shows the baseline product's render pipeline diagram above that parallel product's diagram.

`toy/chart.py` draws one chart from a hand-written data file the same way.

```bash
python toy/chart.py docs/assets/charts/run-costs.json
```

## Analyze a recorded run

The analysis loads the archived runs under `toy/raw/`, applies the completion boundary and writes one dataset per run with a run index under `toy/raw/analysis/`. The build command rebuilds every dataset from the archive. The validate command recomputes the named checks and prints `ok` when each check passes. [Methodology](/docs/experiments/methodology.md) defines the boundary, the time parts, the reference speed, the pause rule, the cost basis, the quality source and the limits.

```bash
python toy/analysis/build.py build
python toy/analysis/build.py validate
python toy/analysis/test_analysis.py
```
