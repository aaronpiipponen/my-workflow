"""Recover the run008 sessions, timings, tokens and costs from the OpenCode database.

Read-only on the database and the service. Writes only under `toy/raw/run008/`.
"""

import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from settings import cost_rates, token_cost  # noqa: E402

DB = "file:/home/opc/.local/share/opencode/opencode.db?mode=ro"
ROOT = Path(__file__).resolve().parents[1] / "raw"
SESSIONS = ROOT / "sessions"
INDEX = ROOT / "sessions-index.json"


def half_of(directory):
    match = re.search(r"/run008/(serial|parallel)(?:/([^/]+))?$", directory or "")
    if not match:
        return None, None
    return match.group(1), match.group(2) or "root"


def export(session_id):
    result = subprocess.run(["opencode", "session", "export", session_id], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"could not export {session_id}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def main():
    con = sqlite3.connect(DB, uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "select id, directory, parent_id, title, agent, model, cost, tokens_input, tokens_output, "
        "tokens_reasoning, tokens_cache_read, tokens_cache_write, time_created, time_updated, "
        "time_idle, idle_outcome, metadata from session_v2 where directory like '%/run008/%' "
        "order by time_created"
    ).fetchall()
    index = []
    for number, row in enumerate(rows, 1):
        session_id = row["id"]
        half, worktree = half_of(row["directory"])
        if not half:
            print(f"skip {session_id}: {row['directory']}")
            continue
        target = SESSIONS / half / worktree
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"{session_id}.json"
        if not path.exists():
            path.write_text(export(session_id), encoding="utf-8")
        data = json.loads(path.read_text(encoding="utf-8"))
        info = data.get("data", data).get("info", {})
        model = info.get("model") or json.loads(row["model"] or "{}")
        tokens = info.get("tokens") or {
            "input": row["tokens_input"],
            "output": row["tokens_output"],
            "reasoning": row["tokens_reasoning"],
            "cache": {"read": row["tokens_cache_read"], "write": row["tokens_cache_write"]},
        }
        try:
            cost = round(token_cost(tokens, cost_rates(model)), 6) if model.get("providerID") and model.get("id") else None
        except SystemExit:
            cost = None
        index.append({
            "id": session_id,
            "half": half,
            "worktree": worktree,
            "directory": row["directory"],
            "parent": row["parent_id"],
            "title": row["title"],
            "agent": info.get("agent") or row["agent"],
            "role": (info.get("metadata") or {}).get("workflowRole") or info.get("agent") or row["agent"],
            "model": model,
            "created": info.get("time", {}).get("created", row["time_created"]),
            "updated": info.get("time", {}).get("updated", row["time_updated"]),
            "idle": info.get("time", {}).get("idle", row["time_idle"]),
            "outcome": info.get("outcome") or row["idle_outcome"],
            "tokens": tokens,
            "cost": cost,
            "export": str(path.relative_to(ROOT)),
        })
        if number % 20 == 0:
            print(f"{number}/{len(rows)}", flush=True)
    INDEX.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(index)} sessions to {INDEX}")


if __name__ == "__main__":
    main()
