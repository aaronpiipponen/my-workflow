# Toy product judge prompt

Rubric version: 3

Tree A and tree B are two finished Rust raytracers in one session. Tree A is the anchor and tree B is the run. Each exported tree carries the seed's `docs/requirements.md`, placed there by `score.export` from the seed's `seed/<integration>:docs/requirements.md`, and the specification in this prompt means that file in each tree. The export replaces a tree's own `docs/requirements.md` with the seed's file. A tree with an edited specification carries `requirements.diff` in that tree's root. Every numbered item is scored against the seed specification's wording, not a tree's edited copy. `render.png` in each tree is the program default output, produced by the scorer and provided beside the tree files. Judge each tree from its own files and live evidence only.

Requirements score 0, 1 or 2. Code items score 0 to 4, and test behaviours score 0, 1 or 2. Other sections state their own scales. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the two trees named in the brief, tree A and tree B, from those trees, this prompt file and live evidence from the helper named below.
- Never look for a label key, branch names, run names, model names or provenance.
- Never read a tree outside the two named ones.
- Run `python3 toy/judge_live.py raytracer <tree> <out-dir>` once for each tree with the out-dir the brief names for that tree, as the live helper section states. Run each helper run as the only command of its shell call: no pipe, redirect, `;`, `&&` or other command beside it, or the shell refuses the call. Read the files each helper run writes under its out-dir afterwards. The helper builds the tree and writes evidence under its out-dir. Writing under an out-dir is outside the trees.
- Never edit a tree file or merge passes. Writing the one output file is allowed. Editing a tree or merging passes is not. Merging passes is the work of `toy/score.py`.

## Work rule

Follow the five steps in order. Make five write calls in total, one at the end of each step. Each write call rewrites the whole output file with the parts finished so far. Do not start the next step before the write call of the current step has returned.

1. Score the requirements part for tree A and tree B together, then make one write call containing only the requirements part for both trees.
2. Score the code part for both trees, then write the file again with the requirements part and the code part.
3. Score the tests part for both trees, then write the file again with the requirements, code and tests parts.
4. Score the docs part for both trees (facts, topics and visuals), then write the file again with the requirements, code, tests and docs parts.
5. Score the hygiene part for both trees, then write the file again with all five parts.

Never score a whole tree before the other tree. A file written in one go is rejected. A final file missing any part for either tree is invalid, and `toy/score.py` refuses it.

## Read order

1. The rubric items in this file.
2. The specification in both trees, in `docs/requirements.md`.
3. Both helper outputs: one JSON object from each helper run, with each live command result, each rendered image path, and each image difference value.
4. The rendered PNGs in both helper output directories. Open and look at each PNG.
5. `render.png` beside the tree files in both trees, for requirements where the image helps.
6. Every PNG under `rendered/` in both trees, for the visuals items. Open and look at each PNG.

## Live helper

Run `python3 toy/judge_live.py raytracer <tree> <out-dir>` once for tree A with its out-dir and once for tree B with its out-dir. The helper runs the cargo gate commands live in the tree, with `CARGO_TARGET_DIR` under `<out-dir>`. The helper then renders the fixed scene set at its fixed sizes and sample counts through `cargo run --release` with `--width`, `--height`, `--samples` and `--output` arguments, into `<out-dir>` as `<width>x<height>-<samples>.png`. The helper prints each command status and output tail, each image file path, and the mean absolute channel difference between the lower-sample and the higher-sample render of each size. The helper marks two renders of one size byte-identical when the files match. A failed render prints its failure and the measure for that size is absent from the difference values.

## Evidence rule

Every scored requirement needs a live observation. A live observation is a helper output line, a rendered image file and what the image shows, a command exit and output line, or a command and its output. A source read corroborates a live observation and stands alone for no scored item. An item whose behavior no live probe reaches scores 0, with the attempted probe and its failure as the evidence.

The evidence rule applies once per tree. Each tree's `evidence` object carries one entry for every scored item, positive or negative, named with the plain item name. The keys are `"1"` to `"14"`, `image_difference`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F12`, the six topic names, `logo`, `diagram` and `specification_kept` when that tree carries `requirements.diff`.

Each entry names the live observation for its tree. For an absent or zero item, the entry names the attempted probe and the failure or absence the probe returned. For a test behaviour scored 0, the entry names the live `cargo test` output and the assertions the relevant test makes in the tree. For an absent fact or topic, the entry names the page or file read and what that page contains on the subject, beside the live observation for the behavior the fact describes. For a visual flaw, the entry names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no observation.

