"""Build the single-run analyses of one loaded run.

Each half reports token and cost totals, summed time parts, the normalized replay time, role,
group and owner aggregates, process counts, pauses, concurrency, a critical path and event
segments. A run reports totals over every half it holds.
"""

import normalize
from settings import CATEGORIES

GROUPS = {
    "review": {"phase-implementation-reviewer", "phase-spec-auditor", "invariant-reviewer"},
    "user_test": {"user-tester", "user-story-writer", "user-report-merger"},
    "docs": {"document-writer", "document-humanizer", "report-writer"},
    "release": {"release"},
    "implementation": {"phase-implementer"},
    "planning": {"plan", "phase-advancer"},
    "coordination": {"coordinator", "conflict-investigator"},
}
GROUP_NAMES = (*GROUPS, "other")


def group_of(role):
    """Return the analysis group of a recorded role."""
    for name, roles in GROUPS.items():
        if role in roles:
            return name
    return "other"


def _empty_aggregate():
    """Return a zero aggregate over the four token categories."""
    return {"sessions": 0, "tokens": {category: 0 for category in CATEGORIES}, "cost": 0.0, "model_ms": 0}


def _add(aggregate, measure):
    """Add one session measure into an aggregate in place."""
    aggregate["sessions"] += 1
    for category in CATEGORIES:
        aggregate["tokens"][category] += measure["tokens"][category]
    aggregate["cost"] = round(aggregate["cost"] + measure["cost"], 6)
    aggregate["model_ms"] += measure["model_ms"]


def _segments(half, sessions, measures_by_id, started, boundary):
    """Return the event windows of one half with the sessions created inside each window."""
    events = sorted(half["run_data"].get("events") or [], key=lambda event: event["at"])
    points = [started, *[event["at"] for event in events], boundary]
    windows = []
    for position in range(len(points) - 1):
        start = points[position]
        end = points[position + 1]
        last = position == len(points) - 2
        inside = [
            session for session in sessions
            if start <= session["created"] < end or (last and session["created"] == end)
        ]
        tokens = {category: sum(measures_by_id[session["id"]]["tokens"][category] for session in inside) for category in CATEGORIES}
        windows.append({
            "opened_by": "start" if position == 0 else events[position - 1]["kind"],
            "at": start,
            "sessions": len(inside),
            "tokens": tokens,
            "cost": round(sum(measures_by_id[session["id"]]["cost"] for session in inside), 6),
        })
    return windows


# Halves in analysis order, with a baseline after the pair halves.
HALF_ORDER = ("serial", "parallel", "baseline")


def analyze_run(loaded):
    """Return the half analyses and run totals of one loaded run.

    Halves analyze in serial, parallel, baseline order over whichever halves the run holds. Each
    half's normalized time and each session's subtree normalized time come from the replay graph,
    and the run totals pool over those halves.
    """
    half_names = [half for half in HALF_ORDER if half in loaded["halves"]]
    half_names += [half for half in loaded["halves"] if half not in half_names]
    halves = {}
    totals = _empty_aggregate()
    for half_name in half_names:
        half = loaded["halves"][half_name]
        sessions = half["sessions"]
        if loaded["coverage"] == "run-data" and sessions:
            half_started = min(session["created"] for session in sessions)
            half_ended = max(session["ended"] for session in sessions)
        else:
            half_started = half["started"]
            half_ended = half["boundary"]
        by_id = {session["id"]: session for session in sessions}
        measures = {session["id"]: normalize.session_measures(session, by_id) for session in sessions}
        owners = {session["id"]: normalize.owner_id(session, by_id) for session in sessions}
        normalized_half, normalized_by_session = normalize.normalized_times(
            sessions, loaded["run"], half_name
        )

        tokens = {category: sum(measure["tokens"][category] for measure in measures.values()) for category in CATEGORIES}
        cache = {}
        for category in CATEGORIES:
            parts = [measure["cache_cost"][category] for measure in measures.values()]
            cache[category] = {
                "tokens": tokens[category],
                "cost": None if any(part is None for part in parts) else round(sum(parts), 6),
            }

        by_role = {}
        by_group = {name: _empty_aggregate() for name in GROUP_NAMES}
        by_owner = {}
        for session in sessions:
            measure = measures[session["id"]]
            role_aggregate = by_role.setdefault(session.get("role"), _empty_aggregate())
            _add(role_aggregate, measure)
            _add(by_group[group_of(session.get("role"))], measure)
            owner = owners[session["id"]]
            owner_aggregate = by_owner.setdefault(owner, {**_empty_aggregate(), "role": by_id[owner].get("role") if owner in by_id else None})
            _add(owner_aggregate, measure)
            _add(totals, measure)

        same_owner = {}
        for session in sessions:
            same_owner.setdefault(owners[session["id"]], []).append(session)
        rework = 0
        for session in sessions:
            if group_of(session.get("role")) != "implementation":
                continue
            if any(
                other["id"] != session["id"]
                and group_of(other.get("role")) == "review"
                and other["ended"] < session["created"]
                for other in same_owner[owners[session["id"]]]
            ):
                rework += 1

        pause_records = [record for session in sessions for record in normalize.pauses(session)]
        span = normalize.concurrency(sessions)
        time_parts = {
            "model_ms": sum(measure["model_ms"] for measure in measures.values()),
            "tool_ms": sum(measure["tool_ms"] for measure in measures.values()),
            "child_wait_ms": sum(measure["child_wait_ms"] for measure in measures.values()),
            "other_ms": sum(measure["other_ms"] for measure in measures.values()),
            "wall_ms": half_ended - half_started,
            "normalized_ms": normalized_half,
        }
        halves[half_name] = {
            "normalized_by_session": normalized_by_session,
            "measures": {
                "started": half_started,
                "ended": half_ended,
                "boundary_dropped": dict(half["dropped"]),
                "tokens": tokens,
                "cost": round(sum(measure["cost"] for measure in measures.values()), 6),
                "time": time_parts,
                "by_role": by_role,
                "by_group": by_group,
                "by_owner": by_owner,
                "cache": cache,
                "process": {
                    "review_sessions": by_group["review"]["sessions"],
                    "user_test_sessions": by_group["user_test"]["sessions"],
                    "docs_sessions": by_group["docs"]["sessions"],
                    "release_sessions": by_group["release"]["sessions"],
                    "coordination_sessions": by_group["coordination"]["sessions"],
                    "rework_sessions": rework,
                },
                "pauses": {"count": len(pause_records), "ms": sum(record["ms"] for record in pause_records)},
                "max_concurrent": span["max_concurrent"],
                "session_ms": span["session_ms"],
                "critical_path": normalize.critical_path(sessions, by_id),
                "segments": _segments(half, sessions, measures, half_started, half_ended),
            }
        }

    run_totals = {
        **totals,
        "started": min(halves[name]["measures"]["started"] for name in half_names),
        "ended": max(halves[name]["measures"]["ended"] for name in half_names),
    }
    run_totals["wall_ms"] = run_totals["ended"] - run_totals["started"]
    return {"halves": halves, "totals": run_totals}
