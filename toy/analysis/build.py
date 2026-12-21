"""Write and validate the canonical analysis dataset of each archived run.

The build command writes one dataset per run and a run index under the raw archive. The validate
command recomputes the named checks over the written datasets and the archived run data.
"""

import argparse
import sys
from pathlib import Path

import source
import analyze
import normalize
import score
from record import parse_run_branch
from settings import CATEGORIES, projects, read_json, write_json

OUTPUT = source.RAW / "analysis"


def quality_for(run_id, rows, registry, anchor_branch=None, rubric_version=None, paired=None):
    """Return the quality section of one run from score rows, or record the stated absence.

    Score rows are branch, outcome and parts triples, and a row belongs to a run when parsing its
    branch yields that run name, so a pair dataset excludes its baseline branch and a baseline
    dataset includes its baseline branch. A row with no parts records its outcome beside a null
    parts value. Scored branches also carry a details entry with the branch toy, condition and
    model leaf and its one-decimal total. When an anchor branch is given, details entries carry
    the anchor and the plain point delta against its total. In a paired build, paired deltas
    given for a branch replace that plain delta with `delta_total` and `delta_parts`, and the
    anchor branch records `delta_total` 0.0 and zero `delta_parts`. `delta_total` is the rounded
    sum of the unrounded median part deltas, so the five rounded `delta_parts` can differ from
    the rounded `delta_total` by up to 0.3. An anchor that is absent or unscored stops the build naming the anchor.
    A rubric version given records `rubric_version` in the quality object, and no version
    records no key.
    """
    if rows is None:
        quality = {"available": False, "reason": "no scores files supplied"}
        if rubric_version is not None:
            quality["rubric_version"] = rubric_version
        return quality
    branches = {}
    for branch, outcome, parts in rows:
        parsed = parse_run_branch(branch, registry)
        if parsed is None or parsed[0] != run_id:
            continue
        if parts is None:
            branches[branch] = {"branch": branch, "outcome": outcome, "parts": None}
        else:
            branches[branch] = parts
    if not branches:
        raise SystemExit(f"no supplied scores branch belongs to {run_id}")
    anchor_total = None
    if anchor_branch is not None:
        # The anchor is a baseline branch of another run scored in the same rows, so its total
        # comes from the full rows and not from this run's filtered branches.
        anchor_parts = next(
            (parts for branch, _outcome, parts in rows if branch == anchor_branch), None
        )
        if not isinstance(anchor_parts, dict) or "requirements" not in anchor_parts:
            raise SystemExit(f"anchor {anchor_branch} is absent or unscored for {run_id}")
        anchor_total = round(sum(anchor_parts.values()), 1)
    details = {}
    for branch, value in branches.items():
        if not isinstance(value, dict) or "requirements" not in value:
            continue
        parsed = parse_run_branch(branch, registry)
        if parsed is None:
            continue
        _run, kind, model, _number, half, toy = parsed
        if half is not None:
            condition = half
        elif kind == "baseline":
            condition = "baseline"
        else:
            condition = "main"
        total = round(sum(value.values()), 1)
        entry = {"toy": toy, "condition": condition, "model": model, "total": total}
        if anchor_branch is not None:
            entry["anchor"] = anchor_branch
            if paired and branch == anchor_branch:
                entry["delta_total"] = 0.0
                entry["delta_parts"] = {name: 0.0 for name in value}
            elif paired is not None and branch in paired:
                entry["delta_total"] = round(paired[branch]["total"], 1)
                entry["delta_parts"] = {name: round(paired[branch]["parts"][name], 1) for name in value}
            else:
                entry["delta_total"] = round(total - anchor_total, 1)
        details[branch] = entry
    quality = {"available": True, "branches": branches, "details": details}
    if rubric_version is not None:
        quality["rubric_version"] = rubric_version
    return quality


