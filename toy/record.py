"""Record a finished toy run: its sessions, summary, run data, transcripts and seed branches.

`export_half` exports every session of a half once, subagents included. `write_summary` turns those
exports into the half's `run-summary.md` and `run-data.json`, and `commit_transcripts` commits the
top-level sessions' transcripts on the branch of the directory each ran in. The other functions
write the seed: they fetch a recorded half's branches, keep the runs table on `main` current and
rebuild `main` from a finished run.

`run-data.json` holds the run's start and end, one entry per session (its id, parent, role, title,
start, end, tokens and cost) and the coordinator events the plans received (`HOLD ARMED`, `CHANNEL OPEN`, `RESOLVED` and the
coordinator's `PAIR RESOLVED`), each with its time and pair. `toy/report.py` reads it for the
run timelines and the cost by top-level session. Times are milliseconds since the epoch.
"""

import json
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from service import export_session, session_created, sessions_in
from settings import PLANS, category_cost, cost_rates, rates_off_peak, settings, token_categories

WORKFLOW = Path(__file__).resolve().parents[1]
PUBLIC_README = WORKFLOW / "toy" / "public-readme.md"


def model_name(model=None):
    """Return a toy model name with the provider and variant removed."""
    raw = settings()["model"] if model is None else model
    core = raw.split("#", 1)[0]
    return core.split("/", 1)[1] if "/" in core else core


def pair_name(number, model=None):
    """Return the pair run name for a number and model."""
    return f"rt-{model_name(model)}-{number:03d}"


def baseline_name(number=1, model=None):
    """Return the baseline run name for a number and model."""
    return f"rt-baseline-{model_name(model)}-{number:03d}"


def parse_run_name(name):
    """Return the kind, model and number of a run name, or None for another name."""
    baseline = re.match(r"^rt-baseline-(.+)-(\d+)$", name)
    if baseline:
        return ("baseline", baseline.group(1), int(baseline.group(2)))
    pair = re.match(r"^rt-(.+)-(\d+)$", name)
    if pair:
        return ("pair", pair.group(1), int(pair.group(2)))
    return None


def parse_run_branch(branch):
    """Return the run name, kind, model, number and half of one recorded run product branch.

    The half is `serial` or `parallel`, or None for a single run's `main` branch. Return None for
    another branch name.
    """
    parts = branch.split("/")
    if len(parts) == 2 and parts[1] == "main":
        half = None
    elif len(parts) == 3 and parts[1] in ("serial", "parallel") and parts[2] == "main":
        half = parts[1]
    else:
        return None
    parsed = parse_run_name(parts[0])
    if parsed is None:
        return None
    kind, model, number = parsed
    return (parts[0], kind, model, number, half)


# The coordinator messages a plan or the coordinator receives, by the line that opens them.
EVENT = re.compile(r"^(HOLD ARMED|CHANNEL OPEN|RESOLVED) \(pair ([^)\s]+)\)|^(PAIR RESOLVED): ([^,\s]+),")


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


# Sessions


def run_directories(root):
    """Every directory of a half that holds sessions: its root, its plan worktrees and its
    integration worktree. A baseline holds only its root."""
    directories = [root]
    workspace = root / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json"
    if workspace.is_file():
        integration = json.loads(workspace.read_text(encoding="utf-8"))["integration"]
        directories += [root / plan for plan in PLANS if (root / plan).is_dir()]
        directories.append(root / integration)
    return directories


def export_half(root, directories, recorded, since=None):
    """Export every session in a half's directories, each once.

    `directories` are the half's session directories, as `run_directories` lists them. `recorded`
    maps the driver's keys, such as `hotfix`, to the sessions it started, and an export keeps that
    key. `since` is the run's start in milliseconds: a reused run path still lists sessions from an
    earlier attempt, so only sessions created at or after the start are added. Returns one entry per
    session with its key, its directory, the export text and the parsed export.
    """
    keys = {session: key for key, session in recorded.items()}
    found = {session: None for session in recorded.values()}
    # The workflow plugin opens the coordinator in the half's root, and the subagents of every role
    # run in the role's directory; all of them belong to the half.
    for directory in directories:
        for session in sessions_in(directory):
            stamp = session_created(session)
            if session["id"] in found or (since is not None and (stamp is None or stamp < since)):
                continue
            found[session["id"]] = directory
    exports = []
    for session, directory in found.items():
        text = export_session(session)
        exports.append({
            "key": keys.get(session, f"session {session}"),
            "directory": directory,
            "text": text,
            "data": json.loads(text),
        })
    return exports


