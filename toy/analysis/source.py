"""Load archived toy run sessions into stable records with the completion boundary applied.

The loader reads run data, a sessions index and session exports under the raw archive. It opens
nothing outside that archive and the methodology record beside this module.
"""

import json
from pathlib import Path

from record import pair_name, session_end, session_role

RAW = Path(__file__).resolve().parent.parent / "raw"
RUNS = {pair_name(7): "run-data", pair_name(8): "exports", pair_name(9): "exports"}
METHODOLOGY = json.loads((Path(__file__).resolve().parent / "methodology.json").read_text(encoding="utf-8"))


def read_json(path):
    """Return the JSON value a file holds."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_run_data(run_id):
    """Return the parsed run data of both halves of a run, without reading any export."""
    if run_id not in RUNS:
        raise SystemExit(f"unknown run {run_id}: the archive holds {', '.join(sorted(RUNS))}")
    return {half: read_json(RAW / run_id / half / "run-data.json") for half in ("serial", "parallel")}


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
        "tokens": {
            "uncached_read": tokens["input"],
            "cached_read": tokens["cache"]["read"],
            "uncached_write": tokens["output"] + tokens.get("reasoning", 0),
            "cached_write": tokens["cache"]["write"],
        },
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


def load_run(run_id):
    """Load one archived run as unified session records with the boundary applied per half.

    The returned halves carry the run data, the start, the boundary, the kept records in creation
    order and the dropped counts. A count mismatch stops the load with the counts named.
    """
    if run_id not in RUNS:
        raise SystemExit(f"unknown run {run_id}: the archive holds {', '.join(sorted(RUNS))}")
    coverage = RUNS[run_id]
    run_data = load_run_data(run_id)
    index = []
    if coverage == "exports":
        index = read_json(RAW / "sessions-index.json")
    halves = {}
    for half in ("serial", "parallel"):
        data = run_data[half]
        ids = [entry["id"] for entry in data["sessions"]]
        if len(ids) != len(set(ids)):
            raise SystemExit(f"{run_id} {half}: run-data session ids are not unique")
        records = []
        if coverage == "exports":
            entries = [
                entry for entry in index
                if entry.get("half") == half and entry.get("run", pair_name(8)) == run_id
            ]
            if len(entries) != len(data["sessions"]):
                raise SystemExit(
                    f"{run_id} {half}: run-data holds {len(data['sessions'])} sessions "
                    f"and the sessions index holds {len(entries)} entries"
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
    return {"run": run_id, "coverage": coverage, "halves": halves}
