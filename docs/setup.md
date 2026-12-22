# Setup

This page installs the workflow on a machine, sets up a workspace and the workflow's own workspace, and explains how to work on the workflow itself.

## Prerequisites

- Git with submodule support.
- Node.js 22 or later.
- Python 3.11 or later with its standard library.
- OpenCode 2.4.1 or later, able to start its background service.

## Set up the machine

1. Clone the repository with its submodules.

   ```bash
   git clone --recurse-submodules https://github.com/aaronpiipponen/my-workflow.git my-workflow
   cd my-workflow
   ```

   The clone holds `plugins/opencode-keepalive/` and `plugins/shadow-orchestrator/` checked out at their pinned commits.

2. Run the machine setup.

   ```bash
   python setup/setup-machine.py
   ```

   The script:

   - Checks that every plugin directory is checked out.
   - Copies a plugin's `config.example.json` to its `config.json` where that file is missing.
   - Creates `plugins/workflow/bindings.json` from `bindings.example.json` where that file is missing.
   - Adds the plugin entries that `~/.config/opencode/opencode.json` lacks, and adds the managed option a plugin entry for this repository lacks.
   - Removes a `skills` entry that names this repository's `skills/` folder, because the workflow plugin registers those skills itself.

   It backs the global file up before writing it when the file is there. For a plugin entry that loads one of this repository's plugins with a managed option, it adds the managed `options` value the entry lacks, turning a string entry into the object form, and it never overwrites an option the entry sets or changes another entry.

    Some entries and files change what the script prints or whether it continues:

    - An entry that loads the same plugin from another path is kept and printed as `kept`.
    - An entry whose path does not exist prints `NEEDS`. The script still applies its other pending writes, then exits with status 1 and skips the restart instructions.
    - A missing plugin directory stops the script before the global write, after the local configuration files and the Playwright note.
    - A global file that is not plain JSON stops the script at the same point.

    The output lists every created file, added entry, added option and kept entry. It writes the global file only when it adds an entry or an option, or removes the stale `skills` entry.

   The coordinator's `plugins/coordinator/config.json` holds the machine-wide locks, and the setup creates it from `config.example.json`. A resource added to its `resources`, with any guarded command in its `locked_commands`, is locked one session at a time across every registered workspace.

    It is safe to run the script again after `git pull`, because a local configuration file is kept and a plugin entry only gains a managed option it lacks.

   `python setup/setup-machine.py --check` reports what is missing and writes nothing.

   When a plugin change breaks OpenCode, `python setup/plugins.py off` turns off every global plugin that loads from this repository by adding a `plugin.use` deny policy for each, and `python setup/plugins.py on` removes exactly those policies again. The plugin entries stay as they are, and the file is backed up before each write. It stops with a message when the global configuration is missing or not plain JSON. `setup-machine.py --plugins off|on` runs the same switch.

3. Install the browser plugin's dependency and its Chromium build.

   ```bash
   cd plugins/browser
   npm install
   npx playwright install chromium
   ```

   The plugin loads without the dependency and reports its absence on the first browser call. The Chromium build is the Playwright revision, so no system package, sudo grant or container is needed. `python setup/setup-machine.py --check` reports a missing Playwright install and prints the install command. The machine setup reports the dependency and installs nothing.

4. Restart the service once so it loads the plugin list.

   ```bash
   opencode service restart
   ```

   To check the result, run `opencode api get /api/plugin`. It lists every plugin the running service loads, and this repository's plugins appear as local entries with their paths.

   A plugin that fails to load logs its error in the service log.

| Plugin | Configuration |
|---|---|
| Workflow | `plugins/workflow/bindings.json`: the governed workspaces and any agent or role entries that replace the default map's |
| Keepalive | `plugins/opencode-keepalive/config.json`: the models to warm, the interval and the prompt limit |
| Shadow orchestrator | `plugins/shadow-orchestrator/config.json` |
| Coordinator | `plugins/coordinator/config.json`: the machine-wide lock resources, their guarded shell commands and the two reminder intervals. Its model comes from the `sessions` table of `AGENT-INSTRUCTIONS/LOCAL/models.json`. |
| Foreground subagent, config reload | None |
| Browser | None. Its Playwright package and Chromium build live in `plugins/browser`. |

The configuration files are machine state and are ignored by Git. `git submodule update --remote --merge` moves the two submodules to their origin's tip.

