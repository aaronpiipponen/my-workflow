"""Read the toy harness's settings in `toy/toy.json` and its token rates in `toy/costs.json`.

`toy/toy.example.json` shows the settings file with placeholder values. The rates are dollars per
million tokens for each `provider/model`, in four categories: uncached read, cached read, uncached
write (output and reasoning) and cached write.
"""

import json
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "toy.json"
COSTS = Path(__file__).resolve().parent / "costs.json"


def settings():
    """Read `toy/toy.json` into typed paths and values."""
    raw = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return {
        "seed": Path(raw["seed"]).expanduser(),
        "runs": Path(raw["runs"]).expanduser(),
        "public_repo": raw["public_repo"].rstrip("/"),
        "denied": [str(Path(path).expanduser()) for path in raw["denied_plugins"]],
        "branches": raw["branches"],
        "scratch": Path(raw["scratch"]).expanduser(),
        "model": raw["model"],
        "auto_replies": raw["auto_replies"],
    }


def cost_rates(model):
    """The configured off-peak rates for a model, in dollars per million tokens."""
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
