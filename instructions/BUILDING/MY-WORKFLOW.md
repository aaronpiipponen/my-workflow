# MY-WORKFLOW - working on the workflow

The rules for changing the workflow itself: its repository, the shared tree every workspace mounts,
and the files a workspace owns beside that tree. This file reaches an agent as the `my-workflow`
skill. The workflow plugin holds every edit to workflow material until the session has loaded that
skill. Write those files with the edit tool; the plugin refuses a shell command that writes into the
instruction tree.

A rule has one home. Put it where it belongs the first time: a misplaced rule misleads every
workspace. The shared files are the source of truth for what agents receive, not a reading list: the
workflow plugin snapshots each role's sections into a session's system text on its first request
and restores that text on following requests, delivers on-demand procedures as
skills whose content is the shared text, and owns the `/plan` and `/release` commands, which add
their orchestrator's files to the session. Every session also loads the workspace's `AGENTS.md`.

## Where the workflow is

- **The workflow repository** holds the shared tree in its tracked `instructions/` folder, beside
  `commands/`, `skills/`, `plugins/`, `setup/`, `toy/` and `docs/`. A workspace mounts the tree as
  its own `AGENT-INSTRUCTIONS/`: each shared entry there is a link into `instructions/`. The live
  checkout, the one OpenCode loads the plugins from, is the parent of the folder those links resolve
  to. Its branch is `main`, which is also the integration branch.
- **The workflow workspace** is the directory that holds the live checkout as `main/`, its bare
  `project.git` and one worktree per plan of the workflow repository. It is a workspace like any
  other: its own `AGENT-INSTRUCTIONS/` mount with `LOCAL/` and `PLANS/`, and its own `AGENTS.md`.
  A clone of the repository anywhere else is not part of it.
- **A workspace** owns its `AGENT-INSTRUCTIONS/LOCAL/` slots, its `AGENT-INSTRUCTIONS/PUBLISHING/`
  selection and public assets, its `PLANS/`, and its root `AGENTS.md`, which setup copied from the
  shared `AGENTS.template.md` and which every worktree of that workspace links to. A change to the
  template reaches no existing workspace; a workspace that wants it merges it into its own copy.

## What the plugin holds

Until the session has loaded this skill, an edit or write is refused when its target, resolved
through links, is:

- anything under the workflow workspace: every checkout and worktree of the repository, the root's
  `AGENT-INSTRUCTIONS/` with its `LOCAL/`, and the root `AGENTS.md`;
- a workspace's `AGENT-INSTRUCTIONS/`, its `LOCAL/` included, and its `AGENTS.md`.

These are held because each of them changes what agents receive: the shared files reach every
workspace, and a workspace's slots and bootstrap reach every session of that workspace.

Not held:

- `PLANS/`, which is working state, not rules;
- files the checkout's `.gitignore` ignores, such as `node_modules/`, caches, the plugins' local
  `bindings.json`, `config.json` and `state.json`, logs and `.opencode/`, so tests, installs and
  setup never need the skill;
- a workspace's product code and documentation;
- reading, tests, checks, `git status` and `git diff`.

The shell guard covers only the instruction tree and the documentation. A shell command that writes
another tracked workflow file is not held, so write workflow files with the edit tool.

## Two homes

- **Shared** - a file in the workflow repository. It applies to any workspace that uses this
  workflow. It is a rule file, not a template; the workflow's own document templates and
  `AGENTS.template.md` are the separate exceptions. Never fill a rule file with one workspace's
  values.
- **The workspace's own** - a slot in that workspace's `AGENT-INSTRUCTIONS/LOCAL/`, its
  `AGENT-INSTRUCTIONS/PUBLISHING/` for the export selection and public assets, or its `AGENTS.md`.
  It names that workspace's paths, commands, products, ports, models and prose. A `LOCAL/` slot's
  root template is under `setup/local.example/`; the publishing selection's example sits beside it
  in `instructions/PUBLISHING/selection.example.py`.

## Which file

