# Setup

This page installs the workflow on a machine, sets up a workspace, sets up the workflow's own workspace, and creates and records a test run of the toy project.

## Prerequisites

- Git with submodule support.
- Node.js 22 or later.
- Python 3 with its standard library.
- OpenCode 2.4.1 or later, able to start its background service.

## Set up the machine

1. Clone the repository with its submodules.

   ```bash
   git clone --recurse-submodules https://github.com/aaronpiipponen/my-workflow.git my-workflow
   cd my-workflow
   ```

   The clone holds `plugins/opencode-keepalive/` and `plugins/shadow-orchestrator/` checked out at their pinned commits.

2. Run the machine setup.

   ```bash
   python setup/setup-machine.py
   ```

   The script copies the example configuration of each plugin that ships one to its `config.json` where that file is missing, creates `plugins/workflow/bindings.json` from its example, and adds the seven local plugin entries to `~/.config/opencode/opencode.json` after backing the file up. The coordinator's `plugins/coordinator/config.json` holds the machine-wide locks, and the setup creates it from `config.example.json`. A resource added to its `resources`, with any guarded command in its `locked_commands`, is locked one session at a time across every registered workspace. It never rewrites an existing entry or a local configuration file, so it is safe to run again after `git pull`, and it stops without writing when the global configuration is not plain JSON. The output lists every created file and added entry.

   `python setup/setup-machine.py --check` reports what is missing and writes nothing.

   When a plugin change breaks OpenCode, `python setup/plugins.py off` turns off every global plugin that loads from this repository by adding a `plugin.use` deny policy for each, and `python setup/plugins.py on` removes exactly those policies again. The plugin entries stay as they are, and the file is backed up before each write. It stops with a message when the global configuration is missing or not plain JSON. `setup-machine.py --plugins off|on` runs the same switch.

3. Install the browser plugin's dependency and its Chromium build.

   ```bash
   cd plugins/browser
   npm install
   npx playwright install chromium
   ```

   The plugin loads without the dependency and reports its absence on the first browser call. The Chromium build is the Playwright revision, so no system package, sudo grant or container is needed. `python setup/setup-machine.py --check` reports a missing Playwright install and prints the install command.

4. Restart the service once so it loads the plugin list.

   ```bash
   opencode service restart
   ```

   `opencode api get /api/plugin` lists the loaded plugins, and a plugin that failed to load logs its error in the service log.

| Plugin | Configuration |
|---|---|
| Workflow | `plugins/workflow/bindings.json`: the governed workspaces and any extension of the default map |
| Keepalive | `plugins/opencode-keepalive/config.json`: the models to warm, the interval and the prompt limit |
| Shadow orchestrator | `plugins/shadow-orchestrator/config.json` |
| Coordinator | `plugins/coordinator/config.json`: the machine-wide lock resources, their guarded shell commands and the two reminder intervals. Its model comes from the `sessions` table of `AGENT-INSTRUCTIONS/LOCAL/models.json`. |
| Foreground subagent, config reload | None |
| Browser | None. Its Playwright package and Chromium build live in `plugins/browser`. |

The configuration files are machine state and are ignored by Git. `git submodule update --remote --merge` moves the two submodules to their origin's tip.

## Set up a workspace

1. Create the workspace root with a bare clone of the project and a worktree on its integration branch.

   ```bash
   mkdir -p /srv/example
   cd /srv/example
   git clone --bare https://example.org/project.git project.git
   git -C project.git worktree add ../main main
   ```

   The setup finds every worktree through `project.git`, so the integration branch must be a worktree of it, not a separate clone.

2. Run the workspace setup on the root.

   ```bash
   python /path/to/my-workflow/setup/setup-workspace.py /srv/example
   ```

   The script links the shared instruction tree into the root, copies `AGENTS.template.md` to the root's `AGENTS.md` where that file is missing and replaces a link into the workflow repository with the copy, creates every `LOCAL/` slot from `setup/local.example/` and the root's `.opencode/opencode.json` where they are missing, makes the root its own Git repository, links `AGENTS.md` and `AGENT-INSTRUCTIONS` into every worktree, registers the workspace with the workflow plugin and stamps the agents into `.opencode/agents/`. It prints one line per path with its action.