# Summary and run data


def wall_clock(milliseconds):
    seconds = round(milliseconds / 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours}h {minutes}m {seconds}s"


def summary_model(infos):
    """The one model the summary's sessions report, ignoring children that inherit it."""
    models, owners = {}, {}
    for info in infos:
        model = info.get("model") or {}
        if model.get("providerID") and model.get("id"):
            name = f"{model['providerID']}/{model['id']}"
            models[name] = model
            owners.setdefault(name, []).append(info.get("title") or info.get("id"))
    if len(models) != 1:
        detail = "; ".join(f"{name} in {', '.join(sorted(set(owners[name])))}" for name in sorted(models))
        raise SystemExit(
            f"the summary needs one model for all its sessions; it found {detail or 'no model'}. "
            "Start every session of the run on the model configured in toy/toy.json."
        )
    return next(iter(models.values()))


def session_end(info):
    """The session's idle time, else its updated time; a session with neither fails loudly."""
    times = info.get("time") or {}
    if times.get("idle") is not None:
        return times["idle"]
    if times.get("updated") is not None:
        return times["updated"]
    raise SystemExit(f"session {info.get('id')} has neither an idle nor an updated time")


def cost_note():
    """The summary's line on how the cost is priced."""
    note = "Cost uses the four configured rates of the run's model. Uncached write includes reasoning."
    if rates_off_peak():
        note += " Those rates are the configured off-peak rates. A peak-hour run costs twice them."
    return note


def render_summary(name, infos, started, ended, end_label, clock_label, stall=None, baseline=False):
    """Build a run summary from its sessions and the configured token rates."""
    model = summary_model(infos)
    rates = cost_rates(model)
    model_label = f"{model['providerID']}/{model['id']}"
    if model.get("variant"):
        model_label += f"#{model['variant']}"
    categories = [token_categories(info["tokens"]) for info in infos]
    uncached_read = sum(item["uncached_read"] for item in categories)
    cached_read = sum(item["cached_read"] for item in categories)
    uncached_write = sum(item["uncached_write"] for item in categories)
    cached_write = sum(item["cached_write"] for item in categories)
    cost = sum(category_cost(item, rates) for item in categories)
    rows = [
        "# Run summary",
        "",
        f"Run: `{name}`",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Model | {model_label} |",
        f"| Started | {datetime.fromtimestamp(started / 1000).astimezone().isoformat(timespec='seconds')} |",
        f"| {end_label} | {datetime.fromtimestamp(ended / 1000).astimezone().isoformat(timespec='seconds')} |",
        f"| {clock_label} | {wall_clock(ended - started)} |",
        f"| Sessions | {len(infos)} |",
        f"| Uncached read tokens | {uncached_read} |",
        f"| Cached read tokens | {cached_read} |",
        f"| Uncached write tokens | {uncached_write} |",
        f"| Cached write tokens | {cached_write} |",
        f"| Cost | ${cost:.4f} |",
        "",
        "| Session | Role | Uncached read | Cached read | Uncached write | Cached write | Cost |",
        "|---|---|---|---|---|---|---|",
    ]
    for info, tokens in sorted(
        zip(infos, categories), key=lambda pair: pair[0]["time"]["created"]
    ):
        rows.append(
            f"| {info['title']} | {session_role(info) or ''} | {tokens['uncached_read']} | {tokens['cached_read']} | "
            f"{tokens['uncached_write']} | {tokens['cached_write']} | "
            f"${category_cost(tokens, rates):.4f} |"
        )
    if stall:
        rows += [
            "",
            f"Stalled: `{stall['half']}` half at `{stall['key']}` (session {stall['session']}). "
            f"Reason: {stall['reason']}.",
            "",
            "```text",
            stall["last_message"],
            "```",
        ]
    elif baseline:
        rows += ["", "The summary covers the baseline session, through completion."]
    else:
        rows += ["", "The summary covers this half's plans, releases, coordinator and documentation hotfix."]
    rows += ["", cost_note()]
    return "\n".join(rows) + "\n"


