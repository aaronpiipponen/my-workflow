# Documentation

This documentation covers my-workflow: how to use it, how it behaves, how it is built, how to set it up, and the test runs that exercised it.

| Page | What it covers |
|---|---|
| [User guide](/docs/user-guide.md) | Working with plan orchestrators, running plans in parallel under the coordinator, testing a plan's user stories and releasing plans |
| [Workspace and sessions](/docs/technical/workspace.md) | How the instructions reach a session, the edit holds, the workspace layout, the roles, plans, phases and phase ids |
| [User tests](/docs/technical/user-tests.md) | The story suite, the `/user-test` queue, the browser fleet and the merged report |
| [Coordination](/docs/technical/coordination.md) | The coordinator, its feed, holds, the channel, resolution phases, shared-resource locks and the coordinator tools |
| [Release and hotfix](/docs/technical/release.md) | The release's sync, export, review, readability pass, merge into the integration branch, closure, public deployment and the hotfix |
| [Developer guide](/docs/developer.md) | The plugins, the bindings map, the edit holds, the per-role hidden tools, the shared modules, the state files and the tests |
| [Setup](/docs/setup.md) | Installing the workflow, setting up a workspace, working on the workflow in its own workspace and the setup scripts |
| [Run a toy test](/docs/toy.md) | Creating, driving, recording and scoring a toy run, the baseline and the report charts and images |
| [Toy runs](/docs/experiments/toy-runs.md) | Every recorded run of the toy raytracer with its dates, sessions, tokens, cost, tests, outcome and quality score |
| [Workflow end to end](/docs/experiments/workflow-end-to-end.md) | Whether the workflow builds the toy project end to end and where it breaks |
| [Workflow comparison](/docs/experiments/workflow-comparison.md) | The baseline against the most recent recorded pair's serial and parallel halves on time, tokens, cost and product quality |
| [Product quality](/docs/experiments/product-quality.md) | How each finished toy product scores on requirements, code, tests, documentation and hygiene, and how the score is measured |
| [Methodology](/docs/experiments/methodology.md) | The completion boundary, the time parts, the reference speed, the pause rule, the cost basis, the quality source and the limits on comparing recorded runs |
| [Injected context cuts](/docs/experiments/context-cuts.md) | The injected context before and after the cuts, and the full toy run before and after on sessions, tokens, cost, time and quality |

The images the pages use live in `docs/assets/`:

- The diagrams are under `docs/assets/diagrams/`.
- The screenshot and its capture script are under `docs/assets/screenshots/` and `docs/assets/capture/`.
- The logo is under `docs/assets/brand/`.
- The toy run reports' charts and their data files are under `docs/assets/charts/`.
- The images of the toy products are under `docs/assets/products/`.
