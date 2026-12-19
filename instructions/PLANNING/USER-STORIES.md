# User stories and the merged report

A plan carries one user story suite when the user asks for one. The suite feeds `/user-test`, and the report a run produces is the approval gate for the plan's user-facing work.

User tests verify what a user sees and does, not what automated tests already prove. Stories target user-visible outcomes: operating controls and seeing their effects and state, layout and readability at real sizes, and the finished feel of the interface. Internal behaviour already covered by headless or unit checks — deterministic traces, solver or serialization internals, exact internal values — belongs to those checks. A story that only restates such a check as browser steps adds nothing and must not be written.

## The suite

The suite lives under `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/<epic>/<story>/`:

```text
user-stories/
  report.md                 # the merged list of a finished run
  <epic>/<story>/
    A.md                    # the starting context and the goal
    B.md                    # detailed steps and expected results
    <context file>          # optional, a file the tester uploads into the page
```

- `A.md` gives a tester who has never seen the project the starting context and the goal. The tester explores freely.
- `B.md` gives the detailed steps and the expected result of each step. The tester reproduces the same check.
- A context file is named by the stories that need it and is a file the tester can upload into the page with `tester_browser_upload`. The tester names the ref of a file input or of the control that opens the file picker. A tester's browser opens empty.
- The writer writes only inside the plan's `user-stories/`.
- At plan closure the release moves the suite with `git mv` to `AGENT-INSTRUCTIONS/USER-STORIES/archive/<plan>/` before archiving the plan. A writer for another plan reads the archive and copies what applies.

A plan that includes user tests carries the user-test phase as row `UT` after the closing survey and its remediation when needed, with status `ready`, gate level `-` and no phase file. It has no advancer and no implementer. Its entry in the plan body is scoped like any other phase's: it names the user-visible coverage the stories will exercise — the controls, flows and presentation a user operates and judges — that automated tests do not prove.

## Writing the suite

When the plan reaches its user-test phase, the plan orchestrator starts one `user-story-writer` child and waits for its completion message. One story covers one user-visible outcome a person can reach and judge. Name the outcome, not the code. Write only outcomes the product's automated checks do not already prove, within the coverage the plan's UT entry names. Write the story in the product's words and name no file, function, route or test. A CLI story names the exact command and the expected exit code and output in its B version, and the tester runs it with `tester_cli`.

## Running a run

The user runs `/user-test [N|force|force N|continue|cancel]` from any session in the plan's worktree when the plan reaches its user-test phase, after the closing survey and its remediation when needed. The command runs no model, and its start, result and errors are toasts. Each story's A and B versions are two independent detached tester jobs. N only sets how many jobs are in flight. A run that uses the browser has its own Chromium, and each tester drives the product in its own visual browser context: a snapshot lists the interactive elements with refs, the annotated screenshot draws them over the page, and `tester_browser_click` and `tester_browser_type` act on a ref or a point. The testers write `report-A.md` or `report-B.md` beside the story. A tester records the steps it did, pass or fail for each, every bug with its shortest reproduction, improvement ideas, and what works well.

The run takes exactly the resources `locks` names and adds none. A run that uses the browser lists `fleet` itself. A run with no `base_url` runs CLI checks only and starts no Chromium. A run with a `base_url` assumes the instance already answers, started and lock-held by whoever runs it, and a lock held by the starter blocks a plain start like another session's lock.

A tester that ends with an error is paused. It keeps its slot and its browser, and nothing replaces it, while the other free slots keep taking queued testers. `/user-test continue` resumes a paused tester and also recovers a run whose jobs were left running by a restart. Only free memory below the configured `min_free_gib`, with a tester to start and none running, fails a run. `cancel` closes that run's own browsers. The user's `/tester-close` command marks the tester done, closes its browser and ends its turn. A tester cannot close itself.

## The merged list

The `/user-test` command starts one `user-report-merger` session after the run. The command tells the orchestrator nothing. The merger writes `AGENT-INSTRUCTIONS/PLANS/<plan>/user-stories/report.md` in this shape:

```markdown
# User test: <plan>

## Coverage
| Story | A | B |
|---|---|---|

## Problems
### P1 <title>
- Story: <epic>/<story> (<A|B>)
- Steps:
- Expected:
- Actual:
- Kind: ui-interactive | non-interactive
- Status: candidate | real | dropped
```

- A coverage cell is `pass`, `fail` or `not run`.
- The problems list does not repeat a passing check.
- The merger writes `candidate` and suggests the kind.

The command ends at the list. The user approves or drops each problem and confirms its kind, then hands the list to the orchestrator. The orchestrator adds a remediation phase for an approved non-interactive problem. The user works an approved UI-interactive problem in a separate shadow session. The orchestrator never starts a shadow. The user-test phase stays `ready` until the report is approved and its remediation phases are done, and the orchestrator then marks `UT` done.
