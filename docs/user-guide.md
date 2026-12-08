# User guide

This guide shows how to work with plan orchestrators day to day, run several plans in parallel under the coordinator, and release finished plans.

## Working with a plan orchestrator

A plan orchestrator is a long-lived chat that owns one plan from its scope to its last phase. You talk to it the way you would talk to a lead developer: you decide what the product should do, and it plans the phases, has each one detailed, implemented and reviewed by its own subagents, and keeps a handoff so it can pick up where it stopped. It works between your inputs, which may be hours or days apart.

Start a plan with `/plan-new`, which asks for the plan's name and creates its branch, its own working copy and its starting plan files. Then type `/plan <name>` to start its orchestrator. Typed in the workspace root, the command opens the orchestrator in a new chat in the plan's working copy, and the chat you typed it in stays as it was. Without a name, it offers the workspace's plans to pick from. The session list (Ctrl+O) opens any orchestrator's chat from any folder.

The orchestrator asks you for every product decision, each with its recommendation. Before an implementer starts, it gives a short rundown of what the phase changes and why it is ready. A phase that needs your own test stops there with numbered steps and the expected result of each.

The orchestrator waits only on a running process or on a coordinator hold. It never waits on a date or an outage. When its last phase is done, it reports the plan ready for its release.

### Shadow plans

When you want to build something interactively, one small change at a time, start a shadow plan with `/shadow-plan`. It asks for a name, creates the plan's branch and working copy with one cleanup phase, S1, already filled in, and opens a working chat there. Type `/shadow-register` in that chat to start the shadow orchestrator above it. `/shadow-register` also works in a chat you opened yourself in a plan's working copy whose plan has an S1. You then work through your checklist and commit each item whose behavior you accept, and wake the shadow with `/shadow-wake` after each commit. Each command shows its result as a short notice in the terminal, and nothing about the shadow is written into your working chat.

The working chat is a shadow implementer. It receives its own rules, which survive a compaction: one checklist item at a time, questions first, then a plan in plain English. It cannot change files outside the scratch directory, or run a command that commits or deploys, until your latest message holds one of the workspace's approval words, such as "go". A notice confirms the approval, which lasts until your next message, and `/approval-cancel` withdraws it. When the chat tries to edit without approval, it is told to explain the problem, what it understands you want, and its plan, and to wait. It updates S1 so it always describes how to bring the accepted work up to the project's standards without changing it. When you stop, `/plan <name>` runs S1 like any other phase, and the release follows. S1's review rounds stand in for the closing survey, so a shadow plan has none.

### Autonomous mode

Tell an orchestrator to use autonomous mode when you want it to keep going without asking about routine choices. It then takes the decisions inside the plan's approved scope itself and records each one, with its reason and how to undo it, in the plan's decision record. Product decisions, your own tests and acceptance, and closing the plan come to you in either mode.

## Running plans in parallel

Each plan has its own branch and working copy, so several orchestrators can run side by side, each in its own chat. You keep working with each orchestrator exactly as with a single plan.

To keep two plans from building conflicting versions of the same code, link each orchestrator to the coordinator: type `/coordinator-link` in its chat once its first phase is detailed. The first link starts the coordinator in the workspace root. From then on the coordinator follows every round of the linked orchestrators in the background. You do not need to talk to it, but you can open its chat at any time to see what it noticed.

![The coordinator session shows PLAN CLOSED for plan-c, and its message that plan-a and plan-b are complete with nothing armed.](/docs/assets/screenshots/coordinator-feed.png)

### When a plan is held

When the coordinator finds that two plans are about to change the same code, it holds both before their overlapping phases, and each orchestrator receives **HOLD ARMED** with the partner plan and the reason. Each orchestrator continues to that phase, stops there and tells you so in one line.

Once both have stopped, the coordinator opens a channel between the two orchestrators. The leading orchestrator agrees a shared design with its partner, then has a resolution phase written into each plan, one for what each branch still has to change. They settle the implementation details between themselves, and anything that changes how the product behaves comes to you, in the chat of the orchestrator that asks. When both resolution phases pass the leader's check, the leader closes the channel, the partner receives **RESOLVED**, and both plans continue on their own.

A plan is in one hold at a time. A second overlap with a held plan waits until the first is resolved.

### Shared resources

