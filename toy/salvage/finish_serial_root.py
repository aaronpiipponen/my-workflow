"""Finish the reconstructed serial half root: apply its plan archive moves and add the canonical record.

The serial half has no snapshot of its workflow root, so its plan folders are moved here exactly as
the release sessions moved them, and setup-created slots that the serial root never touched are
copied from the parallel root's exact snapshot. The canonical run summary and run data are added to
both roots.
"""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "raw"
OUT = ROOT / "run008/reconstructed"
SERIAL = OUT / "serial/root/AGENT-INSTRUCTIONS"
PARALLEL = OUT / "parallel/root/AGENT-INSTRUCTIONS"


def move_tree(source: Path, target: Path):
    """Move every file under source into target, replacing a same-named target file."""
    if not source.is_dir():
        return 0
    count = 0
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        count += 1
    shutil.rmtree(source)
    return count


def main():
    moved = {}
    for plan in ("plan-a", "plan-b", "plan-c"):
        old = SERIAL / "PLANS" / plan
        archive = SERIAL / "PLANS" / "archive" / plan
        archive.mkdir(parents=True, exist_ok=True)
        stories = old / "user-stories"
        if stories.is_dir():
            target = SERIAL / "USER-STORIES" / "archive" / plan
            target.mkdir(parents=True, exist_ok=True)
            move_tree(stories, target)
        if old.is_dir():
            moved[plan] = move_tree(old, archive)
    # Setup-created slots that the serial root never wrote are identical in both halves.
    for path in PARALLEL.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(PARALLEL)
        if not relative.parts[0] == "LOCAL":
            continue
        if relative.name in ("user-test.json", "workspace.json", "models.json", "workflow.toml", "project.md", "documentation-pages.md"):
            continue
        target = SERIAL / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    for ignored in ("BUILDING", "PLANNING", "SUBAGENTS", "README.md"):
        path = SERIAL / ignored
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    for ignored in (SERIAL / "PLANS/README.md", SERIAL / "PUBLISHING/export.py"):
        if ignored.exists() or ignored.is_symlink():
            ignored.unlink()
    tools = SERIAL / "TOOLS"
    if tools.is_symlink():
        tools.unlink()
    elif tools.is_dir():
        shutil.rmtree(tools)
    if not tools.exists() and not tools.is_symlink():
        tools.symlink_to("/home/opc/projects/tools/my-workflow/cost-reduction/instructions/TOOLS")
    for half in ("serial", "parallel"):
        source = ROOT / "run008" / half
        target = OUT / half / "root/AGENT-INSTRUCTIONS"
        for name in ("run-summary.md", "run-data.json"):
            shutil.copyfile(source / name, target / name)
    report = {"moved": moved}
    (ROOT / "run008/serial-root.json").write_text(json.dumps(report, indent=1) + "\n")
    print(report)


if __name__ == "__main__":
    main()
