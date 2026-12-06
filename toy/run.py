"""Create, drive, summarize and record test runs of the toy project.

Usage:
    python toy/run.py new
    python toy/run.py <n>
    python toy/run.py baseline
    python toy/run.py discard <n>
    python toy/run.py discard baseline

A run is a pair of workspaces, `run<n>/serial` and `run<n>/parallel`, laid out as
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
each half's `run-summary.md`, and records the run: the seed fetches each half's project branches and its root as
`run<n>/<half>/<branch>` and `run<n>/<half>/workflow`, its runs table gets one row linking both
halves, and its `main` is rebuilt from the parallel half with `toy/public-readme.md` as `README.md`,
the runs table, and the parallel half's README as `README-RUN.md`. The parent folder is deleted.
Nothing is pushed. The driving code lives in `toy/drive.py`, an internal helper. A person runs this
command.

`<n>` resumes a stopped pair, drives whatever remains, writes any missing summary, records both
halves the same way, and deletes the folder.

`baseline` creates or resumes the plain baseline checkout: a clone of `seed/main` with
`toy/baseline/AGENTS.md` and `toy/baseline/plans.md` on top and a configuration that loads none of
this repository's plugins. It drives the single session, writes its summary, records it as
`baseline/main`, lists it first in the seed's runs table on `main`, and deletes the folder. The
baseline never becomes the seed's `main` code. `main` keeps the code of the run the seed publishes.
A baseline session that is already complete is finalized without a model turn. The seed keeps one
baseline, so the command refuses when `baseline/main` exists. The template in `toy/baseline/` is the
rerunnable input.

`discard <n>` deletes a test pair and `discard baseline` a test baseline checkout without recording
either, so the next `new` reuses a discarded run number.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from drive import drive_baseline, drive_pair, pair_complete, prepare_pair, session_created, settings, write_summary

WORKFLOW = Path(__file__).resolve().parents[1]
SETUP = WORKFLOW / "setup" / "setup-workspace.py"
BINDINGS = WORKFLOW / "plugins" / "workflow" / "bindings.json"
PUBLIC_README = WORKFLOW / "toy" / "public-readme.md"
BASELINE = WORKFLOW / "toy" / "baseline"
GLOBAL_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"
# The plugins a run needs from this repository.
RUN_PLUGINS = ("workflow", "subagent-foreground", "coordinator")
RUN_NAME = re.compile(r"^run(\d+)$")
# The seed's start state sits on branches under this prefix, so no run writes it.
SEED_PREFIX = "seed/"
# Most top-level sessions one directory of a run may hold; reaching it fails the export.
SESSION_LIMIT = 1000


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def recorded_runs(seed):
    names = git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split()
    return {int(match.group(1)) for name in names if (match := RUN_NAME.match(name.split("/")[0]))}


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
        ],
        "policies": [] if loaded else [{"action": "plugin.use", "resource": path, "effect": "deny"} for path in denied],
        # The last matching rule wins: deny everything outside the run, then allow the run itself,
        # the shared instruction text its links resolve to, and the shared scratch directory.
        "permissions": [
            {"action": "external_directory", "resource": "*", "effect": "deny"},
            {"action": "external_directory", "resource": f"{run}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{WORKFLOW / 'AGENT-INSTRUCTIONS'}/*", "effect": "allow"},
            {"action": "external_directory", "resource": f"{scratch}/*", "effect": "allow"},
        ],
    }


def next_number():
    """Return the number of the next run the seed can record."""
    return max(recorded_runs(settings()["seed"]), default=0) + 1


def ensure_idle():
    """Refuse a new numbered run while the runs directory still holds a pair or the baseline."""
    runs = settings()["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    active = [entry.name for entry in runs.iterdir() if RUN_NAME.match(entry.name) or entry.name == "baseline"]
    if active:
        raise SystemExit(
            f"{runs} still holds {', '.join(sorted(active))}; finish it with `run.py <n>` or "
            "`run.py baseline`, or delete it with `run.py discard <n>` or `run.py discard baseline`"
        )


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
    """Create `run<n>/serial` and `run<n>/parallel` and return the parent folder."""
    config = settings()
    runs = config["runs"]
    runs.mkdir(parents=True, exist_ok=True)
    pair = runs / f"run{number:03d}"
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
    run = runs / "baseline"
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
    exclude.write_text(text + ".opencode/\nopencode.json\nrun-summary.md\n", encoding="utf-8")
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


def opencode(*args, cwd):
    return subprocess.run(["opencode", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def export_transcripts(run, branches, since=None):
    """Commit each top-level session's transcript on the branch its directory belongs to.

    `since` is the run's start in milliseconds. A reused run path still lists sessions from an
    earlier attempt, so only sessions created at or after the start are recorded.
    """
    integration = json.loads((run / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json").read_text(encoding="utf-8"))["integration"]
    sources = [(run, integration), *((run / branch, branch) for branch in branches)]
    for directory, branch in sources:
        listed = json.loads(opencode("session", "list", "--format", "json", "-n", str(SESSION_LIMIT), cwd=directory))
        if len(listed) >= SESSION_LIMIT:
            raise SystemExit(f"{directory} holds {SESSION_LIMIT} or more sessions; raise SESSION_LIMIT")
        target = run / branch / "transcripts"
        for session in listed:
            if Path(session["directory"]).resolve() != directory.resolve():
                continue
            stamp = session_created(session)
            if since is not None and stamp is not None and stamp < since:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", session["title"].lower()).strip("-") or "session"
            target.mkdir(exist_ok=True)
            (target / f"{slug}-{session['id']}.json").write_text(opencode("session", "export", session["id"], cwd=directory), encoding="utf-8")
    for branch in branches:
        worktree = run / branch
        if (worktree / "transcripts").is_dir():
            git("add", "transcripts", cwd=worktree)
            if git("status", "--porcelain", "--", "transcripts", cwd=worktree).strip():
                git("commit", "-q", "-m", "Record the run's session transcripts", "--", "transcripts", cwd=worktree)


def checked_out(seed, branch):
    """Report whether an existing worktree of the seed has this branch checked out."""
    return f"branch refs/heads/{branch}" in git("worktree", "list", "--porcelain", cwd=seed).splitlines()


def seed_refs(seed):
    """Every branch ref in the seed, by its short name."""
    return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split())


def runs_table(seed, repo):
    """The markdown table of every recorded run, the baseline first, linked to its code and README."""
    refs = seed_refs(seed)
    rows = ["| Run | Code | The run's README |", "|---|---|---|"]
    if "baseline/main" in refs:
        rows.append(f"| baseline | [baseline/main]({repo}/tree/baseline/main) | [README]({repo}/blob/baseline/main/README.md) |")
    for number in sorted(recorded_runs(seed)):
        name = f"run{number:03d}"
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
        raise SystemExit(f"the seed has `main` checked out; check out `{SEED_PREFIX}main` before recording a run")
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


def record_half(half, prefix, config, since):
    """Commit and fetch one half's transcripts and workflow root into the seed under `prefix`."""
    export_transcripts(half, config["branches"], since)
    # Plan files and the summary written after the last finished round are recorded too.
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


