"""Create, drive, summarize and record test runs of the toy project.

Usage:
    python toy/run.py new
    python toy/run.py <n>
    python toy/run.py baseline
    python toy/run.py discard <n>
    python toy/run.py discard baseline

A run is a pair of workspaces, `rt-<model>-<n>/serial` and `rt-<model>-<n>/parallel`, laid out as
`setup/setup-workspace.py` describes. The seed repository named in `toy/toy.json` holds the
starting state on `seed/` branches (`seed/main`, `seed/plan-a`, `seed/plan-b`, `seed/plan-c` and
`seed/workflow`), a record of every finished run, and `main` as the published view of the latest
finished run. `toy/toy.example.json` shows the settings file with placeholder values.

`new` creates the next numbered pair beside the seed, never from another run. Each half is a
workspace with its own root, `project.git`, one worktree per project branch and `opencode.json`.
The root of each half is a clone of only `seed/workflow`, named `workflow`, and `project.git`
receives only the project branches from `seed/`, so no earlier run is reachable from inside a half.
Both lose their link to the seed. Each half's `opencode.json` denies file access outside that half
except the shared instruction text and the scratch directory. When the global OpenCode
configuration already loads this repository's plugins, a half uses them as loaded. Otherwise its
`opencode.json` loads them and denies the globally loaded copies named in `denied_plugins`.

After both halves exist, the command disposes the service's cached locations of each half and waits
for their `plan` and `release` commands before starting any session, so a run path reused after a
discard boots with the workspace registered. It then drives both halves in the same minute, writes
each half's `run-summary.md` and `run-data.json`, and records the run: the seed fetches each half's
project branches and its root as `rt-<model>-<n>/<half>/<branch>` and `rt-<model>-<n>/<half>/workflow`, its runs
table gets one row linking both halves, and its `main` is rebuilt from the parallel half with
`toy/public-readme.md` as `README.md`, the runs table, and the parallel half's README as
`README-RUN.md`. The parent folder is deleted. Nothing is pushed. The driving lives in
`toy/drive.py`, which also drives each plan's user-test phase, and the recording in
`toy/record.py`, internal helpers. A person runs this command.

`<n>` resumes a stopped pair, drives whatever remains, writes any missing summary, records both
halves the same way, and deletes the folder.

`baseline` creates or resumes the plain baseline checkout: a clone of `seed/main` with
`toy/baseline/AGENTS.md` and `toy/baseline/plans.md` on top and a configuration that loads none of
this repository's plugins. It drives the single session, writes its summary, records it under the
baseline run name's `main` branch, lists it first in the seed's runs table on `main`, and deletes
the folder. The baseline never becomes the seed's `main` code. `main` keeps the code of the run the
seed publishes. A baseline session that is already complete is finalized without a model turn. The
seed keeps one baseline: recording a baseline replaces the baseline `main` branch and refreshes
the seed's published README.
The template in `toy/baseline/` is the rerunnable input.

`discard <n>` deletes a test pair and `discard baseline` a test baseline checkout without recording
either, so the next `new` reuses a discarded run number.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from drive import Run, drive_baseline, drive_pair, pair_complete, prepare_pair
from record import (
    baseline_name,
    git,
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
from settings import settings

WORKFLOW = Path(__file__).resolve().parents[1]
SETUP = WORKFLOW / "setup" / "setup-workspace.py"
BINDINGS = WORKFLOW / "plugins" / "workflow" / "bindings.json"
BASELINE = WORKFLOW / "toy" / "baseline"
GLOBAL_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"
# The plugins a run needs from this repository.
RUN_PLUGINS = ("workflow", "subagent-foreground", "coordinator", "browser")
# The seed's start state sits on branches under this prefix, so no run writes it.
SEED_PREFIX = "seed/"
# Seconds a discard polls interrupted sessions before it refuses.
DISCARD_WAIT_S = 120
RAW = Path(__file__).resolve().parent / "raw"


def globally_loaded():
    """The run's plugins that the global OpenCode configuration already loads from this repository.

    Every entry must name this repository's own bindings file for the workflow plugin, because the
    run registers itself there.
    """
    if not GLOBAL_CONFIG.exists():
        return set()
    loaded = set()
    for item in json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8")).get("plugins", []):
        package = item.get("package") if isinstance(item, dict) else item
        if not isinstance(package, str) or not package.startswith(("/", "~")):
            continue
        path = Path(package).expanduser().resolve()
        name = next((name for name in RUN_PLUGINS if path == (WORKFLOW / "plugins" / name).resolve()), None)
        if not name:
            continue
        bindings = (item.get("options") or {}).get("bindings") if isinstance(item, dict) else None
        if name == "workflow" and (not bindings or Path(bindings).expanduser().resolve() != BINDINGS.resolve()):
            raise SystemExit(f"{GLOBAL_CONFIG} loads the workflow plugin without the bindings option {BINDINGS}")
        loaded.add(name)
    return loaded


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
        "policies": [] if loaded else [{"action": "plugin.use", "resource": path, "effect": "deny"} for path in denied],
        # The last matching rule wins: deny everything outside the run, then allow the run itself,
        # the shared instruction text its links resolve to, and the shared scratch directory.
        "permissions": [
            {"action": "external_directory", "resource": "*", "effect": "deny"},
            {"action": "external_directory", "resource": f"{run}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{WORKFLOW / 'instructions'}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{scratch}/*", "effect": "allow"},
        ],
    }


def next_number():
    """Return the number of the next run the seed can record."""
    return max(recorded_runs(settings()["seed"]), default=0) + 1


def ensure_idle(ignore=None):
    """Refuse a new run while the runs directory still holds a pair or a baseline other than `ignore`."""
    runs = settings()["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    active = [
        entry.name
        for entry in runs.iterdir()
        if parse_run_name(entry.name) is not None and entry.name != ignore
    ]
    if active:
        raise SystemExit(
            f"{runs} still holds {', '.join(sorted(active))}; finish it with `run.py <n>` or "
            "`run.py baseline`, or delete it with `run.py discard <n>` or `run.py discard baseline`"
        )


def pair_session_ids(root):
    """Return the session ids the service lists in every directory of one run root."""
    ids = set()
    for directory in run_directories(root):
        ids |= {session["id"] for session in sessions_in(directory)}
    return ids


def active_run_sessions():
    """Return the active session ids whose directory sits inside the runs folder."""
    runs = settings()["runs"]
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


def stop_run(roots):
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
        ids |= pair_session_ids(root)
    started_at = time.monotonic()
    while True:
        for root in roots:
            ids |= pair_session_ids(root)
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


def create_pair(number):
    """Create the pair run folder's `serial` and `parallel` halves and return the parent folder."""
    config = settings()
    runs = config["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    pair = runs / pair_name(number)
    if pair.exists():
        raise SystemExit(f"{pair} already exists")
    for half in ("serial", "parallel"):
        create_half(pair / half, config)
    prepare_pair(pair)
    print(f"Created {pair} (run {number}), a serial half and a parallel half.")
    return pair


def workflow_plugin_paths():
    """The plugin packages under this repository's `plugins/` that the global configuration loads."""
    if not GLOBAL_CONFIG.exists():
        return []
    root = (WORKFLOW / "plugins").resolve()
    paths = []
    for item in json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8")).get("plugins", []):
        package = item.get("package") if isinstance(item, dict) else item
        if not isinstance(package, str) or not package.startswith(("/", "~")):
            continue
        path = Path(package).expanduser().resolve()
        if path.parent == root:
            paths.append(str(path))
    return paths


def baseline_run():
    """Create the plain baseline checkout from the seed's main branch and return its folder.

    The folder holds the project, `toy/baseline/AGENTS.md` and `toy/baseline/plans.md`, and a
    configuration that loads no plugin from this repository. An existing baseline is returned as it
    is, so the driver resumes it.
    """
    config = settings()
    runs = config["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    run = runs / baseline_name()
    if (run / "opencode.json").exists():
        return run
    if run.exists():
        raise SystemExit(f"{run} exists without a run configuration; remove it before starting the baseline")

    git("clone", "-q", "--single-branch", "--branch", f"{SEED_PREFIX}main", "--no-tags", str(config["seed"]), str(run))
    git("checkout", "-q", "-B", "main", cwd=run)
    git("remote", "remove", "origin", cwd=run)
    for name in ("AGENTS.md", "plans.md"):
        shutil.copyfile(BASELINE / name, run / name)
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
    git("commit", "-q", "-m", "Start the raytracer project", cwd=run)
    print(f"Created {run} from the seed's main branch.")
    return run


def unregister(run):
    if not BINDINGS.exists():
        return
    config = json.loads(BINDINGS.read_text(encoding="utf-8"))
    config["workspaces"] = [entry for entry in config.get("workspaces", []) if entry != str(run)]
    BINDINGS.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def archive_pair(pair, exports, run_data=None, raw=None):
    """Write one half's session exports and run data under `toy/raw/` and rewrite the sessions index.

    A second call for the same pair replaces its index entries and overwrites the same files.
    `run_data` optionally maps a half to the run data object to write for that half, in place of a
    copy of its `AGENT-INSTRUCTIONS/run-data.json`. `raw` optionally names the archive root in
    place of `toy/raw/`.
    """
    archive_root = RAW if raw is None else raw
    index_path = archive_root / "sessions-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else []
    for position, item in enumerate(index):
        if "run" not in item:
            raise SystemExit(
                f"archive refused: sessions-index.json entry {position} has no run field; nothing was written"
            )
    entries = []
    for half in ("serial", "parallel"):
        for entry in exports[half]:
            info_id = entry["data"]["info"]["id"]
            target = archive_root / "sessions" / half / f"{info_id}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(entry["text"], encoding="utf-8")
            entries.append({"run": pair.name, "half": half, "id": info_id, "export": f"sessions/{half}/{info_id}.json"})
        copied = archive_root / pair.name / half / "run-data.json"
        copied.parent.mkdir(parents=True, exist_ok=True)
        if run_data is not None and half in run_data:
            copied.write_text(json.dumps(run_data[half], indent=1) + "\n", encoding="utf-8")
        else:
            source = pair / half / "AGENT-INSTRUCTIONS" / "run-data.json"
            shutil.copyfile(source, copied)
    written = {(item["run"], item["half"], item["id"]) for item in entries}
    index = [item for item in index if (item["run"], item.get("half"), item.get("id")) not in written]
    index.extend(entries)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def record_pair(pair, result):
    """Write both summaries and run data, record both halves, publish `main` when the pair did not
    stall, and delete the pair."""
    config = settings()
    exports = {}
    for half in ("serial", "parallel"):
        ended = result["ended"] if result["stall"] else result["ends"][half]
        recorded = Run(pair / half).sessions
        exports[half] = write_summary(pair / half, recorded, started=result["started"], ended=ended, stall=result["stall"])
    archive_pair(pair, exports)
    for half in ("serial", "parallel"):
        record_half(pair / half, f"{pair.name}/{half}", exports[half], config)
    if not result["stall"]:
        publish_main(config["seed"], f"{pair.name}/parallel/main")
    for half in ("serial", "parallel"):
        unregister(pair / half)
    shutil.rmtree(pair)


def drive_and_record(pair):
    """Drive a pair, record it and return the command's exit status."""
    if any((pair / half / ".opencode" / "toy-discarded").exists() for half in ("serial", "parallel")):
        print(f"{pair} was discarded; nothing was recorded.")
        return 1
    result = pair_complete(pair)
    if result is None:
        result = drive_pair(pair)
    if result.get("discarded"):
        print(f"{pair} was discarded; nothing was recorded.")
        return 1
    record_pair(pair, result)
    number = parse_run_name(pair.name)[2]
    if result["stall"]:
        stall = result["stall"]
        print(
            f"The seed records run {number} as stalled at {stall['half']} {stall['key']} session "
            f"{stall['session']} ({stall['reason']}); {pair} is deleted. `main` is left unchanged."
        )
        return 1
    print(
        f"The seed records run {number} as {pair.name}/serial/* and {pair.name}/parallel/*, "
        f"and `main` is rebuilt from {pair.name}/parallel/main; {pair} is deleted."
    )
    return 0


def new():
    ensure_idle()
    active = active_run_sessions()
    if active:
        raise SystemExit(
            f"sessions {', '.join(sorted(active))} are active under {settings()['runs']}; "
            "stop them before a new run"
        )
    number = next_number()
    return drive_and_record(create_pair(number))


def resume(number):
    config = settings()
    pair = config["runs"] / pair_name(number)
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(config["seed"]):
        raise SystemExit(f"the seed already records run {number}")
    ensure_idle(pair_name(number))
    return drive_and_record(pair)


def baseline():
    ensure_idle(baseline_name())
    config = settings()
    seed = config["seed"]
    replaced = f"{baseline_name()}/main" in seed_refs(seed)
    run = baseline_run()
    result = drive_baseline(run)
    if result["result"] == "discarded":
        print(f"{run} was discarded; nothing was recorded.")
        return 1
    exports = write_summary(run, Run(run).sessions, started=result["started"], ended=result["ended"], stall=result["stall"])
    record_baseline(run, exports, config)
    unregister(run)
    shutil.rmtree(run)
    replaced_note = f", replacing the recorded {baseline_name()}/main" if replaced else ""
    if result["result"] == "stalled":
        stall = result["stall"]
        print(
            f"The seed records the baseline as stalled at {stall['key']} session {stall['session']}"
            f"{replaced_note}; {run} is deleted."
        )
        return 1
    print(f"The seed records the baseline as {baseline_name()}/main{replaced_note} and keeps its `main`; {run} is deleted.")
    return 0


def discard(number):
    config = settings()
    seed = config["seed"]
    pair = config["runs"] / pair_name(number)
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(seed):
        raise SystemExit(f"the seed records run {number}; it is not a test run")
    stop_run([pair / half for half in ("serial", "parallel")])
    for half in ("serial", "parallel"):
        unregister(pair / half)
    shutil.rmtree(pair)
    print(f"Discarded {pair}; nothing was recorded, so the next `new` is run {number}.")


def discard_baseline():
    baseline = settings()["runs"] / baseline_name()
    if not baseline.is_dir():
        raise SystemExit(f"{baseline} does not exist")
    stop_run([baseline])
    unregister(baseline)
    shutil.rmtree(baseline)
    print(f"Discarded {baseline}; nothing was recorded.")


def main(argv):
    if argv == ["new"]:
        return new()
    if argv == ["baseline"]:
        return baseline()
    if argv == ["discard", "baseline"]:
        discard_baseline()
        return 0
    if argv[:1] == ["discard"] and len(argv) == 2 and argv[1].isdigit():
        discard(int(argv[1]))
        return 0
    if len(argv) == 1 and argv[0].isdigit():
        return resume(int(argv[0]))
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
