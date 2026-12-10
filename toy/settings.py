"""Read the toy harness's settings from `toy/toy.json` and `toy/projects.json`, and its token rates from `toy/costs.json`.

`toy/toy.example.json` shows the global settings file and `toy/projects.example.json` shows the
per-project settings file, each with placeholder values. The rates are dollars per million tokens
for each `provider/model`, in four categories: uncached read, cached read, uncached write (output
and reasoning) and cached write.
"""

import json
import os
import re
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "toy.json"
PROJECTS = Path(__file__).resolve().parent / "projects.json"
COSTS = Path(__file__).resolve().parent / "costs.json"
# The repository root. A profile workspace entry derives its instruction tree and its
# default bindings file from this path.
WORKTREE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The halves of one pair run, in archive order.
HALVES = ("serial", "parallel")


def read_settings(path, validate_fn, missing):
    """Read one JSON settings file and return the typed values its validator returns.

    The validator receives the parsed object and the path. A missing file stops the command
    with the missing message. Invalid JSON stops the command with a message naming the file.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit(missing) from None
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path}: invalid JSON: {error}") from error
    return validate_fn(raw, path)


def read_json(path):
    """Return the JSON value one file holds."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value, *, sort_keys=False, ensure_ascii=True):
    """Write one value as JSON to one file, creating its parent directory.

    The value is written with two-space indent and a trailing newline. Keys are
    written in sorted order when `sort_keys` is true.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, sort_keys=sort_keys, ensure_ascii=ensure_ascii) + "\n"
    target.write_text(text, encoding="utf-8")


def validate_settings(raw, path=SETTINGS):
    """Validate one global settings object and return typed paths and values.

    Every key the harness reads must be present with the right type. The first fault stops the
    command with a message naming the settings file and the key.
    """
    if not isinstance(raw, dict):
        raise SystemExit(f"{path} must hold one JSON object")
    if not isinstance(raw.get("scratch"), str) or not raw.get("scratch"):
        raise SystemExit(f"{path}: scratch must be a non-empty string")
    value = raw.get("denied_plugins")
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SystemExit(f"{path}: denied_plugins must be a list of strings")
    replies = raw.get("auto_replies")
    if not isinstance(replies, int) or isinstance(replies, bool) or replies < 1:
        raise SystemExit(f"{path}: auto_replies must be a positive whole number")
    return {
        "denied": [str(Path(item).expanduser()) for item in value],
        "scratch": Path(raw["scratch"]).expanduser(),
        "auto_replies": replies,
    }


def _project_string(raw, project_id, key):
    """Return one required non-empty string of a project entry, stopping with its key named."""
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise SystemExit(f"projects.{project_id}.{key} must be a non-empty string")
    return value


def validate_projects(raw, path=PROJECTS):
    """Validate one projects object and return the default project id and resolved entries.

    Every key a project reads must be present with the right type. The first fault stops the
    command with a message naming `projects.<id>.<key>`, or `default`.
    """
    if not isinstance(raw, dict):
        raise SystemExit(f"{path} must hold one JSON object")
    default = raw.get("default")
    if not isinstance(default, str) or not default:
        raise SystemExit("projects.default must be a non-empty string")
    raw_projects = raw.get("projects")
    if not isinstance(raw_projects, dict) or not raw_projects:
        raise SystemExit("projects.projects must be a non-empty object")
    if default not in raw_projects:
        raise SystemExit(f"projects.default names {default!r}, which is not one of the projects")
    prefixes = {}
    resolved = {}
    for project_id, entry in raw_projects.items():
        if not isinstance(entry, dict):
            raise SystemExit(f"projects.{project_id} must be an object")
        prefix = _project_string(entry, project_id, "prefix")
        if not re.fullmatch(r"[a-z]+", prefix):
            raise SystemExit(f"projects.{project_id}.prefix must hold lowercase letters only")
        if prefix in prefixes:
            raise SystemExit(f"projects.{project_id}.prefix duplicates projects.{prefixes[prefix]}.prefix")
        prefixes[prefix] = project_id
        seed = _project_string(entry, project_id, "seed")
        runs = _project_string(entry, project_id, "runs")
        public_repo = _project_string(entry, project_id, "public_repo")
        model = _project_string(entry, project_id, "model")
        name, separator, variant = model.partition("#")
        provider, slash, model_id = name.partition("/")
        if not separator or not slash or not provider or not model_id or not variant:
            raise SystemExit(f"projects.{project_id}.model must be provider/model#variant")
        integration = _project_string(entry, project_id, "integration")
        baseline_dir = _project_string(entry, project_id, "baseline_dir")
        baseline_commit = _project_string(entry, project_id, "baseline_commit")
        judge_prompt = _project_string(entry, project_id, "judge_prompt")
        rubric = _project_string(entry, project_id, "rubric")
        release_gate = _project_string(entry, project_id, "release_gate")
        plans = entry.get("plans")
        if not isinstance(plans, list) or not plans or any(not isinstance(plan, str) or not plan for plan in plans):
            raise SystemExit(f"projects.{project_id}.plans must be a non-empty list of non-empty strings")
        if len(set(plans)) != len(plans):
            raise SystemExit(f"projects.{project_id}.plans must hold each plan once")
        subjects = entry.get("plan_subjects")
        if not isinstance(subjects, dict) or set(subjects) != set(plans) or any(
            not isinstance(value, str) or not value for value in subjects.values()
        ):
            raise SystemExit(
                f"projects.{project_id}.plan_subjects must name one non-empty subject for every plan"
            )
        gate = entry.get("gate")
        if gate not in ("cargo", "browser"):
            raise SystemExit(f"projects.{project_id}.gate must be cargo or browser")
        publish_mode = entry.get("publish_mode")
        if publish_mode not in ("readme-rename", "branches-only"):
            raise SystemExit(f"projects.{project_id}.publish_mode must be readme-rename or branches-only")
        published_half = entry.get("published_half")
        if published_half not in HALVES:
            raise SystemExit(f"projects.{project_id}.published_half must be one of {', '.join(HALVES)}")
        public_readme = entry.get("public_readme")
        if publish_mode == "readme-rename":
            if not isinstance(public_readme, str) or not public_readme:
                raise SystemExit(f"projects.{project_id}.public_readme must be a non-empty string")
        elif public_readme is not None:
            raise SystemExit(f"projects.{project_id}.public_readme must be null for branches-only publishing")
        test_kind = entry.get("test_kind")
        if test_kind not in ("cli", "browser"):
            raise SystemExit(f"projects.{project_id}.test_kind must be cli or browser")
        port = entry.get("port")
        if test_kind == "browser":
            if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
                raise SystemExit(f"projects.{project_id}.port must be a whole number from 1 to 65535")
        elif port is not None:
            raise SystemExit(f"projects.{project_id}.port must be null for a cli test kind")
        locks = entry.get("locks")
        if not isinstance(locks, list) or any(not isinstance(name, str) for name in locks):
            raise SystemExit(f"projects.{project_id}.locks must be a list of strings")
        machine_locks = entry.get("machine_locks", [])
        if (
            not isinstance(machine_locks, list)
            or any(not isinstance(name, str) for name in machine_locks)
            or not set(machine_locks) <= set(locks)
        ):
            raise SystemExit(f"projects.{project_id}.machine_locks must be a list of names from projects.{project_id}.locks")

        def worktree_path(value):
            path = Path(value)
            return path if path.is_absolute() else Path(WORKTREE) / path

        resolved[project_id] = {
            "id": project_id,
            "prefix": prefix,
            "seed": Path(seed).expanduser(),
            "runs": Path(runs).expanduser(),
            "public_repo": public_repo.rstrip("/"),
            "model": model,
            "integration": integration,
            "plans": list(plans),
            "branches": [integration, *plans],
            "baseline_dir": worktree_path(baseline_dir),
            "baseline_commit": baseline_commit,
            "gate": gate,
            "judge_prompt": worktree_path(judge_prompt),
            "rubric": worktree_path(rubric),
            "plan_subjects": dict(subjects),
            "release_gate": release_gate,
            "publish_mode": publish_mode,
            "published_half": published_half,
            "public_readme": worktree_path(public_readme) if public_readme else None,
            "test_kind": test_kind,
            "port": port,
            "locks": list(locks),
            "machine_locks": list(machine_locks),
        }
    return {"default": default, "projects": resolved}


def validate_profile(raw, path):
    """Validate one profile object and return typed paths and values.

    Every key the profiler reads must be present with the right type. The first fault stops
    the command with a message naming the settings file and the key.
    """
    if not isinstance(raw, dict):
        raise SystemExit(f"{path} must hold one JSON object")
    for key in ("scratch", "local_bindings", "model"):
        if not isinstance(raw.get(key), str) or not raw.get(key):
            raise SystemExit(f"{path}: {key} must be a non-empty string")
    raw_workspaces = raw.get("workspaces")
    if not isinstance(raw_workspaces, dict) or not raw_workspaces:
        raise SystemExit(f"{path}: workspaces must be a non-empty object")
    workspaces = {}
    for name, entry in raw_workspaces.items():
        if not isinstance(entry, dict):
            raise SystemExit(f"{path}: workspaces.{name} must be an object")
        for key in ("root", "plan"):
            if not isinstance(entry.get(key), str) or not entry.get(key):
                raise SystemExit(f"{path}: workspaces.{name}.{key} must be a non-empty string")
        agents_file = entry.get("agents_file")
        if agents_file is not None and (not isinstance(agents_file, str) or not agents_file):
            raise SystemExit(f"{path}: workspaces.{name}.agents_file must be a non-empty string")
        if "verify_stamps" in entry and not isinstance(entry["verify_stamps"], bool):
            raise SystemExit(f"{path}: workspaces.{name}.verify_stamps must be true or false")
        root = os.path.expanduser(entry["root"])
        workspace = {
            "root": root,
            "tree": os.path.join(WORKTREE, "instructions"),
            "agents": os.path.join(root, ".opencode", "agents"),
            "plan": entry["plan"],
            "defaults": os.path.join(WORKTREE, "plugins", "workflow", "bindings.default.json"),
        }
        if agents_file is not None:
            workspace["agents_file"] = os.path.expanduser(agents_file)
        if "verify_stamps" in entry:
            workspace["verify_stamps"] = entry["verify_stamps"]
        workspaces[name] = workspace
    return {
        "workspaces": workspaces,
        "scratch": os.path.expanduser(raw["scratch"]),
        "local_bindings": os.path.expanduser(raw["local_bindings"]),
        "model": raw["model"],
    }


# The global OpenCode configuration that loads this repository's plugins.
GLOBAL_OPENCODE = Path.home() / ".config" / "opencode" / "opencode.json"


def coordinator_global_config():
    """Return the coordinator plugin machine-wide lock config path the global configuration sets.

    The plugin entry whose package resolves to this repository's coordinator plugin supplies the
    path through its string `options.config` value. Without that entry or value, the path is the
    plugin's own `config.json` beside the plugin.
    """
    fallback = Path(WORKTREE) / "plugins" / "coordinator" / "config.json"
    if not GLOBAL_OPENCODE.exists():
        return fallback
    try:
        raw = json.loads(GLOBAL_OPENCODE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{GLOBAL_OPENCODE}: invalid JSON: {error}") from error
    if not isinstance(raw, dict):
        return fallback
    coordinator = (Path(WORKTREE) / "plugins" / "coordinator").resolve()
    for item in raw.get("plugins", []):
        package = item.get("package") if isinstance(item, dict) else item
        if not isinstance(package, str) or not package.startswith(("/", "~")):
            continue
        if Path(package).expanduser().resolve() != coordinator:
            continue
        config = (item.get("options") or {}).get("config") if isinstance(item, dict) else None
        if isinstance(config, str) and config:
            return Path(config).expanduser()
        return fallback
    return fallback


def global_locks_file():
    """Return the machine-wide lock registry beside the coordinator global config."""
    return coordinator_global_config().with_name("locks.json")


def projects():
    """Read `toy/projects.json` into the default project id and its resolved project entries."""
    return read_settings(
        PROJECTS,
        validate_projects,
        missing=f"{PROJECTS}: copy toy/projects.example.json to this file and fill every value",
    )


def project(project_id=None):
    """Return the resolved entry of one project, or of the default project when no id is given.

    An unknown id stops the command with a message naming the id and the known ids.
    """
    registry = projects()
    wanted = project_id or registry["default"]
    entry = registry["projects"].get(wanted)
    if entry is None:
        known = ", ".join(sorted(registry["projects"]))
        raise SystemExit(f"projects.{wanted} is not a configured project; the known projects are {known}")
    return entry


def settings(project_id=None):
    """Read `toy/toy.json` and one project from `toy/projects.json` into one merged settings view."""
    merged = read_settings(
        SETTINGS,
        validate_settings,
        missing=f"{SETTINGS}: copy toy/toy.example.json to this file and fill every value",
    )
    merged.update(project(project_id))
    return merged


def rates_off_peak():
    """Report whether `toy/costs.json` marks its rates as off-peak."""
    return bool(json.loads(COSTS.read_text(encoding="utf-8")).get("off_peak"))


def cost_rates(model):
    """The configured rates for a model, in dollars per million tokens."""
    key = f"{model['providerID']}/{model['id']}"
    models = json.loads(COSTS.read_text(encoding="utf-8"))["models"]
    if key not in models:
        raise SystemExit(f"{COSTS} has no cost for {key}")
    return models[key]


# The four token categories, in the order `token_categories` returns them.
CATEGORIES = ("uncached_read", "cached_read", "uncached_write", "cached_write")


def token_categories(tokens):
    """Return one session's provider token counts by cost category.

    The categories are uncached read, cached read, uncached write and cached write. Uncached
    write counts output and reasoning tokens together.
    """
    return {
        "uncached_read": tokens["input"],
        "cached_read": tokens["cache"]["read"],
        "uncached_write": tokens["output"] + tokens.get("reasoning", 0),
        "cached_write": tokens["cache"]["write"],
    }


def category_cost(categories, rates):
    """Return the configured cost of token counts by category, in dollars."""
    return sum(categories[name] * rates[name] for name in categories) / 1_000_000


def token_cost(tokens, rates):
    """The configured cost of one session's tokens, in dollars."""
    return category_cost(token_categories(tokens), rates)