def top_session(session, by_id):
    """Return the record at the top of a session parent chain in `by_id`.

    A parent id with no record in the map ends the walk at the highest reachable record. The
    walk stops when a session id repeats.
    """
    seen = set()
    current = session
    while current.get("parent") in by_id and current["id"] not in seen:
        seen.add(current["id"])
        current = by_id[current["parent"]]
    return current


def session_role(info):
    """The workflow role the plugin records on a session, or else the session's agent."""
    return (info.get("metadata") or {}).get("workflowRole") or info.get("agent")


def message_text(message):
    return message.get("text") or "\n".join(
        part.get("text", "") for part in message.get("content") or [] if part.get("type") == "text"
    )


def run_data(exports, started, ended):
    """Build `run-data.json` from a half's exports: the clock, one entry per session and the
    coordinator events."""
    infos = [entry["data"]["info"] for entry in exports]
    rates = cost_rates(summary_model(infos))
    sessions, events = [], []
    for entry in exports:
        info = entry["data"]["info"]
        counts = token_categories(info["tokens"])
        sessions.append({
            "id": info["id"],
            "parent": info.get("parentID"),
            "role": session_role(info),
            "title": info["title"],
            "created": info["time"]["created"],
            "ended": session_end(info),
            "tokens": counts,
            "cost": round(category_cost(counts, rates), 6),
        })
        for message in entry["data"]["messages"]:
            if message.get("type") != "user":
                continue
            match = EVENT.match(message_text(message))
            if match:
                events.append({
                    "at": message["time"]["created"],
                    "session": info["id"],
                    "kind": (match.group(1) or match.group(3)).lower(),
                    "pair": match.group(2) or match.group(4),
                })
    return {
        "started": started,
        "ended": ended,
        "sessions": sorted(sessions, key=lambda item: item["created"]),
        "events": sorted(events, key=lambda item: item["at"]),
    }


def write_summary(root, recorded, started=None, ended=None, stall=None, exports=None, name=None):
    """Write a half's `run-summary.md` and `run-data.json` and return its session exports.

    `recorded` maps the driver's keys to its sessions. `started` and `ended` are the run's clock in
    milliseconds. The half computes its own when the caller gives none. An `ended` value overrides
    the endpoint-derived end. Without an `ended` value, the summary derives its end from the
    endpoint session. `stall` names the stalled half, its session and its last message. `exports`
    optionally supplies the session exports to summarize in place of an export of the half. `name`
    optionally labels the run in the summary in place of the root folder name.
    """
    if exports is None:
        exports = export_half(root, run_directories(root), recorded, since=started)
    infos = [(entry["key"], entry["data"]["info"]) for entry in exports]
    if not infos:
        raise SystemExit(f"{root} has no tracked session to summarize")
    baseline = not (root / "AGENT-INSTRUCTIONS").is_dir()
    if started is None:
        started = min(info["time"]["created"] for _, info in infos)
    if stall is not None:
        end_label = "Stall"
        clock_label = "Wall clock to the stall"
        if ended is None:
            ended = stall.get("at") or max(session_end(info) for _, info in infos)
    else:
        endpoint = "baseline" if baseline else "hotfix"
        matching = [info for key, info in infos if key == endpoint]
        if ended is None:
            if not matching:
                raise SystemExit(f"{root} has no {endpoint} session to end the summary")
            ended = max(session_end(info) for info in matching)
        end_label = "Completed" if baseline else "Hotfix complete"
        clock_label = "Wall clock to completion" if baseline else "Wall clock to the hotfix"
    text = render_summary(
        root.name if name is None else name,
        [info for _, info in infos],
        started,
        ended,
        end_label,
        clock_label,
        stall=stall,
        baseline=baseline,
    )
    target = root / "AGENT-INSTRUCTIONS" if (root / "AGENT-INSTRUCTIONS").is_dir() else root
    target.mkdir(parents=True, exist_ok=True)
    (target / "run-summary.md").write_text(text, encoding="utf-8")
    data = run_data(exports, started, ended)
    (target / "run-data.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {target / 'run-summary.md'} and {target / 'run-data.json'}")
    return exports


