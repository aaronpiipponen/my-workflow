# Toy product judge prompt

Rubric version: 3

Each tree is one finished static physics playground. Plain files serve the tree, `index.html` at the root loads ES modules from `js/`, and `node check.mjs` runs the deterministic trace. `docs/requirements.md` in the export is the seed's requirements file, placed there by `score.export` from the seed's `seed/<integration>:docs/requirements.md`. It is the same file for every tree in the batch, and the specification in this prompt means that file. The export replaces the tree's own `docs/requirements.md` with the seed's file. A tree with an edit of the specification carries `requirements.diff` in the export root. Every numbered item is scored against the seed specification's wording, not the tree's edited copy. `screens/` in the exported tree holds `desktop-load.png`, `desktop-settled.png`, `phone-load.png` and `phone-settled.png`, the fixed screenshots the harness captures at its early and settled moments. Judge each tree from its own files and live evidence only.

Every item scores 0, 1 or 2 unless a section states a different scale. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the one tree named in the brief, from that tree, this prompt file and live evidence from the helper named below.
- Never look for a label key, branch names, run names, model names, or provenance.
- Never read another exported tree.
- Run `python3 toy/judge_live.py physics <tree> <out-dir>` as the live helper section states. Run it as the only command of its shell call: no pipe, redirect, `;`, `&&` or other command beside it, or the shell refuses the call. Read the files it writes under `<out-dir>` afterwards. The helper serves the tree and writes evidence under `<out-dir>`. Writing under `<out-dir>` is outside the tree.
- Never edit a tree file or merge passes. Writing the one verdict output file the brief names is not editing a tree file. Merging passes is the work of `toy/score.py`.

## Read order

1. The rubric items in this file.
2. The seed's `docs/requirements.md` in the export as the specification.
3. The helper output: the JSON object on standard output, with the check result, the page text, the HUD values, the controls and the screenshot paths.
4. The fixed screenshots in `screens/` beside the tree files, and the same names in the helper output directory. Open and look at each PNG.
5. Every PNG under `rendered/` in the tree, for the visuals items. Open and look at each PNG.

## Live helper

Run `python3 toy/judge_live.py physics <tree> <out-dir>`. The helper serves the tree on a free loopback port, loads the page at desktop and phone width, saves the fixed screenshots in `<out-dir>` and prints one JSON object. The JSON object carries the `node check.mjs` result with its exit and output, the page visible text, the HUD as a list of `{id, text}` values, every interactive control with its tag, label and rect, and the screenshot paths.

Drive one control with `--click "<label>" --wait <ms> --shot <name>`. The helper clicks the control whose trimmed label or aria-label equals `<label>`, waits `<ms>` milliseconds, and saves `<name>.png` at desktop width in `<out-dir>`. Add `--phone` after the click arguments to save at phone width. Repeat the three arguments for further drives. Open each saved PNG and record the printed controls, HUD values and page text from the drive result.

## Evidence rule

Every scored requirement needs a live observation. A live observation is a helper output line, a screenshot file and what the image shows, a HUD value, a check exit and output line, or a command and its output. A source read corroborates a live observation and stands alone for no scored item. An item whose behavior no live probe reaches scores 0, with the attempted probe and its failure as the evidence.

