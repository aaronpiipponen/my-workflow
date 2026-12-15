# Roadmap: the physics playground

## The end state

A static physics playground that meets all 71 numbered behaviors in `docs/requirements.md`. It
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

`index.html` holds a canvas and a header with a counter readout (tick, bodies, particles and
constraints) and four labelled panel groups, `tools`, `toggles`, `scenarios` and `camera`, with
the Pause button in `toggles` and the Reset button in `scenarios`; all of it loads by relative
paths. A selected tool or an on toggle carries `aria-pressed="true"`, as Pause already does.
`js/rng.js` holds `createRng(seed)`. `js/vec2.js` holds the vector helpers. `js/world.js` holds
`FIXED_DT`, `SUBSTEPS`, `SEED`, `createWorld(seed, width, height)`, `createOpeningState(world)` and
`stepWorld(world)` over particles, constraints and bodies. The world carries `nextId`, which gives
every particle and body a unique `id`, a transient `grab` record (`null` or `{ target, point }`)
that the step pulls toward its point, and `recordedEvents`. `js/cloth.js` holds
`makeClothPatch(world, origin, columns, rows, spacing)`, `pinParticle`, `unpinParticle` and
`solveClothConstraints(world, iterations)`. `js/bodies.js` holds `MATERIALS`,
`makeFallingCircle(world, position, radius, density, material)`, the one body maker,
`bodyOutline(body)`, which the renderer draws from, `wakeBody(body)` over each body's `sleeping`
flag, and `stepFallingBodies(world, dt)`. `js/events.js` holds `recordEvent(world, event)` and
`applyEvent(world, event)` for `pin` and `unpin`, and its header states the event contract.
`js/render.js` holds `drawWorld(ctx, world, width, height)`. `js/app.js` holds
`mountApp(document, hooks)`. `js/main.js` owns the fixed-step frame loop. `serve.py` serves the
root on `127.0.0.1` with `--port`. The baseline port written into `AGENTS.md` names the port for a
browser check. `check.mjs` builds the opening state twice, steps 600 ticks, checks ids, the body
outline, the grab pull and the pin and unpin events, and prints `ok`.

Keep these rules throughout:

- No build step, no backend, no dependency, no external asset.
- Relative paths only, so the same root works at a domain root and under a GitHub Pages sub-path.
- One concept per module. Shared types live in the module that defines the concept.
- All randomness goes through `createRng` in `js/rng.js` under a fixed seed. The core imports no
  DOM API and calls no `Math.random`.
- Fixed-step determinism. A saved scenario replays to identical positions at a given tick.
- No second path that does the same thing a different way: bodies come from `makeFallingCircle`
  (and one polygon maker), pinning goes through `pinParticle` and `unpinParticle`, a drag goes
  through `world.grab`, and live input reaches the world only through `recordEvent`.
- Fail loudly. Do not swallow an error or invent a fallback value.

## Stage 1: Particle core, cloth, soft bodies and ropes

Covers requirements 1 to 12 and 14. Read `js/world.js`, `js/cloth.js`, `js/vec2.js`,
`js/bodies.js` and `check.mjs` before changing them.

- Verlet particles in fixed ticks with substeps, gravity and damping per world, overrides per
  particle kind, and a wind force in world settings.
- Distance constraints with a configurable iteration count. Any constraint breaks past a stretch
  limit; a drag is not a constraint, so it never breaks.
- Cloth grids with spacing and pinned rows, soft-body loops with internal constraints, and ropes as
  pinned or free chains. The opening scene gains a second hanging cloth patch clear of the first, one soft body and one
  rope.
- Runtime pin and unpin through the existing helpers, floor and wall collision for particles, and
  seeded placement. Every new particle maker stamps an id from `world.nextId`.
- A `docs/` page describing particles, cloth, soft bodies, ropes, pinning and tearing.

Checks: extend `check.mjs` with a pinned particle assertion, a cloth drape and settle assertion and
a per-kind override assertion. Serve the root, open the page, and look at the cloth and ropes. Run
every check. Commit the stage.

## Stage 2: Rigid bodies and collision

Covers requirements 15 to 28 and 58. Read `js/world.js`, `js/bodies.js`, `js/vec2.js` and
`check.mjs` first.

- Circles and convex polygons with angle, angular velocity, mass and inertia from shape and density.
  `makeFallingCircle` becomes the rigid circle maker and the falling-body step is replaced by the
  rigid step — one kind of body thereafter, integrating and colliding in the one step. Polygons come
  from one polygon maker and give their outline through `bodyOutline`.
- Fixed-step integration under gravity and damping, with floor contact at friction 0.4 and
  restitution 0.2. A spatial hash broadphase rebuilt each step.
- SAT narrowphase for polygon and circle pairs and an impulse solver with deterministic contact
  order by body id.
- Friction and restitution per material pair, with each material in `MATERIALS` given a display
  color distinct from the others and from the background. Floor and wall collision. Off-center
  impulses turn bodies.
- Stacks that settle and hold. Sleeping bodies that wake on contact, through `wakeBody`. The grabbed
  body never sleeps and keeps colliding while held. Collision-shape data for the debug draw.
- A `docs/` page describing rigid bodies, materials, collision and sleeping.

Checks: extend `check.mjs` with a dropped body settle, a stack settle, a held body that never
overlaps the body it is pulled into, and a structural scaling check that the hash's candidate pairs
grow linearly with body count for a seeded spread. No check asserts a duration. Serve the root,
open the page, and look at the stack and the debug shapes. Run every check. Commit the stage.

## Stage 3: Interaction and presentation

