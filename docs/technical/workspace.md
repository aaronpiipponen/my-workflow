# Workspace and sessions

A workspace holds the shared instructions, the plan folders, and one Git worktree per plan and one for the integration branch.

Every session runs at most one workflow role.

## How the instructions reach a session

The workflow repository owns every shared rule an agent follows. A workspace does not copy the shared instruction tree. `setup/setup-workspace.py` links the instruction tree into the workspace root, stamps an agent file for each subagent role and for the coordinator into the root's `.opencode/agents/`, and registers the workspace with the workflow plugin. OpenCode reads those agent files for the sessions in the worktrees below the root. The machine setup registers the plugins themselves in the global OpenCode configuration, once per machine.

The root `AGENTS.md` is the workspace's own copy of `AGENTS.template.md`, and a change to the template reaches a workspace only when a person merges it into that copy.

An edit to workflow material waits until the session has loaded the `my-workflow` skill. The hold covers the workspace's `AGENTS.md` and its `AGENT-INSTRUCTIONS/` outside `PLANS/` and `USER-STORIES/`, plus every file of the workflow checkout that Git does not ignore.

In the workflow's own workspace the live checkout and every plan worktree lie below the workspace root, so every file Git does not ignore there is held too. Not held:

- `PLANS/` and `USER-STORIES/`.
- Files Git ignores outside the instruction tree.
- In another workspace, that workspace's product code and documentation.

Reading, tests and checks are never held.

The workflow plugin reads the bindings map to pick the files and sections a session’s agent and role receive. On the first request for its session, directory, agent and role key, the context hook hides unused tools and appends the role text. It then snapshots the assembled system text and the tool definitions, with the description and input schema for each tool, as they stand after hiding.

Every following request restores that snapshot. The hook replaces the system text and the tool list and skips re-hiding and re-appending. A rebuilt agent, skill or tool registry and an edit to a stamped file therefore do not reach a session that holds a snapshot. The model’s read cache holds for the whole session. A fix to a shared rule reaches every workspace at once in sessions opened after the fix, and such a session snapshots the changed text and tools.

Delivered text carries no HTML comment, although a canonical file keeps its comments on disk. The plugin strips comments from:

- a binding entry, before section selection
- a skill body and its source file
- a command body

An unterminated comment fails at that seam, naming the file. The `role-context` and `skill-source` markers stand, because each strip runs before its marker is added.

Each workspace keeps its own values, such as its gate commands, its models and its documentation set, in its `LOCAL/` slots.

![The workflow repository links its instruction tree into the workspace root, copies its template to the root's own AGENTS.md, stamps the agent files and registers its plugins in the global configuration. Every worktree links AGENTS.md and the instruction tree back to the root. The workflow plugin reads the linked text and the workspace's LOCAL slots, registers its hooks into the OpenCode service and gives each session its role context through it. The agent files define the agents the service runs.](/docs/assets/diagrams/workflow-architecture.svg)

An instruction edit reaches a running session only through `/workflow-reload`. The command first reloads the shared skill registry. After that reload succeeds, it drops only the invoking session’s injection and context snapshots. The session’s following request rebuilds the assembled system text and tool definitions at the cost of one uncached request.

Every other session restores its snapshot across the shared skill reload. The command shows a terminal notice when it is done.

## The workspace layout

```text
<workspace>/
  AGENTS.md            the workspace's own bootstrap
  AGENT-INSTRUCTIONS/  links into the workflow tree, LOCAL/, PLANS/, PUBLISHING/, USER-STORIES/
  .opencode/           OpenCode config and the stamped agent files
  .gitignore           keeps the project repository and the worktrees out of the root repository
  project.git/         bare project repository
  <integration>/       worktree on the integration branch
  <plan>/              one worktree per plan, on a branch named after the plan
```

