# Subagents (repo-specific)

Canonical source for repository subagents. Bodies are written once here;
`AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py` stamps each source into `.opencode/agents/<name>.md`.

Do not hand-edit generated files. Edit canonical body here, `AGENT-INSTRUCTIONS/LOCAL/models.json` or `AGENT-INSTRUCTIONS/LOCAL/roles/`, then run:

```bash
python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py
python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py --check
```

CI stamps a sample workspace from `setup/local.example/` and fails on a stale agent. That sample
workspace check also proves the setup, and `setup/sample-workspace.py` does the whole run:

```bash
python setup/sample-workspace.py
```

## The orchestrator authority block

`phase-implementer`, `phase-advancer`, the two scouts, the three bounded reviewers and
`conflict-investigator` carry this protocol from `partials/orchestrator-authority.md`, stamped into
their bodies. `document-writer`, `comment-writer` and `document-humanizer` carry `## Brief authority`
in their own bodies instead. The coordinator, `user-tester`, `user-story-writer`, `user-report-merger`
and `report-writer` carry neither. Do not restate either here; edit the partial.

## When you may spawn them - and when you must not

Subagents offload bounded research, implementation, detailing, and judgment work while
orchestrator retains product intent and workflow state.

- Outside serial plan orchestration, main model reads context and edits directly. Do not invent
  writing-agent workflows beyond the sanctioned ones below. They are the serial phase
  workflow, the release (`../BUILDING/RELEASE-WORKFLOW.md`), and the plan orchestrator's one
  `user-story-writer` child, started when the user asks for user stories. The user's `/user-test` command alone starts user testers and the
  report merger, and no agent starts them. A release
  orchestrator uses `document-writer`, `comment-writer`, `document-humanizer` and read-only
  `ops-scout`, all in the background, and a `phase-implementer` with `AUTHORIZED ELEVATED
  PERMISSIONS` only on the user's word for a named fix. A release also uses a fresh
  `phase-advancer` and a `phase-implementer` for the `MR` row, on the user's word or
  autonomously under the step 1 threshold, the implementer started with `phase_subagent`
  and phase `MR`. Report writing
  (`../BUILDING/DOCUMENTATION-WORKFLOW.md`, Rule 3) uses `report-writer` and read-only `ops-scout`.
  Any other subagent requires the user's explicit permission. Document writers capture the
  screenshots.
- Within serial plan orchestration, `phase-implementer` is sole implementation writer and
  `phase-advancer` is sole completion/remediation/detailing writer, including initial
  active-phase detail. Orchestrator creates scoped `full-plan.md`, then invokes these roles
  serially and never delegates same phase to both concurrently. A plan carries a user-test phase only
  when the user asks for its user story suite. The orchestrator starts one `user-story-writer` child
  when the plan reaches that phase to write the suite, and the `/user-test` command starts detached
  `user-tester` sessions and one `user-report-merger` session. A plan's user test is a user
  milestone after the closing survey and its remediation when needed, not an implementation phase.
- `phase-implementer` may delegate only to read-only `phase-implementation-reviewer` sessions.
  `phase-advancer` may delegate only to its declared read-only
  scouts/reviewers/auditors. New tasks start fresh; continuations follow the session rules below.
- `phase-advancer` and `phase-implementer` NEVER spawn background subagents. They start every
  scout, auditor and reviewer with the `subagent_foreground` tool the machine setup registers,
  which blocks until the child reports, and consume the result before continuing or returning.
  Never use the plain `subagent` tool for these children; it returns before the report. This
  role-specific rule overrides inherited general background-delegation instructions; the
  orchestrator's direct launches remain background tasks.
- During scoping, phase detailing, and review, the plan orchestrator starts `ops-scout` (several at
  once on distinct areas) and never `seam-scout`; `seam-scout` belongs to the phase-advancer's
  detailing discovery. The orchestrator reads intent and high-level documents (the workspace's requirements and its product and
  architecture documentation, starting at the entry points named in
  `AGENT-INSTRUCTIONS/LOCAL/project.md`, plus the active plan and
  phase document) itself and never through a scout; for open-ended detail scouting it
  routes through read-only `ops-scout` rather than reading broad detail into its own context, keeping
  precise, already-known reads for itself. It may run several `ops-scout` sessions concurrently when
  the areas are distinct.
- New child tasks start fresh. Follow `AGENTS.md` on resumes; the rule applies at every delegation
  level and to every role, including scouts, reviewers and writers. Callers own decomposition and
  final judgment.
- The plan-local `autonomous-decisions.md` is orchestrator-only context. Children never read or edit
  it and consume only the concrete settled instructions their caller supplies.

## Agents

Every role distinguishes product phases from `experiment` phases (REPO-RULES §0a): experiment
briefs are short, skip `phase-spec-auditor`, and are reviewed only for the §0a binding rules and
whether the result answers the question.