def build_dataset(run_id, rows, registry, anchor=None, versions_by_toy=None, paired=None):
    """Return the canonical dataset of one run, with quality attached from score rows.

    The run loads first, and the rubric version of its toy in `versions_by_toy` records in the
    quality section. A run with no version entry records no version key. Paired deltas record
    in the quality details of the run branches they name. Each session record and half carries
    the normalized replay time of its subtree and run half.
    """
    loaded = source.load_run(run_id, registry)
    rubric_version = (versions_by_toy or {}).get(loaded["toy"])
    analyzed = analyze.analyze_run(loaded)
    halves = {}
    loaded_count = 0
    dropped_sessions = 0
    dropped_messages = 0
    for half_name in loaded["halves"]:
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
                "normalized_ms": analyzed["halves"][half_name]["normalized_by_session"].get(session["id"]),
                "tokens": measure["tokens"],
                "cost": measure["cost"],
            })
        halves[half_name] = {"measures": analyzed["halves"][half_name]["measures"], "sessions": records}
        loaded_count += len(records)
        dropped_sessions += half["dropped"]["sessions"]
        dropped_messages += half["dropped"]["messages"]
    sources = [f"toy/raw/{run_id}/{half_name}/run-data.json" for half_name in loaded["halves"]]
    export_files = 0
    if loaded["coverage"] == "exports":
        sources += ["toy/raw/sessions-index.json", "toy/raw/sessions"]
        export_files = sum(1 for entry in read_json(source.RAW / "sessions-index.json") if entry.get("run") == run_id)
    return {
        "schema_version": 1,
        "run": run_id,
        "toy": loaded["toy"],
        "model": loaded["model"],
        "coverage": loaded["coverage"],
        "methodology": source.METHODOLOGY,
        "provenance": {
            "sources": sources,
            "sessions_loaded": loaded_count,
            "sessions_dropped_after_boundary": dropped_sessions,
            "messages_dropped_after_boundary": dropped_messages,
            "export_files": export_files,
        },
        "halves": halves,
        "totals": analyzed["totals"],
        "quality": quality_for(run_id, rows, registry, anchor, rubric_version=rubric_version, paired=paired),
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
            "toy": dataset.get("toy"),
            "model": dataset.get("model"),
            "dataset": f"toy/raw/analysis/{path.name}",
            "schema_version": dataset["schema_version"],
            "coverage": dataset["coverage"],
            "halves": {
                half: {
                    "sessions": len(dataset["halves"][half]["sessions"]),
                    "cost": dataset["halves"][half]["measures"]["cost"],
                }
                for half in dataset["halves"]
            },
        })
    return sorted(entries, key=lambda entry: entry["run"])


def _valid_normalized(value):
    """Report whether a normalized-time value is a non-negative number or null."""
    return value is None or (
        isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
    )


def validate_dataset(dataset, run_data):
    """Return one fault string per failed named check of a dataset against archived run data.

    Each fault starts with its check name. An empty list means every check passes. The checks
    cover schema version, session ids, parent resolution, token and cost totals, the export
    boundary, normalized time, and the quality section.
    """
    faults = []
    if dataset.get("schema_version") != 1:
        faults.append(f"schema-version: expected 1, got {dataset.get('schema_version')!r}")
    for half_name in dataset.get("halves", {}):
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
        boundary = archived.get("ended")
        if dataset.get("coverage") == "exports" and boundary is not None:
            archived_sessions = [entry for entry in archived_sessions if entry["created"] <= boundary]
        expected_tokens = {
            category: sum(entry["tokens"][category] for entry in archived_sessions) for category in CATEGORIES
        }
        if measures.get("tokens") != expected_tokens:
            faults.append(f"token-totals: {half_name} dataset holds {measures.get('tokens')} and run-data sums to {expected_tokens}")
        expected_cost = sum(entry["cost"] for entry in archived_sessions)
        dataset_cost = measures.get("cost")
        if dataset_cost is None or abs(dataset_cost - expected_cost) > 0.000001 * len(sessions):
            faults.append(f"cost-totals: {half_name} dataset holds {dataset_cost} and run-data sums to {expected_cost}")
        time_measures = measures.get("time") if isinstance(measures.get("time"), dict) else {}
        if "normalized_ms" not in time_measures:
            faults.append(f"normalized-time: {half_name} measures hold no normalized_ms")
        elif dataset.get("coverage") == "exports":
            if not _valid_normalized(time_measures["normalized_ms"]):
                faults.append(f"normalized-time: {half_name} normalized_ms must be a non-negative number or null")
            for session in sessions:
                if "normalized_ms" not in session or not _valid_normalized(session["normalized_ms"]):
                    faults.append(f"normalized-time: {half_name} session {session['id']} normalized_ms must be a non-negative number or null")
        elif dataset.get("coverage") == "run-data":
            if time_measures["normalized_ms"] is not None:
                faults.append(f"normalized-time: {half_name} normalized_ms must be null for run-data coverage")
            for session in sessions:
                if "normalized_ms" not in session or session["normalized_ms"] is not None:
                    faults.append(f"normalized-time: {half_name} session {session['id']} normalized_ms must be null for run-data coverage")
        if dataset.get("coverage") == "exports":
            if archived.get("ended") is None:
                faults.append(f"boundary: {half_name} archived run data holds no ended boundary")
            else:
                past = [session["id"] for session in sessions if session["created"] > archived.get("ended")]
                if past:
                    faults.append(f"boundary: {half_name} holds sessions created after its boundary: {', '.join(sorted(past))}")
    quality = dataset.get("quality")
    if not isinstance(quality, dict) or not isinstance(quality.get("available"), bool):
        faults.append("quality: dataset must carry a quality object with a boolean available field")
    elif quality["available"]:
        branches = quality.get("branches")
        details = quality.get("details")
        if not isinstance(branches, dict) or not isinstance(details, dict):
            faults.append("quality: available quality must carry branches and details objects")
        else:
            for branch, detail in details.items():
                if branch not in branches:
                    faults.append(f"quality: detail for {branch} names no branch in branches")
                if not isinstance(detail, dict) or any(
                    key not in detail for key in ("toy", "condition", "model", "total")
                ):
                    faults.append(f"quality: detail for {branch} must carry toy, condition, model and total")
    elif not isinstance(quality.get("reason"), str) or not quality.get("reason"):
        faults.append("quality: unavailable quality must carry a non-empty reason")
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
        for half_name in dataset.get("halves", {}):
            counted = len(dataset.get("halves", {}).get(half_name, {}).get("sessions", []))
            indexed = entry.get("halves", {}).get(half_name, {}).get("sessions")
            if indexed != counted:
                faults.append(f"index-agreement: {run_id} {half_name} index holds {indexed} sessions and the dataset holds {counted}")
    for run_id in sorted(set(entries) - seen):
        faults.append(f"index-agreement: index entry {run_id} has no dataset")
    return faults


