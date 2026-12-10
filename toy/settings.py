"""Read the toy harness's settings from `toy/toy.json` and `toy/profile.json`, and its token rates from `toy/costs.json`.

`toy/toy.example.json` shows the harness settings file with placeholder values. The rates are dollars per
million tokens for each `provider/model`, in four categories: uncached read, cached read, uncached
write (output and reasoning) and cached write.
"""

import json
import os
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "toy.json"
COSTS = Path(__file__).resolve().parent / "costs.json"
# The repository root. A profile workspace entry derives its instruction tree and its
# default bindings file from this path.
WORKTREE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The integration branch and the three plan branches every run creates.
INTEGRATION = "main"
PLANS = ("plan-a", "plan-b", "plan-c")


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
    """Validate one settings object and return typed paths and values.

    Every key the harness reads must be present with the right type. The first fault stops the
    command with a message naming the settings file and the key.
    """
    if not isinstance(raw, dict):
        raise SystemExit(f"{path} must hold one JSON object")
    for key in ("seed", "runs", "public_repo", "scratch", "model"):
        if not isinstance(raw.get(key), str) or not raw.get(key):
            raise SystemExit(f"{path}: {key} must be a non-empty string")
    for key in ("denied_plugins",):
        value = raw.get(key)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise SystemExit(f"{path}: {key} must be a list of strings")
    replies = raw.get("auto_replies")
    if not isinstance(replies, int) or isinstance(replies, bool) or replies < 1:
        raise SystemExit(f"{path}: auto_replies must be a positive whole number")
    return {
        "seed": Path(raw["seed"]).expanduser(),
        "runs": Path(raw["runs"]).expanduser(),
        "public_repo": raw["public_repo"].rstrip("/"),
        "denied": [str(Path(path).expanduser()) for path in raw["denied_plugins"]],
        "branches": [INTEGRATION, *PLANS],
        "scratch": Path(raw["scratch"]).expanduser(),
        "model": raw["model"],
        "auto_replies": raw["auto_replies"],
    }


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


def settings():
    """Read `toy/toy.json` into typed paths and values."""
    return read_settings(
        SETTINGS,
        validate_settings,
        missing=f"{SETTINGS}: copy toy/toy.example.json to this file and fill every value",
    )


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