A workspace can name shared resources, such as a deployed instance or a worker machine, and the commands each lock guards. Machine-wide locks are shared by every workspace. A session locks a resource before using it and unlocks it when its work is done, so two plans never use it at once. A guarded command is refused until the session or one of its ancestors holds every lock the command matches. A held lock can be queued for. It transfers to the first waiting session on release and wakes it. When a resource is taken, the session reports who holds it and why, and either waits, queues, or carries that work on as its own step. A lock's holder is reminded after the configured long interval while nobody waits, and after the short interval while another session waits. A session is active while it is working and inactive when its turn ends. After the holder stops, only its lowest active ancestor is reminded, every short interval, until the lock is released, and only that ancestor may release the lock. A user-test lock sends no reminder. The next time a guarded command or a lock tool reads the locks, each lock whose holder session was deleted or archived is released to the first waiting session. A user-test lock belongs to its run, so that cleanup never releases it.

### The orchestrators dialog

`/orchestrators`, typed in the workspace root, lists the linked orchestrators with whether each is running and its hold. Choose one to:

- **Unlink** it, which stops the coordinator from following it and leaves it working on its own.
- **Interrupt** its current round.
- **Archive** it, which unlinks it and hides it from the session list.

A plan that is held keeps its link until its hold is resolved. A plan that is closed unlinks itself.

## Testing user stories

After a plan's scope is written, its orchestrator has a writer produce a user story suite. Each story describes one thing a person can do and judge in the product: an A version with the starting context and goal, and a B version with detailed steps and expected results.

Run `/user-test` from any session in the plan's worktree when the suite is ready. The command runs in that chat and changes no role. Without an argument it runs the suite with the default number of pairs in flight. `/user-test N` runs N pairs at a time, so 2N tester chats are live, and the run works through the queue, starting the next tester when a slot frees. `/user-test continue` resumes the paused testers and a paused merger, then continues the queue.

`/user-test cancel` stops the run and leaves the partial reports on disk. The A and B versions of one story are two independent jobs, and the pair count only sets how many are in flight. A finished tester chat is open and its browser closes. A chat paused by an error holds its slot and its browser for `/user-test continue`.

Each tester session has its own visual browser context. The context starts empty, with no stored sign-in or page data, and opens the address under test. A story can name context files, such as a resume or an exported state, that the tester uploads into a file input on the page. The tester sees an annotated screenshot with a numbered box on every interactive element, and clicks or types by that number instead of guessing a selector. It can also press keys, scroll, go back and read the page text. The browser stays on the origin of the configured address for the run.

A run takes its configured shared resources, always including the fleet, under its own run identity. No chat can release those locks or hand them to another session. Another session may queue for one, and the run's success, cancel or failure releases the locks and grants the first waiter. The run starts a tester only while the machine has enough free memory. Once its state is written, only a run that cannot meet that floor fails and gives up its locks, and every other error pauses the run with its locks and its place.

A paused tester keeps its slot and its browser, and the free slots keep taking queued testers. Typing into a running tester only ends its current turn and starts another, so the run keeps waiting for that tester and does not pause. A job whose first prompt failed never received its story, so it goes back to the queue. After the problem is fixed, `/user-test continue` resumes the paused jobs, recovers jobs a restart left running, and finishes the queue and the merge. `cancel`, and a run that fails, close that run's browsers and its Chromium. The coordinator closes a finished tester's browser, and the command reports each result and error as a notice in the terminal.

To close one tester yourself, run `/tester-close` in that tester's chat. It marks the job done, closes its browser, ends its turn and moves the run on to its next queued tester or its merger. A tester cannot close itself.

When the run ends, read the plan's user story report. It shows which stories passed and lists each problem as a candidate with a suggested kind. Approve or drop each problem and confirm its kind. A non-interactive problem becomes a remediation phase in the plan. Work an approved UI-interactive problem in a separate shadow session.

## Releasing a plan

When a plan is ready, type `/release <name>` in the workspace root, or in the plan's own chat. It first brings the plan's branch up to date with the integration branch, so the review and the documentation cover the merged product. A hotfix skips that step because it already runs on the integration branch. The release reviews everything the plan changed, fixes documentation and presentation problems, reports product defects to you instead of fixing them, and asks you about the documentation's sections and titles. After the fixes, a readability pass restructures the documentation for its readers without changing its facts. Type `/humanize <path>` to record one documentation file you wrote or fixed as fully humanized, without starting an agent. With your approval it merges the plan into the integration branch, resolves conflicts with plans that merged earlier by their shared designs and done contracts, runs the checks and closes the plan. Where the workspace deploys its private instance by hand, the release then deploys the integration branch there, under the instance's lock.

Run one release at a time. You make every public commit and push yourself, after the release's closing report.

`/release` typed in the integration branch's working copy starts a hotfix: a release with no plan, for work that belongs to no plan, such as a documentation pass over the whole product.