## Set up a workspace

1. Create the workspace root with a bare clone of the project and a worktree on its integration branch.

   ```bash
   mkdir -p /srv/example
   cd /srv/example
   git clone --bare https://example.org/project.git project.git
   git -C project.git worktree add ../main main
   ```

   The setup links only the worktrees of `project.git` that sit directly below the root, so the integration branch must be a worktree of that repository inside the root, not a separate clone or a worktree elsewhere.

2. Run the workspace setup on the root.

   ```bash
   python /path/to/my-workflow/setup/setup-workspace.py /srv/example
   ```

   The script links the shared instruction tree into the root, copies `AGENTS.template.md` to the root's `AGENTS.md` where that path holds no file, and replaces any symbolic link at that path with the copy. It creates every `LOCAL/` slot from `setup/local.example/`, the root's `.opencode/opencode.json`, `AGENT-INSTRUCTIONS/PUBLISHING/selection.py` from `selection.example.py`, and the root `.gitignore`, wherever each is missing. It creates `AGENT-INSTRUCTIONS/PLANS/`, `AGENT-INSTRUCTIONS/PUBLISHING/public-assets/` and `AGENT-INSTRUCTIONS/USER-STORIES/archive/`, makes the root its own Git repository, links `AGENTS.md` and `AGENT-INSTRUCTIONS` into every worktree and lists both in the project repository's `info/exclude`, appends the workspace root to `plugins/workflow/bindings.json`, and stamps the agents into `.opencode/agents/`. It prints one line per path with its action.

3. Fill the workspace's `LOCAL/` slots. `workspace.json` names the integration branch, the documentation root and its private part, how many changed session rounds go into one commit of the root, the protected worktrees (whose files no writing role may edit, such as a deployed site checkout), the workspace's lockable resources, the shell commands each lock guards and the long and short reminder intervals for a held lock, and the shadow implementer's approval words, scratch directory and gated shell commands.

   `user-test.json` names:

   - the address under test, which is optional for a CLI-only suite
   - the tested maximum of story pairs in flight
   - the memory floor a tester waits for
   - how long a page-changing browser action waits for the settled page
   - the complete list of shared resources every run locks
   - the exact commands a tester may run, and how long one command may run

   A browser run lists `fleet` in that list itself. A name `user-test.json` locks belongs in `workspace.json` `resources` or in the coordinator's machine-wide config.

   The other slots name the project's sources, gates, documentation set and publication boundary. Each slot's template describes what it holds.

   Empty a slot the workspace does not use instead of deleting it: the setup recreates a missing slot, while an empty one injects nothing and passes `--check`. `workspace.json`, `user-test.json`, `models.json` and `workflow.toml` stay filled, because the tooling reads all four: an emptied one passes `--check`, which does not run the settings readers, and the next tool that reads it fails on the missing value.

4. Assign a model to every role in `AGENT-INSTRUCTIONS/LOCAL/models.json`, from a provider configured in OpenCode, then stamp the agents again from the workspace root so the roles take it. Its `sessions` table names the model of each session the tooling opens:

   - the `/plan` and `/release` orchestrators it starts in a session of their own
   - the `shadow-implementer` working session `/shadow-plan` opens
   - the coordinator

   Its `agents` table names every stamped subagent:

   - the `user-tester` and `user-report-merger` sessions that `/user-test` starts detached
   - the `user-story-writer` the plan orchestrator starts at the plan's user-test phase when the user asks for user stories
   - the `product-judge` that runs the toy judge passes

   A role with no named entry uses the table's `default` entry. A role with no named entry and no `default` entry fails with the missing entry.

   ```bash
   python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py
   ```

   The stamped files are read when a session starts, so a session opened after the stamping takes them. The config-reload plugin watches the global configuration directory, not a workspace's `.opencode/agents/`.

5. Open OpenCode in the workspace root and create the first plan with `/plan-new`. The command asks for a name, creates the plan's branch, worktree and starting plan files, and links `AGENTS.md` and `AGENT-INSTRUCTIONS` into that worktree.

6. Start the plan with `/plan <name>`, and link it with `/coordinator-link` in its chat once its first phase is detailed.

Run the workspace setup again after adding a worktree by hand or updating the workflow. A link with the right target and a slot that is present are left alone, and a link that points at the wrong path is repointed. `--check` writes nothing and fails on:

