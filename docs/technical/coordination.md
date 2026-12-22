# Coordination

The coordinator follows the linked plan orchestrators, holds two plans before their work collides, and lets them settle the overlap through a channel.

## What the coordinator is

The coordinator is one long-lived session in the workspace root, on its own `coordinator` agent and the model under `sessions.coordinator` in `LOCAL/models.json`. Its rules give it read-only access: it makes no product or implementation decision, never edits a plan or code, and talks to an orchestrator only through its tools. Its job is to notice that two plans are about to change the same code and to stop both at a known point, before either branch commits work the other would have to undo at the merge.

The user works with the plan orchestrators. The coordinator runs beside them. The user can open its session to read what it noticed or to ask it something, and nothing in the daily loop requires that.

Linking is optional. An orchestrator that is not linked works exactly as a serial plan.

## Linking a plan

The user types `/coordinator-link` in a plan orchestrator's chat once the plan's scope and its first detailed phase are ready to read. The first link in a workspace creates the coordinator session in the root, and the terminal that ran the command opens it. A second link reuses a live coordinator, and a deleted or archived coordinator session is created again at the next link.

The command refuses a session whose worktree has no plan folder, the coordinator itself, a plan's release session, a shadow orchestrator session, and a plan already linked to another live orchestrator. The user removes the plan's link with `/orchestrators`. The command reports its result, or a failed link, as a toast in the terminal that ran it.

One orchestrator session is linked per plan.

## The feed

Everything reaches the coordinator as messages appended to its conversation, never through its system prompt. Its read cache therefore holds no matter how the plans change.

When a plan links, the coordinator receives a `LINKED` message with the whole `full-plan.md`, the touched-files block of every detailed phase and the armed holds. After that it receives one `FEED` message per finished orchestrator round, which carries:

- the orchestrator's last message of each round.
- each child's report, shortened by its fixed titles: an implementer retains its revision range, its notes for the advancer and whether a user test is required, an advancer retains its verdict fields, a scout is only named, and a report without its titles is kept whole.
- the diff of `full-plan.md` since the last feed.
- every added or changed touched-files block, and the phase documents that stopped being active.

