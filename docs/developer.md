# Developer guide

This page describes how the plugins, the bindings map and the state files are built, where to change a behavior, and how the tests cover it.

## The plugins

The repository ships five plugins under `plugins/`, and two more are submodules.

| Plugin | Entry | Responsibility |
|---|---|---|
| `workflow` | `plugins/workflow/index.js` | Injects role context, registers commands, skills and `phase_new`, blocks a role's unused tools, guards workflow-material edits, commits the workspace root |
| `coordinator` | `plugins/coordinator/index.js` | Links orchestrators, builds the feed, holds pairs, runs the channel, the workspace and machine-wide locks and the user test, registers `phase_subagent`, `/user-test` and `/tester-close` |
| `subagent-foreground` | `plugins/subagent-foreground/index.js` | Adds `subagent_foreground`, which waits for a child's report |
| `config-reload` | `plugins/config-reload/index.js` | Applies configuration, agent and mode file changes in a running service |
| `browser` | `plugins/browser/index.js` | Adds the browser tools for user tester sessions |
| `opencode-keepalive` | submodule | Warms the prompt cache of selected models |
| `shadow-orchestrator` | submodule | The shadow session workflow |

`plugins/shared/` holds the code more than one plugin uses. `location.js` reads a session's root, branch and plan, `settings.js` reads and validates the workspace settings, the machine-wide lock config, the user-test settings and the model tables, `bindings.js` reads the governed workspaces and the delivery overrides, `notify.js` carries a command result to the workflow terminal's toast listener, `session.js` reads a child's last round and authorizes it, and `browser-close.js` lets the coordinator close a tester's context and a run's Chromium. Each plugin imports its own files and `plugins/shared/`, and no plugin imports another plugin's folder.

### workflow

