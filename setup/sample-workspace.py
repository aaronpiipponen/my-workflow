"""Create a filled sample workspace and check it, as the CI job and a developer would.

Usage::

    python setup/sample-workspace.py

The workspace check treats a slot that still equals its template as unfilled, which every freshly
created workspace is. This script creates one in a temporary directory, fills each slot with
placeholder values and the bound section headings, stamps the agents from those slots and then runs
``setup-workspace.py --check`` on it. It also reads the stamped user story tester, writer and
report merger and checks the hidden tools and permissions their sources declare. A failure there is
a real defect in the links, the slot templates, the section bindings or the agent generation, and it
is reported as this script's exit code. The temporary workspace is removed afterwards.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SETUP = Path(__file__).resolve().parent
WORKFLOW = SETUP.parent
TEMPLATES = SETUP / "local.example"

sys.path.insert(0, str(WORKFLOW / "instructions" / "SUBAGENTS"))
from gen_agents import TOOL_GROUPS  # noqa: E402

# The rules slot is bound by section number, so a filled copy keeps those headings and adds the
# unnumbered remainder as one title-addressed section.
RULES_SLOT = "repo-rules-domain.md"
RULES_TEXT = (
    "## 1. What this repo is\n\nSample text.\n\n"
    "## 2. Hard invariants: never violate\n\nSample text.\n\n"
    "## 3. Code style and documentation\n\nSample text.\n\n"
    "## 3b. Test and review exceptions\n\nSample text.\n"
)
# Every skill or tool template placeholder, replaced with a harmless sample value.
PLACEHOLDERS = (
    ("<capture script directory>", "tools"),
    ("<interface wording file>", "web/src/wording.ts"),
    ("<documentation index or wiki navigation>", "config/wiki.json"),
    ("<documentation checker>", "node tools/docs/check.mjs"),
    ("<capture command>", "node tools/docs/captures/retake.mjs"),
    ("<browser check command>", "npm --prefix web run browser:check"),
)


# The tools a user story tester must never reach, named by its `deny-tools` frontmatter.
DENY_TOOLS = (
    "read",
    "glob",
    "grep",
    "webfetch",
    "websearch",
    "skill",
    "subagent",
    "subagent_foreground",
    *TOOL_GROUPS["hold"],
    *TOOL_GROUPS["channel"],
    "lock_take",
    "lock_request",
    "lock_release",
    "lock_list",
    "lock_wait",
    *TOOL_GROUPS["phase"],
    "shell",
    "browser",
    "execute",
)
# The visual browser tools the tester reaches, from the generator's one tool group.
BROWSER_TOOLS = TOOL_GROUPS["tester_browser_*"]


def run(*args: str, cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, text=True, capture_output=True)


def agent_findings(workspace: Path) -> list[str]:
    """Check the permissions stamped for the user story writer, tester and report merger."""
    agents = workspace / ".opencode" / "agents"
    tester = agents / "user-tester.md"
    writer = agents / "user-story-writer.md"
    merger = agents / "user-report-merger.md"
    if not tester.is_file() or not writer.is_file() or not merger.is_file():
        return ["NEEDS (the user test agents were not stamped)"]
    findings = []
    text = tester.read_text(encoding="utf-8")
    for tool in DENY_TOOLS:
        if tool == "browser":
            if '  - action: browser\n    resource: "*"\n    effect: deny' not in text:
                findings.append("NEEDS (user-tester does not hide the built-in browser)")
            continue
        if f"  {tool}: false" not in text:
            findings.append(f"NEEDS (user-tester does not hide {tool})")
    for tool in BROWSER_TOOLS:
        if f'  - action: {tool}\n    resource: "*"\n    effect: allow' not in text:
            findings.append(f"NEEDS (user-tester cannot reach {tool})")
    if "tester_close" in text:
        findings.append("NEEDS (user-tester can close itself)")
    if 'resource: "AGENT-INSTRUCTIONS/PLANS/*/user-stories/*/*/report-*.md"' not in text:
        findings.append("NEEDS (user-tester cannot edit its report)")
    writer_text = writer.read_text(encoding="utf-8")
    if "mode: all" not in writer_text or 'resource: "AGENT-INSTRUCTIONS/PLANS/*/user-stories/**"' not in writer_text:
        findings.append("NEEDS (user-story-writer is missing its mode or its suite write)")
    merger_text = merger.read_text(encoding="utf-8")
    if "mode: all" not in merger_text or 'resource: "AGENT-INSTRUCTIONS/PLANS/*/user-stories/report.md"' not in merger_text:
        findings.append("NEEDS (user-report-merger is missing its mode or its report write)")
    return findings


def fill(workspace: Path) -> None:
    """Replace the sample workspace's template slots with filled, valid values."""
    local = workspace / "AGENT-INSTRUCTIONS" / "LOCAL"
    for slot in sorted(local.glob("*.md")):
        slot.write_text(RULES_TEXT if slot.name == RULES_SLOT else "## Filled\n\nSample text.\n", encoding="utf-8")
    models = json.loads((TEMPLATES / "models.json").read_text(encoding="utf-8"))
    for group in ("sessions", "agents"):
        for entry in models[group].values():
            entry["model"] = "sample/model"
            entry.pop("variant", None)
    (local / "models.json").write_text(json.dumps(models, indent=2) + "\n", encoding="utf-8")
    workflow = (TEMPLATES / "workflow.toml").read_text(encoding="utf-8")
    for placeholder, value in PLACEHOLDERS:
        workflow = workflow.replace(placeholder, value)
    (local / "workflow.toml").write_text(workflow, encoding="utf-8")
    workspace_settings = json.loads((TEMPLATES / "workspace.json").read_text(encoding="utf-8"))
    workspace_settings["docs_root"] = "docs"
    workspace_settings["docs_private"] = "docs/private"
    (local / "workspace.json").write_text(json.dumps(workspace_settings, indent=2) + "\n", encoding="utf-8")
    tester_settings = json.loads((TEMPLATES / "user-test.json").read_text(encoding="utf-8"))
    tester_settings["base_url"] = "http://localhost:8080"
    (local / "user-test.json").write_text(json.dumps(tester_settings, indent=2) + "\n", encoding="utf-8")


