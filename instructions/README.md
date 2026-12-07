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
- **`SUBAGENTS/`** holds the subagent sources, their partials, `gen_agents.py` which stamps them into
  a workspace's `.opencode/agents/`, and `README.md` with each agent's allowed use.
- **`TOOLS/`** holds `humanized`, which reports the paragraphs a readability pass recorded, and
  `render-svg`, which renders an SVG to a PNG for inspection.
- **`PUBLISHING/`** holds `export.py`, which mirrors a workspace's selection into a public checkout,
  and `selection.example.py`, the example selection data it reads.
- **`PLANS/README.md`** states the plan-folder convention and the plan lifecycle, mounted beside each
  workspace's own `PLANS/`.
- **`AGENTS.md`** is the bootstrap every session loads: the central rules, the authority order and
  how the workflow reaches the session.
- **`README.md`** is this page.

## How it reaches agents

The workflow plugin injects each role's sections into every request, and
`plugins/workflow/bindings.default.json` is the map of who receives what. Each skill under `skills/`
carries the text of the shared file its `source` names. `commands/` holds the `/plan` and `/release`
orchestrator procedures. Every session also loads the workspace's `AGENTS.md`.

## How a workspace mounts it

`setup/setup-workspace.py` lists the shared entries in `LINK_PATHS` and links them into a workspace:
`BUILDING/`, `PLANNING/`, `SUBAGENTS/`, `TOOLS/`, `README.md`, `PLANS/README.md`,
`PUBLISHING/export.py` and the root `AGENTS.md`. The workspace owns `LOCAL/`, its `PLANS/`, the
`PUBLISHING/` selection and public assets, and `.opencode/`, whose agents `SUBAGENTS/gen_agents.py`
stamps from the shared sources. Each worktree links `AGENT-INSTRUCTIONS` to the workspace root and
`AGENTS.md` to the shared bootstrap, the two entries in `WORKTREE_LINKS`.

## Changing it

An edit to workflow material waits until the session has loaded the `my-workflow` skill, whose
rules are in `BUILDING/MY-WORKFLOW.md`.