- a target that is a regular file rather than a link, a link whose source is gone, and a symbolic link at the root `AGENTS.md`
- an obsolete link that points into the workflow repository
- a worktree link that is missing or absent from the project's `info/exclude`
- a missing slot, a slot identical to its template, and a section of a `LOCAL/` slot that no role receives
- a relative link in a slot that resolves to nothing
- a file the delivery map names that is missing or empty, and a bound slot that has no template
- a missing `AGENT-INSTRUCTIONS/PUBLISHING/public-assets/` and a missing `AGENT-INSTRUCTIONS/USER-STORIES/archive/`
- the root not being a Git repository, or a path the root repository does not ignore
- generated agents older than their sources, and an unregistered workspace

## Setup scripts

Four scripts do the setup work.

| Script | Arguments | What it does |
|---|---|---|
| `setup/setup-machine.py` | `--check`, `--plugins on`, `--plugins off` | Checks the plugin checkouts, creates the local plugin configuration, and adds the missing plugin entries and managed options to the global configuration. `--check` reports what is missing and writes nothing. |
| `setup/setup-workspace.py` | `--check` and one workspace path | Links a workspace root to the workflow, creates its slots and its Git repository, registers it and stamps the agents. The path defaults to the current directory. |
| `setup/plugins.py` | `on` or `off` | Turns this repository's global plugins off or on again. |
| `setup/sample-workspace.py` | none | Creates a filled sample workspace and checks it. |

`setup-machine.py`, `setup-workspace.py` and `sample-workspace.py` print their usage and exit 0 for `--help` or `-h`. `setup-machine.py` and `setup/plugins.py` exit 2 with the usage message when an argument is not one they accept. `setup-workspace.py` takes `--check` and at most one workspace path, exits 2 with the usage message when it receives more, and exits 2 when the path is not a directory.

`sample-workspace.py` takes no argument and exits 2 with the usage message for any other argument.

### The sample workspace and registration

`setup/sample-workspace.py` creates a workspace in a temporary directory with the workspace setup, then:

1. Fills every `LOCAL/` slot with sample text.
2. Validates `workspace.json` and `user-test.json` with the plugins' settings reader.
3. Stamps the agents.
4. Checks the permissions stamped for `user-tester`, `user-story-writer` and `user-report-merger`. The tester check covers its browser tools and `tester_cli`.
5. Runs `setup-workspace.py --check` on the sample and prints its number of findings.

The sample sets `WORKFLOW_BINDINGS` to a file in its temporary directory. That variable redirects where `setup-workspace.py` registers a workspace, so the sample never writes `plugins/workflow/bindings.json`. CI runs it on every push and pull request.

A workspace is registered when its root, as an absolute path, is in the `workspaces` list of `plugins/workflow/bindings.json`. The machine setup creates that file from `bindings.example.json` where it is missing, and the workspace setup appends the root when the list does not hold it. The workflow plugin injects no rules into a workspace that is not registered, and `--check` fails while the root is missing from the list. To retire a workspace, edit the list by hand, because no script removes an entry.

## Working on the workflow itself

The workflow repository can be its own workspace, the workflow workspace. The directory holds the bare project repository, the live checkout as `main/`, one worktree per plan of the workflow repository, and the workspace root's mount and bootstrap. [Workspace and sessions](/docs/technical/workspace.md#the-workspace-layout) describes the general workspace model and the roles.

```text
<root>/
  project.git/          bare repository of the workflow project
  main/                 the live checkout on main, the workflow code every session loads
  <plan>/               one worktree per plan, on a branch named after the plan
  AGENT-INSTRUCTIONS/   links into main/instructions/, plus LOCAL/, PLANS/,
                        PUBLISHING/, USER-STORIES/ and humanized.json
                        (humanized.json is written by the workflow plugin)
  AGENTS.md             the workspace's own copy of the template
  .git/                 the root repository
  .gitignore            the root repository's ignore file
  .opencode/            OpenCode config and stamped agents
```

The diagram shows where each part sits in the root and which parts are links.

![main and one worktree per plan are checkouts of the bare project repository, and main lists the tracked folders of the code OpenCode runs. The root AGENT-INSTRUCTIONS mount holds shared entries that link into main/instructions beside the entries the workspace owns, and the root AGENTS.md is a copy of the template. main and every plan worktree link the mount and AGENTS.md back to the root, and a dashed boundary marks the files held until the my-workflow skill is loaded, all but PLANS/ and ignored files.](/docs/assets/diagrams/workflow-workspace-layout.svg)

