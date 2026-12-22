"""Record a finished toy run: its sessions, summary, run data, transcripts and seed branches.

`export_half` exports every session of a half once, subagents included. `write_summary` turns those
exports into the half's `run-summary.md` and `run-data.json`, and `commit_transcripts` commits the
top-level sessions' transcripts on the branch of the directory each ran in. The other functions
write the seed: they fetch a recorded half's branches, refresh the runs table on the seed's
integration branch, and rebuild that branch from a finished run without a `transcripts/` directory.

`run-data.json` holds the run's start and end, its toy, condition, model and completion, one entry
per session (its id, parent, role, title, start, end, tokens and cost) and the coordinator events
the plans received (`HOLD ARMED`, `CHANNEL OPEN`, `RESOLVED` and the coordinator's `PAIR RESOLVED`),
each with its time and pair. `toy/report.py` reads it for the run timelines and the cost by
top-level session. Times are milliseconds since the epoch.
"""

import json
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from service import export_session, session_created, sessions_in
from settings import HALVES, category_cost, cost_rates, projects, rates_off_peak, settings, token_categories

WORKFLOW = Path(__file__).resolve().parents[1]


def model_name(model=None):
    """Return a toy model name with the provider and variant removed.

    A model id with several slash-separated parts keeps only its last part.
    """
    raw = settings()["model"] if model is None else model
    core = raw.split("#", 1)[0]
    return core.rsplit("/", 1)[-1]


def pair_name(number, project, model=None):
    """Return the pair run name for a number, a project and a model."""
    return f"{project['prefix']}-{model_name(model or project['model'])}-{number:03d}"


def baseline_name(number, project, model=None):
    """Return the baseline run name for a number, a project and a model."""
    return f"{project['prefix']}-baseline-{model_name(model or project['model'])}-{number:03d}"


def parse_run_name(name, registry):
    """Return the kind, model leaf, number and toy id of a run name, or None for another name.

    `registry` maps each toy id to its resolved project entry.
    """
    for toy_id, project in registry.items():
        prefix = re.escape(project["prefix"])
        baseline = re.match(rf"^{prefix}-baseline-(.+)-(\d+)$", name)
        if baseline:
            return ("baseline", baseline.group(1), int(baseline.group(2)), toy_id)
        pair = re.match(rf"^{prefix}-(.+)-(\d+)$", name)
        if pair:
            return ("pair", pair.group(1), int(pair.group(2)), toy_id)
    return None


def parse_run_branch(branch, registry):
    """Return the run name, kind, model leaf, number, half and toy id of one recorded run product branch.

    The forms are `<run>/main` for a single run or a pair's bare main branch,
    `<pair>/<serial|parallel>/main` for a pair half, and `<pair>/baseline/main` for a pair's baseline
    branch, whose run name is that pair's baseline run name. The half is the half name, or None for
    a bare `main` branch. Return None for another branch name. `registry` maps each toy id to its
    resolved project entry.
    """
    parts = branch.split("/")
    if len(parts) == 2 and parts[1] == "main":
        half = None
    elif len(parts) == 3 and parts[1] in HALVES and parts[2] == "main":
        half = parts[1]
    elif len(parts) == 3 and parts[1] == "baseline" and parts[2] == "main":
        parsed_pair = parse_run_name(parts[0], registry)
        if parsed_pair is None or parsed_pair[0] != "pair":
            return None
        _kind, model, number, toy_id = parsed_pair
        run_name = f"{registry[toy_id]['prefix']}-baseline-{model}-{number:03d}"
        return (run_name, "baseline", model, number, "baseline", toy_id)
    else:
        return None
    parsed = parse_run_name(parts[0], registry)
    if parsed is None:
        return None
    kind, model, number, toy_id = parsed
    return (parts[0], kind, model, number, half, toy_id)


# The coordinator messages a plan or the coordinator receives, by the line that opens them.
EVENT = re.compile(r"^(HOLD ARMED|CHANNEL OPEN|RESOLVED) \(pair ([^)\s]+)\)|^(PAIR RESOLVED): ([^,\s]+),")


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


# Sessions


def run_directories(root, project):
    """Every directory of a half that holds sessions: its root, its plan worktrees and its
    integration worktree. A baseline holds only its root."""
    directories = [root]
    workspace = root / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json"
    if workspace.is_file():
        integration = json.loads(workspace.read_text(encoding="utf-8"))["integration"]
        directories += [root / plan for plan in project["plans"] if (root / plan).is_dir()]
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
            "Start every session of the run on the model configured for its project in toy/projects.json."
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