3. Fill the workspace's `LOCAL/` slots. `workspace.json` names the integration branch, the documentation root and its private part, how many changed session rounds go into one commit of the root, the protected worktrees (whose files no writing role may edit, such as a deployed site checkout), the workspace's lockable resources, the shell commands each lock guards and the long and short reminder intervals for a held lock, and the shadow implementer's approval words, scratch directory and gated shell commands. `user-test.json` names the address under test, the tested maximum of story pairs in flight, the memory floor a tester waits for, how long a page-changing browser action waits for the settled page, and the shared resources every run locks beside `fleet`. A name `user-test.json` locks belongs in `workspace.json` `resources` or in the coordinator's machine-wide config, and `fleet` is a workspace resource. The other slots name the project's sources, gates, documentation set and publication boundary. Each slot's template describes what it holds. Empty a slot the workspace does not use instead of deleting it: the setup recreates a missing slot, while an empty one injects nothing and passes `--check`.

4. Assign a model to every role in `AGENT-INSTRUCTIONS/LOCAL/models.json`, from a provider configured in OpenCode, then stamp the agents again from the workspace root so the roles take it. Its `sessions` table names the model of each session the tooling opens: the `/plan` and `/release` orchestrators it starts in a new session, the `shadow-implementer` working session `/shadow-plan` opens, and the coordinator. Its `agents` table names every stamped subagent, and its `user-tester` and `user-story-writer` entries set the detached tester sessions and the merge writer. A role that has no model in the table it belongs to fails with the missing entry.

   ```bash
   python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py
   ```

5. Open OpenCode in the workspace root and create the first plan with `/plan-new`. The command asks for a name, creates the plan's branch, worktree and starting plan files, and links `AGENTS.md` and `AGENT-INSTRUCTIONS` into the new worktree.

6. Start the plan with `/plan <name>`, and link it with `/coordinator-link` in its chat once its first phase is detailed.

Run the workspace setup again after adding a worktree by hand or updating the workflow. Links and slots already present are left alone. `--check` writes nothing and fails on a link a regular file replaced, a link whose source is gone, a missing required slot, an unregistered workspace, a slot identical to its template, a section of a `LOCAL/` slot that no role receives, a relative link in a slot that resolves to nothing, and generated agents older than their sources.

## Working on the workflow itself

The workflow repository can be its own workspace, the workflow workspace. The directory holds the bare project repository, the live checkout as `main/`, one worktree per plan of the workflow repository, and the workspace root's mount and bootstrap.

```text
<root>/
  project.git/         bare project repository
  main/                the live checkout, on main
  <plan>/              one worktree per plan
  AGENT-INSTRUCTIONS/  links into main/instructions/, plus LOCAL/ and PLANS/
  AGENTS.md            the workspace's own copy of AGENTS.template.md
  .opencode/           OpenCode config, stamped agents and coordinator state
```

1. Create the root with a bare clone and the live checkout.

   ```bash
   mkdir -p /srv/workflow
   cd /srv/workflow
   git clone --bare https://github.com/aaronpiipponen/my-workflow.git project.git
   git -C project.git worktree add ../main main
   ```

   A bare clone has no working tree, so its submodules are initialized in the checkout.

2. Initialize the submodules in the live checkout.

   ```bash
   git -C /srv/workflow/main submodule update --init
   ```

3. Run the machine setup from the live checkout.

   ```bash
   python /srv/workflow/main/setup/setup-machine.py
   ```

   The global plugin entries name `<root>/main/plugins/`, so OpenCode loads the plugins from the live checkout.

4. Run the workspace setup on the root.

   ```bash
   python /srv/workflow/main/setup/setup-workspace.py /srv/workflow
   ```

   The live checkout receives the same `AGENTS.md` and `AGENT-INSTRUCTIONS` links as every other worktree. The root's slots and stamped agents are created as [Set up a workspace](#set-up-a-workspace) describes, and [Workspace and sessions](/docs/technical/workspace.md) describes the layout and the roles.

A small fix is made in place on `main`, in `main/`, from any workspace and in any workflow file. A bigger change is a plan in the workflow workspace, worked in its own worktree like any plan. Every session and every plugin load runs the code in `main/`, so the live checkout holds working code at every save. Edits to workflow material wait until the session has loaded the `my-workflow` skill, whose rules are in `AGENT-INSTRUCTIONS/BUILDING/MY-WORKFLOW.md`.

## Run a toy test

The toy project is a small Rust raytracer in a separate seed repository. One run plays the workflow on it in two halves, the serial half and the parallel half, and the baseline plays a plain session without the workflow. [Toy runs](/docs/experiments/toy-runs.md) describes the runs and their results.

