"""Create, drive, summarize and record test runs of the toy projects.

Usage:
    python toy/run.py [--project <id>] new
    python toy/run.py [--project <id>] <n>
    python toy/run.py [--project <id>] baseline
    python toy/run.py [--project <id>] discard <n>
    python toy/run.py [--project <id>] discard baseline

Every verb takes one optional leading `--project <id>` that selects a project from
`toy/projects.json`. With no flag, the configured default project runs.

A run is a pair of workspaces, `<prefix>-<model>-<n>/serial` and `<prefix>-<model>-<n>/parallel`,
laid out as `setup/setup-workspace.py` describes. The project's seed repository holds the
starting state on `seed/` branches (one per project branch, plus `seed/workflow`), a record of
every finished run, and `main` as the published view of a finished pair run's published half.
Every project publishes its `public_readme` template with its runs table as `README.md` beside
the run's own README as `README-RUN.md`.
`toy/projects.example.json` shows the projects file with placeholder values, and
`toy/toy.example.json` shows the global settings file.

`new` creates the next numbered pair beside the seed, never from another run. Each half is a
workspace with its own root, `project.git`, one worktree per project branch and `opencode.json`.
The root of each half is a clone of only `seed/workflow`, named `workflow`, and `project.git`
receives only the project branches from `seed/`, so no earlier run is reachable from inside a half.
Both lose their link to the seed. Each half's `opencode.json` denies file access outside that half
except the shared instruction text and the scratch directory, and its policies hard-deny edits to the
shared instruction tree after agent rules. Pair creation and resume verify the browser plugin's
Playwright module and Chromium resolve from this worktree and install its declared dependencies
when they do not, before any session starts. When the global OpenCode
configuration already loads this repository's plugins, a half uses them as loaded. Otherwise its
`opencode.json` loads them and denies the globally loaded copies named in `denied_plugins`.

After both halves exist, the command disposes the service's cached locations of each half and waits
for their `plan` and `release` commands before starting any session, so a run path reused after a
discard boots with the workspace registered. It then drives both halves in the same minute, writes
each half's `run-summary.md` and `run-data.json`, and records the run: the seed fetches each half's
project branches and its root as `<prefix>-<model>-<n>/<half>/<branch>` and
`<prefix>-<model>-<n>/<half>/workflow`. The run gets one runs table row linking both halves, and
the seed's integration branch is rebuilt from the project's published half with the `public_readme` template as
`README.md` and that half's README as `README-RUN.md`. The parent folder is deleted. Nothing is
pushed. The driving lives in
`toy/drive.py`, which also drives each plan's user-test phase, and the recording in
`toy/record.py`, internal helpers. A person runs this command.

`<n>` resumes a stopped pair, drives whatever remains, writes any missing summary, records both
halves the same way, and deletes the folder.

`baseline` creates or resumes the plain baseline checkout: a clone of the seed's integration
branch with the project's baseline folder `AGENTS.md` and `plans.md` on top and a configuration
that loads none of this repository's plugins. It drives the single session, writes its summary,
archives it under `toy/raw/` like a pair half, and records it under its numbered baseline run
name's `main` branch. Recording refreshes the seed's published `README.md` on its integration
branch with the baseline rows first in the runs table. The folder is then deleted. The baseline
never becomes the code of the seed's integration branch, which keeps the code of the run the seed
publishes. A baseline session that is already complete
is finalized without a model turn.
The project's baseline folder is the rerunnable input.

`discard <n>` deletes a test pair and `discard baseline` a test baseline checkout without recording
either, so the next `new` reuses a discarded run number.
"""

import contextlib
import fcntl
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from drive import Run, drive_baseline, drive_pair, pair_complete, prepare_pair
from record import (
    baseline_name,
    git,
    next_baseline_number,
    pair_name,
    parse_run_name,
    publish_main,
    record_baseline,
    record_half,
    recorded_runs,
    run_directories,
    write_summary,
)
from service import active_sessions, api, interrupt, session_directory, sessions_in
from settings import GLOBAL_OPENCODE as GLOBAL_CONFIG, HALVES, settings