def record_pair(pair, result):
    """Write both summaries, record both halves, publish `main` and delete the pair."""
    config = settings()
    for half in ("serial", "parallel"):
        ended = result["ended"] if result["stall"] else result["ends"][half]
        write_summary(pair / half, started=result["started"], ended=ended, stall=result["stall"])
    for half in ("serial", "parallel"):
        record_half(pair / half, f"{pair.name}/{half}", config, result["started"])
    publish_main(config["seed"], f"{pair.name}/parallel/main")
    for half in ("serial", "parallel"):
        unregister(pair / half)
    shutil.rmtree(pair)


def drive_and_record(pair):
    """Drive a pair, record it and return the command's exit status."""
    result = pair_complete(pair)
    if result is None:
        result = drive_pair(pair)
    record_pair(pair, result)
    number = int(RUN_NAME.match(pair.name).group(1))
    if result["stall"]:
        stall = result["stall"]
        print(
            f"The seed records run {number} as stalled at {stall['half']} {stall['key']} session "
            f"{stall['session']}; {pair} is deleted."
        )
        return 1
    print(
        f"The seed records run {number} as {pair.name}/serial/* and {pair.name}/parallel/*, "
        f"and `main` is rebuilt from {pair.name}/parallel/main; {pair} is deleted."
    )
    return 0


