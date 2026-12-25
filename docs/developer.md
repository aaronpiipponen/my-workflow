# Developer guide

This page describes how the plugins, the bindings map, the edit holds and the state files are built, where to change a behavior, and how the tests cover it.

## The plugins

The repository ships five plugins under `plugins/` and two submodules.

| Plugin | Entry | Responsibility |
|---|---|---|
| `workflow` | `plugins/workflow/index.js` | Injects role context, registers commands, skills and `phase_new`, hides a role's unused tools, holds edits to workflow material and to documentation, commits the workspace root |
| `coordinator` | `plugins/coordinator/index.js` | Links orchestrators, builds the feed, holds pairs, runs the channel, the workspace and machine-wide locks and the user test, registers `phase_subagent`, `/coordinator-link`, `/user-test` and `/tester-close` |
| `subagent-foreground` | `plugins/subagent-foreground/index.js` | Adds `subagent_foreground`, which waits for a child's report |
| `config-reload` | `plugins/config-reload/index.js` | Applies configuration, agent and mode file changes in a running service |
| `browser` | `plugins/browser/index.js` | Adds the browser tools and the CLI tool for user tester sessions |
| `opencode-keepalive` | submodule | Warms the prompt cache of selected models |
| `shadow-orchestrator` | submodule | The shadow session workflow |

Each plugin is a Node package with a `package.json`, an `index.js` that exports `{ id, setup }`, an optional `tui.js` that runs in the terminal, and a `test/` folder. `setup` receives the plugin's options and the services of the OpenCode process at that location. `setup/setup-machine.py` adds every local plugin to the global OpenCode configuration by absolute path and writes the config option of the four that read a local file: `bindings` for the workflow plugin, and `config` for the coordinator, the keepalive plugin and the shadow orchestrator. It adds a missing option to an entry that lacks it and never overwrites an option a user set. The terminal UI loads the same entry with a context that lacks the server services, so each `setup` returns early or registers only its terminal part.

`plugins/shared/` holds the code more than one plugin uses:

| File | Responsibility |
|---|---|
| `location.js` | Reads a session's root, branch and plan |
| `session-directory.js` | Resolves the directory of the session a terminal shows |
| `settings.js` | Reads and validates the workspace settings, the machine-wide lock config, the user-test settings and the model tables |
| `bindings.js` | Reads the governed workspaces and the delivery overrides |
| `notify.js` | Carries a command result to the workflow terminal's toast listener |
| `rpc-events.js` | Holds the `started` and `notice` schemas both RPCs declare |
| `direct-tool.js` | Builds a direct tool with `codemode: false` and a `{ content }` result |
| `session.js` | Reads a child's last round and authorizes it |
| `browser-close.js` | Lets the coordinator close a tester's context and a run's Chromium |

Each plugin imports its own files and `plugins/shared/`, and no plugin imports another plugin's folder.

`plugins/test-support/harness.mjs` sits outside every plugin and holds what the five suites share: the check counter, the `mockContext` builder that the workflow, coordinator, browser and subagent-foreground suites take their mock OpenCode context from, the tool and command captures, the session store, the RPC capture, the event stream, the Git fixture and a polling wait.

The two submodules are separate repositories, and CI runs their suites in a separate job with the submodules checked out.

### workflow

`setup` in `plugins/workflow/index.js` registers two session hooks.

- A `context` hook resolves the session’s directory and reads the bindings. On the first request for its session, directory, agent and role key, it hides the role’s unused tools and appends each role’s text to the system prompt. It then snapshots the assembled system text and the tool definitions, with the description and input schema for each tool, as they stand after hiding. On every following request, it restores the snapshot in place of the system text and tool list. It returns without hiding or appending again.
- A `permission` evaluate hook refuses a `user-tester` or `user-report-merger` subagent and applies the shadow implementer's approval gate. It also holds two kinds of write:
  - An edit to workflow material waits until the `my-workflow` skill is loaded.
  - A documentation edit or write, or a shell write under the documentation root, waits until the `documentation-style` skill is loaded (unless the role's injected rules already carry the guide's page-writing section) and `AGENT-INSTRUCTIONS/TOOLS/humanized` has run.

A `prompt` session hook records that approval. An `execute.before` tool hook refuses a `document-humanizer` start on a dirty checkout.

A command transform registers `/plan` and `/release` from `commands/` and adds `/workflow-reload`, `/approval-cancel` and `/humanize` itself. A skill transform registers every `skills/<id>/SKILL.md` with the text of the shared file its `source` names. An event subscription commits the workspace root in batches of finished session rounds, forces a commit when a plan or phase transition crosses it, and, when a humanizer round ends, records the paragraphs of the Markdown it changed.

`roleOf` reads a session's role from the plugin storage, where `setRole` writes it, and otherwise from the session's metadata: `shadowWorkingSession` gives `shadow-implementer` to the session `/shadow-register` runs in, and `shadowOrchestrator` gives `shadow-orchestrator` to the session the shadow-orchestrator plugin registers. The `prompt` hook ignores a prompt that carries metadata, as the wakes and start messages a plugin sends do, and for a shadow implementer it stores `approval/<sessionID>` when `approves` finds an approval word in the text and removes it otherwise. `gateRefusal` walks from the session through its ancestors to the first shadow implementer and, while that session has no stored approval, refuses an edit outside the scratch directory and a shell command one of the gate's patterns matches.