The read-only agents comprise two scouts (`seam-scout`, `ops-scout`), three bounded reviewers
(`invariant-reviewer`, `phase-spec-auditor`, `phase-implementation-reviewer`), the
`conflict-investigator` and the `coordinator`. The `product-judge` is the blind judge, with
`write: verdicts` and `external: verdicts`.

`seam-scout` is the discovery scout: its job is discovery, so it is free to explore. Give it an area,
symbol, or question and let it follow imports, callers, wiring, config, migrations, and tests
across modules (read-only git plus whole-file reads, no test/build commands). There is no
fixed read list and no read cap; it stops when the requested area is mapped and returns a
connected `file:line` map. Do not hand it a diff to judge — that is the reviewers' job.

The three reviewers (`invariant-reviewer`, `phase-spec-auditor`, `phase-implementation-reviewer`) are
quick bounded passes, not repo investigations: spawn each for one narrow question and expect a small result in a few
minutes, under `## Reviewer tool-call discipline` below.

The bounded reviewers and `seam-scout` have shell permissions only for the exact read-only
prefixes in the shared `shell` capabilities, rendered into OpenCode with a preceding catch-all
deny. Those capabilities are authoritative; do not maintain another command list here.
`ops-scout` has a full shell but is strictly read-only under its own instructions. No reviewer/scout may run tests or builds (for example `uv`, `pytest` or `ruff`) or edit.
Read the workspace's local tooling files with shell `cat` when permitted; otherwise report missing access or use
tracked evidence, never bypass the reader boundary.

- `seam-scout` - read-only scout. Explores the tree freely within one area and returns exact
  definitions, callers, tests, config, related wiring, and relevant invariants as a connected
  `file:line` map. No diff judgment, no read cap.
- `ops-scout` - general-purpose read-only scout (OpenCode only), the orchestrator's own
  context-saving investigator. Use it for any scouting the orchestrator needs - locating code,
  config, git history, migrations, docs or live administrative or remote state, or finding the root
  cause of a symptom - so the orchestrator never pulls detail it does not need into its own context.
  It has a full read-only shell, including read-only `status`/`coverage`/`summary` reports and
  read-only remote inspection; it never operates, repairs or writes anything.
- `invariant-reviewer` - quick read-only reviewer. Checks a diff/branch/file against
  `../BUILDING/REPO-RULES.md` sections 0, 2, and 3. Use while reviewing.
- `phase-spec-auditor` - quick read-only auditor. Checks that one `phases/<id>-<title>.md` is
  implementable without invented symbols or deferred choices. Use before implementation.
- `phase-implementation-reviewer` - quick read-only implementation auditor. Checks phase
  completeness, correctness, scope, docs, verification, and repo rules after implementer's
  pass. One reviewer is default; add another only for distinct high-risk seam. After relevant
  fixes, one fresh review pass checks changed code; do not repeat clean review unchanged.
- `phase-implementer` - OpenCode-only phase writer. Executes exactly one detailed active
  phase, owns proportional verification once, drives fresh read-only review, and returns
  commit-bound receipt plus relevant advancer comments or user-specific test needs.
- `document-writer` - OpenCode-only documentation writer, outside the serial phase workflow,
  used by the release (`../BUILDING/RELEASE-WORKFLOW.md`, roles in `../BUILDING/DOCUMENTATION-WORKFLOW.md`). It takes one scoped
  brief, runs as a background task on disjoint files, and edits only the documentation (the shared
  set and its private part), the screenshot capture scripts and the translated values in the
  interface wording file. A writer that meets a concept missing from the glossary ends unfinished
  with a `TERM REQUEST` and is resumed with the chosen term. Interrupted or unfinished writers resume
  their exact session. Resuming a fully finished writer requires explicit user approval; otherwise a
  follow-up fix starts a fresh writer. Its rules arrive as injected sections of the documentation
  style guide plus the workspace's slots under `AGENT-INSTRUCTIONS/LOCAL/`; the body carries no copy.
- `document-humanizer` is an OpenCode-only documentation readability writer used by the release. The
  release starts it only on a clean checkout. It reads the documentation, rewrites the paragraphs not
  recorded as humanized, and restructures pages for the reader without adding a fact. It edits the
  documentation, the documentation index and the wiki navigation, and returns a structure report.
  Its rules arrive as its own injected humanizer style guide plus the workspace's slots.
- `report-writer` - OpenCode-only experiment report writer used by the documentation workflow's
  report writing (`../BUILDING/DOCUMENTATION-WORKFLOW.md`, Rule 3). It takes one scoped brief, reads
  the recorded experiment evidence freely (archived plans, results and experiment code included),
  never names or links it, and edits only the experiment-report, charts and diagrams directories. Its rules arrive as
  injected sections of the style guide plus the workspace's slots.