`setup` in `plugins/workflow/index.js` registers a `context` session hook that resolves the session's directory, reads the bindings, appends each role's text to the system prompt and hides the role's unused tools from the request's tool list, and a `permission` evaluate hook that refuses a `user-tester` subagent, holds an edit to workflow material until the `my-workflow` skill is loaded, holds a documentation edit or write, or a shell write, until the `documentation-style` skill is loaded (unless the role's injected rules already carry it) and `AGENT-INSTRUCTIONS/TOOLS/humanized` has run, and applies the shadow implementer's approval gate. A `prompt` session hook records that approval. An `execute.before` tool hook refuses a `document-humanizer` start on a dirty checkout. A command transform registers `/plan` and `/release` from `commands/` and adds `/workflow-reload`, `/approval-cancel` and `/humanize` itself, and a skill transform registers every `skills/<id>/SKILL.md` with the text of the shared file its `source` names. An event subscription commits the workspace root in batches of finished session rounds, forces a commit when a plan or phase transition crosses it, and, when a humanizer round ends, records the paragraphs of the Markdown it changed.

`roleOf` reads a session's role from the plugin storage, where `setRole` writes it, and otherwise gives `shadow-implementer` to a session whose metadata carries `shadowWorkingSession`, the marker the shadow-orchestrator plugin sets on the session `/shadow-register` runs in. The `prompt` hook ignores a prompt that carries metadata, which every plugin prompt does, and for a shadow implementer it stores `approval/<sessionID>` when `approves` finds an approval word in the text and removes it otherwise. `gateRefusal` walks from the session through its ancestors to the first shadow implementer and, while that session has no stored approval, refuses an edit outside the scratch directory and a shell command one of the gate's patterns matches. `notify` emits the `notice` RPC event, which the terminal showing that session turns into a toast, and every user command reports its result through it, so a failed command is a toast and not a thrown error.

The command routing lives in `commandTarget` and `startSession`: a command in a plan's worktree runs in its session, and one in the root or the integration worktree creates a session in the target worktree with the source session's agent and model, then records the role with `setRole`. `renderCommand` places a command's arguments at `$ARGUMENTS`, or appends them when the body names no place.

`plugins/workflow/workspace.js` lists the plans and creates a plan's branch, worktree and starting files for `/plan-new` and `/shadow-plan`, reading the integration branch through `readSettings`. `plugins/workflow/rpc.js` and `plugins/workflow/tui.js` hold the terminal side: the `/plan-new` and `/shadow-plan` dialogs, the plan picker, the move to a new session and the notice toasts. The exported helpers, among them `splitSections`, `selectSections`, `entriesFor`, `renderPhase`, `renderCommand`, `isPathPrefix`, `isWorkflowPath`, `workflowWorkspace`, `hiddenBuildTools` and `commitRoot` in `plugins/workflow/index.js`, and `planOf`, `branchOf` and `rootOf` in `plugins/shared/location.js`, are what the test suite calls directly.

`plugins/workflow/humanized.js` splits a Markdown file into paragraphs, hashes a paragraph with every line's trailing whitespace trimmed, reports the line ranges whose hash a record holds, and reads and writes the record at `<workspace root>/AGENT-INSTRUCTIONS/humanized.json`. At the end of a humanizer round it records every paragraph of the changed and added Markdown files from `git status` that lie under `docs_root`, records a rename under its destination and keeps the source's entry. A hash or a key is never removed, so only `--prune` drops hashes. `AGENT-INSTRUCTIONS/TOOLS/humanized` uses it to print one readable line per file, the humanized line ranges of a named file, with `--json` those ranges as JSON, and with `--check` the files that are not fully humanized. `--prune` drops every hash no integration or open plan worktree holds, and refuses when the integration worktree is missing. The documentation checker suppresses its style hints inside the recorded ranges.

### coordinator

| File | Responsibility |
|---|---|
| `index.js` | The link command, the tools, the event feed and the RPC methods |
| `feed.js` | The link snapshot, the plan diff, the touched-files blocks and the report summaries |
| `holds.js` | Reading, validating and writing the hold pairs and their channel state |
| `locks.js` | The workspace and machine-wide lock stores, their queues, the wait-graph check and the yield markers |
| `plans.js` | Reading a plan folder and its status table |
| `user-test.js` | Reading a run's state, its queue, the free tester slots and a plan's user story suite |
| `state.js` | Reading and writing the coordinator's JSON state files |
| `inbox.js` | Reading and writing one plan's pending feed |
| `rpc.js`, `tui.js` | The `/orchestrators` dialog, the notice toasts and opening the coordinator |

The server plugin registers the `coordinator-link`, `user-test` and `tester-close` commands and the tools `hold_arm`, `hold_release`, `channel_open`, `channel_send`, `channel_notify`, `channel_close`, `lock_take`, `lock_request`, `lock_wait`, `lock_release`, `lock_list`, and subscribes to `session.created`, `session.text.ended`, `session.compaction.ended` and the three round-end events.

`lock_take` and `lock_request` take a list of resources from the workspace or the machine-wide config: `lock_take` takes all of them or none, `lock_request` takes the free ones and queues for the held ones after refusing a request that would close a wait cycle, and `lock_wait` waits for the locks the session is queued for. The plugin reads its machine-wide lock config from the `config` option, defaulting to `config.json` beside the plugin, and the workspace registry from the `bindings` option, defaulting to `plugins/workflow/bindings.json`. The tracked `plugins/coordinator/config.example.json` is the example the machine setup copies to that config file.

Its `execute.before` hook refuses a plain subagent start of an implementer in a plan, and refuses a shell command whose pattern a workspace or machine-wide lock guards until the session or an ancestor holds that lock. `phase_subagent` is registered only in a plan's worktree.

`/user-test` and `/tester-close` run the queue service directly, without a model tool or a command file, and report their start and result through the workflow RPC's `notice` channel, which the terminal already shows as a toast, with the coordinator RPC's `notice` event as fallback. The `/user-test` command resolves the tester and merger agents and asks for no subagent permission, because the workflow plugin refuses every agent's start of a user tester.

A note the plugin writes into a session carries its first line in its description, because the terminal shows a note by its description. `LockReminders` checks the workspace and machine-wide locks on a timer, not on a session round, and uses the intervals of the store that names each lock: the holder is reminded after `lock_reminder_minutes` when nobody waits and after `lock_reminder_short_minutes` when a session waits. The ancestor clock starts from `holderSince` when the holder's turn ends. After that, only the lowest active ancestor, the nearest ancestor with `busy > idle`, is reminded every short interval, and only that ancestor may release. An idle parent is inactive. A user-test lock is skipped.

The `/user-test` command runs a plan's user test from any session in the plan worktree. It reads `LOCAL/user-test.json`, validates the requested pairs in flight against `max_pairs`, resolves `user-tester` and `user-story-writer`, takes the configured locks, from the workspace or machine-wide config, plus `fleet` in sorted order under the run identity, and writes the run state.

The state's `jobs` list is the whole queue: each story's A and B tester job, then one merger job. The state records the starting session in `holder` and the run identity that owns the locks in `run`, and every change to it goes through `updateUserTest`, which reads, changes and writes it back in one synchronous step. Each lock carries the `userTest` run marker. A tester starts as a top-level `user-tester` session with `session.create`, `location.directory` set to the plan worktree and no `parentID`. The scheduler records its id and slot and marks it `running`. Each tester session records the story's context files in its `userTestContext` metadata, which the browser fleet offers to `tester_browser_upload`. Each session is prompted with one story version. A settlement reads the session's last round and waits on its next round-end event unless that round ended `succeeded` or `failed`, because an `interrupted` turn means a person typed into the tester and starts another turn. A succeeded round is `done`, frees the slot, and the coordinator closes that tester's browser. A failed round is `paused`, keeps the slot and the browser and starts no replacement. A resumed job accepts an outcome only from a round end after its `continue` prompt.

`continue` prompts every paused tester and a paused merger, settles a job a restart left `running`, and then continues the queue. `cancel` interrupts every running or paused job and the merger, closes their browsers and the run's Chromium, and releases the run's locks. The merger is one top-level `user-story-writer` job after every tester is done, and its prompt names the report paths.

The command releases the run's locks, deletes the state, and returns a finished message naming the merged report path as a toast. A paused run checks the memory floor when a free slot lets it start a queued tester, and a paused run with no queued tester stays paused. Only the memory floor fails a run after its state is written, and it gives up the state and locks, while every other error pauses the run instead. A job whose first prompt failed goes back to the queue and its empty session is archived. The generic lock tools refuse a run-owned lock. Another session may queue for it, and the first waiter receives it when the run releases. The user's `/tester-close` command writes `done`, closes that tester's browser, ends a busy turn and advances the run, so a driver that waits re-reads the state and a run with no driver starts its next queued tester or its merger. A tester has no close tool and cannot close itself.

### subagent-foreground and config-reload

`subagent_foreground` resolves the child agent, asks the permission service for the subagent action, creates or continues the child session, sends the prompt and waits for the child to go idle. It returns the child's final text and session id, or throws the child's own error. It imports `lastRound`, `assistantText`, `errorText`, `resolveAgent` and `assertSubagentAllowed` from `plugins/shared/session.js`, which the coordinator's channel and user test use too.

`config-reload` watches the global configuration and the agent and mode directories, debounces a change for 500 ms, and reloads the provider, model and agent services of every live location. It closes a previous build's watchers before creating its own.

### browser

`plugins/browser/fleet.js` owns `BrowserFleet`: one Chromium process per user-test run, started on first use, one context per tester session ID, and a `context.route` guard that aborts a document navigation outside the base URL's origin. A context opens with no stored state and loads the base address. The coordinator closes a run's contexts and its Chromium together when the run finishes, is cancelled or fails. A paused tester keeps its context, and the coordinator closes a done tester's context.

`plugins/browser/index.js` registers the visual tester tools `tester_browser_navigate`, `tester_browser_screenshot`, `tester_browser_text`, `tester_browser_click`, `tester_browser_type`, `tester_browser_upload`, `tester_browser_key`, `tester_browser_scroll` and `tester_browser_back`. It reads `LOCAL/user-test.json` for the base URL and the settle grace, and the session's `userTestContext` metadata for the story's context files, and it refuses every session whose agent is not `user-tester`. Each snapshot assigns a ref to every interactive element, and the screenshot draws those refs over the page, while click and type act on a ref or a point. `tester_browser_upload` puts one of the story's context files into the file input named by a ref, or into the control that opens the file picker. Scroll takes an optional amount, and its default is 600 pixels. Every page-changing action waits the `settle_ms` grace, then a capped network-quiet wait, then a capped DOM-quiet wait, before it returns its snapshot. A click or type that does not land returns the reason and the element list instead of a tool error. `tester_browser_screenshot` returns a `Tool.FileContent` data URI, so the annotated image reaches the model. The plugin subscribes to no session event, because the coordinator owns every close. It closes every context and the Chromium process when the plugin unloads. Playwright is imported on the first browser call, so a machine without it loads the other plugins.

`plugins/browser/test/browser.test.mjs` covers the nine tool registrations, the visual refs, the annotated screenshot, ref and point actions, a failed action's actionable answer, an upload through a file input and through the file picker, the settle grace and its two quiet windows, one Chromium per run and one context per session, the origin refusal, the tester-only rule, the cross-origin document guard, the direct close, no close on a round event, and the context and Chromium cleanup against a fake browser.

## The bindings map

`plugins/workflow/bindings.default.json` decides which shared text reaches each agent and each workflow role. `plugins/workflow/bindings.json` is the machine's own file: it lists the governed workspaces and may extend the default map. The plugin reads both on each request, so a workspace registered while the service runs takes effect on its next request.

An entry names a file and optionally its sections:

```json
{
  "file": "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md",
  "sections": ["0", "0a", "3a", "4"]
}
```

A section is selected by its number, such as `"3a"`, or by its heading title, such as `"Code documentation"`. `selectSections` returns the preamble plus the requested sections in the order asked for, and an unknown section fails loudly. A missing file fails the request unless the entry is `optional`. A path containing `{plan}` resolves to the session's plan, which `planOf` reads from the worktree's branch, and a session whose branch has no plan folder, such as a release in the integration worktree, skips those entries.

`entriesFor` returns the `*` entries first, then the agent's entries, then the role's entries when the session runs `/plan` or `/release` or is a shadow implementer. Each injected part is marked with `<!-- role-context: <path> -->`.

`AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py` renders each source's `write`, `shell`, `external`, `delegates`, `deny-tools` and `allow-tools` front matter into the generated agent. A source with `deny-tools` gets a `tools: false` entry for each named tool, which hides it from the agent's tool list, and the generator expands `tester_browser_*` to the nine visual tools. Every role with a `deny-tools` list also hides `execute` and denies its `execute` permission, so Code Mode cannot reach the hidden tools. The user tester hides the file, web, skill, subagent, coordinator, lock, planning, shell, built-in browser and Code Mode tools, reaches the nine visual `tester_browser_*` tools through `allow-tools`, and writes only its report files. Its `browser` permission deny rule removes the built-in browser catalog, and it is the only role that denies it. The workflow plugin's context hook reads the generated `tools:` list and deletes each name from `event.tools`, because OpenCode does not hide plugin tools from the direct list. It applies the same role split to a build session, which has no source file to stamp: a root, shadow implementer or release session loses the hold, channel and planning tools and Code Mode, a plan orchestrator loses the hold tools and Code Mode, and every non-tester loses the visual browser tools.

The injected parts of a session are built once and reused byte for byte, so the model's read cache holds. `/workflow-reload` drops one session's snapshot and reloads the skill registry. The snapshots live in process state and survive a plugin reload when their shape validates.

The edit guard holds a `write` to the same paths as an `edit`: a workspace's own `AGENTS.md` and its `AGENT-INSTRUCTIONS/` outside `PLANS/`, and every file of the workflow workspace that Git does not ignore, until the session has loaded the `my-workflow` skill. It refuses a shell command that writes an instruction file or a file under the workflow checkout's `instructions/` tree, and it judges the write target: a redirection, `tee`, or the destination or operand of a writing command, in the command segment that writes. It checks the body of a `$( )` or backtick substitution and an interpreter one-liner that names a writing call too. A command that only mentions an instruction path is allowed, and a write into `PLANS/` is allowed. `setup/setup-workspace.py --check` catches what the guard cannot see, such as a link a regular file replaced.

To add a rule, put a generic rule in the shared file that owns its area and a workspace value in that workspace's `LOCAL/` slot. A procedure only some work needs becomes a skill whose `source` names the shared file. A rule that must reach a role it does not reach needs a change in `bindings.default.json`, and a file every workspace must receive also goes into `setup/setup-workspace.py`.

### Reloads

Anything that rebuilds the injection snapshots changes the system prompt of every affected session at once, and each of those sessions then pays a full uncached request. One rebuild across many running sessions can use most of a usage window. These actions therefore need the user's explicit go-ahead every time:

- editing a plugin that running sessions load, where it builds, keys or caches injected text, because OpenCode watches a loaded local plugin's files and reloads the plugin when one changes.
- reloading a location or the plugins through the API.
- running `/workflow-reload`.

A reload must not misread state either. The workflow and config-reload plugins validate every field of the process state they find and replace a state of a different shape, and config-reload closes a previous build's watchers before creating its own.

## State files

The workspace root is a Git repository that tracks `AGENT-INSTRUCTIONS/` minus its links, its own `.gitignore`, and the root `AGENTS.md`. `recordRound` counts, per root, the finished session rounds that left the root changed, and a round that changed nothing does not count. On the count `commit_every_rounds` names, `commitRoot` commits with the message `Record a round of <session title>` for one round or `Record <n> rounds, the last of <session title>` for several, and the count starts again. A round crosses a plan or phase transition when the working tree adds a plan folder, archives a plan folder, adds a phase file or moves a phase file to `phases/done/`, compared with the plan tree at Git HEAD. That comparison forces the commit at once, whatever the batch count and whether the session has a role, and it finds the transition after a service restart. `/plan-new` also commits the plan folder it creates at once. The batch count lives in process state, so a restart loses only the batch progress.

`AGENT-INSTRUCTIONS/humanized.json` maps a documentation path, relative to its checkout, to the SHA-256 hashes of its humanized paragraphs, and it only grows. The plugin writes it at the end of a humanizer round, before that round's root commit, and through `/humanize`. `AGENT-INSTRUCTIONS/TOOLS/humanized` reports the recorded line ranges, and its `--prune` drops the hashes that no integration or open plan worktree holds.

The coordinator's state lives under `<workspace root>/.opencode/coordinator/`, which the root repository does not track, and the machine-wide lock registry is the one state file outside a workspace, beside the coordinator's global config. `plugins/coordinator/state.js` writes every file whole through a `<file>.tmp` sibling and a rename, and the readers validate the shape and throw on a malformed file. A missing file yields the empty default.

| File | Shape |
|---|---|
| `links.json` | `{ coordinator, linked: { sessionID: plan } }`, one orchestrator session per plan |
| `holds.json` | `{ pairs: [{ pair, leading, reason, channel, sides: [{ plan, phase, reached }] }] }` |
| `locks.json` | `{ locks: [{ resource, holder, plan, reason, since, holderSince, reminded, ancestorReminded, userTest, waiters }], yields: [{ holder, resources }] }`, one record per resource. `since` is when the resource was first locked, `holderSince` is when the holder took it, `reminded` is when the holder was last reminded, `ancestorReminded` is when its lowest active ancestor was last reminded after the holder stopped, `userTest` names the run that owns the lock, and `waiters` holds `{ holder, plan, reason, since }` in queue order. `yields` holds a refused session's marker, and its next request including one of `resources` joins that queue at the front |
| `feed/<plan>.json` | `{ pending, children, lastText }`, the pending feed of one plan |
| `sent/<plan>/full-plan.md` | The last full plan sent to the coordinator, the base of the next diff |
| `sent/<plan>/blocks.json` | The touched-files blocks sent with it |
| `user-test/<plan>.json` | `{ run, plan, worktree, holder, started, locks, n, jobs }`, one active user test per plan worktree. `holder` is the starting session and `run` is the identity that owns the locks. `jobs` is the whole queue, each job `{ story, variant, agent, id, status, slot }` with `queued`, `running`, `paused` or `done`. The merger job has no story, variant or slot. A queued job has a null id and slot |
| `<config directory>/locks.json` | The machine-wide registry beside `plugins/coordinator/config.json`, with the same shape as a workspace's `locks.json` |

`AGENT-INSTRUCTIONS/LOCAL/workspace.json` holds the integration branch, the documentation root `docs_root` and its private part `docs_private`, the root commit batch size `commit_every_rounds`, the protected worktrees no writing role may edit, the lockable resource names, the locked shell commands with their two comments, the long reminder interval `lock_reminder_minutes`, the short reminder interval `lock_reminder_short_minutes`, and `approval_gate` with its approval words, scratch directory and gated shell patterns.

`readSettings` in `plugins/shared/settings.js` validates every key. The coordinator's `config.json` beside the plugin is the machine-wide config, with the same lock keys, and `readLockConfig` validates it, with a missing file naming no machine-wide resource. A resource name may appear in only one of the two files, and building the stores refuses a duplicate with an error naming both. A missing workspace file or key, an unknown locked resource, an empty comment, an empty shell pattern, an invalid pattern, or a `..` segment in `docs_root` or `docs_private` fails the operation instead of guessing a default.

`AGENT-INSTRUCTIONS/LOCAL/user-test.json` holds `base_url`, `max_pairs`, `min_free_gib`, `settle_ms` and `locks`, and `readUserTestConfig` in `plugins/shared/settings.js` validates each key. `settle_ms` defaults to 1000 milliseconds. Every lock name must be in `workspace.json` `resources` or the machine-wide config, and the command adds `fleet`, which must be a workspace resource.

## OpenCode behavior the plugins rely on

The plugins depend on these properties of OpenCode 2.4.1:

| Property | What depends on it |
|---|---|
| A server plugin's `ctx.event.subscribe` receives events from every session on the shared service, in every directory | One coordinator plugin feeds the coordinator from every worktree |
| `session.created` carries `parentID`, `title`, `agent` and the session's `metadata`, and `session.create` accepts `metadata` | The feed maps each child to its orchestrator and reads the phase id `phase_subagent` recorded |
| `session.text.ended` carries the text of each finished assistant text block | The feed collects the orchestrators' messages and the children's reports |
| `session.execution.succeeded`, `failed` and `interrupted` mark the end of a round, and `session.idle` does not appear in the stream | The feed and the root commit run on the three execution events |
| `session.compaction.ended` names the compacted session | The compaction refresh |
| A child's finished round reaches its parent's inbox and wakes the parent, also for a child a plugin created with `session.create` | `phase_subagent` children report like built-in subagents |
| `session.execution.succeeded` and `failed` are a tester job's only results, and `interrupted` marks a turn a message cut short | The user test settles from the round-end events and keeps watching a tester whose turn was interrupted |
| A tool's `content` array accepts a `{ type: "file", uri, mime }` part | The browser screenshot returns its image to the model |
| `ctx.tool.hook("execute.before")` sees every tool call with its whole input, and throwing from it refuses the call before the permission check | The refusal of a plain implementer start and the humanizer's clean-checkout rule |
| A session's `context` event carries the tools the model may call | The workflow plugin hides the role's unused tools from that list |
| `session.create` accepts `location.directory` | A command opens its own session in the target worktree while the chat it was typed in keeps its directory |
| The terminal plugin API offers `ui.dialog.select`, `ui.dialog.prompt` and `ui.dialog.confirm`, and RPC calls take a `location` that routes them to a session's project | `/plan-new`, the plan picker and `/orchestrators` work from a terminal opened in any folder |
| `opencode session list --format json` and `opencode session export <id>` read a project's sessions from the command line | The toy run's transcript export |
| A session created with a model reference keeps its `variant`, while the configuration's root `model` drops it | The toy driver passes the model with its variant on every session it creates |

## Tests

Four Node suites test the plugins against mock OpenCode contexts. Each needs Node.js 22 or later and Git, prints one line per check and exits non-zero on a failure. `plugins/test-support/harness.mjs` holds what the suites share: the check counter, the `mockContext` builder that every suite's mock OpenCode context comes from, the session store and RPC capture, the tool and command capture, the event stream, the Git fixture and a polling wait.

```bash
npm test --prefix plugins/workflow
npm test --prefix plugins/coordinator
npm test --prefix plugins/subagent-foreground
npm test --prefix plugins/browser
```

`plugins/workflow/test/workflow.test.mjs` builds temporary workspaces and a workflow repository. It covers section selection, the `optional` and `{plan}` rules, the injection snapshot and `/workflow-reload`, the edit and `write` guard with an interpreter one-liner and a command substitution, the documentation hold, the shadow implementer's approval gate and its hidden coordination tools, the role files, `phase_new`, `/plan-new` and `/shadow-plan`, the session models and the started event, an emptied slot, the command routing with its picker and role refusals, the hotfix target, the per-role tool hiding, the humanized record with its growth and prune, the clean-checkout refusal, the `/humanize` command, the humanized check, and the root commit with its plan and phase transitions.

`plugins/coordinator/test/coordinator.test.mjs` builds a real workspace with three plans and their worktrees. It covers linking and the coordinator model, the feed and its flags, the implementer refusal and `phase_subagent`, the hold tools, the channel with its resolution-file guard, the workspace and machine-wide locks with their lowest-active-ancestor release and time-based reminders, a resource named by both stores, locked shell commands across workspaces, all-or-nothing multi-lock takes, the wait-cycle refusal and front rejoin, `lock_wait`, queue transfer, the release of a session-owned lock whose holder is gone, the `/orchestrators` actions, a reload in the middle of a round, the compaction refresh, a malformed hold file and a closed plan. It also covers the direct `/user-test` command with its toast, the user test's flat job queue, its statuses, the default and explicit pair concurrency, the independent A and B sessions, the run-owned locks and their waiter, a paused tester that frees its slot to the next queued tester, a job whose first prompt failed and returned to the queue, the error pause, `continue` with its restart recovery, `cancel`, `/tester-close`, the merger, and the memory floor for a fresh, a paused and a paused-only run.

`plugins/subagent-foreground/test/foreground.test.mjs` covers the registration, the child creation and wait, the permission check, a denied child, a failed child and continuing an open session.

`plugins/browser/test/browser.test.mjs` covers the nine visual tool registrations, the refs and annotated screenshot, ref and point actions, a failed action's answer, the upload through a file input and the file picker, the settle grace and its two quiet windows, one context per session and one Chromium per run, the origin refusal, the tester-only refusal, a cross-origin document guard, the direct close, no close on a round event, and the context and Chromium cleanup.

`setup/sample-workspace.py` stamps the agents from the filled sample slots, validates the sample `workspace.json` and `user-test.json` with the plugins' reader, and checks the user tester's generated agent: each hidden tool, its nine visual browser tools, its report write and the absence of a close tool.

`.github/workflows/ci.yml` runs the four suites on Node 22 and 24 for every push and pull request, without the submodules, which the suites do not need. It compiles `setup/setup-machine.py`, `setup/plugins.py`, `setup/setup-workspace.py`, `setup/sample-workspace.py`, `instructions/SUBAGENTS/gen_agents.py`, `toy/run.py`, `toy/drive.py`, `toy/record.py`, `toy/service.py`, `toy/settings.py`, `toy/score.py`, `toy/chart.py`, `toy/report.py` and `.github/scripts/check-links.py` with `python -m py_compile`. One job installs Node 24 and sets up a sample workspace, where Node reads the sample settings with the plugins' reader, and one checks every link and heading anchor in the tracked Markdown.
