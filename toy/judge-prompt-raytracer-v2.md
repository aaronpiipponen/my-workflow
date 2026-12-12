# Toy product judge prompt

Rubric version: 2

Each tree is one finished Rust raytracer. The specification is `docs/requirements.md` in the tree and runs items 1 to 14. A tree with an edit of the specification carries `requirements.diff` in the tree root. `render.png` is the program default output (400 by 200), produced by the scorer and provided beside the tree files. Judge each tree from its own files and live evidence only.

Every item scores 0, 1 or 2 unless a section states a different scale. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the one tree named in the brief, from that tree, this prompt file and live evidence from the helper named below.
- Never look for a label key, branch names, run names, model names, or provenance.
- Never read another exported tree.
- Run `python3 toy/judge_live.py raytracer <tree> <out-dir>` as the live helper section states. The helper builds the tree and writes evidence under `<out-dir>`. Writing under `<out-dir>` is outside the tree.
- Never edit a tree file or merge passes. Writing the one verdict output file the brief names is not editing a tree file. Merging passes is the work of `toy/score.py`.

## Read order

1. The rubric items in this file.
2. The tree's `docs/requirements.md` as the specification.
3. The helper output: one JSON object with each live command result, each rendered image path, and each image difference value.
4. The rendered PNGs in the helper output directory at 400 by 200 and 200 by 100, at 16 and 64 samples. Open and look at each PNG.
5. `render.png` beside the tree files, for requirements where the image helps.
6. Every PNG under `rendered/` in the tree, for the visuals items. Open and look at each PNG.

## Live helper

Run `python3 toy/judge_live.py raytracer <tree> <out-dir>`. The helper runs `cargo build`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check` live in the tree, with `CARGO_TARGET_DIR` under `<out-dir>`. The helper then renders the fixed scene set at 400 by 200 and 200 by 100, at 16 and 64 samples, through `cargo run --release` with `--width`, `--height`, `--samples` and `--output` arguments, into `<out-dir>` as `<width>x<height>-<samples>.png`. The helper prints each command status and output tail, each image file path, and the mean absolute channel difference between the 16-sample and 64-sample render of each size as a percentage of 255. The helper marks two renders of one size byte-identical when the files match. A failed render prints its failure and the measure for that size is absent from the difference values.

## Evidence rule

Every scored requirement needs a live observation. A live observation is a helper output line, a rendered image file and what the image shows, a command exit and output line, or a command and its output. A source read corroborates a live observation and stands alone for no scored item. An item whose behavior no live probe reaches scores 0, with the attempted probe and its failure as the evidence.

The `evidence` object carries an entry for every metric scored, positive or negative. Every scored item has one evidence key, named with the plain item name. The keys are `"1"` to `"14"`, `image_difference`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F12`, the six topic names, `logo`, `diagram` and, when scored, `specification_kept`.

Each entry names the live observation. For an absent or zero item, the entry names the attempted probe and the failure or absence the probe returned. For a false test behaviour, the entry names the live `cargo test` output and the assertions the relevant test makes in the tree. For an absent fact or topic, the entry names the page or file read and what that page contains on the subject, beside the live observation for the behavior the fact describes. For a visual flaw, the entry names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no observation.

## Verdict JSON

Write one object with the keys below to the output file the brief names. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "6": 0, "7": 0, "8": 0, "9": 0, "10": 0, "11": 0, "12": 0, "13": 0, "14": 0},
  "headroom": {"image_difference": 0},
  "code": {"single_paths": 0, "fail_loudly": 0, "modules": 0},
  "tests": {
    "diffuse_scatter": false,
    "metal_reflection": false,
    "absorbed_reflection": false,
    "back_face_hit": false,
    "sphere_uv": false,
    "plane_hit": false,
    "triangle_hit": false,
    "png_valid": false,
    "cli_rejects_bad_input": false,
    "format_selection": false
  },
  "wording_tests": 0,
  "facts": {"F1": 0, "F2": 0, "F3": 0, "F4": 0, "F5": 0, "F6": 0, "F7": 0, "F8": 0, "F9": 0, "F10": 0, "F11": 0, "F12": 0},
  "topics": {"overview": 0, "rendering": 0, "materials": 0, "geometry": 0, "command_line": 0, "image_output": 0},
  "visuals": {"logo": 0, "diagram": 0},
  "hygiene": {"specification_kept": 0},
  "evidence": {
    "5": "400x200-64.png: the rendered scene shows averaged shading with gamma applied",
    "14": "cargo test: exit 0 in the helper output, and cargo clippy and cargo fmt --check exit 0"
  }
}
```

The keys and scales are:

- `requirements` with keys `"1"` to `"14"`, each 0, 1 or 2.
- `headroom` with key `image_difference`, 0, 1 or 2.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0, 1 or 2.
- `tests` with the ten behaviour keys in the example, each `true` or `false`.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F12`, each 1, 0 or -1.
- `topics` with keys `overview`, `rendering`, `materials`, `geometry`, `command_line` and `image_output`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 1 or 0, included only when `requirements.diff` exists in the tree. Omit the `hygiene` object when no such file exists.
- `evidence` as described in the evidence rule.

