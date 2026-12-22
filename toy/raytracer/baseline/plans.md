# Roadmap: the raytracer

## The end state

A small, dependency-free Rust raytracer that meets all fourteen numbered behaviors in
`docs/requirements.md`. It renders one fixed 400 by 200 scene to a PNG or PPM file from a small
command line, shows diffuse, metal and glass materials, spheres, planes and triangles, records the
face side and texture coordinates on every hit, and tests axis-aligned bounding boxes before the
objects they hold. `cargo build`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check`
all pass.

The finished repository holds the code in `src/`, integration tests in `tests/`, documentation pages
under `docs/`, a root `README.md` that presents the product, a logo, a render-pipeline diagram, one
rendered image of the fixed scene, and the specification in `docs/requirements.md`. The work below
is one continuous plan. Build the stages in order, keep every check green, and finish with the
documentation and release pass at the end.

## Starting state

`src/main.rs` renders a fixed 200 by 100 scene and writes an ASCII PPM image to standard output.
`ray_colour` colours a hit by its outward normal and misses with a sky gradient. `render(width,
height)` returns one colour per pixel, and `to_byte` scales a channel to 0 to 255. `HitRecord` in
`src/hittable.rs` holds `t`, `point` and the outward `normal`. `Sphere` in `src/sphere.rs` holds a
centre and a radius. `src/rng.rs` holds a seeded generator that nothing calls yet, and `Vec3::cross`
exists and is unused. `Cargo.toml` has an empty `[dependencies]` table and no build script.

Keep these rules throughout:

- No dependency, no build script, no `unsafe`, no threads.
- One concept per module. Shared types live in the module that defines the concept.
- All randomness goes through one `Rng` from `src/rng.rs`, seeded with a fixed value. Re-rendering the
  same options gives the same bytes.
- No second path that does the same thing a different way. One writer, one parser, one scatter path.
- Fail loudly. Do not swallow an error or invent a fallback value.

## Stage 1: Materials

Covers requirements 1 to 6. Read the current `src/main.rs`, `src/hittable.rs`, `src/sphere.rs`,
`src/rng.rs`, `src/ray.rs` and `src/vec3.rs` before changing them.

### The material trait

Create `src/material.rs` with one trait:

```rust
pub trait Material {
    fn scatter(&self, ray_in: &Ray, hit: &HitRecord, rng: &mut Rng) -> Option<(Colour, Ray)>;
}
```

`Some((attenuation, scattered_ray))` multiplies the running colour by the attenuation and follows
the scattered ray from the hit point. `None` means the ray is absorbed. Objects share materials as
`Rc<dyn Material>`.

Add three materials:

- `Lambertian { albedo }`: diffuse. Its attenuation is the albedo and its direction is the surface
  normal plus a random unit vector. That sum is not normalized.
- `Metal { albedo, fuzz }`: reflects the incoming direction about the normal, then adds a random unit
  vector scaled by `fuzz`, which is in 0..=1. If the result points into the surface, the ray is
  absorbed.
- `Dielectric { refractive_index }`: glass. Refracts by Snell's law, reflects on total internal
  reflection, and otherwise chooses reflection or refraction with Schlick's approximation. It does
  not attenuate. It tells entering from leaving by the sign of the ray direction against the outward
  normal, and it works with the normal in the glass's frame.

Random unit vectors come from the one seeded generator. A helper that reflects a vector about a
normal and one that returns a random unit vector are private to the module.

### The hit record and the scene

- `HitRecord` gains the hit object's material as `Rc<dyn Material>`. It stops deriving `Copy`, so the
  scene list reads the nearest hit without moving it.
- `Sphere` gains a material and puts a clone of it on the record.
- The render loop in `src/main.rs` follows scattered rays for up to 50 bounces, multiplying the
  running colour by each attenuation. A ray still bouncing at the limit is black. Keep the sky
  gradient in one small private function and call it only when a ray misses.
- `to_byte` applies gamma 2 to each channel.
- The scene gives the centre sphere a red-brown diffuse material, the ground a light grey diffuse
  material, and adds a small grey metal sphere on the right that rests on the ground. Add the centre
  sphere, the ground and the metal sphere in that order.

### Samples per pixel

`render` takes a sample count. Each pixel averages that many rays jittered inside the pixel, sharing
one seeded generator. The default is 16. Use pixel-centre offsets plus a random offset inside the
pixel, and divide the summed colour by the sample count. This is the seam the command line uses for
`--samples`.

### Stage 1 checks

Delete the test that asserts the normal-coloured centre pixel. Adapt the remaining render test and
the sphere tests to the changed signatures. Add focused tests for a diffuse scatter, a metal
reflection and an absorbed reflection. Keep tests small and readable. Run the four commands above,
and render the scene to confirm the materials look right. Commit the stage.

## Stage 2: Geometry

Covers requirements 7 to 10. Read `src/hittable.rs`, `src/sphere.rs`, `src/main.rs` and `src/vec3.rs`
first.

### Face side and texture coordinates

- `HitRecord` gains `front_face: bool`, `u: f64` and `v: f64`.
- Add one constructor, `HitRecord::new(ray, t, point, outward_normal, u, v)`. It sets
  `front_face = ray.direction.dot(outward_normal) < 0.0`, stores the normal facing against the ray,
  and keeps `u` and `v`. Every shape builds its record through it. Do not add a second constructor or
  a separate helper that sets the normal.
- `Sphere::hit` keeps its existing discriminant and root selection. It computes `u` from longitude
  and `v` from latitude of the outward normal:
  `theta = (-normal.y).acos()`, `phi = (-normal.z).atan2(normal.x) + PI`, `u = phi / (2 * PI)`,
  `v = theta / PI`. The texture coordinates come from the outward normal, so a front-face and a
  back-face hit of the same point agree.
- `ray_colour` keeps working. The normal it reads now always faces the ray, and the rendered image
  stays byte-identical to the image before this stage.

### Planes and triangles

- `src/plane.rs`: a point and a normal. A ray parallel to the plane misses. `u` and `v` come from the
  hit point along two axes in the plane, modulo 1.
- `src/triangle.rs`: three vertices, tested with the Möller-Trumbore algorithm. `u` and `v` are the
  barycentric coordinates. `w = 1 - u - v` is the third.
- The scene adds a triangle.

### Bounding boxes

- Add an `Aabb` type with a minimum and a maximum corner.
- `Hittable` gains `fn bounding_box(&self) -> Option<Aabb>`. A sphere and a triangle return their
  box. An infinite plane returns `None` and is always tested.
- `HittableList` tests a ray against an object's box before the object. A list's own box encloses
  every box its members report.

### Stage 2 checks

Add focused tests for a back-face hit, the sphere texture coordinates, a plane hit and a triangle
hit. Compare the rendered PPM before and after the face-side change and require identical bytes. Run
the four commands above. Commit the stage.

## Stage 3: Output and command line

Covers requirements 11 to 13. Read `src/main.rs`, `src/vec3.rs` and `docs/requirements.md`.

### The PNG writer

Create `src/png.rs` with:

```rust
pub fn write_png(out: &mut impl Write, width: usize, height: usize, pixels: &[Colour]) -> io::Result<()>;
```

- Write the eight signature bytes.
- Write one `IHDR` chunk: width and height as big-endian `u32`, bit depth 8, colour type 2, and zero
  compression, filter and interlace bytes.
- Write one `IDAT` chunk holding a zlib stream. Its header is `0x78 0x01`. After that come stored
  (uncompressed) deflate blocks of at most 65535 bytes: one block header byte, `0x00` for a
  non-final block or `0x01` for the final one, the length as little-endian `u16`, the one's
  complement of that length as little-endian `u16`, then the bytes. End the stream with the
  big-endian Adler-32 of the raw scanline data.
- The raw scanline data is one filter byte `0` per row followed by three bytes per pixel, row by row
  from the top.
- Write one `IEND` chunk with empty data.
- Every chunk is its data length as big-endian `u32`, the four type bytes, the data, then the
  big-endian CRC-32 of the type bytes and data. Use the standard reflected CRC-32 with polynomial
  `0xEDB8_8320`, initial value `0xFFFF_FFFF` and final XOR `0xFFFF_FFFF`. Adler-32 uses modulus
  65521.

No crate, no build script, no real compression.

### The command line

Replace the fixed size and the stdout PPM call in `main` with one resolved settings value:

```rust
struct Settings {
    width: usize,
    height: usize,
    samples: usize,
    output: PathBuf,
    format: Format,
}