def run_data(exports, started, ended, project, condition, stall=None, completion=None):
    """Build `run-data.json` from a half's exports: the clock, the toy, condition, model and
    completion, one entry per session and the coordinator events.

    `condition` is `serial`, `parallel` or `baseline`. The completion is complete by default, the
    stall record when one is given, and an explicit `completion` value in place of both.
    """
    infos = [entry["data"]["info"] for entry in exports]
    summary = summary_model(infos)
    rates = cost_rates(summary)
    model_label = f"{summary['providerID']}/{summary['id']}"
    if summary.get("variant"):
        model_label += f"#{summary['variant']}"
    if completion is not None:
        recorded_completion = completion
    elif stall is not None:
        recorded_completion = {"status": "stalled", "half": stall["half"], "key": stall["key"], "reason": stall["reason"]}
    else:
        recorded_completion = {"status": "complete"}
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
        "toy": project["id"],
        "condition": condition,
        "model": model_label,
        "completion": recorded_completion,
        "sessions": sorted(sessions, key=lambda item: item["created"]),
        "events": sorted(events, key=lambda item: item["at"]),
    }


def write_summary(root, recorded, started=None, ended=None, stall=None, exports=None, name=None, project=None, condition=None, completion=None):
    """Write a half's `run-summary.md` and `run-data.json` and return its session exports.

    `recorded` maps the driver's keys to its sessions. `started` and `ended` are the run's clock in
    milliseconds. The half computes its own when the caller gives none. An explicit `ended` value
    overrides the endpoint-derived end and the stall end. Without an `ended` value, the end is
    `stall["at"]` or the maximum session end when `stall` is given, and otherwise the maximum end of
    the `baseline` or `hotfix` endpoint session. `stall` names the stalled half, its session and its
    last message. `completion` records an explicit completion object in place of the default complete
    status and the stall record. `exports` optionally supplies the session exports to summarize in
    place of an export of the half. `name` optionally labels the run in the summary in place of the
    root folder name. `project` and `condition` name the toy and the condition the run data records.
    A missing project reads the default project. A missing condition reads as baseline for a
    baseline root and as the root folder name for a half.
    """
    if project is None:
        project = settings()
    if exports is None:
        exports = export_half(root, run_directories(root, project), recorded, since=started)
    infos = [(entry["key"], entry["data"]["info"]) for entry in exports]
    if not infos:
        raise SystemExit(f"{root} has no tracked session to summarize")
    baseline = not (root / "AGENT-INSTRUCTIONS").is_dir()
    if condition is None:
        condition = "baseline" if baseline else root.name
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
    data = run_data(exports, started, ended, project, condition, stall=stall, completion=completion)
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


def recorded_runs(seed, project, model=None):
    """Return the pair run numbers recorded for one project and model."""
    wanted = model_name(model or project["model"])
    registry = {project["id"]: project}
    numbers = set()
    for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split():
        parsed = parse_run_branch(name, registry)
        if parsed and parsed[1] == "pair" and parsed[2] == wanted:
            numbers.add(parsed[3])
    return numbers


def next_baseline_number(seed, project):
    """Return one more than the highest recorded baseline number for a project's model, or 1 when none."""
    wanted = model_name(project["model"])
    registry = {project["id"]: project}
    numbers = set()
    for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split():
        parsed = parse_run_name(name.split("/")[0], registry)
        if parsed and parsed[0] == "baseline" and parsed[1] == wanted:
            numbers.add(parsed[2])
    return max(numbers, default=0) + 1


def seed_refs(seed):
    """Every branch ref in the seed, by its short name."""
    return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split())


def checked_out(seed, branch):
    """Report whether an existing worktree of the seed has this branch checked out."""
    return f"branch refs/heads/{branch}" in git("worktree", "list", "--porcelain", cwd=seed).splitlines()


