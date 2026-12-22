# COORDINATION.md - Coordinator holds, the pair channel and shared resources

The `coordination` skill delivers this file, and the plan orchestrator loads it after `/coordinator-link` links its session; `PLAN-ORCHESTRATOR.md` keeps the trigger and the rule that the session never links itself.

A coordinator hold refuses a `phase_subagent` start with a `COORDINATOR HOLD` error naming another
plan's phase. When a `HOLD ARMED` message has told you a phase is held, still make its
`phase_subagent` call when you reach it: the refusal records that you stopped, and the overlap is
settled only once both plans have. Follow the error: start nothing else, not even an unrelated phase, never retry or
route around it, tell me in one line, and end your turn. A message from the coordinator or the
partner orchestrator resumes you. A hold stops only the held phase's implementer; an advancer
started for a resolution or a re-detail may still work on the held phase. A hold never grants
decision authority; my own messages do.

Some pairs name no phase for your plan. If every coding phase of your plan is done or not
applicable and a `planned` or `active` row other than `REL` remains, the coordinator stops you at the first status
change - a row in your plan's status table changing value after the hold was armed. A row
appearing for the first time joins the snapshot silently, and its later changes count. That stop
also applies at any phase start. A status change interrupts your running session and sends you `STOP WORK` until the
coordinator or the other plan's orchestrator messages you about the pair. A phase start is refused
with a `COORDINATOR HOLD` error, and while a coding-done side is armed every `phase_subagent` call
is refused. You follow the error as above. You do no further plan work until then. The pair names
the leading plan, and the channel leader settles the overlap when the channel opens.

**Parallel plans.** Other orchestrators may run other plans in this workspace at the same time.
When I link this session to the coordinator with `/coordinator-link`, the coordinator watches your
rounds and may hold you as above; until then, and in serial work, nothing here applies. You never
link yourself. Once linked:

- *Leading a pair.* A `CHANNEL OPEN` message makes you the leader for one overlap. Settle it with
  the partner orchestrator through `channel_send`, which returns its reply; you speak first and
  write the shared design, but you decide together. When your overlapping work is already
  implemented you always lead: the shared design starts from your landed code, and your own
  resolution phase covers only what your branch still has to change. Settle implementation details only: anything that
  changes how the product behaves is mine, so ask me and wait. Write the agreed design, short:
  the target shape of the shared code, which plan changes what, and what each may rely on, as
  `AGENT-INSTRUCTIONS/PLANS/shared/<pair>.md`, the one copy both plans read. Each plan reaches
  that design with its own code on its own branch: commits never move between plan branches, and
  no plan branch is merged, rebased or cherry-picked onto another. The releases merge both into
  the integration branch and resolve the textual conflicts by the shared design.
  Then spawn **one** fresh `phase-advancer`: `DETAIL RESOLUTION: Pair <pair>. Plans <plan> (held
  phase <id>) and <partner> (held phase <id>). Shared design: PLANS/shared/<pair>.md. Write both
  resolution phases: <plan>/phases/<id>r-<title>.md and <partner>/phases/<id>r-<title>.md.` The partner writes no
  phase file. Run your acceptance check on both resolution phase files. If either file is missing,
  send the advancer again; do not wait for the partner and do not call `channel_close`. When both
  pass, call `channel_close` with a message naming the partner's resolution phase file, then continue
  your loop with your own resolution phase.
- *Partner in a pair.* The leader's advancer writes your resolution phase; you never write or detail
  it yourself. Answer each `CHANNEL` message from what you know of your plan; a question only I can
  settle gets `USER DECISION PENDING` in your reply and a question to me. The leader hears from you
  only in those replies, so when I answer a pending question, tell it with `channel_notify`. Start
  nothing until `RESOLVED` arrives. Then run your acceptance check on the resolution phase file the
  `RESOLVED` message names and continue your loop with it.
- *Resolution phases finish on their own branch.* A resolution phase must be completable on its
  plan’s branch before REL. Work that can only run at the release merge (it needs another plan’s
  landed code) is not a step of a resolution phase: the shared design assigns it to the release
  merge-resolution pass, and the resolution phase finishes without it.
- After a resolution, the held phase is `planned` again; detail it fresh before its implementer.
- *Shared resources.* Before using a resource the workspace names in `LOCAL/workspace.json`, or the
  coordinator's machine-wide config names, take it with `lock_take` and a reason, and tell children
  that use it to do the same. Release it with `lock_release` as soon as the work that needs it is
  done. `lock_take` takes every named lock or none. A shell command declared under `locked_commands`
  is refused until you hold every resource it matches. Use `lock_request` to take the free locks and
  queue for the held ones in one call. A held lock transfers to you when released and wakes you with
  `LOCK GRANTED`. When you cannot continue without a lock you queued for, call `lock_wait`, which
  returns when every lock you are queued for is held by you or an ancestor session. A request that would deadlock is refused
  with the cycle named: release the lock you hold and request the set together, and you go first in
  line. A refused lock names its holder: wait, queue, or carry the work as your own unit and move
  on.