1. Copy the settings and fill every value.

   ```bash
   cp toy/toy.example.json toy/toy.json
   ```

   `toy/toy.json` names the seed repository, the runs directory, the public repository address used in the seed's run links, the plugin directories a run must deny when the global configuration loads the workflow from another checkout (an empty list when it loads this one), the project branches, the scratch directory a run may use, the model every driven session starts on as `provider/model#variant`, and how many automatic replies one session may receive before the run stops as stalled. A missing or mistyped key stops the command with a message naming it. Git ignores the file.

   `toy/costs.json` holds four rates that calculate every summary's cost, in dollars per million tokens: uncached read (input cache miss) 0.15, cached read (input cache hit) 0.003, uncached write (output, reasoning included) 0.60 and cached write 0.60. DeepSeek prices both writes at the output price. These are DeepSeek V4.1 Flash's off-peak rates. Peak is twice them. The summary always uses this file. The provider's own cost field is ignored.

2. Create, drive and record the next run.

   ```bash
   python toy/run.py new
   ```

   The command creates one `run<n>` folder with two complete workspaces, `serial` and `parallel`. Each half has its own workspace root cloned from the seed's `seed/workflow`, a bare project repository with one worktree per project branch, and a configuration that denies file access outside the half and loads this repository's plugins unless the global configuration already loads them.

   Before starting any session, the command clears the service's cached copy of each half's locations and waits until the `plan` and `release` commands are registered. A run path reused after a discard then boots with the workspace registered instead of starting sessions that cannot run the workflow commands.

   The command then drives both halves in two threads so their sessions start in the same minute. The serial half runs one plan at a time with no coordinator: plan-a, its release, plan-b, its release, plan-c, its release. The parallel half starts one `/plan` session per plan, links each to the coordinator, and runs the releases one at a time in the order plan-c, plan-b, plan-a. After its releases each half starts its documentation hotfix, answers it with the same approval line and waits for its `HOTFIX COMPLETE` line.

   The command exports every session of each half once, subagents included, and writes two files beside the half's plans:

   - `run-summary.md` holds the wall clock, the uncached read, cached read, uncached write and cached write tokens, the cost, the session count and a per-session table with each session's role.
   - `run-data.json` holds the run's start and end, one entry per session (its id, parent, role, title, start, end, tokens and cost) and the coordinator events the plans received (`HOLD ARMED`, `CHANNEL OPEN`, `RESOLVED` and `PAIR RESOLVED`) with their times and pairs. The report charts read it.

   Each half's clock starts at the earliest session of either half and ends at its own hotfix. On a stall both halves use the stall end. A completed run is recorded in the seed as `run<n>/serial/*` and `run<n>/parallel/*`, its runs table gets one row for the run linking both halves, its `main` is rebuilt from the parallel half, and the folder is deleted. A stalled run is recorded on its run branches and leaves the seed's `main` unchanged, and its stall record names the stalled half, its session and its reason. Nothing is pushed.

   The service calls live in `toy/service.py`, the settings in `toy/settings.py`, the driving in `toy/drive.py` and the recording in `toy/record.py`, all internal helpers. A person runs only `toy/run.py`.

3. Resume a stopped run.

   ```bash
   python toy/run.py 4
   ```

   The command reads each half's `.opencode/toy-drive.json`, drives whatever remains, writes any missing summary, records both halves the same way, and deletes the folder.

4. Read a stalled run. The command replies to an idle plan orchestrator with open phases, to an idle release whose plan is not archived yet, and to an idle hotfix without its completion line. A session is idle for the command only when it and every session below it have stopped, so a background subagent's result wakes its parent before the next reply. A plan the coordinator holds before an overlapping phase is left alone. The coordinator or the partner orchestrator resumes it with the settlement. Each session counts those replies, up to `auto_replies` in `toy/toy.json`. When a session in either half reaches the limit, the whole run stops: the command starts no new work, interrupts every running session in both halves, ends the clock at the stall, writes both summaries with the stalled half, its session, its reason and its last message, and records the run as stalled.

5. Discard a test run.

   ```bash
   python toy/run.py discard 4
   ```

   The command deletes both halves without recording them.

### The serial and parallel halves