def validate_settings(workspace: Path) -> str | None:
    """Run the settings readers over the sample root; return their error text, or None."""
    settings = WORKFLOW / "plugins" / "shared" / "settings.js"
    script = (
        f"import {{ readSettings, readUserTestConfig }} from {json.dumps(settings.as_uri())};\n"
        "readSettings(process.env.SAMPLE_ROOT);\n"
        "readUserTestConfig(process.env.SAMPLE_ROOT);\n"
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=WORKFLOW,
        env={**os.environ, "SAMPLE_ROOT": str(workspace)},
        text=True,
        capture_output=True,
    )
    if result.returncode == 0:
        return None
    return (result.stderr or result.stdout).strip()


def main(argv: list[str]) -> int:
    if any(value in ("--help", "-h") for value in argv):
        print(__doc__.strip())
        return 0
    if argv:
        print("usage: sample-workspace.py", file=sys.stderr)
        return 2
    return sample()


def sample() -> int:
    with tempfile.TemporaryDirectory(prefix="sample-workspace-") as temporary:
        workspace = Path(temporary) / "ws"
        workspace.mkdir()
        # The setup registers the workspace it links in the plugin's workspace list. The sample keeps
        # that registry in its temporary directory, so a run never touches the live one.
        env = {**os.environ, "WORKFLOW_BINDINGS": str(Path(temporary) / "bindings.json")}
        created = run(str(SETUP / "setup-workspace.py"), str(workspace), cwd=WORKFLOW, env=env)
        if created.returncode != 0:
            sys.stderr.write(created.stdout + created.stderr)
            print("sample-workspace: the setup itself failed", file=sys.stderr)
            return created.returncode
        fill(workspace)
        invalid = validate_settings(workspace)
        if invalid:
            print(invalid, file=sys.stderr)
            print("sample-workspace: the sample settings do not validate", file=sys.stderr)
            return 1
        stamped = run("AGENT-INSTRUCTIONS/SUBAGENTS/gen_agents.py", cwd=workspace)
        if stamped.returncode != 0:
            sys.stderr.write(stamped.stdout + stamped.stderr)
            print("sample-workspace: stamping the agents failed", file=sys.stderr)
            return stamped.returncode
        problems = agent_findings(workspace)
        if problems:
            for problem in problems:
                print(problem)
            print("sample-workspace: the stamped user story agents miss their permissions", file=sys.stderr)
            return 1
        checked = run(str(SETUP / "setup-workspace.py"), "--check", str(workspace), cwd=WORKFLOW, env=env)
        failures = [line for line in checked.stdout.splitlines() if not line.startswith(("ok", "local", "unused"))]
        for line in failures:
            print(line)
        print(f"sample-workspace: {len(failures)} finding(s)")
        return checked.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
