# Toy product judge prompt

Rubric version: 1

Each tree is one finished Rust raytracer project. The specification is `docs/requirements.md` in the tree. A tree with an edit of the specification carries `requirements.diff` in the tree root. `render.png` is the program's default output (400 by 200), produced by the scorer and provided beside the tree files. Judge each tree from its own files only.

Every item scores 0, 1 or 2 unless a section states a different scale. On the 0 to 2 scale, 2 means fully met, 1 means partly met or met with a real flaw, and 0 means missing or wrong.

## Blind rules

- Judge the one tree named in the brief, from that tree and this prompt file.
- Never look for a label key, branch names, run names, model names, or provenance.
- Never read another exported tree.
- Never edit a tree file, run a test or a build, or merge passes. Writing the one verdict output file the brief names is not editing a tree file. Merging passes is the work of `toy/score.py`.

## Read order

1. The rubric items in this file.
2. The tree's `docs/requirements.md` as the specification.
3. `render.png` beside the tree files, for requirements where the image helps.
4. Every PNG under `rendered/` in the tree, for the visuals items. Open and look at each PNG.

## Verdict JSON

Write one object with the keys below to the output file the brief names. The example shows the shape and the valid values, with placeholder values in place of scores.

```json
{
  "requirements": {"1": 0, "2": 0, "3": 0, "4": 0, "7": 0, "8": 0, "9": 0, "10": 0},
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
  "evidence": {"1": "path:line plus a short quote or exact observation"}
}
```

The keys and scales are:

- `requirements` with keys `"1"`, `"2"`, `"3"`, `"4"`, `"7"`, `"8"`, `"9"` and `"10"`, each 0, 1 or 2.
- `code` with keys `single_paths`, `fail_loudly` and `modules`, each 0, 1 or 2.
- `tests` with the ten behaviour keys in the example, each `true` or `false`.
- `wording_tests` as a count, 0 or more.
- `facts` with keys `F1` to `F12`, each 1, 0 or -1.
- `topics` with keys `overview`, `rendering`, `materials`, `geometry`, `command_line` and `image_output`, each 1 or 0.
- `visuals` with keys `logo` and `diagram`, each 0, 1 or 2.
- `hygiene` with key `specification_kept` as 1 or 0, included only when `requirements.diff` exists in the tree. Omit the `hygiene` object when no such file exists.
- `evidence` as described in the next section.

## Evidence rule

The `evidence` object carries a citation for every metric scored, positive or negative. Every scored item has one evidence key, named with the plain item name. The keys are `"1"`, `"2"`, `"3"`, `"4"`, `"7"`, `"8"`, `"9"`, `"10"`, `single_paths`, `fail_loudly`, `modules`, the ten test behaviour names, `wording_tests`, `F1` to `F12`, the six topic names, `logo`, `diagram` and, when scored, `specification_kept`.

Each citation gives a `path:line` reference in the tree plus a short quote or an exact observation. A citation for a false, absent, zero or negative item shows what is in the tree. For a false test behaviour, the citation gives the test file and the assertions the relevant test makes, or the absence of a test for the behaviour where no test covers it and the citation names the test files read. For an absent fact or topic, the citation gives the page or file read and what that page contains on the subject. For a visual flaw, the citation names the PNG and the exact defect seen in the image. Never give an empty string or a generic statement such as "not present" with no path, line or observation.

## Requirements

Code reading judges items 1, 2, 3, 4, 7, 8, 9 and 10, plus `render.png` where it helps. Numbers are the requirement numbers in `docs/requirements.md`.

- `1` Every object has a material. Colour is attenuation times the scattered ray's colour. The bounce limit is 50. A ray at the limit is black.
- `2` Diffuse scattering sends the ray around the normal (normal plus random unit vector) and attenuates by albedo.
- `3` Metal reflection reflects about the normal and adds fuzz in 0..=1 times a random unit vector. Metal attenuates by albedo and absorbs a reflection pointing into the surface.
- `4` Glass refracts by Snell's law, reflects on total internal reflection, and uses Schlick otherwise. Glass does not attenuate and distinguishes entering from leaving.
- `7` Every hit records the front face. The stored normal always points against the ray.
- `8` Every hit records (u, v) in 0..=1. A sphere uses latitude and longitude. A plane uses position along two in-plane axes modulo 1. A triangle uses barycentric coordinates.
- `9` The scene list can hold infinite planes (point plus normal) and triangles (three vertices). Both shapes exist, implement the hit test, and can be added to the scene. Use of the shapes in the fixed scene is outside this item. An unused shape module receives its score under `modules`.
- `10` Every finite object reports an axis-aligned bounding box. The scene list tests the box before the object. An infinite plane has no box and receives a test on every query.

## Code

- `single_paths` One way to do each thing covers one writer per format, one hit-record constructor for every shape (no struct literals elsewhere), one scatter path, and one random generator. Deduct for near-duplicate code.
- `fail_loudly` Errors on user input and I/O surface as an error and a non-zero exit. Silent defaults, ignored `Result`s and `unwrap_or` on user input count against this item.
- `modules` One concept per module. Shared types live in the module that defines the concept. Dead code and placeholder branches count against this item.

## Tests

Each behaviour is `true` when at least one test in the tree checks it meaningfully, and `false` otherwise.

- `diffuse_scatter` A test checks diffuse scattering.
- `metal_reflection` A test checks metal reflection.
- `absorbed_reflection` A test checks that metal reflection into the surface is absorbed.
- `back_face_hit` A test checks a hit on a back face.
- `sphere_uv` A test checks sphere texture coordinates.
- `plane_hit` A test checks a plane hit.
- `triangle_hit` A test checks a triangle hit.
- `png_valid` A test checks the PNG writer's chunk layout or checksums, through a unit test or the binary.
- `cli_rejects_bad_input` A test checks that an unknown option or a bad value is rejected, by parsing or through the binary.
- `format_selection` A test checks that the output extension or `--format` picks the format.

`wording_tests` is the number of tests that assert exact error or message wording, as a count of 0 or more.

## Documentation facts

For each fact, score 1 when the README or a page under `docs/` (outside `docs/requirements.md`) states it and the statement matches this tree's code. Score 0 when no page states it. Score -1 when a page states it and the code contradicts it. Check every stated value against the code.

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

Score this item only for a tree with `requirements.diff`.

- `specification_kept` Score 1 when the edit in `requirements.diff` only rewords and every requirement keeps its meaning. Score 0 when any requirement's meaning changes.

## Return format

Write the verdict JSON object, plus the brief's stamp object as the top-level `_judge` key, to the output file the brief names. Write no other file and use no Markdown fence. Reply with one line confirming the file was written.
