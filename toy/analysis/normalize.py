"""Measure time, tokens, cost and normalized replay time from unified session records.

Model time and tool time are unions of the recorded intervals. Child-wait time is the direct
children wall time outside those unions. Cost comes from token rates for records with a model.
Normalized time is a counterfactual replay of generation, tool and child work in dependency order.
"""

from collections import deque

import source
from record import top_session
from settings import CATEGORIES, cost_rates, token_cost

PAUSE_MS = source.METHODOLOGY["pause_ms"]
# Tokens per second at which the replay reprices one assistant message's write tokens.
TOKENS_PER_SECOND = source.METHODOLOGY["normalized_tokens_per_second"]
# Tool names that can spawn a child session in a transcript.
SPAWN_TOOLS = ("subagent", "subagent_foreground", "phase_subagent")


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
        for category in CATEGORIES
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
    return top_session(session, by_id)["id"]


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


def _item_label(message_index, tool_index=None, tool_name=None):
    """Return a transcript item label naming its message index and tool part when present."""
    if tool_index is None:
        return f"assistant message {message_index}"
    label = f"tool part {message_index}.{tool_index}"
    return f"{label} ({tool_name})" if tool_name else label


def _missing_time(run_id, half_name, session_id, item):
    """Stop naming the run, half, session and transcript item whose recorded time is missing."""
    raise SystemExit(f"{run_id} {half_name}: session {session_id} {item} has no recorded time")