WORKFLOW = Path(__file__).resolve().parents[1]
SETUP = WORKFLOW / "setup" / "setup-workspace.py"
BINDINGS = WORKFLOW / "plugins" / "workflow" / "bindings.json"
# The plugins a run needs from this repository.
RUN_PLUGINS = ("workflow", "subagent-foreground", "coordinator", "browser")
# The browser plugin whose Playwright module and Chromium a pair run needs.
BROWSER_PLUGIN = WORKFLOW / "plugins" / "browser"
# Tools that spend money or reach the web. A policy denies each of them in every run, so no agent can call one.
PAID_TOOLS = ("websearch", "webfetch", "generate_*")


def paid_tool_policies():
    """Return the policy statements that hard-deny the paid and web tools."""
    return [{"action": "tool.use", "resource": f"{tool}:*", "effect": "deny"} for tool in PAID_TOOLS]
# The seed's start state sits on branches under this prefix, so no run writes it.
SEED_PREFIX = "seed/"
# Seconds a discard polls interrupted sessions before it refuses.
DISCARD_WAIT_S = 120
RAW = Path(__file__).resolve().parent / "raw"


def repo_plugin_paths():
    """Return the resolved paths of this repository's plugins the global configuration loads.

    An entry for the workflow plugin must carry the bindings option naming this repository's
    bindings file, because a run registers itself there.
    """
    if not GLOBAL_CONFIG.exists():
        return []
    root = (WORKFLOW / "plugins").resolve()
    paths = []
    for item in json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8")).get("plugins", []):
        package = item.get("package") if isinstance(item, dict) else item
        if not isinstance(package, str) or not package.startswith(("/", "~")):
            continue
        path = Path(package).expanduser().resolve()
        if path.parent != root:
            continue
        if path.name == "workflow":
            bindings = (item.get("options") or {}).get("bindings") if isinstance(item, dict) else None
            if not bindings or Path(bindings).expanduser().resolve() != BINDINGS.resolve():
                raise SystemExit(f"{GLOBAL_CONFIG} loads the workflow plugin without the bindings option {BINDINGS}")
        paths.append(path)
    return paths


def globally_loaded():
    """The run's plugins that the global OpenCode configuration already loads from this repository.

    Every entry must name this repository's own bindings file for the workflow plugin, because the
    run registers itself there.
    """
    return {path.name for path in repo_plugin_paths() if path.name in RUN_PLUGINS}


def run_config(run, denied, scratch):
    # A repository whose plugins the global configuration loads is tested as loaded: the run adds
    # and denies nothing. Otherwise the run loads this repository's plugins and denies the copies
    # the global configuration loads from elsewhere. Only some of them loaded globally is a
    # configuration this harness cannot test.
    loaded = globally_loaded()
    if loaded and loaded != set(RUN_PLUGINS):
        missing = ", ".join(sorted(set(RUN_PLUGINS) - loaded))
        raise SystemExit(f"{GLOBAL_CONFIG} loads only some of this repository's plugins; it lacks {missing}")
    plugins = WORKFLOW / "plugins"
    fence = [
        {"action": "tool.use", "resource": f"edit:{WORKFLOW}/instructions/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/BUILDING/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/PLANNING/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/SUBAGENTS/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/TOOLS/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/PUBLISHING/*", "effect": "deny"},
        {"action": "tool.use", "resource": f"edit:{run}/AGENT-INSTRUCTIONS/README.md", "effect": "deny"},
        *paid_tool_policies(),
    ]
    return {
        "$schema": "https://opencode.ai/config.json",
        "plugins": []
        if loaded
        else [
            {"package": str(plugins / "workflow"), "options": {"bindings": str(BINDINGS)}},
            {"package": str(plugins / "subagent-foreground")},
            {"package": str(plugins / "coordinator")},
            {"package": str(plugins / "browser")},
        ],
        "policies": ([{"action": "plugin.use", "resource": path, "effect": "deny"} for path in denied] if not loaded else []) + fence,
        # The last matching rule wins: deny everything outside the run, then allow the run itself,
        # the shared instruction text its links resolve to, and the shared scratch directory. The
        # policies hard-deny edits to the shared instruction tree after agent rules.
        "permissions": [
            {"action": "external_directory", "resource": "*", "effect": "deny"},
            {"action": "external_directory", "resource": f"{run}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{WORKFLOW / 'instructions'}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{scratch}/*", "effect": "allow"},
        ],
    }


