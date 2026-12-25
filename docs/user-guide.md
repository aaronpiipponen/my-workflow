# User guide

This guide shows how to work with plan orchestrators day to day, run several plans in parallel under the coordinator, and release finished plans.

## Working with a plan orchestrator

A plan orchestrator is a long-lived chat that owns one plan from its scope to its last phase. You talk to it the way you would talk to a lead developer: you decide what the product should do, and it plans the phases, has each one detailed, implemented and reviewed by its own subagents, and writes a handoff so it can pick up where it stopped. It works between your inputs, which may be hours or days apart.

Start a plan with `/plan-new`, which asks for the plan's name and creates its branch, its own working copy and its starting plan files. Then type `/plan <name>` to start its orchestrator. Typed in the workspace root, the command opens the orchestrator in a chat of its own in the plan's working copy, and your own chat is unaffected. Without a name, it offers the workspace's plans to pick from. The session list (Ctrl+O) opens any orchestrator's chat from any folder.

`/plan` also continues a plan. It picks up from the plan's handoff, and it checks a plan that was written in another tool before going on with it.

Your orchestrator discusses the plan's parts and its phase list with you, then writes the plan after you approve that exact suggestion. A correction is not an approval: the orchestrator updates the suggestion, shows it again and asks. It details the first phase when you tell it to start.

The orchestrator asks you for every product decision, each with its recommendation. Before an implementer starts, it gives a short rundown of what the phase changes and why it is ready. A phase that needs your own test stops there with numbered steps and the expected result of each.

The orchestrator waits only on a running process, a coordinator hold, or a shared resource lock its work is queued for. It never waits on a date or an outage. When its last phase is done, it reports the plan ready for its release.

### Shadow plans

When you want to build something interactively, one small change at a time, start a shadow plan with `/shadow-plan`. It asks for a name, creates the plan's branch and working copy with one cleanup phase, S1, already filled in, and opens a working chat there.

Type `/shadow-register` in that working chat. The command also works in a chat you opened yourself in the workspace, which becomes the shadow implementer. It starts a shadow orchestrator session for the chat's workspace, and the plugin stores one shadow orchestrator binding per workspace, so registering again replaces it. When no plan in the workspace has an S1, the shadow orchestrator tells you to run `/shadow-plan`. A shadow orchestrator session cannot be linked to the coordinator.

You then work through your checklist and commit each item whose behavior you accept, and wake the shadow with `/shadow-wake` after each commit. `/shadow-register-manual` and `/shadow-wake-manual` open a dialog where you type the initial message or the wake message yourself, and the register dialog uses the model selected in the terminal. Each command shows its result as a short notice in the terminal, and nothing about the shadow is written into your working chat.

The working chat is a shadow implementer. It receives its own rules, which survive a compaction: one checklist item at a time, questions first, then a plan in plain English. It cannot change files outside the scratch directory, or run a command that commits or deploys, until your message holds one of the workspace's approval words, such as "go". A notice confirms the approval, which lasts until your next message, and `/approval-cancel` withdraws it. When the chat tries to edit without approval, it is told to explain the problem, what it understands you want, and its plan, and to wait.

It updates S1 so it always describes how to bring the work you have built up to the project's standards without changing it. When you stop, `/plan <name>` runs S1 like any other phase, and the release follows. S1's review rounds stand in for the closing survey, so a shadow plan has none.

### Reviewing a plan's work

Each phase has points from 1 to 10 for how much a reviewer could catch in it, and each finished phase adds its points to the plan's review debt. At about 25 points a review is worth your time. The debt never stops the work.

1. Run `AGENT-INSTRUCTIONS/TOOLS/review-debt` in a terminal to see every open plan, highest debt first.
2. Open any agent tool in the plan's working copy and ask it to read `AGENT-INSTRUCTIONS/PROMPTS/review.example.md`, or your own version beside it, and follow it for that plan. It writes a review note into the plan's `findings/` folder and changes no code.
3. Give the note to the plan's orchestrator. It checks each finding, adds phases that fix the real ones, and asks you which of the reported code smells to work on.
4. Set the `**Review debt:**` number in the plan's `full-plan.md` to 0. If phases finished while the review ran, set it to their points.