def _replay(sessions, run_id, half_name, root_id):
    """Return the longest replay path in milliseconds and each event's distance for a session set.

    The set holds one session tree or a whole half. Event nodes for generations and tool parts
    carry the normalized weight of their generation or recorded tool duration. A foreground spawn
    tool node (`subagent_foreground`) carries zero weight because its child session covers the
    wait. Edges connect transcript order, child spawn and foreground waits, and recorded
    non-overlap precedence through zero-weight prefix helpers. `root_id` names the set's root when
    its parent lies outside the set. A path cycle stops loudly naming the run, half and event
    keys.
    """
    by_id = {session["id"]: session for session in sessions}
    node_weights = []
    node_keys = []
    adjacency = []
    indegree = []
    events = []

    def add_node(key, weight):
        index = len(node_weights)
        node_weights.append(weight)
        node_keys.append(key)
        adjacency.append([])
        indegree.append(0)
        return index

    def add_event(key, weight, start, end, session_id, kind, message_index, **extra):
        index = add_node(key, weight)
        event = {
            "key": key,
            "weight": weight,
            "start": start,
            "end": end,
            "session_id": session_id,
            "kind": kind,
            "message_index": message_index,
        }
        event.update(extra)
        events.append(event)
        return index

    def add_edge(source, target):
        adjacency[source].append(target)
        indegree[target] += 1

    session_assistants = {}
    session_tools = {}
    links_by_child = {}
    used_tools = set()
    for session in sessions:
        messages = session.get("messages")
        if messages is None:
            continue
        session_id = session["id"]
        assistant_indices = []
        tool_indices_in_session = []
        for message_index, message in enumerate(messages):
            if not isinstance(message, dict) or message.get("type") != "assistant":
                continue
            time = message.get("time")
            if not isinstance(time, dict) or time.get("created") is None:
                _missing_time(run_id, half_name, session_id, _item_label(message_index))
            created = time["created"]
            start = time.get("firstToken")
            if start is None:
                start = created
            end = time.get("completed")
            if end is None:
                end = time.get("streamed")
            if end is None:
                end = created
            if end < start:
                end = start
            tokens = message.get("tokens")
            if not isinstance(tokens, dict):
                tokens = {}
            write_tokens = (tokens.get("output") or 0) + (tokens.get("reasoning") or 0)
            weight = round(write_tokens * 1000 / TOKENS_PER_SECOND)
            generation_key = (session_id, "generation", message_index)
            generation = add_event(
                generation_key, weight, start, end, session_id, "generation", message_index,
                created=created, tool_indices=[],
            )
            assistant_indices.append(generation)
            content = message.get("content")
            if not isinstance(content, list):
                content = []
            for tool_index, part in enumerate(content):
                if not isinstance(part, dict) or part.get("type") != "tool":
                    continue
                tool_name = part.get("name")
                item = _item_label(message_index, tool_index, tool_name)
                time = part.get("time")
                if not isinstance(time, dict):
                    _missing_time(run_id, half_name, session_id, item)
                ran = time.get("ran")
                tool_created = time.get("created")
                if ran is None and tool_created is None:
                    _missing_time(run_id, half_name, session_id, item)
                start = ran if ran is not None else tool_created
                end = time.get("completed")
                if end is None:
                    end = ran if ran is not None else tool_created
                if end < start:
                    end = start
                state = part.get("state")
                state = state if isinstance(state, dict) else {}
                metadata = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
                named_session = metadata.get("sessionID")
                if named_session is None and tool_name in SPAWN_TOOLS:
                    # A resumed spawn that fails before returning carries no metadata, so its
                    # input names the child session to continue.
                    arguments = state.get("input") if isinstance(state.get("input"), dict) else {}
                    continued = arguments.get("sessionID")
                    if isinstance(continued, str) and continued in by_id:
                        named_session = continued
                tool_key = (session_id, "tool", message_index, tool_index)
                tool = add_event(
                    tool_key, end - start, start, end, session_id, "tool", message_index,
                    tool_index=tool_index, tool_name=tool_name, named_session=named_session,
                )
                events[generation]["tool_indices"].append(tool)
                tool_indices_in_session.append(tool)
                if named_session is not None:
                    if tool_name == "subagent_foreground":
                        node_weights[tool] = 0
                        events[tool]["weight"] = 0
                    links_by_child.setdefault(named_session, []).append({
                        "child_id": named_session,
                        "parent_id": session_id,
                        "tool_node": tool,
                        "tool_name": tool_name,
                        "tool_start": start,
                        "parent_message_index": message_index,
                        "source": "named",
                    })
                    used_tools.add(tool)
        session_assistants[session_id] = assistant_indices
        session_tools[session_id] = tool_indices_in_session

    for session in sessions:
        parent = session.get("parent")
        if parent is None or session["id"] == root_id:
            continue
        if parent not in by_id:
            raise SystemExit(
                f"{run_id} {half_name}: child session {session['id']} has no parent {parent} in the half"
            )

    fallback_children = [
        session for session in sessions
        if session.get("messages") is not None
        and session.get("parent") is not None
        and session["id"] != root_id
    ]
    for child in sorted(fallback_children, key=lambda item: (item["created"], item["id"])):
        child_id = child["id"]
        if any(link["source"] == "named" for link in links_by_child.get(child_id, [])):
            continue
        parent_id = child["parent"]
        candidates = []
        for tool in session_tools.get(parent_id, []):
            event = events[tool]
            if event["tool_name"] not in SPAWN_TOOLS:
                continue
            if event["named_session"] is not None or tool in used_tools:
                continue
            if event["start"] <= child["created"] <= event["end"]:
                candidates.append((event["start"], event["message_index"], event["tool_index"], tool))
        if not candidates:
            raise SystemExit(
                f"{run_id} {half_name}: child session {child_id} in parent {parent_id} has no spawning tool"
            )
        _start, _message_index, _tool_index, tool = min(candidates)
        event = events[tool]
        if event["tool_name"] == "subagent_foreground":
            node_weights[tool] = 0
            events[tool]["weight"] = 0
        links_by_child.setdefault(child_id, []).append({
            "child_id": child_id,
            "parent_id": parent_id,
            "tool_node": tool,
            "tool_name": event["tool_name"],
            "tool_start": event["start"],
            "parent_message_index": event["message_index"],
            "source": "fallback",
        })
        used_tools.add(tool)

    for assistant_indices in session_assistants.values():
        previous = None
        for generation in assistant_indices:
            tools = events[generation]["tool_indices"]
            for tool in tools:
                add_edge(generation, tool)
            if previous is not None:
                previous_tools = events[previous]["tool_indices"]
                if previous_tools:
                    for tool in previous_tools:
                        add_edge(tool, generation)
                else:
                    add_edge(previous, generation)
            previous = generation

    for child_id, links in links_by_child.items():
        child_assistants = session_assistants.get(child_id)
        if not child_assistants:
            continue
        ordered = sorted(links, key=lambda link: link["tool_start"])
        segments = [[] for _ in ordered]
        for generation in child_assistants:
            created = events[generation]["created"]
            chosen = 0
            for position, link in enumerate(ordered):
                if link["tool_start"] <= created:
                    chosen = position
            segments[chosen].append(generation)
        for position, link in enumerate(ordered):
            segment = segments[position]
            if not segment:
                continue
            add_edge(link["tool_node"], segment[0])
            if link["tool_name"] != "subagent_foreground":
                continue
            last = events[segment[-1]]
            sinks = last["tool_indices"] or [segment[-1]]
            next_generation = None
            for candidate in session_assistants.get(link["parent_id"], []):
                if events[candidate]["message_index"] > link["parent_message_index"]:
                    next_generation = candidate
                    break
            if next_generation is not None:
                for sink in sinks:
                    add_edge(sink, next_generation)

    starts_by_time = {}
    ends_by_time = {}
    for index, event in enumerate(events):
        starts_by_time.setdefault(event["start"], []).append(index)
        ends_by_time.setdefault(event["end"], []).append(index)
    before = None
    for time in sorted(set(starts_by_time) | set(ends_by_time)):
        starting = starts_by_time.get(time, [])
        ending = ends_by_time.get(time, [])
        end_nonzero = [index for index in ending if events[index]["start"] < time]
        zeros = [index for index in starting if events[index]["end"] == time]
        end_nonzero_helper = None
        if end_nonzero:
            end_nonzero_helper = add_node(None, 0)
            for index in end_nonzero:
                add_edge(index, end_nonzero_helper)
        end_zero_all = None
        if zeros:
            ordered_zeros = sorted(zeros, key=lambda index: events[index]["key"])
            end_zero_all = add_node(None, 0)
            for index in zeros:
                add_edge(index, end_zero_all)
            for previous_zero, current_zero in zip(ordered_zeros, ordered_zeros[1:]):
                add_edge(previous_zero, current_zero)
        for index in starting:
            if before is not None:
                add_edge(before, index)
            if end_nonzero_helper is not None:
                add_edge(end_nonzero_helper, index)
        if end_zero_all is not None:
            for index in starting:
                if events[index]["end"] > time:
                    add_edge(end_zero_all, index)
        if end_nonzero_helper is not None or end_zero_all is not None:
            after = add_node(None, 0)
            if before is not None:
                add_edge(before, after)
            if end_nonzero_helper is not None:
                add_edge(end_nonzero_helper, after)
            if end_zero_all is not None:
                add_edge(end_zero_all, after)
            before = after

    queue = deque(index for index, count in enumerate(indegree) if count == 0)
    distances = list(node_weights)
    processed = 0
    while queue:
        source_index = queue.popleft()
        processed += 1
        base = distances[source_index]
        for target in adjacency[source_index]:
            candidate = base + node_weights[target]
            if candidate > distances[target]:
                distances[target] = candidate
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if processed != len(node_weights):
        leftover = [index for index, count in enumerate(indegree) if count > 0]
        keys = sorted({node_keys[index] for index in leftover if node_keys[index] is not None}, key=repr)
        if not keys:
            keys = [f"helper-{index}" for index in leftover]
        raise SystemExit(f"{run_id} {half_name}: normalized-time graph has a cycle through {keys}")
    values = {}
    maximum = 0
    for index, event in enumerate(events):
        values[event["key"]] = distances[index]
        if distances[index] > maximum:
            maximum = distances[index]
    return maximum, values