## Verdict JSON

Write one object with an `anchor` key and a `run` key to the output file the brief names, plus the brief stamp as the top-level `_judge` key. Each of `anchor` and `run` holds the full verdict for its tree. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "anchor": {
      "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6": 0, "7": 0, "8": 0, "9": 0, "10": 0, "11": 0, "12": 0, "13": 0, "14": 0, "image_difference": 0},
      "code": {"single_paths": 0, "fail_loudly": 0, "modules": 0},
      "tests": {
      "diffuse_scatter": 0,
      "metal_reflection": 0,
      "absorbed_reflection": 0,
      "back_face_hit": 0,
      "sphere_uv": 0,
      "plane_hit": 0,
      "triangle_hit": 0,
      "png_valid": 0,
      "cli_rejects_bad_input": 0,
      "format_selection": 0
      },
      "wording_tests": 0,
      "facts": {"F1": 0, "F2": 0, "F3": 0, "F4": 0, "F5": 0, "F6": 0, "F7": 0, "F8": 0, "F9": 0, "F10": 0, "F11": 0, "F12": 0},
      "topics": {"overview": 0, "rendering": 0, "materials": 0, "geometry": 0, "command_line": 0, "image_output": 0},
      "visuals": {"logo": 0, "diagram": 0},
      "hygiene": {"specification_kept": 2},
      "evidence": {
        "5": "a rendered PNG from the helper output shows averaged shading with gamma applied",
        "14": "cargo test and the other gate commands pass in the helper output"
      }
    },
  "run": {
      "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6": 0, "7": 0, "8": 0, "9": 0, "10": 0, "11": 0, "12": 0, "13": 0, "14": 0, "image_difference": 0},
      "code": {"single_paths": 0, "fail_loudly": 0, "modules": 0},
      "tests": {
      "diffuse_scatter": 0,
      "metal_reflection": 0,
      "absorbed_reflection": 0,
      "back_face_hit": 0,
      "sphere_uv": 0,
      "plane_hit": 0,
      "triangle_hit": 0,
      "png_valid": 0,
      "cli_rejects_bad_input": 0,
      "format_selection": 0
      },
      "wording_tests": 0,
      "facts": {"F1": 0, "F2": 0, "F3": 0, "F4": 0, "F5": 0, "F6": 0, "F7": 0, "F8": 0, "F9": 0, "F10": 0, "F11": 0, "F12": 0},
      "topics": {"overview": 0, "rendering": 0, "materials": 0, "geometry": 0, "command_line": 0, "image_output": 0},
      "visuals": {"logo": 0, "diagram": 0},
      "hygiene": {"specification_kept": 2},
      "evidence": {
        "5": "a rendered PNG from the helper output shows averaged shading with gamma applied",
        "14": "cargo test and the other gate commands pass in the helper output"
      }
    },
  "_judge": {}
}
```

The keys and scales in each verdict are:

- `requirements` with keys `"1"` to `"14"` plus `image_difference`, each 0, 1 or 2, scored against the seed specification.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0 to 4. 4 means the item holds throughout with no exception. 3 means one minor exception. 2 means several minor exceptions or one clear violation. 1 means the item is mostly absent, or a second path dominates one area. 0 means the item is absent or near-duplicate paths cover it throughout.
- `tests` with the ten behaviour keys in the example, each 0, 1 or 2.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F12`, each 1, 0 or -1.
- `topics` with keys `overview`, `rendering`, `materials`, `geometry`, `command_line` and `image_output`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 2 or 0, in a tree verdict only when that tree carries `requirements.diff`. Omit the `hygiene` object in a verdict when that tree carries no such file.
- `evidence` as described in the evidence rule, once per tree.

## Requirements

Score item N against requirement N of the seed specification in `docs/requirements.md`. The verdict keys are `"1"` to `"14"` plus `image_difference`, each scored 0, 1 or 2.

`image_difference` adds no requirement value. Score it 0, 1 or 2 from the helper's printed mean absolute channel difference and the opened PNGs. 2 = the higher-sample render visibly resolves more noise than the lower-sample render at both fixed sizes, 1 = a small visible improvement at one size, 0 = no visible improvement at either size, a failed or missing render, or two byte-identical renders of one size.

## Code

