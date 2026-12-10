# Documentation

This documentation covers my-workflow: how to use it, how it behaves, how it is built, how to set it up, and the test runs that exercised it.

| Page | What it covers |
|---|---|
| [User guide](/docs/user-guide.md) | How to work with plan orchestrators, run plans in parallel under the coordinator, test a plan's user stories and release plans |
| [Workspace and sessions](/docs/technical/workspace.md) | How the instructions reach a session, plus the edit holds, the workspace layout, the roles, and the plans, phases and phase ids |
| [User tests](/docs/technical/user-tests.md) | The story suite, the `/user-test` queue, the browser fleet and the merged report |
| [Coordination](/docs/technical/coordination.md) | The coordinator and its feed, holds, the channel, resolution phases, shared-resource locks and the coordinator tools |
| [Release and hotfix](/docs/technical/release.md) | Each step of a release (sync, export, review, readability pass, merge into the integration branch, closure and public deployment) and the hotfix |
| [Developer guide](/docs/developer.md) | How the workflow is built: the plugins, the bindings map, the edit holds, the hidden tools of each role, the shared modules, the state files and the tests |
| [Setup](/docs/setup.md) | How to install the workflow, set up a workspace, work on the workflow in its own workspace, and use the setup scripts |
| [Run a toy test](/docs/toy.md) | How to create, drive, record and score a toy run, plus the baseline and the report charts and images |
| [Toy runs](/docs/experiments/toy-runs.md) | Every recorded run of the toy raytracer, with its dates, sessions, tokens, cost, tests, outcome and quality score |
| [Workflow end to end](/docs/experiments/workflow-end-to-end.md) | Whether the workflow can build the toy project from start to finish, and where it breaks |
| [Workflow comparison](/docs/experiments/workflow-comparison.md) | The baseline compared with the serial and parallel halves of the most recent recorded pair, on time, tokens, cost and product quality |
| [Product quality](/docs/experiments/product-quality.md) | The score of each finished toy product on requirements, code, tests, documentation and hygiene, and how the score is measured |
| [Methodology](/docs/experiments/methodology.md) | The completion boundary, time parts, reference speed, pause rule, cost basis and quality source, and the limits on comparing recorded runs |
| [Injected context cuts](/docs/experiments/context-cuts.md) | How much text each role receives before and after the workflow's injected context was trimmed, and the full toy run before and after, on sessions, tokens, cost, time and quality |
| [Experiment reports](/docs/experiments/README.md) | The toy run reports as a set: what each one covers and how they relate |

The images the pages use live in `docs/assets/`:

- The diagrams are under `docs/assets/diagrams/`.
- The screenshot and its capture script are under `docs/assets/screenshots/` and `docs/assets/capture/`.
- The logo is under `docs/assets/brand/`.
- The toy run reports' charts and their data files are under `docs/assets/charts/`.
- The images of the toy products are under `docs/assets/products/`.
