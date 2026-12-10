"""Write and validate the canonical analysis dataset of each archived run.

The build command writes one dataset per run and a run index under the raw archive. The validate
command recomputes the named checks over the written datasets and the archived run data.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze
import normalize
import score
import source

CATEGORIES = ("uncached_read", "cached_read", "uncached_write", "cached_write")
OUTPUT = source.RAW / "analysis"


def read_json(path):
    """Return the JSON value a file holds."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    """Write a JSON value with sorted keys, two-space indent and a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def quality_for(run_id, rows):
    """Return the quality section of one run from score rows, or record the stated absence.

    Score rows are branch, outcome and parts triples. A row with no parts records its outcome
    beside a null parts value.
    """
    if rows is None:
        return {"available": False, "reason": "no scores files supplied"}
    branches = {}
    for branch, outcome, parts in rows:
        if not branch.startswith(f"{run_id}/"):
            continue
        if parts is None:
            branches[branch] = {"branch": branch, "outcome": outcome, "parts": None}
        else:
            branches[branch] = parts
    if not branches:
        raise SystemExit(f"no supplied scores branch belongs to {run_id}")
    return {"available": True, "branches": branches}


def build_dataset(run_id, rows):
    """Return the canonical dataset of one run, with quality attached from score rows."""
    loaded = source.load_run(run_id)
    analyzed = analyze.analyze_run(loaded)
    speed = analyzed["reference_speed_tok_per_min"]
    halves = {}
    loaded_count = 0
    dropped_sessions = 0
    dropped_messages = 0
    for half_name in ("serial", "parallel"):
        half = loaded["halves"][half_name]
        by_id = {session["id"]: session for session in half["sessions"]}
        records = []
        for session in half["sessions"]:
            measure = normalize.session_measures(session, by_id)
            records.append({
                "id": session["id"],
                "parent": session.get("parent"),
                "role": session.get("role"),
                "owner": normalize.owner_id(session, by_id),
                "created": session["created"],
                "ended": session["ended"],
                "wall_ms": measure["wall_ms"],
                "model_ms": measure["model_ms"],
                "tool_ms": measure["tool_ms"],
                "child_wait_ms": measure["child_wait_ms"],
                "other_ms": measure["other_ms"],
                "normalized_ms": analyze.normalized_ms(session, speed),
                "tokens": measure["tokens"],
                "cost": measure["cost"],
            })
        halves[half_name] = {"measures": analyzed["halves"][half_name]["measures"], "sessions": records}
        loaded_count += len(records)
        dropped_sessions += half["dropped"]["sessions"]
        dropped_messages += half["dropped"]["messages"]
    sources = [
        f"toy/raw/{run_id}/serial/run-data.json",
        f"toy/raw/{run_id}/parallel/run-data.json",
    ]
    export_files = 0
    if loaded["coverage"] == "exports":
        sources += ["toy/raw/sessions-index.json", "toy/raw/sessions"]
        export_files = sum(1 for entry in read_json(source.RAW / "sessions-index.json") if entry.get("run") == run_id)
    return {
        "schema_version": 1,
        "run": run_id,
        "coverage": loaded["coverage"],
        "methodology": source.METHODOLOGY,
        "reference_speed_tok_per_min": speed,
        "provenance": {
            "sources": sources,
            "sessions_loaded": loaded_count,
            "sessions_dropped_after_boundary": dropped_sessions,
            "messages_dropped_after_boundary": dropped_messages,
            "export_files": export_files,
        },
        "halves": halves,
        "totals": analyzed["totals"],
        "quality": quality_for(run_id, rows),
    }


def build_index():
    """Return run index entries for every dataset file under the output directory, sorted by run."""
    entries = []
    for path in sorted(OUTPUT.glob("*.json")):
        if path.name == "index.json":
            continue
        dataset = read_json(path)
        entries.append({
            "run": dataset["run"],
            "dataset": f"toy/raw/analysis/{path.name}",
            "schema_version": dataset["schema_version"],
            "coverage": dataset["coverage"],
            "halves": {
                half: {
                    "sessions": len(dataset["halves"][half]["sessions"]),
                    "cost": dataset["halves"][half]["measures"]["cost"],
                }
                for half in ("serial", "parallel")
            },
        })
    return sorted(entries, key=lambda entry: entry["run"])