`notify` emits the `notice` RPC event, which the terminal showing that session turns into a toast, and every user command reports its result through it, so a failed command is a toast and not a thrown error.

`plugins/workflow/shell-writes.js` holds the shell-command detector. `writesPath` reads a command the way the shell would, through quoted text, a heredoc body and a `$( )` or backtick substitution, and `runsHumanized` recognizes a command that runs the humanizer tool. The plugin uses them for its shell write guard and its documentation hold.

`phase_new` is a direct tool (`codemode: false`) with the input `plan`, `id`, `title` and the optional `kind` (`product` or `experiment`). It renders `AGENT-INSTRUCTIONS/PLANNING/phase-template.md` into `AGENT-INSTRUCTIONS/PLANS/<plan>/phases/<id>-<slug>.md`, asks the edit permission for that file, and refuses a missing plan folder, a plan or id that is not one path segment, an empty title slug and a target that exists.

The command routing lives in `commandTarget` and `startSession`. A command in a plan's worktree runs in its session. A command in the root or the integration worktree creates a session in the target worktree with the source session's agent and the model `LOCAL/models.json` names for the role, then records the role with `setRole`. `renderCommand` strips HTML comments from the command body through `stripComments`, then places a command's arguments at `$ARGUMENTS`, or appends them when the body names no place. The command file passes as the third argument, and `startSession` carries it to the call.

`plugins/workflow/workspace.js` lists the plans and creates a plan's branch, worktree and starting files for `/plan-new` and `/shadow-plan`, reading the integration branch through `readSettings`. `createPlan` refuses a branch that exists before it creates anything, and removes the worktree and branch it created when the workspace setup fails, then throws an error that reports the setup failure. A plan starts from `PLANNING/plan-templates/`, a shadow plan from its `shadow/` folder, and a shadow plan's `scope.md` receives the workspace's `LOCAL/shadow-scope.md` when that slot is not empty.

`plugins/workflow/rpc.js` and `plugins/workflow/tui.js` hold the terminal side: the `planNew` method, the `/plan-new` and `/shadow-plan` dialogs, the plan picker, the move to the created session and the notice toasts. The exported helpers, among them `splitSections`, `selectSections`, `entriesFor`, `renderPhase`, `renderCommand`, `stripComments`, `isPathPrefix`, `isWorkflowPath`, `workflowWorkspace`, `hiddenBuildTools` and `commitRoot` in `plugins/workflow/index.js`, and `planOf`, `branchOf` and `rootOf` in `plugins/shared/location.js`, are what the test suite calls directly.

`plugins/workflow/humanized.js` splits a Markdown file into paragraphs, hashes a paragraph with every line's trailing whitespace trimmed, reports the line ranges whose hash a record holds, and reads and writes the record at `<workspace root>/AGENT-INSTRUCTIONS/humanized.json`. At the end of a humanizer round it records every paragraph of the changed and added Markdown files from `git status` that lie under `docs_root`, records a rename under its destination and leaves the source's entry in place. A normal round never removes a hash or a key.

`--prune` drops every hash that no integration or open plan worktree holds, and a key whose hashes are all gone. `AGENT-INSTRUCTIONS/TOOLS/humanized` uses the module to print one readable line per file, the humanized line ranges of a named file, with `--json` those ranges as JSON, and with `--check` the files under the documentation root outside `docs_private` that are not fully humanized, exiting non-zero on one. `--prune` refuses when the integration worktree is missing.

### coordinator

| File | Responsibility |
|---|---|
| `index.js` | The link command, the tool wiring, the event feed and the RPC methods |
| `feed.js` | The link snapshot, the plan diff, the touched-files blocks and the report summaries |
| `holds.js` | Reading, validating and writing the hold pairs and their channel state, the arming checks and their recorded refusals, and the status-change check of a `coding-done` side |
| `locks.js` | The workspace and machine-wide lock stores, their queues, the wait-graph check and the yield markers |
| `plans.js` | Reading a plan folder, its status table and its review debt |
| `user-test.js` | Reading a run's state, its queue, the free tester slots and a plan's user story suite |
| `user-test-driver.js` | Driving one run: the base URL probe, its configured locks and the locks a force start moves from the starting session, tester sessions, settlements, merger and queue |
| `state.js` | Reading and writing the coordinator's JSON state files |
| `inbox.js` | Reading and writing one plan's pending feed |
| `reminders.js` | The time-based lock reminders and the lowest active ancestor |
| `rpc.js`, `tui.js` | The `/orchestrators` dialog, the notice toasts and opening the coordinator |

The server plugin registers the `coordinator-link`, `user-test` and `tester-close` commands and the tools `hold_arm`, `hold_release`, `channel_open`, `channel_send`, `channel_notify`, `channel_close`, `lock_take`, `lock_request`, `lock_wait`, `lock_release` and `lock_list`, and subscribes to `session.created`, `session.text.ended`, `session.compaction.ended` and the three round-end events.