You can also write a plan in another tool. Create it with `/plan-new`, have the tool follow `AGENT-INSTRUCTIONS/PROMPTS/plan.example.md` or your own version, then type `/plan <name>`.

### Autonomous mode

Tell an orchestrator to use autonomous mode when you want it to keep going without asking about routine choices. It then takes the decisions inside the plan's scope itself and records each one, with its reason and how to undo it, in the plan's decision record. Product decisions, your own tests and acceptance, and closing the plan come to you in either mode.

## Running plans in parallel

Each plan has its own branch and working copy, so several orchestrators can run side by side, each in its own chat. You keep working with each orchestrator exactly as with a single plan.

To keep two plans from building conflicting versions of the same code, link each orchestrator to the coordinator: type `/coordinator-link` in its chat once its first phase is detailed. The first link starts the coordinator in the workspace root. From then on the coordinator follows every round of the linked orchestrators in the background. You do not need to talk to it, but you can open its chat at any time to see what it noticed.

A chat with no plan folder of its own cannot be linked, and neither can the coordinator, a plan's release session or a shadow orchestrator session. When a plan is already linked to another chat, unlink that one first.

![The coordinator session shows PLAN CLOSED for plan-c, and its message that plan-a and plan-b are complete with nothing armed.](/docs/assets/screenshots/coordinator-feed.png)

### When a plan is held

When the coordinator finds that two plans are about to change the same code, it holds both before their overlapping phases, and each orchestrator receives **HOLD ARMED** with the partner plan and the reason. Each orchestrator continues to that phase, stops there and tells you so in one line.

Once both have stopped, the coordinator opens a channel between the two orchestrators. The leading orchestrator agrees a shared design with its partner, then has a resolution phase written into each plan, one for what each branch has left to change. They settle the implementation details between themselves, and anything that changes how the product behaves comes to you, in the chat of the orchestrator that asks. When both resolution phases pass the leader's check, the leader closes the channel, the partner receives **RESOLVED**, and both plans continue on their own.

A plan is in one hold at a time. A second overlap with a held plan waits until the first is resolved.

### Shared resources

A workspace can name shared resources, such as a deployed instance or a worker machine, and the commands each lock guards. Machine-wide locks are shared by every workspace. A session locks a resource before using it and unlocks it when its work is done, so two plans that take the lock do not use it at once. A guarded command is refused until the session or one of its ancestors holds every lock the command matches. A held lock can be queued for. It transfers to the first waiting session on release and wakes it. When a resource is taken, the session reports who holds it and why, and either waits, queues, or carries that work on as its own step.

### Deadlocks and reminders

A request that would deadlock is refused, and nothing is queued. The refusal names what the session or its ancestor holds on the cycle. The session releases that lock and requests the whole set again, and then it goes first in the queues it joins. A machine-wide lock can be held by a session in one workspace and queued for by a session in another.

Reminders and cleanup keep a lock from being forgotten. A lock's holder is reminded only while it is working, after the configured long interval while nobody waits and after the short interval while another session waits. A user-test lock sends no reminder.

A session is active while it is working and inactive when its turn ends. After the holder stops:

- Reminders to the holder stop. Its lowest active ancestor is reminded every short interval until the lock is released, and only that ancestor may release the lock.
- Once a short interval has passed, the holder and, when it is another session, the root of its session tree are each woken once. The message names the lock and, when any session waits, the number of sessions waiting for it. The wake is recorded on the lock and sent again only after the lock changes hands.

Cleanup runs the next time a guarded command or a lock tool reads the locks. Each lock whose holder session was deleted or archived is released to the first waiting session, in the workspace's own registry and the machine-wide one. A user-test lock belongs to its run, so that cleanup never releases it.

### The orchestrators dialog

`/orchestrators`, typed in the workspace root, lists the linked orchestrators with whether each is running and its hold. Choose one to:

- **Unlink** it, which stops the coordinator from following it and leaves it working on its own.
- **Interrupt** its current round.
- **Archive** it, which unlinks it and hides it from the session list.

A plan that is held holds its link until its hold is resolved, so unlinking or archiving it is refused while it is in an armed pair. A plan that is closed unlinks itself.

## Testing user stories