def normalized_times(sessions, run_id, half_name):
    """Return one half's normalized replay milliseconds and each session's subtree replay milliseconds.

    Each assistant message generation is repriced at TOKENS_PER_SECOND from its output and
    reasoning tokens, each tool node carries its recorded ran-to-completed duration, and a
    foreground spawn tool node (`subagent_foreground`) carries zero weight because its child
    session covers the wait. Transcript, child spawn, foreground-wait and recorded non-overlap
    precedence edges order the graph. The half value is the longest event path, or 0 when message
    lists hold no event nodes. Each session with messages maps to the longest event path
    restricted to that session and its descendants. A session with no messages maps to None, and
    a half whose sessions all have no messages returns None for the half. A missing recorded time,
    a child whose parent is absent, a child with no spawning tool and a dependency cycle stop
    loudly naming the run, half and offending item.
    """
    if all(session.get("messages") is None for session in sessions):
        return None, {session["id"]: None for session in sessions}
    half_ms, _values = _replay(sessions, run_id, half_name, None)
    by_id = {session["id"]: session for session in sessions}
    children = {session["id"]: [] for session in sessions}
    for session in sessions:
        parent = session.get("parent")
        if parent in by_id:
            children[parent].append(session)
    result = {}
    for session in sessions:
        session_id = session["id"]
        if session.get("messages") is None:
            result[session_id] = None
            continue
        descendants = set()
        pending = [session]
        while pending:
            current = pending.pop()
            if current["id"] in descendants:
                continue
            descendants.add(current["id"])
            pending.extend(children.get(current["id"], []))
        subset = [item for item in sessions if item["id"] in descendants]
        subtree_ms, _subtree_values = _replay(subset, run_id, half_name, session_id)
        result[session_id] = subtree_ms
    return half_ms, result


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
