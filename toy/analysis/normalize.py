"""Measure generation, tool, child-wait and other time from unified session records.

Model time and tool time are unions of the recorded intervals. Child-wait time is the direct
children wall time outside those unions. Cost comes from token rates for records with a model.
"""

import source
from settings import cost_rates, token_cost

PAUSE_MS = source.METHODOLOGY["pause_ms"]


def generation_intervals(session):
    """Return one start and end pair per assistant message of a session."""
    intervals = []
    for message in session.get("messages") or []:
        if message.get("type") != "assistant":
            continue
        time = message.get("time") or {}
        created = time.get("created")
        if created is None:
            continue
        intervals.append((time.get("firstToken") or created, time.get("completed") or time.get("streamed") or created))
    return intervals


def tool_intervals(session):
    """Return one start and end pair per tool part with a recorded time."""
    intervals = []
    for message in session.get("messages") or []:
        if message.get("type") != "assistant":
            continue
        for part in message.get("content") or []:
            if part.get("type") != "tool":
                continue
            time = part.get("time")
            if not time:
                continue
            start = time.get("ran") or time.get("created")
            if start is None:
                continue
            intervals.append((start, time.get("completed") or time.get("ran") or time.get("created")))
    return intervals


def _merged(intervals, start, end):
    """Return the sorted union of intervals clipped to a span, as merged pairs."""
    clipped = []
    for begin, finish in intervals:
        low = max(begin, start)
        high = min(finish, end)
        if high > low:
            clipped.append((low, high))
    clipped.sort()
    merged = []
    for low, high in clipped:
        if merged and low <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], high))
        else:
            merged.append((low, high))
    return merged


def union_ms(intervals, start, end):
    """Return the total length of the union of intervals clipped to a span."""
    return sum(high - low for low, high in _merged(intervals, start, end))


def _overlap_ms(first, second):
    """Return the total overlap length of two merged interval pairs."""
    total = 0
    index = 0
    for low, high in first:
        while index < len(second) and second[index][1] <= low:
            index += 1
        probe = index
        while probe < len(second) and second[probe][0] < high:
            total += max(0, min(high, second[probe][1]) - max(low, second[probe][0]))
            probe += 1
    return total


def session_wall(session):
    """Return the wall length, start and end of a session record."""
    return session["ended"] - session["created"], session["created"], session["ended"]


def direct_children(session, by_id):
    """Return the records whose parent is this session."""
    return [record for record in by_id.values() if record.get("parent") == session["id"]]


def session_measures(session, by_id):
    """Return the time parts, tokens and cost of one session record.

    A record without messages reports zero model, tool and child-wait time, its recorded cost and
    a cost part of None per token category.
    """
    wall_ms, start, end = session_wall(session)
    tokens = dict(session["tokens"])
    if session.get("messages") is None:
        return {
            "wall_ms": wall_ms,
            "model_ms": 0,
            "tool_ms": 0,
            "child_wait_ms": 0,
            "other_ms": wall_ms,
            "tokens": tokens,
            "cost": session["cost"],
            "cache_cost": {category: None for category in tokens},
        }
    generation = generation_intervals(session)
    tools = tool_intervals(session)
    model_ms = union_ms(generation, start, end)
    tool_ms = union_ms(tools, start, end)
    child_spans = [(child["created"], child["ended"]) for child in direct_children(session, by_id)]
    child_union = _merged(child_spans, start, end)
    own_union = _merged(generation + tools, start, end)
    child_wait_ms = sum(high - low for low, high in child_union) - _overlap_ms(child_union, own_union)
    info = session["info"]
    rates = cost_rates(_model_of(session, by_id))
    cache_cost = {
        category: round(tokens[category] * rates[category] / 1_000_000, 6)
        for category in ("uncached_read", "cached_read", "uncached_write", "cached_write")
    }
    return {
        "wall_ms": wall_ms,
        "model_ms": model_ms,
        "tool_ms": tool_ms,
        "child_wait_ms": child_wait_ms,
        "other_ms": max(0, wall_ms - model_ms - tool_ms - child_wait_ms),
        "tokens": tokens,
        "cost": round(token_cost(info["tokens"], rates), 6),
        "cache_cost": cache_cost,
    }


def _model_of(session, by_id):
    """Return the first model recorded on a session, its messages or an ancestor record.

    An export can omit the model on a session record. Assistant messages in an export carry a
    model. A session with no model in its chain fails loudly with its id.
    """
    seen = set()
    current = session
    while current["id"] not in seen:
        seen.add(current["id"])
        model = current.get("model") or (current.get("info") or {}).get("model")
        if model:
            return model
        for message in current.get("messages") or []:
            if message.get("type") == "assistant" and message.get("model"):
                return message["model"]
        parent = current.get("parent")
        if parent not in by_id:
            break
        current = by_id[parent]
    raise SystemExit(f"session {session['id']} has no model on itself, its messages or an ancestor record")


def owner_id(session, by_id):
    """Return the id of the record at the top of a parent chain.

    A parent id with no record in the map ends the walk at the highest reachable record.
    """
    seen = set()
    current = session
    while current.get("parent") in by_id and current["id"] not in seen:
        seen.add(current["id"])
        current = by_id[current["parent"]]
    return current["id"]


def pauses(session):
    """Return the generation gaps of at least PAUSE_MS with no tool interval inside the gap."""
    generation = sorted(generation_intervals(session))
    tools = tool_intervals(session)
    found = []
    for previous, following in zip(generation, generation[1:]):
        gap_start = previous[1]
        gap_end = following[0]
        length = gap_end - gap_start
        if length < PAUSE_MS:
            continue
        if any(begin < gap_end and finish > gap_start for begin, finish in tools):
            continue
        found.append({"session": session["id"], "at": gap_start, "ms": length})
    return found


def reference_speed(sessions):
    """Return total write tokens per minute of model time over a run, rounded to two decimals.

    The result is None when the sessions hold no model time.
    """
    total_model = sum(union_ms(generation_intervals(session), session["created"], session["ended"]) for session in sessions)
    if total_model == 0:
        return None
    total_write = sum(session["tokens"]["uncached_write"] for session in sessions)
    return round(total_write / total_model * 60000, 2)


def critical_path(sessions, by_id):
    """Return the ancestor chain of the session with the greatest end time, root first.

    Ties go to the smallest session id.
    """
    best = None
    for session in sorted(sessions, key=lambda record: record["id"]):
        if best is None or session["ended"] > best["ended"]:
            best = session
    if best is None:
        return []
    chain = []
    seen = set()
    current = best
    while current["id"] not in seen:
        seen.add(current["id"])
        chain.append(current["id"])
        parent = current.get("parent")
        if parent not in by_id:
            break
        current = by_id[parent]
    return list(reversed(chain))


def concurrency(sessions):
    """Return the greatest overlap count and the summed wall length of a set of spans."""
    events = []
    for session in sessions:
        events.append((session["created"], 1))
        events.append((session["ended"], -1))
    events.sort(key=lambda event: (event[0], 0 if event[1] > 0 else 1))
    current = 0
    peak = 0
    for _, delta in events:
        current += delta
        peak = max(peak, current)
    return {"max_concurrent": peak, "session_ms": sum(session["ended"] - session["created"] for session in sessions)}
