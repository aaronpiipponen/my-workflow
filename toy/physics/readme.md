<h1 align="center">toy-physics</h1>

<p align="center">
  A static soft-body, cloth and rigid-body physics playground for my-workflow that runs from plain
  files at the repository root as a GitHub Pages site.
</p>

---

**Contents**

- [Why it exists](#why-it-exists)
- [What is in the repository](#what-is-in-the-repository)
- [The runs](#the-runs)
- [Run your own copy](#run-your-own-copy)

## Why it exists

`my-workflow` runs several plan orchestrators at once. Each one is an AI chat session that owns
one plan, and each plan works on its own git branch. A coordinator watches the plans. When two of
them are about to change the same code, it stops both and has them agree on one design first, so
their branches merge without surprises.

This repository is the larger second test project for that workflow. It is a static physics
playground described by the 71 requirements in `docs/requirements.md`. Five seed plans extend a
small starting program:

- particle core, cloth, soft bodies and ropes
- rigid bodies and collision
- interaction and presentation
- scenarios, persistence and replay
- performance, accessibility and polish

AI agents write every phase.

## What is in the repository

- `index.html` and `style.css` hold the page markup and the control styling.
- `js/` holds the simulation, drawing, interaction and scenario modules.
- `serve.py` serves the repository root on a loopback address.
- `check.mjs` runs the headless deterministic check.
- `docs/` holds `requirements.md` and the other pages that document the playground as the latest
  run wrote them.
- [README-RUN.md](README-RUN.md) is the program's own README from the latest run.

## The runs

Each run is recorded as a set of branches:

<!-- runs -->

`main` holds the latest run's code, this README and `README-RUN.md`, with no `transcripts/`
directory.

The runs table lists every recorded run of the project from the seed branches: standalone
baseline rows first, if any, then the toy run rows. Each group sorts by model and run number.

A toy run row links its baseline in the code column when the toy run has a baseline branch, and
links each recorded half. The README column points at the published half's README when that half is
recorded and at the run's bare `main` otherwise. A toy run with no recorded half links its bare
`main` branch in the code column.

### Branches

```text
main                          the latest run's code, this README and README-RUN.md, no transcripts/
px-baseline-<model>-<n>/main  a standalone baseline run
px-<model>-<n>/baseline/main  a baseline run under its run number
px-<model>-<n>/serial/*       a toy run's serial half, branch by branch
px-<model>-<n>/parallel/*     a toy run's parallel half, branch by branch
seed/*                        the starting state every run begins from
```

Each half holds its `main`, `plan-a` to `plan-e` and `workflow` branches. The `workflow` branch is
that half's workspace root: the plan folders, their scoping and the shared designs.

Where a recorded run carries transcripts, the top-level sessions' transcripts, the coordinator's
included, are on the half's `main` branch with the project, and each plan worktree's transcripts
are on that plan's branch. Some recorded runs carry none. A baseline holds its own `main` with its
project and transcripts and never becomes the seed's `main`. The `seed/*` branches hold the same
branches for the start: the project before any plan ran, and the workspace with the five plans
scoped and each plan's first phase detailed and audited.

### How a run works

1. The run creates two workspaces, one for each half. Each half is a fresh workspace cloned from
   `seed/workflow`, and a bare repository built from `seed/main`, `seed/plan-a`, `seed/plan-b`,
   `seed/plan-c`, `seed/plan-d` and `seed/plan-e`, each with its own worktree.
2. The run command starts both halves in two threads so their sessions start in the same minute.
   The serial half starts one plan orchestrator at a time with no coordinator. The parallel half
   starts five plan orchestrators with `/plan`, each in its plan's worktree in autonomous mode, and
   links each to the coordinator. When two plans may touch the same code, the coordinator starts a
   conflict investigator and holds both plans before the overlapping phase.
3. Each held pair agrees on one shared design. Each plan writes its own resolution phase from it,
   and both plans continue. A plan takes a lock when its work needs a shared resource.
4. A half starts each plan's release in turn, in plan order in the serial half and reverse plan
   order in the parallel half. A release merges its branch into the half's `main`, settles
   conflicts with the shared designs and runs the checks. Each release archives its own plan.
5. The run command starts a hotfix release in each half's `main`, which writes the program's
   documentation and its README, and ends with the line `HOTFIX COMPLETE`.
6. The run's branches are recorded as `px-<model>-<n>/serial/*` and `px-<model>-<n>/parallel/*`,
   and `main` is rebuilt from the parallel half with this README, the program README renamed to
   `README-RUN.md` and no `transcripts/` directory. A stalled run leaves `main` as it was.

## Run your own copy

From the repository root, start the local server and open the printed address in a browser:

```bash
python3 serve.py
```

The command prints `http://127.0.0.1:8911/`. Run the headless deterministic check from the same
folder:

```bash
node check.mjs
```

The command prints `ok` and exits 0 when every check passes. The playground's own documentation is
in [README-RUN.md](README-RUN.md).