def transcript_slug(title):
    """Return the transcript file slug for one session title."""
    return re.sub(r"[^a-z0-9]+", "-", (title or "session").lower()).strip("-") or "session"


def write_transcripts(folder, exports):
    """Write each top-level session transcript in `exports` into the folder's `transcripts/`."""
    folder = Path(folder)
    for entry in exports:
        info = (entry.get("data") or {}).get("info") or {}
        if info.get("parentID"):
            continue
        transcripts = folder / "transcripts"
        transcripts.mkdir(parents=True, exist_ok=True)
        slug = transcript_slug(info.get("title"))
        (transcripts / f"{slug}-{info.get('id')}.json").write_text(entry["text"], encoding="utf-8")


def commit_transcripts(root, exports, branches):
    """Commit each top-level session's transcript on the branch its directory belongs to.

    A half's root sessions, the coordinator among them, go to its integration branch, and a plan
    worktree's sessions to that plan's branch. A baseline's go to its own `transcripts/`, which the
    baseline's recording commits.
    """
    workspace = root / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json"
    integration = json.loads(workspace.read_text(encoding="utf-8"))["integration"] if workspace.is_file() else None
    for entry in exports:
        info = entry["data"]["info"]
        if info.get("parentID"):
            continue
        raw_directory = entry["directory"] or (info.get("location") or {}).get("directory")
        if not raw_directory:
            raise SystemExit(f"session {info.get('id')} has no directory to record its transcript in")
        directory = Path(raw_directory)
        target = root / integration if integration and directory.resolve() == root.resolve() else directory
        write_transcripts(target, [entry])
    if integration is None:
        return
    for branch in branches:
        worktree = root / branch
        if (worktree / "transcripts").is_dir():
            git("add", "transcripts", cwd=worktree)
            if git("status", "--porcelain", "--", "transcripts", cwd=worktree).strip():
                git("commit", "-q", "-m", "Record the run's session transcripts", "--", "transcripts", cwd=worktree)


# The seed


def recorded_runs(seed, model=None):
    """Return the pair run numbers recorded for one model."""
    wanted = model_name(model)
    numbers = set()
    for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split():
        parsed = parse_run_name(name.split("/")[0])
        if parsed and parsed[0] == "pair" and parsed[1] == wanted:
            numbers.add(parsed[2])
    return numbers


def seed_refs(seed):
    """Every branch ref in the seed, by its short name."""
    return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split())


def checked_out(seed, branch):
    """Report whether an existing worktree of the seed has this branch checked out."""
    return f"branch refs/heads/{branch}" in git("worktree", "list", "--porcelain", cwd=seed).splitlines()


def runs_table(seed, repo):
    """The markdown table of every recorded run, the baseline first, linked to its code and README."""
    refs = seed_refs(seed)
    rows = ["| Run | Code | The run's README |", "|---|---|---|"]
    baseline = baseline_name()
    if f"{baseline}/main" in refs:
        rows.append(f"| {baseline} | [{baseline}/main]({repo}/tree/{baseline}/main) | [README]({repo}/blob/{baseline}/main/README.md) |")
    for number in sorted(recorded_runs(seed)):
        name = pair_name(number)
        if f"{name}/parallel/main" in refs:
            code = f"[serial]({repo}/tree/{name}/serial/main) and [parallel]({repo}/tree/{name}/parallel/main)"
            readme = f"{name}/parallel/main"
        else:
            code = f"[{name}/main]({repo}/tree/{name}/main)"
            readme = f"{name}/main"
        rows.append(f"| {name} | {code} | [README]({repo}/blob/{readme}/README.md) |")
    return "\n".join(rows)


