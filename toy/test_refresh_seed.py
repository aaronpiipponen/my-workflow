"""Test the seed refresh script against synthetic seed repositories."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1]
SCRIPT = WORKFLOW / "toy" / "refresh_seed.py"
INSTRUCTIONS = WORKFLOW / "instructions"
TEMPLATES = WORKFLOW / "setup" / "local.example"
EXPECTED_ARGUMENTS = [
    "--model",
    "meta/muse-ember-1.1#low",
    "--test-kind",
    "browser",
    "--port",
    "8911",
    "--lock",
    "fleet",
    "--lock",
    "toy-physics-serve",
    "--plan",
    "plan-a",
    "--plan",
    "plan-b",
    "--plan",
    "plan-c",
]


def git(repository, *arguments):
    """Run one git command in a repository and return the finished command."""
    return subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )


def commit_all(repository, message):
    """Stage every change in a repository, commit the changes, and return the new tip."""
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "-m", message)
    return git(repository, "rev-parse", "HEAD").stdout.strip()


def read_json(path):
    """Return the parsed JSON object in one file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    """Write one JSON object with two-space indent and a final newline."""
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def build_seed(parent):
    """Build a clean synthetic seed repository in a folder and return its path and tip."""
    repository = Path(parent) / "seed"
    repository.mkdir(parents=True)
    git(repository, "init", "-q", "-b", "seed/workflow")
    git(repository, "config", "user.email", "fixture@example.org")
    git(repository, "config", "user.name", "Seed Fixture")
    shutil.copytree(
        INSTRUCTIONS,
        repository / "instructions",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    publishing = repository / "AGENT-INSTRUCTIONS" / "PUBLISHING"
    publishing.mkdir(parents=True)
    shutil.copyfile(INSTRUCTIONS / "PUBLISHING" / "selection.example.py", publishing / "selection.py")
    for plan in ("plan-a", "plan-b", "plan-c"):
        folder = repository / "AGENT-INSTRUCTIONS" / "PLANS" / plan
        folder.mkdir(parents=True)
        (folder / "full-plan.md").write_text(f"# {plan}\n", encoding="utf-8")
    local = repository / "AGENT-INSTRUCTIONS" / "LOCAL"
    local.mkdir(parents=True)
    for template in sorted(TEMPLATES.iterdir()):
        if template.is_file() and template.name != "README.md":
            shutil.copyfile(template, local / template.name)

    workflow_path = local / "workflow.toml"
    workflow = workflow_path.read_text(encoding="utf-8")
    replacements = {
        "<capture script directory>": "scripts/capture",
        "<interface wording file>": "interface.json",
        "<documentation index or wiki navigation>": "docs/README.md",
        "<documentation checker>": "check-docs",
        "<capture command>": "capture",
        "<browser check command>": "browser-check",
        "<chart command>": "chart",
    }
    for placeholder, value in replacements.items():
        workflow = workflow.replace(placeholder, value)
    if re.search(r"<[A-Za-z][^>\n]*>", workflow):
        raise AssertionError("workflow.toml fixture retains a placeholder token")
    workflow_path.write_text(workflow, encoding="utf-8")

    for slot in sorted(local.glob("*.md")):
        slot.write_text(slot.read_text(encoding="utf-8") + "\nSeed adaptation line.\n", encoding="utf-8")

    entry = {"model": "meta/muse-ember-1.1", "variant": "low"}
    models_path = local / "models.json"
    models = read_json(models_path)
    models["sessions"] = {"default": dict(entry)}
    models["agents"] = {"default": dict(entry)}
    write_json(models_path, models)

    user_test_path = local / "user-test.json"
    user_test = read_json(user_test_path)
    user_test.pop("cli", None)
    user_test.pop("cli_timeout_ms", None)
    user_test["base_url"] = "http://127.0.0.1:8911/"
    user_test["locks"] = ["fleet", "toy-physics-serve"]
    write_json(user_test_path, user_test)

    workspace_path = local / "workspace.json"
    workspace = read_json(workspace_path)
    workspace["docs_root"] = "docs"
    workspace["docs_private"] = "docs/private"
    workspace["resources"] = ["fleet", "toy-physics-serve"]
    workspace["locked_commands"] = {
        "toy-physics-serve": {
            "shell": ["python3 serve.py"],
            "comment_free": 'The toy-physics-serve lock is free. Take it with lock_take ["toy-physics-serve"] "<reason>", then run the command again.',
            "comment_held": 'The toy-physics-serve lock is held by another session. Queue with lock_request ["toy-physics-serve"] "<reason>".',
        }
    }
    write_json(workspace_path, workspace)

    tip = commit_all(repository, "Build the synthetic seed workflow")
    for branch in ("seed/main", "seed/plan-a", "seed/plan-b", "seed/plan-c"):
        git(repository, "branch", branch, tip)
    return repository, tip


def run_refresh(repository, *extra):
    """Run the refresh script against one seed repository with the expected arguments."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--seed", str(repository), *EXPECTED_ARGUMENTS, *extra],
        capture_output=True,
        text=True,
    )


def seed_instruction_defects(repository):
    """Seed the instruction snapshot defects in one synthetic seed repository.

    The defects are a differing instruction file, a missing instruction file, an extra instruction
    file and an extra bytecode file under a `__pycache__` folder.
    """
    instructions = repository / "instructions"
    release = instructions / "BUILDING" / "RELEASE-WORKFLOW.md"
    release.write_text(release.read_text(encoding="utf-8") + "\nStale fixture line.\n", encoding="utf-8")
    (instructions / "PLANNING" / "phase-template.md").unlink()
    (instructions / "stale.txt").write_text("stale\n", encoding="utf-8")
    bytecode = instructions / "SUBAGENTS" / "__pycache__"
    bytecode.mkdir(parents=True, exist_ok=True)
    (bytecode / "gen_agents.cpython-314.pyc").write_bytes(b"bytecode\n")


class RefreshSeedTest(unittest.TestCase):
    """Hold the two synthetic seed refresh checks."""

    def test_check_reports_each_seeded_defect(self):
        """Assert check mode fails each item carrying a seeded defect and writes nothing."""
        with tempfile.TemporaryDirectory() as temporary:
            repository, _tip = build_seed(Path(temporary))
            seed_instruction_defects(repository)
            local = repository / "AGENT-INSTRUCTIONS" / "LOCAL"

            models_path = local / "models.json"
            models = read_json(models_path)
            other = {"model": "meta/other-model", "variant": "low"}
            models["sessions"]["default"] = dict(other)
            models["agents"]["default"] = dict(other)
            write_json(models_path, models)

            (local / "project.md").unlink()
            shutil.copyfile(TEMPLATES / "gates.md", local / "gates.md")

            workspace_path = local / "workspace.json"
            workspace = read_json(workspace_path)
            workspace["resources"] = ["fleet"]
            workspace["locked_commands"]["ghost-lock"] = {
                "shell": ["python3 serve.py"],
                "comment_free": "The ghost lock is free.",
                "comment_held": "The ghost lock is held.",
            }
            write_json(workspace_path, workspace)

            user_test_path = local / "user-test.json"
            user_test = read_json(user_test_path)
            user_test["locks"] = ["fleet", "ghost-lock"]
            user_test["base_url"] = "http://127.0.0.1:9999/"
            write_json(user_test_path, user_test)

            workflow_path = local / "workflow.toml"
            workflow = workflow_path.read_text(encoding="utf-8")
            updated = re.sub(r"\[shell\.review\]\nallow = \[[^\]]*\]\n", "", workflow)
            if updated == workflow or "[shell.review]" in updated:
                raise AssertionError("fixture retains the shell.review section")
            workflow_path.write_text(updated, encoding="utf-8")

            git(repository, "update-ref", "-d", "refs/heads/seed/plan-c")
            seeded_tip = commit_all(repository, "Seed refresh defects")
            result = run_refresh(repository)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            for item in ("instructions", "models", "slots", "locks", "user-test", "agents", "branches"):
                self.assertIn(f"FAIL {item}:", result.stdout)
            self.assertIn("gen_agents.cpython-314.pyc", result.stdout)
            self.assertEqual(git(repository, "status", "--porcelain").stdout, "")
            self.assertEqual(git(repository, "rev-parse", "HEAD").stdout.strip(), seeded_tip)

    def test_apply_repairs_deterministic_fields_in_scratch(self):
        """Assert apply mode repairs the deterministic fields in a scratch clone only."""
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            repository, _tip = build_seed(parent)
            seed_instruction_defects(repository)
            local = repository / "AGENT-INSTRUCTIONS" / "LOCAL"
            (local / "models.json").unlink()
            (repository / "AGENT-INSTRUCTIONS" / "PUBLISHING" / "selection.py").unlink()

            user_test_path = local / "user-test.json"
            user_test = read_json(user_test_path)
            user_test["locks"] = ["fleet"]
            user_test["base_url"] = "http://127.0.0.1:9999/"
            write_json(user_test_path, user_test)

            fixture_tip = commit_all(repository, "Seed fixable refresh defects")
            scratch = parent / "scratch"
            result = run_refresh(repository, "--apply", "--scratch", str(scratch))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("result: PASS", result.stdout)
            self.assertIn("PASS branches:", result.stdout)
            self.assertTrue((scratch / "instructions" / "PLANNING" / "phase-template.md").is_file())
            self.assertFalse((scratch / "instructions" / "stale.txt").exists())
            self.assertFalse(
                any(
                    "__pycache__" in path.parts or path.suffix == ".pyc"
                    for path in (scratch / "instructions").rglob("*")
                )
            )

            entry = {"model": "meta/muse-ember-1.1", "variant": "low"}
            models = read_json(scratch / "AGENT-INSTRUCTIONS" / "LOCAL" / "models.json")
            self.assertEqual(models["sessions"]["default"], entry)
            self.assertEqual(models["agents"]["default"], entry)
            self.assertTrue((scratch / "AGENT-INSTRUCTIONS" / "PUBLISHING" / "selection.py").is_file())

            scratch_user_test = read_json(scratch / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json")
            self.assertEqual(scratch_user_test["base_url"], "http://127.0.0.1:8911/")
            self.assertEqual(scratch_user_test["locks"], ["fleet", "toy-physics-serve"])
            scratch_workspace = read_json(scratch / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json")
            self.assertEqual(scratch_workspace["resources"], ["fleet", "toy-physics-serve"])
            self.assertEqual(
                scratch_workspace["locked_commands"]["toy-physics-serve"],
                {
                    "shell": ["python3 serve.py"],
                    "comment_free": 'The toy-physics-serve lock is free. Take it with lock_take ["toy-physics-serve"] "<reason>", then run the command again.',
                    "comment_held": 'The toy-physics-serve lock is held by another session. Queue with lock_request ["toy-physics-serve"] "<reason>".',
                },
            )
            self.assertEqual(git(scratch, "rev-parse", "HEAD").stdout.strip(), fixture_tip)

            fixture_models = subprocess.run(
                ["git", "-C", str(repository), "cat-file", "-e", "HEAD:AGENT-INSTRUCTIONS/LOCAL/models.json"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(fixture_models.returncode, 0)
            self.assertEqual(git(repository, "status", "--porcelain").stdout, "")
            self.assertEqual(git(repository, "rev-parse", "HEAD").stdout.strip(), fixture_tip)


if __name__ == "__main__":
    unittest.main()
