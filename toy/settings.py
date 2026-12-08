"""Read the toy harness's settings in `toy/toy.json` and its token rates in `toy/costs.json`.

`toy/toy.example.json` shows the settings file with placeholder values. The rates are dollars per
million tokens for each `provider/model`, in four categories: uncached read, cached read, uncached
write (output and reasoning) and cached write.
"""

import json
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "toy.json"
COSTS = Path(__file__).resolve().parent / "costs.json"
# The integration branch and the three plan branches every run creates.
INTEGRATION = "main"
PLANS = ("plan-a", "plan-b", "plan-c")


def validate(raw):
    """Validate one settings object and return typed paths and values.

    Every key the harness reads must be present with the right type. The first fault stops the
    command with a message naming the settings file and the key.
    """
    if not isinstance(raw, dict):
        raise SystemExit(f"{SETTINGS} must hold one JSON object")
    for key in ("seed", "runs", "public_repo", "scratch", "model"):
        if not isinstance(raw.get(key), str):
            raise SystemExit(f"{SETTINGS}: {key} must be a string")
    for key in ("denied_plugins",):
        value = raw.get(key)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise SystemExit(f"{SETTINGS}: {key} must be a list of strings")
    replies = raw.get("auto_replies")
    if not isinstance(replies, int) or isinstance(replies, bool) or replies < 1:
        raise SystemExit(f"{SETTINGS}: auto_replies must be a positive whole number")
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


def settings():
    """Read `toy/toy.json` into typed paths and values."""
    return validate(json.loads(SETTINGS.read_text(encoding="utf-8")))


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


def token_cost(tokens, rates):
    """The configured cost of one session's tokens, in dollars."""
    return (
        tokens["input"] * rates["uncached_read"]
        + tokens["cache"]["read"] * rates["cached_read"]
        + (tokens["output"] + tokens.get("reasoning", 0)) * rates["uncached_write"]
        + tokens["cache"]["write"] * rates["cached_write"]
    ) / 1_000_000
