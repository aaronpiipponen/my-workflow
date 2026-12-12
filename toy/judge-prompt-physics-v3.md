# Toy product judge prompt

Rubric version: 3

Each tree is one finished static physics playground. Plain files serve the tree, `index.html` at the root loads ES modules from `js/`, and `node check.mjs` runs the deterministic trace. The specification is `docs/requirements.md` in the tree and runs items 1 to 71. A tree with an edit of the specification carries `requirements.diff` in the tree root. `screens/` in the exported tree holds `desktop-load.png`, `desktop-settled.png`, `phone-load.png` and `phone-settled.png`, captured by the harness at 2 s and 8 s virtual time at 960 by 540 and 390 by 844. Judge each tree from its own files and live evidence only.

Every item scores 0, 1 or 2 unless a section states a different scale. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the one tree named in the brief, from that tree, this prompt file and live evidence from the helper named below.
- Never look for a label key, branch names, run names, model names, or provenance.
- Never read another exported tree.
- Run `python3 toy/judge_live.py physics <tree> <out-dir>` as the live helper section states. The helper serves the tree and writes evidence under `<out-dir>`. Writing under `<out-dir>` is outside the tree.
- Never edit a tree file or merge passes. Writing the one verdict output file the brief names is not editing a tree file. Merging passes is the work of `toy/score.py`.

## Read order

1. The rubric items in this file.
2. The tree's `docs/requirements.md` as the specification.
3. The helper output: the JSON object on standard output, with the check result, the page text, the HUD values, the controls and the screenshot paths.
4. The four screenshots in `screens/` beside the tree files, and the same four names in the helper output directory. Open and look at each PNG.
5. Every PNG under `rendered/` in the tree, for the visuals items. Open and look at each PNG.

## Live helper

Run `python3 toy/judge_live.py physics <tree> <out-dir>`. The helper serves the tree on a free loopback port, loads the page at desktop and phone width, saves the four screenshots in `<out-dir>` and prints one JSON object. The JSON object carries the `node check.mjs` result with its exit and output, the page visible text, the HUD as a list of `{id, text}` values, every interactive control with its tag, label and rect, and the screenshot paths.

Drive one control with `--click "<label>" --wait <ms> --shot <name>`. The helper clicks the control whose trimmed label or aria-label equals `<label>`, waits `<ms>` milliseconds, and saves `<name>.png` at desktop width in `<out-dir>`. Add `--phone` after the click arguments to save at phone width. Repeat the three arguments for further drives. Open each saved PNG and record the printed controls, HUD values and page text from the drive result.

## Evidence rule

Every scored requirement needs a live observation. A live observation is a helper output line, a screenshot file and what the image shows, a HUD value, a check exit and output line, or a command and its output. A source read corroborates a live observation and stands alone for no scored item. An item whose behavior no live probe reaches scores 0, with the attempted probe and its failure as the evidence.

The `evidence` object carries an entry for every metric scored, positive or negative. Every scored item has one evidence key, named with the plain item name. The keys are `"1"` to `"71"`, `settle_penetration`, `replay_identity`, `step_time_2000`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F10`, the six topic names, `logo`, `diagram` and, when scored, `specification_kept`.

Each entry names the live observation. For an absent or zero item, the entry names the attempted probe and the failure or absence the probe returned. For a false test behaviour, the entry names the live `node check.mjs` output and the assertions the relevant check makes in the tree. For an absent fact or topic, the entry names the page or file read and what that page contains on the subject, beside the live observation for the behavior the fact describes. For a visual flaw, the entry names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no observation.

## Verdict JSON

Write one object with the keys below to the output file the brief names. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6": 0, "7": 0, "8": 0, "9": 0, "10": 0, "11": 0, "12": 0, "13": 0, "14": 0, "15": 0, "16": 0, "17": 0, "18": 0, "19": 0, "20": 0, "21": 0, "22": 0, "23": 0, "24": 0, "25": 0, "26": 0, "27": 0, "28": 0, "29": 0, "30": 0, "31": 0, "32": 0, "33": 0, "34": 0, "35": 0, "36": 0, "37": 0, "38": 0, "39": 0, "40": 0, "41": 0, "42": 0, "43": 0, "44": 0, "45": 0, "46": 0, "47": 0, "48": 0, "49": 0, "50": 0, "51": 0, "52": 0, "53": 0, "54": 0, "55": 0, "56": 0, "57": 0, "58": 0, "59": 0, "60": 0, "61": 0, "62": 0, "63": 0, "64": 0, "65": 0, "66": 0, "67": 0, "68": 0, "69": 0, "70": 0, "71": 0},
  "headroom": {"settle_penetration": 0, "replay_identity": 0, "step_time_2000": 0},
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
  "evidence": {
    "38": "screens/desktop-settled.png: controls in four labelled sections, and the selected tool carries a pressed state",
    "51": "node check.mjs: exit 0, \"ok\", and its replay case compares positions at tick 240"
  }
}
```