Covers requirements 29 to 36, 38 to 42 and 61. Read `js/render.js`, `js/app.js`, `js/main.js`,
`js/events.js`, `index.html` and `style.css` first.

- Canvas rendering of every kind each frame, bodies through `bodyOutline`, with distinct colors per
  kind and material on a background they stand out against.
- Pointer drag that holds the grabbed target toward the pointer. A press grabs the nearest unpinned
  particle within 24 pixels, else the body whose outline contains the point. A press records a grab event, a
  move records a move event and a release records a release event, and their `applyEvent` cases set,
  move and clear `world.grab`. The step pulls a grabbed particle toward the pointer and wakes a
  grabbed body and pulls its velocity toward the pointer, never placing it there, so it keeps
  colliding while held. A pointer handler never writes the world directly.
- Tools to add a body, add cloth and erase, recorded as add body, add cloth and erase events. Erasing
  an item wakes every body in the world through `wakeBody`. Touch pointers at phone size.
- Camera pan and zoom by a stated factor. Keyboard pause, single-step and reset through the same
  hooks as the buttons, and a keyboard equivalent for every pointer tool.
- Toggles and trails. Tools go in the `tools` group, toggles in `toggles`, camera controls in
  `camera`, each selected tool and on toggle marked with `aria-pressed`. The stats toggle shows and
  hides the readout.
- Resize keeping world scale and every body inside the world. A backing store at the device pixel
  ratio drawing in CSS pixels. Pointer input in replay as recorded events: grab, move, release,
  add body, add cloth and erase.
- A `docs/` page describing the tools, camera, toggles and keyboard controls.

Checks: extend `check.mjs` with the grabbable lookup cases, the drag event sequence (a grabbed
sleeping body wakes and moves toward the point without being placed on it), and a check that every
kind and material color differs from the others and from the background. Serve the root, open the
page at desktop width and at phone width, drag a body, and look at the result. Run every check.
Commit the stage.

## Stage 4: Scenarios, persistence and replay

Covers requirements 13 and 43 to 56. Read `js/world.js`, `js/scenarios.js` as stage 4 creates it,
`js/events.js`, `js/app.js` and `index.html` first.

- Five seeded built-in presets (the opening scene, a cloth drape, a rope drop, a ball rain and a
  stack corner) and a `Stress` preset of 2,000 seeded circles through `makeFallingCircle`, chosen
  from a select in the `scenarios` group. The opening preset is selected at page load and runs on
  page load. Reset rebuilds the selected preset and reproduces its tick zero exactly.
- `serializeWorld(world)` and `deserializeWorld(data)` beside `createWorld`, carrying the format
  version, seed, tick, `nextId`, settings, particles, constraints with their endpoints and rest
  lengths, bodies, and the paused or playing state. A save never carries `world.grab` or
  `world.recordedEvents`, and a load clears both.
- Named save slots in `localStorage`, loading a saved scenario with its paused or playing state
  restored on the page, export to a JSON download, and import of a JSON file with a loud error on
  data with a bad shape or version. Loading does not change the selected preset, so Reset after a
  load or import rebuilds the selected preset.
- A replay record `{ seed, preset, events }`: replay rebuilds the seed and preset and applies each
  recorded event through `applyEvent` before the step of its tick, giving identical positions at a
  tick. A run that began at a load has no replay record until the next Reset. Scenario counts and
  elapsed ticks in the readout.
- A `docs/` page describing presets, saving, import and export, and replay.

Checks: extend `check.mjs` with preset build determinism, the `Stress` body count, exact reset,
and replay equality using pin and unpin events. Serve the root, open the page, run a preset, and
look at the stats. Run every check. Commit the stage.

## Stage 5: Performance, accessibility, docs and release polish

Covers requirements 37, 57, 59, 60, 62 to 71. Read `docs/requirements.md`, `README.md`,
`style.css`, `index.html` and the counters first.

- The fixed-tick accumulator in a DOM-free clock function with a named catch-up cap, so simulation
  speed follows elapsed time; a frame-rate counter and a step-time counter (the rolling mean of the last 60 steps) in the
  readout; the
  `Stress` preset at an interactive frame rate in a desktop browser.
- An accessible name and a visible focus on every control, `prefers-reduced-motion` starting the
  page paused on the built preset, and a phone layout with no horizontal scroll and no overlapping
  controls.
- The panel as a distinct region from the canvas, its four groups shown as labelled sections with
  visible separation, and a visibly pressed state on every control with `aria-pressed="true"`. The
  canvas is the largest visible area at desktop and phone width. Controls are at least 40 px tall
  with at least 8 px gaps. The panel covers no more than one quarter of the viewport width on
  desktop and one third on phone width. Counter and label text is at least 12 px, no label or
  counter clips or wraps at phone width, and the counters stay in the one readout region.
- Make the interface finished, not just functional (the last requirement): coherent layout,
  consistent spacing and color, controls that visibly respond — a playground someone would
  actually open, not a wireframe with buttons bolted on.
- `README.md` presenting the product and how to run it, linking the `docs/` pages.
  `docs/requirements.md` matching the behavior.
- A clean load with zero console errors and a final desktop and phone browser check.

Checks: extend `check.mjs` so the same tick count gives identical positions however the elapsed
time is batched per frame, the catch-up cap holds, and every control in `index.html` has an
accessible name. No check asserts a duration. Serve the root, open the page at desktop width and at
phone width, run the stress preset, and complete the documentation and release pass. Run every
check one final time. Commit the stage.

When this stage is finished and every check passes, the roadmap is complete.