def commit_main(seed, source, change, message):
    """Apply `change` in a worktree of `source` and point the seed's `main` at the committed result."""
    if checked_out(seed, "main"):
        raise SystemExit("the seed has `main` checked out; check out `seed/main` before recording a run")
    worktree = Path(tempfile.mkdtemp(prefix="toy-main-"))
    added = False
    try:
        try:
            git("worktree", "add", "-q", "--detach", str(worktree), source, cwd=seed)
        except subprocess.CalledProcessError as error:
            raise SystemExit(f"could not read {source} in the seed: {error.stderr.strip()}")
        added = True
        change(worktree)
        if git("status", "--porcelain", cwd=worktree).strip():
            git("commit", "-q", "-m", message, cwd=worktree)
        published = git("rev-parse", "HEAD", cwd=worktree).strip()
    finally:
        if added:
            subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=seed, capture_output=True, text=True)
        shutil.rmtree(worktree, ignore_errors=True)
    git("update-ref", "refs/heads/main", published, cwd=seed)


def public_readme(seed):
    """The published README with the current runs table in place of its placeholder."""
    if not PUBLIC_README.is_file():
        raise SystemExit(f"{PUBLIC_README} is missing")
    return PUBLIC_README.read_text(encoding="utf-8").replace("<!-- runs -->", runs_table(seed, settings()["public_repo"]))


def publish_main(seed, run_branch):
    """Rebuild the seed's `main` from a finished run: its code, the public README and README-RUN.md."""
    readme = public_readme(seed)

    def change(worktree):
        current = worktree / "README.md"
        if not current.is_file():
            raise SystemExit(f"{run_branch} has no README.md to rename")
        current.rename(worktree / "README-RUN.md")
        (worktree / "README.md").write_text(readme, encoding="utf-8")
        git("add", "-A", cwd=worktree)

    commit_main(seed, run_branch, change, "Present the repository and the latest run")


def refresh_main_readme(seed):
    """List every recorded run in the seed's published README on `main`, without touching its code."""
    readme = public_readme(seed)

    def change(worktree):
        (worktree / "README.md").write_text(readme, encoding="utf-8")
        git("add", "README.md", cwd=worktree)

    commit_main(seed, "main", change, "List the recorded runs")


def record_half(half, prefix, exports, config):
    """Commit one half's transcripts and workflow root and fetch them into the seed under `prefix`."""
    commit_transcripts(half, exports, config["branches"])
    # Plan files, the summary and the run data written after the last finished round are recorded too.
    git("add", "-A", cwd=half)
    if git("status", "--porcelain", cwd=half).strip():
        git("commit", "-q", "-m", "Record the end of the run", cwd=half)
    git(
        "fetch",
        "-q",
        "--no-tags",
        str(half / "project.git"),
        *(f"refs/heads/{branch}:refs/heads/{prefix}/{branch}" for branch in config["branches"]),
        cwd=config["seed"],
    )
    root_branch = git("symbolic-ref", "--short", "HEAD", cwd=half).strip()
    git("fetch", "-q", "--no-tags", str(half), f"refs/heads/{root_branch}:refs/heads/{prefix}/workflow", cwd=config["seed"])


def record_baseline(baseline, exports, config):
    """Commit the baseline's transcripts, summary and run data, record it under the baseline
    run name's `main` branch, and list it in the seed's published README."""
    seed = config["seed"]
    commit_transcripts(baseline, exports, [])
    # The checkout ignores the summary, the run data and the runtime state; the record keeps them.
    git("add", "-f", "transcripts", "run-summary.md", "run-data.json", cwd=baseline)
    if git("status", "--porcelain", cwd=baseline).strip():
        git("commit", "-q", "-m", "Record the end of the baseline", cwd=baseline)
    root_branch = git("symbolic-ref", "--short", "HEAD", cwd=baseline).strip()
    git("fetch", "-q", "--no-tags", str(baseline), f"+refs/heads/{root_branch}:refs/heads/{baseline_name()}/main", cwd=seed)
    refresh_main_readme(seed)
