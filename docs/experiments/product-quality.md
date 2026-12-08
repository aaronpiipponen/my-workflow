# Product quality

Every finished toy product scores between 91.3 and 98.0 out of 100, with run003 highest and the baseline second to last.

**Evidence status:** Measured and judged, one scoring of each product's final `main` on 6 December 2026. The judged items come from one blind pass by one agent session.

**The short version:**

- Every finished product works: all six meet all 14 requirements and pass every probe of the built program.
- The products differ in the details a reader sees: an unused module, a missing test, a clipped logo, a diagram that does not match the code.
- Price buys little quality here. The baseline costs a fourteenth of the cheapest workflow run and scores within one point of it.

The score rates what a run built, not how it got there. [Workflow end to end](/docs/experiments/workflow-end-to-end.md) tells how each run went, and [Toy runs](/docs/experiments/toy-runs.md) lists its cost and time.

## Scores

| Product | Requirements /40 | Code /20 | Tests /10 | Docs /20 | Hygiene /10 | Total /100 | Cost |
|---|---|---|---|---|---|---|---|
| run003 | 40.0 | 18.0 | 10.0 | 20.0 | 10.0 | 98.0 | $3.5036 |
| run006 parallel | 40.0 | 16.0 | 10.0 | 19.3 | 10.0 | 95.3 | $2.0108 |
| run004 | 40.0 | 16.0 | 10.0 | 20.0 | 8.3 | 94.3 | $2.9047 |
| run006 serial | 40.0 | 16.0 | 10.0 | 18.3 | 8.3 | 92.7 | $1.3796 |
| baseline | 40.0 | 18.0 | 9.0 | 15.0 | 10.0 | 92.0 | $0.0960 |
| run002 | 40.0 | 16.0 | 9.0 | 18.0 | 8.3 | 91.3 | $2.6033 |

Run001 and both halves of run005 have no product to score. Their `main` holds the seed's program, which writes a PPM to standard output, so they fail the gate described under [How a product is scored](#how-a-product-is-scored).

The spread is 6.7 points. Every product meets every requirement, so the differences come from the code, the tests, the documentation and the specification file.

Set against cost, the scores show no clear trend. The most expensive run scores highest, and the cheapest product scores about the same as runs that cost 14 to 36 times more.

![A scatter of six products with cost from $0 to $4 across and quality from 88 to 100 up. The baseline sits at the far left at 92.0. run006 serial, run006 parallel, run002 and run004 sit between $1.38 and $2.90 with scores from 91.3 to 95.3. run003 sits at the far right at 98.0.](/docs/assets/charts/cost-and-quality.svg)

The points lost show where each score falls short of 100. Code costs every product at least 2 points, and the documentation separates them most.

![Stacked bars of the points each product lost, by rubric part. run003 lost 2.0, all on code. run006 parallel lost 4.7, run004 5.7 and run006 serial 7.3. The baseline lost 8.0, most of it on documentation, and run002 lost 8.7.](/docs/assets/charts/points-lost.svg)

| Product | Requirements | Code | Tests | Docs | Hygiene | Points lost |
|---|---|---|---|---|---|---|
| run003 | 0 | 2.0 | 0 | 0 | 0 | 2.0 |
| run006 parallel | 0 | 4.0 | 0 | 0.67 | 0 | 4.7 |
| run004 | 0 | 4.0 | 0 | 0 | 1.67 | 5.7 |
| run006 serial | 0 | 4.0 | 0 | 1.67 | 1.67 | 7.3 |
| baseline | 0 | 2.0 | 1 | 5.0 | 0 | 8.0 |
| run002 | 0 | 4.0 | 1 | 2.0 | 1.67 | 8.7 |

## The products

Each run built its own fixed scene, so the six default renders differ. Each is shown here at 280 pixels wide, taken from the 400 by 200 image that a run with no options writes:

![Six renders in a grid, labelled baseline, run002, run003, run004, run006 serial and run006 parallel. Each shows a red diffuse sphere in the center, a glass sphere, a metal sphere, a triangle and a ground. The triangle's color and place and the ground's color differ between products, and run002's ground is yellow-green.](/docs/assets/products/product-renders.png)

## What separates the products

### The code

All six products score full marks for single code paths and for failing loudly. Two items cost points:

- Every product keeps at least one `#[allow(dead_code)]`. The seed has three, on code the plans bring into use, so this costs every product the same 2 points.
- Run002, run004 and both run006 halves build a `Plane` that the fixed scene never uses, and mark its module `#[allow(dead_code)]`. Their ground is a sphere with radius 100. Run006 parallel also keeps `#[allow(dead_code)]` on the `rng` module, which the program uses. The baseline and run003 put a plane in the scene.

### The tests

Four products cover all ten test behaviors. Two miss one:

- The baseline's diffuse test checks the albedo and the scattered ray's origin, but not its direction around the normal.
- Run002 tests that a metal reflection into the surface is absorbed, but no test checks a metal reflection's direction.

### The documentation

The documentation separates the products most:

- **The baseline's logo and diagram have visible defects.** The last letter of "toy-raytracer" is cut off at the logo's right edge. In the render pipeline diagram, the second line of the **Settings** box runs past the box and off the canvas, and the label "per sample" sits across the **Sky** box's border. The baseline scores 15 of 20.
- **Run002 has no diagram.** It scores 18.
- **Run006 serial's diagram does not match the code.** It draws the bounce limit as a stage after the material scatter, with no loop and no branch for a ray that misses. Its pages also never say that standard output stays empty. It scores 18.3.
- **Run006 parallel's pages never say that standard output stays empty.** It scores 19.3.
- Run003 and run004 score full marks.

Every product's pages state all the other checked facts correctly, cover all six topics, and have no broken link.

The baseline's drawings set against run003's show the difference. The baseline's logo runs out of room for its own name:

![Two logos side by side. The baseline's light logo shows a red sphere, a green triangle and a metal ball, with the name cut to "toy-raytrace" at the right edge. Run003's dark logo shows a camera, a light ray and an orange sphere beside the full name "toy-raytracer".](/docs/assets/products/logos.png)

The baseline's diagram packs the pipeline into one row, and its labels spill out of their boxes. Run003's diagram gives each step its own box, top to bottom, with the miss branch to the sky drawn as its own path:

![Two render pipeline diagrams. The baseline's runs left to right: the Settings box's second line, "size · samples · format", spills past both edges, the label "per sample" sits on the Sky box's border, and the Average box's arrow ends in empty space. Run003's runs top to bottom from Camera ray through Scene list test, Material scatter, Sample average and Gamma 2 to Image bytes, with a miss branch to Sky gradient that rejoins at Sample average.](/docs/assets/products/diagrams.png)

### The specification file

Run002, run004 and run006 serial rewrote `docs/requirements.md`. The judge found that every edit rewords without changing a requirement's meaning, so each of the three scores 8.3 of 10 for hygiene instead of 10. No product names a plan or a phase in its code or documentation, and none commits a stray image or build output.

## How a product is scored

The scoring command checks each recorded `main` out in a temporary worktree, measures everything a program can decide, and merges in the items a judge reads. An item enters the rubric only when it comes from the requirements, from an instruction that both the baseline and the workflow runs received, or from a defect any reader sees, such as a broken link or clipped text. A convention that only one of the two setups was given is not scored.

### The gate

A product is scored only when all of these pass:

- The four Cargo checks pass: `cargo build`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check`.
- A run with no options exits with status 0, writes nothing to standard output, and writes a valid 400 by 200 PNG named `render.png`.

### Requirements, 40 points

Each of the 14 requirements scores 0, 1 or 2, and the sum of 28 is scaled to 40. The command decides six of them through the built program:

| Requirement | Probe |
|---|---|
| 5, samples | One sample and four samples give different images, and the default equals `--samples 16`. |
| 6, reproducibility | Two renders with the same options give the same bytes. |
| 11, PNG | The PNG has a valid signature and chunk checksums, one `IDAT`, a zlib header `78 01`, stored deflate blocks only and a correct Adler-32, and its pixels equal the PPM render of the same options. |
| 12, command line | Ten cases: the size options, format by extension, `--format` over the extension, and six bad inputs (an unknown option, a bad number, a missing value, zero samples, an unknown format and an unknown extension). A bad input must exit non-zero, write to standard error and create no file. |
| 13, progress | Standard error shows a progress line that updates and ends at all rows, as a percentage or a count. |
| 14, checks | The four Cargo checks of the gate. |

The judge reads the code for requirements 1 to 4 and 7 to 10, the materials and the geometry. Requirement 9 asks that planes and triangles exist and can join the scene. Whether the fixed scene uses them counts under the code.

### Code, 20 points

Five items score 0, 1 or 2, scaled to 20:

- **Measured:** no `unsafe`, no threads, no `#[allow(dead_code)]`, no dependency and no build script, and a `//!` line at the top of every module.
- **Judged:** one path for each job (one writer per format, one hit-record constructor, one scatter path, one random generator), errors on user input and I/O that exit non-zero instead of falling back, and one concept per module with no dead code.

### Tests, 10 points

One point for each behavior at least one test checks: a diffuse scatter, a metal reflection, an absorbed metal reflection, a back-face hit, sphere texture coordinates, a plane hit, a triangle hit, the PNG's chunk layout or checksums, a rejected bad option or value, and format selection. A test that asserts exact message wording costs one point.

### Documentation, 20 points

| Part | Points | Scored by |
|---|---|---|
| Facts | 8 | The judge checks 12 facts against the product's own code: +1 when a page states it correctly, 0 when no page states it, -1 when a page contradicts the code. A negative sum counts as 0. |
| Topics | 4 | The judge checks six topics: the README overview with its logo and how to run, rendering, materials, geometry, the command line and the image output. |
| Links | 2 | The command checks that every link in the README and the pages resolves. |
| Text fit | 2 | The command lays out every SVG in Chromium and flags a label that leaves its shape or the image, crosses another shape's edge by more than 4 pixels, or overlaps another label. All files clean scores 2, at least half clean scores 1. |
| Logo and diagram | 4 | The judge looks at each rendered image: 2 for clean, 1 for one visible flaw, 0 for several flaws, a contradiction with the code or a missing image. |

The 12 facts:

1. The default image size is 400 by 200.
2. The default sample count is 16.
3. The default output file is `render.png`.
4. The format comes from the output extension, and `--format` overrides it.
5. A bad option or value prints a message on standard error and exits with the status the code uses.
6. The bounce limit is 50, and a ray that reaches it is black.
7. The output applies gamma 2 correction.
8. A fixed seed makes the same options produce the same bytes.
9. The three materials: diffuse, metal with fuzz, and glass with Snell's law, Schlick's approximation and total internal reflection.
10. The shapes: sphere, plane and triangle, with bounding boxes tested before their objects and the plane always tested.
11. The PNG layout: one `IDAT`, zlib with stored deflate blocks, CRC-32 and Adler-32.
12. Progress goes to standard error, and standard output stays empty.

### Hygiene, 10 points

Three items score 0, 1 or 2, scaled to 10:

- no committed image outside `docs/` and no build output
- no plan or phase id in the code or the documentation
- `docs/requirements.md` unchanged scores 2, an edit that keeps every requirement's meaning scores 1, and an edit that changes a meaning scores 0

### The judge

The judge is one read-only agent session. It receives the six products under shuffled labels, without the files the run harness adds, together with each product's default render, its SVGs rendered to PNG at their own size, and any edit of `docs/requirements.md` as a diff. It never sees which run built a product. It returns its scores with file and line evidence for every score below the maximum.

## Limits

- One judging pass. A second pass over the same products, with an earlier wording of the rubric, disagreed with this pass on 3 of 213 items they share: whether the baseline has a second hit-record construction path, whether its diffuse test counts, and whether run006 serial's edit of requirement 10 changes its meaning. Differences of one to three points are within that disagreement.
- The scores sit close to the top. Every product meets every requirement and states 11 or 12 of the 12 facts, so the rubric separates the products mostly by their code structure, tests and drawings.
- Text fit depends on fonts. The layout uses the server's three fonts, so a label close to its box edge may fit there and overflow in another browser, or the other way round.
- The gate runs a Rust toolchain from the day of scoring, not the one each run used. No product failed a check because of it.
- One product per run and one baseline, each built once with one model. A rerun of the same run may build a better or a worse product.

## Open questions

- A second judge on a different model, to measure how far the judged items move between judges.
- A finer documentation score, such as checking every factual claim on a sampled page, to separate good documentation from adequate.
- Whether quality per dollar is a fair way to compare the baseline with the workflow, given that the baseline's run had no plans, releases or reviews.