| The rule | Goes to |
|---|---|
| applies to any workspace of this workflow | the shared file that owns that area |
| names a path, command, product, port, model, host or tool of one workspace | that workspace's `LOCAL/` slot |
| states a generic rule and cites the workspace's value | the generic sentence in the shared file, the value in `LOCAL/`, and the shared sentence names the `LOCAL/` file |
| is true of one workspace's process, documentation set or deployment | `LOCAL/` |
| changes one workspace's bootstrap | that workspace's `AGENTS.md` |
| changes the bootstrap every new workspace starts from | `instructions/AGENTS.template.md` |
| exists in both places with different wording | stop and ask the user which one is authoritative |

Examples:
- "Run the fast gate before a commit" is shared; the commands are `LOCAL/gates.md`.
- "No hardcoded identifiers or thresholds" is shared; the product's invariants are
  `LOCAL/repo-rules-domain.md`.
- "Read the glossary before writing" is shared; the glossary path is
  `LOCAL/documentation-pages.md`.

## Where an edit goes

- **A workflow-owned file** (the shared tree in `instructions/`, plus `commands/`, `skills/`,
  `plugins/`, `setup/`, `toy/` and `docs/`, except the slot files in `setup/local.example/`; its
  README is a rule file, not a template) is edited in the workflow repository, through the
  workspace's link when the file is linked, so every workspace receives it. The change is generic
  and repo-agnostic: no workspace's product, paths, values or names. Generic is not neutral for other
  users: this user's policy, model choices and personal conventions belong in shared text, and a
  feature other users do not get is not a defect. Workflow-owned rule files are authoritative and
  are not templates; the workflow's own document templates, such as `PLANNING/phase-template.md`,
  are copied and filled by the process, not by a workspace.
- **A workspace-specific file's structure** (sections, fields, required keys or shape) is edited in
  the workspace. A workspace may adapt its copy to its own workflow, so mirror a structural change to
  its root template under `setup/local.example/` only when the change applies generally; a
  workspace-specific section or name stays in the workspace. The publishing selection is the
  exception: its example is `instructions/PUBLISHING/selection.example.py`.
- **A workspace-specific file's content** inside its existing structure (values, paths, commands,
  product facts) is edited only in the workspace's copy. The root template stays the unfilled form.

When a change could belong to more than one case, stop and ask the user instead of choosing.

Show the user the exact text of an instruction or workflow change and get approval before editing,
unless the user has already said to write the changes.

## Adding a generic rule

- Put it in the shared file that owns the area. Keep the existing heading and section numbering; do
  not renumber a section another document cites.
- Do not paste it into a role body. Role bodies are stamped and injected; a second copy drifts.
- If several roles need the identical block verbatim, make it a `SUBAGENTS/partials/` partial and
  leave a `<!-- partial: id -->` marker where it belongs in each source.
- If a role must receive a file or a section it does not receive yet, change
  `plugins/workflow/bindings.default.json`: `agents` for an agent (`build` is the main chat agent),
  `roles` for a workflow command's session. That file is the only map. A rule that must apply is
  injected; one that relies on the model opening a file is not delivered.
- A procedure that only some work needs is a skill: `skills/<id>/SKILL.md` holds its front matter,
  with `source` naming the shared file, and a one-sentence body. The plugin registers the skill with
  that file's text as its content, so the skill never copies the rule.
- A workflow command is `commands/<name>.md`; the plugin registers it and marks the session's role
  `<name>`. Its body holds the orchestration rules only, never a list of files to read.
- A tool earns its place only where it beats prose, and a script where a tool would only wrap one
  shell command.
- Keep the shared text free of paths the setup does not guarantee. The guaranteed set is
  `AGENT-INSTRUCTIONS/` with its payload directories, `PLANS/` with each plan's `scope.md` and
  `handoff.md`, `AGENTS.md` and `.opencode/`. Anything else belongs either to the workspace or to
  the workflow tooling, and a shared sentence names the workspace's `LOCAL/` slot instead of a
  project path.
- Produced or consumed by the tooling? A new shared file that a workspace must receive is also added
  to `setup/setup-workspace.py`, or it reaches no workspace.

## Adding a workspace-specific rule