One run compares the two workflow shapes. The serial half has no coordinator and runs the plans in the order plan-a, plan-b, plan-c, each followed by its own release. The parallel half has the coordinator and runs all three plans together, then the releases in the order plan-c, plan-b, plan-a. Both halves end with the documentation hotfix, so one run records both shapes through the same end.

### Run the baseline

The baseline is one plain session in a checkout of the project with no workflow. It reads `toy/baseline/AGENTS.md` and `toy/baseline/plans.md`, a single plan for the whole job: the three areas of the raytracer, their tests, and the documentation and README release at the end.

```bash
python toy/run.py baseline
```

The command creates or resumes `<runs>/baseline` from the seed's `seed/main` branch, adds the two files, and sends the prompt in `toy/baseline/prompt.txt` to the session on the model in `toy/toy.json`. It replies `Continue until every plan is complete.` whenever the session goes idle without `ALL PLANS COMPLETE` as the last line, up to the same reply limit. The checkout loads none of this repository's plugins. The command writes `run-summary.md` and `run-data.json`, records the run as `baseline/main`, and adds its row first in the seed's runs table by refreshing only the published `README.md` on the seed's `main`. A new baseline replaces the recorded `baseline/main`. The baseline never becomes the seed's `main` code, which stays the code of the run the seed publishes. A baseline session that is already complete is finalized without a model turn.

`python toy/run.py discard baseline` deletes a test checkout without recording it. The template in `toy/baseline/` is the rerunnable input. To repeat the baseline by hand, copy `toy/baseline/` into a checkout of the project, open OpenCode there and send the prompt text.

### Score the products

`toy/score.py` rates what each recorded run built. [Product quality](/docs/experiments/product-quality.md) describes the rubric. Scoring needs Python 3.11 or later, a Rust toolchain with `cargo`, `clippy` and `rustfmt` on the `PATH`, and the Chromium headless shell that `AGENT-INSTRUCTIONS/TOOLS/render-svg` uses.

1. Measure every recorded `main` in the seed, or name branches after the file to measure only those. The examples write into a `scores/` folder outside the repository.

   ```bash
   python toy/score.py measure --out scores/measured.json
   ```

   The command checks each branch out in a temporary worktree, runs the four Cargo checks and the default render, probes the built program, and lays out every SVG to find labels that leave their box. It writes one JSON entry per branch, and it keeps each default render under `toy-score-renders/` in the scratch directory named in `toy/toy.json`.

2. Export the products that passed the gate for the judge.

   ```bash
   python toy/score.py export scores/trees --measured scores/measured.json baseline/main run001/serial/main run001/parallel/main
   ```

   The folder holds one copy per branch under a shuffled label, `T1` to `T<n>`, without `transcripts/`, `AGENTS.md`, `plans.md`, `run-summary.md` and `run-data.json`. Each copy holds the default render as `render.png`, every SVG rendered to a PNG under `rendered/`, and any edit of `docs/requirements.md` as `requirements.diff`. The label key is written beside the folder as `trees-key.json`, where a judge reading the folder does not see it.

3. Have one read-only agent session judge the exported copies by the rubric's judged items, and save its scores as JSON keyed by branch, after mapping each label back through the key.

4. Print the score table.

   ```bash
   python toy/score.py total scores/measured.json scores/judged.json
   ```

   A branch that failed the gate shows `gate failed`. A branch without judged scores shows `not judged`. The command stops with an error when a branch edited `docs/requirements.md` and its judged scores carry no `hygiene.specification_kept`.

### Build the report charts and images

`toy/report.py` draws the charts and the product images the [toy run reports](/docs/experiments/toy-runs.md) show, from the run data the seed records and the scores of the previous section.

1. Build the charts.

   ```bash
   python toy/report.py charts docs/assets/charts scores/measured.json scores/judged.json
   ```

   The command writes each chart's data as JSON into `docs/assets/charts/` and draws its SVG beside it: the cost of every run, each product's cost against its score, the points each product lost by rubric part, the latest recorded pair's timeline, and one run's cost by the top-level session each session works under.

2. Compose the product images from the judge's export.

   ```bash
   python toy/report.py images docs/assets/products scores/trees
   ```

   The command writes `product-renders.png` with every product's default render, `logos.png` with the baseline's logo beside run003's, and `diagrams.png` with the baseline's render pipeline diagram above run003's.

`toy/chart.py` draws one chart from a hand-written data file the same way.

```bash
python toy/chart.py docs/assets/charts/run-costs.json
```
