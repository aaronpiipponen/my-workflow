# Coordination

The coordinator watches the linked plan orchestrators behind the scenes, holds two plans before their work collides, and lets them settle the overlap through a channel.

## What the coordinator is

The coordinator is one long-lived session in the workspace root, on its own `coordinator` agent and model. The plugin passes that model explicitly from `LOCAL/models.json` when it creates the session. It makes no product or implementation decision, never edits a plan or code, and never talks to an orchestrator except through its tools. Its job is to notice that two plans are about to change the same code and to stop both at a known point, before either branch commits work the other would have to undo at the merge.

The user works with the plan orchestrators. The coordinator runs beside them, and the user can open its session to read what it noticed or to ask it something, but nothing in the daily loop requires that.

Linking is optional. An orchestrator that is not linked works exactly as a serial plan.

## Linking a plan

The user types `/coordinator-link` in a plan orchestrator's chat once the plan's scope and its first detailed phase are ready to read. The orchestrator never links itself. The first link in a workspace creates the coordinator session in the root, and later links reuse it.

The command refuses a session whose worktree has no plan folder, the coordinator itself, a release session, and a plan already linked to another live orchestrator. The command reports its result, or a failed link, as a toast in the terminal that ran it.

## The feed

Everything reaches the coordinator as messages appended to its conversation, never through its system prompt. Its read cache therefore holds no matter how the plans change.

When a plan links, the coordinator receives a `LINKED` message with the whole `full-plan.md`, the touched-files block of every detailed phase and the armed holds. After that it receives one `FEED` message per finished orchestrator round, which carries:

- the orchestrator's messages to the user.
- each child's report, shortened by its fixed titles: an implementer keeps its revision range, its notes for the advancer and whether a user test is required, an advancer keeps its verdict fields, a scout is only named, and a report without its titles is kept whole.
- the diff of `full-plan.md` since the last feed.
- every added or changed touched-files block, and the phase documents that stopped being active.

