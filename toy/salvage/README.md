# Toy run salvage

Scripts that rebuild a toy run's state from the OpenCode session database, the seed repositories and the OpenCode snapshot indexes. They are written for run 008 and name its paths, session ids and snapshot hashes. A general tool that takes a run number is not built.

## Archive

The recovered data is under `toy/raw/`, which Git ignores:

- `toy/raw/sessions/` - one OpenCode export per session, grouped by half and worktree.
- `toy/raw/sessions-index.json` - one entry per session with its directory, parent, title, agent, model, created, updated and idle times, outcome, tokens, computed cost and export path.
- `toy/raw/run008/serial/` and `toy/raw/run008/parallel/` - the canonical `run-summary.md` and `run-data.json`, built from the exports with `toy/record.py`.
- `toy/raw/run008/reconstructed/` - the reconstructed worktrees. The nine worktrees with a snapshot are byte-exact by git blob hash. The serial half root has no snapshot and is reconstructed from its tool calls.
- `toy/raw/run008/exact-report.json`, `hash-recovery.json`, `snapshots.json`, `reconstruction.json` and `seed-record.json` - the recovery and verification reports.
- `toy/raw/run007/serial/` and `toy/raw/run007/parallel/` - run 7's summaries and run data from its seed branches.
- `toy/raw/run008/RECOVERY.md` - the recovery record.

The seed branches `run008/<half>/main`, `plan-a`, `plan-b`, `plan-c` and `workflow` hold the recovered final trees and the top-level session transcripts. The seed's `main` is rebuilt from `run008/parallel/main` with the public README and runs table. Run 008 is the baseline for the cost comparison. Run 7 is a stalled partial record.

## Scripts

| Script | What it does |
|---|---|
| `recover_run008.py` | Reads `~/.local/share/opencode/opencode.db` read-only, exports each run 008 session through `opencode session export`, and writes `sessions/` and `sessions-index.json` with times, tokens and computed cost. |
| `reconstruct_exact.py` | Replays every completed `write`, `edit`, `read` and simple shell move, copy and delete per half from the seed bases `5906a36` and `e180476`, writes `run008/reconstructed/`, and checks every file against the snapshot indexes. |
| `recover_by_hash.py` | Builds a content store from the snapshot objects, the seed branches, the setup templates and every write and full read, then writes the exact bytes for every snapshot-indexed path by git blob hash. It handles the TOOLS symlink and archive-path alternates. |
| `finish_serial_root.py` | Applies the serial half root's plan archive moves, copies untouched setup slots from the parallel root, fixes the TOOLS symlink and adds the canonical run summary and run data. |
| `build_seed_record.py` | Creates the seed branches `run008/<half>/main`, `plan-a`, `plan-b`, `plan-c` and `workflow` with transcripts and rebuilds the seed's published `main`. It needs `toy/toy.json`, copied from the main checkout. |
| `reconstruct_run008.py` | The first tool-call replay, kept for reference. `reconstruct_exact.py` supersedes it. |
| `recover_snapshots.py` | Writes the snapshot file lists into the archive. The snapshot repositories alternate to the deleted project repositories for file blobs, so this script recovers paths only. `recover_by_hash.py` supplies the contents. |

Run order: `recover_run008.py`, `reconstruct_exact.py`, `recover_by_hash.py`, `finish_serial_root.py`, `build_seed_record.py`.

The scripts do not invoke `toy/run.py`.