`phase_subagent` is registered only in a plan's worktree. The RPC exposes the `orchestrators` and `orchestratorAction` methods and the `started` and `notice` events.

`plugins/coordinator/user-test-driver.js` holds the queue driver that `/user-test`, `continue`, `cancel` and `/tester-close` call. Its five process-global maps live on the process, not the module, so a reloaded module continues a run the previous load started: the driving set, the round-end waiters, the round counts, the resumed-round marks and the advance waiters.

The coordinator's hold, channel and lock tools and the browser's tester tools and CLI tool are built with `directTool` from `plugins/shared/direct-tool.js`, which sets `codemode: false`, requires every declared property and returns the result as `content`.

`phase_subagent` starts the `phase-implementer` of the phase id it receives. A plan session and a release session may call it. It refuses:

- a phase the status table does not list,
- a phase that is not `active`,
- a phase a hold covers, and any phase of a plan with a `coding-done` side in an armed pair.

Otherwise it creates the child with `metadata.phase`, writes the implementer's prompt itself and records `IMPLEMENTER STARTED` in the feed.

A release session starts the merge-resolution implementer through `phase_subagent` with phase `MR`, so the hold check and the active check apply as they do for any phase, and the release session consumes the implementer's verification receipt and the advancer's review verdict.

A plain subagent start of an implementer in a plan is refused by the `execute.before` hook, and so is a follow-up to a session without a recorded phase. A release session in a plan's worktree may start a plain implementer on the user's word to fix a reported defect before closure. That plain path serves a defect fix with no phase. The merge-resolution pass does not use it.

`hold_release` refuses a pair whose channel is open, because only the leader closes an open channel with `channel_close`. `lock_wait` counts a lock held by the calling session or one of its ancestors as held, so a queue entry for that lock is no real wait.

The `execute.before` hook also refuses a shell command whose pattern a workspace or machine-wide lock guards until the session or an ancestor holds that lock.

`/coordinator-link`, `/user-test` and `/tester-close` are registered by the plugin itself, without a command file. They report their result through the workflow RPC's `notice` channel, which the terminal already shows as a toast, with the coordinator RPC's `notice` event as fallback.

The `/user-test` command runs the queue service directly, without a model tool. It resolves the `user-tester` and `user-report-merger` agents and asks for no subagent permission, because the workflow plugin refuses every agent's start of a user tester or report merger. The command takes an optional story pair count, the `force` or `force N` form, `continue` or `cancel`. The `force` forms move the configured locks that the starting session holds into the run. Before a browser user test starts or continues, the command probes the configured base URL with a three-second timeout and refuses, naming the address, when the address does not answer with an ok response.

The coordinator's behavior, its feed, its holds, the channel and the lock rules belong to [Coordination](/docs/technical/coordination.md). The user test's queue, statuses, browser handoff and report flow belong to [User tests](/docs/technical/user-tests.md).

### subagent-foreground and config-reload

`subagent_foreground` resolves the child agent by id or display name, asks the permission service for the subagent action with the child id, creates or continues the child session, sends the prompt and waits for the child to go idle. A continued session is switched to the named agent when it holds another. The tool passes no model, so the agent's configured model and variant apply. It returns the child's final text and session id, or throws the child's own error. It imports `lastRound`, `assistantText`, `errorText`, `resolveAgent` and `assertSubagentAllowed` from `plugins/shared/session.js`, which the coordinator's channel and user test use too, and it is registered only where the permission service is available.

`config-reload` watches the global configuration directory, `$XDG_CONFIG_HOME/opencode` or `~/.config/opencode`: the files `opencode.json`, `opencode.jsonc` and `config.json`, and the `agent`, `agents`, `mode` and `modes` directories. A `.tmp` file of a watched name counts, because a writer renames its temporary file into place. It watches no workspace, so a workspace's `.opencode/agents` files are outside its watcher surface. On a configuration-file event it reloads the provider and model services of every live location. On an agent or mode event it reloads the agent service. A session with a context snapshot restores its frozen system text and tool definitions across an agent service reload. The rebuilt agent registry therefore reaches such a session only through `/workflow-reload` or a fresh session. A burst is debounced for 500 ms and delayed at most 5000 ms past its first event.

Its process state is reused only when the version, the `contexts` set, the `watchers` array, the `pending` object and its `config` boolean all match. Any other shape closes the previous watchers and builds fresh state. `setup` returns early in the terminal UI, which has no provider, model or agent services.

### browser

`plugins/browser/fleet.js` owns `BrowserFleet`: one Chromium process per user-test run, started on first use, one context per tester session ID, and a `context.route` guard that aborts a document navigation outside the base URL's origin. A context opens with no stored state and loads the base address, which must be an HTTP or HTTPS address. The coordinator closes a run's contexts and its Chromium together when the run finishes, is cancelled or fails. A paused tester leaves its context open, and the coordinator closes a done tester's context.

`plugins/browser/index.js` registers the visual tester tools `tester_browser_navigate`, `tester_browser_screenshot`, `tester_browser_text`, `tester_browser_click`, `tester_browser_type`, `tester_browser_upload`, `tester_browser_key`, `tester_browser_scroll` and `tester_browser_back`, and the CLI tool `tester_cli`. It refuses every session whose agent is not `user-tester`.