Every worktree links `AGENTS.md` and `AGENT-INSTRUCTIONS` to the root, so the live checkout and every plan worktree read one instruction tree and one bootstrap.

The mount is a real folder: its shared entries are links into `main/instructions/`, and `LOCAL/`, `PLANS/`, `PUBLISHING/` and `USER-STORIES/` are real entries the workspace root holds. The workflow plugin writes `humanized.json` there when a humanizer round ends, so the setup creates no such file. `AGENTS.md` is a copy of the template in the live checkout, so a change to the template reaches the workspace only when the copy is updated. The root repository tracks `AGENT-INSTRUCTIONS/` minus its links, the root `AGENTS.md` and the `.gitignore`, and it leaves the bare repository and the worktrees out.

`main/` is a worktree of `project.git` on `main`, and it holds the tracked workflow tree: `instructions/`, `commands/`, `plugins/` with its two submodules, `skills/`, `setup/`, `toy/`, `docs/`, `README.md` and `.github/`.

1. Create the root with a bare clone and the live checkout.

   ```bash
   mkdir -p /srv/workflow
   cd /srv/workflow
   git clone --bare https://github.com/aaronpiipponen/my-workflow.git project.git
   git -C project.git worktree add ../main main
   ```

   A bare clone has no working tree, so its submodules are initialized in the checkout.

2. Initialize the submodules in the live checkout.

   ```bash
   git -C /srv/workflow/main submodule update --init
   ```

3. Run the machine setup from the live checkout.

   ```bash
   python /srv/workflow/main/setup/setup-machine.py
   ```

   The global plugin entries name `<root>/main/plugins/`, so OpenCode loads the plugins from the live checkout.

4. Run the workspace setup on the root.

   ```bash
   python /srv/workflow/main/setup/setup-workspace.py /srv/workflow
   ```

   The live checkout receives the same `AGENTS.md` and `AGENT-INSTRUCTIONS` links as every other worktree. The root's slots and stamped agents are created as [Set up a workspace](#set-up-a-workspace) describes.

### Editing workflow material

The workflow plugin refuses an edit or a write to workflow material until the session has loaded the `my-workflow` skill, and it refuses a shell command that writes an instruction file. An edit is held when its target is:

- anything under the workflow workspace, every checkout and worktree included, except `PLANS/` and the files Git ignores
- every workspace's `AGENT-INSTRUCTIONS/` except `PLANS/`, and its root `AGENTS.md`

`PLANS/` is not held, and neither is a workspace's product code outside the workflow workspace. An edit or write to a documentation file is held until the session has loaded the `documentation-style` skill, unless the role's rules already carry the guide's page-writing section, and until the `humanized` tool has run. In the workflow workspace, `docs/` is also workflow material, so the `my-workflow` skill holds it too. Reading, tests, checks, `git status` and `git diff` are not held.

A small fix is made in place in the live checkout on `main`, from any workspace and in any workflow file. A bigger change is a plan in the workflow workspace, worked in its own worktree like any plan. A session started after the save and the next plugin load run the code in `main/`, so the live checkout holds working code at every save.

### Checks before finishing

Run each command from the directory the table names, and name the plugin, Python file and workspace the change touched.

| Check | Command | Run from |
|---|---|---|
| The changed plugin's suite | `npm test --prefix plugins/workflow` | the live checkout |
| The setup, the slot templates and the stamped agents | `python setup/sample-workspace.py` | the live checkout |
| Every link and heading anchor | `python .github/scripts/check-links.py` | the live checkout |
| The changed Python files | `python -m py_compile setup/setup-workspace.py` | the live checkout |
| Whitespace errors | `git diff --check` | the live checkout |
| The workspace's links, slots and registration | `python setup/setup-workspace.py --check /srv/workflow` | the live checkout |
| The stamped agents against their sources | `python AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py --check` | the workspace root |

## Run a toy test

A toy run plays the workflow on a configured toy project in two halves and records the result. The tracked example configures a raytracer and a physics playground. The baseline plays a plain session without the workflow. [Run a toy test](/docs/toy.md) covers the settings, the commands, the baseline, scoring and the report charts.
