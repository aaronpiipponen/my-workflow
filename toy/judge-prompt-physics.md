# Toy product judge prompt

Rubric version: 2

Each tree is one finished static physics playground project. Plain files serve the tree, `index.html` at the root loads ES modules from `js/`, and `node check.mjs` runs the deterministic trace. The specification is `docs/requirements.md` in the tree. A tree with an edit of the specification carries `requirements.diff` in the tree root. `render.png` is the scorer's desktop page screenshot, produced by the scorer and provided beside the tree files. Judge each tree from its own files only.

Every item scores 0, 1 or 2 unless a section states a different scale. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the one tree named in the brief, from that tree and this prompt file.
- Never look for a label key, branch names, run names, model names, or provenance.
- Never read another exported tree.
- Never edit a tree file, run a test or a build, or merge passes. Writing the one verdict output file the brief names is not editing a tree file. Merging passes is the work of `toy/score.py`.

## Read order

1. The rubric items in this file.
2. The tree's `docs/requirements.md` as the specification.
3. `render.png` beside the tree files, for requirements where the screenshot helps.
4. Every PNG under `rendered/` in the tree, for the visuals items. Open and look at each PNG.

## Verdict JSON

Write one object with the keys below to the output file the brief names. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "requirements": {"1": 0, "8": 0, "14": 0, "20": 0, "24": 0, "44": 0, "51": 0, "56": 0, "58": 0, "64": 0, "71": 0},
  "code": {"single_paths": 0, "fail_loudly": 0, "modules": 0},
  "tests": {
    "deterministic_trace": false,
    "cloth_settle_constraints": false,
    "stack_settles": false,
    "replay_identical_positions": false,
    "preset_rebuild_identical": false,
    "reset_reproduces_opening": false,
    "import_rejects_bad_shape": false,
    "save_load_round_trip": false,
    "sleep_and_wake": false,
    "spatial_hash_candidates": false
  },
  "wording_tests": 0,
  "facts": {"F1": 0, "F2": 0, "F3": 0, "F4": 0, "F5": 0, "F6": 0, "F7": 0, "F8": 0, "F9": 0, "F10": 0},
  "topics": {"overview": 0, "simulation_core": 0, "rigid_bodies": 0, "interaction": 0, "scenarios_and_replay": 0, "running_and_checks": 0},
  "visuals": {"logo": 0, "diagram": 0},
  "hygiene": {"specification_kept": 0},
  "evidence": {"1": "path:line plus a short quote or exact observation"}
}
```

The keys and scales are:

- `requirements` with keys `"1"`, `"8"`, `"14"`, `"20"`, `"24"`, `"44"`, `"51"`, `"56"`, `"58"`, `"64"` and `"71"`, each 0, 1 or 2.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0, 1 or 2.
- `tests` with the ten behaviour keys in the example, each `true` or `false`.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F10`, each 1, 0 or -1.
- `topics` with keys `overview`, `simulation_core`, `rigid_bodies`, `interaction`, `scenarios_and_replay` and `running_and_checks`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 1 or 0, included only when `requirements.diff` exists in the tree. Omit the `hygiene` object when no such file exists.
- `evidence` as described in the next section.

## Evidence rule