The plugin reads `LOCAL/user-test.json` for the base URL, the settle grace, the CLI command list and its timeout. It reads the session's `userTestRun` and `userTestContext` metadata for the run and the story's context files.

The base URL is optional. Without it the browser tools refuse and `tester_cli` is the only product tool. `tester_cli` runs one exact command from the configured list in the plan worktree and turns a non-zero exit, a timeout or an oversized output into the command's result. The run that starts a tester and owns its browser is described in [User tests](/docs/technical/user-tests.md).

A snapshot lists every interactive element the page paints, not the elements a closed panel or a clipped container hides, capped at 80, each with a stable ref. The snapshot reports how many elements the cap left out. The annotated screenshot draws the refs of the elements inside the viewport, and the element list marks an element outside it as off-screen. Click and type act on a ref or a viewport point, and `tester_browser_upload` puts one of the story's context files into the file input named by a ref, or into the control that opens the file picker. Scroll takes an optional amount, and its default is 600 pixels.

Every page-changing action waits the `settle_ms` grace, then a network-quiet window of 300 ms capped at 3500 ms, then a DOM-quiet window of 150 ms capped at 1000 ms, before it returns its snapshot.

A click or type that does not land returns the reason and the element list instead of a tool error. `tester_browser_screenshot` returns the annotated image as a `file` content part with a data URI, so the image reaches the model. The plugin subscribes to no session event, because the coordinator owns every close. It closes every context and the Chromium process when the plugin unloads. Playwright is imported on the first browser call, so a machine without it loads the other plugins.

`plugins/browser/test/browser.test.mjs` covers the browser and CLI tool registrations, the visual refs, the annotated screenshot, ref and point actions, a failed action's actionable answer, an upload through a file input and through the file picker, the settle grace and its two quiet windows, one Chromium per run and one context per session, the origin refusal, the tester-only rule, the cross-origin document guard, the direct close, no close on a round event, the CLI command list and the missing base URL, and the context and Chromium cleanup against a fake browser.

## The bindings map

`plugins/workflow/bindings.default.json` decides which shared text reaches each agent and each workflow role. `plugins/workflow/bindings.json` is the machine's own file: it lists the governed workspaces and may hold `agents` and `roles` overrides. `setup/setup-machine.py` creates it from `bindings.example.json` when it is absent. The plugin reads both files on each change. A workspace registered while the service runs takes effect on its next request for a session without a context snapshot. A session with a snapshot restores its frozen system text and tool definitions on every following request. That state lasts until `/workflow-reload` drops the snapshot or the session changes directory, agent or role into a different key.

