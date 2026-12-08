# Workspace and sessions

A workspace holds the shared instructions, one Git worktree per plan and the plan folders, and a session runs at most one workflow role.

## How the instructions reach a session

The workflow repository owns every shared rule an agent follows. A workspace does not copy the shared instruction tree. `setup/setup-workspace.py` links the instruction tree into the workspace root, stamps one agent file per role into the root's `.opencode/agents/`, and registers the workspace with the workflow plugin. The machine setup registers the plugins themselves in the global OpenCode configuration, once per machine.

The root `AGENTS.md` is the workspace's own copy of `AGENTS.template.md`, and a change to the template reaches a workspace only when a person merges it into that copy. An edit to workflow material waits until the session has loaded the `my-workflow` skill: a workspace's `AGENTS.md`, its `AGENT-INSTRUCTIONS/` outside `PLANS/`, and every file of the workflow workspace that Git does not ignore are held. `PLANS/`, product code and ignored files are not held.

On every request, the workflow plugin reads the bindings map, picks the files and sections the session's agent and role receive, and adds them to the session's system prompt together with the workspace's own `LOCAL/` slots. A fix to a shared rule therefore reaches every workspace at once, and each workspace keeps its own values, such as its gate commands, its models and its documentation set, in its `LOCAL/` slots.

