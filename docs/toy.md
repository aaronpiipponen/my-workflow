# Run a toy test

This page covers creating, driving, recording and scoring a toy run of the workflow on a configured toy project.

Each toy project lives in a separate seed. The tracked example configures a Rust raytracer and a static physics playground. One run plays the workflow on a project in two halves, the serial half and the parallel half. The baseline plays a plain session without the workflow. [Toy runs](/docs/experiments/toy-runs.md) describes the recorded raytracer and physics toy runs.

## The seed and the run folder

The seed holds the starting state on `seed/` branches and a record of every recorded run. `new` creates the next numbered toy run beside the seed, never from another run. Numbering counts recorded two-half toy runs of the project model only, per project. A baseline run name carries its own number, as in `<prefix>-baseline-<model>-<n>`. The raytracer uses prefix `rt` and the physics playground uses prefix `px`.

A run folder `<prefix>-<model>-<n>` holds two complete workspaces, `serial` and `parallel`. Each half has its own root, a `project.git` with one worktree per project branch, and an `AGENT-INSTRUCTIONS/` folder. Neither half can reach an earlier run. Each root is a clone of only `seed/workflow`, its project repository receives only the project branches, and both lose their link to the seed.

![A run folder with a serial and a parallel workspace, each holding a project repository and an AGENT-INSTRUCTIONS folder, and a record step that fetches both halves' project branches and workflow roots into the seed and rebuilds main from the parallel half.](/docs/assets/diagrams/toy-run-layout.svg)

`record_half` fetches each half's project branches and its workflow root into the seed as `<prefix>-<model>-<n>/<half>/<branch>` and `<prefix>-<model>-<n>/<half>/workflow`. The command writes each half's `run-summary.md` and `run-data.json` into that half's `AGENT-INSTRUCTIONS/` folder, beside `PLANS/`.

## Settings

Three settings files start from tracked examples with placeholder values. Copy each, fill every value, and leave the copies untracked, because Git ignores the harness copies.

- `toy/toy.example.json` becomes `toy/toy.json`. It holds the global keys only.
- `toy/projects.example.json` becomes `toy/projects.json`. It holds one entry per toy project.
- `toy/profile.example.json` holds the context profiler settings and becomes `toy/profile.json`.

A missing or mistyped key stops the command with a message naming the key. A per-project fault names `projects.<id>.<key>`.

The keys of `toy/toy.json` are:

| Key | Holds |
|---|---|
| `denied_plugins` | The plugin directories the run must deny |
| `scratch` | The shared scratch directory a run may use |
| `auto_replies` | How many automatic replies one session may receive before the run stops as stalled. A turn that ends with an error from the model provider is retried after a wait and does not count against this limit |

Each entry of `toy/projects.json` holds these keys:

| Key | Holds |
|---|---|
| `prefix` | The run name prefix, lowercase letters only, unique across projects |
| `seed` | The seed |
| `runs` | The folder that holds each test checkout of the project |
| `public_repo` | The public repository address used in the seed's run links |
| `model` | The model every driven session starts on, as `provider/model#variant` |
| `integration` | The integration branch every plan branches from (`main` for both tracked projects) |
| `plans` | The plan branches of the project, one or more |
| `plan_subjects` | One subject phrase per plan in `plans`, named in each plan brief |
| `baseline_dir` | The baseline template folder in this repository |
| `baseline_commit` | The commit message that starts a baseline checkout |
| `gate` | The scoring gate, `cargo` or `browser` |
| `judge_prompt` | The blind judge prompt file for the project |
| `rubric` | The scoring rubric JSON file for the project |
| `release_gate` | The gate phrase named in each release brief |
| `published_half` | The half a finished toy run rebuilds the seed's integration branch from, `serial` or `parallel` |
| `public_readme` | The published README template whose runs table replaces the template placeholder |
| `test_kind` | The user test kind, `cli` or `browser` |
| `ports` | The serve ports for a browser test, `serial`, `parallel` and `baseline`, and null for a cli test |
| `locks` | The named locks a user test holds |

`projects.json` also holds `default`, the project id a command selects with no flag. `toy/run.py`, `toy/salvage.py`, `toy/score.py` and `toy/report.py` each take one optional leading `--project <id>` before the verb. `toy/refresh_seed.py` takes explicit seed arguments, and `toy/analysis/build.py` reads every configured toy.

The tracked example configures two projects. The raytracer entry is the default, so no flag selects it.

| Project | Prefix | Branches and plans | Gate | Serve ports | Locks |
|---|---|---|---|---|---|
| Raytracer | `rt` | `main`, `plan-a`, `plan-b` and `plan-c` | cargo | none | none |
| Physics playground | `px` | five plans | browser | 8911 (serial), 8912 (parallel) and 8913 (baseline) | `fleet` and `toy-physics-serve` |

A third toy on the implemented cargo or browser gate is a config entry in this file. Another gate, live-helper kind or browser page or counter convention needs code.

`denied_plugins` applies when the global OpenCode configuration loads the workflow from another checkout. The run then loads this repository's plugins and denies the copies the global configuration loads. When the global configuration loads this repository's plugins, the run uses them as loaded and adds no plugin entry.

A global configuration that loads only some of the workflow, subagent-foreground, coordinator and browser plugins stops the run with a message naming the missing plugins.

Every driven session starts on the selected project's `model`. The coordinator and the documentation hotfix, which the plugins open, run on the `sessions` table of the half's `AGENT-INSTRUCTIONS/LOCAL/models.json`, and the seed sets those entries to the same model. A recording stops unless its sessions report one model, with a message naming each model it finds and the sessions that report it, so `model` and the seed's session entries must name one model.

The seed `workflow` branch's `AGENT-INSTRUCTIONS/LOCAL/workflow.toml` grants `shell.docs` and `shell.reports` the pattern `AGENT-INSTRUCTIONS/TOOLS/humanized *`. Neither seed grants a report pattern for a chart or checker file outside the seed, because neither seed holds those files.

### Costs

`toy/costs.json` holds four rates for each `provider/model`, in dollars per million tokens:

| Model | Uncached read | Cached read | Uncached write | Cached write |
|---|---|---|---|---|
| DeepSeek V4.1 Flash | 0.15 | 0.003 | 0.60 | 0.60 |
| Muse Ember 1.1 | 0.07 | 0.002 | 0.35 | 0.35 |

DeepSeek V4.1 Flash prices both writes at the output price, and Muse Ember 1.1 prices cached write at the normal write price. The DeepSeek rates are the off-peak rates, and peak is twice them. A model with no entry stops the summary with a message naming the key. `off_peak: true` adds the off-peak note to each summary and labels the charts with off-peak rates. The provider's own cost field is ignored.

## Check a seed workflow side

`toy/refresh_seed.py` checks the workflow side of one seed against explicit arguments. The arguments name the seed, the expected model, the test kind, the integration branch and the expected plans. `--integration` defaults to `main`. A browser test names a port and each lock in `--lock` arguments, and a CLI test refuses `--port`. The script reads no settings file and no project configuration.

The `new` command runs this check as a preflight with the selected project's seed, model, test kind, integration branch, locks and plans. For a browser project it also passes the serial port, because the seed template names the serial address. `new` refuses before creating anything when the seed workflow side fails.

```bash
python toy/refresh_seed.py --seed <seed> --model <provider>/<model>#<variant> \
    --test-kind browser --port <port> --lock <lock> --plan <plan> [--integration <branch>]
```

Check mode is the default mode and writes nothing to the seed. The script prints one `PASS` or `FAIL` line for each of 10 items. The `branches` item requires `seed/<integration>` and every `seed/<plan>`, with each plan branch at the seed integration branch commit. A `FAIL` line names the defect that breaks a first run. The command exits 0 when every item passes, 1 when any item fails and 2 for a usage refusal or a missing prerequisite.

With `--apply` and `--scratch`, the script clones branch `seed/workflow` into the scratch directory. The clone receives the instruction snapshot from this repository, a `selection.py` created from the publishing example when the seed lacks one, and the model entries, lock lists and browser address named by the arguments. The script prints the clone status and diff summary and then the check report for the scratch clone. The script commits nothing and pushes nothing. A person commits a refresh from the scratch clone in the seed after a review.

## The serial and parallel halves

One run compares the two workflow shapes. The serial half has no coordinator and runs the project's plans in their listed order, each followed by its own release. The parallel half has the coordinator and runs all plans together, then the releases in the reversed plan order. For the raytracer that order is plan-a, plan-b, plan-c in serial and plan-c, plan-b, plan-a in parallel. Both halves end with the documentation hotfix, so one run records both shapes through the same end.

## Create and drive a run

```bash
python toy/run.py new
python toy/run.py --project physics new
```

`new` refuses while the selected project's runs folder holds another two-half toy run folder, and names how to finish it with `run.py <n>` or discard it with `run.py discard <n>`. Resume is a separate `run.py <n>` command. A baseline folder in the same runs folder does not block a toy run.

`new` then runs the seed refresh preflight for the selected project. A seed whose workflow side fails the check creates no folder.

Before any session starts, creation and resume also:

- Verify that the browser plugin's Playwright module and Chromium resolve from this repository, and install its declared dependencies when they do not.
- Give each half its own workspace store for locks.
- Write the half serve port into the half's user test config. A browser `new` or `resume` refuses while either half port already answers.
- Add a `tool.use` deny policy on `edit:` for the shared instruction tree to each half's configuration, leaving `PLANS/`, `USER-STORIES/` and `LOCAL/` writable.

Before it starts a session, the command clears the service's cached locations of each half and waits until the `plan` and `release` commands are registered. A run path reused after a discard then boots with the workspace registered.

Both halves run in two threads so their sessions start in the same minute.

- The serial half starts one plan at a time, and each plan starts its release once its cleanup rows before `REL` are done.
- The parallel half starts one `/plan` session per plan, links each to the coordinator, and starts each release once the earlier releases have merged and archived their plans and that plan's cleanup rows before `REL` are done.

A due release starts once the plan's cleanup rows before `REL` are done, the plan session is idle, the plan is not held and no question form is pending on it, whether or not the plan has a message waiting for a reply. A plan's release counts finished once the plan is merged and archived and its recorded release session is idle.

After its releases each half starts its documentation hotfix, answers it with the approval reply and waits for its `HOTFIX COMPLETE` line.

Each session counts its automatic replies against `auto_replies`:

- A turn whose newest assistant message carries an error from the model provider spends no automatic reply. The driver sends the same reply again after 120 seconds, and errors from the model provider that continue for 90 minutes stall the run and name the error.
- Every other turn counts as one automatic reply.
- A pending question form on a session receives a first-option answer through `new_output`, counted as one automatic reply.
- A form with a non-hidden external field, or a non-hidden field whose type is outside the service form union, stalls the run, naming the session and the form.

Hold and user-test stage suppression stands before form handling, so a suppressed session receives no form answer and no stall. The leading plan of a channel the coordinator opened is not held: it settles the overlap and may ask the user a product question, so its message receives an answer.

The approval reply to a plan session says the driver runs no commands or actions for the plan apart from the run's automatic steps. For a plan with a user-test row, the driver runs `/user-test` while that row is not done, once the rows before it are done and the story suite is ready. The driver starts the release as a separate session once the plan's rows before `REL` are done. Release and hotfix sessions receive the approval reply without the plan steps.

The raytracer seed plans carry implementation phase rows and the cleanup rows `SV` (closing survey) and `REL` (release). They have no `UT` row and no standing `MR` row, so a raytracer run starts no user test. The physics seed plans carry a `UT` row each. The driver starts a user test only for a plan that carries a `UT` row, as the next section describes.

A release that decides a merge-resolution pass inserts an `MR` row directly before `REL` at its sync step. The `MR` row affects when a release starts:

- With no `MR` row, releases start as they do with every other row finished.
- With an unfinished `MR` row standing before a release starts, `release_due` returns false, so the driver does not start or restart the release.
- A row inserted after the release session starts does not stop that session, because `answer_releases` keeps answering a running release through the pass.

### User tests in a run

The raytracer seed's `AGENT-INSTRUCTIONS/LOCAL/user-test.json` holds exact `cargo` commands and no locks. The physics user test config holds a browser address and named locks, and each half serves on its own port from `ports`.

The driver supports a plan that carries a `UT` row for either project. It waits for the suite writer, makes one `/user-test` attempt, and closes the plan's `UT` row with one continuing message. For such a plan, the driver follows this order:

1. Wait for the suite writer and for a free test slot.

   The driver never starts the suite writer itself and never polls the suite folder. It waits for the writer's session to end and for the orchestrator's turn after it, so the first suite files alone do not start the test. If no suite writer session exists at the first driver check at or after 120 seconds after the writing stage starts, the driver closes the plan's user test with a failure naming the missing writer. While the driver counts the waiting plan as held or the waiting plan session chain is busy, it rewrites the writing stage start time on every poll, so the 120 seconds run from when the plan can spawn its writer.

   One user test is in flight in a half at a time. A plan whose writer finished waits until the earlier user test closes, and the driver waits while a lock named in the project configuration is held by another session or run in the half's coordinator lock store. When the only held project locks belong to the waiting plan session and that session is idle, the driver tells the plan orchestrator the test started and runs `/user-test force` for it. The driver waits while the waiting plan session chain is busy.

   When the only holders blocking the wait are plan sessions of the same half, the driver prompts each idle holder once to release the project locks it holds and waits for its turn to end. It closes the waiting plan's user test with a failure when an idle prompted holder still holds the lock, and the failure names the holder plan, session and lock. A busy holder waits without a prompt. A holder whose plan is at the writing stage of its own user test keeps its locks. The driver starts that plan's test with `force`, and the run takes the locks in one request.
2. Check that the page answers.

   The driver probes the configured `base_url` in the half's `LOCAL/user-test.json`. When nothing answers, it sends the plan orchestrator one prompt to serve the page. The prompt carries the safe start and stop recipe: run `cd <worktree>` on its own line and then `python3 serve.py --port <port> > <log> 2>&1 & pid=$!`, or run `(cd <worktree> && exec python3 serve.py --port <port>) > <log> 2>&1 & pid=$!`. A `cd <worktree> && python3 serve.py --port <port> &` list runs in a subshell and `$!` is the subshell PID, so stopping it leaves `serve.py` running.

   After `kill "$pid"`, the prompt tells the plan to confirm that the port stops listening with `ss -ltn` or a failing `curl` before releasing the lock, and to report a listener it did not start, naming its port and PID from `ss -ltnp` when visible. On the next idle pass after that prompt, an address that answers starts the test, and an address that does not answer closes the plan's user test with a failure naming the address.
3. Run the test.

   The driver sends the plan orchestrator the message that the user test started, runs `/user-test` in the orchestrator's session, and reads `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md` once the run ends. A `/user-test` start that the plugin refuses closes the plan's user test with a failure naming the plugin's message, and the driver sends no second command. The driver starts no shadow session.
4. Close the test once, whatever the outcome.

   The close path rewrites the plan's `UT` row to `done` in `full-plan.md`, records the closed stage and sends one message:

   | Outcome | Message |
   |---|---|
   | A report with problems | The report path and every problem for one remediation phase, with the instruction to treat every problem as real and non-interactive |
   | A report with no problems | The report path, with the instruction to continue with the next step |
   | A failure | Its reason, with the instruction to continue without the test |

   A report whose every story report carries the base URL and an unreachable marker is an environment failure and closes the test as a failure. The driver never retries, never resends `/user-test` and never starts a shadow session. It clears its recorded `writing` or `merge` stage when the plan's `UT` row is not due, so the plan is answered normally. A closed stage with a due `UT` row starts a fresh writing stage.

The writer and the merger run on the toy model.

A paused user test receives `/user-test continue` in the plan session 120 seconds after the pause starts, and again 120 seconds after each further wait while the run is paused. A run that is paused for 90 minutes closes the plan's user test with the paused duration as its failure reason. A pause that clears inside a wait sends nothing and resets the pause state.

### Replies and stalls

The command replies to three kinds of idle session:

- a plan orchestrator with open phases or cleanup rows
- a release whose plan is not archived
- a hotfix without its completion line

A session is idle for the command only when it and every session below it have stopped, so a background subagent's result wakes its parent before the next reply.

Two kinds of session are not answered like the rest:

- A plan the coordinator holds before an overlapping phase is left alone. The coordinator or the partner orchestrator resumes it with the settlement. The leading plan of a channel the coordinator opened is the exception, because it settles the overlap and may ask the user a product question.
- A paused user test follows the pause rule of [the user tests in a run](#user-tests-in-a-run).

Each session counts its replies, up to `auto_replies` in `toy/toy.json`. A turn that ends with an error from the model provider spends no reply and is retried after 120 seconds. Errors from the model provider that continue for 90 minutes stop the run.

When a session in either half reaches the limit, the whole run stops. The command then:

1. Starts no new work and interrupts every running session in both halves.
2. Ends the clock at the stall.
3. Writes both summaries with the stalled half, its session, its reason and its last message.
4. Records the run as stalled.

### Recording

After both halves finish, or one stalls, the command exports every session of each half once, subagents included, writes the summaries, archives the exports and run data under `toy/raw/`, and records the run. The run and baseline recordings of `toy/run.py` share one record lock over the archive index update and the seed write across runs that record at the same time. Nothing is pushed.

The recording differs by outcome:

- A completed run is recorded as `<prefix>-<model>-<n>/serial/*` and `<prefix>-<model>-<n>/parallel/*` in its project seed, and the folder is deleted.
- A stalled run is recorded on its run branches and does not update the seed's integration branch. Its stall record names the stalled half, its session and its reason.

For a browser project, at the end of a complete or stalled run and before the folder is deleted, the command stops any `serve.py` listener started from the run's worktrees, checks the run's ports are free and reports any listener or port it cannot clear.

Each half gets two files:

- `run-summary.md` holds the wall clock, the uncached read, cached read, uncached write and cached write tokens, the cost, the session count and a per-session table with each session's role. The table includes any user-test writer, testers, merger and remediation sessions a plan with a `UT` row adds.
- `run-data.json` holds the run's `started` and `ended` times, its `toy` id, its `condition` (`serial`, `parallel` or `baseline`), its `model` as `provider/model#variant`, and its `completion` record. The completion reads complete for a finished run, and a stalled run records the stalled half, session key and reason. Each session entry holds its `created` and `ended` times, tokens and cost. The file also holds the coordinator events the plans received (`HOLD ARMED`, `CHANNEL OPEN`, `RESOLVED` and `PAIR RESOLVED`) with their times and pairs. The report charts and the analysis datasets read it.

Each half's clock starts at the earliest session of either half and ends at its own hotfix. On a stall both halves use the stall end.

### What a completed run publishes

A completed toy run rebuilds the seed's integration branch from its published half in three steps:

1. Rename the published half's README to `README-RUN.md`.
2. Write the project's `public_readme` template as `README.md`.
3. Remove `transcripts/` from the published tree.

The integration branch carries no `transcripts/` directory, and each half keeps its transcripts on its own branches.

The runs table of `README.md` lists one row per recorded toy run and one row per standalone `<prefix>-baseline-<model>-<n>/main` ref. Standalone baseline rows come first when any exist.

A toy run row's code column links:

- its `<run>/baseline/main` branch, when that branch exists,
- each recorded half's `<run>/<half>/main` branch,
- the bare `<run>/main` branch, only when no half is recorded.

Its README column points at the published half's README when that half is recorded, and at the run's bare `main` otherwise.

Both projects publish from their parallel half. The raytracer uses the template `toy/public-readme.md`, and the physics playground uses `toy/public-readme-physics.md`.

### The physics playground site

The physics seed's repository root is the runnable static site: `index.html`, `style.css` and the modules under `js/`, which `serve.py` serves locally. The site uses relative asset paths, and the browser static measurements record an external `http` asset reference in any page, script or style file and an asset path starting with `/` in `index.html` as forbidden constructs.

The seed is published by pushing the integration branch to the project's public repository and enabling GitHub Pages on it. Nothing in the toy harness pushes.

## Resume, discard or salvage a run

### Resume a stopped run

```bash
python toy/run.py 4
```

The command reads each half's `.opencode/toy-drive.json`, drives whatever remains, writes any missing summary, records both halves the same way, and deletes the folder. Add `--project <id>` before the number to resume a toy run of another project.

### Discard a run

```bash
python toy/run.py discard 4
```

The command deletes both halves without recording them, so the next `new` reuses the number. `discard baseline` finds the one baseline folder in the selected project's runs folder. Before deleting a toy run folder or a baseline folder, the command stops any `serve.py` listener started from that folder and reports any listener or answering port it cannot clear. Add `--project <id>` before the verb for another project.

### Salvage a run that was not recorded

A run that stopped before recording has its sessions in the OpenCode session database. The salvage command archives those sessions under `toy/raw/` in the layout the analysis reads, with each half's export files, `run-data.json` and an entry in the sessions index for each session. A run whose toy run folder is gone gets its worktrees rebuilt from the database with the `--reconstruct` option.

```bash
python toy/salvage.py 4
python toy/salvage.py --project physics 4 --reconstruct
```

The command takes one optional leading `--project <id>`. It reads the seed, the runs folder and the model from the selected project in `toy/projects.json`, and the session database in read-only mode. It groups the sessions of the run by half and worktree from their directories under the toy run folder, `serial` and `parallel`, checks the `<prefix>-<model>-<n>` folder and the `run<n>` folder, and exports each session through the OpenCode command line. The command fails with a message naming the run when the database holds no session for the run or for a half. A salvaged run records completion status unknown, because nobody recorded its ending.

When a half's `project.git` folder exists on disk, the command writes the half's `run-summary.md` and `run-data.json` in the half, archives the run and records the half's seed branches. Git operations use the identity in the user Git configuration. A half without a `project.git` folder gets its sessions archived, without seed branches at the archive stage, and the command prints that outcome for the half.

The command leaves the toy run folder in place. Delete the toy run folder by hand after a salvage that records both halves from surviving worktrees.

With `--reconstruct`, the command continues from the archived exports. It derives the seed base trees at the run start, the `seed/workflow` commit for a half root and the `seed/<integration>` commit for a project worktree. It replays completed `write`, `edit` and `read` calls and shell move, copy and delete commands in timestamp order onto the base trees. It writes the replayed trees under `toy/raw/<run>/reconstructed/<half>/<worktree>/` and recovers exact bytes for snapshot indexed paths.

Exact bytes come from a content store with snapshot objects, seed base blobs, setup template files and recorded writes and reads, matched by git blob hash from the snapshot index. The snapshot repository for a worktree comes from the session project id and the session directory in the database.

A half root with no snapshot gets its plan archive moves, `LOCAL` setup slots from the other half and `TOOLS` symlink from the finishing stage. Both roots get a run summary and run data written from the exports.

The command prints a verification report per half with exact, replayed-only, missing and mismatched counts, and names each missing or mismatched path:

- A file counts exact when a snapshot index names it and its bytes carry the indexed hash.
- A file without snapshot coverage counts replayed-only and carries replayed contents. Shell commands beyond the replayed move, copy and delete forms do not change replayed contents.
- An indexed file with no matching bytes in the store stops the command with a message naming the run, the half and the path, after the trees and the report are written.

The command then records `<run>/<half>/<branch>` branches in the seed from the reconstructed trees, each project branch with the transcripts of its top-level sessions, and `<run>/<half>/workflow` from the tracked root paths. It leaves the seed's integration branch in place.

## Run the baseline

The baseline is one plain session in a checkout of the project with no workflow. Each project names a baseline template folder in `toy/projects.json`. The raytracer folder `toy/baseline/` holds `AGENTS.md` and `plans.md`, a single plan for the whole job: the three areas of the raytracer, their tests, and the documentation and README release at the end. The physics folder `toy/baseline-physics/` holds the same shape with a five-stage pre-made roadmap. Both `AGENTS.md` files carry the line "You may use subagents of your own model.", and a baseline session runs its own subagents on its own model.

```bash
python toy/run.py baseline
python toy/run.py --project physics baseline
```

The command refuses while the selected project's runs folder holds a baseline folder other than the one it resumes. A toy run folder in the same runs folder does not block a baseline.

Creation drives the baseline in these steps:

1. For a browser project, write the configured baseline port into the copied `AGENTS.md` serving rule.
2. Number the baseline per project and model, as `<prefix>-baseline-<model>-<n>` with the next free number.
3. Create or resume that folder from the seed's integration branch and add the two template files.
4. Send the prompt in the template folder `prompt.txt` to the session on the project model. The checkout loads none of this repository's plugins.
5. Reply `Continue until every plan is complete.` whenever the session goes idle without `ALL PLANS COMPLETE` as the last line, up to the same reply limit.

The command then:

1. Writes `run-summary.md` and `run-data.json`.
2. Archives the session exports under `toy/raw/sessions/baseline/` with an entry for each session in `toy/raw/sessions-index.json`.
3. Copies `run-data.json` to `toy/raw/<baseline>/baseline/run-data.json`.
4. Records the run under its numbered baseline name's `main` branch.
5. Refreshes the seed's published `README.md` on the seed's integration branch so its runs table lists the standalone baseline rows first, and removes `transcripts/` from the integration branch.

The baseline never becomes the code of the seed's integration branch, which is the code of the run the seed publishes. A baseline session that is already complete is finalized without a model turn. Recording or discarding the baseline checkout stops any `serve.py` listener started from that checkout and reports any listener or answering baseline port it cannot clear.

`python toy/run.py discard baseline` deletes a test checkout without recording it. The project baseline folder is the rerunnable input. To repeat a baseline by hand:

1. Copy the project baseline folder into a checkout of the project.
2. For a browser project, replace the `<baseline port>` token in the copied `AGENTS.md` with the project's baseline port.
3. Write the `opencode.json` that `run.py baseline` writes. It has an empty `plugins` list, the `plugin.use` and paid-tool `tool.use` deny policies, and its external-directory permissions.
4. Open OpenCode in the checkout and send the prompt text.

## Score the products

`toy/score.py` rates what each recorded run built, through the selected project's gate and rubric. Every verb takes one optional leading `--project <id>`. With no flag, the command scores the default project. [Product quality](/docs/experiments/product-quality.md) describes the raytracer and physics rubric results.

Scoring needs Python 3.11 or later and the Chromium headless shell that Playwright installs. The cargo gate also needs a Rust toolchain with `cargo`, `clippy` and `rustfmt` on the `PATH`. The browser gate also needs `node` on the `PATH`.

### The gate

A branch must pass its project's gate before it is judged.

- A cargo branch passes when the four Cargo checks pass and its default run exits with status 0, writes nothing to standard output, and writes a 400 by 200 file named `render.png` that carries the PNG signature.
- A browser branch passes when the tree serves on a free loopback port and `js/main.js` answers 200, the deterministic trace check prints `ok`, and both the desktop load at 960 by 540 and the phone load at 390 by 844 have no console errors with tick and body counters above 0.

The browser gate captures `desktop-load`, `desktop-settled`, `phone-load` and `phone-settled` screenshots at 2 s and 8 s virtual time at desktop and phone sizes. The `desktop-settled` screenshot captured at 8 s virtual time becomes the branch default image, called `render.png` in a judge export like the cargo render.

The browser static measurements record two things:

- A `forbidden` check for `Math.random` in any `.js` file under `js/`, an external `http` asset address in any page, script or style file, and an asset path starting with `/` in `index.html`.
- The `module_headers` count of `js/` modules whose first non-empty line starts with `//`.

### The scoring steps

The examples write their output to a `scores/` folder at the repository root, and Git ignores that folder. The score records behind the published reports are committed under `toy/scores/`. Add `--project physics` before `measure`, `export` or `total` to score the physics project through its browser gate and rubric.

1. Measure every recorded branch of the selected project in its seed, or name branches after the file to measure only those.

   ```bash
   python toy/score.py measure --out scores/measured.json
   ```

   The command checks each branch out in a temporary worktree, runs the project gate and probes, and lays out every SVG to find labels that leave their shape or the image, cross another shape's edge or overlap another label. A browser branch serves through `serve.py` on a free loopback port for the page loads, and the server stops when the measurement ends.

   The command writes one JSON entry per branch. Each entry stamps its `toy` id and `gate_kind` beside the gate, static and probe results. The command keeps each default image under `toy-score-renders/` in the configured scratch directory. A browser branch keeps each of the four fixed screenshots in the same folder, named for the branch and the shot.

2. Export the run branches that passed the gate for the judge alongside the anchor tree.

   ```bash
   python toy/score.py export scores/trees --measured scores/measured.json --anchor <anchor-branch> <run-branch>
   ```

   The command writes one anchor tree and one run tree for each named branch and does not check gate passage, so name only branches that passed the gate. With no branch named, it exports every recorded branch except the anchor. The folder holds one `pair-<k>` folder per run branch, starting at `pair-1`. Each `pair-<k>` folder holds the anchor tree at `A/` and the run tree at `B/`.

   Each tree holds:

   - One branch copy without `transcripts/`, `AGENTS.md`, `plans.md`, `run-summary.md` and `run-data.json`.
   - The seed's `docs/requirements.md` as the specification, in place of the tree's own copy. The export takes it from the commit of the seed integration branch that the run branch started from, or from the integration branch tip when the branch shares no history with it. A branch that started before an edit of the seed requirements is therefore judged against the requirements it was built to.
   - The tree's own edit of that file, measured against the same base, as `requirements.diff`.
   - The default render as `render.png` and every SVG rendered to a PNG under `rendered/`.
   - For a browser branch, the four fixed screenshots under `screens/` beside `render.png`, named `desktop-load.png`, `desktop-settled.png`, `phone-load.png` and `phone-settled.png`.

   The key file is written beside the folder, where a judge reading the folder does not see it. It is named `<folder>-key.json` after the folder name, as `trees-key.json` for the folder `scores/trees`. The key holds the anchor branch under `anchor` and each run branch under `pairs`, as in `{"anchor": "<anchor-branch>", "pairs": {"pair-1": "<run-branch>"}}`.

3. Judge each run branch, with its anchor tree, in three independent paired passes with the `product-judge` subagent.

   The brief for each pass names the Anchor tree, the Run tree, the Prompt file, the Output file, the Helper out-dir anchor, the Helper out-dir run and the Stamp. The Output file path lies under `/tmp/opencode/judge-verdicts*/*`, the only path the `verdicts` capability allows. The prompt file is `toy/judge-prompt-raytracer-v3.md` for the raytracer at rubric version 3 and `toy/judge-prompt-physics-v4.md` for the physics playground at rubric version 4.

   Judge passes run as the stamped `product-judge` agent of the workspace that runs the scoring, on the model named by the `agents.product-judge` entry in that workspace's `AGENT-INSTRUCTIONS/LOCAL/models.json`, or by the `agents.default` entry when the role has no named entry. The judge model is configured apart from the project `model` in `toy/projects.json`, so the judge model and the run model can differ.

   Tree A is the anchor tree and tree B is the run tree. The prompt scores every numbered item against the seed specification in the exported `docs/requirements.md` in each tree, and `specification_kept` scores 2 when a `requirements.diff` edit keeps every requirement meaning and 0 when any meaning changes.

   The prompts carry no rubric weight, part total or pass threshold. They name the requirement, behavior and topic key ranges. Their requirements section lists the verdict keys with the 0, 1 and 2 scale, and only the live measures carry a short definition in the prompt. The prompts carry the definitions of the other rubric judged items, and their evidence keys cover the judged rubric items and add `wording_tests`. Each tree verdict records an `evidence` entry for every judged item it scores, naming a live observation from the helper output for that tree, a screenshot, a HUD value or a command result. A source read corroborates a live observation and stands alone for no scored item.

   Each pass runs the live helper its prompt names once for each tree, with the out-dir the brief names for that tree:

   ```bash
   python3 toy/judge_live.py physics <tree> <out-dir>
   python3 toy/judge_live.py raytracer <tree> <out-dir>
   ```

   The first command is for the physics playground and the second for the raytracer. Each helper run is the only command of its shell call. The helper serves or builds the tree it runs for, saves its images under that tree's output directory, and prints one JSON object with the command results and the page or render evidence. The physics helper serves the tree, runs `node check.mjs` and runs the page driver `toy/judge-live.mjs` against the served page. The page driver saves the four fixed screenshots and drives each `--click` group, which clicks a matching control or selects a matching option in a select control.

   Score one part for both trees, write the whole output file with the parts finished so far, and repeat in the order requirements, code, tests, docs (facts, topics and visuals) and hygiene. Every write rewrites the whole file. A final file missing any required judged section (requirements, code, tests, facts, topics, visuals) for either tree is refused by the scorer. The hygiene object is required only when the tree carries `requirements.diff`. Each pass writes one object with an `anchor` verdict and a `run` verdict, plus the stamp under `_judge`. Map each `pair-<k>` folder through the key and save the passes as JSON keyed by run branch, with each value holding three objects with `anchor` and `run` verdicts and no `_judge` key.

4. Print the score table.

   ```bash
   python toy/score.py total scores/measured.json scores/judged.json <anchor-branch>
   ```

   A branch that failed the gate shows `gate failed`. A branch without judged scores shows `not judged`. Gate-failed and unjudged branches get a row without score values and skip the evidence and hygiene checks of their own row, while paired passes, paired deltas and the toy stamp are checked for every measured branch.

The command stops with an error in these cases:

- A scored branch edited `docs/requirements.md` and its judged scores carry no `hygiene.specification_kept`.
- A pass verdict lacks evidence for a judged item. The error names the branch and item. The evidence check applies to a pass in a pass list or a paired pass. A single plain verdict object without an `evidence` key is valid, and a plain verdict object with an `evidence` key needs a citation for every judged item.
- The anchor branch has no score. The error names the anchor.
- A paired pass list lacks three passes, a pass lacks an `anchor` verdict, a `run` verdict or a section, or a paired file has no anchor. The error names the branch, the tree role, the part or the anchor.

### Anchor and deltas

One anchor serves one model and one toy, and the anchor is frozen for the program once chosen. The scoring round names the anchor branch. The anchor tree is scored inside every paired pass and takes no single pass. The anchor row comes from the merged anchor verdicts pooled across the paired values and the anchor measured entry. A paired judged file holds one paired pass list per run branch.

With no anchor argument, `total` resolves the default anchor itself. The default is the lowest-numbered baseline branch of the selected project and model whose recorded run data carries no incomplete completion.

- A baseline with no completion field counts as complete, so a historical baseline qualifies.
- A baseline whose completion records a stall is passed over for the next completed baseline.

Give the anchor argument explicitly to choose another branch. The explicit argument always wins over the default, and it is the way to pass over a stalled first baseline when no higher-numbered completed baseline exists.

The anchor argument prints, after the main table, the total and per-part delta of each scored branch against the anchor. The anchor row carries zero deltas, and deltas carry no rescaling. Raw part scores stay in the measured and judged records.

- For a paired row, each part delta is the median of the three in-session part differences and the total delta is the sum of the part deltas.
- For a plain row, each part delta is the plain point difference against the anchor row and the total delta is the plain total difference.

### Rubric weights

The raytracer version 3 rubric and the physics version 4 rubric score requirements, code, tests, docs and hygiene at weights 40, 20, 15, 15 and 10, for a total of 100. Within those parts:

- Requirements and the live measure items score 0, 1 or 2.
- The two measured code items `forbidden` and `module_headers` score 0 to 2 each, the three judged code items `single_paths`, `fail_loudly` and `modules` score 0 to 4 each, and the code denominator is 16.
- Each of the 10 test behaviors scores 2 when a check asserts the behavior and the live check (`cargo test` or `node check.mjs`) passes, 1 when the check is weak, and 0 when no check covers it or the live check fails, over a tests denominator of 20. The `wording_tests` count subtracts from the test sum, with the sum floored at zero.
- Docs weights are facts 5, topics 2, assets 4 and visuals 4, and the hygiene denominator is 6.

The live numeric measures are judged items inside requirements: `settle_penetration`, `replay_identity` and `step_time_stress` for the physics playground, and `image_difference` for the raytracer.

The raytracer versions 1 and 2 and the physics versions 2 and 3 keep the parts and scores their files name. The total sums the counted parts in every rubric.

| Rubric | Weights of the five parts |
|---|---|
| Raytracer version 3, physics version 4 | 40, 20, 15, 15 and 10 |
| Raytracer version 2, physics version 3 | 50, 15, 10, 15 and 10 |
| Raytracer version 1, physics version 2 | 40, 20, 10, 20 and 10 |

## Build the report charts and images

`toy/report.py` draws the charts the [development logs](/docs/experiments/README.md) show from the selected project's seed `run-data.json` files and the measured and judged score files of the previous section. Every verb takes one optional leading `--project <id>`. The points-lost chart reads its maximums from the selected project rubric weights. It composes the product images from the judge export and its key file.

1. Build the charts.

   ```bash
   python toy/report.py charts docs/assets/charts scores/measured.json scores/judged.json <anchor-branch>
   ```

   The command reads each recorded run's `run-data.json` from the selected project seed, and the product scores from the measured and judged files named as arguments. It writes each chart's data as JSON into the directory and draws its SVG beside it. The charts are:

   | Chart | Holds |
   |---|---|
   | `run-costs` | The cost of every recorded run and half |
   | `cost-and-quality` | Each scored product's cost against its quality score |
   | `points-lost` | The points each scored product lost by rubric part |
   | `<run>-timeline` | The two halves of one toy run over time, with each plan's work, holds and release, and the hotfix |
   | `<run>-cost-by-owner` | That toy run's cost by the top-level session each session works under |

   The optional anchor branch argument passes the anchor branch to `score.scores`. When no anchor is given, the command resolves the default anchor the way `total` does. The anchor branch scored row then appears in `cost-and-quality` and `points-lost`, mirroring `total`.

   The `<run>` prefix in the timeline and cost-by-owner names is the run name of the highest-numbered toy run that records both halves, returned by `latest_pair` in `toy/report.py`. A name such as `rt-deepseek-v4.1-flash-009-timeline` follows that form. The command writes the two files for that toy run and leaves files for other toy runs in place, so only the files with that prefix match the seed's data.

   The row and point labels of `run-costs`, `cost-and-quality` and `points-lost` are the run names from the seed runs. A half label adds the half name after the run name, as in `<run> serial`.

   `toy/report.py` derives each axis range from the plotted data. `axis_max` returns the smallest multiple of the step at or above the value, and at least one step. `axis_min` returns the largest multiple of the step at or below the value, and one step below the value when the value is on a multiple. Each axis takes its value and step from the data:

   | Axis | Value | Step |
   |---|---|---|
   | Cost of `run-costs` and of `cost-and-quality` | The highest recorded run cost, through `axis_max` | $0.50 |
   | Cost-by-owner | The larger half total of that toy run | $0.50 |
   | `points-lost` | The largest total lost by one scored product | 2 points |
   | Timeline | The largest span end in both halves | 30 minutes |

   The quality axis of `cost-and-quality` ends at 100 and steps by 2 points. Its minimum is `axis_min` of the lowest plotted quality score, so the axis starts below the lowest score.

   `toy/chart.py` sizes the label column of bar and timeline charts from the longest label, with `label_column`. Bar charts use row labels at font size 14. The timeline chart uses group labels at font size 16 and lane labels at font size 14. The left plot edge is 24 units plus the widest label width plus 16 units.

2. Compose the product images from the judge's export.

   ```bash
   python toy/report.py images docs/assets/products scores/trees
   ```

   The command reads the export folder passed as an argument and the key file beside it, named `<folder>-key.json` after the export folder name, as `trees-key.json` for `scores/trees`. The anchor branch maps to the first `pair-<k>` folder's `A` tree, and each run branch maps to its `pair-<k>` folder's `B` tree. It writes three images:

   - `product-renders.png` holds the default render of the anchor product and each run product that the seed runs name in seed order, at 280 pixels wide.
   - `logos.png` shows the anchor product's logo beside the logo of the published half product of the toy run the timeline charts name.
   - `diagrams.png` shows the anchor product's diagram above the diagram of that published half product.

`toy/chart.py` draws one chart from a hand-written data file the same way.

```bash
python toy/chart.py docs/assets/charts/run-costs.json
```

## Analyze a recorded run

The analysis loads the archived runs under `toy/raw/` for every configured toy, applies the completion boundary and writes one dataset per run with a run index under `toy/raw/analysis/`. A toy run dataset holds its serial and parallel halves. A baseline dataset holds one baseline half under the same coverage derivation. Each dataset names its `toy` id and its model leaf at the top level, and the index entry repeats both fields.

A run folder holding an `invalidated.json` marker is excluded by `archived_runs`, so build writes no dataset for the run. The build rebuilds the index from the dataset files present, so delete any dataset file that already exists for an invalidated run before running the build.

The `build` command takes `--scores <file>` and `--judged <file>` together, or neither, and an optional `--anchor <branch>` that requires both. It rebuilds every archived dataset with that score pair, and `--run <id>` builds one dataset. Without score files, each rebuilt dataset's quality records the absence. The index is rebuilt from the dataset files present after the build. Measured entries group by their stamped toy and score under that toy rubric, and an entry with no toy stamp belongs to the default project.

The anchor adds a plain point delta to each scored branch in the quality details beside toy, condition, model and total. A paired entry records `delta_total` and `delta_parts`, and the anchor branch entry in a paired build records `delta_total` 0.0 and zero `delta_parts`. A paired entry's `delta_total` is the rounded sum of the unrounded median part deltas, so the five rounded `delta_parts` can differ from the rounded `delta_total` by up to 0.3.

The validate command checks the schema, sessions and parent resolution, token and cost totals, the export boundary, normalized time, quality, index agreement and missing archive datasets, and prints `ok` when each check passes. [Methodology](/docs/experiments/methodology.md) defines the boundary, the time parts, normalized time as the replay definition, the pause rule, the cost basis, the quality source and the limits.

```bash
python toy/analysis/build.py build --scores scores/measured.json --judged scores/judged.json --anchor <anchor-branch> --run <run-id>
python toy/analysis/build.py validate
python toy/analysis/test_analysis.py
```