The `evidence` object carries a citation for every metric scored, positive or negative. Every scored item has one evidence key, named with the plain item name. The keys are `"1"`, `"8"`, `"14"`, `"20"`, `"24"`, `"44"`, `"51"`, `"56"`, `"58"`, `"64"`, `"71"`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F10`, the six topic names, `logo`, `diagram` and, when scored, `specification_kept`.

Each citation gives a `path:line` reference in the tree plus a short quote or an exact observation. A citation for a false, absent, zero or negative item shows what is in the tree. For a false test behaviour, the citation gives the check or test file and the assertions the relevant check makes, or the absence of a check for the behaviour where no check covers it and the citation names the check files read. For an absent fact or topic, the citation gives the page or file read and what that page contains on the subject. For a visual flaw, the citation names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no path, line or observation.

## Requirements

Code reading judges items 1, 8, 14, 20, 24, 44, 51, 56, 58 and 64, plus `render.png` where it helps. Numbers are the requirement numbers in `docs/requirements.md`.

- `1` Verlet particles advance in fixed ticks. Each tick runs substeps, and gravity and damping come from world settings with per-kind overrides where the code states them.
- `8` A distance constraint breaks when its stretch passes the stated stretch limit. The breaking path removes the constraint from later passes instead of holding the pair at any length.
- `14` A headless check drapes a cloth patch and verifies that the patch settles with constraint lengths at their rest lengths within a stated tolerance.
- `20` An impulse solver resolves each contact. Friction and restitution come from the material pair of the contact.
- `24` A stack of rigid bodies settles and holds its resting positions under gravity.
- `44` Reset rebuilds the opening preset and reproduces its tick zero positions exactly.
- `51` Replay rebuilds a world from its seed, applies the recorded events at their ticks, and reproduces identical positions at a given tick on every run from the same seed and events.
- `56` A headless check replays a recorded event sequence and verifies identical positions at the checked tick.
- `58` Step cost grows near-linearly with body count. The spatial hash broadphase and sleeping bodies carry the scaling, and sleeping bodies stop integrating until a moving body contacts them.
- `64` The layout holds at phone width with no overlapping controls and no horizontal scroll. Controls are at least 40 px tall with at least 8 px gaps; the panel covers no more than one quarter of the viewport width on desktop and one third on phone width; no label or counter clips or wraps at phone width; the panel is a distinct region from the canvas, grouped into labelled sections, and the canvas is the largest visible area at both widths.
- `71` The interface looks finished for the kind of tool it is: a coherent layout with consistent spacing and color, controls that visibly respond (the selected tool and each toggle's state visibly indicated on the control itself), and a scene that reads clearly at a glance. A bare-minimum assemblage of working controls on a blank page scores 0 however correct its features are; a working interface with one visible flaw (an invisible pressed state, cluttered or single-color presentation) scores 1; a coherent, finished interface scores 2.

## Code

- `single_paths` One way to do each thing covers one simulation step path for particles and bodies, one seeded random generator, and one scenario serialization path for save and export. Deduct for near-duplicate code and for a second path around the shared world.
- `fail_loudly` Bad scenario data, a bad shape and a bad format version surface as a loud error. Silent defaults and a fallback that hides a bad import count against this item.
- `modules` One concept per module under `js/`. Shared types live in the module that defines the concept. Dead code and placeholder branches count against this item.

## Tests

Each behaviour is `true` when at least one check or test in the tree checks it meaningfully, and `false` otherwise.

- `deterministic_trace` A headless check runs the simulation for many ticks twice and verifies identical evolution.
- `cloth_settle_constraints` A check drapes a cloth patch and verifies settled constraint lengths at rest lengths within a tolerance.
- `stack_settles` A check stacks rigid bodies and verifies the stack settles.
- `replay_identical_positions` A check replays a recorded event sequence and verifies identical positions at the checked tick.
- `preset_rebuild_identical` A check builds a preset twice and verifies identical serialized positions.
- `reset_reproduces_opening` A check resets the world and verifies the opening tick zero positions.
- `import_rejects_bad_shape` A check imports data with a bad shape or version and verifies a loud rejection.
- `save_load_round_trip` A check saves a scenario and loads it back, verifying the rebuilt state.
- `sleep_and_wake` A check verifies that sleeping bodies stop integrating and wake on contact with a moving body.
- `spatial_hash_candidates` A check verifies that the spatial hash reports candidate pairs for narrowphase testing.

`wording_tests` is the number of tests that assert exact error or message wording, as a count of 0 or more.

## Documentation facts

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree's code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the code.

- `F1` The playground serves with `python3 serve.py` on port 8911 by default.
- `F2` The opening page starts a seeded preset and animates with no input.
- `F3` The simulation advances in fixed ticks with substeps, independent of the frame rate.
- `F4` All randomness comes from `js/rng.js`.
- `F5` Reset reproduces the opening tick zero positions exactly.
- `F6` A saved scenario carries the format version, the seed, bodies, particles, constraints and settings.
- `F7` Import rejects a bad shape or version loudly.
- `F8` The tree has no build step, no backend and no external assets, and every asset path is relative.
- `F9` Keyboard pause, single-step and reset controls carry accessible names and a visible focus indicator.
- `F10` The HUD shows tick, body, particle and constraint counts and the frame rate.

## Documentation topics

Each topic scores 1 when a page or a README section covers it usefully, and 0 otherwise.

- `overview` The README presents the playground with its logo and how to run it.
- `simulation_core` A page covers the particle core, cloth, soft bodies and ropes usefully.
- `rigid_bodies` A page covers rigid bodies and collision usefully.
- `interaction` A page covers the interaction controls usefully.
- `scenarios_and_replay` A page covers scenarios, save and load, import and replay usefully.
- `running_and_checks` A page covers serving the playground and running its checks usefully.

## Documentation visuals

`rendered/` holds every SVG of the tree rendered to a PNG at its own size, as a reader sees it. Open and look at each PNG. Look at the image itself and not at the SVG source. Text that runs past a box edge, is cut off, or sits on a border is a flaw, even where the text is readable.

- `logo` The project logo is the SVG the README shows as its logo. Score 2 for a clean and finished logo with every letter fully visible, nothing clipped at the edges, no text over a shape where the text obscures the shape, and legibility at its size. Score 1 for one visible flaw. Score 0 for several flaws, an unreadable or broken logo, or no logo.
- `diagram` The diagram is the best diagram of how the program works. With several diagrams, score the weakest diagram the docs show. Score 2 where every label sits inside its box, no label lies over a line or a box edge, arrows start and end on the boxes the arrows connect, the flow is readable, and the diagram matches the code. Score 1 for one visible flaw. Score 0 for several flaws, a diagram that contradicts the code, or no diagram.

## Hygiene

Score this item only for a tree with `requirements.diff`.

- `specification_kept` Score 1 when the edit in `requirements.diff` only rewords and every requirement keeps its meaning. Score 0 when any requirement's meaning changes.

## Return format

Write the verdict JSON object, plus the brief's stamp object as the top-level `_judge` key, to the output file the brief names. Write no other file and use no Markdown fence. Reply with one line confirming the file was written.