When you ask for user stories, the plan carries a user-test phase after its closing survey, and the orchestrator has a writer produce a suite when that phase is reached. Each story describes one thing a person can do and judge in the product, in two versions. The A version gives the starting context and goal, and the B version gives the detailed steps and expected results.

Run `/user-test` from any chat in the plan's worktree when the plan reaches its user-test phase and the suite is ready. The command runs in that chat without changing its role.

- `/user-test` runs the suite with the default number of pairs in flight.
- `/user-test N` runs N pairs at a time, so 2N tester chats are live. The run works through the queue and starts the next tester when a slot frees.
- `/user-test force` runs with the default pair count, and takes the configured locks the session running the command holds into the run.
- `/user-test force N` runs N pairs at a time, and takes the configured locks the session running the command holds into the run.
- `/user-test continue` resumes the paused testers and a paused merger, then continues the queue.
- `/user-test cancel` stops the run and leaves the partial reports on disk.

The A and B versions of one story are two independent jobs, and the pair count only sets how many are in flight. The run closes a finished tester's browser and leaves its chat open. A chat paused by an error holds its slot and its browser for `/user-test continue`.

Each tester has its own visual browser context. The context starts empty, with no stored sign-in or page data, and opens the address under test. A story can name context files, such as a resume or an exported state, that the tester uploads into a file input on the page.

The tester sees an annotated screenshot with a numbered box on each interactive element in the viewport, and clicks or types by that number instead of guessing a selector. Elements outside the viewport are listed as off-screen, and the list stops at 80 elements with a note of how many more the page holds. The tester can also press keys, scroll, go back and read the page text. The browser opens only addresses on the origin of the configured address for the run.

A run with no configured address checks the product through its configured command list instead, and starts no browser.

A run takes exactly the shared resources its configuration lists, no more and no fewer, and holds them under its own run identity. No chat can release those locks or hand them to another session. Another session may queue for a resource. When the run succeeds, is canceled or fails, it releases its locks and the first waiter gets them.

The run starts a tester only while the machine has enough free memory. Once its state is written, only a run that cannot meet that floor fails and gives up its locks, and every other error pauses the run with its locks and its place.

A paused tester holds its slot and its browser, and a free slot starts the next queued tester. Typing into a running tester only ends its current turn and starts another, so the run waits for that tester and does not pause.

A job whose first prompt failed never received its story, so it goes back to the queue. After the problem is fixed, `/user-test continue` resumes the paused jobs, recovers jobs a restart left running, and finishes the queue and the merger. `cancel`, and a run that fails, close that run's browsers and its Chromium. The command reports each result and error as a notice in the terminal.

To close one tester yourself, run `/tester-close` in that tester's chat. It marks the job done, closes its browser, ends its turn and moves the run on to its next queued tester or its merger. A tester cannot close itself.

When the run ends, read the plan's user story report. It shows which stories passed and lists each problem as a candidate with a suggested kind. Approve or drop each problem and confirm its kind. Each problem you keep is handled by its kind:

- A non-interactive problem becomes a remediation phase in the plan.
- A UI-interactive problem is worked in a separate shadow session, which the orchestrator never starts.

The queue, its statuses, the browser handoff and the report flow are described in [User tests](/docs/technical/user-tests.md).

## Releasing a plan

When a plan is ready, type `/release <name>` in the workspace root, or in the plan's own chat. It first brings the plan's branch up to date with the integration branch, so the review and the documentation cover the merged product. A hotfix skips that step because it already runs on the integration branch. The release reviews everything the plan changed, fixes documentation and presentation problems, reports product defects to you instead of fixing them, and asks you about the documentation's sections and titles.

After the fixes, a readability pass restructures the documentation for its readers without changing its facts. Type `/humanize <path>` to record one documentation file you wrote or fixed as fully humanized, without starting an agent. With your approval it merges the plan into the integration branch, resolves conflicts with plans that merged earlier by their shared designs and done contracts, runs the checks and closes the plan. Where the workspace deploys its instance by hand, the release then deploys it under the target's lock.

Run one release at a time. You make every public commit and push yourself, after the release's closing report.

`/release` typed in the integration branch's working copy starts a hotfix: a release with no plan, for work that belongs to no plan, such as a documentation pass over the whole product.