![A plan orchestrator's last message, its children's shortened reports and its plan changes wait in the plan's inbox file. At the end of the orchestrator's round the inbox becomes one FEED message in the coordinator's conversation. Each linked plan has its own inbox and feed message.](/docs/assets/diagrams/coordinator-feed.svg)

The feed also flags events. `UNLISTED FILES` names a file an implementer changed that no touched-files block of its plan lists, which the coordinator treats as a possible overlap. `IMPLEMENTER STARTED` names a phase whose implementer is running, which a hold cannot stop. `HOLD REACHED` reports that an orchestrator stopped at its hold. `HELD PHASE REMOVED` reports that a held phase left the status table or turned `not applicable`.

Every phase document carries a marked touched-files block: each file the phase changes with one line on what changes there, and every migration, generated file and configuration key it adds. `phase-spec-auditor` checks the block against the phase's build plan, so the coordinator can rely on it without reading whole phase documents.

## Finding an overlap

The coordinator judges overlaps by written rules, not by an automatic score. It suspects one when two active phases' touched-files blocks name the same file or key, when one plan's coming phases change a function, type or contract the other plan changes or builds on, or when `UNLISTED FILES` names a file another plan touches.

It does not read the details itself. It starts a `conflict-investigator` in the background, which reads both plans and the code, may run a test merge with `git merge-tree --write-tree` and compare the branches' changed files, and returns one verdict:

| Verdict | Content |
|---|---|
| `HOOK SET` | The two trigger phases, the leading plan and the reason |
| `NOT SET` | Why no hold is needed |

A plan takes part in one armed pair at a time. An overlap that involves a plan already in a pair is noted and investigated again after that pair resolves.

## Holds

A hold is armed ahead of time at a fixed phase in each plan, so an orchestrator stops at a known point and never in the middle of a phase. `hold_arm` refuses:

- An unlinked plan.
- A phase its status table does not list.
- A phase that is not `planned` (a `done`, `active` or `not applicable` row), a cleanup row whose gate level is `-`, or a phase whose implementer already started.
- `coding-done` for a plan whose only `planned` or `active` row is the release row `REL`.
- A plan already in an armed pair.
- A leading plan that is not one of the two.
- An empty reason.
- A pair whose shared design file already exists.

Each refusal names the failed check and what to name instead. The coordinator records a refusal in `.opencode/coordinator/refused.json` with both plans' status tables. It then refuses the same verdict at once, without re-checking, until the verdict or one of the tables changes.

A plan with only its release left takes no part in a hold. The other plan continues, and the release merge settles the overlap.

A phase that is done or whose implementer has started cannot be held. The coordinator's rules tell it to arm that plan's next phase whose implementer has not started, and to let the plan whose overlapping work is implemented lead, because its done contract fixes the shared shape the other plan adapts to. Two phases that are both done cannot be held, because neither plan has a held phase left to stop, so their conflict is merge work for the release.

Both orchestrators receive `HOLD ARMED`, naming the partner phase, the reason and the leader. Each continues its normal loop up to the held phase and then makes its `phase_subagent` call anyway. The plugin refuses only the start of that exact phase id, with `COORDINATOR HOLD`, and the refusal is what records that the plan reached its hold.

A side can also be named `coding-done`, for a plan with no coding phase left at the overlap but with survey or user-test rows ahead. No phase is held for it. The record keeps the plan's status table as it was at arming, and the plan is reached by whichever comes first:

- The first status change in its table. A watcher in the plan's worktree compares the table with the snapshot every 30 seconds. A row that appears for the first time joins the snapshot silently and is no change, and its subsequent changes are. On a change the coordinator interrupts the orchestrator's session when it is running, in case it is in the middle of something that would not stop otherwise. It then sends the session `STOP WORK` until the coordinator or the other plan's orchestrator messages it about the pair. A failed delivery leaves the side unreached, and the watcher retries on its next check.
- Any `phase_subagent` call by the plan, which is refused with the normal `COORDINATOR HOLD` error and interrupts nothing.

The channel then opens like any other once both sides reached, and the leader is told the finished work of the coding-done plan as its side. `channel_close` needs a resolution phase only for a side that has a held phase.

The refusal message tells the orchestrator to start no other phase and no other implementer, not to retry the call, and to tell the user in one line that the plan is held. That instruction is not enforced for a held-phase side: any other phase whose status is active starts normally. A `coding-done` side in an armed pair has every `phase_subagent` call refused.

Hold state lives in `.opencode/coordinator/holds.json` and is read on every `phase_subagent` call, so arming or releasing a hold needs no reload.

## The channel and the resolution

When both sides have reached their holds, the coordinator opens the pair's channel with `channel_open`, and the leader receives `CHANNEL OPEN`. The leader sends a message into the partner's chat with `channel_send` and receives the partner's reply in the same call. The partner can send the leader a note without waiting, with `channel_notify`, for example when the user answered a question.

The two orchestrators settle the implementation details together. Anything that changes product behavior goes to the user, under the plan orchestrator's normal authority rules. The result is one short shared design in `AGENT-INSTRUCTIONS/PLANS/shared/<pair>.md`: the target shape of the shared code, which plan changes what, and what each plan may rely on. Both plans and their releases read it.

![The coordinator arms a hold on one phase of each plan and opens the channel once both orchestrators have stopped. The leader settles the overlap with the partner and writes one shared design, from which the leader has a resolution phase written into each plan. When both pass the leader's check, the leader closes the channel and both holds are released.](/docs/assets/diagrams/hold-pair.svg)

Each plan reaches the design with its own code on its own branch. The leader has one `phase-advancer` write a resolution phase `<held-id>r` in each plan, because two implementers would not write identical code from the same text and each branch lacks the other plan's earlier phases. The advancer's rules have the partner write no phase file, and a request that names only one plan returns `BLOCKED`. The leader sends such a request again rather than waiting for the partner.

When both phase files pass the leader's acceptance check, the leader calls `channel_close`. That call refuses unless each plan's status table lists its `<held-id>r` phase with the status `active` or `done`. It releases both holds, sends the partner `RESOLVED` and tells the coordinator `PAIR RESOLVED`. The partner runs its own acceptance check on its resolution phase, and both plans continue independently.

`hold_release` refuses while the pair's channel is open, so a pair whose channel is open ends only through its leader's `channel_close`. The coordinator is also told never to release such a pair.

A held plan can change. When a held phase leaves the status table or turns `not applicable`, the feed reports `HELD PHASE REMOVED`, and the coordinator has the hold checked again and retains, moves or releases it.

## Shared resources

A workspace names its shared resources, such as a deployed instance, a worker machine or a heavy-job memory slot, in `AGENT-INSTRUCTIONS/LOCAL/workspace.json`, and declares which shell commands each lock guards and the two reminder intervals. The machine-wide locks live in the coordinator's `config.json` beside `plugins/coordinator/index.js`, with the same lock keys. `setup/setup-machine.py` creates that file from `config.example.json`, and a missing file names no machine-wide resource.

Each store has one registry. A workspace's registry is `.opencode/coordinator/locks.json` in its root, and the machine-wide registry is `locks.json` beside the config. A resource name belongs to the caller's workspace or to the machine-wide config, never both. A name that both the caller's `workspace.json` and the coordinator's config list fails the lock read with an error that names both files. Two workspaces may each name the same resource in their own registries, and those are two different locks. `lock_list` shows each lock with its `workspace` or `global` scope.

The machine-wide locks apply to every registered workspace, with no opt-in, and a holder and a waiter may be in different workspaces. The wait graph spans the machine-wide registry and the registry of every registered workspace, so a session in one workspace can wait behind a session in another. A registered path with no `LOCAL/workspace.json` contributes no registry.

### Declaring locks

This excerpt of `workspace.json` names one guarded resource beside its integration branch:

```json
{
  "integration": "main",
  "resources": ["shared deployment"],
  "lock_reminder_minutes": 180,
  "lock_reminder_short_minutes": 60,
  "locked_commands": {
    "shared deployment": {
      "comment_free": "This lock governs the shared deployment. It is free but not held by you. Take it with lock_take, resources [\"shared deployment\"] and a reason, then run the command again.",
      "comment_held": "This lock governs the shared deployment. Another session holds it. Queue with lock_request, resources [\"shared deployment\"] and a reason.",
      "shell": ["docker\\s+compose\\b.*\\b(up|build|restart)\\b"]
    }
  }
}
```

The machine-wide config holds the same four lock keys, `resources`, `locked_commands`, `lock_reminder_minutes` and `lock_reminder_short_minutes`, and no integration branch.

A matching shell command is refused before it runs unless the session, or an ancestor of the session, holds every matched lock. Each matched entry contributes its comment: `comment_free` when the lock is free, and `comment_held` plus the holder, plan, time and reason when another session holds it. The refusal ends with one call for all matched resources, using `lock_request` when another session holds one of them. An empty comment or an invalid pattern fails the lock settings loudly, and a resource name neither store knows fails the lock call that names it.

### Lock calls

`lock_take` and `lock_request` take a list of resources and a reason. Their input is one JSON object:

```json
{ "resources": ["shared deployment", "worker"], "reason": "deploy the integration branch" }
```

`lock_release` takes one `resource` name, and `lock_list` and `lock_wait` take no parameters.

A session takes locks with `lock_take` and a reason, and releases each with `lock_release` when the work is done. `lock_take` accepts resources from either store. It takes every free lock in the list, treats a lock held by the caller or one of its ancestors as available, and names every other holder when it takes none of them.

`lock_request` takes each free lock and queues behind the holder of each held one, first in, first out. It reports each lock as taken, already held, or queued with its position. When the lock is released, the first waiting session receives it and is woken with `LOCK GRANTED`. A queue entry for a session that ended or was archived is dropped when the lock is released. A queued request also tells the session to call `lock_wait` when it cannot continue without the lock, and to keep working otherwise.

### Waiting and deadlocks

`lock_wait` blocks in the foreground until every lock the session is queued for, workspace or machine-wide, is held by the session or one of its ancestors, then returns those locks. It polls the registries while it waits. With nothing queued it returns at once. A turn that ends while it waits stops it and leaves the queue entries in place, and `LOCK GRANTED` arrives when a lock is released to the session. `lock_list` shows each held lock, its holder and its queue.

A session may hold some locks and queue for others, and it works with the locks it holds. A request that would close a wait cycle is refused before anything is queued. The refusal names the cycle hop by hop, who holds what and who waits for what, and records a yield marker in each registry that holds a lock the cycle runs through. The marker names the locks the refused session or its ancestor holds on the cycle.

The refused session finishes what needs its marked lock, releases that lock with `lock_release` (an ancestor does it when the lock is the ancestor's), then requests the whole set again in one call. That next request joins the front of every queue it enters. When the front position would itself close a cycle, the request joins the back, and when the back would also close a cycle, the request is refused again. The marker is used once, and a session that is already queued holds its position.

The example shows one cycle across the two stores: session A holds lock X in its workspace registry and queues for lock Y, which session B holds in the machine-wide registry, and B's request for X is refused.

![Session A holds lock X in its workspace registry and queues for lock Y, held by session B in the machine-wide registry. B's request for X would close a wait cycle, so it is refused before anything is queued and a yield marker records Y, which B must release. B releases Y, which passes to A because A is queued for it, then asks for X and Y together and joins the front of the queue for each.](/docs/assets/diagrams/machine-wide-locks.svg)

### Ancestors, reminders and cleanup

A child session works under a lock its parent or an earlier ancestor holds, so an orchestrator can take a machine for its implementer. The holder always releases its own lock. After the holder stops, only its lowest active ancestor may release it, and only after the holder has ended a turn since taking the lock.

Reminders are time-based, not tied to a session round:

- The holder is reminded after the long interval `lock_reminder_minutes` when nobody waits, and only while it is working.
- The holder is reminded every short interval `lock_reminder_short_minutes` when another session waits, and only while it is working. A reminder that falls due while the holder is idle is skipped and sent on the first check after the holder works again.
- A session is active while it is working (`busy > idle`). It is inactive when its turn ends. An idle parent counts as inactive.
- While the holder runs, no ancestor is reminded.
- The ancestor clock starts when the holder's turn ends after it took the lock (`holderSince`). If it has not ended a turn since then, no ancestor is reminded.
- After that, the lowest active ancestor is reminded every short interval until release. The ancestors above it are not reminded.
- The same lowest active ancestor is the only ancestor that may release the lock. No other ancestor may.
- A user-test lock sends no reminder and no session may release it.

The reminder names the queue size when sessions wait.

A reminder is a background message and starts no turn, so it goes only to a working session. The terminal shows the reminder's first line as the note's label.

Once the holder's turn has ended and one short interval has passed, the coordinator also wakes two sessions with a message that starts a turn: the holder, and the root of its session tree when the root is another session. The wake is sent whether or not any session waits, and the message names the locks and, when any session waits, the number of waiting sessions.

- The holder is asked to stop anything it started for the lock and release it.
- The root is asked to check that the work the child started has ended, and then release it.
- Both are told that a running resource needs a release when it finishes.

The wake is recorded on the lock and sent once until the lock changes hands. The coordinator releases a lock whose holder session is deleted or archived and grants it to the first live waiter. A user-test run releases its own locks at finish, cancel or failure.

A user test holds its locks under its run identity, recorded in the run state's `run`, and marks each lock record `userTest`. Every name in `LOCAL/user-test.json` `locks` is in `workspace.json` `resources` or in the machine-wide config. The run takes exactly those names, and `fleet` is one of them only when the list names it.

No session can release a user-test lock or hand it to another session. Another session may queue, and only the run's own finish, cancel or failure releases it. A pause leaves the lock in place. A `force` user test start transfers each configured lock that the starting session holds to the run identity. A configured lock held by another session or run refuses the start, and a user-test lock never transfers.

A holder session that was deleted or archived can release nothing. Before a lock tool or a guarded command reads the locks, every session-owned lock whose holder is gone is released and handed to the first live waiter, which is woken with `LOCK GRANTED`. The sweep covers the caller's workspace registry and the machine-wide registry, not the registries of other workspaces, whose own sessions sweep them. A user-test lock is never released this way.

The hook guards only the commands declared in `locked_commands`. A command no entry matches, a direct edit, or a command a person runs outside OpenCode is not blocked.

### Lock outcomes

| Outcome | Result |
|---|---|
| A resource neither store names | Refused, with both stores' resource lists |
| An empty reason | Refused |
| A `lock_take` naming a resource another session holds | Refused, naming every holder, its plan, the time and the reason, and none of the locks is taken |
| A request that would close a wait cycle | Refused before anything is queued, naming the cycle and the locks to release |
| A release by a session that is neither the holder nor its lowest active ancestor | Refused, naming the holder |
| A release by the lowest active ancestor while the holder is working or has not ended a turn since taking the lock | Refused |
| A release of a user-test lock | Refused |
| A matching shell command while the session does not hold every matched lock | Refused with each entry's comment, the holder when another session holds it, and one call for all matched resources |

## Coordinator tools

| Tool | Input | Who may call it | Effect |
|---|---|---|---|
| `hold_arm` | `first` and `second`, each `{plan, phase}` where `phase` is a status-table id or `coding-done`, plus `leading` and `reason` | the coordinator | Arms a pair and tells both orchestrators |
| `hold_release` | `{pair}` | the coordinator | Releases a pair whose channel is not open and tells both orchestrators |
| `channel_open` | `{pair}` | the coordinator | Opens a pair's channel once both sides reached their holds and tells the leader |
| `channel_send` | `{text}` | the leading orchestrator of an open pair | Sends one message to the partner and returns its reply |
| `channel_notify` | `{text}` | the partner orchestrator of an open pair | Sends one message to the leader without waiting |
| `channel_close` | `{message}` | the leading orchestrator of an open pair | Releases the pair's holds, sends the partner `RESOLVED` and tells the coordinator |
| `lock_take` | `{resources, reason}` | any session in a workspace | Takes every listed lock or none |
| `lock_request` | `{resources, reason}` | any session in a workspace | Takes each free lock and queues for each held one |
| `lock_release` | `{resource}` | the holder or its lowest active ancestor | Releases one lock to its first live waiter |
| `lock_list` | none | any session in a workspace | Returns every lock with its scope, holder and queue |
| `lock_wait` | none | any session in a workspace | Waits until every lock it is queued for is held by it or an ancestor, then returns those locks |

Every hold and channel tool refuses a caller outside its role. The channel tools refuse a plan that does not lead or partner the named open pair, and `channel_close` refuses until both resolution phases are `active` or `done`.

## Reliability

The feed, the links, the holds, a workspace's locks and a user test's run state live in files under `.opencode/coordinator/`, written whole on every change. The machine-wide lock config and its registry live beside the coordinator plugin. A plugin reload in the middle of a round loses nothing, and the pending feed is sent at the next round end.

After the coordinator's conversation is compacted, every linked plan sends a `REFRESH` with its whole full plan, its touched-files blocks, its orchestrator's last messages and the armed holds.

A plan whose folder moves to `PLANS/archive/` is unlinked at its worktree's next round end, or when the plugin loads in that worktree, and the coordinator receives `PLAN CLOSED`. `/orchestrators` in the workspace root lists the linked orchestrators with their running state and hold, and unlinks, interrupts or archives one. An unlink or archive is refused while the plan is in an armed pair, so the pair resolves first. A plan in an armed pair holds its link until the pair resolves.
