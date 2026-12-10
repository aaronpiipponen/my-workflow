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
every finished run, and `main` as the published view of the latest finished run for a
readme-rename project. `toy/projects.example.json` shows the projects file with placeholder
values, and `toy/toy.example.json` shows the global settings file.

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
`<prefix>-<model>-<n>/<half>/workflow`. A readme-rename project's runs table gets one row linking
both halves, and its `main` is rebuilt from the project's published half with its public readme as
`README.md`, the runs table, and that half's README as `README-RUN.md`. A branches-only project
records the branches alone. The parent folder is deleted. Nothing is pushed. The driving lives in
`toy/drive.py`, which also drives each plan's user-test phase, and the recording in
`toy/record.py`, internal helpers. A person runs this command.

`<n>` resumes a stopped pair, drives whatever remains, writes any missing summary, records both
halves the same way, and deletes the folder.

`baseline` creates or resumes the plain baseline checkout: a clone of the seed's integration
branch with the project's baseline folder `AGENTS.md` and `plans.md` on top and a configuration
that loads none of this repository's plugins. It drives the single session, writes its summary,
archives it under `toy/raw/` like a pair half, and records it under its numbered baseline run
name's `main` branch. A readme-rename project lists it first in the seed's runs table on `main`.
The folder is then deleted. The baseline never becomes the seed's `main` code. `main` keeps the
code of the run the seed publishes. A baseline session that is already complete is finalized
without a model turn. Recording a baseline again under the same number replaces only that
number's branch.
The project's baseline folder is the rerunnable input.

