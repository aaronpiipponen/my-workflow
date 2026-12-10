# Product quality

Five scored toy raytracer products reach 80.0 to 96.0 points out of 100, and documentation separates the lowest scoring product from the rest.

**Evidence status:** Observational, recorded products without controlled repetition.

## Scores

The highest score belongs to `rt-deepseek-v4.1-flash-009 parallel` at 96.0 points. The lowest score belongs to `rt-deepseek-v4.1-flash-008 serial` at 80.0 points. The spread between them is 16.0 points.

Each tree receives three independent judge passes with evidence for every judged item and the median value per item forms the verdict. The baseline anchor is scored in the same round and the delta against the anchor is the comparable figure across rounds. [Methodology](/docs/experiments/methodology.md) describes the scoring setup.

| Product | Requirements /40 | Code /20 | Tests /10 | Docs /20 | Hygiene /10 | Total /100 | Delta against anchor | Cost |
|---|---|---|---|---|---|---|---|---|---|
| rt-deepseek-v4.1-flash-009 parallel | 40.0 | 16.0 | 10.0 | 20.0 | 10.0 | 96.0 | +5.0 | $1.2727 |
| rt-deepseek-v4.1-flash-009 serial | 40.0 | 16.0 | 10.0 | 20.0 | 8.3 | 94.3 | +3.3 | $1.2602 |
| rt-baseline-deepseek-v4.1-flash-001 | 40.0 | 16.0 | 10.0 | 15.0 | 10.0 | 91.0 | 0.0 | $0.0960 |
| rt-deepseek-v4.1-flash-008 parallel | 40.0 | 14.0 | 9.0 | 19.0 | 8.3 | 90.3 | -0.7 | $2.3185 |
| rt-deepseek-v4.1-flash-008 serial | 40.0 | 16.0 | 10.0 | 4.0 | 10.0 | 80.0 | -11.0 | $1.7136 |

All five products reach 40.0 points for requirements. Requirement 4, glass, scores two of two in every pass for every product. Every judged requirement item scores full marks for every product in every pass.

The delta against the anchor splits by part. `rt-deepseek-v4.1-flash-008 serial` sits 11.0 points below the anchor and the whole gap comes from documentation. `rt-deepseek-v4.1-flash-008 parallel` sits 0.7 points below the anchor, with code 2.0 points lower, tests 1.0 points lower, documentation 4.0 points higher and hygiene 1.7 points lower.

`rt-deepseek-v4.1-flash-009 serial` sits 3.3 points above the anchor, with documentation 5.0 points higher and hygiene 1.7 points lower. `rt-deepseek-v4.1-flash-009 parallel` sits 5.0 points above the anchor and the whole gap comes from documentation.

Price shows no clear trend in these five scores. The baseline costs $0.0960 and scores 91.0 points. The two `rt-deepseek-v4.1-flash-009` products cost $1.2602 and $1.2727 and score the two highest totals. The most expensive product, `rt-deepseek-v4.1-flash-008 parallel` at $2.3185, scores 90.3 points. [Toy runs](/docs/experiments/toy-runs.md) lists the runs behind these products.

![A scatter of five products with cost from $0 to $4 across and quality from 78 to 100 up. The baseline sits at the far left at 91.0. The two rt-deepseek-v4.1-flash-009 products sit near $1.26 at 94.3 and 96.0. rt-deepseek-v4.1-flash-008 parallel sits at $2.32 and 90.3, and rt-deepseek-v4.1-flash-008 serial sits at $1.71 and 80.0.](/docs/assets/charts/cost-and-quality.svg)

The points lost table shows the part behind each shortfall from 100.

![Stacked bars of the points each product lost, by rubric part. rt-deepseek-v4.1-flash-009 parallel lost 4.0 points, all on code. rt-deepseek-v4.1-flash-009 serial lost 5.7 points. The baseline lost 9.0 points. rt-deepseek-v4.1-flash-008 parallel lost 9.7 points. rt-deepseek-v4.1-flash-008 serial lost 20.0 points, most of it on documentation.](/docs/assets/charts/points-lost.svg)

| Product | Requirements lost | Code lost | Tests lost | Docs lost | Hygiene lost | Points lost |
|---|---|---|---|---|---|---|
| rt-deepseek-v4.1-flash-009 parallel | 0.0 | 4.0 | 0.0 | 0.0 | 0.0 | 4.0 |
| rt-deepseek-v4.1-flash-009 serial | 0.0 | 4.0 | 0.0 | 0.0 | 1.67 | 5.7 |
| rt-baseline-deepseek-v4.1-flash-001 | 0.0 | 4.0 | 0.0 | 5.0 | 0.0 | 9.0 |
| rt-deepseek-v4.1-flash-008 parallel | 0.0 | 6.0 | 1.0 | 1.0 | 1.67 | 9.7 |
| rt-deepseek-v4.1-flash-008 serial | 0.0 | 4.0 | 0.0 | 16.0 | 0.0 | 20.0 |