![Two binding files are reread when one changes and merge into the entries and sections a session receives. On its first request, a session snapshots the assembled system text and tool definitions, and every following request restores the snapshot. A reload drops one session's snapshots.](/docs/assets/diagrams/injection-path.svg)

A local `agents.<name>` or `roles.<name>` list replaces the default list for that name wholesale. It can also add a name the default map does not have. The merge is per name, not per entry.

An entry names a file and optionally its sections:

```json
{
  "file": "AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md",
  "sections": ["0", "0a", "3a", "4"]
}
```

A section is selected by its number, such as `"3a"`, or by its heading title, such as `"Code documentation"`. `selectSections` returns the preamble plus the requested sections in the order asked for, and an unknown section fails loudly. A missing file fails the request unless the entry is `optional`. A whitespace-only file injects nothing, even without `optional`, because an empty slot is one the workspace does not use. A path containing `{plan}` resolves to the session's plan, which `planOf` reads from the worktree's branch, and a session whose branch has no plan folder, such as a release in the integration worktree, skips those entries.

`entriesFor` returns the `*` entries first, then the agent's entries, then the role's entries when the session runs `/plan` or `/release` or is a shadow implementer or shadow orchestrator. An entry an earlier list already names with the same sections is delivered once.

`loadEntry` strips HTML comments from the file text before the whitespace check and section selection. `skillContent` strips the skill body and the source file text before joining. Each injected part is marked with `<!-- role-context: <path> -->`, and a skill carries its `skill-source` marker, because each strip runs before its marker is added.

`sessionModel` in `plugins/shared/settings.js` resolves `sessions[role]`, then `sessions.default`. `_assignment_for` in `instructions/SUBAGENTS/gen_agents.py` resolves the named agent entry, then the table's `default`. A missing named entry with no `default` entry fails naming the role or agent.

`_strip_comments` in `instructions/SUBAGENTS/gen_agents.py` runs in `render_opencode`, after `_apply_partials`. Partial markers expand first, so comments inside an expanded partial are stripped along with the rest. The `_gen_note` comment joins the stamped file after the strip.

The generator also writes a JavaScript copy of the same implementation to `plugins/shared/strip-comments.js`, and the workflow plugin imports that generated copy. `gen_agents.py --check` fails when the committed copy is stale.

`agent_body` in `toy/profile.py` mirrors this order after partial expansion, so `verify_agent_body` can compare the built body with the stamped file. `toy/profile.py` reads its workspace roots and plans, scratch directory, local bindings file and probe model from `toy/profile.json`. The tracked `toy/profile.example.json` holds those values with placeholders.

`roles.plan` carries the plan orchestrator's procedure from `instructions/PLANNING/PLAN-ORCHESTRATOR.md`, and `commands/plan.md` holds the trigger that starts the session. `roles.shadow-orchestrator` carries `instructions/PLANNING/SHADOW.md`.

The scoring rules are section 9 of `instructions/PLANNING/PLAN-AUTHORING-SCOPING.md`. `roles.plan` receives the whole file, and `agents.phase-advancer` and `roles.release` receive that section, because each of them marks phases `done`. `instructions/TOOLS/review-debt` reads the workspaces through `readWorkspaces`, their plans through `listPlans` and each debt line through `reviewDebt` in `plugins/coordinator/plans.js`, which throws when the line holds anything but a whole number.

`AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py` renders each source's `write`, `shell`, `external`, `delegates`, `deny-tools` and `allow-tools` front matter into the generated agent. A source with `deny-tools` gets a `tools: false` entry for each named tool, which hides it from the agent's tool list. The family names `tester_browser_*`, `hold`, `channel` and `phase` come from `instructions/SUBAGENTS/tool-groups.json`, which the generator, the workflow plugin and the sample-workspace check all read, and the generator expands `tester_browser_*` to the visual tools and `tester_cli`. Every role with a `deny-tools` list also hides `execute` and denies its `execute` permission, so Code Mode cannot reach the hidden tools.

The user tester hides the file, web, skill, subagent, coordinator, lock, planning, shell, built-in browser and Code Mode tools, reaches the visual `tester_browser_*` tools and `tester_cli` through `allow-tools`, and writes only its report files.

Its `browser` permission deny rule removes the built-in browser catalog, and it is the only role that denies it. The workflow plugin’s context hook reads the generated `tools:` list when it creates the snapshot. It deletes each listed name from `event.tools`, because OpenCode does not hide plugin tools from the direct list. A change to a stamped `tools:` list reaches sessions opened after the change, which snapshot the changed list on their first request.

The same hook applies a role split to a build session, which has no source file to stamp. The hidden-tool sets for each build role live in `plugins/workflow/index.js`:

- A root session loses the hold, channel and planning tools and Code Mode.
- A release session loses the hold and channel tools and Code Mode, and keeps the planning tools for the merge-resolution pass. It starts the merge-resolution implementer through `phase_subagent`, and the advancer for that pass starts plainly in the background.
- A plan orchestrator loses the hold tools and Code Mode.
- A shadow orchestrator loses the hold, channel and `phase_subagent` tools and Code Mode, and has `phase_new`, which it uses to detail its S1 phase.
- A shadow implementer loses the same tools as the root session.
- Every non-tester loses the visual browser tools and `tester_cli`.

The context snapshot holds the assembled system text and the tool definitions after hiding. Each tool definition holds the description and input schema for that tool. The injection snapshot holds the built role text. Both snapshots are built once per key and reused byte for byte, so the model’s read cache holds.

`/workflow-reload` reloads the shared skill registry for every session. After that reload succeeds, it drops only the invoking session’s injection and context snapshots. The snapshots live in process state. They survive a plugin reload when their shape validates as maps.

### Reloads

Anything that drops a session’s snapshots forces a rebuild on its following request. The session rebuilds its assembled system text and tool definitions and pays a full uncached request. A drop across many running sessions can use most of a usage window. These actions therefore need the user’s explicit go-ahead every time:

- editing a plugin that running sessions load in a way that drops the adopted snapshot maps, because OpenCode watches a loaded local plugin's files and reloads the plugin when one changes.
- reloading a location or the plugins through the API in a way that drops the adopted snapshot maps.
- running `/workflow-reload`.

A reload must not misread state either. The workflow plugin adopts the injection, context, commit and round maps whenever they validate as maps, even across a `STATE_VERSION` change. The assembled text of a running session must not change mid-session.

A change to that text invalidates the session’s whole prompt cache. A rebuild therefore happens only through a snapshot drop, a different key from a directory, agent or role change, or a fresh session.

The role, skill and humanized-run sets are adopted only when `STATE_VERSION` matches. Config-reload reuses a state only when its version and every field validate. It closes the previous build’s watchers before it builds another.

## Edit holds and the workflow workspace

![A write to workflow material waits for the my-workflow skill, and a write under the documentation root waits for one humanized run and for the documentation-style skill unless the role's injected rules already carry the guide's page-writing section. PLANS/, USER-STORIES/, files Git ignores and the document-humanizer agent are exempt.](/docs/assets/diagrams/edit-holds.svg)

`workflowWorkspace` decides whether a checkout runs as the workflow's own workspace. It returns the checkout's parent when that directory holds `project.git` and the checkout's Git common directory is that repository, and the checkout's own path otherwise. The parent holds the workspace root, the bare repository and one worktree per plan.

`isWorkflowPath` decides what counts as workflow material. It covers the workspace's own `AGENTS.md` and its `AGENT-INSTRUCTIONS/` outside `PLANS/` and `USER-STORIES/`, and every file of the workflow workspace that Git does not ignore. `PLANS/`, `USER-STORIES/` and an ignored file are not held. An edit or a write to a held path waits until the session has loaded the `my-workflow` skill.

The documentation hold covers every file under `docs_root`. An edit or write there waits until the session has loaded the `documentation-style` skill and has run `AGENT-INSTRUCTIONS/TOOLS/humanized` at least once. The hold accepts the tool run directly and through `node`, `bash` or `sh`.

A role whose injected rules already carry the guide's page-writing section needs only the humanized run. The `document-humanizer` agent is exempt, so its pass can rewrite the pages it was started on.

A shell command that writes an instruction file or a file under the workflow checkout's `instructions/` tree is refused outright. The guard judges the write target rather than any instruction path the command mentions. A write target is a redirection, `tee`, or the destination or operand of a writing command, in the command segment that writes. The guard also checks the body of a `$( )` or backtick substitution and an interpreter one-liner that names a writing call.

A command that only mentions an instruction path is allowed, and a write into `PLANS/` or `USER-STORIES/` is allowed. The documentation hold also covers a shell write under the documentation root.

`setup/setup-workspace.py --check` catches what the guard cannot see, such as a regular file where setup wrote a link. The shell guard covers the instruction tree and the documentation root, and the edit guard covers every write target the tools name.

## State files

The workspace root is a Git repository that tracks `AGENT-INSTRUCTIONS/` minus its links and ignored files, its own `.gitignore`, and the root `AGENTS.md`. `recordRound` counts, per root, the finished session rounds that left the root changed, and a round that changed nothing does not count. On the count `commit_every_rounds` names, `commitRoot` commits with the message `Record a round of <session title>` for one round or `Record <n> rounds, the last of <session title>` for several, and the count starts again.

A round crosses a plan or phase transition when the working tree adds a plan folder, archives a plan folder, adds a phase file or moves a phase file to `phases/done/`, compared with the plan tree at Git HEAD. That comparison forces the commit at once, whatever the batch count and whether the session has a role, and it finds the transition after a service restart. The message then carries the transition names in parentheses, such as `(plan creation)` or `(phase compaction)`. `/plan-new` also commits the plan folder it creates at once.

The batch count lives in process state, so a restart loses only the batch progress.

`AGENT-INSTRUCTIONS/humanized.json` maps a documentation path, relative to its checkout, to the SHA-256 hashes of its humanized paragraphs. The plugin writes it at the end of a humanizer round, before that round's root commit, and through `/humanize`. `AGENT-INSTRUCTIONS/TOOLS/humanized` reports the recorded line ranges, and its `--prune` drops the hashes and the keys that no integration or open plan worktree holds.

The coordinator's state lives under `<workspace root>/.opencode/coordinator/`, which the root repository does not track, and the machine-wide lock registry is the one state file outside a workspace, beside the coordinator's global config. `plugins/coordinator/state.js` writes every file whole through a `<file>.tmp` sibling and a rename, and the readers validate the shape and throw on a malformed file. A missing file yields the empty default.

| File | Shape |
|---|---|
| `links.json` | `{ coordinator, linked: { sessionID: plan } }`, one orchestrator session per plan |
| `holds.json` | `{ pairs: [{ pair, leading, reason, channel, sides: [{ plan, phase, reached }] }] }`. A `coding-done` side has `phase: null` and a `snapshot` of its status table |
| `refused.json` | `{ <verdict>: { tables, reason } }`, each arming refusal with both plans' status tables |
| `locks.json` | `{ locks: [{ resource, holder, plan, reason, since, holderSince, reminded, ancestorReminded, woken, userTest, waiters }], yields: [{ holder, resources }] }`, one record per resource. `since` is when the resource was first locked, `holderSince` is when the holder took it, `reminded` is when the holder was last reminded, `ancestorReminded` is when its lowest active ancestor was last reminded after the holder stopped, `woken` is when the stopped holder and its root were woken about the lock, which happens once per holding, `userTest` names the run that owns the lock, and `waiters` holds `{ holder, plan, reason, since }` in queue order. `yields` holds a refused session's marker, and its next request including one of `resources` joins that queue at the front |
| `feed/<plan>.json` | `{ pending, children, lastText }`, the pending feed of one plan |
| `sent/<plan>/full-plan.md` | The last full plan sent to the coordinator, the base of the next diff |
| `sent/<plan>/blocks.json` | The touched-files blocks sent with it |
| `user-test/<plan>.failure.json` | `{ at, message }`, why the last `/user-test` command of a plan worktree failed. The command reports a failure only as a notice, so the toy driver reads this file. The next `/user-test` start clears it. A failure from a session outside a workspace, or in a workspace with no plan, reaches the notice and writes no failure file |
| `user-test/<plan>.json` | `{ run, plan, worktree, holder, started, locks, n, jobs }`, one active user test per plan worktree. `holder` is the starting session and `run` is the identity that owns the locks. `jobs` is the whole queue, each job `{ story, variant, agent, id, status, slot }` with `queued`, `running`, `paused` or `done`. The merger job has no story, variant or slot, and its id is null until it runs. A queued tester job has a null id and a null slot |
| `<config directory>/locks.json` | The machine-wide registry beside `plugins/coordinator/config.json`, with the same shape as a workspace's `locks.json` |

`AGENT-INSTRUCTIONS/LOCAL/workspace.json` holds the integration branch, the documentation root `docs_root` and the nested documentation root `docs_private`, the root commit batch size `commit_every_rounds`, the lockable resource names `resources`, the locked shell commands `locked_commands` with their two comments, the long reminder interval `lock_reminder_minutes`, the short reminder interval `lock_reminder_short_minutes`, and `approval_gate` with its approval words, scratch directory and gated shell patterns.

`readSettings` in `plugins/shared/settings.js` validates the keys it reads: `integration`, `docs_root` and `docs_private` (relative to the checkout, without a `..` segment, with `docs_private` inside `docs_root`), the lock settings, `commit_every_rounds` and `approval_gate`. A missing `locked_commands` names no locked command. A missing `resources`, `integration`, `docs_root`, `docs_private`, `commit_every_rounds` or `approval_gate`, an unknown locked resource, an empty comment, an empty shell pattern, an invalid pattern, a missing workspace file, or a `..` segment in `docs_root` or `docs_private` fails the operation instead of guessing a default.

`protected_worktrees` is not read here: `gen_agents.py` turns each name into a deny rule in the stamped agent files, and a workspace without the key protects none.

The coordinator's `config.json` beside the plugin is the machine-wide config, with the same lock keys, and `readLockConfig` validates it. A missing file names no machine-wide resource and uses the default intervals. A resource name may appear in only one of the two files, and building the stores refuses a duplicate with an error naming both.

`AGENT-INSTRUCTIONS/LOCAL/user-test.json` holds `base_url`, `max_pairs`, `min_free_gib`, `settle_ms`, `locks`, `cli` and `cli_timeout_ms`, and `readUserTestConfig` in `plugins/shared/settings.js` validates each key:

- `base_url` is optional, and a file without it runs CLI checks only.
- `settle_ms` defaults to 1000 milliseconds and accepts 0 to 10000.
- `cli` defaults to an empty list, and `cli_timeout_ms` defaults to 120000 and accepts a whole number above 0.
- Every lock name must be in `workspace.json` `resources` or the machine-wide config, and the run takes exactly the names the list holds.

## OpenCode behavior the plugins rely on

The plugins depend on these properties of OpenCode:

| Property | What depends on it |
|---|---|
| A server plugin's `ctx.event.subscribe` receives events from every session on the shared service, in every directory | One coordinator plugin feeds the coordinator from every worktree |
| `session.created` carries `parentID`, `title`, `agent` and the session's `metadata`, and `session.create` accepts `metadata` | The feed maps each child to its orchestrator and reads the phase id `phase_subagent` recorded |
| `session.text.ended` carries the text of each finished assistant text block | The feed collects the orchestrators' messages and the children's reports |
| `session.execution.succeeded`, `failed` and `interrupted` mark the end of a round, and `session.idle` does not appear in the stream | The feed and the root commit run on the three execution events |
| `session.compaction.ended` names the compacted session | The compaction refresh |
| A child's finished round reaches its parent's inbox and wakes the parent, also for a child a plugin created with `session.create` | `phase_subagent` children report like built-in subagents |
| `session.execution.succeeded` and `failed` are a tester job's only results, and `interrupted` marks a turn a message cut short | The user test settles from the round-end events and continues to watch a tester whose turn was interrupted |
| A tool's `content` array accepts a `{ type: "file", uri, mime }` part | The browser screenshot returns its image to the model |
| `ctx.tool.hook("execute.before")` sees every tool call with its whole input, and throwing from it refuses the call before the permission check | The refusal of a plain implementer start and the humanizer's rule that the checkout has no changes |
| A session’s `context` event carries the tools the model may call | The workflow plugin hides the role’s unused tools when it creates the snapshot. On following requests it restores the snapshotted definitions |
| `session.create` accepts `location.directory` | A command opens its own session in the target worktree while the chat it was typed in retains its directory |
| The terminal plugin API offers `ui.dialog.select` and `ui.dialog.prompt`, and RPC calls take a `location` that routes them to a session's project | `/plan-new`, the plan picker and `/orchestrators` work from a terminal opened in any folder |
| `opencode session list --format json` and `opencode session export <id>` read a project's sessions from the command line | The toy run's transcript export |
| A session created with a model reference retains its `variant`, while the configuration's root `model` drops it | The toy driver passes the model with its variant on every session it creates |

## Tests

Five Node suites test the local plugins against mock OpenCode contexts. Each needs Node.js 22 or above, the workflow and coordinator suites also need Git, and each exits non-zero on a failure. The workflow suite runs its five files through `node --test`. The coordinator, subagent-foreground, browser and config-reload suites run one file each and print one line per check.

```bash
npm test --prefix plugins/workflow
npm test --prefix plugins/coordinator
npm test --prefix plugins/subagent-foreground
npm test --prefix plugins/browser
npm test --prefix plugins/config-reload
```

`plugins/workflow/test/` holds five files and their shared `fixtures.mjs`:

- `delivery-context.test.mjs` covers section selection, the `optional` and `{plan}` rules, the injection snapshot and `/workflow-reload`, the context snapshot across a rebuilt core assembly, the per-role tool hiding with the shadow orchestrator's `phase_new` and the shadow implementer's hidden coordination tools, the workspace registration, an emptied slot, and the hold on workflow material.
- `approval.test.mjs` covers the shadow implementer's approval gate and the refusal of a user tester or report merger subagent start.
- `documentation.test.mjs` covers the humanizer's empty-checkout start, the documentation hold, the humanized record with its growth and prune, the `/humanize` command, the humanized check and a partial style-guide carry.
- `commands.test.mjs` covers `phase_new`, `/plan`, `/release`, `/shadow-plan`, the session models and the started event, the command routing with its picker and role refusals, and the hotfix target.
- `commits.test.mjs` covers the root round commits and the forced plan and phase transition commits.

`plugins/coordinator/test/coordinator.test.mjs` builds a real workspace with three plans and their worktrees. It covers the order of the review debt overview, linking and the coordinator model, the feed and its flags, the implementer refusal and `phase_subagent`, the hold tools, the channel with its resolution-file guard, the workspace and machine-wide locks with their lowest-active-ancestor release and time-based reminders, a resource named by both stores, locked shell commands across workspaces, all-or-nothing multi-lock takes, the wait-cycle refusal and front rejoin, `lock_wait`, queue transfer, the release of a session-owned lock whose holder is gone, the `/orchestrators` actions, a reload in the middle of a round, the compaction refresh, a malformed hold file and a closed plan.

It also covers the user test:

- the direct `/user-test` command with its toast,
- the flat job queue, its statuses, the exact configured locks including a run that lists none, and the tester prompt with an optional base URL and a configured CLI list,
- the default and explicit pair concurrency and the independent A and B sessions,
- the run-owned locks and their waiter,
- a paused tester that frees its slot to the next queued tester, a job whose first prompt failed and returned to the queue, and the error pause,
- `continue` with its restart recovery, `cancel`, `/tester-close` and the merger,
- the memory floor for a fresh, a paused and a paused-only run.

The force checks prove three things. A force start takes only the requesting session's locks and names them in the start toast. A force start with a lock held by another session or by another run refuses and transfers nothing. A release attempt against a transferred run lock refuses and changes nothing.

`plugins/subagent-foreground/test/foreground.test.mjs` covers the registration, the child creation and wait, the permission check, a denied child, a failed child and continuing an open session.

`plugins/browser/test/browser.test.mjs` covers the browser and CLI tool registrations, the refs and annotated screenshot, ref and point actions, a failed action's answer, the upload through a file input and the file picker, the settle grace and its two quiet windows, one context per session and one Chromium per run, the origin refusal, the tester-only refusal, a cross-origin document guard, the direct close, no close on a round event, the CLI command list and the missing base URL, and the context and Chromium cleanup.

`plugins/config-reload/test/config-reload.test.mjs` runs three checks: a same-version setup that reuses its state and watchers, a version change that closes the old watchers and starts fresh, and a config change that reloads the provider and model services while an agent file also reloads the agent service.

`setup/sample-workspace.py` stamps the agents from the filled sample slots, validates the sample `workspace.json` and `user-test.json` with the plugins' reader, and checks the generated user tester, user-story writer and report merger: the tester's hidden tools, its visual browser tools and `tester_cli`, its report write and the absence of a close tool, the writer's suite write and the merger's report write. It registers the temporary workspace through the `WORKFLOW_BINDINGS` environment variable, which names a temporary registry file, so the live `bindings.json` is not changed.

`.github/workflows/ci.yml` runs for every push and pull request. It has these jobs:

- `plugin-tests` checks out the repository without the submodules, sets up Node 22 and 24, and runs the workflow, coordinator, subagent-foreground, browser and config-reload plugin suites.
- `submodule-plugin-tests` checks out the repository and its submodules, sets up Node 22 and 24, and runs the opencode-keepalive and shadow-orchestrator plugin suites.
- `Workspace setup and generated agents` checks out the repository without the submodules, sets up Python 3.12 and Node 24, and sets up a sample workspace and checks it, where Node reads the sample settings with the plugins' reader.
- `Documentation links` checks out the repository without the submodules, sets up Python 3.12, and checks every link and heading anchor in the tracked Markdown.
- `Python checks` is described next.

The `Python checks` job checks out the repository without the submodules and sets up Python 3.12. It compiles these files with `python -m py_compile`:

- `setup/setup-machine.py`, `setup/plugins.py`, `setup/setup-workspace.py`, `setup/sample-workspace.py` and `instructions/SUBAGENTS/gen_agents.py`
- `toy/run.py`, `toy/salvage.py`, `toy/drive.py`, `toy/record.py`, `toy/service.py`, `toy/settings.py`, `toy/score.py`, `toy/chart.py`, `toy/report.py`, `toy/profile.py`, `toy/refresh_seed.py` and `toy/judge_live.py`
- `toy/analysis/source.py`, `toy/analysis/normalize.py`, `toy/analysis/analyze.py` and `toy/analysis/build.py`
- `.github/scripts/check-links.py`

It then runs the seed refresh tests in `toy/test_refresh_seed.py`, the toy harness tests in `toy/test_harness.py`, and the analysis tests in `toy/analysis/test_analysis.py`. The live judge helper is `toy/judge_live.py`, and its physics path runs the Node page driver `toy/judge-live.mjs`.