![The workflow repository links its instruction tree into the workspace, stamps the agent role files and registers its plugins in the global configuration. The workflow plugin reads the linked text and the workspace's local slots, and the OpenCode service runs the role sessions with that context.](/docs/assets/diagrams/workflow-architecture.svg)

The plugin builds a session's injected text once and reuses it byte for byte, so the model's read cache holds for the whole session. An instruction edit reaches a running session only through `/workflow-reload`, which rebuilds that one session's text at the cost of one uncached request and shows a terminal notice when it is done.

## The workspace layout

```text
<workspace>/
  AGENT-INSTRUCTIONS/        shared text (links), LOCAL/ and PLANS/
  AGENTS.md                  the workspace's own bootstrap, copied from AGENTS.template.md
  .opencode/                 OpenCode config, stamped agents and coordinator state
  project.git/               bare project repository
  main/                      worktree on the integration branch, used by the release
  <plan>/                    one worktree per plan, on a branch named after the plan
```

`project.git` is a bare repository, and each worktree checks out one branch. A plan's name is also its branch and its worktree folder. The integration branch is named in `AGENT-INSTRUCTIONS/LOCAL/workspace.json` and has its own worktree, where every release merges.

Every worktree links `AGENTS.md` and `AGENT-INSTRUCTIONS` back to the root, so each worktree uses the workspace's own bootstrap and instruction tree. The links are listed in the project repository's `info/exclude`, so they never enter the project history, and every instruction path resolves the same way from every worktree.

The root is a Git repository of its own that tracks the instruction tree minus its links and the root `AGENTS.md`. The workflow plugin commits it without anyone committing the plans, and a plan file never conflicts between branches because it never lives on one. A finished session round that left the root changed counts toward a batch, and the plugin commits once the batch reaches `commit_every_rounds` in `LOCAL/workspace.json`. A round that creates a plan folder, archives a plan folder, adds a phase file or moves a phase file to `phases/done/` commits at once, whatever the session's role, and the comparison with Git HEAD keeps that trigger after a service restart. `/plan-new` commits the plan folder it creates at once. A round that changed nothing does not count.

The workflow repository's own workspace holds the live checkout of the workflow repository as `main/` and its plans as worktrees of the same `project.git`, and the workspace setup creates it like any other. [Setup](/docs/setup.md#working-on-the-workflow-itself) describes the steps.

## Roles and sessions

The user works with orchestrators: long-lived sessions that own one job each and delegate the detail work to subagents.

| Role | Started with | Owns |
|---|---|---|
| Plan orchestrator | `/plan <name>` | One plan: its scope, its phase sequence and its handoff |
| Release orchestrator | `/release <name>` | One plan's release: the review, the documentation readability pass, the merge into the integration branch and the plan's closure |
| Hotfix release | `/release` in the integration worktree | A release with no plan, such as a documentation pass |
| User-story writer | the plan orchestrator's `subagent` call after scoping, or `/user-test` for a merge | One plan's user story suite or its merged report |
| User tester | `/user-test` | One version of one story and its report |
| Coordinator | the first `/coordinator-link` | The overlaps between linked plans, in the workspace root |
| Shadow orchestrator | `/shadow-register` | A second session above an interactive working session |
| Shadow implementer | `/shadow-plan`, or `/shadow-register` in the session | The interactive working session itself, one checklist item at a time |

`/shadow-plan` creates a shadow plan for interactive work: a plan whose starting files come filled from `PLANNING/plan-templates/shadow/`, with one cleanup phase S1 `active` and the workspace's own `LOCAL/shadow-scope.md` added to its `scope.md`. It opens a shadow implementer session in the new worktree, in the terminal that ran the command, where the user types `/shadow-register`. The shadow keeps S1 ready. The plan then runs S1 through `/plan`, and S1's review rounds stand in for the closing survey.

The session `/shadow-register` runs in becomes a shadow implementer too: the shadow-orchestrator plugin marks it `shadowWorkingSession`, and the workflow plugin reads that marker as the role. A shadow implementer receives `BUILDING/SHADOW-IMPLEMENTER.md` and the workspace's `LOCAL/shadow-scope.md`, `LOCAL/shadow-implementer.md` and `LOCAL/deploy.md` on top of the main chat's rules, so its working rules survive a compaction. The shadow commands report to the person as terminal notices and write nothing into the working session.

### The approval gate

A shadow implementer edits only with the person's approval. The gate reads `approval_gate` in `LOCAL/workspace.json`:

| Key | Meaning |
|---|---|
| `words` | The approval words, matched as whole words in any case |
| `scratch` | The absolute directory the session may write before approval, for probing scripts |
| `shell` | The shell patterns that wait for approval, such as commits and deploys |

A message from the person that holds an approval word approves, and the terminal shows a notice. The next message from the person without one withdraws the approval, and `/approval-cancel` withdraws it at once. A message a plugin sends, such as a wake or `LOCK GRANTED`, carries metadata and changes nothing. Without approval, an edit outside the scratch directory and a shell command a gated pattern matches are refused, with a refusal that tells the session to explain the cause, its understanding of the requirement and its plan in plain English and to wait. The gate covers the session's child sessions as well. Reading, searching, tests and other shell commands are not gated.

A session the workflow opens for a role runs on the model the `sessions` table of `LOCAL/models.json` names for it: `plan`, `release` (a hotfix included), `shadow-implementer`, or `coordinator`, which is the one session that also needs an agent persona. `agents` holds the stamped subagents, including the detached user test testers and the merge writer. A command typed in a plan's worktree runs in that chat on its own model.

A session runs one role. `/plan` and `/release` refuse the coordinator, a shadow orchestrator's session (marked `shadowOrchestrator` by its plugin), a session that already runs a role, and any directory that is neither the workspace root, the integration worktree nor a plan's worktree. Typed in a plan's worktree, the command runs in that session. Typed in the workspace root, it opens a new session in the plan's worktree, and the chat it was typed in keeps its own role and directory. Only the terminal showing the session that ran the command opens the new session. Without a plan name, it offers the workspace's plans to pick from. The integration worktree behaves the same for `/plan`, but `/release` there always starts a hotfix in that worktree, whatever the argument. `/plan-new` asks for a name and creates the plan's branch, worktree and starting plan files.

The role is stored on the session's metadata as `workflowRole`, so the coordinator plugin can tell a plan orchestrator from a release.

## User stories and user tests

A plan carries one user story suite under `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/<epic>/<story>/`. Each story has `A.md`, which gives the starting context and goal, and `B.md`, which adds detailed steps and expected results. An optional context file sits beside them, and a tester can upload it into a file input on the page. The plan orchestrator starts one `user-story-writer` child after `full-plan.md` is scoped, and the writer writes only inside the plan's `user-stories/`. The workspace setup creates `AGENT-INSTRUCTIONS/USER-STORIES/archive/`. At plan closure the release moves the suite there with `git mv` to `<plan>/`, and a writer for another plan reads that archive.

The user runs `/user-test [N|continue|cancel]` from any session in the plan's worktree. The command runs the queue service itself, changes no role and starts no controller. Its result is a toast, not a conversation note. It parses its argument:

| Argument | Effect |
|---|---|
| empty | Runs the suite with `floor(max_pairs / 2)` pairs in flight, at least one |
| `N` | Runs the suite with N pairs in flight, so 2N testers. A value above `max_pairs` fails. |
| `continue` | Resumes the paused testers and a paused merger, then continues the queue |
| `cancel` | Interrupts every running or paused tester and the merger, closes their browsers and the run's Chromium, releases the run's locks, deletes the run state and leaves the partial reports in place |

Both A and B run for each story, as two independent detached tester sessions. The pair count only sets how many jobs are in flight. The command reads `LOCAL/user-test.json` for `base_url`, `max_pairs`, `min_free_gib`, `settle_ms` and `locks`, and it always adds `fleet`. Every lock name must be in `workspace.json` `resources` or the coordinator's machine-wide config, and `fleet` must be a workspace resource.

The run takes the names in sorted order under its run identity, writes the run state at `.opencode/coordinator/user-test/<plan>.json`, and works the flat queue of every tester job and the merger job. The state records the starting session in `holder` and the run identity in `run`. The lock records carry the `userTest` run marker, so no session can release them or hand them to another session. Another session may queue, and the run's success, cancel or failure releases them. A job starts `queued`. The scheduler gives a tester job an id and a slot, gives the merger an id only, and marks it `running`.

It starts a tester only while `MemAvailable` is above `min_free_gib`. Below the floor it waits for a running tester, and with no tester running it fails. A paused run checks the floor when a free slot lets it start a queued tester. A paused run with no queued tester stays paused.

A tester whose round succeeds is `done`: its slot frees and the coordinator closes its browser. A round that ends with an error is `paused`: it holds its slot and its browser, no replacement starts for that slot, and the other slots continue taking queued testers. A round a message you type into the tester cuts short is no result, so the run keeps watching that tester and settles it from its next round. When no tester is running and any is paused, the run returns paused with its locks and state. `continue` prompts every paused job, settles a job a restart left `running`, and continues the queue, starting the testers that were still queued and running the merger when every tester is done. It does not take locks or run a separate merge. A job whose first prompt failed never received its story, so it goes back to the queue and its empty session is archived. Once a run's state is written, only the memory floor fails it and gives up its locks, and every other error pauses it.

Each user-test run gets one headless Chromium process, and each tester session gets its own visual browser context in it, keyed by the session ID. A context isolates localStorage and IndexedDB from every other tester. It opens empty, with no stored state, and loads `base_url`. A story's context file can be uploaded into a file input on the page with `tester_browser_upload`, by the ref of the input or of the control that opens the file picker. A snapshot lists every interactive element with a stable ref, and the annotated screenshot draws those refs over the page. Every page-changing action waits the `settle_ms` grace, then a capped network-quiet wait, then a capped DOM-quiet wait, before it returns the snapshot. The tester navigates, looks, clicks or types by ref or point, uploads a context file, presses keys, scrolls and goes back with `tester_browser_navigate`, `tester_browser_screenshot`, `tester_browser_text`, `tester_browser_click`, `tester_browser_type`, `tester_browser_upload`, `tester_browser_key`, `tester_browser_scroll` and `tester_browser_back`. Navigation stays on the origin of `base_url`, and a screenshot reaches the model as an image. The coordinator closes a tester's context when its round succeeds, when the user runs `/tester-close`, and with the run's Chromium when the run finishes, is cancelled or fails. A paused tester keeps its context.

The testers write `report-A.md` and `report-B.md` beside the story. When every tester is `done`, the command starts the one `user-story-writer` merger job in the same queue, with the same status field, to write `PLANS/<plan>/user-stories/report.md` and returns a finished message naming the report path as a toast.

Its instructions name the report paths. The user's `/tester-close` command writes `done`, closes that tester's browser, ends its busy turn and advances the run, so its slot frees and the next queued tester or the merger starts. A tester has no close tool and cannot close itself.

The merged list holds a coverage table and the problems, each marked as a candidate with a suggested kind. The user approves or drops each problem and confirms the kind. The orchestrator adds a remediation phase for an approved non-interactive problem, and the user works an approved UI-interactive problem in a shadow session. The orchestrator starts no shadow.

| Key in `LOCAL/user-test.json` | Meaning |
|---|---|
| `base_url` | The address the tester sessions open. Navigation stays on its origin. |
| `max_pairs` | The tested maximum number of story pairs in flight |
| `min_free_gib` | The `MemAvailable` floor, in GiB, that a tester waits for before it starts |
| `settle_ms` | How long a page-changing browser action waits for the settled page before reading it |
| `locks` | The shared resources every run takes beside `fleet` |

## Plans and phases

A plan's working state lives in `AGENT-INSTRUCTIONS/PLANS/<plan>/` in the root:

- `full-plan.md` holds the scope, the design rules and the phase status table, with exactly one phase `active`.
- `phases/<id>-<title>.md` holds the implementation-grade document of an open phase, and `phases/done/<id>-<title>.md` its frozen contract once it completes.
- `scope.md` holds the authorized unit and the plan's boundaries, and `handoff.md` the orchestrator's next action, current state and learned rules.
- `docs-pass.md` holds the documentation items deferred to the release, `findings/` dated experiment, run, survey and scout records, and `autonomous-decisions.md` each decision the orchestrator took in autonomous mode.

`PLANS/archive/` holds closed plans, and `PLANS/shared/` the designs that hold pairs agreed on.

### The phase cycle

One phase moves through three roles. The orchestrator owns the plan and decides what comes next. The phase detailer, the `phase-advancer` agent, details the active phase into its document and later audits the finished work. A `phase-implementer` builds and verifies exactly that one phase and returns a receipt. Read-only scouts and reviewers support the cycle, and the writers serve the release.

![The orchestrator opens or audits a phase with the phase detailer, the detailer hands the phase document to the implementer, and the implementer returns a receipt to the orchestrator. The detailer delegates to read-only scouts and the spec audit, the implementer drives one reviewer pass, and work that needs writing leaves the cycle for the release, whose orchestrator briefs the writers.](/docs/assets/diagrams/workflow-phase-cycle.svg)

### Phase ids

The status table is the single source of truth for a plan's phases, and a phase id never changes once assigned. A split phase takes `<id>.<n>` at any depth, a resolution phase takes `<id>r`, a dropped phase keeps its id with the status `not applicable`, and a retitled phase keeps its id. Holds and the coordinator name phases by these ids.

In a plan orchestrator's session, every implementer starts through `phase_subagent`, which takes only the phase id. The tool checks the workspace's holds and refuses a held phase, refuses a phase that is not `active`, then creates the implementer session with the phase id on its metadata and writes the prompt itself. A plain subagent start of a new implementer in a plan is refused, so the recorded phase is always the phase being implemented. A release session may start a plain implementer for its closed plan on the user's word.

## Documentation guides

The shared guides govern every piece of documentation a workspace writes, and the humanizer's own style guide governs the readability pass. The documentation style guide sets the wording and the page, diagram and comment rules, and the documentation workflow sets how pages, diagrams and screenshots are prepared, written and checked. The README guide fixes the root README's centered header with its logo, one-sentence summary and badges, its contents list and its sections in order. The release workflow runs one visual pass over every visual a release changed or found stale, and one readability pass over the documentation. The humanizer restructures pages for the reader and marks the whole text of an edited file as humanized, as [Release and hotfix](/docs/technical/release.md) describes.

A product's logo is explored by the logo guide: four hand-written SVG candidates from four different themes, one of them daring, from which the user chooses. The chosen one becomes `docs/assets/brand/logo.svg`, and the README's header shows `docs/assets/brand/logo.png`, the PNG rendered from it.

`AGENT-INSTRUCTIONS/TOOLS/render-svg` renders an SVG to a PNG with a headless Chromium, so a writer opens and inspects every diagram and logo candidate before it passes. Each workspace names it in its `LOCAL/docs-tools.md`. `AGENT-INSTRUCTIONS/TOOLS/humanized` prints the state of the documentation root, one line per named file, with `--json` the humanized line ranges, and with `--check` the files that are not fully humanized. The record only grows, and `--prune` drops the hashes that no integration or open plan worktree holds. The release runs it after its merge. The release gates on the check.

## The parallel workspace

Several plan orchestrators run side by side, one per worktree, and the user works with each of them as with a single plan. Each orchestrator can be linked with `/coordinator-link`, which starts the coordinator in the workspace root. The coordinator runs behind the linked orchestrators: it reads a feed of their rounds, and when two plans would collide it holds both before the overlapping phases and lets their orchestrators settle the overlap. The user can talk to the coordinator, but the daily work happens in the orchestrators' chats. [Coordination](/docs/technical/coordination.md) describes it.

![The user works with the plan orchestrators, one per plan, each in its own worktree. The coordinator runs behind them, receives a feed from every orchestrator and sends holds back, and the user can also talk to it. The orchestrators write the plan folders and commit to their own branches, and a release merges a plan branch in the main worktree.](/docs/assets/diagrams/parallel-workspace.svg)

No plan branch is ever merged, rebased or cherry-picked onto another. Each plan reaches the integration branch through its own release, as [Release and hotfix](/docs/technical/release.md) describes.
