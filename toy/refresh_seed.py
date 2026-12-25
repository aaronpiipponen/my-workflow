"""Check one toy seed workflow side and refresh its deterministic fields in a scratch clone.

Usage:
    python toy/refresh_seed.py --seed <seed-repository> --model <provider>/<model>#<variant>
        --test-kind <cli|browser> [--port <n>] [--lock <name>]... --plan <plan-id>...
        [--integration <branch>] [--apply --scratch <dir>]

`--seed` names the seed repository holding branch `seed/workflow`.
`--model` names the expected model as `<provider>/<model>`, with an optional `#<variant>` suffix.
`--test-kind` names the expected test kind, `cli` or `browser`.
`--port` names the expected port for a browser test.
`--lock` names one expected lock, repeated for each lock.
`--plan` names one expected plan id, repeated for each plan.
`--integration` names the seed integration branch, default `main`, whose plan branches must match
`seed/<branch>`.
`--apply` clones branch `seed/workflow` into the scratch directory and synchronizes it.
`--scratch` names the scratch clone directory for `--apply`.

Check mode reads branch `seed/workflow` from the seed repository and writes nothing to the
seed repository. Apply mode clones that branch into the scratch directory, synchronizes the
deterministic fields named in the usage block, prints the clone status and diff summary, and
prints the check report for the scratch clone. The script commits nothing and pushes nothing.
"""

import argparse
import copy
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

# Repository root that holds this script.
WORKFLOW = Path(__file__).resolve().parents[1]
# Source instruction tree that the seed's `instructions/` folder mirrors.
SOURCE_INSTRUCTIONS = WORKFLOW / "instructions"
# Template files for the seed's `AGENT-INSTRUCTIONS/LOCAL` slots.
TEMPLATES = WORKFLOW / "setup" / "local.example"
# Seed branch holding the workflow side.
SEED_BRANCH = "seed/workflow"
# JSON slot file names under `AGENT-INSTRUCTIONS/LOCAL`.
TOOL_SLOTS = ("models.json", "workspace.json", "user-test.json")
# Pattern for a placeholder token inside a string value.
PLACEHOLDER = re.compile(r"<[A-Za-z][^>\n]*>")


@dataclass(frozen=True)
class Expected:
    """The expected seed values the checks compare against."""

    model: str
    variant: str | None
    test_kind: str
    port: int | None
    locks: tuple
    plans: tuple
    integration: str

    @property
    def model_ref(self):
        """Return the expected model reference with its variant when a variant is present."""
        return format_model(self.model, self.variant)

    @property
    def base_url(self):
        """Return the expected browser address for the expected port."""
        return f"http://127.0.0.1:{self.port}/"


def format_model(model, variant):
    """Return one model reference from a model name and a variant."""
    return f"{model}#{variant}" if variant else model


def model_entry(expected):
    """Return one fresh model entry object for the expected model."""
    entry = {"model": expected.model}
    if expected.variant:
        entry["variant"] = expected.variant
    return entry


def normalize_entry(entry):
    """Return a model entry as a model and variant pair, or None for a malformed entry."""
    if isinstance(entry, str):
        if "#" in entry:
            model, variant = entry.rsplit("#", 1)
            return model, variant
        return entry, None
    if isinstance(entry, dict):
        model = entry.get("model")
        variant = entry.get("variant")
        if not isinstance(model, str):
            return None
        if variant is not None and not isinstance(variant, str):
            return None
        return model, variant
    return None


def describe_entry(entry):
    """Return the model reference a model entry names, for a check detail."""
    normalized = normalize_entry(entry)
    if normalized is not None:
        return format_model(normalized[0], normalized[1])
    if isinstance(entry, dict) and isinstance(entry.get("model"), str):
        return entry["model"]
    return type(entry).__name__