def validate(registry):
    """Validate every written dataset, the run index and the archived runs, returning fault lines."""
    paths = [path for path in sorted(OUTPUT.glob("*.json")) if path.name != "index.json"]
    if not paths:
        return ["index-agreement: no datasets under toy/raw/analysis/"]
    datasets = [read_json(path) for path in paths]
    runs = source.archived_runs(registry=registry)
    faults = []
    written = set()
    for dataset in datasets:
        run_id = dataset.get("run")
        written.add(run_id)
        if run_id not in runs:
            faults.append(f"index-agreement: unknown run {run_id!r}")
            continue
        faults += validate_dataset(dataset, source.load_run_data(run_id, registry))
    for run_id in sorted(set(runs) - written):
        faults.append(f"missing-dataset: archived run {run_id} has no dataset file")
    faults += _index_faults(datasets)
    return faults


def _score_rows(measured, judged, registry, default_toy, anchor=None):
    """Return score rows, their rubric versions and paired deltas grouped by stamped toy.

    Each group scores under its own rubric, and the returned mappings carry the rubric version
    of each scored toy and the paired deltas of each paired run branch. A measured entry with
    no toy stamp belongs to the default project. A plain file returns an empty paired mapping.
    """
    groups = {}
    for entry in measured:
        groups.setdefault(entry.get("toy") or default_toy, []).append(entry)
    rows = []
    versions_by_toy = {}
    paired = {}
    for toy_id, entries in groups.items():
        project = registry.get(toy_id)
        if project is None:
            raise SystemExit(f"measured scores name toy {toy_id!r}, which is not a configured project")
        rubric = score.load_rubric(project["rubric"])
        versions_by_toy[toy_id] = rubric["version"]
        group_anchor = anchor
        group_paired = [
            entry["branch"]
            for entry in entries
            if score.paired_passes(judged.get(entry["branch"])) is not None
        ]
        if group_paired and group_anchor is None:
            raise SystemExit(f"paired judging for {group_paired[0]} requires an anchor branch")
        rows.extend(score.scores(entries, judged, rubric, group_anchor))
        if group_anchor is not None and group_paired:
            paired.update(score.paired_deltas(entries, judged, rubric, group_anchor))
    return rows, versions_by_toy, paired


def main(argv=None):
    """Run the build or validate command and return its exit status."""
    registry_view = projects()
    registry = registry_view["projects"]
    parser = argparse.ArgumentParser(description="Build or validate canonical run analysis datasets.")
    commands = parser.add_subparsers(dest="command", required=True)
    build_command = commands.add_parser("build")
    build_command.add_argument("--run", choices=sorted(source.archived_runs(registry=registry)))
    build_command.add_argument("--scores")
    build_command.add_argument("--judged")
    build_command.add_argument("--anchor")
    commands.add_parser("validate")
    args = parser.parse_args(argv)
    if args.command == "validate":
        faults = validate(registry)
        for fault in faults:
            print(fault)
        if faults:
            return 1
        print("ok")
        return 0
    if bool(args.scores) != bool(args.judged):
        parser.error("--scores and --judged are both required or both absent")
    if args.anchor and not (args.scores and args.judged):
        parser.error("--anchor requires --scores and --judged")
    rows = None
    versions_by_toy = None
    paired = None
    if args.scores:
        rows, versions_by_toy, paired = _score_rows(
            read_json(Path(args.scores)), read_json(Path(args.judged)), registry, registry_view["default"], anchor=args.anchor
        )
    run_ids = [args.run] if args.run else sorted(source.archived_runs(registry=registry))
    datasets = [
        build_dataset(run_id, rows, registry, anchor=args.anchor, versions_by_toy=versions_by_toy, paired=paired)
        for run_id in run_ids
    ]
    for dataset in datasets:
        write_json(OUTPUT / f"{dataset['run']}.json", dataset, sort_keys=True)
    write_json(OUTPUT / "index.json", build_index(), sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