def next_number(project):
    """Return the number of the next run the project's seed can record."""
    return max(recorded_runs(project["seed"], project), default=0) + 1


def ensure_idle(ignore, project, kind):
    """Refuse a new run while the project's runs directory holds another run of `kind` other than `ignore`.

    Only a run of the same kind (`pair` or `baseline`) blocks. A run of the other kind coexists.
    """
    runs = project["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    registry = {project["id"]: project}
    active = [
        entry.name
        for entry in runs.iterdir()
        if (parsed := parse_run_name(entry.name, registry)) is not None
        and parsed[0] == kind
        and entry.name != ignore
    ]
    if active:
        raise SystemExit(
            f"{runs} still holds a {kind} run, {', '.join(sorted(active))}; finish it with `run.py <n>` or "
            "`run.py baseline`, or delete it with `run.py discard <n>` or `run.py discard baseline`"
        )


def pair_session_ids(root, project):
    """Return the session ids the service lists in every directory of one run root."""
    ids = set()
    for directory in run_directories(root, project):
        ids |= {session["id"] for session in sessions_in(directory)}
    return ids


def active_run_sessions(project, kind):
    """Return the active session ids of runs of `kind` inside the project's runs folder.

    Each session directory resolves under the runs folder and its first path part is the run
    folder name. Only sessions of that run kind count.
    """
    runs = project["runs"]
    registry = {project["id"]: project}
    found = set()
    for session_id in active_sessions():
        info = (api("get", f"/api/session/{session_id}") or {}).get("data") or {}
        directory = session_directory(info)
        if not directory:
            continue
        try:
            relative = Path(directory).resolve().relative_to(runs.resolve())
        except ValueError:
            continue
        if not relative.parts:
            continue
        parsed = parse_run_name(relative.parts[0], registry)
        if parsed is None or parsed[0] != kind:
            continue
        found.add(session_id)
    return found


def answering_ports(ports):
    """Return the loopback ports among `ports` that answer a connection within two seconds."""
    answering = []
    for port in ports:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
        except OSError:
            continue
        answering.append(port)
    return answering


def check_ports(ports, purpose):
    """Stop naming the answering ports among `ports` and `purpose` when any port already answers."""
    answering = answering_ports(ports)
    if answering:
        joined = ", ".join(str(port) for port in answering)
        raise SystemExit(f"port {joined} already answers on 127.0.0.1; stop the server answering there before {purpose}.")


def stop_servers(root, project, names):
    """Stop `serve.py` listeners started from `root` and report any it cannot stop and any port that answers."""
    if project.get("test_kind") != "browser":
        return
    ports = [project["ports"][name] for name in names]
    root_path = Path(root).resolve()

    def alive(pid):
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        closing = stat.rfind(")")
        return closing != -1 and len(stat) > closing + 2 and stat[closing + 2] not in ("Z", "X")

    matched = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
            cwd = Path(os.readlink(f"/proc/{pid}/cwd")).resolve()
        except OSError:
            continue
        arguments = [part for part in raw.split(b"\0") if part]
        if not any(os.path.basename(part) == b"serve.py" for part in arguments):
            continue
        if not any(part == b"--port" or part.startswith(b"--port=") for part in arguments):
            continue
        if not cwd.is_relative_to(root_path):
            continue
        matched.append(pid)
    waiting = set()
    for pid in matched:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
        except PermissionError:
            print(f"{root}: could not stop serve.py PID {pid}")
            continue
        waiting.add(pid)
    deadline = time.monotonic() + 5
    while waiting and time.monotonic() < deadline:
        waiting = {pid for pid in waiting if alive(pid)}
        if waiting:
            time.sleep(0.05)
    for pid in sorted(waiting):
        print(f"{root}: could not stop serve.py PID {pid}")
    for port in answering_ports(ports):
        print(f"{root}: port {port} still answers on 127.0.0.1")


def baseline_agents_text(project, path):
    """Return the baseline `AGENTS.md` text at `path` with the baseline port written in.

    A browser project replaces the exact `<baseline port>` token with its configured baseline
    port. Other projects return the file text as it stands.
    """
    text = Path(path).read_text(encoding="utf-8")
    if project.get("test_kind") == "browser":
        text = text.replace("<baseline port>", str(project["ports"]["baseline"]))
    return text


@contextlib.contextmanager
def record_lock():
    """Hold the one record lock over the archive index update and the seed write.

    The lock file sits under `toy/raw/` as ignored runtime state. One run holds it at a time
    across both writes.
    """
    RAW.mkdir(parents=True, exist_ok=True)
    handle = (RAW / ".record-lock").open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def stop_run(roots, project):
    """Write the discard marker in each root and interrupt the run's active sessions until they stop.

    The wait interrupts only session ids of the roots and collects those ids again on every pass
    of the poll loop. Past `DISCARD_WAIT_S` seconds the wait fails and names the active session ids.
    """
    roots = list(roots)
    ids = set()
    for root in roots:
        marker = Path(root) / ".opencode" / "toy-discarded"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("", encoding="utf-8")
        ids |= pair_session_ids(root, project)
    started_at = time.monotonic()
    while True:
        for root in roots:
            ids |= pair_session_ids(root, project)
        targets = ids & active_sessions()
        if not targets:
            return
        for session_id in sorted(targets):
            interrupt(session_id)
            print(f"interrupted {session_id}")
        if time.monotonic() - started_at >= DISCARD_WAIT_S:
            raise SystemExit(
                f"discard refused: sessions {', '.join(sorted(targets))} are active "
                f"after {DISCARD_WAIT_S} seconds; the folder stays"
            )
        time.sleep(2)


def write_half_base_url(root, config):
    """Write the half serve address into one browser half's user test config.

    A cli project leaves every file untouched. A browser project takes the half from the root
    folder name and stops naming the half and `ports` when the half holds no configured port.
    """
    if config.get("test_kind") != "browser":
        return
    half = Path(root).name
    ports = config.get("ports") or {}
    if half not in ports:
        raise SystemExit(f"{root}: half {half!r} holds no configured port in projects ports")
    path = Path(root) / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["base_url"] = f"http://127.0.0.1:{ports[half]}/"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def create_half(root, config):
    """Create one workspace of a pair at `root` from the seed, without recording it there."""
    seed = config["seed"]
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.exists():
        raise SystemExit(f"{root} already exists")

    git("clone", "-q", "--single-branch", "--branch", f"{SEED_PREFIX}workflow", "--no-tags", str(seed), str(root))
    git("branch", "-m", "workflow", cwd=root)
    git("remote", "remove", "origin", cwd=root)
    project = root / "project.git"
    git("init", "-q", "--bare", "-b", config["branches"][0], str(project))
    git(
        "fetch",
        "-q",
        "--no-tags",
        str(seed),
        *(f"refs/heads/{SEED_PREFIX}{branch}:refs/heads/{branch}" for branch in config["branches"]),
        cwd=project,
    )
    for branch in config["branches"]:
        git("worktree", "add", "-q", f"../{branch}", branch, cwd=project)
    (root / "opencode.json").write_text(json.dumps(run_config(root, config["denied"], config["scratch"]), indent=2) + "\n", encoding="utf-8")

    setup = subprocess.run([sys.executable, str(SETUP), str(root)], capture_output=True, text=True)
    if setup.returncode != 0:
        raise SystemExit(f"workspace setup failed:\n{setup.stdout}{setup.stderr}")
    write_half_base_url(root, config)
    print(f"Created {root}.")
    return root


def create_pair(number, project):
    """Create the pair run folder's serial and parallel halves and return the parent folder."""
    runs = project["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    pair = runs / pair_name(number, project)
    if pair.exists():
        raise SystemExit(f"{pair} already exists")
    for half in HALVES:
        create_half(pair / half, project)
    prepare_pair(pair, project)
    print(f"Created {pair} (run {number}), a serial half and a parallel half.")
    return pair


def seed_preflight(project):
    """Check one project's seed workflow side through `toy/refresh_seed.py` and stop on a failure.

    The check runs with the project's model, test kind, integration branch, serial port when
    browser, locks and plans. A failure prints the check output and stops naming the seed, before
    anything is created.
    """
    arguments = [
        sys.executable,
        str(WORKFLOW / "toy" / "refresh_seed.py"),
        "--seed", str(project["seed"]),
        "--model", project["model"],
        "--test-kind", project["test_kind"],
        "--integration", project["integration"],
    ]
    if project["test_kind"] == "browser":
        arguments += ["--port", str(project["ports"]["serial"])]
    for lock in project["locks"]:
        arguments += ["--lock", lock]
    for plan in project["plans"]:
        arguments += ["--plan", plan]
    result = subprocess.run(arguments, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(
            f"the seed at {project['seed']} failed the refresh check; its workflow side is stale, "
            "so no run folder is created"
        )


def ensure_browser_dependencies():
    """Verify the browser plugin Playwright module and Chromium resolve, installing when they do not.

    The probe imports `playwright` from the browser plugin folder and requires the printed Chromium
    path to exist. A failed probe installs the plugin declared dependencies with
    `npm install --no-package-lock`, then Chromium with `npx playwright install chromium`, and
    probes again. A ready probe touches nothing.
    """
    probe = [
        "node",
        "--input-type=module",
        "-e",
        "import { chromium } from 'playwright'; process.stdout.write(chromium.executablePath())",
    ]

    def ready():
        result = subprocess.run(probe, cwd=BROWSER_PLUGIN, capture_output=True, text=True)
        printed = (result.stdout or "").strip()
        return result.returncode == 0 and bool(printed) and Path(printed).exists(), result

    ready_now, result = ready()
    if ready_now:
        return
    for step in (["npm", "install", "--no-package-lock"], ["npx", "playwright", "install", "chromium"]):
        result = subprocess.run(step, cwd=BROWSER_PLUGIN, capture_output=True, text=True)
        if result.returncode != 0:
            tail = ((result.stdout or "") + (result.stderr or "")).strip()[-1000:]
            raise SystemExit(f"browser dependency step `{' '.join(step)}` failed: {tail}")
    ready_now, result = ready()
    if not ready_now:
        tail = ((result.stdout or "") + (result.stderr or "")).strip()[-1000:]
        raise SystemExit(f"browser dependency probe still fails after install: {tail}")
    print("Installed the browser plugin dependencies (Playwright module and Chromium).")


def workflow_plugin_paths():
    """The plugin packages under this repository's `plugins/` that the global configuration loads."""
    return [str(path) for path in repo_plugin_paths()]


def baseline_run(project, number):
    """Create the plain baseline checkout from the seed's integration branch and return its folder.

    The folder holds the project, the baseline folder's `AGENTS.md` and `plans.md`, and a
    configuration that loads no plugin from this repository. A baseline folder that holds
    `opencode.json` is returned as it is, so the driver resumes it.
    """
    config = project
    runs = config["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    run = runs / baseline_name(number, project)
    if (run / "opencode.json").exists():
        return run
    if run.exists():
        raise SystemExit(f"{run} exists without a run configuration; remove it before starting the baseline")

    integration = project["integration"]
    git("clone", "-q", "--single-branch", "--branch", f"{SEED_PREFIX}{integration}", "--no-tags", str(config["seed"]), str(run))
    git("checkout", "-q", "-B", integration, cwd=run)
    git("remote", "remove", "origin", cwd=run)
    for name in ("AGENTS.md", "plans.md"):
        if name == "AGENTS.md":
            (run / name).write_text(baseline_agents_text(project, project["baseline_dir"] / name), encoding="utf-8")
        else:
            shutil.copyfile(project["baseline_dir"] / name, run / name)
    (run / "opencode.json").write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "plugins": [],
                "policies": [
                    {"action": "plugin.use", "resource": path, "effect": "deny"}
                    for path in sorted(set(workflow_plugin_paths()) | set(config["denied"]))
                ]
                + paid_tool_policies(),
                "permissions": [
                    {"action": "external_directory", "resource": "*", "effect": "deny"},
                    {"action": "external_directory", "resource": f"{run}/*", "effect": "allow"},
                    {"action": "external_directory", "resource": f"{config['scratch']}/*", "effect": "allow"},
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    exclude = run / ".git" / "info" / "exclude"
    text = exclude.read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"
    exclude.write_text(text + ".opencode/\nopencode.json\nrun-summary.md\nrun-data.json\n", encoding="utf-8")
    git("add", "AGENTS.md", "plans.md", cwd=run)
    git("commit", "-q", "-m", project["baseline_commit"], cwd=run)
    print(f"Created {run} from the seed's {integration} branch.")
    return run


def unregister(run):
    if not BINDINGS.exists():
        return
    config = json.loads(BINDINGS.read_text(encoding="utf-8"))
    config["workspaces"] = [entry for entry in config.get("workspaces", []) if entry != str(run)]
    BINDINGS.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def archive_run(name, exports_by_half, run_data_by_half, raw=None):
    """Write one run's session exports and run data under `toy/raw/` and rewrite the sessions index.

    `exports_by_half` maps each present half, serial, parallel or baseline, to its exports.
    `run_data_by_half` holds one run-data dict per present half. A half with no dict stops the
    archive naming the half, before anything is written. A second call for the same run replaces
    its index entries and overwrites the same files. `raw` optionally names the archive root in
    place of `toy/raw/`.
    """
    archive_root = RAW if raw is None else raw
    halves = [half for half in HALVES if half in exports_by_half]
    if "baseline" in exports_by_half:
        halves.append("baseline")
    for half in halves:
        if half not in run_data_by_half:
            raise SystemExit(f"archive refused: the {half} half of {name} has no run data; nothing was written")
    index_path = archive_root / "sessions-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else []
    for position, item in enumerate(index):
        if "run" not in item:
            raise SystemExit(
                f"archive refused: sessions-index.json entry {position} has no run field; nothing was written"
            )
    entries = []
    for half in halves:
        for entry in exports_by_half[half]:
            info_id = entry["data"]["info"]["id"]
            target = archive_root / "sessions" / half / f"{info_id}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(entry["text"], encoding="utf-8")
            entries.append({"run": name, "half": half, "id": info_id, "export": f"sessions/{half}/{info_id}.json"})
        copied = archive_root / name / half / "run-data.json"
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_text(json.dumps(run_data_by_half[half], indent=1) + "\n", encoding="utf-8")
    written = {(item["run"], item["half"], item["id"]) for item in entries}
    index = [item for item in index if (item["run"], item.get("half"), item.get("id")) not in written]
    index.extend(entries)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def record_pair(pair, result, project):
    """Write both summaries and run data, record both halves, publish the seed main when the pair
    did not stall, and delete the pair."""
    config = project
    exports, run_data_by_half = {}, {}
    for half in HALVES:
        ended = result["ended"] if result["stall"] else result["ends"][half]
        recorded = Run(pair / half, project).sessions
        exports[half] = write_summary(
            pair / half, recorded, started=result["started"], ended=ended, stall=result["stall"],
            project=project, condition=half,
        )
        run_data_by_half[half] = json.loads(
            (pair / half / "AGENT-INSTRUCTIONS" / "run-data.json").read_text(encoding="utf-8")
        )
    with record_lock():
        archive_run(pair.name, exports, run_data_by_half)
        for half in HALVES:
            record_half(pair / half, f"{pair.name}/{half}", exports[half], config)
        if not result["stall"]:
            publish_main(config["seed"], f"{pair.name}/{project['published_half']}/main", project)
        for half in HALVES:
            unregister(pair / half)
    stop_servers(pair, project, HALVES)
    shutil.rmtree(pair)


def drive_and_record(pair, project):
    """Drive a pair, record it and return the command's exit status."""
    if any((pair / half / ".opencode" / "toy-discarded").exists() for half in HALVES):
        print(f"{pair} was discarded; nothing was recorded.")
        return 1
    result = pair_complete(pair, project)
    if result is None:
        result = drive_pair(pair, project)
    if result.get("discarded"):
        print(f"{pair} was discarded; nothing was recorded.")
        return 1
    record_pair(pair, result, project)
    number = parse_run_name(pair.name, {project["id"]: project})[2]
    if result["stall"]:
        stall = result["stall"]
        print(
            f"The seed records run {number} as stalled at {stall['half']} {stall['key']} session "
            f"{stall['session']} ({stall['reason']}); {pair} is deleted. `main` is left unchanged."
        )
        return 1
    halves = " and ".join(f"{pair.name}/{half}/*" for half in HALVES)
    published = f", and `main` is rebuilt from {pair.name}/{project['published_half']}/main"
    print(f"The seed records run {number} as {halves}{published}; {pair} is deleted.")
    return 0


def new(project_id=None):
    """Create the next numbered pair run, drive it, record it and return its exit status.

    `project_id` selects a project from `toy/projects.json`, and None selects the default project.
    The command stops when the runs folder holds another pair run folder, when a pair session is
    active under the runs folder, when the seed preflight fails, when the browser dependency install
    or probe fails, or when a browser project's serial or parallel port answers.
    """
    project = settings(project_id)
    ensure_idle(None, project, "pair")
    active = active_run_sessions(project, "pair")
    if active:
        raise SystemExit(
            f"sessions {', '.join(sorted(active))} are active under {project['runs']}; "
            "stop them before a new run"
        )
    seed_preflight(project)
    ensure_browser_dependencies()
    if project["test_kind"] == "browser":
        check_ports([project["ports"][half] for half in HALVES], "a new run")
    number = next_number(project)
    return drive_and_record(create_pair(number, project), project)


def resume(number, project_id=None):
    """Resume the numbered pair run folder, drive it, record it and return its exit status.

    `project_id` selects a project from `toy/projects.json`, and None selects the default project.
    The command stops when the run folder is missing, when the seed records the run, when another
    pair run folder is present, when the browser dependency install or probe fails, or when a
    browser project's serial or parallel port answers.
    """
    config = settings(project_id)
    pair = config["runs"] / pair_name(number, config)
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(config["seed"], config):
        raise SystemExit(f"the seed already records run {number}")
    ensure_idle(pair_name(number, config), config, "pair")
    ensure_browser_dependencies()
    if config["test_kind"] == "browser":
        check_ports([config["ports"][half] for half in HALVES], f"run {number} resumes")
    return drive_and_record(pair, config)


def baseline(project_id=None):
    """Create or resume the plain baseline checkout, drive it, record it and return its exit status.

    `project_id` selects a project from `toy/projects.json`, and None selects the default project.
    The command stops when another baseline run folder is present, when a browser project's
    baseline port answers, or when the run folder exists without an `opencode.json` file. A
    baseline that stalls records under its numbered baseline branch, the folder is deleted after
    recording, and the status is 1 for a discard or a stall and 0 for a completed run.
    """
    config = settings(project_id)
    seed = config["seed"]
    number = next_baseline_number(seed, config)
    name = baseline_name(number, config)
    ensure_idle(name, config, "baseline")
    if config["test_kind"] == "browser":
        check_ports([config["ports"]["baseline"]], "a baseline run")
    run = baseline_run(config, number)
    result = drive_baseline(run, config)
    if result["result"] == "discarded":
        print(f"{run} was discarded; nothing was recorded.")
        return 1
    exports = write_summary(
        run, Run(run, config).sessions, started=result["started"], ended=result["ended"],
        stall=result["stall"], project=config, condition="baseline",
    )
    run_data_by_half = {"baseline": json.loads((run / "run-data.json").read_text(encoding="utf-8"))}
    with record_lock():
        archive_run(name, {"baseline": exports}, run_data_by_half)
        record_baseline(run, exports, config, number)
        unregister(run)
    stop_servers(run, config, ("baseline",))
    shutil.rmtree(run)
    if result["result"] == "stalled":
        stall = result["stall"]
        print(
            f"The seed records the baseline as stalled at {stall['key']} session {stall['session']}; "
            f"{run} is deleted."
        )
        return 1
    print(f"The seed records the baseline as {name}/main and keeps its `main`; {run} is deleted.")
    return 0


def discard(number, project_id=None):
    """Delete one test pair without recording it, so the next `new` reuses its run number.

    `project_id` selects a project from `toy/projects.json`, and None selects the default project.
    The command stops when the run folder is missing, when the seed records the run, or when
    interrupted sessions are active after `DISCARD_WAIT_S` seconds.
    """
    config = settings(project_id)
    seed = config["seed"]
    pair = config["runs"] / pair_name(number, config)
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(seed, config):
        raise SystemExit(f"the seed records run {number}; it is not a test run")
    stop_run([pair / half for half in HALVES], config)
    for half in HALVES:
        unregister(pair / half)
    stop_servers(pair, config, HALVES)
    shutil.rmtree(pair)
    print(f"Discarded {pair}; nothing was recorded, so the next `new` is run {number}.")


def discard_baseline(project_id=None):
    """Delete one baseline test checkout without recording it.

    `project_id` selects a project from `toy/projects.json`, and None selects the default project.
    The command selects the first baseline folder in name order and stops when the runs folder
    holds none or when interrupted sessions are active after `DISCARD_WAIT_S` seconds.
    """
    config = settings(project_id)
    runs = config["runs"]
    registry = {config["id"]: config}
    found = [
        entry
        for entry in runs.iterdir()
        if entry.is_dir()
        and (parsed := parse_run_name(entry.name, registry)) is not None
        and parsed[0] == "baseline"
    ] if runs.is_dir() else []
    if not found:
        raise SystemExit(f"{runs} holds no baseline folder to discard")
    baseline = sorted(found, key=lambda entry: entry.name)[0]
    stop_run([baseline], config)
    unregister(baseline)
    stop_servers(baseline, config, ("baseline",))
    shutil.rmtree(baseline)
    print(f"Discarded {baseline}; nothing was recorded.")


def main(argv):
    project_id = None
    if argv[:1] == ["--project"]:
        if len(argv) < 2:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
        project_id, argv = argv[1], argv[2:]
    if argv == ["new"]:
        return new(project_id)
    if argv == ["baseline"]:
        return baseline(project_id)
    if argv == ["discard", "baseline"]:
        discard_baseline(project_id)
        return 0
    if argv[:1] == ["discard"] and len(argv) == 2 and argv[1].isdigit():
        discard(int(argv[1]), project_id)
        return 0
    if len(argv) == 1 and argv[0].isdigit():
        return resume(int(argv[0]), project_id)
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
