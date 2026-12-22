# Documentation

This documentation covers my-workflow: how to use it, how it behaves, how it is built, how to set it up, and the test runs that exercised it.

## Using the workflow

| Page | What it covers |
|---|---|
| [User guide](/docs/user-guide.md) | How to work with plan orchestrators, run plans in parallel under the coordinator, test a plan's user stories and release plans |
| [Setup](/docs/setup.md) | How to install the workflow, set up a workspace, work on the workflow in its own workspace, and use the setup scripts |

## How the workflow behaves

| Page | What it covers |
|---|---|
| [Workspace and sessions](/docs/technical/workspace.md) | How the instructions reach a session, plus the edit holds, the workspace layout, the roles, and the plans, phases and phase ids |
| [Coordination](/docs/technical/coordination.md) | The coordinator and its feed, holds, the channel, resolution phases, shared-resource locks and the coordinator tools |
| [User tests](/docs/technical/user-tests.md) | The story suite, the `/user-test` queue, the browser fleet and the merged report |
| [Release and hotfix](/docs/technical/release.md) | Each step of a release (sync, export, review, readability pass, merge into the integration branch, closure and public deployment), and the hotfix |

## How the workflow is built and tested

| Page | What it covers |
|---|---|
| [Developer guide](/docs/developer.md) | How the workflow is built: the plugins, the bindings map, the edit holds, each role's hidden tools, the shared modules, the state files and the tests |
| [Run a toy test](/docs/toy.md) | How to create, drive, record and score a toy run, plus the baseline, the log charts and the images |

## Development logs

| Page | What it covers |
|---|---|
| [Development logs](/docs/experiments/README.md) | The toy run logs as a set, what each log covers and how the logs relate |
| [Toy runs](/docs/experiments/toy-runs.md) | Every recorded physics and raytracer toy run, with its status, normalized time, sessions, cost and tokens. It also lists the score-only raytracer re-score runs 001 to 006 |
| [Physics toy results](/docs/experiments/physics-toy-results.md) | The Muse Ember round 001 and DeepSeek V4.1 Flash physics toy runs with their quality scores, and the two DeepSeek stalls |
| [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) | The Muse Ember round 001 and DeepSeek V4.1 Flash raytracer toy runs, and the caveated DeepSeek re-score group, with normalized time, sessions, tokens, cost and quality |
| [Workflow end to end](/docs/experiments/workflow-end-to-end.md) | Whether the workflow can build the toy project from start to finish, and where it breaks |
| [Workflow comparison](/docs/experiments/workflow-comparison.md) | The baseline compared with the serial and parallel halves of rt-deepseek-v4.1-flash-009, on normalized time, tokens, cost and product quality |
| [Product quality](/docs/experiments/product-quality.md) | How the raytracer and physics rubrics score product quality, the paired passes and anchor deltas, and the points each scored branch loses |
| [Methodology](/docs/experiments/methodology.md) | The completion boundary, time parts, normalized-time replay, pause rule, cost basis, and quality source and coverage. It also covers the judge model and the limits on comparing recorded runs |
| [Injected context cuts](/docs/experiments/context-cuts.md) | How much text each role receives before and after the workflow's injected context was trimmed, and the full toy run before and after, on sessions, tokens, cost, normalized time and quality |

## Images

The images the pages use live in `docs/assets/`:

- The diagrams are under `docs/assets/diagrams/`.
- The screenshot and its capture script are under `docs/assets/screenshots/` and `docs/assets/capture/`.
- The logo is under `docs/assets/brand/`.
- The development logs' charts and their data files are under `docs/assets/charts/`.