def validate_dataset(dataset, run_data):
    """Return one fault string per failed named check of a dataset against archived run data.

    Each fault starts with its check name. An empty list means every check passes.
    """
    faults = []
    if dataset.get("schema_version") != 1:
        faults.append(f"schema-version: expected 1, got {dataset.get('schema_version')!r}")
    for half_name in ("serial", "parallel"):
        half = dataset.get("halves", {}).get(half_name, {})
        sessions = half.get("sessions", [])
        measures = half.get("measures", {})
        ids = [session["id"] for session in sessions]
        if len(ids) != len(set(ids)):
            faults.append(f"unique-session-ids: {half_name} holds a repeated session id")
        id_set = set(ids)
        dangling = sorted({session["parent"] for session in sessions if session.get("parent") is not None and session["parent"] not in id_set})
        roots = {session["id"] for session in sessions if session.get("parent") is None}
        owners = set((measures.get("by_owner") or {}).keys())
        if dangling:
            faults.append(f"parent-resolution: {half_name} has unresolved parent ids {', '.join(dangling)}")
        if roots != owners:
            faults.append(f"parent-resolution: {half_name} root ids and by_owner keys differ")
        archived = run_data.get(half_name, {})
        archived_sessions = archived.get("sessions", [])
        expected_tokens = {
            category: sum(entry["tokens"][category] for entry in archived_sessions) for category in CATEGORIES
        }
        if measures.get("tokens") != expected_tokens:
            faults.append(f"token-totals: {half_name} dataset holds {measures.get('tokens')} and run-data sums to {expected_tokens}")
        expected_cost = sum(entry["cost"] for entry in archived_sessions)
        dataset_cost = measures.get("cost")
        if dataset_cost is None or abs(dataset_cost - expected_cost) > 0.000001 * len(sessions):
            faults.append(f"cost-totals: {half_name} dataset holds {dataset_cost} and run-data sums to {expected_cost}")
        if dataset.get("coverage") == "exports":
            if archived.get("ended") is None:
                faults.append(f"boundary: {half_name} archived run data holds no ended boundary")
            else:
                past = [session["id"] for session in sessions if session["created"] > archived.get("ended")]
                if past:
                    faults.append(f"boundary: {half_name} holds sessions created after its boundary: {', '.join(sorted(past))}")
    return faults


def _index_faults(datasets):
    """Return the index-agreement faults between written datasets and the run index."""
    faults = []
    index_path = OUTPUT / "index.json"
    if not index_path.is_file():
        return [f"index-agreement: {index_path} is missing"]
    entries = {entry.get("run"): entry for entry in read_json(index_path)}
    seen = set()
    for dataset in datasets:
        run_id = dataset.get("run")
        seen.add(run_id)
        entry = entries.get(run_id)
        if entry is None:
            faults.append(f"index-agreement: no index entry for {run_id}")
            continue
        if entry.get("schema_version") != dataset.get("schema_version") or entry.get("coverage") != dataset.get("coverage"):
            faults.append(f"index-agreement: {run_id} entry disagrees on schema_version or coverage")
        for half_name in ("serial", "parallel"):
            counted = len(dataset.get("halves", {}).get(half_name, {}).get("sessions", []))
            indexed = entry.get("halves", {}).get(half_name, {}).get("sessions")
            if indexed != counted:
                faults.append(f"index-agreement: {run_id} {half_name} index holds {indexed} sessions and the dataset holds {counted}")
    for run_id in sorted(set(entries) - seen):
        faults.append(f"index-agreement: index entry {run_id} has no dataset")
    return faults


def validate():
    """Validate every written dataset and the run index, returning fault lines."""
    paths = [path for path in sorted(OUTPUT.glob("*.json")) if path.name != "index.json"]
    if not paths:
        return ["index-agreement: no datasets under toy/raw/analysis/"]
    datasets = [read_json(path) for path in paths]
    faults = []
    for dataset in datasets:
        run_id = dataset.get("run")
        if run_id not in source.RUNS:
            faults.append(f"index-agreement: unknown run {run_id!r}")
            continue
        faults += validate_dataset(dataset, source.load_run_data(run_id))
    faults += _index_faults(datasets)
    return faults


def main(argv=None):
    """Run the build or validate command and return its exit status."""
    parser = argparse.ArgumentParser(description="Build or validate canonical run analysis datasets.")
    commands = parser.add_subparsers(dest="command", required=True)
    build_command = commands.add_parser("build")
    build_command.add_argument("--run", choices=sorted(source.RUNS))
    build_command.add_argument("--scores")
    build_command.add_argument("--judged")
    commands.add_parser("validate")
    args = parser.parse_args(argv)
    if args.command == "validate":
        faults = validate()
        for fault in faults:
            print(fault)
        if faults:
            return 1
        print("ok")
        return 0
    if bool(args.scores) != bool(args.judged):
        parser.error("--scores and --judged are both required or both absent")
    rows = None
    if args.scores:
        rows = score.scores(read_json(Path(args.scores)), read_json(Path(args.judged)))
    run_ids = [args.run] if args.run else sorted(source.RUNS)
    datasets = [build_dataset(run_id, rows) for run_id in run_ids]
    for dataset in datasets:
        write_json(OUTPUT / f"{dataset['run']}.json", dataset)
    write_json(OUTPUT / "index.json", build_index())
    return 0


if __name__ == "__main__":
    sys.exit(main())
