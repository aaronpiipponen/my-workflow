# Project conventions

This file holds the conventions for working in this repository. The program is a raytracer written
in Rust with no dependencies. `docs/requirements.md` is the specification, and `plans.md` lists the
work to build.

You may use subagents of your own model.

## Layout

- `src/` holds the binary and one module per ray-tracing concept. `src/main.rs` owns the scene, the
  render loop and the command line.
- `tests/` holds integration tests that run the built binary.
- `docs/` holds the project documentation. `docs/requirements.md` is the specification. The other
  pages describe the program and link to one another.
- `README.md` is the product overview and the first page a reader sees.
- `Cargo.toml` declares no dependencies and has no build script.

## Build and checks

```sh
cargo build
cargo test
cargo clippy -- -D warnings
cargo fmt --check
```

Run all four after every stage. A failing check is fixed, never ignored. A render check writes an
image to a scratch path outside the repository and looks at it.

## Rust style

- One concept per module. Put shared types in the module that defines the concept.
- Every module starts with a `//!` line naming what it owns.
- Every public type, function and constant has a `///` doc comment. State what the caller needs to
  know: units, ranges, preconditions and errors. Do not restate the signature.
- Comments explain why the code is written the way it is. They never describe how the code came to
  be, name a task, or repeat what the line already says.
- No `unsafe`, no threads, no dependency and no build script.
- All randomness comes from the seeded generator in `src/rng.rs`. The same options must produce the
  same bytes.
- Fail loudly. A bad option, a bad value or an unwritable path prints an error and exits non-zero. Do
  not add a fallback that hides a failure.
- No dead code, commented-out code, `allow(dead_code)` used to silence unused items, or placeholder
  branches.
- Keep each change inside the files its stage names. Do not refactor unrelated code.

## Tests

- Unit tests live in a `#[cfg(test)]` module beside the code they test. Integration tests live in
  `tests/`.
- A test name is a present-tense phrase naming the behavior, such as
  `a_ray_from_inside_the_sphere_hits_the_back_face`.
- Tests are small and readable. They use the real local boundary where one exists and no network.
- Do not test private helpers' exact wording or error messages. Test the public behavior.

## Documentation

- Write plain, factual English in short sentences. State what the code does now and check every
  claim against the source.
- Docs pages use a title, a one-sentence opening line, and H2 sections for the main subjects. Link
  pages with root-relative paths such as `/docs/geometry.md`.
- A page names the code it describes with inline code. It contains no invented behavior.
- Update the page a change makes wrong in the same change. Update `README.md` whenever the command
  line, the output or the features it lists change.
- Diagrams are hand-written SVG files under `docs/diagrams/`. Images are generated from the program,
  not downloaded.
- The README carries the project logo from `docs/brand/`.

## Git

- Commit as you go, on the current branch. Commit a stage when its checks pass, and finish with one
  final documentation commit.
- Never commit an image, render or scratch file that the project does not use, or generated build
  output.

## Finishing

When the whole roadmap is built and documented and every check passes, end your final message with
this line on its own:

ALL PLANS COMPLETE
