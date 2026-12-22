<p align="center">
  <img src="/docs/assets/brand/logo.png" alt="my-workflow" width="480">
</p>

<p align="center">
  An OpenCode workflow in which long-lived plan orchestrators build a project phase by phase, several
  plans in parallel, with a coordinator that settles their overlaps before they become merge
  conflicts.
</p>

<p align="center">
  Built with it: <a href="https://github.com/aaronpiipponen/course-explorer">course-explorer</a> and <a href="https://github.com/aaronpiipponen/toy-raytracer">toy-raytracer</a>.
</p>

<p align="center">
  <a href="https://github.com/aaronpiipponen/my-workflow/actions/workflows/ci.yml"><img alt="Continuous integration" src="https://github.com/aaronpiipponen/my-workflow/actions/workflows/ci.yml/badge.svg"></a>
  <a href="/LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="/plugins/workflow/package.json"><img alt="Version 0.3.1" src="https://img.shields.io/badge/version-0.3.1-blue.svg"></a>
</p>

---

**Contents**

- [Why it exists](#why-it-exists)
- [What exists in the project](#what-exists-in-the-project)
- [Features](#features)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [Data and limits](#data-and-limits)
- [Run your own copy](#run-your-own-copy)
- [License](#license)

## Why it exists

An agent left alone on a large change drifts: it forgets the plan, decides product questions it should ask about, and builds what nobody reviewed. This workflow splits the work into roles. A plan orchestrator owns one plan and works with the user on every product decision, while short-lived subagents detail, implement and review one phase at a time under rules injected into each role. An orchestrator can work for days between the user's inputs.

Because one orchestrator works for days between the user's inputs, running several plans side by side, each on its own branch, multiplies what gets built while the user's decisions stay the limit. That only pays off if their overlapping code does not end in merge conflicts and rework. The coordinator watches the parallel plans behind the scenes and, when two would collide, stops both at a fixed point and lets their orchestrators agree on one design first. The user keeps working with the orchestrators, not with the coordinator.

The rules themselves live in this one repository and reach every workspace through links and injection, so a fix to a shared rule reaches every workspace at once, while each workspace keeps its own `AGENTS.md` copy and its own values in `LOCAL/`. The toy runs behind these claims are recorded as [development logs](/docs/experiments/README.md), with [Workflow comparison](/docs/experiments/workflow-comparison.md) setting the baseline against a toy run's two halves.

## What exists in the project

- `instructions/` holds the shared rules, the plan templates, the subagent sources and the SVG renderer and documentation tools every workspace links as its `AGENT-INSTRUCTIONS/`.
- `commands/` holds the `/plan` and `/release` command entry points. Each orchestrator's procedure is injected from `instructions/`. The plugins also register commands directly: the workflow plugin's `/plan-new` and `/shadow-plan`, the coordinator's `/coordinator-link`, `/user-test` and `/tester-close`, and the shadow orchestrator's `/shadow-register`, `/shadow-wake`, `/shadow-register-manual` and `/shadow-wake-manual`.
- `plugins/` holds the runtime plugins: role context, coordination, foreground subagents, configuration reload, the browser fleet for user testers, and the keepalive and shadow orchestrator submodules.
- `skills/` holds the procedure skills, whose content is the shared rule text itself.
- `setup/` holds the machine and workspace setup scripts and the templates of each workspace's own slots.
- `toy/` holds the toy project harness: the project settings, the seed refresh check, creating, driving and recording toy runs, the scoring gate and rubric passes, the analysis datasets, the report chart and image builders, and the two seed README templates.
- `docs/` holds this workflow's documentation, diagrams, screenshot and logo.

## Features

### Orchestrators and their subagents

Each orchestrator is a long-lived chat session that owns decisions its subagents never make. A plan orchestrator, started with `/plan`, owns one plan's scope, phase sequence and handoff. A release orchestrator, started with `/release`, takes a finished plan through review, merge and closure. A shadow orchestrator, started with `/shadow-register`, sits above an interactive working session to hold its plan through a stream of small interface decisions. That working session is a shadow implementer: it receives its own rules, and its edits wait until the user's latest message holds an approval word. In autonomous mode, an orchestrator takes the routine decisions inside its plan's scope itself and records each one.

The orchestrators delegate to subagents, each receiving only its own rules: a phase detailer and implementer, read-only reviewers and scouts, and the writers that serve the release and the user test. The `coordinator` session and the `conflict-investigator` it starts watch the parallel plans and settle their overlaps.

![The orchestrator owns intent and the plan, and opens or audits a phase with the phase detailer, which details the phase document, audits the finished work, fixes small things itself and delegates to read-only scouts and the spec audit. The detailer hands the document to the implementer, which builds and verifies the phase, drives one reviewer pass and returns a receipt, while work that needs a whole page leaves the cycle for the release, whose orchestrator briefs the writers that serve the release and the user test. A shared hook gives every role its injected rule sections, the edit guard and on-demand skills.](/docs/assets/diagrams/workflow-phase-cycle.svg)

### Plans and phases

A plan is a folder: `full-plan.md` holds the scope and the phase status table with at most one phase `active`, only the active phase has an implementation-grade document, each finished one a frozen contract, and the orchestrator's handoff lets it resume where it stopped. `/plan-new` creates a plan's branch, worktree and starting files, and `/shadow-plan` creates a shadow plan for interactive work, with its one cleanup phase filled in and its working session open. Every phase keeps its id for life, and in a plan every implementer starts through `phase_subagent`, which records the phase on the child session and checks the coordinator's holds first.

### Parallel plans and the coordinator

Each plan has its own worktree and branch, so several orchestrators run side by side. `/coordinator-link` in an orchestrator's chat links it to the workspace's coordinator, which receives the plan once and then one feed message per orchestrator round: the orchestrator's last message, its children's shortened reports, the plan's changes, each phase's touched-files block and the phase documents that stopped being active. When two plans may change the same code, the coordinator has a `conflict-investigator` check the overlap instead of reading the details itself.

![The coordinator session shows PLAN CLOSED for plan-c, and its message that plan-a and plan-b are complete with nothing armed.](/docs/assets/screenshots/coordinator-feed.png)

### Holds and the channel

A real overlap becomes a hold pair: each plan stops before its overlapping phase, and the refused implementer start records that it arrived. Once both have stopped, the coordinator opens a channel between the two orchestrators. They agree on one shared design. The leader has a resolution phase written into each plan from it, then closes the channel, which releases both holds. Commits never move between plan branches.

### Shared resource locks

A workspace names its shared resources, such as a deployed instance or a worker machine, and the shell commands each lock guards. The coordinator's machine-wide config names locks every registered workspace respects, and `lock_request` takes a list of locks by taking the free ones and queuing for the held ones. A matching command is refused until the session or an ancestor holds every lock it matches. A held lock transfers to the first waiter on release, `lock_wait` blocks until the locks a session queued for are granted, and a request that would deadlock is refused.

While the holder is working, a reminder follows a lock after the store's long interval when nobody waits and after its short interval when another session waits. After the holder stops, reminders stop and only its lowest active ancestor is reminded, every short interval, and that ancestor alone may release the lock. Once a short interval has passed after the holder stops, the holder and, when it is another session, the root of its session tree are each woken once with a message naming the lock and, when any session waits, the number of sessions waiting for it. The wake is recorded on the lock and sent again only after the lock changes hands. A user-test lock sends no reminder. A lock whose holder session is deleted or archived is released to the first waiting session when a guarded command or lock tool reads the locks, and a user-test lock belongs to its run and is never released that way.

### User stories and user tests

A plan carries a user story suite when you ask for one: for each user-visible outcome, an A story with the starting context and goal and a B story with detailed steps and expected results. The plan orchestrator starts one `user-story-writer` child when the plan reaches its user-test phase, after the closing survey. The user runs `/user-test [N|force [N]|continue|cancel]` from any session in the plan's worktree, and the direct command works one flat queue: each story's A and B tester jobs, then a merger job. The `force` and `force N` forms move the configured locks the starting session holds into the run.

Each tester is a detached session that drives the product in its own visual browser context and acts on the numbered refs drawn over an annotated screenshot. A context file the story names can be uploaded into a file input on the page. A run takes its configured locks, no more and no fewer, through the workspace and machine-wide lock stores, and starts a tester only while enough memory is free. CLI checks run only through the configured command list. A tester that ends with an error is paused with its slot and browser, and `continue` resumes it. The merger writes one report that lists each problem as a candidate with a suggested kind, and the user approves or drops each one before remediation.

### Release, merge and hotfix

A release reviews and fixes the public changes, merges the plan branch into the integration branch, resolves conflicts with earlier plans by their shared designs and done contracts, runs the gates and closes the plan. Its documentation work ends with a readability pass that restructures the pages without changing their facts. Releases run one at a time, and the user makes every public commit and push. `/release` in the integration worktree is a hotfix with no plan.

### Shared rules, skills and guides

A bindings map decides which shared rules each role receives, and the workflow plugin snapshots the assembled system text and tool definitions on a session's first request so the model's read cache holds. Procedures that only some work needs are skills carrying the shared text itself, and the documentation, README and logo guides govern every page, diagram and logo. `instructions/TOOLS/render-svg` renders each visual for inspection, `instructions/TOOLS/humanized` reports the paragraphs a readability pass marked as humanized, and edits to workflow material wait until the session has loaded the `my-workflow` skill.

### Toy runs

The tracked example settings in `toy/projects.example.json` configure two toy projects. The Rust raytracer has three seed plans, `plan-a`, `plan-b` and `plan-c`, and a `cargo` gate. The physics project is a static soft-body, cloth and rigid-body playground with five seed plans and browser user tests, and it is published as a GitHub Pages site from its seed's `main`. Each project has its own seed, run folder and model, and each seed holds the starting state on `seed/` branches and every recorded run.

`toy/run.py` is the harness command, and every verb takes an optional leading `--project <id>` that selects a project from `toy/projects.json`. With no flag it uses the configured default, which the tracked example sets to the raytracer. `new` runs the seed refresh check `toy/refresh_seed.py` as its preflight and refuses before creating anything when the seed's workflow side fails. It creates the next numbered toy run as a serial half and a parallel half, each an isolated workspace. The serial half runs one plan at a time with no coordinator, the parallel half runs all plans under the coordinator, and each half ends with the documentation hotfix.

`<n>` resumes a stopped run, and `baseline` drives and records one plain session with no workflow plugin. Baselines are numbered per project and model as `<prefix>-baseline-<model>-<n>`, and the seed's runs table lists these standalone baselines before the toy run rows. The command answers an idle session from the state on disk once every session below it has stopped, stops both halves when a session exhausts its replies, and writes a summary of its wall-clock time, tokens, cost and session count for each half. The driving and the recording live in `toy/drive.py` and `toy/record.py`, which the command calls.

Each run is recorded in its project's seed under both halves. A completed toy run rebuilds the seed's `main` from its [published half](/docs/toy.md#what-a-completed-run-publishes) with the project's seed README template, `toy/public-readme.md` for the raytracer or `toy/public-readme-physics.md` for the physics playground, and renames the run's README to `README-RUN.md`. A standalone baseline is recorded under its numbered baseline name's `main` branch, and a toy run's row in the runs table links its own baseline branch when it has one, while the seed's `main` keeps the code of the run it publishes.

`toy/score.py` scores each recorded branch through the project's gate and rubric. A cargo branch passes the gate when the four Cargo checks pass and the default run exits 0 with empty standard output and a 400 by 200 `render.png` file that carries the PNG signature. A browser branch passes when the tree serves on a free loopback port and `js/main.js` answers 200, the deterministic trace check prints `ok`, and both the desktop load at 960 by 540 and the phone load at 390 by 844 have no console errors with tick and body counters above 0. The scorer exports a run tree beside an anchor tree, the `product-judge` agent judges each run branch in three paired passes, and the scorer prints each scored branch's part and total delta against the anchor. The default anchor is the lowest-numbered baseline branch of the project and model whose recorded run data has no incomplete completion.

`toy/analysis/build.py` builds one dataset per archived run with a run index under `toy/raw/analysis/`, recording each half's [normalized time](/docs/experiments/methodology.md#normalized-time), and its `validate` command checks the schema, session ids, parent resolution, token and cost totals, export boundary, normalized time, quality, index agreement and missing archive datasets. The recorded runs and scores are in the [development logs](/docs/experiments/README.md), with [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) and [Physics toy results](/docs/experiments/physics-toy-results.md).

The [documentation](/docs/README.md) has the user guide, the technical pages, the developer guide, setup, the toy test procedure and the development logs.

## Tech stack

| Layer | Technology | Role |
|---|---|---|
| Agent runtime | OpenCode 2.4.1 | Runs the orchestrator, coordinator and subagent sessions |
| Plugins | Node.js 22, ES modules | Inject role context, coordinate plans, wait for children, drive a browser fleet |
| Workflow text | Markdown and JSON | Rules, bindings, commands and skills |
| Setup and toy harness | Python 3.11 | Machine wiring, workspace links, seed refresh check, run creation, driving, recording and scoring |
| Diagrams and logo | Hand-written SVG | Documentation visuals |
| Continuous integration | GitHub Actions | Plugin suites, Python checks, the sample workspace and the link check |

## Architecture

The workflow repository owns every rule, plugin and setup script, and its linked files reach every workspace directly. A workspace owns its own `AGENTS.md` copy, its own values in its `LOCAL/` slots, its plan folders and coordinator state in the workspace root, and one Git worktree per plan. The workflow plugin turns the shared rules into each session's context, and the coordinator plugin keeps the parallel plans apart. The user owns every product decision and every public commit.

The delivery path from this repository into a running session:

![The workflow repository links its instruction tree into the workspace root and copies AGENTS.template.md to the root's own AGENTS.md, stamps an agent file for each role and registers its plugins in the global OpenCode configuration, and every worktree links AGENTS.md and the instruction tree back to the root. The workflow plugin reads the linked text and the workspace's local slots, registers its hooks into the OpenCode service and gives each session its role context. The agent files define the agents the service runs as chat and subagent sessions.](/docs/assets/diagrams/workflow-architecture.svg)

A workspace with parallel plans, where the user works with the orchestrators and the coordinator runs behind them:

![The user works with the plan orchestrators, one per plan, each in its own worktree, and the coordinator runs behind them, receives a feed from every orchestrator and sends holds back, while the user can also talk to it. The orchestrators write the plan folders in the workspace root, and the workflow plugin commits them to the root repository. Sessions commit code to each plan's branch in the project repository, and a release merges a plan branch in the integration worktree.](/docs/assets/diagrams/parallel-workspace.svg)

### Repository layout

- [`instructions/`](/instructions) holds the shared rules, plan templates, subagent sources, the SVG renderer and the documentation tools.
- [`commands/`](/commands) holds the command entry points.
- [`plugins/`](/plugins) holds the runtime plugins.
- [`skills/`](/skills) holds the procedure skills.
- [`setup/`](/setup) holds the setup scripts and the workspace slot templates.
- [`toy/`](/toy) holds the toy project harness, the two seed README templates, and the scoring and analysis tools.
- [`docs/`](/docs) holds the documentation.

## Data and limits

A plan's working state lives in its plan folder in the workspace root. The workflow plugin commits the root after every `commit_every_rounds` session rounds that changed it, a number the workspace sets, and at once when a round creates a plan, archives a plan, creates a phase file, or moves a phase file to its done folder, whatever the role. The history keeps each batch of plan changes and every closed plan. The coordinator's links, holds, a workspace's locks and pending feed live in files under the root's `.opencode/coordinator/`, and the machine-wide lock config and its registry live beside the coordinator plugin, so a plugin reload loses nothing. The worktrees hold the project code and the links to the shared instructions.

A plan's name is also its branch and worktree name. The status table is the single source of truth for a plan's phases. A hold cannot stop a phase whose implementer has already started, and a plan takes part in one hold pair at a time. The coordinator sees the plans only through their feed, so it judges overlaps from the touched-files blocks, the coming phases and the files implementers change outside their blocks, and its investigators read the code to confirm one.

The workflow is tested on the raytracer and the physics playground with DeepSeek V4.1 Flash and Muse Ember 1.1, as the [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) and [Physics toy results](/docs/experiments/physics-toy-results.md) report.

## Run your own copy

Requirements:

- Git with submodule support.
- Node.js 22 or later.
- Python 3.11 or later with its standard library.
- OpenCode 2.4.1 or later.

1. Clone the repository with its submodules. The result is a checkout with `plugins/`, `instructions/`, `commands/`, `skills/`, `setup/`, `toy/` and `docs/`.

   ```bash
   git clone --recurse-submodules https://github.com/aaronpiipponen/my-workflow.git my-workflow
   cd my-workflow
   ```

2. Run the machine setup. It creates the local configuration of each plugin that ships one, adds the plugin entries to the global OpenCode configuration after a backup, and lists what it created. `python setup/plugins.py off` turns this repository's plugins off again when a plugin change breaks OpenCode, and `on` turns them back on.

   ```bash
   python setup/setup-machine.py
   ```

3. Install the browser plugin's dependency and its Chromium build. The result is the Playwright package under `plugins/browser/node_modules/` and the Chromium build the browser fleet drives.

   ```bash
   npm install --prefix plugins/browser
   npx --prefix plugins/browser playwright install chromium
   ```

4. Restart the OpenCode service. The result is a service that loads the workflow plugins.

   ```bash
   opencode service restart
   ```

5. Set up a workspace from a bare clone of your project and its integration worktree. The result is a linked instruction tree, the workspace's own slots and stamped agents. Setup copies the slot templates, so fill the slots before the first `/plan`.

   ```bash
   mkdir -p /srv/example && cd /srv/example
   git clone --bare https://example.org/project.git project.git
   git -C project.git worktree add ../main main
   python /path/to/my-workflow/setup/setup-workspace.py .
   ```

6. Assign a model from a provider configured in OpenCode to every role in `AGENT-INSTRUCTIONS/LOCAL/models.json`: its `agents` table covers every stamped agent, and its `sessions` table the plan, release, shadow implementer and coordinator sessions the workflow opens. Then stamp the agents again. The result is one agent file per role on its model.

   ```bash
   python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py
   ```

7. Open OpenCode in the workspace root, create a plan and start its orchestrator. The result is a new branch, worktree and plan folder, and the orchestrator's chat in that worktree.

   ```text
   /plan-new
   /plan example-plan
   ```

8. To run plans in parallel, start each plan's orchestrator the same way and type `/coordinator-link` in each orchestrator's chat once its first phase is detailed. The result is a coordinator session in the workspace root that follows every linked plan.

9. Release the plan when its phases are done. The result is a merged integration branch and a closed plan.

   ```text
   /release example-plan
   ```

The full procedures are in [Setup](/docs/setup.md).

## License

This project is released under the [MIT License](/LICENSE).
