"""Load archived toy run sessions into stable records with the completion boundary applied.

The loader reads run data, a sessions index and session exports under the raw archive. It opens
nothing outside that archive and the methodology record beside this module.
"""

import sys
from pathlib import Path

# Every analysis module imports this module first. The two entries put the analysis
# directory and its parent toy directory on the import path for the sibling and toy
# modules the analysis layer imports by bare name.
for _directory in (Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))
del _directory

from record import parse_run_name, session_end, session_role
from settings import read_json, token_categories

RAW = Path(__file__).resolve().parent.parent / "raw"
METHODOLOGY = read_json(Path(__file__).resolve().parent / "methodology.json")


# Halves in archive order, with a baseline after the pair halves.
HALF_ORDER = ("serial", "parallel", "baseline")


def present_halves(path):
    """Return the halves a run folder holds, in archive order.

    A half is present when its subfolder holds a `run-data.json` file.
    """
    return [half for half in HALF_ORDER if (path / half / "run-data.json").is_file()]


def archived_runs(raw=None, registry=None):
    """Return the archived runs under one raw archive root, by coverage.

    A pair run folder holds both pair halves' `run-data.json` files. A baseline run folder holds
    its `baseline/run-data.json` file. A run with entries in the sessions index has exports
    coverage, and a run without index entries has run-data coverage. `registry` maps each toy id
    to its resolved project entry. A run folder holding an `invalidated.json` marker returns no
    entry, so build, validate, `load_run` and `load_run_data` all exclude it through this seam.
    """
    if registry is None:
        raise SystemExit("archived_runs needs the project registry")
    root = RAW if raw is None else raw
    if not root.is_dir():
        return {}
    indexed = set()
    index_path = root / "sessions-index.json"
    if index_path.is_file():
        for entry in read_json(index_path):
            if isinstance(entry, dict) and entry.get("run"):
                indexed.add(entry["run"])
    runs = {}
    for path in sorted(root.iterdir()):
        parsed = parse_run_name(path.name, registry) if path.is_dir() else None
        if parsed is None:
            continue
        if (path / "invalidated.json").is_file():
            continue
        halves = present_halves(path)
        if parsed[0] == "pair" and not all(half in halves for half in ("serial", "parallel")):
            continue
        if parsed[0] == "baseline" and "baseline" not in halves:
            continue
        runs[path.name] = "exports" if path.name in indexed else "run-data"
    return runs


def load_run_data(run_id, registry):
    """Return the parsed run data of every present half of a run, without reading any export."""
    runs = archived_runs(registry=registry)
    if run_id not in runs:
        raise SystemExit(f"unknown run {run_id}: the archive holds {', '.join(sorted(runs))}")
    return {
        half: read_json(RAW / run_id / half / "run-data.json")
        for half in present_halves(RAW / run_id)
    }


def apply_boundary(sessions, boundary):
    """Return the records at or before a boundary and the counts of the records dropped for time.

    A record with messages and a creation time after the boundary drops in full. A kept record
    loses each message with a creation time after the boundary. A record without messages passes
    through with both counts at zero for that record. The input records gain no change.
    """
    kept = []
    dropped_sessions = 0
    dropped_messages = 0
    for session in sessions:
        messages = session.get("messages")
        if messages is None:
            kept.append(session)
            continue
        if session["created"] > boundary:
            dropped_sessions += 1
            continue
        remaining = []
        for message in messages:
            created = (message.get("time") or {}).get("created")
            if created is not None and created > boundary:
                dropped_messages += 1
            else:
                remaining.append(message)
        record = dict(session)
        record["messages"] = remaining
        kept.append(record)
    return kept, {"sessions": dropped_sessions, "messages": dropped_messages}


def _export_record(export):
    """Build one unified record from one session export."""
    info = export["info"]
    tokens = info["tokens"]
    return {
        "id": info["id"],
        "parent": info.get("parentID"),
        "role": session_role(info),
        "created": info["time"]["created"],
        "ended": session_end(info),
        "tokens": token_categories(tokens),
        "cost": None,
        "model": info.get("model"),
        "info": info,
        "messages": export["messages"],
    }


def _run_data_record(entry):
    """Wrap one run-data session entry as a unified record."""
    return {
        "id": entry["id"],
        "parent": entry.get("parent"),
        "role": entry.get("role"),
        "created": entry["created"],
        "ended": entry["ended"],
        "tokens": dict(entry["tokens"]),
        "cost": entry["cost"],
        "model": None,
        "info": None,
        "messages": None,
    }


def load_run(run_id, registry):
    """Load one archived run as unified session records with the boundary applied per half.

    The returned halves carry the run data, the start, the boundary, the kept records in creation
    order and the dropped counts, beside the run toy and model leaf. A count mismatch stops the
    load with the counts named, and a session id mismatch between run data and the sessions index
    stops the load with the ids named.
    """
    runs = archived_runs(registry=registry)
    if run_id not in runs:
        raise SystemExit(f"unknown run {run_id}: the archive holds {', '.join(sorted(runs))}")
    coverage = runs[run_id]
    parsed = parse_run_name(run_id, registry)
    run_data = load_run_data(run_id, registry)
    index = []
    if coverage == "exports":
        index = read_json(RAW / "sessions-index.json")
    halves = {}
    for half in run_data:
        data = run_data[half]
        ids = [entry["id"] for entry in data["sessions"]]
        if len(ids) != len(set(ids)):
            raise SystemExit(f"{run_id} {half}: run-data session ids are not unique")
        records = []
        if coverage == "exports":
            entries = [
                entry for entry in index
                if entry.get("half") == half and entry.get("run") == run_id
            ]
            if len(entries) != len(data["sessions"]):
                raise SystemExit(
                    f"{run_id} {half}: run-data holds {len(data['sessions'])} sessions "
                    f"and the sessions index holds {len(entries)} entries"
                )
            index_ids = {entry.get("id") for entry in entries}
            if index_ids != set(ids):
                differing = ", ".join(sorted(str(session_id) for session_id in set(ids) ^ index_ids))
                raise SystemExit(
                    f"{run_id} {half}: run-data and the sessions index hold different session ids: {differing}"
                )
            for entry in entries:
                path = RAW / entry["export"]
                if not path.is_file():
                    raise SystemExit(f"{run_id} {half}: session {entry['id']} has no export file at {path}")
                records.append(_export_record(read_json(path)))
            if len(records) != len(entries):
                raise SystemExit(f"{run_id} {half}: {len(entries)} index entries produced {len(records)} exports")
        else:
            records = [_run_data_record(entry) for entry in data["sessions"]]
        records.sort(key=lambda record: (record["created"], record["id"]))
        kept, dropped = apply_boundary(records, data["ended"])
        halves[half] = {
            "run_data": data,
            "started": data["started"],
            "boundary": data["ended"],
            "sessions": kept,
            "dropped": dropped,
        }
    return {
        "run": run_id,
        "coverage": coverage,
        "halves": halves,
        "toy": parsed[3] if parsed else None,
        "model": parsed[1] if parsed else None,
    }
