"""Recover run008's final snapshot files by their exact git blob hashes.

The snapshot indexes name every final path and blob hash. This script builds a content store from
the snapshot repositories' own objects and from every `write` and full `read` tool result in the
session exports, then writes the exact bytes for each indexed path. Files whose bytes are in neither
store stay as the tool-call reconstruction and are reported.
"""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

SNAPSHOT = Path.home() / ".local/share/opencode/snapshot"
ROOT = Path(__file__).resolve().parents[1] / "raw"
OUT = ROOT / "run008/reconstructed"
REPOS = {
    "serial/plan-a": "e1293efb217d1b74187a0937aeab611e21425940/d7572603d7c2fdb879a44ac9060dec61ed95ff9e",
    "serial/plan-b": "e1293efb217d1b74187a0937aeab611e21425940/4138bbbece80212e863c1eff3091d49a962087a8",
    "serial/plan-c": "e1293efb217d1b74187a0937aeab611e21425940/4516e6871e5c9f85ab4d692a1da8c2180b1cff4d",
    "serial/main": "e1293efb217d1b74187a0937aeab611e21425940/341dab769ba48b40ce8c08886eb79ab5432f4893",
    "parallel/plan-a": "e1293efb217d1b74187a0937aeab611e21425940/543acdeac2b9ceae9adb7f0edfe60aab2e220611",
    "parallel/plan-b": "e1293efb217d1b74187a0937aeab611e21425940/f3a57beb27f034d736e0c0805ddb7bd836c2d4f8",
    "parallel/plan-c": "e1293efb217d1b74187a0937aeab611e21425940/e66bf56c66c7db6c45d55626ebd36daecac7db44",
    "parallel/main": "e1293efb217d1b74187a0937aeab611e21425940/6afd41f8d12b03f442762ac6b4ef297176cd9d6e",
    "parallel/root": "b95c041c0418ea0b6ba9efc911ff073721aa6a05/8152cc35091299b6d679cd98cca7a9b662653931",
}


