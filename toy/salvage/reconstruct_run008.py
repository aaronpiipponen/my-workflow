"""Reconstruct the run008 plans and code from the tool calls stored in the session exports.

Writes only under `toy/raw/run008/reconstructed/`. The reconstruction starts from the seed branches
the run started from, applies every completed `write`, `edit` and simple move/delete/copy shell
command in timestamp order per half, and records every edit whose old text did not match.
"""

import json
import shlex
import subprocess
from pathlib import Path

SEED = Path("/home/opc/projects/toy-raytracer/seed")
ROOT = Path(__file__).resolve().parents[1] / "raw"
SESSIONS = ROOT / "sessions"
OUT = ROOT / "run008/reconstructed"
BASE = {"workflow": "5906a36", "main": "seed/main"}


def seed_file(branch, path):
    result = subprocess.run(["git", "-C", str(SEED), "show", f"{branch}:{path}"], capture_output=True)
    return result.stdout.decode() if result.returncode == 0 else None


def seed_tree(branch):
    result = subprocess.run(["git", "-C", str(SEED), "ls-tree", "-r", "--name-only", branch], capture_output=True, text=True)
    return [line for line in result.stdout.splitlines() if line]


def seed_paths(branch):
    return set(seed_tree(branch))


class Tree:
    def __init__(self, branch, prefix=""):
        self.branch = branch
        self.prefix = prefix
        self.files = {}
        for path in seed_paths(branch):
            if prefix and not path.startswith(prefix):
                continue
            data = seed_file(branch, path)
            if data is not None:
                self.files[path[len(prefix):] if prefix else path] = data

    def get(self, path):
        return self.files.get(path)

    def write(self, path, content):
        self.files[path] = content

    def edit(self, path, old, new, replace_all=False):
        content = self.files.get(path)
        if content is None:
            return False
        if old not in content:
            return False
        self.files[path] = content.replace(old, new, -1 if replace_all else 1)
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


def resolve(base, path):
    """Resolve a tool path to a (tree, key) pair for one half."""
    if path.startswith("/"):
        marker = "/run008/"
        if marker not in path:
            return None
        rest = path.split(marker, 1)[1]
        parts = rest.split("/")
        if len(parts) < 2:
            return None
        half, worktree = parts[0], parts[1]
        path = "/".join(parts[2:])
        if worktree == "AGENT-INSTRUCTIONS":
            return (half, "root"), "AGENT-INSTRUCTIONS/" + path
        base = (half, worktree)
    half, worktree = base
    if path.startswith("AGENT-INSTRUCTIONS/"):
        return (half, "root"), path
    return (half, worktree), path


def apply_shell(resolve_for, command, base):
    """Apply the simple file moves, copies, deletes and directory creations in one shell command."""
    changed, unparsed = 0, []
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
                changed += 1 if source_tree.move(source_key, target_key) else 0
                if changed == 0:
                    unparsed.append(piece)
            else:
                moved = [key for key in source_tree.files if key == source_key or key.startswith(source_key.rstrip("/") + "/")]
                for key in moved:
                    target_tree.files[target_key + key[len(source_key):]] = source_tree.files.pop(key)
                changed += 1 if moved else 0
                if not moved:
                    unparsed.append(piece)
        elif action == "cp" and len(words) >= 3 and "-r" not in words:
            source, target = with_prefix(words[-2]), with_prefix(words[-1])
            source_tree, source_key = resolve_for(base, source)
            target_tree, target_key = resolve_for(base, target)
            if source_tree is not None and target_tree is not None and source_tree.get(source_key) is not None:
                target_tree.write(target_key, source_tree.get(source_key))
                changed += 1
            else:
                unparsed.append(piece)
        elif action == "rm":
            for path in [with_prefix(word) for word in words[1:] if not word.startswith("-")]:
                tree, key = resolve_for(base, path)
                if tree is not None:
                    tree.delete(key)
                    changed += 1
        elif action == "mkdir":
            continue
        elif action in ("sed", "perl") and "-i" in words:
            unparsed.append(piece)
    return changed, unparsed

def main():
    index = json.loads((ROOT / "sessions-index.json").read_text())
    by_id = {row["id"]: row for row in index}
    calls = []
    for row in index:
        data = json.loads((ROOT / row["export"]).read_text())
        messages = data.get("data", data).get("messages") or []
        for message in messages:
            created = (message.get("time") or {}).get("created") or 0
            for position, part in enumerate(message.get("content") or []):
                if part.get("type") != "tool":
                    continue
                state = part.get("state") or {}
                if state.get("status") != "completed":
                    continue
                calls.append((created, row["id"], position, part.get("name"), state.get("input") or {}))
    calls.sort()
    trees = {}
    failures = []

    def tree_for(half, worktree):
        key = (half, worktree)
        if key not in trees:
            branch = BASE["workflow"] if worktree == "root" else BASE["main"]
            trees[key] = Tree(branch)
        return trees[key]

    def resolve_for(base, path):
        resolved = resolve(base, path)
        if not resolved:
            return None, None
        key, relative = resolved
        return tree_for(*key), relative

    shell_unparsed = []
    for created, session_id, position, name, inputs in calls:
        row = by_id[session_id]
        base = (row["half"], row["worktree"])
        if name == "write":
            path = inputs.get("path")
            content = inputs.get("content")
            if path and isinstance(content, str):
                tree, key = resolve_for(base, path)
                if tree is not None:
                    tree.write(key, content)
        elif name == "edit":
            path = inputs.get("path")
            old = inputs.get("oldString")
            new = inputs.get("newString")
            if path and isinstance(old, str) and isinstance(new, str):
                tree, key = resolve_for(base, path)
                if tree is None or not tree.edit(key, old, new, bool(inputs.get("replaceAll"))):
                    failures.append({"session": session_id, "path": path, "created": created})
        elif name == "shell":
            command = inputs.get("command") or ""
            if any(token in command for token in (" mv ", "git mv", " rm ", "git rm", " cp ", "sed -i", "perl -i")):
                changed, unparsed = apply_shell(resolve_for, command, base)
                shell_unparsed.extend({"session": session_id, "command": piece} for piece in unparsed)

    for (half, worktree), tree in sorted(trees.items()):
        target = OUT / half / worktree
        for path, content in tree.files.items():
            destination = target / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")
        print(f"{half}/{worktree}: {len(tree.files)} files")
    report = {
        "calls": len(calls),
        "edit_failures": failures,
        "unparsed_shell": shell_unparsed,
        "files": {f"{half}/{worktree}": len(tree.files) for (half, worktree), tree in sorted(trees.items())},
    }
    (ROOT / "run008/reconstruction.json").write_text(json.dumps(report, indent=1) + "\n")
    print("edit failures", len(failures), "unparsed shell", len(shell_unparsed))


if __name__ == "__main__":
    main()