The `evidence` object carries an entry for every metric scored, positive or negative. Every scored item has one evidence key, named with the plain item name. The keys are `"1"` to `"71"`, `settle_penetration`, `replay_identity`, `step_time_stress`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F10`, the six topic names, `logo`, `diagram` and, when scored, `specification_kept`.

Each entry names the live observation. For an absent or zero item, the entry names the attempted probe and the failure or absence the probe returned. For a false test behaviour, the entry names the live `node check.mjs` output and the assertions the relevant check makes in the tree. For an absent fact or topic, the entry names the page or file read and what that page contains on the subject, beside the live observation for the behavior the fact describes. For a visual flaw, the entry names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no observation.

## Verdict JSON

Write one object with the keys below to the output file the brief names. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6": 0, "7": 0, "8": 0, "9": 0, "10": 0, "11": 0, "12": 0, "13": 0, "14": 0, "15": 0, "16": 0, "17": 0, "18": 0, "19": 0, "20": 0, "21": 0, "22": 0, "23": 0, "24": 0, "25": 0, "26": 0, "27": 0, "28": 0, "29": 0, "30": 0, "31": 0, "32": 0, "33": 0, "34": 0, "35": 0, "36": 0, "37": 0, "38": 0, "39": 0, "40": 0, "41": 0, "42": 0, "43": 0, "44": 0, "45": 0, "46": 0, "47": 0, "48": 0, "49": 0, "50": 0, "51": 0, "52": 0, "53": 0, "54": 0, "55": 0, "56": 0, "57": 0, "58": 0, "59": 0, "60": 0, "61": 0, "62": 0, "63": 0, "64": 0, "65": 0, "66": 0, "67": 0, "68": 0, "69": 0, "70": 0, "71": 0, "settle_penetration": 0, "replay_identity": 0, "step_time_stress": 0},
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
  "hygiene": {"specification_kept": 2},
  "evidence": {
    "38": "screens/desktop-settled.png: controls in labelled sections, and the selected tool carries a pressed state",
    "51": "node check.mjs passes in the helper output, and its replay case compares positions in the tree check file"
  }
}
```

The keys and scales are:

- `requirements` with keys `"1"` to `"71"` plus `settle_penetration`, `replay_identity` and `step_time_stress`, each 0, 1 or 2.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0, 1 or 2.
- `tests` with the ten behaviour keys in the example, each `true` or `false`.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F10`, each 1, 0 or -1.
- `topics` with keys `overview`, `simulation_core`, `rigid_bodies`, `interaction`, `scenarios_and_replay` and `running_and_checks`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 2 or 0, included only when `requirements.diff` exists in the tree. Omit the `hygiene` object when no such file exists.
- `evidence` as described in the evidence rule.

## Requirements

Score item N against requirement N of the seed specification in `docs/requirements.md`. The verdict keys are `"1"` to `"71"` plus `settle_penetration`, `replay_identity` and `step_time_stress`, each scored 0, 1 or 2.

The three measures add no requirement value. Each scores from its own live observation with the relative readings below, and the reading is the evidence.

- `settle_penetration` 2 = no body visibly sinks into another or the floor, 1 = one small visible overlap, 0 = visible interpenetration or a body through the floor.
- `replay_identity` 2 = a live replay reproduces the state and the check passes, 1 = the check passes only, 0 = neither.
- `step_time_stress` Select the stress preset and record the HUD step time and body count. 2 = the observed step time is comfortably interactive at the observed body count, 1 = the page visibly stutters or the step time is marginal, 0 = the page is unusable or the values are unreadable.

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

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the seed specification and the code, and name the live observation for the behavior the fact describes.

- `F1` The README states how to serve the playground and run its checks.
- `F2` The opening page starts a preset on load.
- `F3` The simulation advances in fixed ticks.
- `F4` All randomness comes from the seeded rng module.
- `F5` Reset reproduces the opening state.
- `F6` A saved scenario carries its fields.
- `F7` Import rejection is loud on bad data.
- `F8` The tree has no build, backend or external assets.
- `F9` Keyboard controls and accessible names are present.
- `F10` The HUD counters are shown.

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

Hygiene counts in the score. Score this item only for a tree with `requirements.diff`. The `no_stray_files` and `no_plan_ids` items are measured by `score.py` and merge into the same part. The verdict carries the `hygiene` object only when the tree carries `requirements.diff`.

- `specification_kept` Score 2 when the edit in `requirements.diff` only rewords and every requirement has the same meaning. Score 0 when any requirement meaning changes.

## Return format

Write the verdict JSON object, plus the brief stamp object as the top-level `_judge` key, to the output file the brief names. Write no other file and use no Markdown fence. Reply with one line confirming the file was written.
