# User tests

A plan's user-test phase runs its user stories after the closing survey through the user-test queue, which starts testers in browser contexts or on CLI commands and merges their reports.

## The story suite

A plan's suite lives under `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/<epic>/<story>/`. Each story is one user-visible outcome a person can reach and judge. The story folder holds `A.md` with the starting context and the goal, and `B.md` with detailed steps and an expected result for each step. Any other file beside them, except `report-A.md` and `report-B.md`, is a context file, such as a sample document or an exported state.

A story is a folder inside an epic folder that holds both `A.md` and `B.md`, and a folder missing either file is not a story. The run orders the stories by their `epic/story` name. A story with no context file is valid.

When the user asks for user stories, the plan orchestrator starts one `user-story-writer` child at the plan's user-test phase, and that writer writes only inside the plan's `user-stories/`.

At plan closure the release moves the suite with `git mv` to `AGENT-INSTRUCTIONS/USER-STORIES/archive/<plan>/`, as [Release and hotfix](/docs/technical/release.md#closing-the-plan) describes. The move runs in the workspace root, because a worktree's `AGENT-INSTRUCTIONS` is a link that the project repository excludes. A writer for another plan reads the archive. The workspace setup creates `AGENT-INSTRUCTIONS/USER-STORIES/archive/`.

## The user-test phase

A plan that includes user tests carries one extra row in its status table, `UT`, after the closing survey. The row has status `ready`, gate level `-` and no phase file. It has no advancer and no implementer, and its short plan-body entry scopes the user-visible coverage the stories exercise.

When the plan reaches the row, the plan orchestrator starts the suite writer and waits for its completion message. The suite is written at that moment. The user then runs `/user-test`, and the command leaves the merged report at `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md`.

The user approves or drops each reported problem and confirms its kind. Every approved non-interactive problem becomes a remediation phase. An approved UI-interactive problem is the user's own work in a separate shadow session, which the orchestrator never starts. The orchestrator marks `UT` done when the report is approved and its remediation phases are done.

## Starting a run

The user runs `/user-test [N|force|force N|continue|cancel]` from any session in the plan's worktree when the plan reaches its user-test phase, after the closing survey and its remediation when needed. The command runs the queue itself, changes no role and starts no controller, and reports each result and error as a toast.

A run starts only from the user's `/user-test` command, and no agent starts a tester or a merger.

| Argument | Effect |
|---|---|
| empty | Runs the suite with half of `max_pairs` in flight, at least one pair |
| `N` | Runs the suite with `N` pairs in flight, so up to 2N testers run at once |
| `force` | Runs the suite with the default pair count, and transfers each configured lock the session running the command holds to the run |
| `force N` | Runs the suite with `N` pairs in flight, and transfers each configured lock the session running the command holds to the run |
| `continue` | Resumes the paused testers and a paused merger, then continues the queue |
| `cancel` | Stops the run, closes its browsers and releases its locks, and leaves the partial reports |

The command refuses in these cases:

- The session is outside a plan's worktree.
- A run for the plan is already active.
- `N` is above `max_pairs`.
- A named lock is held by another session or run, or by the starting session without `force`. `force` transfers the starting session's configured locks, and a user-test lock never transfers. The refusal names every holder, and no lock is taken.
- The argument is none of a positive number, `force`, `force N`, `continue` or `cancel`.
- The suite holds no story.

The refusal names the reason and starts no session.

The command reads `AGENT-INSTRUCTIONS/LOCAL/user-test.json`:

| Key | Meaning |
|---|---|
| `base_url` | The address a browser tester context opens, optional. Navigation is confined to its origin, and a run without it uses CLI checks only. |
| `max_pairs` | The most story pairs a run holds in flight |
| `min_free_gib` | The `MemAvailable` floor, in GiB, below which a tester does not start |
| `settle_ms` | The initial grace a page-changing action waits for the page to go quiet, 0 to 10000 milliseconds, default 1000 |
| `locks` | The complete list of shared resources every run takes |
| `cli` | The exact commands a tester may run with `tester_cli`, default `[]` |
| `cli_timeout_ms` | How long one CLI command may run, in milliseconds above 0, default 120000 |

The run takes exactly the names `locks` lists and adds nothing. Each name must appear in `resources` in `AGENT-INSTRUCTIONS/LOCAL/workspace.json` or in the coordinator's machine-wide lock config. [Shared resources](/docs/technical/coordination.md#shared-resources) describes the lock model.

A run with no `base_url` starts no Chromium.

## The queue

A run holds one flat list of jobs: each story's A job and then its B job, then one merger job. A job starts `queued` with no session. The scheduler gives a tester job a session id and a slot, and the merger job an id and no slot, and marks the job `running`. The run has 2N slots for N pairs, and one slot holds at most one tester.

A CLI-only run starts no Chromium and no browser context.

Each tester job is a detached `user-tester` session in the plan's worktree with no parent. The A and B versions of a story are independent jobs, and the pair count only sets how many jobs are in flight.

A run's identity starts with `ut-`. The state at `.opencode/coordinator/user-test/<plan>.json` records the starting session and the run identity, and the run takes its locks under that identity.

Each lock record is marked with the run's id, so no session can release it or hand it to another session. Another session may queue. The run's success, cancel or failure releases the locks, which grants the first waiter, and a paused run holds them.

A `force` start transfers each configured lock the session running the command holds to the run identity. The start toast names each transferred lock and its previous holder. A configured lock held by another session or run refuses the start, and a user-test lock never transfers.

| Status | Meaning |
|---|---|
| `queued` | No session and no slot. The scheduler starts the job in suite order. |
| `running` | A tester holds a session and a slot, and the merger holds a session. |
| `done` | The round succeeded. A tester frees its slot and the coordinator closes its context. |
| `paused` | The round ended with an error. A tester holds its slot and context, and no replacement starts. |

## The memory floor

Before it starts a queued tester, the scheduler reads `MemAvailable` from `/proc/meminfo`. A tester starts only while free memory is at or above `min_free_gib`. Below the floor the run waits while a tester is running.

With a free slot, a queued tester and no tester running, a run below the floor fails. It stops its jobs, closes its browsers, releases its locks and deletes its state, and the failure message names the floor.

A paused run checks the floor only when a free slot lets it start a queued tester. With no queued tester, a paused run returns paused.

## A tester's browser

A run's first browser call starts one headless Chromium, and each tester session opens its own context in it. The context is keyed by the session, so one tester's storage is isolated from every other tester's. A tester session carries its run in its session metadata, so every browser call joins that run's Chromium and that session's context.

![A user test run that uses the browser starts one Chromium. Each tester session opens its own isolated context in it, and the context returns element refs and an annotated screenshot to its tester. The coordinator closes a done tester's context and the run's Chromium, while a paused run holds its browsers, and the memory floor refuses a tester start below the configured floor.](/docs/assets/diagrams/browser-fleet.svg)

A context opens empty, with no stored page state, and loads `base_url`. Navigation is confined to that origin. Another origin is refused, and a cross-origin document request is blocked.

The coordinator closes every context and the Chromium, and no tester closes its own. When the run has no `base_url`, the browser tools refuse and the tester uses `tester_cli`.

A tester works with these tools:

| Tool | What it does |
|---|---|
| `tester_browser_navigate` | Opens an address on the configured origin and returns the page title, address and element list |
| `tester_browser_text` | Returns the page's visible text and the element list |
| `tester_browser_screenshot` | Returns an annotated PNG and the element list |
| `tester_browser_click` | Clicks an element by its ref, or a point, and returns the page state |
| `tester_browser_type` | Types into an element by its ref, or a point, and can press Enter |
| `tester_browser_upload` | Sets one story context file on a file input |
| `tester_browser_key` | Presses one key |
| `tester_browser_scroll` | Scrolls up or down by an amount of pixels |
| `tester_browser_back` | Goes back one history entry |
| `tester_cli` | Runs one exact command from `cli` in the plan's worktree and returns its exit code and output |

### Snapshots and actions

A snapshot lists the interactive elements the page paints, in page order, up to 80. Each entry carries a ref such as `e3`, its tag, type, role and text, its position and size, whether it is disabled, and whether it is off-screen. When the page paints more than 80, the snapshot names the number of unlisted elements and tells the tester to scroll. A control a closed panel hides is not painted, so it is neither listed nor boxed. Each snapshot assigns its own refs, so click and type use the refs of the snapshot the tester acts on.

The annotated screenshot boxes and labels each listed element inside the viewport. The element list arrives with the image and carries the off-screen elements too.

Every action that changes the page waits out the `settle_ms` grace, then a capped network-quiet wait and a capped DOM-quiet wait, before it reads the page. A click, type or upload that does not land returns the reason and the element list instead of a tool error.

A story's context files are the only files a tester can upload. `tester_browser_upload` sets one on a file input named by its ref, or clicks the control that opens the file picker and sets the file there. A name outside the story's context files returns the reason and the element list.

The tester sees the page only through these tool results. [The browser plugin](/docs/developer.md#browser) describes the tools' implementation.

### CLI checks

`tester_cli` runs one exact command from `cli` in the plan's worktree. A command outside the list is refused and names the configuration. The tool starts no browser.

The result carries the exit code, standard output and standard error. A non-zero exit is the command's result, not a tool failure. A command that runs past `cli_timeout_ms` returns the timeout message, and each output is cut at 10,000 characters with a truncation note.

## Rounds and recovery

The coordinator settles each job from its session's last round. A round that ends `succeeded` is `done`. A tester frees its slot and the coordinator closes its context. A round that ends with an error is `paused`. A tester holds its slot and context, no replacement starts in that slot, and the other slots take queued testers.

A message the user types into a running tester cuts its round short. That is not a result, so the run waits for that tester's next round and settles it then.

When no tester is running and a tester is paused or queued, the run returns paused with its state, its locks and its browsers. `continue` prompts every paused tester and a paused merger, settles a job a restart left `running`, and continues the queue. It takes no locks of its own and runs no separate merge.

A job whose first prompt failed never received its story. It goes back to the queue, its slot frees, and its empty session is archived, so the next drive starts it in its own session. A tester session that cannot be created pauses the run and holds its state and locks.

Once a run has written its state, only the memory floor fails it. Every other error pauses the run with its state, its locks and its browsers for `continue`.

## Ending a run

When every tester is `done`, the scheduler starts the one merger job in the same queue. The merger reads the tester reports and writes `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md`. The command returns a finished message naming that path, and a merger that finishes without the file pauses the run.

A successful run releases its locks, which grants the first waiter, closes its remaining contexts and its Chromium, and deletes its state file.

`/user-test cancel` interrupts every running or paused tester and the merger, closes their contexts and the run's Chromium, releases the locks and deletes the state. The run leaves the partial reports beside the stories.

A failed run does the same. It stops its jobs, closes the browsers, releases the locks and deletes the state, and the failure message names any session or browser that did not stop.

The user runs `/tester-close` in one tester's session to close that job. It marks the job `done`, closes its context, ends the tester's running turn and advances the run, so a waiting driver re-reads the state and a run with no driver starts its next queued tester or the merger. A second close does nothing beyond closing a context that is open, and the command refuses a session that is not a tester of the run. A tester has no close tool and cannot close itself.

The browser plugin subscribes to no round event. The coordinator owns every close.

## The merged report

The merged report holds a coverage table over every story and its A and B versions, and a list of the problems. Each problem names its story and version, the steps, the expected result, the actual result, and a kind of `ui-interactive` or `non-interactive`. The merger marks every problem `candidate` and suggests the kind, and decides nothing.

The user marks each problem as real or drops it and confirms its kind. The orchestrator adds a remediation phase for a real non-interactive problem. The user works a real UI-interactive problem in a shadow session, and the orchestrator starts no shadow.

The user-test phase is marked done when the report is approved and its remediation phases are done.
