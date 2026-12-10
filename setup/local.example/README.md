# Local slots

`setup/setup-workspace.py` copies every file here into `AGENT-INSTRUCTIONS/LOCAL/` in a workspace
root, where it becomes the workspace's own, and never overwrites one afterwards. Every slot except this file,
`workflow.toml`, `models.json`, `workspace.json`, `user-test.json` and `ui-reference.md` reaches agents by injection, `publish.md` into the
`/release` session and `shadow-implementer.md` into the shadow implementer; agents read `ui-reference.md` through the
`ui-building` skill, and `/shadow-plan` also copies `shadow-scope.md` into a new shadow plan's `scope.md`. `project.md` is injected to every agent and is silent while
empty; `workflow.toml`, `models.json`, `workspace.json` and `user-test.json` are read by the tooling.

The files are the root templates for the workspace's own files. A workspace fills its copies; this
directory holds the unfilled structural form. `<...>` marks a fact only the workspace can supply.
Fill every marker and replace each example with the workspace's own. Empty a slot that does not
apply instead of deleting it: setup recreates a missing slot, because a new slot of the workflow
reaches a workspace the same way, while an empty one is left alone, injects nothing and passes
`--check`. `workflow.toml`, `models.json`, `workspace.json` and `user-test.json` stay filled, because the tooling reads
them, and so does any slot the delivery map binds without `optional`
(`plugins/workflow/bindings.default.json`), whose role's injection needs it.

The three edit cases, and the rule to ask when a change could belong to more than one, are owned by
`AGENT-INSTRUCTIONS/BUILDING/MY-WORKFLOW.md` under "Where an edit goes". Only a generally applicable structural
change is also made in this directory. The files here are slot templates; this README is a rule
file, not a template.

| File | Holds |
|---|---|
| `workflow.toml` | the named permission capabilities a role declares |
| `models.json` | the model and variant each agent runs on, and each session the workflow opens for `/plan`, `/release`, `/shadow-plan` and the coordinator |
| `workspace.json` | the integration branch, the documentation root and its private part, how many changed rounds go into one root commit, the shared resources plans lock one at a time, including the `fleet` resource a browser user test takes when its `user-test.json` `locks` names it, the shell commands each lock guards and how often a holder is reminded, and the shadow implementer's approval words, scratch directory and gated shell commands |
| `user-test.json` | the optional address under test, the tested maximum number of story pairs in flight, the memory floor a tester waits for, the page settle time before a browser action is read back, the complete list of shared resources every user test takes, and the exact CLI commands a tester may run with their timeout |
| `project.md` | the workspace's own sources of truth, named for every agent |
| `repo-rules-domain.md` | the workspace's product, hard invariants, code style and named exceptions |
| `gates.md` | the verification gate commands and the conditional-gate table |
| `deploy.md` | the deployment ritual and the services it touches |
| `docs-tools.md` | the documentation checker, chart, capture and published-page commands |
| `documentation-pages.md` | the workspace's page set, wording, index, screenshots and reports |
| `style-guide-examples.md` | the workspace's exact phrases the shared style guide forbids or allows |
| `document-writer.md` | the workspace's documentation set, tree, map and review examples |
| `comment-writer.md` | where the comment writer works |
| `report-writer.md` | where the report writer works, and its chart rules |
| `publish.md` | the public checkout, the public repository's address and badges, and the publication boundary |
| `ui-reference.md` | the interface reference elements, styling and motion values, widths and known defects, read through the `ui-building` skill |
| `ops-scout.md` | the workspace's remote hosts, worker roots and the hardware a scout must never touch |
| `shadow-scope.md` | the workspace's own fence that `/shadow-plan` adds to a new shadow plan's `scope.md`, also injected to the shadow implementer |
| `shadow-implementer.md` | what the shadow implementer does differently in this workspace: deploys, held resources, the test instance and what it never touches |
