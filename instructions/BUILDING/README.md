# BUILDING — build & implementation guidance

The rules for code changes. Each file below owns one area and is the source of truth the workflow
plugin delivers. This README maps the area to its file and says how the file reaches an agent.
`plugins/workflow/bindings.default.json` is the exact map of who receives what.

## The files

- **`REPO-RULES.md`** — operative rules for all work: the no-hack and read-before-write discipline,
  one source of truth, the workspace's domain invariants in
  `AGENT-INSTRUCTIONS/LOCAL/repo-rules-domain.md`, style, the review checklist and the priority
  order. Its §0a separates **product** work (full rules) from
  disposable **experiment** work in the experiment directory named in that local file. Injected
  into the main chat agent, the phase roles, the reviewers and the `/plan` session.
- **`VERIFICATION-COMMITS-DEPLOY.md`** — how to prove a change works and ship it: the verification
  protocol and the workspace's gate commands, the frontend human-verification ritual,
  commit/safety-checkpoint rules, the deployment boundary and the completion-summary format.
  Injected into the phase implementer and advancer and the `/plan` session.
- **`WORKING-FROM-PLANS.md`** — how to implement safely from a plan: load only `full-plan.md`
  (top matter + design rules + status table) plus the one active `phases/<id>-<title>.md`. Do exactly
  that scope, run the gate and compress to `phases/done/`. Injected into the phase implementer and
  advancer and the `/plan` session. Authoring and detailing phases is a separate activity in
  `../PLANNING/`.
- **`MY-WORKFLOW.md`** — working on the workflow itself: where the workflow and its workspace are,
  what the plugin holds, shared versus workspace-owned files, small fixes on `main` and bigger
  changes as plans, the checks and the commit. The `my-workflow` skill.
- **`DEBUGGING.md`** — scientific debugging loop for bugs, flakes and unexplained behavior:
  predict, observe, resolve, narrow, fix, verify without guessing. The `debugging` skill.
- **`UI-BUILDING.md`** — building user interface: reuse a reference element before inventing one,
  motion parity, layout stability, feedback parity, context sense and an objective browser proof.
  The workspace's reference elements and known interface defects are in
  `AGENT-INSTRUCTIONS/LOCAL/ui-reference.md`. The `ui-building` skill.
- **`DOCUMENTATION-STYLE-GUIDE.md`** — the text rules, binding for any governed prose a change
  writes or edits: a documentation page, README prose, a file header, a doc comment, a
  configuration or script comment, or a test name, whether or not the change touches the
  documentation. Injected into the writers, the phase implementer, the two diff reviewers and the
  `/release` session. The `documentation-style` skill is loaded elsewhere.
- **`DOCUMENTATION-WORKFLOW.md`** — who writes what, the rule that docs change in the change that
  changes behavior, report writing and the checker commands. Injected into the document and
  report writers and the `/release` session. The `documentation-workflow` skill is loaded elsewhere.
- **`README-GUIDE.md`** — the repository-root `README.md`: its centered header, its contents list,
  its sections in order, its alert, image and link rules, the screenshots and architecture diagram
  it has when they help, and the release's overall visual pass, with the style guide applied as
  guidance and the user's review in place of the checker. The `readme-guide` skill, loaded by the document writer
  when its brief covers the root README.
- **`LOGO-GUIDE.md`** — the product's logo in `docs/assets/brand/`: hand-written SVG outside the diagram
  palette, four candidate themes with one daring, the render and check each candidate passes, and
  the user's choice. The `logo` skill, loaded by the document writer when its brief covers the
  logo.
- **`RELEASE-WORKFLOW.md`** — the release after a plan's work or for a hotfix: polish, export
  completeness, public security checks, private push, plan closure and the manual public
  deployment, up to the user's public commit and push. Injected into the `/release` session.
- **`HUMANIZER-STYLE-GUIDE.md`** — the whole rule set for the release's documentation readability
  pass: the humanizer's rewrite, structure and phrasing rules, and its report. Injected into
  `document-humanizer`.
- **`SHADOW-IMPLEMENTER.md`** — the working session that runs beside the shadow orchestrator: one
  checklist item at a time, an approval gate before edits, proportionate checks and the report to
  the user. Injected into the shadow implementer session.

## Orientation while building

The workspace's own sources — configuration ownership, the documentation set and its areas, the
requirements and the repository map — are named in `AGENT-INSTRUCTIONS/LOCAL/project.md`. Read the
part a change touches before changing behavior.

Source, signatures and configuration are authoritative. The actual tree overrides a stale map. A
change that alters documented behavior updates the affected pages in the same change.
