"""Write run008's recovered completed state into the seed as its canonical record.

Creates the seed branches `run008/<half>/main|plan-a|plan-b|plan-c|workflow` from the recovered
trees, adds each top-level session's transcript to the branch its directory belongs to, and rebuilds
the seed's published `main` from the parallel half with the public README and runs table. This does
not drive or start a run.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from record import publish_main  # noqa: E402
from settings import settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "raw"
OUT = ROOT / "run008/reconstructed"
INDEX = json.loads((ROOT / "sessions-index.json").read_text())
PLANS = ("plan-a", "plan-b", "plan-c")


def git(*args, cwd=None):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def transcript_slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "session"


def add_transcripts(target, half, branch):
    """Add the top-level transcripts the branch's directory owns."""
    target = target / "transcripts"
    for row in INDEX:
        if row["half"] != half or row["parent"]:
            continue
        directory = row["directory"].rstrip("/")
        if not directory.endswith(f"/run008/{half}/{branch}"):
            if not (branch == "main" and directory.endswith(f"/run008/{half}")):
                continue
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{transcript_slug(row['title'])}-{row['id']}.json").write_text(
            (ROOT / row["export"]).read_text(), encoding="utf-8"
        )


def commit_tree(source, message, transcript=None):
    temporary = Path(tempfile.mkdtemp(prefix="run008-record-"))
    try:
        shutil.copytree(source, temporary / "tree", symlinks=True)
        tree = temporary / "tree"
        if transcript:
            add_transcripts(tree, *transcript)
        git("init", "-q", cwd=tree)
        git("add", "-A", cwd=tree)
        git("-c", "user.name=Aaron Piipponen", "-c", "user.email=aaron.piipponen@gmail.com", "commit", "-q", "-m", message, cwd=tree)
        return git("rev-parse", "HEAD", cwd=tree).strip()
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def filtered_root(half):
    """The half root's tracked files: the paths the seed's `.gitignore` keeps."""
    source = OUT / half / "root"
    temporary = Path(tempfile.mkdtemp(prefix="run008-root-"))
    target = temporary / "tree"
    target.mkdir()
    for relative in (Path(".gitignore"), Path("AGENT-INSTRUCTIONS/TOOLS")):
        src = source / relative
        if src.is_symlink():
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            (target / relative).symlink_to(src.readlink())
        elif src.is_file():
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target / relative)
    for relative in (Path("AGENT-INSTRUCTIONS/run-summary.md"), Path("AGENT-INSTRUCTIONS/run-data.json")):
        src = source / relative
        if src.is_file():
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target / relative)
    for top in ("AGENT-INSTRUCTIONS/LOCAL", "AGENT-INSTRUCTIONS/PLANS", "AGENT-INSTRUCTIONS/PUBLISHING", "AGENT-INSTRUCTIONS/USER-STORIES"):
        src = source / top
        if not src.is_dir():
            continue
        for path in src.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            if relative.as_posix() in ("AGENT-INSTRUCTIONS/PLANS/README.md", "AGENT-INSTRUCTIONS/PUBLISHING/export.py"):
                continue
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
    return temporary, target


def main():
    seed = settings()["seed"]
    created = {}
    for half in ("serial", "parallel"):
        temporary, target = filtered_root(half)
        try:
            git("init", "-q", cwd=target)
            git("add", "-A", cwd=target)
            git("-c", "user.name=Aaron Piipponen", "-c", "user.email=aaron.piipponen@gmail.com", "commit", "-q", "-m", f"Record run008 {half} workflow root", cwd=target)
            created[f"{half}/workflow"] = git("rev-parse", "HEAD", cwd=target).strip()
            bundle = temporary / "root.bundle"
            git("bundle", "create", str(bundle), "HEAD", cwd=target)
            git("fetch", "-q", "--no-tags", str(bundle), "+HEAD:refs/heads/run008/%s/workflow" % half, cwd=seed)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
        for branch in ("main", *PLANS):
            source = OUT / half / branch
            temporary = Path(tempfile.mkdtemp(prefix="run008-branch-"))
            try:
                tree = temporary / "tree"
                shutil.copytree(source, tree, symlinks=True)
                add_transcripts(tree, half, branch)
                git("init", "-q", cwd=tree)
                git("add", "-A", cwd=tree)
                git("-c", "user.name=Aaron Piipponen", "-c", "user.email=aaron.piipponen@gmail.com", "commit", "-q", "-m", f"Record run008 {half} {branch}", cwd=tree)
                bundle = temporary / "branch.bundle"
                git("bundle", "create", str(bundle), "HEAD", cwd=tree)
                git("fetch", "-q", "--no-tags", str(bundle), "+HEAD:refs/heads/run008/%s/%s" % (half, branch), cwd=seed)
                created[f"{half}/{branch}"] = git("rev-parse", "HEAD", cwd=tree).strip()
            finally:
                shutil.rmtree(temporary, ignore_errors=True)
    publish_main(seed, "run008/parallel/main")
    (ROOT / "run008/seed-record.json").write_text(json.dumps(created, indent=1) + "\n")
    print(json.dumps(created, indent=1))


if __name__ == "__main__":
    main()
