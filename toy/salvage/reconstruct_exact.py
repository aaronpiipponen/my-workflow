"""Reconstruct run008's final files exactly from the session tool calls and verify them by hash.

The reconstruction starts from the seed branches the run started from, applies every completed
`write`, `edit`, `read` (spliced by line range) and simple shell move/copy/delete in timestamp
order, and compares each worktree's result with the snapshot index's git blob hashes. The report
names every mismatch and the last operation that touched it.
"""

import hashlib
import json
import re
import shlex
import subprocess
from pathlib import Path

SEED = Path("/home/opc/projects/toy-raytracer/seed")
SNAPSHOT = Path.home() / ".local/share/opencode/snapshot"
ROOT = Path(__file__).resolve().parents[1] / "raw"
OUT = ROOT / "run008/reconstructed"
BASE = {"workflow": "5906a36", "main": "e180476"}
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


def git_seed(*args):
    result = subprocess.run(["git", "-C", str(SEED), *args], capture_output=True)
    return result.stdout if result.returncode == 0 else None


def seed_files(branch):
    listing = git_seed("ls-tree", "-r", "-z", "--full-tree", branch)
    if listing is None:
        return {}
    files = {}
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, kind, sha = meta.decode().split()
        data = git_seed("cat-file", "blob", sha)
        if data is not None:
            files[path.decode()] = data
    return files