![A plan orchestrator's messages, its children's shortened reports and its plan changes wait in the plan's inbox file. At the end of the orchestrator's round the inbox becomes one FEED message in the coordinator's conversation. Each linked plan has its own inbox and feed message.](/docs/assets/diagrams/coordinator-feed.svg)

The feed also flags three events. `UNLISTED FILES` names a file an implementer changed that no touched-files block of its plan lists, which the coordinator treats as a possible overlap. `IMPLEMENTER STARTED` names a phase whose implementer is running, which a hold cannot stop. `HOLD REACHED` reports that an orchestrator stopped at its hold.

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

A hold is armed ahead of time at a fixed phase in each plan, so an orchestrator stops at a known point and never in the middle of a phase. The coordinator arms a pair with `hold_arm`, which refuses an unlinked plan, a phase its status table does not list, a phase that is `done`, `not applicable` or already started, and a plan already in an armed pair. A done phase counts as implemented: the plan that owns it leads, and its done contract fixes the shared shape so the other plan adapts to it. The side whose implementer has started leads for the same reason. Two phases that are both done cannot be held, because neither plan has a held phase left to stop, so their conflict is merge work for the release.

Both orchestrators receive `HOLD ARMED`, naming the partner phase, the reason and the leader. Each continues its normal loop up to the held phase and then makes its `phase_subagent` call anyway. The call is refused with `COORDINATOR HOLD`, and the refusal is what records that the plan reached its hold. A hold stops only the held phase's implementer, but the partner starts no phase at all while its hold is active.

Hold state lives in `.opencode/coordinator/holds.json` and is read on every `phase_subagent` call, so arming or releasing a hold needs no reload.

## The channel and the resolution

When both sides have reached their holds, the coordinator opens the pair's channel with `channel_open` and the leader receives `CHANNEL OPEN`. The leader sends messages into the partner's chat with `channel_send` and receives the partner's reply in the same call. The partner can send the leader a note without waiting, with `channel_notify`, for example when the user answered a question.

The two orchestrators settle the implementation details together. Anything that changes product behavior goes to the user, under the plan orchestrator's normal authority rules. The result is one short shared design in `PLANS/shared/<pair>.md`: the target shape of the shared code, which plan changes what, and what each plan may rely on. Both plans and their releases read it.

![The coordinator arms a hold on one phase of each plan and opens the channel once both orchestrators have stopped. The leader settles the overlap with the partner and writes one shared design, from which the leader has a resolution phase written into each plan. When both pass the leader's check, the leader closes the channel and both holds are released.](/docs/assets/diagrams/hold-pair.svg)

Each plan reaches the design with its own code on its own branch. The leader has one `phase-advancer` write a resolution phase `<held-id>r` in each plan, because two implementers would not write identical code from the same text and each branch lacks the other plan's earlier phases. The partner writes no phase file. If the advancer returns only one, the leader sends it again rather than waiting for the partner. When both phase files pass the leader's acceptance check, the leader calls `channel_close`, which refuses while either plan's status table lacks its `<held-id>r` row, then releases both holds, sends the partner `RESOLVED` and tells the coordinator `PAIR RESOLVED`. The partner runs its own acceptance check on its resolution phase, and both plans continue independently.

A held plan can change. When a held phase leaves the status table or turns `not applicable`, the feed reports `HELD PHASE REMOVED`, and the coordinator has the hold checked again and keeps, moves or releases it. A pair whose channel is open is closed only by its leader.

## Shared resources

A workspace names its shared resources, such as a deployed instance, a worker machine or a heavy-job memory slot, in `AGENT-INSTRUCTIONS/LOCAL/workspace.json`, and declares which shell commands each lock guards and the long and short intervals for a holder's reminder. The machine-wide locks live in the coordinator's `config.json` beside `plugins/coordinator/index.js`, with the same lock keys. `setup/setup-machine.py` creates that file from `config.example.json`, and a missing file names no machine-wide resource. The machine-wide registry is `locks.json` beside the config.

Every registered workspace respects the machine-wide locks, with no opt-in, and a holder and a waiter may be in different workspaces. A resource name belongs to one store. A name in both the workspace's `workspace.json` and the coordinator's config fails the lock read with an error that names both files. `lock_list` shows each lock with its `workspace` or `global` scope.

These are `workspace.json`'s lock keys beside its integration branch. The machine-wide config holds the same four lock keys:

```json
{
  "integration": "main",
  "resources": ["shared deployment"],
  "lock_reminder_minutes": 60,
  "lock_reminder_short_minutes": 15,
  "locked_commands": {
    "shared deployment": {
      "comment_free": "This lock governs the shared deployment. It is free but not held by you. Take it with lock_take [\"shared deployment\"] \"<reason>\", then run the command again.",
      "comment_held": "This lock governs the shared deployment. Another session holds it. Queue with lock_request [\"shared deployment\"] \"<reason>\".",
      "shell": ["docker\\s+compose\\b.*\\b(up|build|restart)\\b"]
    }
  }
}
```

A matching shell command is refused before it runs unless the session, or an ancestor of the session, holds every matched lock. Each matched entry contributes its comment: `comment_free` when the lock is free, and `comment_held` plus the holder, plan, time and reason when another session holds it. The refusal ends with one `lock_take` or `lock_request` call carrying every matched resource, `lock_request` when another session holds one of them. An empty comment or an invalid pattern fails the lock settings loudly, and a resource name neither store knows fails the lock call that names it.

A session takes locks with `lock_take` and a reason, and releases each with `lock_release` as soon as the work is done. `lock_take` and `lock_request` each accept a list of resources from either store. `lock_take` takes every free lock in the list or none, and names every holder when it takes none. `lock_request` takes each free lock and queues behind the holder of each held one, first in, first out. It reports each lock as taken, already held, or queued with its position. When the lock is released, the first waiting session receives it and is woken with `LOCK GRANTED`. A waiter whose session ended or was archived is dropped. A queue entry tells the session to call `lock_wait` when it cannot continue without the lock, and to keep working otherwise.

`lock_wait` takes no parameters. It blocks in the foreground until every lock the session is queued for, workspace or machine-wide, is granted, then returns the locks it holds. It polls the registries while it waits. With nothing queued it returns at once. A turn that ends while it waits stops it and leaves the queue entries in place, and `LOCK GRANTED` arrives when a lock is released to the session. `lock_list` shows each held lock, its holder and its queue.

A session may hold some locks and queue for others, and it works with the locks it holds. A request that would close a wait cycle is refused before anything is queued. The wait graph spans the machine-wide registry and every registered workspace's registry, and a lock held by a session's ancestor counts as that session's own. A queued session waits for the holder of each lock it queued for and for every session ahead of it in that queue. The refusal names the cycle hop by hop, who holds what and who waits for what, and tells the session to finish what needs the lock it or its ancestor holds, release that lock with `lock_release` (the ancestor does it when the lock is the ancestor's), then request the set together. That next request joins the front of each queue it enters for the set, unless the front position would itself close a cycle, in which case it queues at the back. The marker is used once. No lock is taken from a session except the abandoned-lock cleanup.

A child session works under a lock its parent or an earlier ancestor holds, so an orchestrator can take a machine for its implementer. The holder always releases its own lock. After the holder stops, only its lowest active ancestor may release it. Reminders are time-based, not tied to a session round:

- The holder is reminded after the long interval `lock_reminder_minutes` when nobody waits.
- The holder is reminded every short interval `lock_reminder_short_minutes` when another session waits.
- A session is active while it is working (`busy > idle`). It is inactive when its turn ends. An idle parent counts as inactive.
- While the holder runs, no ancestor is reminded.
- The ancestor clock starts when the holder's turn ends after it took the lock (`holderSince`). If it has not ended a turn since then, no ancestor is reminded.
- After that, the lowest active ancestor is reminded every short interval until release. The ancestors above it are not reminded.
- The same lowest active ancestor is the only ancestor that may release the lock. No other ancestor may.
- A user-test lock sends no reminder and no session may release it.

The reminder names the queue size when sessions wait. A user test holds its locks under its run identity, recorded in the run state's `run`, and marks each lock record `userTest`. `LOCAL/user-test.json` may name a machine-wide resource, and `fleet` is a resource of the workspace. No session can release a user-test lock or hand it to another session. Another session may queue, and only the run's own finish, cancel or failure releases it. A pause keeps it. The terminal shows the reminder's first line as the note's label. A holder session that was deleted or archived can release nothing, so before a lock tool or a locked command reads the locks, every session-owned lock whose holder is gone is released and handed to the first live waiter, who is woken with `LOCK GRANTED`. A user-test lock is never released this way.

The hook guards only the commands declared in `locked_commands`. A command no entry matches, a direct edit, or a command a person runs outside OpenCode is not blocked.

| Outcome | Result |
|---|---|
| A resource neither store names | Refused, with both stores' resource lists |
| An empty reason | Refused |
| A `lock_take` naming a resource another session holds | Refused, naming every holder, its plan, the time and the reason, and none of the locks is taken |
| A request that would close a wait cycle | Refused, naming the cycle, and nothing is queued |
| A release by a session that is neither the holder nor its lowest active ancestor | Refused, naming the holder |
| A matching shell command while the session does not hold every matched lock | Refused with each entry's comment, the holder when another session holds it, and one call for all matched resources |

## Reliability

The feed, the links, the holds and a workspace's locks live in files under `.opencode/coordinator/`, written whole on every change, and the machine-wide lock config and its registry live beside the coordinator plugin. A plugin reload in the middle of a round loses nothing, and the pending feed is sent at the next round end. After the coordinator's conversation is compacted, every linked plan sends a `REFRESH` with its whole full plan, its touched-files blocks, its orchestrator's last messages and the armed holds.

A plan whose folder moves to `PLANS/archive/` is unlinked at its worktree's next round end, or when the plugin loads in that worktree, and the coordinator receives `PLAN CLOSED`. `/orchestrators` in the workspace root lists the linked orchestrators with their running state and hold, and unlinks, interrupts or archives one. A plan in an armed pair keeps its link until the pair resolves.
