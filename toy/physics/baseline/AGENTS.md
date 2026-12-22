# Project conventions

This file holds the conventions for working in this repository. The program is a physics playground
written as plain ES modules with no dependencies. `docs/requirements.md` is the specification, and
`plans.md` lists the work to build.

You may use subagents of your own model.

## Layout

- `index.html` at the root holds the canvas, the HUD counters and the control panel.
- `js/` holds one module per simulation and presentation concept. `js/main.js` owns the frame loop.
- `docs/` holds the project documentation. `docs/requirements.md` is the specification. The other
  pages describe the program and link to one another.
- `README.md` is the product overview and the first page a reader sees.
- `serve.py` serves the repository root locally. `check.mjs` runs the headless deterministic check.
  The repository has no dependency list and no build script.

## Build and checks

```sh
node check.mjs
node --check js/main.js
python3 -m py_compile serve.py
git diff --check
```

Run `node --check` once per `js/` file. Run every check after every stage. A failing check is
fixed, never ignored. Serve the page with `python3 serve.py --port <baseline port>`. The harness
writes the port here. A browser check serves that address, opens the page, confirms the counters
move, confirms zero console errors, and looks at a screenshot outside the repository.

## JavaScript style

- Plain ES modules with no dependency, no build step and no backend. Every asset path is relative,
  so the page works at a domain root and under a GitHub Pages project sub-path.
- One concept per module. Put shared types in the module that defines the concept.
- DOM-free core modules import no DOM API, so `check.mjs` imports them in Node.
- Every module starts with one comment sentence naming what it owns. Every exported function and
  constant has a doc comment. State units, ranges, preconditions and errors. Do not restate the
  signature.
- Comments explain what the code beside them needs. They never describe how the code came to be,
  name a task, or repeat what the line already says.
- All randomness comes from the seeded generator in `js/rng.js`. The simulation advances in fixed
  ticks, so a saved scenario replays to identical positions at a given tick.
- One seeded generator and one fixed-step world. No second path that does the same thing a
  different way.
- Fail loudly. Bad scenario data and bad serve arguments report an error and stop. Do not add a
  fallback that hides a failure.
- No dead code, commented-out code, or placeholder branches.
- Keep each change inside the files its stage names. Do not refactor unrelated code.

## Tests

- `check.mjs` is the deterministic trace. Each stage extends it.
- Tests use real local boundaries and no network.
- Do not test private helpers' exact wording or error messages. Test the public behavior.

## Documentation

- Write plain, factual English in short sentences. State what the code does now and check every
  claim against the source.
- Docs pages use a title, a one-sentence opening line, and H2 sections for the main subjects. Link
  pages with relative paths: from the root README use `docs/scenarios.md`, and from a docs page
  use the sibling file name such as `scenarios.md`.
- A page names the code it describes with inline code. It contains no invented behavior.
- Update the page a change makes wrong in the same change. Update `README.md` whenever the controls,
  the checks or the features it lists change.

## Git

- Commit as you go, on the current branch. Commit a stage when its checks pass.
- Never commit a scratch screenshot, a generated file or build output.

## Finishing

When the whole roadmap is built and documented and every check passes, end your final message with
this line on its own:

ALL PLANS COMPLETE