def new():
    ensure_idle()
    number = next_number()
    return drive_and_record(create_pair(number))


def resume(number):
    config = settings()
    pair = config["runs"] / f"run{number:03d}"
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(config["seed"]):
        raise SystemExit(f"the seed already records run {number}")
    return drive_and_record(pair)


def record_baseline(baseline, config, since):
    """Commit the baseline's transcripts and summary, record it under `baseline/main`, list it in
    the seed's published README and delete the checkout."""
    seed = config["seed"]
    if "baseline/main" in seed_refs(seed):
        raise SystemExit("the seed already records baseline/main; the baseline is recorded once")
    listed = json.loads(opencode("session", "list", "--format", "json", "-n", str(SESSION_LIMIT), cwd=baseline))
    if len(listed) >= SESSION_LIMIT:
        raise SystemExit(f"{baseline} holds {SESSION_LIMIT} or more sessions; raise SESSION_LIMIT")
    target = baseline / "transcripts"
    target.mkdir(exist_ok=True)
    for session in listed:
        if Path(session["directory"]).resolve() != baseline.resolve():
            continue
        stamp = session_created(session)
        if since is not None and stamp is not None and stamp < since:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", session["title"].lower()).strip("-") or "session"
        (target / f"{slug}-{session['id']}.json").write_text(opencode("session", "export", session["id"], cwd=baseline), encoding="utf-8")
    summary = baseline / "run-summary.md"
    if not summary.is_file():
        raise SystemExit(f"{summary} is missing; drive the baseline to completion before recording it")
    # The checkout ignores the summary and the runtime state; the recorded run keeps the summary.
    git("add", "-f", "transcripts", "run-summary.md", cwd=baseline)
    if git("status", "--porcelain", cwd=baseline).strip():
        git("commit", "-q", "-m", "Record the end of the baseline", cwd=baseline)
    root_branch = git("symbolic-ref", "--short", "HEAD", cwd=baseline).strip()
    git("fetch", "-q", "--no-tags", str(baseline), f"refs/heads/{root_branch}:refs/heads/baseline/main", cwd=seed)
    refresh_main_readme(seed)
    unregister(baseline)
    shutil.rmtree(baseline)


def baseline():
    config = settings()
    seed = config["seed"]
    if "baseline/main" in seed_refs(seed):
        raise SystemExit("the seed already records baseline/main; the baseline is recorded once")
    run = baseline_run()
    result = drive_baseline(run)
    write_summary(run, started=result["started"], ended=result["ended"], stall=result["stall"])
    record_baseline(run, config, result["started"])
    if result["result"] == "stalled":
        stall = result["stall"]
        print(
            f"The seed records the baseline as stalled at {stall['key']} session {stall['session']}; "
            f"{run} is deleted."
        )
        return 1
    print(f"The seed records the baseline as baseline/main and keeps its `main`; {run} is deleted.")
    return 0


def discard(number):
    config = settings()
    seed = config["seed"]
    pair = config["runs"] / f"run{number:03d}"
    if not pair.is_dir():
        raise SystemExit(f"{pair} does not exist")
    if number in recorded_runs(seed):
        raise SystemExit(f"the seed records run {number}; it is not a test run")
    for half in ("serial", "parallel"):
        unregister(pair / half)
    shutil.rmtree(pair)
    print(f"Discarded {pair}; nothing was recorded, so the next `new` is run {number}.")


def discard_baseline():
    baseline = settings()["runs"] / "baseline"
    if not baseline.is_dir():
        raise SystemExit(f"{baseline} does not exist")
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
