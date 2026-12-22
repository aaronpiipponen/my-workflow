<h1 align="center">toy-raytracer</h1>

<p align="center">
  A small Rust raytracer that three AI plan orchestrators built in parallel, as the test project of
  my-workflow.
</p>

---

**Contents**

- [Why it exists](#why-it-exists)
- [What is in the repository](#what-is-in-the-repository)
- [The runs](#the-runs)
- [Run your own copy](#run-your-own-copy)

## Why it exists

`my-workflow` can run several plan orchestrators at once. Each one is an AI chat session that owns
one plan, and each plan works on its own git branch. A coordinator watches the plans. When two of
them are about to change the same code, it stops both and has them agree on one design first, so
their branches merge without surprises.

To test that, the workflow needs a real project that a run can finish in a few hours and in which
three plans edit the same files. This repository is that project. It is a raytracer described by
the fourteen requirements in `docs/requirements.md`. Three plans extend a small starting program:
one adds materials, one adds geometry and one adds the output. AI agents write every phase.

## What is in the repository

- `src/` holds the raytracer: the camera and ray, the hit record, spheres, planes and triangles,
  three materials, a seeded random generator, a hand-written PNG writer, a PPM writer and the
  command line.
- `docs/` holds `requirements.md`, which states what the program does, and the other pages that
  document it as the latest run wrote them.
- `README-RUN.md` is the program's own README, with its logo, as the latest run left it.
- The runs and the starting state they begin from are branches, listed below.

## The runs

Each run is recorded as a set of branches:

<!-- runs -->

`main` holds the latest run's code, this README and `README-RUN.md`, with no `transcripts/`
directory. A standalone baseline is recorded as `rt-baseline-<model>-<n>/main`, and a toy run's
baseline branch is `rt-<model>-<n>/baseline/main`.

The runs table lists every recorded run of the project: standalone baseline rows first, if any,
then the toy run rows. Each group sorts by model and run number.

A toy run row links its baseline in the code column when the toy run has a baseline branch, and
links each recorded half. The README column points at the published half's README when that half is
recorded and at the run's bare `main` otherwise. A toy run with no recorded half links its bare
`main` branch in the code column.

A baseline is one plain session with no workflow plugin that works through one plan prepared
for the whole job. A two-half toy run starts a serial and a parallel half together from the same
seed. The serial half runs the plans one at a time and the parallel half runs them together under
the coordinator.

### Branches

```text
main                          the latest run's code, this README and README-RUN.md, no transcripts/
rt-baseline-<model>-<n>/main  a standalone baseline run
rt-<model>-<n>/baseline/main  a baseline run under its run number
rt-<model>-<n>/serial/*       a toy run's serial half, branch by branch
rt-<model>-<n>/parallel/*     a toy run's parallel half, branch by branch
seed/*                        the starting state every run begins from
```

Each half holds its `main`, `plan-a`, `plan-b`, `plan-c` and `workflow` branches. The `workflow`
branch is that half's workspace root: the plan folders, their scoping and the shared designs.

Where a recorded run carries transcripts, the top-level sessions' transcripts, the coordinator's
included, are on the half's `main` branch with the project, and each plan worktree's transcripts
are on that plan's branch. Some recorded runs carry none. A baseline holds its own `main` with its
project and transcripts and never becomes the seed's `main`. The `seed/*` branches hold the same
branches for the start: the project before any plan ran, and the workspace with the three plans
scoped and each plan's first phase detailed and audited.

### How a run works

1. The run creates two workspaces, one for each half. Each half is a fresh workspace cloned from
   `seed/workflow`, and a bare repository built from `seed/main`, `seed/plan-a`, `seed/plan-b` and
   `seed/plan-c`, each with its own worktree.
2. The run command starts both halves in two threads so their sessions start in the same minute.
   The serial half starts one plan orchestrator at a time with no coordinator. The parallel half
   starts three plan orchestrators with `/plan`, each in its plan's worktree in autonomous mode, and
   links each to the coordinator. When two plans may touch the same code, the coordinator starts a
   conflict investigator and holds both plans before the overlapping phase.
3. Each held pair agrees on one shared design. Each plan writes its own resolution phase from it,
   and both plans continue. A plan takes a lock when its work needs a shared resource.
4. A half starts each plan's release in turn, in the order plan-c, plan-b, plan-a in the parallel
   half and plan-a, plan-b, plan-c in the serial half. A release merges its branch into the half's
   `main`, settles conflicts with the shared designs and runs the checks. Each release archives its
   own plan.
5. The run command starts a hotfix release in each half's `main`, which writes the program's
   documentation and its README with a logo, and ends with the line `HOTFIX COMPLETE`.
6. The run's branches are recorded as `rt-<model>-<n>/serial/*` and `rt-<model>-<n>/parallel/*`, and `main` is
   rebuilt from the parallel half with this README, the program README renamed to
   `README-RUN.md` and no `transcripts/` directory. A stalled run leaves `main` as it was.

`my-workflow` drives both halves. It types everything a person would, answers a session from
the state on disk once every session below it has stopped, and stops both halves when a
session reaches its reply limit. The harness that runs the toy runs and the reports on them are
in `my-workflow`, and the requirements are in `docs/requirements.md`.

## Run your own copy

From the repository root:

```bash
cargo run --release
```

The default run writes `render.png` beside the program. The command-line options and their defaults
are in [README-RUN.md](README-RUN.md).
