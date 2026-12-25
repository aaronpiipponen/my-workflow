# instructions - the shared instruction tree

The tree holds the shared rules, plan templates, subagent sources and tools that the workflow
delivers to every workspace.

The tree is kept once in the workflow repository and mounted by every workspace as its
`AGENT-INSTRUCTIONS/`.

## Folders and top-level files

- **`BUILDING/`** holds the rules for code changes: repository rules, verification and commits,
  working from plans, debugging, UI building, the documentation style and workflow, the README and
  logo guides, the release, the humanizer style guide and the shadow implementer. `BUILDING/README.md`
  maps each file.
- **`PLANNING/`** holds authoring and detailing plans, the plan templates, phase remediation, user
  stories and the shadow orchestrator. `PLANNING/README.md` maps each file.
- **`PROMPTS/`** holds `plan.example.md` and `review.example.md`, prompts for planning a feature and
  reviewing a plan's debt in a tool the workflow plugin does not reach. Git ignores every other file
  there, so a person's own prompts sit beside the examples.
- **`SUBAGENTS/`** holds the subagent sources, their partials, `gen_agents.py` which stamps them into
  a workspace's `.opencode/agents/`, and `README.md` with each agent's allowed use.
- **`TOOLS/`** holds `humanized`, which reports the paragraphs a readability pass recorded,
  `render-svg`, which renders an SVG to a PNG for inspection, and `review-debt`, which lists the open
  plans of every workspace by review debt.
- **`PUBLISHING/`** holds `export.py`, which mirrors a workspace's selection into a public checkout,
  and `selection.example.py`, the example selection data it reads.
- **`PLANS/README.md`** states the plan-folder convention and the plan lifecycle, mounted beside each
  workspace's own `PLANS/`.
- **`AGENTS.template.md`** holds the bootstrap text: the central rules, the authority order and how
  the workflow reaches the session. Setup copies it into each workspace's root `AGENTS.md`, which
  every session loads.
- **`README.md`** is this page.

## How it reaches agents

The workflow plugin injects each role's sections into every request, and
`plugins/workflow/bindings.default.json` is the map of who receives what. Each skill under `skills/`
carries the text of the shared file its `source` names. `commands/` holds the `/plan` and `/release`
command entry points, and each orchestrator's procedure is injected from this tree. Every session
also loads the workspace's `AGENTS.md`.

## How a workspace mounts it

`setup/setup-workspace.py` lists the shared entries in `LINK_PATHS` and links them into a workspace:
`BUILDING/`, `PLANNING/`, `PROMPTS/`, `SUBAGENTS/`, `TOOLS/`, `README.md`, `PLANS/README.md` and
`PUBLISHING/export.py`. The workspace owns `LOCAL/`, its `PLANS/`, its `USER-STORIES/`, its
`humanized.json` record, the `PUBLISHING/` selection and public assets, its root `AGENTS.md`, and
`.opencode/`, whose agents `SUBAGENTS/gen_agents.py` stamps from the shared sources. Setup creates
the root `AGENTS.md` as a copy of `AGENTS.template.md`, and replaces a link into the workflow
repository with that copy. Each worktree links `AGENT-INSTRUCTIONS` and `AGENTS.md` to the workspace
root, the two entries in `WORKTREE_LINKS`.

## Changing it

An edit to workflow material waits until the session has loaded the `my-workflow` skill, whose
rules are in `BUILDING/MY-WORKFLOW.md`.
