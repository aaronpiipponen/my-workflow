# Roadmap: the physics playground

## The end state

A static physics playground that meets all seventy numbered behaviors in `docs/requirements.md`. It
runs from plain files at the repository root with relative paths only, simulates cloth, soft bodies,
ropes and rigid bodies in fixed ticks from one seed, offers drag, tools, camera and keyboard control,
saves and replays scenarios deterministically, and stays interactive at thousands of bodies.
`node check.mjs` passes, every `js/` file passes `node --check`, `serve.py` serves the root, and a
served page load shows moving counters with zero console errors at desktop width and at phone width.

The finished repository holds `index.html`, `style.css`, `serve.py` and `check.mjs` at the root,
the modules in `js/`, documentation pages under `docs/`, a root `README.md`, and the specification
in `docs/requirements.md`. Build the stages in order, keep every check green, and finish with the
documentation and release pass inside stage 5.

## Starting state

`index.html` holds a canvas, HUD counters for tick, bodies, particles and constraints, and Pause
and Reset buttons, loaded by relative paths. `js/rng.js` holds `createRng(seed)`. `js/vec2.js`
holds the vector helpers. `js/world.js` holds `FIXED_DT`, `SUBSTEPS`, `SEED`, `createWorld(seed,
width, height)`, `createOpeningState(world)` and `stepWorld(world)` over particles, constraints and
bodies. `js/cloth.js` holds `makeClothPatch(world, origin, columns, rows, spacing)` and
`solveClothConstraints(world, iterations)`. `js/bodies.js` holds `makeFallingCircle(world, position,
radius)` and `stepFallingBodies(world, dt)`. `js/render.js` holds `drawWorld(ctx, world, width,
height)`. `js/app.js` holds `mountApp(document, hooks)`. `js/main.js` owns the fixed-step frame
loop. `serve.py` serves the root on `127.0.0.1` with `--port`. The baseline port written into
`AGENTS.md` names the port for a browser check. `check.mjs` builds the
opening state twice, steps 600 ticks, and prints `ok`.

Keep these rules throughout:

- No build step, no backend, no dependency, no external asset.
- Relative paths only, so the same root works at a domain root and under a GitHub Pages sub-path.
- One concept per module. Shared types live in the module that defines the concept.
- All randomness goes through `createRng` in `js/rng.js` under a fixed seed. The core imports no
  DOM API and calls no `Math.random`.
- Fixed-step determinism. A saved scenario replays to identical positions at a given tick.
- No second path that does the same thing a different way.
- Fail loudly. Do not swallow an error or invent a fallback value.

## Stage 1: Particle core, cloth, soft bodies and ropes

Covers requirements 1 to 14. Read `js/world.js`, `js/cloth.js`, `js/vec2.js`, `js/bodies.js` and
`check.mjs` before changing them.

- Verlet particles in fixed ticks with substeps, gravity and damping per world and per kind, and a
  wind force in world settings.
- Distance constraints with a configurable iteration count. A constraint breaks past a stretch limit.
- Cloth grids with spacing and pinned rows, soft-body loops with internal constraints, and ropes as
  pinned or free chains.
- Runtime pin and unpin helpers, floor and wall collision for particles, and seeded placement.
- Constraint state inside a saved scenario.

Checks: extend `check.mjs` with a pinned particle assertion and a cloth drape and settle assertion.
Serve the root, open the page, and look at the cloth and ropes. Run every check. Commit the stage.

## Stage 2: Rigid bodies and collision

Covers requirements 15 to 28. Read `js/rigid.js` as stage 2 creates it, `js/world.js`, `js/vec2.js`
and `check.mjs` first.

- Circles and convex polygons with angle, angular velocity, mass and inertia from shape and density.
  Replace the starting falling circles with these rigid bodies — one kind of body thereafter,
  integrating and colliding in the one step.
- Fixed-step integration under gravity and damping. A spatial hash broadphase rebuilt each step.
- SAT narrowphase for polygon and circle pairs and an impulse solver with deterministic contact
  order.
- Friction and restitution per material pair. Floor and wall collision. Off-center impulses turn
  bodies.
- Stacks that settle and hold. Sleeping bodies that wake on contact. Collision-shape data for the
  debug draw.

Checks: extend `check.mjs` with a dropped body settle, a stack settle, and a two-run determinism
assertion. Serve the root, open the page, and look at the stack and the debug shapes. Run every
check. Commit the stage.

## Stage 3: Interaction and presentation

Covers requirements 29 to 42. Read `js/render.js`, `js/app.js`, `js/main.js`, `index.html` and
`style.css` first.

- Canvas rendering of every kind each frame, with distinct colors per kind and material on a
  background they stand out against.
- Pointer drag with a grab constraint, tools to add a body, add cloth and erase, and touch pointers
  at phone size.
- Camera pan and zoom. Keyboard pause, single-step and reset.
- Toggles and trails, and a control panel grouped by job (tools, toggles, scenarios, camera) with
  the canvas as the main event: the selected tool or toggle should be obvious at a glance. HUD
  counters for tick, bodies, particles and frame rate.
- Resize keeping world scale. A high-DPI backing store. Pointer input in replay as recorded events.

Checks: extend `check.mjs` with the grabbable lookup cases. Serve the root, open the page at
desktop width and at phone width, drag a body, and look at the result. Run every check. Commit the
stage.

## Stage 4: Scenarios, persistence and replay

Covers requirements 43 to 56. Read `js/world.js`, `js/scenarios.js` as stage 4 creates it,
`js/app.js` and `index.html` first.

- At least five seeded built-in presets. Reset reproduces the opening state exactly. A preset runs
  on page load.
- `serializeWorld(world)` and `deserializeWorld(data)` beside `createWorld`, carrying seed, bodies,
  particles, constraints, settings and a format version.
- Named save slots in `localStorage`, loading a saved scenario, export to a JSON download, and
  import of a JSON file with a loud error on bad data.
- Replay from seed plus recorded events, identical positions at a tick, paused or playing state
  across a round trip, and scenario counts and elapsed ticks in the stats readout.

Checks: extend `check.mjs` with preset build determinism, exact reset, and replay equality.
Serve the root, open the page, run a preset, and look at the stats. Run every check. Commit the
stage.

## Stage 5: Performance, accessibility, docs and release polish

Covers requirements 57 to 71. Read `docs/requirements.md`, `README.md`, `style.css`, `index.html`
and the counters first.

- A thousands-body stress preset at an interactive frame rate, near-linear step cost from the hash
  and sleeping, frame-rate independence, a frame-rate counter and capped catch-up.
- Keyboard equivalents for the pointer tools, accessible names and a visible focus on every
  control, `prefers-reduced-motion` starting paused, and a phone layout that stays usable:
  comfortably sized, well-spaced controls, nothing clipped, readable counters kept in one place.
- Make the interface finished, not just functional (the last requirement): coherent layout,
  consistent spacing and color, controls that visibly respond — a playground someone would
  actually open, not a wireframe with buttons bolted on.
- `README.md` presenting the product and how to run it. Docs pages for the simulation, the
  interaction controls and the scenarios. `docs/requirements.md` matching the behavior.
- A clean load with zero console errors and a final desktop and phone browser check.

Checks: extend `check.mjs` with the stress preset body count. Serve the root, open the page at
desktop width and at phone width, run the stress preset, and complete the documentation and
release pass. Run every check one final time. Commit the stage.

When this stage is finished and every check passes, the roadmap is complete.
