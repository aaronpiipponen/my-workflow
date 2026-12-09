"""Write the final run008 worktree trees from the OpenCode snapshot indexes into the raw archive.

The snapshots are read-only git repositories under ~/.local/share/opencode/snapshot; each run008
worktree has one repository whose index holds the last snapshot's files. The original worktree paths
are gone, so every git call overrides the worktree.
"""

import json
import subprocess
from pathlib import Path

SNAPSHOT = Path.home() / ".local/share/opencode/snapshot"
ROOT = Path(__file__).resolve().parents[1] / "raw"
OUT = ROOT / "recovered"
EMPTY = Path("/tmp/opencode/empty")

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


def git(directory, *args, binary=False):
    result = subprocess.run(
        ["git", f"--git-dir={directory}", f"--work-tree={EMPTY}", *args],
        capture_output=True,
        text=binary,
    )
    if result.returncode != 0:
        raise SystemExit(f"git {args} in {directory} failed: {result.stderr}")
    return result.stdout


def main():
    EMPTY.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, relative in REPOS.items():
        directory = SNAPSHOT / relative
        files = git(directory, "ls-files", "--stage").decode().splitlines()
        target = OUT / name
        count = 0
        for line in files:
            meta, path = line.split("\t", 1)
            mode, blob, stage = meta.split()
            if mode == "120000":
                data = git(directory, "cat-file", "-p", blob)
                target_path = target / path
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.symlink_to(data.decode().strip())
            else:
                data = git(directory, "cat-file", "-p", blob, binary=True)
                target_path = target / path
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(data)
            count += 1
        manifest[name] = {"snapshot": relative, "files": count}
        print(name, count)
    (ROOT / "snapshots.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