- Put it in the right slot under `AGENT-INSTRUCTIONS/LOCAL/`. Edit the workspace's copy. A
  structural change that applies generally also changes the root template under
  `setup/local.example/` in the same change; a workspace-specific structure or a content change
  stays in the workspace.
- `workflow.toml`, `models.json`, `workspace.json` and `user-test.json` are always present and
  filled, because the tooling reads all four. None is deleted even though the delivery map does not
  name them.
- A new slot is added in three places: the file in `setup/local.example/`, the slot table in
  `setup/local.example/README.md`, and a binding if an agent must receive it.
- Never copy a shared rule into `LOCAL/`. Never leave a generic rule only in `LOCAL/`.

## Ask first

Stop and ask the user which file to edit when you cannot tell:

- whether a rule is generic or belongs to one workspace;
- whether it belongs in a role body, a shared document, `LOCAL/` or the workspace's `AGENTS.md`;
- whether an edit is a workflow-owned change, a workspace file's structural change, or only its
  content, when more than one case seems to fit;
- whether a rule that appears in both places should be removed from one of them;
- whether a new file is shared or workspace-specific.

Do not guess, and do not write the same rule in both places "to be safe". A duplicated rule is the
failure this tree exists to prevent.

## Small fixes and plans

- **A small fix or hotfix** is made in place in the live checkout on `main`, from any workspace and
  in any workflow file: the shared tree, `setup/local.example/`, `commands/`, `skills/`, `docs/` or a
  plugin. No branch and no worktree. Every new session and the next plugin load run the fixed code,
  so keep the checkout working at every save.
- **A bigger change** is a plan in the workflow workspace, worked in that plan's worktree like any
  plan. Sessions there run on the live rules from `main/` while they edit the worktree's own copy.

## Keep the workflow repository in step

A change to a workflow-owned file also updates, in the same change, everything in the workflow
repository it makes stale:

- the root `README.md`, by `BUILDING/README-GUIDE.md`;
- the pages under `docs/`, by the documentation style guide;
- the diagrams and screenshots under `docs/assets/`, re-rendered and inspected, each screenshot
  retaken by its capture script;
- the plugin tests, so each plugin's suite covers the changed behavior and passes;
- the slot templates in `setup/local.example/` and the slot table in its `README.md`;
- the CI in `.github/workflows/ci.yml` when a suite, script or check is added or moved;
- the version in each changed plugin's `package.json` and the README's version badge, when the change
  is a release of the workflow.

## Before you finish

Edit prose by reading and rewriting it with the edit tool; a script or blind replacement mangles it.
Verify nothing was lost, then run the checks the change needs, from the checkout you changed:

```sh
npm test --prefix plugins/<plugin>                  # each changed plugin
python setup/sample-workspace.py                    # setup, slot templates, agent sources
python .github/scripts/check-links.py               # any Markdown
python -m py_compile <each changed Python file>
git diff --check
python setup/setup-workspace.py --check <workspace> # a change to what a workspace links or holds
cd <workspace> && python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py --check  # an agent source
```

All of them must pass. Show the user the diff, then commit on `main` as the user with a one-line
message the user approved. Never push; the user pushes.

After editing anything an agent receives (a shared file, a `LOCAL/` slot or an `AGENTS.md`), ask the
user whether to run `/workflow-reload` in the session you are working in, and never run it unasked.
The plugin snapshots the assembled system text and tool definitions per session so the read cache
holds. A reload drops the editing session's snapshots and rebuilds them, which costs one full
uncached request. Until it runs, the editing session reads the rules in its snapshot, and a fresh
session is the only other thing that reads the changed ones. Ask once, after all the files are
saved. A plugin change takes effect at the next plugin load, and a session with a snapshot holds
its snapshotted text and tools across that load.

## A plugin that will not load

A plugin too broken to load registers no hooks, so it holds nothing and can be repaired directly.
When a plugin change breaks OpenCode itself, run `python setup/plugins.py off` from the workflow
repository, fix the plugin, run its suite, then `python setup/plugins.py on`. OpenCode applies the
switch at its next configuration reload.