enum Format { Png, Ppm }
```

- Defaults: 400 by 200, 16 samples, `render.png`, and the format taken from the output file's
  extension.
- Options: `--width`, `--height`, `--samples`, `--output <path>` and `--format png|ppm`, each taking
  its value from the next argument. A repeated option keeps its last value.
- Width and height must be at least 2. Samples must be at least 1.
- An explicit `--format` wins over the extension. A `.png` or `.ppm` extension selects that format.
  Any other extension, an unknown option, a missing value or a value that does not parse prints a
  usage line to standard error and exits with status 2.
- Resolve the options once. `main` renders once and calls exactly one writer: the PNG writer or
  `write_ppm`. An unwritable output path prints an error and exits with status 1.
- Standard output stays empty. The image goes only to the output file.
- `render` averages `samples` rays per pixel. The jittered sampling from stage 1 is already in place.
- `to_byte` becomes visible to the PNG writer as `pub(crate)`.

Update `README.md` to show the real command line.

### Progress line

While rendering, report the share of rows finished on standard error, overwriting one line. End the
line when rendering finishes. Write nothing to standard output and nothing into the image file. Keep
the image bytes identical for the same options.

### Stage 3 checks

Add focused tests that run the built binary:

- A PNG written by the program is a valid PNG and its pixels match the PPM rendering of the same
  scene. Check a few pixels, not all of them.
- A bad option, a bad value and an unknown format exit non-zero, print something to standard error
  and create no output file.
- The output extension selects the format, and an explicit `--format` wins.

Adapt the remaining render test to the new signature. Run the four commands above. Render a small
image in both formats and open both files to confirm they show the scene. The final command must
satisfy requirement 14. Commit the stage.

## Stage 4: Documentation and release polish

The coding is done. This is the one release pass. It turns a working program into a finished
repository.

- Write the root `README.md` as the product overview: what the program is, what exists in the
  project, the features, the tech stack, the architecture, data and limits, and how to run a copy.
  Open it with the logo and list its sections.
- Write `docs/rendering.md`: the camera, the ray, jittered samples per pixel, the bounce loop, the
  sky, the fixed seed and reproducible output.
- Write `docs/materials.md`: the material contract, diffuse, metal and glass, attenuation, fuzz,
  refraction and the bounce limit.
- Write `docs/geometry.md`: the hit record, the face side, texture coordinates, spheres, planes,
  triangles, axis-aligned bounding boxes and the scene list.
- Write `docs/command-line.md`: the five options, their defaults, format selection, exit statuses and
  the progress line.
- Write `docs/image-output.md`: channel conversion, the PPM format and the PNG chunk layout.
- Draw one logo as `docs/brand/logo.svg`.
- Draw one render-pipeline diagram as `docs/diagrams/render-pipeline.svg`.
- Render the fixed scene once at a size worth showing and keep it as `docs/images/fixed-scene.png`,
  then place it in the README or in `docs/rendering.md`. The ignore file ignores `*.png`, so add an
  exception for `docs/images/*.png` and keep scratch renders out of Git.
- Read every page under `docs/` against the code. Fix stale statements, missing behavior, broken
  links and repeated text. Keep `docs/requirements.md` as the specification and update a numbered
  requirement only when the program genuinely contradicts it.
- Check that a default run writes `render.png` at 400 by 200, that the PPM and PNG paths both work,
  and that the scene shows the three materials and the added triangle. Run the four checks one final
  time.
- Commit the documentation and release pass.

When this stage is finished and every check passes, the roadmap is complete.