def relative_files(root, skip_cache=True):
    """Return the files under a root keyed by relative POSIX path.

    Entries under a `__pycache__` folder are skipped when `skip_cache` is true.
    """
    root = Path(root)
    if not root.is_dir():
        return {}
    files = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if skip_cache and "__pycache__" in relative.parts:
            continue
        files[relative.as_posix()] = path
    return files


def source_instruction_files():
    """Return the source instruction files Git does not ignore, keyed by relative POSIX path.

    A seed is published, so a file ignored in this checkout never enters one.
    """
    result = subprocess.run(
        ["git", "-C", str(SOURCE_INSTRUCTIONS), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
    )
    names = sorted(set(result.stdout.split("\0")) - {""})
    return {name: SOURCE_INSTRUCTIONS / name for name in names if (SOURCE_INSTRUCTIONS / name).is_file()}


def load_json_slot(root, name):
    """Return a status and parsed value for one LOCAL JSON slot."""
    path = Path(root) / "AGENT-INSTRUCTIONS" / "LOCAL" / name
    if not path.is_file():
        return "missing", None
    try:
        return "ok", json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "invalid", None


def placeholder_tokens(value, exempt_keys=("comment_free", "comment_held")):
    """Return the placeholder tokens in parsed string values, ignoring _comment keys.

    The `comment_free` and `comment_held` lock comment fields carry the coordinator's literal
    `"<reason>"` token, so values under those keys are not placeholders.
    """
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and (key.startswith("_comment") or key in exempt_keys):
                continue
            found.extend(placeholder_tokens(item, exempt_keys))
    elif isinstance(value, list):
        for item in value:
            found.extend(placeholder_tokens(item, exempt_keys))
    elif isinstance(value, str):
        found.extend(match.group(0) for match in PLACEHOLDER.finditer(value))
    return found


def is_number(value):
    """Return whether a value is a number other than a boolean."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def instructions_item(root):
    """Compare the instructions snapshot under a tree against the source instructions."""
    source = source_instruction_files()
    destination = relative_files(Path(root) / "instructions", skip_cache=False)
    differing = sorted(
        name
        for name in source.keys() & destination.keys()
        if source[name].read_bytes() != destination[name].read_bytes()
    )
    missing = sorted(source.keys() - destination.keys())
    extra = sorted(destination.keys() - source.keys())
    if not differing and not missing and not extra:
        return "instructions", True, f"{len(source)} files identical"

    def count_and_list(label, names):
        detail = f"{len(names)} {label}"
        if names:
            detail += f" ({', '.join(names)})"
        return detail

    detail = ", ".join(
        [
            count_and_list("differing", differing),
            count_and_list("missing", missing),
            count_and_list("extra", extra),
        ]
    )
    return "instructions", False, detail


def slots_item(root, json_slots):
    """Check that every template slot is present under LOCAL and filled."""
    breaches = []
    notes = []
    templates = relative_files(TEMPLATES)
    local = Path(root) / "AGENT-INSTRUCTIONS" / "LOCAL"
    for relative in sorted(templates):
        if relative == "README.md":
            continue
        path = local / relative
        if not path.is_file():
            breaches.append(f"missing {relative}")
            continue
        content = path.read_bytes()
        if not content.strip():
            if relative in TOOL_SLOTS or relative == "workflow.toml":
                breaches.append(f"{relative} is empty")
            elif relative.endswith(".md"):
                notes.append(f"{relative} is empty (unused slot)")
        if content == templates[relative].read_bytes():
            breaches.append(f"{relative} is byte-identical to its template")
        if relative in TOOL_SLOTS:
            status, data = json_slots[relative]
            if status == "ok":
                tokens = placeholder_tokens(data)
                if tokens:
                    breaches.append(f"{relative} holds placeholder {tokens[0]}")
        elif relative == "workflow.toml":
            try:
                parsed = tomllib.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
                breaches.append(f"{relative} does not parse ({error})")
            else:
                tokens = placeholder_tokens(parsed)
                if tokens:
                    breaches.append(f"{relative} holds placeholder {tokens[0]}")
    parts = breaches + notes
    if breaches:
        return "slots", False, "; ".join(parts)
    detail = "every slot present and filled"
    if notes:
        detail += f", {', '.join(notes)}"
    return "slots", True, detail


def json_item(root, json_slots):
    """Check that each present LOCAL JSON slot parses as one JSON object."""
    breaches = []
    checked = 0
    for name in TOOL_SLOTS:
        path = Path(root) / "AGENT-INSTRUCTIONS" / "LOCAL" / name
        if not path.is_file():
            continue
        status, data = json_slots[name]
        if status != "ok":
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                breaches.append(f"{name}: {error}")
            except (OSError, UnicodeDecodeError) as error:
                breaches.append(f"{name}: {error}")
            continue
        if not isinstance(data, dict):
            breaches.append(f"{name} is not a JSON object")
            continue
        checked += 1
    if breaches:
        return "json", False, "; ".join(breaches)
    return "json", True, f"{checked} JSON files parse as objects"


def models_item(json_slots, expected):
    """Check that every model entry names the expected model and variant."""
    status, data = json_slots["models.json"]
    if status != "ok" or not isinstance(data, dict):
        return "models", False, "not checked: models.json missing or invalid"
    breaches = []
    wanted = (expected.model, expected.variant)
    for table_name in ("sessions", "agents"):
        table = data.get(table_name)
        if not isinstance(table, dict):
            breaches.append(f"{table_name} table missing or not an object")
            continue
        if "default" not in table:
            breaches.append(f"{table_name}.default missing")
        for key, entry in table.items():
            if normalize_entry(entry) != wanted:
                breaches.append(
                    f"{table_name}.{key} is {describe_entry(entry)} but expected {expected.model_ref}"
                )
    if breaches:
        return "models", False, "; ".join(breaches)
    return "models", True, f"every entry names {expected.model_ref}"


def user_test_item(json_slots, expected):
    """Check the user test fields against the expected test kind, port and locks."""
    status, data = json_slots["user-test.json"]
    if status != "ok" or not isinstance(data, dict):
        return "user-test", False, "not checked: user-test.json missing or invalid"
    breaches = []
    max_pairs = data.get("max_pairs")
    if not isinstance(max_pairs, int) or isinstance(max_pairs, bool) or max_pairs < 1:
        breaches.append("max_pairs must be an integer of 1 or more")
    min_free_gib = data.get("min_free_gib")
    if not is_number(min_free_gib) or min_free_gib <= 0:
        breaches.append("min_free_gib must be a number above 0")
    locks = data.get("locks")
    if not isinstance(locks, list) or any(not isinstance(name, str) or not name for name in locks):
        breaches.append("locks must be a list of non-empty strings")
    else:
        missing = sorted(set(expected.locks) - set(locks))
        extra = sorted(set(locks) - set(expected.locks))
        if missing:
            breaches.append(f"locks missing {', '.join(missing)}")
        if extra:
            breaches.append(f"locks extra {', '.join(extra)}")
    if expected.test_kind == "browser":
        if data.get("base_url") != expected.base_url:
            actual = data.get("base_url", "missing")
            breaches.append(f"base_url is {actual} but expected {expected.base_url}")
    else:
        cli = data.get("cli")
        if not isinstance(cli, list) or not cli or any(
            not isinstance(command, str) or not command for command in cli
        ):
            breaches.append("cli must be a non-empty list of non-empty strings")
        if "base_url" in data and (not isinstance(data["base_url"], str) or not data["base_url"].strip()):
            breaches.append("base_url must be a non-empty string when present")
    if breaches:
        return "user-test", False, "; ".join(breaches)
    return "user-test", True, f"{expected.test_kind} fields match the expected values"


def locks_item(json_slots, expected):
    """Check the workspace lock fields and the user test lock membership."""
    breaches = []
    status, data = json_slots["workspace.json"]
    if status != "ok" or not isinstance(data, dict):
        return "locks", False, "not checked: workspace.json missing or invalid"
    resources = data.get("resources")
    if not isinstance(resources, list) or any(
        not isinstance(name, str) or not name for name in resources
    ):
        breaches.append("resources must be a list of non-empty strings")
        resource_names = set()
    else:
        resource_names = set(resources)
    user_status, user_data = json_slots["user-test.json"]
    if user_status == "ok" and isinstance(user_data, dict) and isinstance(user_data.get("locks"), list):
        seen = set()
        for name in user_data["locks"]:
            if isinstance(name, str) and name not in seen:
                seen.add(name)
                if name not in resource_names:
                    breaches.append(f"lock {name} is not in resources")
    else:
        breaches.append("user-test lock membership not checked: user-test.json missing or invalid")
    locked = data.get("locked_commands", {})
    if not isinstance(locked, dict):
        breaches.append("locked_commands must be an object")
    else:
        for resource, entry in locked.items():
            if resource not in resource_names:
                breaches.append(f"locked_commands names {resource}, which is not in resources")
            if not isinstance(entry, dict):
                breaches.append(f"locked_commands.{resource} must be an object")
                continue
            shell = entry.get("shell")
            if not isinstance(shell, list) or not shell or any(
                not isinstance(pattern, str) or not pattern for pattern in shell
            ):
                breaches.append(
                    f"locked_commands.{resource}.shell must be a non-empty list of non-empty patterns"
                )
            else:
                for pattern in shell:
                    try:
                        re.compile(pattern)
                    except re.error as error:
                        breaches.append(
                            f"locked_commands.{resource}.shell pattern {pattern} does not compile ({error.msg})"
                        )
            for field in ("comment_free", "comment_held"):
                value = entry.get(field)
                if not isinstance(value, str) or not value.strip():
                    breaches.append(f"locked_commands.{resource}.{field} must be a non-empty string")
    valid_intervals = {}
    for key in ("lock_reminder_minutes", "lock_reminder_short_minutes"):
        value = data.get(key)
        if not is_number(value) or value <= 0:
            breaches.append(f"{key} must be a number above 0")
        else:
            valid_intervals[key] = value
    if len(valid_intervals) == 2 and not (
        valid_intervals["lock_reminder_short_minutes"] < valid_intervals["lock_reminder_minutes"]
    ):
        breaches.append("lock_reminder_short_minutes must be smaller than lock_reminder_minutes")
    if breaches:
        return "locks", False, "; ".join(breaches)
    return "locks", True, "every user-test lock appears in resources and locked_commands entries are valid"


def selection_item(root):
    """Check that the publishing selection script is present and compiles."""
    path = Path(root) / "AGENT-INSTRUCTIONS" / "PUBLISHING" / "selection.py"
    if not path.is_file():
        return "selection", False, "selection.py missing"
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except SyntaxError as error:
        return "selection", False, f"selection.py does not compile ({error.msg})"
    except (OSError, UnicodeDecodeError) as error:
        return "selection", False, f"selection.py does not compile ({type(error).__name__})"
    return "selection", True, "selection.py compiles"


def plans_item(root, expected):
    """Check that every expected plan folder holds a full plan."""
    missing = [
        plan
        for plan in expected.plans
        if not (Path(root) / "AGENT-INSTRUCTIONS" / "PLANS" / plan / "full-plan.md").is_file()
    ]
    if missing:
        return "plans", False, f"missing plans: {', '.join(missing)}"
    return "plans", True, f"{len(expected.plans)} plans present"


def branches_item(seed, expected):
    """Check that every plan branch matches the seed integration branch commit.

    The seed integration branch is `seed/<integration>` and each plan branch is `seed/<plan>`.
    Missing branches and plan branches at another commit are reported.
    """
    result = subprocess.run(
        [
            "git", "-C", str(seed), "for-each-ref",
            "--format=%(refname:short) %(objectname)", "refs/heads/seed/",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return "branches", False, last_output_line(result)
    commits = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        name, _space, sha = line.partition(" ")
        commits[name] = sha
    integration = f"seed/{expected.integration}"
    if integration not in commits:
        return "branches", False, f"missing {integration}"
    missing = [f"seed/{plan}" for plan in expected.plans if f"seed/{plan}" not in commits]
    stale = [
        f"seed/{plan}"
        for plan in expected.plans
        if f"seed/{plan}" in commits and commits[f"seed/{plan}"] != commits[integration]
    ]
    if missing or stale:
        parts = []
        if missing:
            parts.append(f"missing: {', '.join(missing)}")
        if stale:
            parts.append(f"stale: {', '.join(stale)}")
        return "branches", False, "; ".join(parts)
    return "branches", True, f"{len(expected.plans)} plan branches match {integration}"


def last_output_line(result):
    """Return the last non-empty output line of a finished command, truncated to 200 characters."""
    combined = (result.stdout or "") + (result.stderr or "")
    lines = [line for line in combined.splitlines() if line.strip()]
    if not lines:
        return f"command exited {result.returncode} with no output"
    return lines[-1][:200]


def agents_item(root):
    """Stamp agents in a temporary copy with the generator and then check the copy."""
    try:
        with tempfile.TemporaryDirectory() as temporary:
            copied = Path(temporary) / "tree"
            shutil.copytree(root, copied, symlinks=True)
            link = copied / "AGENT-INSTRUCTIONS" / "SUBAGENTS"
            if link.is_symlink() or link.is_file():
                link.unlink()
            elif link.is_dir():
                shutil.rmtree(link)
            link.symlink_to(copied / "instructions" / "SUBAGENTS", target_is_directory=True)
            generator = str(link / "gen_agents.py")
            for arguments in ([], ["--check"]):
                result = subprocess.run(
                    [sys.executable, generator, *arguments],
                    cwd=str(copied),
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    return "agents", False, last_output_line(result)
    except (OSError, shutil.Error) as error:
        return "agents", False, str(error)[:200]
    return "agents", True, "generator stamps agents and the check passes"


def check_tree(root, expected, extra_items=()):
    """Check one extracted seed tree, print one line per item, and return the items.

    `extra_items` are additional `(name, ok, detail)` items appended after the tree checks.
    """
    root = Path(root)
    json_slots = {name: load_json_slot(root, name) for name in TOOL_SLOTS}
    items = [
        instructions_item(root),
        slots_item(root, json_slots),
        json_item(root, json_slots),
        models_item(json_slots, expected),
        user_test_item(json_slots, expected),
        locks_item(json_slots, expected),
        selection_item(root),
        plans_item(root, expected),
        agents_item(root),
        *extra_items,
    ]
    failures = 0
    for name, ok, detail in items:
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
        if not ok:
            failures += 1
    if failures:
        print(f"result: FAIL ({failures} items)")
    else:
        print("result: PASS")
    return items


def write_json(path, data):
    """Write one JSON file with two-space indent and a final newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_json_object(path):
    """Return the object in one JSON file, or None when the file is missing or invalid."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def mirror_instructions(scratch):
    """Mirror the source instructions onto the scratch instructions folder."""
    destination = Path(scratch) / "instructions"
    source = source_instruction_files()
    present = relative_files(destination, skip_cache=False)
    for relative in sorted(set(present) - set(source)):
        present[relative].unlink()
    for relative, source_path in source.items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target)
    if destination.is_dir():
        directories = sorted(
            (path for path in destination.rglob("*") if path.is_dir()),
            key=lambda path: len(path.parts),
            reverse=True,
        )
        for directory in directories:
            try:
                directory.rmdir()
            except OSError:
                pass


def apply_sync(scratch, expected):
    """Synchronize the deterministic seed fields into a scratch clone and write nothing else."""
    scratch = Path(scratch)
    mirror_instructions(scratch)
    selection = scratch / "AGENT-INSTRUCTIONS" / "PUBLISHING" / "selection.py"
    if not selection.exists():
        selection.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE_INSTRUCTIONS / "PUBLISHING" / "selection.example.py", selection)

    local = scratch / "AGENT-INSTRUCTIONS" / "LOCAL"
    models_path = local / "models.json"
    if not models_path.exists():
        write_json(
            models_path,
            {
                "sessions": {"default": model_entry(expected)},
                "agents": {"default": model_entry(expected)},
            },
        )
    else:
        data = load_json_object(models_path)
        if data is not None and all(
            name not in data or isinstance(data[name], dict) for name in ("sessions", "agents")
        ):
            original = copy.deepcopy(data)
            for table_name in ("sessions", "agents"):
                table = data.setdefault(table_name, {})
                for key in list(table):
                    table[key] = model_entry(expected)
                table["default"] = model_entry(expected)
            if data != original:
                write_json(models_path, data)

    user_test_path = local / "user-test.json"
    if not user_test_path.exists():
        data = {"locks": list(expected.locks), "max_pairs": 3, "min_free_gib": 4}
        if expected.test_kind == "browser":
            data["base_url"] = expected.base_url
        write_json(user_test_path, data)
    else:
        data = load_json_object(user_test_path)
        if data is not None:
            original = copy.deepcopy(data)
            data["locks"] = list(expected.locks)
            if expected.test_kind == "browser":
                data["base_url"] = expected.base_url
            if "max_pairs" not in data:
                data["max_pairs"] = 3
            if "min_free_gib" not in data:
                data["min_free_gib"] = 4
            if expected.test_kind == "cli" and "cli_timeout_ms" not in data:
                data["cli_timeout_ms"] = 120000
            if data != original:
                write_json(user_test_path, data)

    workspace_path = local / "workspace.json"
    if workspace_path.exists():
        data = load_json_object(workspace_path)
        if data is not None:
            original = copy.deepcopy(data)
            workspace_locks = list(expected.locks)
            resources = data.get("resources")
            if not isinstance(resources, list):
                data["resources"] = list(workspace_locks)
            else:
                for name in workspace_locks:
                    if name not in resources:
                        resources.append(name)
            if data != original:
                write_json(workspace_path, data)


def build_parser():
    """Build the command line parser for the seed check and apply modes."""
    parser = argparse.ArgumentParser(prog="refresh_seed.py")
    parser.add_argument("--seed", required=True, help="seed repository holding branch seed/workflow")
    parser.add_argument(
        "--model", required=True, help="expected model as <provider>/<model> with an optional #<variant>"
    )
    parser.add_argument("--test-kind", required=True, choices=("cli", "browser"), help="expected test kind")
    parser.add_argument("--port", type=int, default=None, help="port for a browser test")
    parser.add_argument("--lock", action="append", default=[], dest="locks", metavar="NAME", help="expected lock name")
    parser.add_argument("--plan", action="append", required=True, dest="plans", metavar="PLAN-ID", help="expected plan id")
    parser.add_argument(
        "--integration", default="main", metavar="BRANCH",
        help="seed integration branch name; plan branches must match seed/<BRANCH> (default: main)",
    )
    parser.add_argument("--apply", action="store_true", help="clone into --scratch and synchronize it")
    parser.add_argument("--scratch", default=None, help="scratch clone directory for --apply")
    return parser


def parse_model(parser, value):
    """Return a model name and variant from one --model argument."""
    if "#" in value:
        model, variant = value.rsplit("#", 1)
        if not variant:
            parser.error("--model variant after # must not be empty")
    else:
        model, variant = value, None
    provider, separator, rest = model.partition("/")
    if not separator or not provider or not rest:
        parser.error("--model must name <provider>/<model> with an optional #<variant> suffix")
    return model, variant


def seed_branch_present(seed):
    """Return whether a seed repository holds branch seed/workflow."""
    result = subprocess.run(
        ["git", "-C", str(seed), "rev-parse", "--verify", f"refs/heads/{SEED_BRANCH}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def check_seed(seed, expected):
    """Extract branch seed/workflow from a seed repository and check the extracted tree."""
    archive = subprocess.run(
        ["git", "-C", str(seed), "archive", "--format=tar", SEED_BRANCH],
        capture_output=True,
    )
    if archive.returncode != 0:
        result = SimpleNamespace(
            stdout="",
            stderr=archive.stderr.decode("utf-8", "replace"),
            returncode=archive.returncode,
        )
        print(f"error: could not archive {SEED_BRANCH} from {seed}: {last_output_line(result)}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as temporary:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as bundle:
            bundle.extractall(temporary, filter="data")
        items = check_tree(Path(temporary), expected, [branches_item(seed, expected)])
    return 1 if any(not ok for _, ok, _ in items) else 0


def git_output(scratch, arguments):
    """Run one git command in the scratch clone and return its standard output."""
    result = subprocess.run(
        ["git", "-C", str(scratch), *arguments],
        capture_output=True,
        text=True,
    )
    return result.stdout or ""


def apply_seed(seed, scratch, expected):
    """Clone branch seed/workflow into a scratch directory, synchronize it, and check it."""
    clone = subprocess.run(
        ["git", "clone", "-q", "--single-branch", "--branch", SEED_BRANCH, "--no-tags", str(seed), str(scratch)],
        capture_output=True,
        text=True,
    )
    if clone.returncode != 0:
        print(last_output_line(clone), file=sys.stderr)
        return 2
    apply_sync(scratch, expected)
    status = git_output(scratch, ["status", "--porcelain"])
    diff_stat = git_output(scratch, ["diff", "--stat"])
    if status:
        sys.stdout.write(status if status.endswith("\n") else status + "\n")
    if diff_stat:
        sys.stdout.write(diff_stat if diff_stat.endswith("\n") else diff_stat + "\n")
    if not status and not diff_stat:
        print("no changes")
    items = check_tree(scratch, expected, [branches_item(seed, expected)])
    return 1 if any(not ok for _, ok, _ in items) else 0


def main(argv):
    """Run the seed check or apply mode and return the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.test_kind == "browser" and args.port is None:
        parser.error("--port is required for --test-kind browser")
    if args.test_kind == "cli" and args.port is not None:
        parser.error("--port is refused for --test-kind cli")
    if args.apply and not args.scratch:
        parser.error("--apply requires --scratch")
    if args.scratch and not args.apply:
        parser.error("--scratch requires --apply")
    model, variant = parse_model(parser, args.model)
    for source_root in (SOURCE_INSTRUCTIONS, TEMPLATES):
        if not source_root.is_dir():
            print(f"error: source root {source_root} is missing", file=sys.stderr)
            return 2
    expected = Expected(
        model=model,
        variant=variant,
        test_kind=args.test_kind,
        port=args.port,
        locks=tuple(args.locks),
        plans=tuple(args.plans),
        integration=args.integration,
    )
    seed = Path(args.seed).expanduser()
    if not seed_branch_present(seed):
        print(f"error: {seed} has no branch {SEED_BRANCH}", file=sys.stderr)
        return 2
    if not args.apply:
        return check_seed(seed, expected)
    scratch = Path(args.scratch).expanduser()
    if scratch.exists() and (not scratch.is_dir() or any(scratch.iterdir())):
        print(f"error: scratch {scratch} exists and is not an empty directory", file=sys.stderr)
        return 2
    return apply_seed(seed, scratch, expected)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