def runs_table(seed, repo, project, registry):
    """Return the markdown table of every recorded run of one project, standalone baselines first,
    linked to code and README.

    Standalone baseline rows sort by model leaf and number, and the toy run rows sort the same way
    after them. A toy run with a `<run>/baseline/main` branch links that baseline in its code
    column. The code column links each `<run>/<half>/main` branch that exists, in the order
    baseline, serial and parallel. A toy run with its published half recorded points its README
    column at that half's README. Another toy run links its bare `main` branch when it has no
    recorded half, as a single run records it.
    """
    refs = seed_refs(seed)
    baselines, pairs = {}, {}
    for ref in refs:
        parsed = parse_run_name(ref.split("/")[0], registry)
        if parsed is None or parsed[3] != project["id"]:
            continue
        kind, model, number, _toy = parsed
        if kind == "baseline" and f"{ref.split('/')[0]}/main" == ref:
            baselines[ref.split("/")[0]] = (model, number)
        elif kind == "pair":
            pairs[ref.split("/")[0]] = (model, number)
    rows = ["| Run | Code | The run's README |", "|---|---|---|"]
    for name in sorted(baselines, key=lambda item: baselines[item]):
        rows.append(f"| {name} | [{name}/main]({repo}/tree/{name}/main) | [README]({repo}/blob/{name}/main/README.md) |")
    for name in sorted(pairs, key=lambda item: pairs[item]):
        code = []
        if f"{name}/baseline/main" in refs:
            code.append(f"[baseline]({repo}/tree/{name}/baseline/main)")
        shared = [half for half in HALVES if f"{name}/{half}/main" in refs]
        code += [f"[{half}]({repo}/tree/{name}/{half}/main)" for half in shared]
        published = f"{name}/{project['published_half']}/main"
        if published in refs:
            readme = published
        else:
            if not shared:
                code.append(f"[{name}/main]({repo}/tree/{name}/main)")
            readme = f"{name}/main"
        links = code[0] if len(code) == 1 else f"{', '.join(code[:-1])} and {code[-1]}"
        rows.append(f"| {name} | {links} | [README]({repo}/blob/{readme}/README.md) |")
    return "\n".join(rows)


def commit_main(seed, source, change, message, target="main"):
    """Apply `change` in a worktree of `source` and point the seed's `target` branch at the result."""
    if checked_out(seed, target):
        raise SystemExit(f"the seed has `{target}` checked out; check out `seed/{target}` before recording a run")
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
    git("update-ref", f"refs/heads/{target}", published, cwd=seed)


def public_readme(seed, project):
    """Return the project's published README template with its runs table in place of the placeholder."""
    path = project["public_readme"]
    if not Path(path).is_file():
        raise SystemExit(f"{path} is missing")
    registry = projects()["projects"]
    return Path(path).read_text(encoding="utf-8").replace(
        "<!-- runs -->", runs_table(seed, project["public_repo"], project, registry)
    )


def remove_transcripts(worktree):
    """Remove the worktree's `transcripts/` directory when it has one."""
    transcripts = worktree / "transcripts"
    if transcripts.is_dir():
        shutil.rmtree(transcripts)


def publish_main(seed, run_branch, project):
    """Rebuild the seed's integration branch from a finished run.

    The run's README.md is renamed to README-RUN.md, the project's public README template with
    the runs table is written as README.md, and the published tree carries no `transcripts/`
    directory.
    """
    readme = public_readme(seed, project)

    def change(worktree):
        current = worktree / "README.md"
        if not current.is_file():
            raise SystemExit(f"{run_branch} has no README.md to rename")
        current.rename(worktree / "README-RUN.md")
        (worktree / "README.md").write_text(readme, encoding="utf-8")
        remove_transcripts(worktree)
        git("add", "-A", cwd=worktree)

    commit_main(seed, run_branch, change, "Present the repository and the latest run", target=project["integration"])


def refresh_main_readme(seed, project):
    """Refresh the seed's published README on its integration branch and remove `transcripts/`.

    The README lists every recorded run, and no code file changes.
    """
    readme = public_readme(seed, project)

    def change(worktree):
        (worktree / "README.md").write_text(readme, encoding="utf-8")
        remove_transcripts(worktree)
        git("add", "-A", cwd=worktree)

    commit_main(seed, project["integration"], change, "List the recorded runs", target=project["integration"])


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


def record_baseline(baseline, exports, project, number):
    """Commit the baseline's transcripts, summary and run data and record it under its numbered
    baseline run name's `main` branch.

    Recording also refreshes the seed's published README on the integration branch so its runs
    table lists the baseline rows first.
    """
    seed = project["seed"]
    commit_transcripts(baseline, exports, [])
    # The checkout ignores the summary, the run data and the runtime state; the record keeps them.
    git("add", "-f", "transcripts", "run-summary.md", "run-data.json", cwd=baseline)
    if git("status", "--porcelain", cwd=baseline).strip():
        git("commit", "-q", "-m", "Record the end of the baseline", cwd=baseline)
    root_branch = git("symbolic-ref", "--short", "HEAD", cwd=baseline).strip()
    name = baseline_name(number, project)
    git("fetch", "-q", "--no-tags", str(baseline), f"+refs/heads/{root_branch}:refs/heads/{name}/main", cwd=seed)
    refresh_main_readme(seed, project)