A workspace holds two Git repositories. `project.git` is a bare repository whose branches are the integration branch and one branch per plan, and each worktree checks out one branch. A plan's name is also its branch and its worktree folder. The integration branch is named in `AGENT-INSTRUCTIONS/LOCAL/workspace.json` and has its own worktree, where every release merges.

The root is a Git repository of its own. It tracks the workspace's own files: the root `AGENTS.md`, `AGENT-INSTRUCTIONS/` minus the links (the `LOCAL/` slots, the plan folders under `PLANS/`, the publishing selection and its public assets, the user-story archive and the humanizer's record), and its own `.gitignore`. It keeps the project repository, every worktree and the links out of its history.

![A workspace holds a root Git repository, which tracks the workspace's own files and is committed by the workflow plugin, and the bare project repository, whose worktrees link AGENTS.md and the instruction tree back to the root.](/docs/assets/diagrams/workspace-repos.svg)

Every worktree links `AGENTS.md` and `AGENT-INSTRUCTIONS` back to the root, so each worktree uses the workspace's own bootstrap and instruction tree. The links are listed in the project repository's `info/exclude`, so they never enter the project history, and every instruction path resolves the same way from every worktree.

The workflow plugin commits the root, so the plans' history is kept without anyone committing it. A finished session round that left the root changed counts toward a batch, and the plugin commits once the batch reaches `commit_every_rounds` in `LOCAL/workspace.json`.

A round that creates a plan folder, archives a plan folder, adds a phase file or moves a phase file to `phases/done/` commits at once, whatever the session's role, and the comparison with Git HEAD keeps that trigger after a service restart. `/plan-new` commits the plan folder it creates at once. A round that changed nothing does not count, and a plan file never conflicts between branches because it never lives on one.

The workflow repository's own workspace holds the live checkout of the workflow repository as `main/` and its plans as worktrees of the same `project.git`, and the workspace setup creates it like any other. [Setup](/docs/setup.md#working-on-the-workflow-itself) describes the steps.

## Roles and sessions

The user works with orchestrators: long-lived sessions that own one job each and delegate the detail work to subagents.

| Role | Started with | Owns |
|---|---|---|
| Plan orchestrator | `/plan <name>` | One plan: its scope, its phase sequence and its handoff |
| Release orchestrator | `/release <name>` | One plan's release: the review, the documentation readability pass, the merge into the integration branch and the plan's closure |
| Hotfix release | `/release` in the integration worktree | A release with no plan, such as a documentation pass |
| User-story writer | the plan orchestrator's `subagent` call, when the user asks for user stories and the plan reaches its user-test phase | One plan's user story suite |
| User tester | `/user-test` | One version of one story and its report |
| Merger | the `/user-test` run, when every tester is done | One plan's merged report |
| Coordinator | the first `/coordinator-link` | The overlaps between linked plans, in the workspace root |
| Shadow orchestrator | `/shadow-register` | A second session above an interactive working session |
| Shadow implementer | `/shadow-plan`, or `/shadow-register` in the session | The interactive working session itself, one checklist item at a time |

`/shadow-plan` creates a shadow plan for interactive work: a plan whose starting files come filled from `PLANNING/plan-templates/shadow/`, with one cleanup phase S1 `active` and the workspace's own `LOCAL/shadow-scope.md` added to its `scope.md`. It opens a shadow implementer session in that worktree, in the terminal that ran the command, where the user types `/shadow-register`. The shadow keeps S1 ready. The plan then runs S1 through `/plan`, and S1's review rounds stand in for the closing survey.

The session `/shadow-register` runs in also becomes a shadow implementer. The shadow-orchestrator plugin marks it `shadowWorkingSession`, and the workflow plugin reads that marker as the role. Registering again from another chat clears the earlier marker. A chat that is already running keeps the role it holds until the OpenCode service restarts. A chat that `/shadow-plan` opened keeps its stored role after that. A shadow implementer receives `BUILDING/SHADOW-IMPLEMENTER.md` and the workspace's `LOCAL/shadow-scope.md`, `LOCAL/shadow-implementer.md` and `LOCAL/deploy.md` on top of the main chat's rules, so its working rules survive a compaction. The shadow commands report to the person as terminal notices and write nothing into the working session.

### The approval gate

A shadow implementer edits only with the person's approval. The gate reads `approval_gate` in `LOCAL/workspace.json`:

| Key | Meaning |
|---|---|
| `words` | The approval words, matched as whole words in any case |
| `scratch` | The absolute directory the session may write before approval, for probing scripts |
| `shell` | The shell patterns that wait for approval, such as commits and deploys |

A message from the person that holds an approval word approves, and the terminal shows a notice. The next message from the person without one withdraws the approval, and `/approval-cancel` withdraws it at once.

A message a plugin sends, such as a wake or `LOCK GRANTED`, carries metadata and changes nothing. Without approval, an edit outside the scratch directory and a shell command a gated pattern matches are refused, with a refusal that tells the session to explain the cause, its understanding of the requirement and its plan in plain English and to wait. The gate covers the session's child sessions as well. Reading, searching, tests and other shell commands are not gated.

### Models and role limits

A session the workflow opens for a role runs on the model the `sessions` table of `LOCAL/models.json` names for it: `plan`, `release` (a hotfix included), `shadow-implementer`, or `coordinator`, which is the one session that also needs an agent persona. `agents` holds the model of every stamped agent, including the detached user test testers and the merger. A role with no named entry uses the table's `default` entry.

Two cases differ. The shadow orchestrator's session runs on the working session's model, or on the model chosen in the registration dialog. A command typed in a plan's worktree runs in that chat on its own model.

A session runs one role. `/plan` and `/release` refuse the coordinator, a shadow orchestrator's session (marked `shadowOrchestrator` by its plugin), a session that already runs a role, and any directory that is neither the workspace root, the integration worktree nor a plan's worktree. Typed in a plan's worktree, the command runs in that session. Typed in the workspace root, it opens a session of its own in the plan's worktree, and the chat it was typed in keeps its own role and directory. Only the terminal showing the session that ran the command opens that session. Without a plan name, it offers the workspace's plans to pick from.

The integration worktree behaves the same for `/plan`, but `/release` there always starts a hotfix in that worktree, whatever the argument. `/plan-new` asks for a name and creates the plan's branch, worktree and starting plan files.

The role is stored on the session's metadata as `workflowRole`, so the coordinator plugin can tell a plan orchestrator from a release.

## User stories and user tests

[User tests](/docs/technical/user-tests.md) covers the story suite, the `/user-test` queue that runs it, the browser fleet, the configured CLI checks and the merged report.

## Plans and phases

A plan's working state lives in `AGENT-INSTRUCTIONS/PLANS/<plan>/` in the root:

- `full-plan.md` holds the scope, the design rules, the review debt and the phase status table, with at most one phase `active` and none while the plan waits on a user milestone or a decision. A plan that includes user tests carries a `UT` row after the closing survey, with no phase file.
- `phases/<id>-<title>.md` holds the implementation-grade document of an open phase, and `phases/done/<id>-<title>.md` its frozen contract once it completes.
- `scope.md` holds the authorized unit and the plan's boundaries, and `handoff.md` the orchestrator's next action, current state and learned rules.
- `docs-pass.md` holds the documentation items deferred to the release, and `autonomous-decisions.md` each decision the orchestrator took in autonomous mode.
- `findings/` holds dated experiment, run, survey and scout records.
- `user-stories/<epic>/<story>/` holds the plan's A and B stories, written when the plan reaches its user-test phase, and `user-stories/report.md` the merged report of a user test run.
- `suggestions.md` holds the suggestions a shadow orchestrator records, and exists only when one was recorded.

`PLANS/archive/` holds closed plans, and `PLANS/shared/` the designs that hold pairs agreed on.

### The phase cycle

One phase moves through three roles:

- The orchestrator owns the plan and decides what comes next.
- The phase detailer, the `phase-advancer` agent, details the active phase into its document, audits the finished work, and fixes a small code or documentation change itself.
- A `phase-implementer` builds and verifies exactly that one phase and returns a receipt. A substantive fix goes to an implementer.

Read-only scouts and reviewers support the cycle, and the writers serve the release and the user test. A review pass with no real finding is a complete valid result. Coverage beyond the phase scope belongs to the closing survey.

Each role works with its own tools and skills.

- **Orchestrator:** starts its children in the background and edits the plan files. The plan orchestrator's procedure and the plan authoring and scoping guide are injected into its session. It loads the `cleanup` skill when cleanup starts and the `plan-autonomous` skill when autonomous mode is enabled.
- **Detailer:** creates a phase file with `phase_new`, delegates only to foreground children, and loads the `plan-detailing`, `plan-remediation`, `ui-building`, `documentation-style` and `shadow` skills, with `debugging` and `documentation-workflow` when its work needs them and `experiments` when the phase is an experiment.
- **Implementer:** edits files, runs the gates, drives one foreground review, loads the `debugging`, `ui-building` and `documentation-workflow` skills and the `documentation-style` skill when its work changes documentation, and loads `experiments` when the phase is an experiment.

The user-test phase is a user milestone with no detailer or implementer, and its suite is written when the plan reaches it.

![The orchestrator opens or audits a phase with the phase detailer, the detailer hands the phase document to the implementer, and the implementer returns a receipt to the orchestrator. The detailer delegates to read-only scouts and the spec audit, the implementer drives one reviewer pass, and work that needs a whole page leaves the cycle for the release, whose orchestrator briefs the writers that serve the release and the user test.](/docs/assets/diagrams/workflow-phase-cycle.svg)

### Phase ids

The status table is the single source of truth for a plan's phases, and a phase id never changes once assigned. A split phase takes `<id>.<n>` at any depth, a resolution phase takes `<id>r`, a dropped phase keeps its id with the status `not applicable`, and a retitled phase keeps its id. Holds and the coordinator name phases by these ids.

In a plan orchestrator's session, every implementer starts through `phase_subagent`, which takes only the phase id. The tool refuses a held phase, checked against the workspace's holds, and refuses a phase that is not `active`. It then creates the implementer session with the phase id on its metadata and writes the prompt itself. A plain subagent start of an implementer in a plan is refused, so the recorded phase is always the phase being implemented.

A release session starts the merge-resolution implementer through `phase_subagent` with phase `MR`, so the hold check and the active check apply as they do for any phase. The release session consumes the implementer's verification receipt and the advancer's review verdict, marks `MR` done, and continues the merge.

A release session in the plan's worktree may start a plain implementer with the `subagent` tool when the user authorizes a fix for a reported defect and no phase exists for the fix, and the plan's holds do not apply to it. The merge-resolution pass does not use that plain path.

`phase_new` creates one phase file from `AGENT-INSTRUCTIONS/PLANNING/phase-template.md`, from the plan, the phase id, a short title and a kind of `product` or `experiment`. It refuses a plan folder that does not exist, a plan or id that is not one path segment, a title with no slug, and a file that already exists. A plan session, a release session and a shadow orchestrator session can call it, and the root session does not see it.

### Points and review debt

Each phase carries points from 1 to 10 in the status table. They rate how much a fresh reviewer could catch in it: its complexity, reach and risk, not its size. The plan's author scores every phase when scoping. The phase detailer may move a score by one when it first details the phase. In a split it divides the points over the new phases and may then move each of those by one. The survey, user-test and release rows and experiment phases carry `-`.

A phase that is marked `done` adds its points to the `**Review debt:**` line above the table, so the line counts completed work that no separate review has covered. About 25 points is worth a review. The debt is information for the user. It never blocks, delays or reorders a phase, and only the user lowers or resets it.

`AGENT-INSTRUCTIONS/TOOLS/review-debt` lists the open plans of every registered workspace with their debt, highest first. It takes workspace paths as arguments to list those instead. A plan without a debt line is listed last as `not scored`.

### Prompts for other tools

A plan can be written, and its finished phases reviewed, in a session of any agent tool. `AGENT-INSTRUCTIONS/PROMPTS/` holds one example prompt for each, `plan.example.md` and `review.example.md`. They name the rule files to read, because the workflow plugin injects its rules only into OpenCode sessions. Git ignores every other file in the folder, so a person's own versions sit beside the examples, such as `plan.md` and `review.md`.

The planning prompt fills `full-plan.md` and `scope.md` in a plan folder that `/plan-new` created. `/plan` then finds a written plan with an empty handoff, checks the plan against the code, reports its problems and waits for the user before detailing. The review prompt reads the phases that make up the debt and writes a dated note to the plan's `findings/`. The user hands that note to the plan orchestrator, which checks each finding and adds remediation phases for the real ones.

## Documentation guides

The shared guides govern every piece of documentation a workspace writes, and the humanizer's own style guide governs the readability pass. The documentation style guide sets the wording and the page, diagram and comment rules, and the documentation workflow sets how pages, diagrams and screenshots are prepared, written and checked.

The README guide fixes the root README's centered header with its logo, one-sentence summary and badges, its contents list and its sections in order. The release workflow runs one visual pass over every visual a release changed or found stale, and one readability pass over the documentation. The humanizer restructures pages for the reader and marks the whole text of an edited file as humanized, as [Release and hotfix](/docs/technical/release.md) describes.

A product's logo is explored by the logo guide: four hand-written SVG candidates from four different themes, one of them daring, from which the user chooses. The chosen one becomes `docs/assets/brand/logo.svg`, and the README's header shows `docs/assets/brand/logo.png`, the PNG rendered from it.

`AGENT-INSTRUCTIONS/TOOLS/render-svg` renders an SVG to a PNG with a headless Chromium, so a writer opens and inspects every diagram and logo candidate before it passes. A workspace with documentation tooling names it and its capture setup in `LOCAL/docs-tools.md`.

`AGENT-INSTRUCTIONS/TOOLS/humanized` prints the state of the documentation root, one line per file, and the state of each file it is given. Its flags:

- `--json` prints each named file's humanized line ranges.
- `--check` prints every file under the documentation root outside the `docs_private` part that is not fully humanized and exits non-zero.
- `--prune` drops the hashes, and the keys left without one, that no integration or plan worktree holds. The record only grows otherwise.

The release runs `--prune` after its merge and gates on `humanized --check`.

## The parallel workspace

Several plan orchestrators run side by side, one per worktree, and the user works with each of them as with a single plan. Each orchestrator can be linked with `/coordinator-link`, which starts the coordinator in the workspace root, and the plan orchestrator loads the `coordination` skill when linked.

The coordinator runs behind the linked orchestrators. It reads a feed of their rounds, and when two plans would collide it holds both before the overlapping phases and lets their orchestrators settle the overlap. [Coordination](/docs/technical/coordination.md) describes it.

The plan files stay in the root, where the workflow plugin commits them, and each plan's code is committed on its own branch. The user can talk to the coordinator, but the daily work happens in the orchestrators' chats.

![The user works with the plan orchestrators, one per plan, each in its own worktree, while the coordinator runs behind them, receives a feed from every orchestrator and sends holds back, and the user can also talk to it. The orchestrators write the plan folders in the workspace root, where the workflow plugin commits them to the root repository. Sessions commit code to each plan's branch in the project repository, and a release merges a plan branch in the integration worktree.](/docs/assets/diagrams/parallel-workspace.svg)

No plan branch is ever merged, rebased or cherry-picked onto another. Each plan reaches the integration branch through its own release, as [Release and hotfix](/docs/technical/release.md) describes.