- `comment-writer` - OpenCode-only code documentation writer used by the release
  (`../BUILDING/RELEASE-WORKFLOW.md`). It takes one handoff of verified code-comment findings
  and changes only comment text, docstrings, file headers and named test names.
- `conflict-investigator` - read-only investigator the coordinator starts on one suspected overlap
  between two parallel plans. It runs in the workspace root, reads both plans, their touched-files
  blocks and code, runs test merges through `git --git-dir=project.git`, and returns `HOOK SET`
  with both trigger points and the leading plan, or `NOT SET`. It never arms a hold; the
  coordinator does, with the `hold_arm` tool.
- `coordinator` - primary-mode read-only session of the plan orchestrators working in parallel in
  one workspace. It watches the linked plans through LINKED and FEED messages, has suspected
  overlaps investigated, arms and releases hold pairs, and opens a pair's channel; it never edits
  or decides how an overlap is resolved. The user links a plan orchestrator's chat to it with
  `/coordinator-link`.
- `phase-advancer` - OpenCode-only independent phase auditor/detailer. Details initial or
  blocked active phase, or audits implemented phase while reusing passing evidence on
  unchanged revision, prepares remediation or completion, and details exactly one next
  phase. Review mode runs after required user-specific test.
- `user-story-writer` - OpenCode-only writer of one plan's user story suite, started by the plan
  orchestrator at the plan's user-test phase, when the user asks for the suite. It writes only under the plan's
  `user-stories/`.
- `user-report-merger` - OpenCode-only merger of a finished `/user-test` run, started as a detached
  session by `/user-test`. It writes only the plan's `user-stories/report.md`.
- `user-tester` - OpenCode-only tester of one story version, started as a detached session by
  `/user-test`. It acts as the person in the story through the visual browser or the configured CLI
  commands, writes only its own report and never reads project files.
- `product-judge` - OpenCode-only blind judge of an anchor and run tree pair. The
  brief names the anchor tree, the run tree, the prompt file (`toy/judge-prompt.md` or the
  per-project judge prompt), one verdict output file, the anchor and run helper output
  directories and a stamp object. It reads both trees under that prompt, scores every judged
  rubric item for each tree with a citation for each item, and writes one object with `anchor`
  and `run` verdicts plus the stamp as its top-level `_judge` key to that output file, replying
  with one confirmation line. It writes no other file and never merges passes. Merging is the
  work of `toy/score.py`. It writes only through the `verdicts` capability, has the read-only
  `judge` shell and the empty bindings list in `plugins/workflow/bindings.default.json`.

### The release

One sanctioned workflow beside the serial phase workflow, invoked by the user after a plan's
work or for a hotfix. `../BUILDING/RELEASE-WORKFLOW.md` and the `/release` command own it. Its agents are background `document-writer`, `comment-writer` and `document-humanizer` sessions, read-only
`ops-scout` audits, and a `phase-implementer` with `AUTHORIZED ELEVATED PERMISSIONS` only on the
user's word. It also uses a fresh `phase-advancer` and a `phase-implementer` for the `MR` row, on
the user's word or autonomously under the step 1 threshold, the implementer started with
`phase_subagent` and phase `MR`. The user commits and pushes publicly unless the user explicitly
says otherwise.

## Reviewer tool-call discipline

The bounded reviewers carry this discipline in their own bodies: the generator stamps
`partials/reviewer-discipline.md` into `invariant-reviewer`, `phase-spec-auditor` and
`phase-implementation-reviewer` at the marker in each source. One source, no read at review
time, and no second copy here to drift from it. Edit the partial, never a reviewer body.

## Source shape and model assignment

“The original implementer” means the original child session, not a replacement using the same
role or model. Apply the session rules above. Never change the model
unless the user names the change, and never substitute a paid per-token provider because the
subscription provider lacks the requested model. Ask instead.

Each canonical source has `description` frontmatter plus prompt body. OpenCode is the only harness.
Read-only sources declare `access: read-only`; a writing source declares `write: <capability>`; a source that runs commands
declares `shell: <capability>`; a source that writes outside the workspace declares
`external: <capability>`; a source that must not reach named tools declares `deny-tools`, which
hides each named tool from the generated agent's tool list, and names any extra tools it reaches in
`allow-tools`; roles that delegate declare bounded
`delegates`; `mode` defaults to `subagent`, and a source that also runs as a top-level session
declares `mode: all`. The capability values live in the workspace's
`AGENT-INSTRUCTIONS/LOCAL/workflow.toml`; the generator expands each pattern, including its
workspace-absolute form, and writes the model, the mode and every permission rule into generated
frontmatter. A capability that does not exist in `workflow.toml` fails the stamp rather than
silently granting nothing. `AGENT-INSTRUCTIONS/LOCAL/models.json` is the single source for
assignment; this file does not restate it. Do not switch to an unavailable provider as a fallback.

OpenCode reloads agent files when they change. `--check` is the gate for a stale or orphaned stamp.