def blob_hash(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def snapshot_blobs():
    store = {}
    for repo in REPOS.values():
        source = SNAPSHOT / repo
        with tempfile.TemporaryDirectory(prefix="snap-") as temporary:
            copy = Path(temporary) / "repo"
            shutil.copytree(source, copy)
            alternates = copy / "objects/info/alternates"
            if alternates.exists():
                alternates.unlink()
            env = {"GIT_DIR": str(copy), "GIT_WORK_TREE": "/tmp/opencode/empty"}
            for path in (copy / "objects").rglob("*"):
                if not path.is_file() or path.name in ("alternates",):
                    continue
                name = path.parent.name + path.name
                result = subprocess.run(["git", "cat-file", "-t", name], capture_output=True, text=True, env=env)
                if result.returncode != 0 or result.stdout.strip() != "blob":
                    continue
                data = subprocess.run(["git", "cat-file", "blob", name], capture_output=True, env=env).stdout
                store[name] = data
    return store


def read_candidates(text):
    match = re.match(r"Read file .*?, lines (\d+)-(\d+)\n", text)
    if not match:
        return []
    start = int(match.group(1))
    if start != 1:
        return []
    lines = []
    for line in text[match.end():].splitlines(keepends=True):
        number, sep, content = line.partition(": ")
        if not sep or not number.isdigit():
            return []
        lines.append(content)
    body = "".join(lines)
    return [body.encode(), body.rstrip("\n").encode()]


def seed_blobs():
    """The seed branches' files, which are the unchanged base files of every worktree."""
    seed = Path("/home/opc/projects/toy-raytracer/seed")
    store = {}
    for branch in ("seed/main", "seed/plan-a", "seed/plan-b", "seed/plan-c", "5906a36"):
        listing = subprocess.run(["git", "-C", str(seed), "ls-tree", "-r", "-z", "--full-tree", branch], capture_output=True)
        for record in listing.stdout.split(b"\0"):
            if not record:
                continue
            meta, path = record.split(b"\t", 1)
            mode, kind, sha = meta.decode().split()
            if kind != "blob":
                continue
            data = subprocess.run(["git", "-C", str(seed), "cat-file", "blob", sha], capture_output=True).stdout
            store[sha] = data
    return store


def main():
    store = snapshot_blobs()
    store.update(seed_blobs())
    for source in Path("/home/opc/projects/tools/my-workflow/cost-reduction/setup/local.example").glob("*"):
        if source.is_file():
            store[blob_hash(source.read_bytes())] = source.read_bytes()
    index = json.loads((ROOT / "sessions-index.json").read_text())
    for row in index:
        data = json.loads((ROOT / row["export"]).read_text())
        for message in data.get("data", data).get("messages") or []:
            for part in message.get("content") or []:
                if part.get("type") != "tool":
                    continue
                state = part.get("state") or {}
                if state.get("status") != "completed":
                    continue
                if part.get("name") == "write":
                    content = (state.get("input") or {}).get("content")
                    if isinstance(content, str):
                        store[blob_hash(content.encode())] = content.encode()
                elif part.get("name") == "read":
                    for candidate in read_candidates("".join(p.get("text", "") for p in state.get("content") or [] if p.get("type") == "text")):
                        store[blob_hash(candidate)] = candidate
    print("blob store", len(store))
    report = {"recovered": 0, "unrecovered": [], "extra_removed": 0}
    for name, repo in REPOS.items():
        directory = SNAPSHOT / repo
        listing = subprocess.run(
            ["git", f"--git-dir={directory}", "--work-tree=/tmp/opencode/empty", "ls-files", "--stage"],
            capture_output=True, text=True,
        )
        if listing.returncode != 0:
            report["unrecovered"].append({"worktree": name, "error": listing.stderr.strip()})
            continue
        half, worktree = name.split("/", 1)
        target = OUT / half / worktree
        expected = {}
        for line in listing.stdout.splitlines():
            meta, path = line.split("\t", 1)
            mode, sha, stage = meta.split()
            expected[path] = (mode, sha)
        def alternatives(path):
            if "/PLANS/archive/" in path:
                _, plan = path.split("/PLANS/archive/", 1)
                yield "AGENT-INSTRUCTIONS/PLANS/" + plan
            if "/USER-STORIES/archive/" in path:
                _, plan = path.split("/USER-STORIES/archive/", 1)
                yield "AGENT-INSTRUCTIONS/PLANS/" + plan.split("/", 1)[0] + "/user-stories/" + plan.split("/", 1)[1]
        for path, (mode, sha) in expected.items():
            destination = target / path
            if mode == "120000":
                if sha == "9ecb67c7d6dd9e8e89dedfbce66e38cc91b71fdb":
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if destination.is_symlink() or destination.is_file():
                        destination.unlink()
                    elif destination.is_dir():
                        import shutil
                        shutil.rmtree(destination)
                    destination.symlink_to("/home/opc/projects/tools/my-workflow/cost-reduction/instructions/TOOLS")
                    report["recovered"] += 1
                    continue
            if destination.is_file() and blob_hash(destination.read_bytes()) == sha:
                report["recovered"] += 1
                continue
            data = store.get(sha)
            if data is None:
                for alternate in alternatives(path):
                    candidate = target / alternate
                    if candidate.is_file() and blob_hash(candidate.read_bytes()) == sha:
                        data = candidate.read_bytes()
                        break
            if data is None:
                report["unrecovered"].append({"worktree": name, "path": path, "hash": sha})
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            report["recovered"] += 1
        for path in sorted(set(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()) - set(expected)):
            (target / path).unlink()
            report["extra_removed"] += 1
    (ROOT / "run008/hash-recovery.json").write_text(json.dumps(report, indent=1) + "\n")
    print("recovered", report["recovered"], "unrecovered", len(report["unrecovered"]), "extras removed", report["extra_removed"])
    for item in report["unrecovered"][:20]:
        print(item)


if __name__ == "__main__":
    main()