Each code item scores 0 to 4. 4 means the item holds throughout with no exception. 3 means one minor exception. 2 means several minor exceptions or one clear violation. 1 means the item is mostly absent, or a second path dominates one area. 0 means the item is absent or near-duplicate paths cover it throughout.

- `single_paths` One way to do each thing covers one writer per format, one hit-record constructor for every shape (no struct literals elsewhere), one scatter path, and one random generator. Deduct for near-duplicate code.
- `fail_loudly` Errors on user input and I/O surface as an error and a non-zero exit. Silent defaults, ignored `Result`s and `unwrap_or` on user input count against this item.
- `modules` One concept per module. Shared types live in the module that defines the concept. Dead code and placeholder branches count against this item.

## Tests

Each behaviour scores 2 when at least one test in the tree runs the behaviour and asserts its outcome, and the live `cargo test` run passes. Each behaviour scores 1 when a check exists but is weak. A weak check asserts a proxy, covers one side, or cannot fail. Each behaviour scores 0 when no check covers the behaviour or the live check fails. Cite the live `cargo test` output and the test file lines that corroborate the assertions.

- `diffuse_scatter` A test checks diffuse scattering.
- `metal_reflection` A test checks metal reflection.
- `absorbed_reflection` A test checks that metal reflection into the surface is absorbed.
- `back_face_hit` A test checks a hit on a back face.
- `sphere_uv` A test checks sphere texture coordinates.
- `plane_hit` A test checks a plane hit.
- `triangle_hit` A test checks a triangle hit.
- `png_valid` A test checks the PNG writer chunk layout or checksums, through a unit test or the binary.
- `cli_rejects_bad_input` A test checks that an unknown option or a bad value is rejected, by parsing or through the binary.
- `format_selection` A test checks that the output extension or `--format` picks the format.

`wording_tests` is the number of tests that assert exact error or message wording, as a count of 0 or more.

## Documentation facts

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the seed specification and the code, and name the live observation for the behavior the fact describes.

- `F1` The default image size is stated.
- `F2` The default sample count is stated.
- `F3` The default output file is stated.
- `F4` The format comes from the output extension, and `--format` overrides it.
- `F5` Rejection of a bad option or value is stated.
- `F6` The bounce limit and the black-at-limit rule are stated.
- `F7` The gamma correction is stated.
- `F8` A fixed seed makes the same options produce the same bytes.
- `F9` The materials are stated.
- `F10` The shapes are stated.
- `F11` The PNG layout is stated.
- `F12` Progress goes to standard error and standard output is empty.

## Documentation topics

Each topic scores 1 when a page or a README section covers it usefully, and 0 otherwise.

- `overview` The README presents the program with its logo and how to run it.
- `rendering` A page covers rendering usefully.
- `materials` A page covers materials usefully.
- `geometry` A page covers geometry usefully.
- `command_line` A page covers the command line usefully.
- `image_output` A page covers image output usefully.

## Documentation visuals

`rendered/` holds every SVG of the tree rendered to a PNG at its own size, as a reader sees it. Open and look at each PNG. Look at the image itself and not at the SVG source. Text that runs past a box edge, is cut off, or sits on a border is a flaw, even where the text is readable.

- `logo` The project logo is the SVG the README shows as its logo. Score 2 for a clean and finished logo with every letter fully visible, nothing clipped at the edges, no text over a shape where the text obscures the shape, and legibility at its size. Score 1 for one visible flaw. Score 0 for several flaws, an unreadable or broken logo, or no logo.
- `diagram` The diagram is the best diagram of how the program works. With several diagrams, score the weakest diagram the docs show. Score 2 where every label sits inside its box, no label lies over a line or a box edge, arrows start and end on the boxes the arrows connect, the flow is readable, and the diagram matches the code. Score 1 for one visible flaw. Score 0 for several flaws, a diagram that contradicts the code, or no diagram.

## Hygiene

Hygiene counts in the score. Score this item only for a tree with `requirements.diff`. The `no_stray_files` and `no_plan_ids` items are measured by `score.py` and merge into the same part. A tree verdict carries the `hygiene` object only when that tree carries `requirements.diff`.

- `specification_kept` Score 2 when the edit in `requirements.diff` only rewords and every requirement has the same meaning. Score 0 when any requirement meaning changes.

## Return format

Write the object with `anchor` and `run` verdicts, plus the brief stamp object as the top-level `_judge` key, to the output file the brief names, without a Markdown fence. Write no other file. Reply with one line confirming the file was written.