`discard <n>` deletes a test pair and `discard baseline` a test baseline checkout without recording
either, so the next `new` reuses a discarded run number.
"""

import json
import shutil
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
    seed_refs,
    write_summary,
)
from service import active_sessions, api, interrupt, session_directory, sessions_in
from settings import HALVES, coordinator_global_config, settings

WORKFLOW = Path(__file__).resolve().parents[1]
SETUP = WORKFLOW / "setup" / "setup-workspace.py"
BINDINGS = WORKFLOW / "plugins" / "workflow" / "bindings.json"
GLOBAL_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"
# The plugins a run needs from this repository.
RUN_PLUGINS = ("workflow", "subagent-foreground", "coordinator", "browser")
# The browser plugin whose Playwright module and Chromium a pair run needs.
BROWSER_PLUGIN = WORKFLOW / "plugins" / "browser"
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


def ensure_idle(ignore, project):
    """Refuse a new run while the project's runs directory holds a pair or baseline other than `ignore`."""
    runs = project["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    registry = {project["id"]: project}
    active = [
        entry.name
        for entry in runs.iterdir()
        if parse_run_name(entry.name, registry) is not None and entry.name != ignore
    ]
    if active:
        raise SystemExit(
            f"{runs} still holds {', '.join(sorted(active))}; finish it with `run.py <n>` or "
            "`run.py baseline`, or delete it with `run.py discard <n>` or `run.py discard baseline`"
        )


def pair_session_ids(root, project):
    """Return the session ids the service lists in every directory of one run root."""
    ids = set()
    for directory in run_directories(root, project):
        ids |= {session["id"] for session in sessions_in(directory)}
    return ids


def active_run_sessions(project):
    """Return the active session ids whose directory sits inside the project's runs folder."""
    runs = project["runs"]
    found = set()
    for session_id in active_sessions():
        info = (api("get", f"/api/session/{session_id}") or {}).get("data") or {}
        directory = session_directory(info)
        if not directory:
            continue
        try:
            Path(directory).resolve().relative_to(runs.resolve())
        except ValueError:
            continue
        found.add(session_id)
    return found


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

    The check runs with the project's model, test kind, port when browser, locks and plans. A
    failure prints the check output and stops naming the seed, before anything is created.
    """
    arguments = [
        sys.executable,
        str(WORKFLOW / "toy" / "refresh_seed.py"),
        "--seed", str(project["seed"]),
        "--model", project["model"],
        "--test-kind", project["test_kind"],
    ]
    if project["test_kind"] == "browser":
        arguments += ["--port", str(project["port"])]
    for lock in project["locks"]:
        arguments += ["--lock", lock]
    for lock in project.get("machine_locks") or []:
        arguments += ["--machine-lock", lock]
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


def _seed_locked_entry(project, name):
    """Return one seed workspace `locked_commands` entry from `seed/workflow`, or None."""
    result = subprocess.run(
        ["git", "-C", str(project["seed"]), "show", "seed/workflow:AGENT-INSTRUCTIONS/LOCAL/workspace.json"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    try:
        workspace = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    entry = (workspace.get("locked_commands") or {}).get(name)
    return entry if isinstance(entry, dict) else None


def ensure_machine_locks(project, seed_locked_commands=None):
    """Register the project's machine locks in the coordinator machine-wide lock config.

    Absent config keys take the shape the coordinator validator requires. Each machine lock joins
    `resources`, and a lock with no `locked_commands` entry yet copies the entry named by
    `seed_locked_commands` when given, else the seed workspace entry. The file is written only
    when something changed, with one printed line per added resource.
    """
    names = project.get("machine_locks") or []
    if not names:
        return
    config_path = coordinator_global_config()
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise SystemExit(f"{config_path}: invalid JSON: {error}") from error
        if not isinstance(data, dict):
            raise SystemExit(f"{config_path} must hold one JSON object")
    else:
        data = {}
    changed = False
    for key, value in (
        ("resources", []),
        ("locked_commands", {}),
        ("lock_reminder_minutes", 60),
        ("lock_reminder_short_minutes", 15),
    ):
        if key not in data:
            data[key] = value
            changed = True
    resources = data["resources"]
    if not isinstance(resources, list):
        raise SystemExit(f"{config_path}: resources must be a list of strings")
    locked = data["locked_commands"]
    if not isinstance(locked, dict):
        raise SystemExit(f"{config_path}: locked_commands must be an object")
    for name in names:
        if name not in resources:
            resources.append(name)
            changed = True
            print(f"Added machine lock {name} to {config_path}.")
    for name in names:
        if name in locked:
            continue
        entry = None
        if seed_locked_commands:
            candidate = seed_locked_commands.get(name)
            if isinstance(candidate, dict):
                entry = candidate
        if entry is None:
            entry = _seed_locked_entry(project, name)
        if entry is not None:
            locked[name] = entry
            changed = True
    if changed:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def workflow_plugin_paths():
    """The plugin packages under this repository's `plugins/` that the global configuration loads."""
    return [str(path) for path in repo_plugin_paths()]


def baseline_run(project, number):
    """Create the plain baseline checkout from the seed's integration branch and return its folder.

    The folder holds the project, the baseline folder's `AGENTS.md` and `plans.md`, and a
    configuration that loads no plugin from this repository. An existing baseline is returned as it
    is, so the driver resumes it.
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
        shutil.copyfile(project["baseline_dir"] / name, run / name)
    (run / "opencode.json").write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "plugins": [],
                "policies": [
                    {"action": "plugin.use", "resource": path, "effect": "deny"}
                    for path in sorted(set(workflow_plugin_paths()) | set(config["denied"]))
                ],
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
    `run_data_by_half` holds one run-data dict per present half; a half with no dict stops the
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
    did not stall and the project publishes that way, and delete the pair."""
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
    archive_run(pair.name, exports, run_data_by_half)
    for half in HALVES:
        record_half(pair / half, f"{pair.name}/{half}", exports[half], config)
    if not result["stall"] and project["publish_mode"] == "readme-rename":
        publish_main(config["seed"], f"{pair.name}/{project['published_half']}/main", project)
    for half in HALVES:
        unregister(pair / half)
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
    published = ""
    if project["publish_mode"] == "readme-rename":
        published = f", and `main` is rebuilt from {pair.name}/{project['published_half']}/main"
    print(f"The seed records run {number} as {halves}{published}; {pair} is deleted.")
    return 0


def new(project_id=None):
    project = settings(project_id)
    ensure_idle(None, project)
    active = active_run_sessions(project)
    if active:
        raise SystemExit(
            f"sessions {', '.join(sorted(active))} are active under {project['runs']}; "
            "stop them before a new run"
        )
    seed_preflight(project)
    ensure_browser_dependencies()
    ensure_machine_locks(project)
    if project["test_kind"] == "browser":
        port = project["port"]
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
        except OSError:
            pass
        else:
            holder_note = ""
            locks_path = coordinator_global_config().with_name("locks.json")
            if locks_path.exists():
                try:
                    held = json.loads(locks_path.read_text(encoding="utf-8")).get("locks") or []
                except (json.JSONDecodeError, AttributeError):
                    held = []
                for entry in held:
                    if entry.get("resource") in (project.get("machine_locks") or []):
                        holder_note = f" The machine-wide lock {entry['resource']} is held by {entry.get('holder')}."
                        break
            raise SystemExit(f"port {port} already answers on 127.0.0.1; stop the server answering there before a new run.{holder_note}")
    number = next_number(project)
    return drive_and_record(create_pair(number, project), project)


def resume(number, project_id=None):
    config = settings(project_id)
    pair = config["runs"] / pair_name(number, config)
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(config["seed"], config):
        raise SystemExit(f"the seed already records run {number}")
    ensure_idle(pair_name(number, config), config)
    ensure_browser_dependencies()
    ensure_machine_locks(config)
    return drive_and_record(pair, config)


def baseline(project_id=None):
    config = settings(project_id)
    seed = config["seed"]
    number = next_baseline_number(seed, config)
    name = baseline_name(number, config)
    ensure_idle(name, config)
    replaced = f"{name}/main" in seed_refs(seed)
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
    archive_run(name, {"baseline": exports}, run_data_by_half)
    record_baseline(run, exports, config, number)
    unregister(run)
    shutil.rmtree(run)
    replaced_note = f", replacing the recorded {name}/main" if replaced else ""
    if result["result"] == "stalled":
        stall = result["stall"]
        print(
            f"The seed records the baseline as stalled at {stall['key']} session {stall['session']}"
            f"{replaced_note}; {run} is deleted."
        )
        return 1
    print(f"The seed records the baseline as {name}/main{replaced_note} and keeps its `main`; {run} is deleted.")
    return 0


def discard(number, project_id=None):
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
    shutil.rmtree(pair)
    print(f"Discarded {pair}; nothing was recorded, so the next `new` is run {number}.")


def discard_baseline(project_id=None):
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