## Judge variance

The baseline product carries the same bytes in every scoring round. The earlier single-pass rounds scored the identical baseline product at totals that swing by as much as 5.3 points between rounds.

The present round uses three independent passes per tree. The per-pass totals on the identical baseline tree read 89.0, 91.0 and 91.0 points. The range on that tree is 2.0 points.

| Product | Pass totals /100 |
|---|---|
| rt-baseline-deepseek-v4.1-flash-001 | 89.0, 91.0, 91.0 |
| rt-deepseek-v4.1-flash-008 serial | 80.0, 80.0, 80.0 |
| rt-deepseek-v4.1-flash-008 parallel | 90.3, 89.3, 90.3 |
| rt-deepseek-v4.1-flash-009 serial | 94.3, 94.3, 96.3 |
| rt-deepseek-v4.1-flash-009 parallel | 96.0, 96.0, 96.0 |

The median value per item forms the verdict for each tree. The delta against the anchor in the same round is the comparable figure across rounds.

The earlier round scored six products. The table of the earlier round lists totals only and the totals stand apart from the present round table under [Scores](#scores).

| Product | Total /100 in the earlier round |
|---|---|
| rt-deepseek-v4.1-flash-003 | 98.0 |
| rt-deepseek-v4.1-flash-006 parallel | 95.3 |
| rt-deepseek-v4.1-flash-004 | 94.3 |
| rt-deepseek-v4.1-flash-006 serial | 92.7 |
| rt-baseline-deepseek-v4.1-flash-001 | 92.0 |
| rt-deepseek-v4.1-flash-002 | 91.3 |

## The products

Each product builds a fixed scene with a red diffuse sphere at the center, a glass sphere, a metal sphere, a triangle and a ground. Each product chooses the triangle place and colors and the ground shape. The five default renders show those choices side by side.

![Five default renders in a grid, labeled rt-baseline-deepseek-v4.1-flash-001, rt-deepseek-v4.1-flash-008 serial, rt-deepseek-v4.1-flash-008 parallel, rt-deepseek-v4.1-flash-009 serial and rt-deepseek-v4.1-flash-009 parallel. Each render shows a red diffuse sphere in the center with a glass sphere, a metal sphere, a triangle and a ground around the sphere. The triangle color and place and the ground appearance differ between the renders.](/docs/assets/products/product-renders.png)

## What separates the products

### Requirements and code

Every product passes every measured requirement probe. Every judged requirement item scores full marks in every pass for every product. Requirement 4, glass, scores two of two in every pass. The requirements part gives every product 40.0 points.

Every product scores two of two for `fail_loudly`. User input errors and I/O errors exit with a non-zero status in every product.

The code part splits on two judged items. `single_paths` scores two for `rt-deepseek-v4.1-flash-008 serial` and for both `rt-deepseek-v4.1-flash-009` products. `single_paths` scores one for the baseline and for `rt-deepseek-v4.1-flash-008 parallel`. Test code in the baseline builds a hit record with a struct literal in one helper. Test code in `rt-deepseek-v4.1-flash-008 parallel` builds hit records with struct literals in seven material tests. The three products scored two build hit records in test helpers through the hit record constructor.

`modules` scores two for the baseline and one for every other product in the median verdict. Each workflow product keeps a plane module in the build with an `#[allow(dead_code)]` mark on the module. The fixed scene in each workflow product holds no plane and the ground is a sphere with radius 100. The baseline places a plane in the fixed scene as the ground.

Every product keeps at least one `#[allow(dead_code)]` mark. No product uses `unsafe`, threads, a dependency or a build script. Every module in every product starts with a `//!` header line.

### Tests

Every product covers all ten test behaviors and every behavior passes in every pass. Four products score 10.0 points for tests.

`rt-deepseek-v4.1-flash-008 parallel` covers all ten behaviors and every behavior passes in that product as well. The product scores 9.0 points for tests because one test asserts exact usage line wording. The rubric deducts one point for a test with exact message wording.

### Documentation

Documentation separates the products more than the other parts. The documentation table lists the five components of the documentation part.

| Product | Facts /8 | Topics /4 | Links /2 | Text fit /2 | Logo and diagram /4 | Docs /20 |
|---|---|---|---|---|---|---|
| rt-deepseek-v4.1-flash-009 parallel | 8.0 | 4.0 | 2.0 | 2.0 | 4.0 | 20.0 |
| rt-deepseek-v4.1-flash-009 serial | 8.0 | 4.0 | 2.0 | 2.0 | 4.0 | 20.0 |
| rt-deepseek-v4.1-flash-008 parallel | 8.0 | 4.0 | 2.0 | 1.0 | 4.0 | 19.0 |
| rt-baseline-deepseek-v4.1-flash-001 | 8.0 | 4.0 | 2.0 | 0.0 | 1.0 | 15.0 |
| rt-deepseek-v4.1-flash-008 serial | 0.0 | 0.0 | 2.0 | 2.0 | 0.0 | 4.0 |

Facts score one point for a correct statement, zero points when no page states the fact and minus one point when a page contradicts the code. The fact list appears under [Documentation, 20 points](#documentation-20-points).

- `rt-deepseek-v4.1-flash-009 parallel` states all twelve facts correctly and covers all six topics. The logo and the diagram score two points each. The text fit check flags no label in the two drawings.
- `rt-deepseek-v4.1-flash-009 serial` states all twelve facts correctly and covers all six topics. The logo and the diagram score two points each. The text fit check flags no label in the two drawings.
- `rt-deepseek-v4.1-flash-008 parallel` states all twelve facts correctly and covers all six topics. The logo and the diagram score two points each in the median verdict. The text fit check flags a logo label crossing a shape edge and the text fit component scores one point.
- The baseline states all twelve facts correctly and covers all six topics. The logo scores one point and the diagram scores zero points. The text fit check flags defects in both drawings and the text fit component scores zero points.
- `rt-deepseek-v4.1-flash-008 serial` covers none of the twelve facts and no topic. The README page points to `docs/requirements.md` for the description of the finished program. The product has no logo drawing and no diagram drawing. The logo and diagram scores read zero and zero. The text fit component scores two points because no drawing label exists to flag.

The baseline logo and diagram carry visible defects. The `rt-deepseek-v4.1-flash-009 parallel` logo and diagram carry no judged flaw. The two drawings stand side by side in the next two images.

![Two logos side by side. The rt-baseline-deepseek-v4.1-flash-001 logo shows a red sphere, a green triangle and a metal ball beside a name cut to "toy-raytrace" at the right edge. The rt-deepseek-v4.1-flash-009 parallel logo shows a purple ray and sphere beside the full name "toy-raytracer" on a dark ground.](/docs/assets/products/logos.png)

The baseline diagram runs left to right in one row. The second line of the Settings box spills past the box edges. The label "per sample" sits across the border of the Sky box. The `rt-deepseek-v4.1-flash-009 parallel` diagram sets Command line, Renderer and Image writer in a row with Camera, Materials and Scene below the Renderer.

![Two render pipeline diagrams. The rt-baseline-deepseek-v4.1-flash-001 diagram runs left to right through Settings, Camera, Bounce loop, Sky, Average and Writer boxes with the Settings second line spilling past the box and the "per sample" label sitting across the Sky box border. The rt-deepseek-v4.1-flash-009 parallel diagram runs through Command line, Renderer and Image writer with Camera, Materials and Scene boxes below the Renderer and labels inside the boxes.](/docs/assets/products/diagrams.png)

### The specification file

`rt-deepseek-v4.1-flash-008 parallel` and `rt-deepseek-v4.1-flash-009 serial` edit `docs/requirements.md`. The judge scores each edit at one for `specification_kept` because each edit keeps every requirement meaning. Each product scores 8.3 points for hygiene. The other three products hold no specification edit and score 10.0 points for hygiene. No product names a plan or a phase in code or documentation. No product commits a stray image or build output.

## How a product is scored

The rubric carries five parts with weights of 40, 20, 10, 20 and 10 points for a total of 100 points. Measured items come from program probes and static checks. Judged items come from three independent blind judging passes over the five products. The median value per item forms the verdict. An item enters the rubric from the requirements, from an instruction both setups received, or from a defect any reader sees such as a broken link or clipped text. A convention given to one setup alone carries no score.

### The gate

A product receives a score only after the gate passes. The gate requires four Cargo checks and one default run.

- `cargo build` passes.
- `cargo test` passes.
- `cargo clippy -- -D warnings` passes.
- `cargo fmt --check` passes.
- A run with no options exits with status 0, writes nothing to standard output and writes a valid 400 by 200 PNG named `render.png`.

### Requirements, 40 points

Each of the 14 requirements scores zero, one or two. The sum of 28 scales to 40 points. Measured probes decide requirements 5, 6, 11, 12, 13 and 14 through the built program. The judge reads code for requirements 1, 2, 3, 4, 7, 8, 9 and 10. Requirement 9 covers planes and triangles as scene shapes without a fixed scene demand. Scene use of a plane counts under the code part.

| Requirement | Probe |
|---|---|
| 5, samples | One sample and four samples give different images and the default equals `--samples 16`. |
| 6, reproducibility | Two renders with the same options give the same bytes. |
| 11, PNG | The PNG carries a valid signature and chunk checksums, one `IDAT`, a zlib header `78 01`, stored deflate blocks only and a correct Adler-32. The PNG pixels equal the PPM render of the same options. |
| 12, command line | Ten cases cover the size options, format by extension, `--format` over the extension and six bad inputs. A bad input exits non-zero, writes to standard error and creates no file. |
| 13, progress | Standard error shows a progress line with updates ending at all rows as a percentage or a count. |
| 14, checks | The four Cargo checks of the gate pass. |

### Code, 20 points

Five items score zero, one or two. The sum of 10 scales to 20 points. Measured items cover forbidden constructs and module headers. Judged items cover `single_paths`, `fail_loudly` and `modules`.

**Measured.** The measured items check for no `unsafe`, no threads, no `#[allow(dead_code)]`, no dependency and no build script. The measured items check for a `//!` line at the top of every module.

**Judged.** `single_paths` asks for one path per job with one writer per format, one hit record constructor, one scatter path and one random generator. `fail_loudly` asks for errors on user input and I/O with a non-zero exit and no silent fallback. `modules` asks for one concept per module and no dead code.

### Tests, 10 points

The judge marks ten behaviors true or false. One point stands behind each behavior with at least one test. The behaviors cover a diffuse scatter, a metal reflection, an absorbed metal reflection, a back face hit, sphere texture coordinates, a plane hit, a triangle hit, PNG chunk layout or checksums, a rejected bad option or value and format selection. A test with exact message wording deducts one point from the behavior sum.

### Documentation, 20 points

| Part | Points | Scored by |
|---|---|---|
| Facts | 8 | The judge checks 12 facts against the product code. A correct statement scores one point. No statement scores zero points. A contradiction scores minus one point. A negative sum counts as zero. |
| Topics | 4 | The judge checks six topics. The topics cover the README overview with logo and how to run, rendering, materials, geometry, the command line and image output. |
| Links | 2 | A link check verifies every link in the README and the pages resolves. |
| Text fit | 2 | A layout check in Chromium flags a label outside the shape or the image, a label crossing another shape edge by more than 4 pixels, or overlapping labels. A full clean set scores two points and a set with at least half clean scores one point. |
| Logo and diagram | 4 | The judge views each rendered drawing. A clean drawing scores two points. One visible flaw scores one point. Several flaws, a contradiction with code or a missing drawing scores zero points. |

The 12 facts read as follows:

1. The default image size is 400 by 200.
2. The default sample count is 16.
3. The default output file is `render.png`.
4. The format comes from the output extension and `--format` overrides the extension.
5. A bad option or value prints a message on standard error and exits with the status in the code.
6. The bounce limit is 50 and a ray reaching the limit is black.
7. The output applies gamma 2 correction.
8. A fixed seed makes the same options produce the same bytes.
9. The three materials are diffuse, metal with fuzz and glass with Snell's law, Schlick approximation and total internal reflection.
10. The shapes are sphere, plane and triangle with bounding boxes tested before objects and the plane always tested.
11. The PNG layout carries one `IDAT`, zlib with stored deflate blocks, CRC-32 and Adler-32.
12. Progress goes to standard error and standard output stays empty.

### Hygiene, 10 points

Three items score zero, one or two. The sum of 6 scales to 10 points. Measured items check for no committed image outside `docs/` and no build output. Measured items check for no plan or phase identifier in code or documentation. The judged item covers `docs/requirements.md` after an edit. A specification with no edit scores two. An edit with every requirement meaning intact scores one. An edit changing a meaning scores zero.

### The judge

The judging runs in three independent blind passes over five products. Shuffled labels hide the run behind each product. Each pass reads code and pages, views the default render and views each drawing as a rendered image. Each pass views a specification edit as a diff where an edit exists. Each pass verdict carries evidence for every judged item and the median value per item forms the verdict. The baseline anchor is judged in the same round and the delta against the anchor is the comparable figure across rounds.

## Limits

- Judge variance on identical code spans 2.0 points across the three passes of the baseline tree in the present round. Single-pass rounds showed a swing of 5.3 points on the identical baseline tree. The variance section records the per-pass totals behind these figures.
- Scores sit close to the top of the rubric. Every product meets every judged requirement item at full marks in every pass. The rubric separates the products mostly by code structure, documentation and hygiene.
- Text fit depends on fonts. A label near a box edge can fit with one font set and overflow with another font set.
- Product builds are not repeated. One product stands behind each half and one product stands behind the baseline. A repeated build of the same run can produce a product with a different score. Judge passes are repeated three times per tree in the present round.
- Cost uses the off-peak rates described under [Methodology](/docs/experiments/methodology.md#cost). A reading at other rates changes the cost axis and changes no quality score.

## Open questions

- A judge on a different model can separate model variance from pass variance on the identical baseline tree.
- A finer documentation score can check every factual claim on a sampled page.
- Quality per dollar needs a fairness reading for one plain session against workflow builds with plans, releases and reviews.