def git_hash(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Tree:
    def __init__(self, files):
        self.files = dict(files)

    def write(self, path, data):
        if isinstance(data, str):
            data = data.encode()
        self.files[path] = data

    def edit(self, path, old, new, replace_all=False):
        data = self.files.get(path)
        if data is None:
            return False
        old, new = old.encode(), new.encode()
        if old not in data:
            return False
        self.files[path] = data.replace(old, new, -1 if replace_all else 1)
        return True

    def delete(self, path):
        for key in [key for key in self.files if key == path or key.startswith(path.rstrip("/") + "/")]:
            del self.files[key]

    def move(self, source, target):
        moved = False
        for key in [key for key in self.files if key == source or key.startswith(source.rstrip("/") + "/")]:
            self.files[target + key[len(source):]] = self.files.pop(key)
            moved = True
        return moved

    def splice(self, path, start, lines):
        current = self.files.get(path, b"").decode(errors="replace").splitlines(keepends=True)
        while len(current) < start - 1:
            current.append("")
        end = start - 1 + len(lines)
        reaches_end = end >= len(current)
        trailing = bool(current) and current[-1].endswith("\n")
        if len(current) < end:
            current.extend([""] * (end - len(current)))
        current[start - 1:end] = lines
        if reaches_end and current:
            if trailing and not current[-1].endswith("\n"):
                current[-1] += "\n"
            elif not trailing and current[-1].endswith("\n"):
                current[-1] = current[-1].rstrip("\n")
        self.files[path] = "".join(current).encode()


def resolve(base, path):
    if path.startswith("/"):
        marker = "/run008/"
        if marker not in path:
            return None
        parts = path.split(marker, 1)[1].split("/")
        if len(parts) < 2:
            return None
        half, worktree, rest = parts[0], parts[1], "/".join(parts[2:])
        if worktree == "AGENT-INSTRUCTIONS":
            return (half, "root"), "AGENT-INSTRUCTIONS/" + rest
        base, path = (half, worktree), rest
    half, worktree = base
    if path.startswith("AGENT-INSTRUCTIONS/"):
        return (half, "root"), path
    return (half, worktree), path


def parse_read(text):
    match = re.match(r"Read file .*?, lines (\d+)-(\d+)\n", text)
    if not match:
        return None
    start = int(match.group(1))
    lines = []
    for line in text[match.end():].splitlines(keepends=True):
        number, sep, content = line.partition(": ")
        if not sep or not number.isdigit():
            return None
        lines.append(content)
    return start, lines


def apply_shell(resolve_for, command, base, unparsed):
    changed = 0
    prefix = ""
    for piece in command.replace("&&", ";").split(";"):
        try:
            words = shlex.split(piece.strip())
        except ValueError:
            continue
        if not words:
            continue
        if words[0] == "cd" and len(words) >= 2:
            target = words[1]
            marker = "AGENT-INSTRUCTIONS/"
            if marker in target:
                prefix = target[target.index(marker):].rstrip("/") + "/"
            elif target.rstrip("/").endswith("AGENT-INSTRUCTIONS"):
                prefix = "AGENT-INSTRUCTIONS/"
            elif not target.startswith("/"):
                prefix = target.rstrip("/") + "/"
            continue
        if words[0] == "git" and len(words) >= 2:
            words = words[1:]
        if not words:
            continue
        action = words[0]

        def with_prefix(path):
            if path.startswith(("/", "AGENT-INSTRUCTIONS/")) or not prefix:
                return path
            return prefix + path

        if action == "mv" and len(words) >= 3:
            source, target = with_prefix(words[-2]), with_prefix(words[-1])
            source_tree, source_key = resolve_for(base, source)
            target_tree, target_key = resolve_for(base, target)
            if source_tree is None or target_tree is None:
                unparsed.append(piece)
            elif source_tree is target_tree:
                if source_tree.move(source_key, target_key):
                    changed += 1
                else:
                    unparsed.append(piece)
            else:
                moved = [key for key in source_tree.files if key == source_key or key.startswith(source_key.rstrip("/") + "/")]
                for key in moved:
                    target_tree.files[target_key + key[len(source_key):]] = source_tree.files.pop(key)
                if moved:
                    changed += 1
                else:
                    unparsed.append(piece)
        elif action == "cp" and len(words) >= 3 and "-r" not in words:
            source, target = with_prefix(words[-2]), with_prefix(words[-1])
            source_tree, source_key = resolve_for(base, source)
            target_tree, target_key = resolve_for(base, target)
            if source_tree is not None and target_tree is not None and source_key in source_tree.files:
                target_tree.files[target_key] = source_tree.files[source_key]
                changed += 1
            else:
                unparsed.append(piece)
        elif action == "rm":
            for path in [with_prefix(word) for word in words[1:] if not word.startswith("-")]:
                tree, key = resolve_for(base, path)
                if tree is not None:
                    tree.delete(key)
                    changed += 1
        elif action in ("sed", "perl") and "-i" in words:
            unparsed.append(piece)
        elif action in ("git", "checkout", "switch", "reset", "merge", "rebase", "apply", "cargo", "python", "python3"):
            unparsed.append(piece)
    return changed


def main():
    index = json.loads((ROOT / "sessions-index.json").read_text())
    by_id = {row["id"]: row for row in index}
    calls = []
    for row in index:
        data = json.loads((ROOT / row["export"]).read_text())
        for message in data.get("data", data).get("messages") or []:
            created = (message.get("time") or {}).get("created") or 0
            for position, part in enumerate(message.get("content") or []):
                if part.get("type") != "tool":
                    continue
                state = part.get("state") or {}
                if state.get("status") != "completed":
                    continue
                calls.append((created, row["id"], position, part.get("name"), state.get("input") or {}, state.get("content")))
    calls.sort()
    bases = {"workflow": seed_files(BASE["workflow"]), "main": seed_files(BASE["main"])}
    trees = {}
    failures, unparsed, last_op = [], [], {}

    def tree_for(half, worktree):
        key = (half, worktree)
        if key not in trees:
            trees[key] = Tree(bases["workflow"] if worktree == "root" else bases["main"])
        return trees[key]

    def resolve_for(base, path):
        resolved = resolve(base, path)
        if not resolved:
            return None, None
        key, relative = resolved
        return tree_for(*key), relative

    for created, session_id, position, name, inputs, content in calls:
        row = by_id[session_id]
        base = (row["half"], row["worktree"])
        if name == "write" and inputs.get("path") and isinstance(inputs.get("content"), str):
            tree, key = resolve_for(base, inputs["path"])
            if tree is not None:
                tree.write(key, inputs["content"])
                last_op[key] = ("write", created, session_id)
        elif name == "edit" and inputs.get("path") and isinstance(inputs.get("oldString"), str):
            tree, key = resolve_for(base, inputs["path"])
            if tree is None or not tree.edit(key, inputs["oldString"], inputs.get("newString") or "", bool(inputs.get("replaceAll"))):
                failures.append({"session": session_id, "path": inputs["path"], "created": created})
            else:
                last_op[key] = ("edit", created, session_id)
        elif name == "read" and inputs.get("path") and content:
            text = "".join(part.get("text", "") for part in content if part.get("type") == "text")
            parsed = parse_read(text)
            if parsed:
                tree, key = resolve_for(base, inputs["path"])
                if tree is not None:
                    tree.splice(key, parsed[0], parsed[1])
                    last_op[key] = ("read", created, session_id)
        elif name == "shell" and inputs.get("command"):
            command = inputs["command"]
            if any(token in command for token in (" mv ", "git mv", " rm ", "git rm", " cp ", "sed -i", "perl -i")):
                apply_shell(resolve_for, command, base, unparsed)
                for path in re.findall(r"(?:mv|cp)\s+(\S+)", command):
                    tree, key = resolve_for(base, path)
                    if tree is not None:
                        last_op[key] = ("shell", created, session_id)

    OUT.mkdir(parents=True, exist_ok=True)
    for (half, worktree), tree in sorted(trees.items()):
        target = OUT / half / worktree
        for path, data in tree.files.items():
            destination = target / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
    report = {"calls": len(calls), "edit_failures": failures, "unparsed_shell": unparsed, "mismatches": []}
    for name, repo in REPOS.items():
        directory = SNAPSHOT / repo
        entries = subprocess.run(
            ["git", f"--git-dir={directory}", "--work-tree=/tmp/opencode/empty", "ls-files", "--stage"],
            capture_output=True, text=True,
        )
        if entries.returncode != 0:
            report["mismatches"].append({"worktree": name, "error": entries.stderr.strip()})
            continue
        half, worktree = name.split("/", 1)
        tree = trees.get((half, worktree))
        if tree is None:
            report["mismatches"].append({"worktree": name, "error": "no reconstructed tree"})
            continue
        expected = {}
        for line in entries.stdout.splitlines():
            meta, path = line.split("\t", 1)
            mode, sha, stage = meta.split()
            expected[path] = (mode, sha)
        for path, (mode, sha) in expected.items():
            actual = tree.files.get(path)
            if actual is None:
                report["mismatches"].append({"worktree": name, "path": path, "error": "missing"})
            elif mode != "120000" and git_hash(actual) != sha:
                report["mismatches"].append({"worktree": name, "path": path, "expected": sha, "actual": git_hash(actual), "last": last_op.get(path)})
        extra = sorted(set(tree.files) - set(expected))
        for path in extra:
            report["mismatches"].append({"worktree": name, "path": path, "error": "extra"})
    (ROOT / "run008/exact-report.json").write_text(json.dumps(report, indent=1) + "\n")
    print("edit failures", len(failures), "unparsed", len(unparsed), "mismatches", len(report["mismatches"]))
    for item in report["mismatches"][:20]:
        print(item)


if __name__ == "__main__":
    main()