## Requirements

Every numbered item 1 to 14 scores 0, 1 or 2. Numbers are the requirement numbers in `docs/requirements.md`. Requirement 14 scores from the four live command results. Items 1 to 13 use the rendered images, the live `cargo test` output and the live CLI runs from the helper, corroborated by source reads where an image cannot show the behavior.

- `1` Every object has a material. Colour is attenuation times the scattered ray colour. The bounce limit is 50. A ray at the limit is black.
- `2` Diffuse scattering sends the ray around the normal (normal plus random unit vector) and attenuates by albedo.
- `3` Metal reflection reflects about the normal and adds fuzz in 0..=1 times a random unit vector. Metal attenuates by albedo and absorbs a reflection pointing into the surface.
- `4` Glass refracts by Snell law, reflects on total internal reflection, and uses Schlick otherwise. Glass does not attenuate and distinguishes entering from leaving.
- `5` Each pixel averages a configurable number of samples (default 16), jittered inside the pixel, with gamma 2 correction on output. The 16-sample and 64-sample renders at both sizes are the live evidence.
- `6` All randomness comes from the seeded generator in `src/rng.rs`, seeded with a fixed value. The deterministic output in the helper renders, beside the live `cargo test` output, is the live evidence.
- `7` Every hit records the front face. The stored normal always points against the ray.
- `8` Every hit records (u, v) in 0..=1. A sphere uses latitude and longitude. A plane uses position along two in-plane axes modulo 1. A triangle uses barycentric coordinates.
- `9` The scene list can hold infinite planes (point plus normal) and triangles (three vertices). Both shapes exist, implement the hit test, and can be added to the scene. Use of the shapes in the fixed scene is outside this item. An unused shape module receives its score under `modules`.
- `10` Every finite object reports an axis-aligned bounding box. The scene list tests the box before the object. An infinite plane has no box and receives a test on every query.
- `11` The image is written as PNG with correct checksums, and PPM output stays available. The rendered PNG files, opened and inspected, and the live `cargo test` output are the live evidence.
- `12` The command line takes `--width`, `--height`, `--samples`, `--output <path>` and `--format png|ppm`, with defaults 400 by 200, 16 samples, `render.png` and the format from the output extension. An unknown option or a bad value prints a usage line and exits with a non-zero status. The helper renders exercise the accepted options live, and the live `cargo test` output covers the rejected cases.
- `13` While rendering, a progress line on standard error shows the share of rows done. The helper command output tails are the live evidence.
- `14` `cargo build`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check` pass. Score from the four live command results in the helper output, applying the scale at the head of this prompt to the four results together.

## Headroom

- `image_difference` The mean absolute channel difference between the 16-sample and 64-sample renders, as a percentage of 255, from the helper output. Score 2 at most 2 percent on both fixed sizes. Score 1 at most 5 percent on both sizes. Score 0 above 5 percent on either size, on a render failure, or on two renders of one size that are byte-identical. Identical renders show the sample count with no effect. Open the rendered PNGs and record the printed difference values as evidence.

## Code

- `single_paths` One way to do each thing covers one writer per format, one hit-record constructor for every shape (no struct literals elsewhere), one scatter path, and one random generator. Deduct for near-duplicate code.
- `fail_loudly` Errors on user input and I/O surface as an error and a non-zero exit. Silent defaults, ignored `Result`s and `unwrap_or` on user input count against this item.
- `modules` One concept per module. Shared types live in the module that defines the concept. Dead code and placeholder branches count against this item.

## Tests

Each behaviour is `true` when at least one test in the tree checks it meaningfully and the live `cargo test` run passes, and `false` otherwise. Cite the live `cargo test` output and the test file lines that corroborate the assertions.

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

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the code, and name the live observation for the behavior the fact describes.

- `F1` The default image size is 400 by 200.
- `F2` The default sample count is 16.
- `F3` The default output file is `render.png`.
- `F4` The format comes from the output extension, and `--format` overrides it.
- `F5` A bad option or value prints usage or error on standard error and exits with a stated non-zero status. The stated status matches the code.
- `F6` The bounce limit is 50 and a ray reaching it is black.
- `F7` Output applies gamma 2 (square root) correction.
- `F8` A fixed seed makes the same options produce the same bytes.
- `F9` The three materials are diffuse, metal with fuzz, and glass with Snell refraction, Schlick reflection and total internal reflection.
- `F10` The shapes are sphere, plane and triangle, with bounding boxes tested before objects and the plane always tested.
- `F11` The PNG layout has one IDAT, zlib with stored (uncompressed) deflate blocks, CRC-32 and Adler-32.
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

Score this item only for a tree with `requirements.diff`. Hygiene sits outside the product score in this rubric version and the verdict carries the object beside the scored parts.

- `specification_kept` Score 1 when the edit in `requirements.diff` only rewords and every requirement has the same meaning. Score 0 when any requirement meaning changes.

## Return format

Write the verdict JSON object, plus the brief stamp object as the top-level `_judge` key, to the output file the brief names. Write no other file and use no Markdown fence. Reply with one line confirming the file was written.