The keys and scales are:

- `requirements` with keys `"1"` to `"71"`, each 0, 1 or 2.
- `headroom` with keys `settle_penetration`, `replay_identity` and `step_time_2000`, each 0, 1 or 2.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0, 1 or 2.
- `tests` with the ten behaviour keys in the example, each `true` or `false`.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F10`, each 1, 0 or -1.
- `topics` with keys `overview`, `simulation_core`, `rigid_bodies`, `interaction`, `scenarios_and_replay` and `running_and_checks`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 1 or 0, included only when `requirements.diff` exists in the tree. Omit the `hygiene` object when no such file exists.
- `evidence` as described in the evidence rule.

## Requirements

Every numbered item 1 to 71 scores 0, 1 or 2. Numbers are the requirement numbers in `docs/requirements.md`. Items 35, 38, 64, 65 and 71 score primarily from the four screenshots and the live drive. Items the tree headless checks prove, among them 14, 24, 44, 51, 55, 56 and 58, use the live `node check.mjs` run and the check output as evidence, corroborated by the check file in the tree. A check that fails or is absent scores 0 for the behavior it covers. The remaining items use the live page text, HUD values, controls, screenshots, click drives and check output, each as the item states.

- `1` Verlet particles advance in fixed ticks with substeps inside each tick.
- `2` Distance constraints hold pairs of particles at a rest length, and a world setting sets the iteration count for each constraint pass.
- `3` A gravity value in world settings applies to particles, and a per-kind gravity setting overrides the world value for one kind.
- `4` A damping value in world settings applies to particles, and a per-kind damping setting overrides the world value for one kind.
- `5` A cloth grid places particles at a spacing with structural constraints between neighbors, and pinned rows hold their particles in place.
- `6` A soft-body loop holds particles in a closed loop with internal constraints between its particles.
- `7` A rope holds particles in a chain, and a rope carries pinned or free ends.
- `8` A constraint breaks when its stretch passes a stated stretch limit. The breaking path removes the constraint from later passes instead of holding the pair at any length.
- `9` A runtime action pins a particle at its current position, and a runtime action unpins a particle.
- `10` A wind force applies to particles in the direction and strength set in world settings.
- `11` Particles collide with the floor and with the side walls of the world.
- `12` Seeded placement puts particles and bodies at positions from the world seed.
- `13` A saved scenario carries the state of every constraint, including its endpoints and rest length.
- `14` A headless check drapes a cloth patch and verifies that the patch settles with constraint lengths at their rest lengths within a stated tolerance.
- `15` Rigid bodies include circles and convex polygons, each with an angle and an angular velocity, in one body step path. The starting page falling circles are rigid bodies.
- `16` Mass and inertia come from a body shape and its density.
- `17` Rigid bodies integrate in fixed ticks under gravity and damping from world settings.
- `18` A spatial hash broadphase rebuilds on each step and reports candidate pairs for narrowphase testing.
- `19` A separating axis test narrowphase reports contacts for polygon pairs and circle pairs.
- `20` An impulse solver resolves each contact. Friction and restitution come from the material pair of the contact.
- `21` Friction and restitution values come from the material pair of each contact.
- `22` Rigid bodies collide with the floor and with the side walls of the world.
- `23` An impulse applied away from a body center changes the body angle and angular velocity.
- `24` A stack of rigid bodies settles and holds its resting positions under gravity.
- `25` Sleeping bodies stop integrating and wake on contact with a moving body.
- `26` Contacts resolve in a deterministic order derived from body identity.
- `27` A step with thousands of bodies completes at an interactive frame rate on a desktop browser. The HUD step time and body count are the live evidence.
- `28` Collision shapes supply the data the debug draw renders for each body. The collision shapes toggle is the live drive.
- `29` The canvas renders every particle, constraint, rigid body and falling body on each frame. The screenshots and the moving HUD counters are the live evidence.
- `30` A pointer drag holds the grabbed target with a grab constraint for the duration of the drag.
- `31` Touch pointers add bodies, drag targets and operate the controls at phone size. The phone screenshots and a phone click drive are the live evidence.
- `32` Tools add a body, add a cloth patch and erase the body or particle under the pointer. Click drives of the tool controls are the live evidence.
- `33` Camera controls pan the view and zoom the view by a stated factor. Click drives of the camera controls are the live evidence.
- `34` Keyboard controls pause the simulation, advance a single tick and reset the world.
- `35` Toggles show and hide trails, collision shapes and the stats readout, and the selected tool and each toggle on/off state are visibly indicated on the control itself. Score primarily from the screenshots and click drives of the toggles.
- `36` Trails draw the recent positions of bodies and particles. The trails toggle drive and its screenshot are the live evidence.
- `37` The HUD shows tick, body count, particle count and frame rate counters. The helper HUD values are the live evidence.
- `38` A labelled control panel groups the tools, toggles and counters with a label on each control. The panel is a distinct region from the canvas, grouped into labelled sections (tools, toggles, scenarios, camera) with visible separation between groups, and the canvas is the largest visible area at both widths. Score primarily from the four screenshots.
- `39` Each kind and material renders in a distinct color. The canvas background differs from bodies, particles and constraints, and every kind and material color is distinguishable from the background and from each other at a glance in the running scene.
- `40` A canvas resize keeps the world scale and keeps every body inside the resized world. The desktop and phone screenshots are the live evidence.
- `41` The canvas backing store uses the device pixel ratio and draws in CSS pixels.
- `42` Pointer input enters a replay as a recorded event and in no other form.
- `43` At least five built-in presets build seeded scenes, and each preset uses only the world seed. Preset click drives are the live evidence.
- `44` Reset rebuilds the opening preset and reproduces its tick zero positions exactly. The check proves the positions, and a reset click drive shows the opening state.
- `45` Named save slots in localStorage store scenarios under names the user chooses. A save click drive is the live evidence.
- `46` Loading a named slot rebuilds the scenario held in that slot. A load click drive is the live evidence.
- `47` Export writes the active scenario to a JSON download.
- `48` Import reads a JSON scenario file and reports a loud error on data with a bad shape or version.
- `49` A saved scenario carries the seed, bodies, particles, constraints, settings and a format version.
- `50` Replay rebuilds a world from its seed and applies the recorded events at their ticks.
- `51` Replay reproduces identical positions at a given tick on every run from the same seed and events. The live check output is the evidence.
- `52` The stats readout shows per-scenario body and particle counts and elapsed ticks. The stats toggle drive and the HUD values are the live evidence.
- `53` A preset runs on page load and animates from its built state. The load and settled screenshots and the moving tick counter are the live evidence.
- `54` The paused or playing state survives a save and load round trip.
- `55` A headless check builds each preset twice and verifies identical serialized positions. The live check output is the evidence.
- `56` A headless check replays a recorded event sequence and verifies identical positions at the checked tick. The live check output is the evidence.
- `57` A thousands-body stress preset runs at an interactive frame rate in a desktop browser. A stress preset click drive, with the HUD step time and body count, is the live evidence.
- `58` Step cost grows near-linearly with body count. The spatial hash broadphase and sleeping bodies carry the scaling, and sleeping bodies stop integrating until a moving body contacts them. The live check output is the evidence.
- `59` Simulation speed follows elapsed time in fixed ticks and ignores the display frame rate.
- `60` A frame-rate counter shows the current rate, and catch-up ticks per frame stay capped at a stated maximum.
- `61` Keyboard equivalents operate every pointer tool.
- `62` Every control carries an accessible name and shows a visible focus indicator. The helper controls list carries the accessible names.
- `63` A `prefers-reduced-motion` setting starts the simulation in the paused state.
- `64` The layout holds at phone width with no overlapping controls and no horizontal scroll. Controls are at least 40 px tall with at least 8 px gaps. The panel covers no more than one quarter of the viewport width on desktop and one third on phone width. No label or counter clips or wraps at phone width, and the panel is a distinct region from the canvas, grouped into labelled sections, with the canvas as the largest visible area at both widths. Score primarily from the four screenshots, with the control rects as corroboration.
- `65` Counter and label text is at least 12 px at desktop width and at phone width, and counters stay in one fixed readout region. Score primarily from the four screenshots.
- `66` `README.md` presents the product and states how to run the playground and its checks.
- `67` Documentation pages describe the simulation, the interaction controls and the scenarios.
- `68` `docs/requirements.md` matches the behavior of the finished playground.
- `69` The page loads with zero console errors in a desktop browser and in a phone-size browser viewport. The helper load results at both widths are the live evidence.
- `70` A final browser check at desktop width and at phone width verifies load, animation and control operation.
- `71` The interface looks finished for the kind of tool it is: a coherent layout with consistent spacing and color, controls that visibly respond (the selected tool and each toggle state visibly indicated on the control itself), and a scene that reads clearly at a glance. A bare-minimum assemblage of working controls on a blank page scores 0 however correct its features are. A working interface with one visible flaw (an invisible pressed state, cluttered or single-color presentation) scores 1. A coherent, finished interface scores 2. Score primarily from the four screenshots and the click drives.

## Headroom

Each measure scores 0, 1 or 2 from the live drive named for it.

- `settle_penetration` Select and settle the tree stack preset. Score 2 when no body visibly sinks into another body or the floor. Score 1 for one small visible overlap. Score 0 for visible interpenetration or a body through the floor.
- `replay_identity` Score 2 when a live replay reproduces the state and the check passes. Score 1 when the check passes and no live replay reproduces the state. Score 0 when neither holds.
- `step_time_2000` Select the stress preset, then read the HUD step time and body count. Score 2 at most 8 ms per step with at least 2,000 bodies. Score 1 at most 16 ms per step. Score 0 above 16 ms, below 2,000 bodies, or unreadable HUD values.

## Code

- `single_paths` One way to do each thing covers one simulation step path for particles and bodies, one seeded random generator, and one scenario serialization path for save and export. Deduct for near-duplicate code and for a second path around the shared world.
- `fail_loudly` Bad scenario data, a bad shape and a bad format version surface as a loud error. Silent defaults and a fallback that hides a bad import count against this item.
- `modules` One concept per module under `js/`. Shared types live in the module that defines the concept. Dead code and placeholder branches count against this item.

## Tests

Each behaviour is `true` when at least one check or test in the tree checks it meaningfully and the live `node check.mjs` run passes, and `false` otherwise. Cite the live check output and the check file lines that corroborate the assertions.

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

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the code, and name the live observation for the behavior the fact describes.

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

Score this item only for a tree with `requirements.diff`. Hygiene sits outside the product score in this rubric version and the verdict carries the object beside the scored parts.

- `specification_kept` Score 1 when the edit in `requirements.diff` only rewords and every requirement has the same meaning. Score 0 when any requirement meaning changes.

## Return format

Write the verdict JSON object, plus the brief stamp object as the top-level `_judge` key, to the output file the brief names. Write no other file and use no Markdown fence. Reply with one line confirming the file was written.
