"""Archive one toy run from the session database and rebuild its deleted worktrees on request.

Usage:
    python toy/salvage.py <n> [--reconstruct]

The command reads the seed, the runs folder and the model from `toy/toy.json` through
`toy/settings.py`. The OpenCode session database comes from `XDG_DATA_HOME`, or from
`.local/share/opencode` under the home folder when `XDG_DATA_HOME` has no value. The database
supplies the sessions, and the snapshot store beside the database supplies exact file bytes.
A run pair folder appears under the pair name and under the `run<n>` folder name, so session
loading checks both folders.

The command runs one flow in stages. It loads the run sessions read-only from the database,
grouped by half and worktree from their directories. It exports each session through the OpenCode
command line and archives the exports and run data under `toy/raw/` through `archive_pair` in
`toy/run.py`, with an entry per session in the sessions index. A half with a `project.git` folder
gets its summary and run data in the half and its seed branches through `record_half` in
`toy/record.py`, and a half without one gets its sessions archived without seed branches at this
stage, with the outcome printed for the half.

With `--reconstruct`, the command continues the same flow from the same exports. It derives the
seed base trees at the run start, the `seed/workflow` commit for half roots and the `seed/main`
commit for project worktrees. It replays completed `write`, `edit` and `read` calls and simple
shell move, copy and delete commands in timestamp order. It recovers exact bytes for snapshot
indexed paths from a content store built from snapshot objects, seed base blobs, setup template
files and recorded writes and reads, and removes replay extras outside the snapshot index. It
applies the finishing steps to a half root with no snapshot, writes the half summaries into both
reconstructed roots, and verifies the written trees against the snapshot index hashes with a
per-half report. It then records the run branches in the seed from the reconstructed trees, with
the top-level session transcripts on the project branches. The seed `main` branch is left in
place by the reconstruction record stage.

Exactness covers a file when a snapshot index names the file and the content store holds bytes
with the indexed blob hash, or the replayed bytes carry the indexed hash. A file outside snapshot
coverage carries replayed contents, and the verification report counts it as replayed-only. A
snapshot indexed file with no matching bytes in the store is reported missing or mismatched for
its half, the command writes the trees it built, and the command stops with a message naming the
run, the half and the paths. Shell commands beyond the replayed move, copy and delete forms leave
replayed contents in place, including in-place text edits done through a shell command. The
command fails when the database holds no session for the run or for a half.
"""

import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from record import git, pair_name, record_half, render_summary, run_data, session_end, write_summary
from run import RAW, archive_pair
from service import export_session
from settings import PLANS, settings

# The halves of a pair run, in archive order.
HALVES = ("serial", "parallel")
WORKFLOW_ROOT = Path(__file__).resolve().parents[1]
SETUP_TEMPLATES = WORKFLOW_ROOT / "setup" / "local.example"
# Setup slots that differ between halves, so a finishing copy leaves them to their own half.
PER_HALF_SLOTS = ("user-test.json", "workspace.json", "models.json", "workflow.toml", "project.md", "documentation-pages.md")


def blob_hash(data):
    """Return the git blob hash of `data` as bytes."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def database_path():
    """Return the OpenCode session database path for the operating system user.

    `XDG_DATA_HOME` names the data home when it has a value. The home folder's `.local/share`
    folder names the data home in its absence.
    """
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "opencode" / "opencode.db"


def pair_folders(number, model=None):
    """Return the folder names a run pair uses under the runs folder, pair name first."""
    return [pair_name(number, model), f"run{number:03d}"]


def load_sessions(database, pair_roots):
    """Load one run sessions from the database read-only, grouped by half.

    Return one entry per session as session id, directory, project id and worktree. A session
    belongs to a half and a worktree through its directory under the pair folder, with the half
    root as the worktree for a session in the half folder itself.
    """
    if not database.is_file():
        raise SystemExit(f"the OpenCode session database {database} does not exist")
    connection = sqlite3.connect(f"file:{urllib.parse.quote(str(database), safe='/')}?mode=ro", uri=True)
    try:
        columns = {row[1] for row in connection.execute("pragma table_info(session_v2)")}
        project_column = "project_id" if "project_id" in columns else "null"
        found = {half: [] for half in HALVES}
        seen = set()
        for root in pair_roots:
            pattern = root.name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            try:
                rows = connection.execute(
                    f"select id, directory, {project_column} from session_v2 "
                    "where directory like ? escape '\\' order by time_created, id",
                    (f"%{pattern}/%",),
                ).fetchall()
            except sqlite3.Error as error:
                raise SystemExit(f"could not read the OpenCode session database {database}: {error}")
            root_resolved = root.resolve()
            for session_id, directory, project_id in rows:
                if not session_id or not directory or session_id in seen:
                    continue
                try:
                    relative = Path(directory).resolve().relative_to(root_resolved)
                except ValueError:
                    continue
                if not relative.parts or relative.parts[0] not in HALVES:
                    continue
                worktree = relative.parts[1] if len(relative.parts) > 1 else "root"
                if worktree == "AGENT-INSTRUCTIONS":
                    worktree = "root"
                seen.add(session_id)
                found[relative.parts[0]].append((session_id, Path(directory), project_id, worktree))
        return found
    finally:
        connection.close()


def export_sessions(found_sessions):
    """Export the given sessions and return one export entry per session.

    Each entry holds the export key, the session directory, the project id, the worktree, the
    export text and the parsed export, in the shape `export_half` in `toy/record.py` returns.
    """
    exports = []
    for session_id, directory, project_id, worktree in found_sessions:
        text = export_session(session_id)
        exports.append({
            "key": f"session {session_id}",
            "directory": directory,
            "project_id": project_id,
            "worktree": worktree,
            "text": text,
            "data": json.loads(text),
        })
    return exports


class Tree:
    """One worktree as file bytes keyed by relative path."""

    def __init__(self, files):
        self.files = dict(files)

    def write(self, path, data):
        """Store `data` at `path`, encoding text as UTF-8."""
        if isinstance(data, str):
            data = data.encode()
        self.files[path] = data

    def edit(self, path, old, new, replace_all=False):
        """Replace text in the file at `path` and report whether the old text matched."""
        data = self.files.get(path)
        if data is None:
            return False
        old_bytes, new_bytes = old.encode(), new.encode()
        if old_bytes not in data:
            return False
        self.files[path] = data.replace(old_bytes, new_bytes, -1 if replace_all else 1)
        return True

    def delete(self, path):
        """Drop every held path at `path` or under `path` as a directory."""
        for key in [key for key in self.files if key == path or key.startswith(path.rstrip("/") + "/")]:
            del self.files[key]

    def move(self, source, target):
        """Move every held path under `source` onto `target` within the tree."""
        moved = False
        for key in [key for key in self.files if key == source or key.startswith(source.rstrip("/") + "/")]:
            self.files[target + key[len(source):]] = self.files.pop(key)
            moved = True
        return moved

    def splice(self, path, start, lines):
        """Replace the line range at `path` with read output lines in `lines`."""
        current = self.files.get(path, b"").decode(errors="surrogateescape").splitlines(keepends=True)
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
        self.files[path] = "".join(current).encode(errors="surrogateescape")


def seed_base_commit(seed, branch, at_ms):
    """Return the newest commit on a seed branch at or before `at_ms`, the run start in ms."""
    try:
        commit = git("rev-list", "-1", f"--before=@{at_ms // 1000}", branch, cwd=seed).strip()
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"the seed at {seed} holds no readable branch {branch}: {error.stderr.strip()}")
    if not commit:
        raise SystemExit(f"the seed branch {branch} in {seed} holds no commit at the run start")
    return commit


def seed_files(seed, commit):
    """Return one seed commit as a path to bytes map."""
    result = subprocess.run(
        ["git", "-C", str(seed), "ls-tree", "-r", "-z", "--full-tree", commit], capture_output=True,
    )
    if result.returncode != 0:
        raise SystemExit(
            f"the seed commit {commit} in {seed} failed at the seed base stage: {result.stderr.decode().strip()}"
        )
    files = {}
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        _mode, _kind, sha = meta.decode().split()
        data = subprocess.run(["git", "-C", str(seed), "cat-file", "blob", sha], capture_output=True)
        if data.returncode != 0:
            raise SystemExit(
                f"the seed commit {commit} in {seed} failed at the seed base stage: "
                f"blob {sha} unreadable: {data.stderr.decode().strip()}"
            )
        files[path.decode()] = data.stdout
    return files


def seed_blobs(seed, refs):
    """Return seed blobs for the given refs as a blob hash to bytes map.

    A ref with no readable tree contributes no blobs.
    """
    store = {}
    for ref in refs:
        listing = subprocess.run(
            ["git", "-C", str(seed), "ls-tree", "-r", "-z", "--full-tree", ref], capture_output=True,
        )
        if listing.returncode != 0:
            continue
        for record in listing.stdout.split(b"\0"):
            if not record:
                continue
            meta, _path = record.split(b"\t", 1)
            _mode, kind, sha = meta.decode().split()
            if kind != "blob":
                continue
            data = subprocess.run(["git", "-C", str(seed), "cat-file", "blob", sha], capture_output=True)
            if data.returncode == 0:
                store[sha] = data.stdout
    return store


def resolve_path(base, path, folders):
    """Resolve a tool path to a half, worktree and relative path triple, or None.

    An absolute path under a pair folder resolves through the folder marker, with a path under
    the half `AGENT-INSTRUCTIONS` folder mapping to the root worktree. A relative path under
    `AGENT-INSTRUCTIONS` maps to the root worktree, and another relative path stays in the
    session worktree given as `base`.
    """
    if path.startswith("/"):
        located = False
        for folder in folders:
            marker = f"/{folder}/"
            if marker not in path:
                continue
            parts = path.split(marker, 1)[1].split("/")
            if len(parts) < 2:
                return None
            half, worktree, rest = parts[0], parts[1], "/".join(parts[2:])
            if worktree == "AGENT-INSTRUCTIONS":
                return (half, "root"), "AGENT-INSTRUCTIONS/" + rest
            base, path = (half, worktree), rest
            located = True
            break
        if not located:
            return None
    half, worktree = base
    if path.startswith("AGENT-INSTRUCTIONS/"):
        return (half, "root"), path
    return (half, worktree), path


def parse_read(text):
    """Parse one read tool result into a start line and content lines, or None."""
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


def read_candidates(text):
    """Return the full file bytes a read result can prove, with and without a trailing newline."""
    parsed = parse_read(text)
    if not parsed or parsed[0] != 1:
        return []
    body = "".join(parsed[1])
    return [body.encode(errors="surrogateescape"), body.rstrip("\n").encode(errors="surrogateescape")]


def apply_shell(resolve_for, command, base, unparsed, session_id=None):
    """Apply the simple shell move, copy and delete commands in one shell command string.

    The command splits on `&&` and `;`, a `cd` sets the path prefix for the rest of the string,
    and a leading `git` word drops off. Return the count of applied changes. Pieces the replay
    cannot apply append to `unparsed` with the session id.
    """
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
            if target.startswith("/"):
                prefix = target.rstrip("/") + "/"
            else:
                joined = posixpath.normpath(posixpath.join(prefix, target)) if prefix else posixpath.normpath(target)
                prefix = "" if joined == "." else joined.rstrip("/") + "/"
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
                unparsed.append({"session": session_id, "command": piece})
            elif source_tree is target_tree:
                if source_tree.move(source_key, target_key):
                    changed += 1
                else:
                    unparsed.append({"session": session_id, "command": piece})
            else:
                moved = [key for key in source_tree.files if key == source_key or key.startswith(source_key.rstrip("/") + "/")]
                for key in moved:
                    target_tree.files[target_key + key[len(source_key):]] = source_tree.files.pop(key)
                if moved:
                    changed += 1
                else:
                    unparsed.append({"session": session_id, "command": piece})
        elif action == "cp" and len(words) >= 3 and "-r" not in words:
            source, target = with_prefix(words[-2]), with_prefix(words[-1])
            source_tree, source_key = resolve_for(base, source)
            target_tree, target_key = resolve_for(base, target)
            if source_tree is not None and target_tree is not None and source_key in source_tree.files:
                target_tree.files[target_key] = source_tree.files[source_key]
                changed += 1
            else:
                unparsed.append({"session": session_id, "command": piece})
        elif action == "rm":
            failed = False
            for path in [with_prefix(word) for word in words[1:] if not word.startswith("-")]:
                tree, key = resolve_for(base, path)
                if tree is not None:
                    tree.delete(key)
                    changed += 1
                else:
                    failed = True
            if failed:
                unparsed.append({"session": session_id, "command": piece})
        elif action in ("sed", "perl") and "-i" in words:
            unparsed.append({"session": session_id, "command": piece})
        elif action in ("git", "checkout", "switch", "reset", "merge", "rebase", "apply", "cargo", "python", "python3"):
            unparsed.append({"session": session_id, "command": piece})
    return changed


def replay_run(exports_by_half, bases, folders):
    """Replay every completed tool call of a run onto seed base trees in timestamp order.

    Return the trees by half and worktree, the edit failures, the unparsed shell pieces and the
    last operation per relative path, as the reconstruct stage records them.
    """
    by_id = {}
    calls = []
    for half in HALVES:
        for entry in exports_by_half.get(half) or []:
            info = entry["data"].get("info") or {}
            by_id[info.get("id") or entry["key"]] = (half, entry["worktree"])
            for message in entry["data"].get("messages") or []:
                created = (message.get("time") or {}).get("created") or 0
                for position, part in enumerate(message.get("content") or []):
                    if part.get("type") != "tool":
                        continue
                    state = part.get("state") or {}
                    if state.get("status") != "completed":
                        continue
                    calls.append((
                        created, info.get("id") or entry["key"], position,
                        part.get("name"), state.get("input") or {}, state.get("content"),
                    ))
    calls.sort(key=lambda call: call[:3])
    trees = {}
    failures, unparsed, last_op = [], [], {}

    def tree_for(half, worktree):
        key = (half, worktree)
        if key not in trees:
            trees[key] = Tree(bases["workflow"] if worktree == "root" else bases["main"])
        return trees[key]

    def resolve_for(base, path):
        resolved = resolve_path(base, path, folders)
        if not resolved:
            return None, None
        key, relative = resolved
        return tree_for(*key), relative

    for created, session_id, _position, name, inputs, content in calls:
        base = by_id[session_id]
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
                apply_shell(resolve_for, command, base, unparsed, session_id=session_id)
                for path in re.findall(r"(?:mv|cp)\s+(\S+)", command):
                    tree, key = resolve_for(base, path)
                    if tree is not None:
                        last_op[key] = ("shell", created, session_id)
    return trees, failures, unparsed, last_op


def snapshot_repo(snapshot_root, project_id, directory):
    """Return the snapshot repository dir for a session directory, or None when it has none."""
    if not snapshot_root or not project_id:
        return None
    candidate = snapshot_root / project_id / hashlib.sha1(str(directory).encode()).hexdigest()
    return candidate if candidate.is_dir() else None


def snapshot_index(repo, empty_dir):
    """Return one snapshot repository index as path to mode and blob hash."""
    listing = git(f"--git-dir={repo}", f"--work-tree={empty_dir}", "ls-files", "--stage")
    index = {}
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        mode, sha, _stage = meta.split()
        index[path] = (mode, sha)
    return index


def snapshot_blobs(repo, staging):
    """Return every blob in one snapshot repository as a blob hash to bytes map.

    The repository copies into `staging` and the copy drops its alternates file, because the
    alternates point at the deleted project repository objects.
    """
    copy = staging / ("copy-" + hashlib.sha1(str(repo).encode()).hexdigest()[:12])
    shutil.copytree(repo, copy)
    alternates = copy / "objects" / "info" / "alternates"
    if alternates.exists():
        alternates.unlink()
    empty_dir = staging / "empty"
    empty_dir.mkdir(exist_ok=True)
    env = dict(os.environ, GIT_DIR=str(copy), GIT_WORK_TREE=str(empty_dir))
    store = {}
    for path in (copy / "objects").rglob("*"):
        if not path.is_file() or path.name == "alternates":
            continue
        name = path.parent.name + path.name
        result = subprocess.run(["git", "cat-file", "-t", name], capture_output=True, text=True, env=env)
        if result.returncode != 0 or result.stdout.strip() != "blob":
            continue
        store[name] = subprocess.run(["git", "cat-file", "blob", name], capture_output=True, env=env).stdout
    return store


def snapshot_blob_at(repo, sha, empty_dir):
    """Return one blob from a snapshot repository by hash, or None when the repo lacks it."""
    env = dict(os.environ, GIT_DIR=str(repo), GIT_WORK_TREE=str(empty_dir))
    result = subprocess.run(["git", "cat-file", "-t", sha], capture_output=True, text=True, env=env)
    if result.returncode != 0 or result.stdout.strip() != "blob":
        return None
    return subprocess.run(["git", "cat-file", "blob", sha], capture_output=True, env=env).stdout


def content_store(exports_by_half, seed, refs, repos, staging):
    """Build the exact-bytes content store from snapshot objects, seed blobs, templates and calls."""
    store = {}
    for repo in repos:
        store.update(snapshot_blobs(repo, staging))
    store.update(seed_blobs(seed, refs))
    if SETUP_TEMPLATES.is_dir():
        for template in SETUP_TEMPLATES.glob("*"):
            if template.is_file():
                store[blob_hash(template.read_bytes())] = template.read_bytes()
    for half in HALVES:
        for entry in exports_by_half.get(half) or []:
            for message in entry["data"].get("messages") or []:
                for part in message.get("content") or []:
                    if part.get("type") != "tool":
                        continue
                    state = part.get("state") or {}
                    if state.get("status") != "completed":
                        continue
                    inputs = state.get("input") or {}
                    if part.get("name") == "write" and isinstance(inputs.get("content"), str):
                        store[blob_hash(inputs["content"].encode())] = inputs["content"].encode()
                    elif part.get("name") == "read":
                        text = "".join(
                            item.get("text", "") for item in state.get("content") or [] if item.get("type") == "text"
                        )
                        for candidate in read_candidates(text):
                            store[blob_hash(candidate)] = candidate
    return store


def recover_exact(out_root, indexes, store):
    """Write exact bytes for snapshot indexed paths under `out_root` and drop replay extras.

    Return the recovered count, the unrecovered indexed entries and the extras removed count.
    An indexed symlink takes the store bytes as its target path.
    """
    def alternatives(path):
        if "/PLANS/archive/" in path:
            _before, plan = path.split("/PLANS/archive/", 1)
            yield "AGENT-INSTRUCTIONS/PLANS/" + plan
        if "/USER-STORIES/archive/" in path:
            _before, plan = path.split("/USER-STORIES/archive/", 1)
            plan_name, _sep, rest = plan.partition("/")
            yield "AGENT-INSTRUCTIONS/PLANS/" + plan_name + "/user-stories" + ("/" + rest if rest else "")

    report = {"recovered": 0, "unrecovered": [], "extra_removed": 0, "extra_removed_by_half": {half: 0 for half in HALVES}}
    for (half, worktree), expected in sorted(indexes.items()):
        target = out_root / half / worktree
        for path, (mode, sha) in sorted(expected.items()):
            destination = target / path
            if mode == "120000":
                if sha not in store:
                    report["unrecovered"].append({"worktree": f"{half}/{worktree}", "path": path, "hash": sha})
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.is_symlink() or destination.is_file():
                    destination.unlink()
                elif destination.is_dir():
                    shutil.rmtree(destination)
                destination.symlink_to(store[sha].decode(errors="surrogateescape"))
                report["recovered"] += 1
                continue
            if destination.is_file() and not destination.is_symlink() and blob_hash(destination.read_bytes()) == sha:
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
                report["unrecovered"].append({"worktree": f"{half}/{worktree}", "path": path, "hash": sha})
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.is_symlink():
                destination.unlink()
            destination.write_bytes(data)
            report["recovered"] += 1
        if target.is_dir():
            for path in sorted(set(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()) - set(expected)):
                (target / path).unlink()
                report["extra_removed"] += 1
                report["extra_removed_by_half"][half] += 1
    return report


def move_tree(source, target):
    """Move every file under `source` into `target`, replacing a same-named target file."""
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


def finish_root(root_dir, other_root):
    """Apply the root finishing steps to one reconstructed half root on disk.

    The steps move plan folders and plan user stories into their archive folders, copy untouched
    `LOCAL` setup slots from the other half root, remove the workflow ignored paths, and set the
    `TOOLS` symlink to the instructions folder of the workflow checkout running the command.
    """
    instructions = root_dir / "AGENT-INSTRUCTIONS"
    for plan in PLANS:
        old = instructions / "PLANS" / plan
        archive = instructions / "PLANS" / "archive" / plan
        archive.mkdir(parents=True, exist_ok=True)
        stories = old / "user-stories"
        if stories.is_dir():
            target = instructions / "USER-STORIES" / "archive" / plan
            target.mkdir(parents=True, exist_ok=True)
            move_tree(stories, target)
        if old.is_dir():
            move_tree(old, archive)
    if other_root is not None and (other_root / "AGENT-INSTRUCTIONS").is_dir():
        other_instructions = other_root / "AGENT-INSTRUCTIONS"
        for path in other_instructions.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(other_instructions)
            if relative.parts[0] != "LOCAL" or relative.name in PER_HALF_SLOTS:
                continue
            target = instructions / relative
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    for ignored in ("BUILDING", "PLANNING", "SUBAGENTS", "README.md"):
        path = instructions / ignored
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    for ignored in (instructions / "PLANS" / "README.md", instructions / "PUBLISHING" / "export.py"):
        if ignored.exists() or ignored.is_symlink():
            ignored.unlink()
    tools = instructions / "TOOLS"
    if tools.is_symlink():
        tools.unlink()
    elif tools.is_dir():
        shutil.rmtree(tools)
    elif tools.exists():
        tools.unlink()
    target_dir = WORKFLOW_ROOT / "instructions" / "TOOLS"
    if target_dir.is_dir() and not tools.exists() and not tools.is_symlink():
        tools.symlink_to(str(target_dir))


def verify_trees(out_root, indexes, last_op):
    """Verify the written trees against snapshot indexes and return per-half counts and problems.

    An indexed path counts exact on a matching blob hash, with a symlink compared through its
    target bytes. A present path outside exact coverage counts replayed-only, and an absent
    indexed path counts missing. A present path with a differing hash counts mismatched and
    replayed-only, with the last replay operation in the problem line.
    """
    report = {}
    for half in HALVES:
        exact = replayed = missing = mismatched = 0
        problems = []
        half_root = out_root / half
        worktrees = sorted(path.name for path in half_root.iterdir() if path.is_dir()) if half_root.is_dir() else []
        for worktree in worktrees:
            target = half_root / worktree
            present = {}
            for path in sorted(target.rglob("*")):
                if path.is_symlink():
                    present[path.relative_to(target).as_posix()] = ("120000", blob_hash(os.readlink(path).encode(errors="surrogateescape")))
                elif path.is_file():
                    mode = "100755" if path.stat().st_mode & 0o111 else "100644"
                    present[path.relative_to(target).as_posix()] = (mode, blob_hash(path.read_bytes()))
            index = indexes.get((half, worktree))
            if index is None:
                replayed += len(present)
                continue
            for path, (mode, sha) in sorted(index.items()):
                actual = present.get(path)
                if actual is None:
                    missing += 1
                    problems.append(f"missing {worktree}/{path}")
                elif actual[0] == mode and actual[1] == sha:
                    exact += 1
                else:
                    mismatched += 1
                    replayed += 1
                    problems.append(f"mismatched {worktree}/{path} expected {sha} actual {actual[1]} last {last_op.get(path)}")
            replayed += sum(1 for path in present if path not in index)
        report[half] = {
            "exact": exact, "replayed_only": replayed, "missing": missing,
            "mismatched": mismatched, "problems": problems,
        }
    return report


def reconstruct_run(name, exports_by_half, folders, config, out_root, snapshot_root=None, clocks=None):
    """Rebuild each half worktrees under `out_root` and return the verification report.

    The stages run in order: seed bases at the run start, replay, snapshot indexes, exact
    recovery from the content store, root finishing for a root with no snapshot, half summaries
    in both roots, and verification against the snapshot hashes. A half with missing or
    mismatched indexed files keeps its written trees and report, and the command stops with a
    message naming the run, the half, the recovery stage and the paths.
    """
    seed = config["seed"]
    branches = config.get("branches") or ["main", *PLANS]
    if snapshot_root is None:
        snapshot_root = database_path().parent / "snapshot"
    all_infos = [
        entry["data"]["info"]
        for half in HALVES for entry in exports_by_half.get(half) or []
    ]
    if not all_infos:
        raise SystemExit(f"{name} reconstruction failed at the replay stage: the run has no exported sessions")
    earliest = min(info["time"]["created"] for info in all_infos)
    workflow_commit = seed_base_commit(seed, "seed/workflow", earliest)
    main_commit = seed_base_commit(seed, "seed/main", earliest)
    bases = {"workflow": seed_files(seed, workflow_commit), "main": seed_files(seed, main_commit)}
    trees, failures, unparsed, last_op = replay_run(exports_by_half, bases, folders)
    out_root.mkdir(parents=True, exist_ok=True)
    for (half, worktree), tree in sorted(trees.items()):
        target = out_root / half / worktree
        for path, data in sorted(tree.files.items()):
            destination = target / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
    with tempfile.TemporaryDirectory(prefix="toy-salvage-") as staging_text:
        staging = Path(staging_text)
        empty_dir = staging / "empty"
        empty_dir.mkdir()
        representatives = {}
        for half in HALVES:
            for entry in exports_by_half.get(half) or []:
                representatives.setdefault((half, entry["worktree"]), entry)
        indexes, repos = {}, set()
        for (half, worktree), entry in sorted(representatives.items()):
            repo = snapshot_repo(snapshot_root, entry.get("project_id"), entry["directory"])
            if repo is not None:
                try:
                    indexes[(half, worktree)] = snapshot_index(repo, empty_dir)
                except subprocess.CalledProcessError as error:
                    raise SystemExit(
                        f"{name}/{half} reconstruction failed at the snapshot index stage "
                        f"for worktree {worktree}: {error.stderr.strip()}"
                    )
                repos.add(repo)
        refs = [f"seed/{branch}" for branch in branches] + [workflow_commit, main_commit]
        store = content_store(exports_by_half, seed, refs, sorted(repos, key=str), staging)
        indexed_shas = {sha for index in indexes.values() for _mode, sha in index.values()}
        missing_shas = indexed_shas - set(store)
        if missing_shas:
            project_ids = {
                entry.get("project_id")
                for half in HALVES
                for entry in exports_by_half.get(half) or []
                if entry.get("project_id")
            }
            for project_id in sorted(project_ids):
                project_dir = snapshot_root / project_id
                if not project_dir.is_dir():
                    continue
                for repo in sorted(path for path in project_dir.iterdir() if path.is_dir()):
                    if repo in repos:
                        continue
                    for sha in sorted(missing_shas):
                        data = snapshot_blob_at(repo, sha, empty_dir)
                        if data is not None:
                            store[sha] = data
                            missing_shas.discard(sha)
                    if not missing_shas:
                        break
                if not missing_shas:
                    break
        recovery = recover_exact(out_root, indexes, store)
        other_half = {"serial": "parallel", "parallel": "serial"}
        for half in HALVES:
            root_dir = out_root / half / "root"
            if root_dir.is_dir() and (half, "root") not in indexes:
                finish_root(root_dir, out_root / other_half[half] / "root")
        if clocks:
            for half in HALVES:
                root_dir = out_root / half / "root"
                if root_dir.is_dir():
                    started, ended = clocks[half]
                    exports = exports_by_half[half]
                    infos = [entry["data"]["info"] for entry in exports]
                    target = root_dir / "AGENT-INSTRUCTIONS"
                    target.mkdir(parents=True, exist_ok=True)
                    summary_text = render_summary(
                        half, infos, started, ended, "Hotfix complete", "Wall clock to the hotfix"
                    )
                    (target / "run-summary.md").write_text(summary_text, encoding="utf-8")
                    (target / "run-data.json").write_text(
                        json.dumps(run_data(exports, started, ended), indent=1) + "\n", encoding="utf-8"
                    )
                    print(f"Wrote {target / 'run-summary.md'} and {target / 'run-data.json'}")
        verification = verify_trees(out_root, indexes, last_op)
    half_of_session = {}
    for half in HALVES:
        for entry in exports_by_half.get(half) or []:
            half_of_session[(entry["data"].get("info") or {}).get("id")] = half
    failures_by_half = {half: 0 for half in HALVES}
    for failure in failures:
        if failure["session"] in half_of_session:
            failures_by_half[half_of_session[failure["session"]]] += 1
    unparsed_by_half = {half: 0 for half in HALVES}
    for piece in unparsed:
        if piece.get("session") in half_of_session:
            unparsed_by_half[half_of_session[piece["session"]]] += 1
    problems = []
    report = {}
    for half in HALVES:
        counts = verification[half]
        report[half] = {
            "exact": counts["exact"],
            "replayed_only": counts["replayed_only"],
            "missing": counts["missing"],
            "mismatched": counts["mismatched"],
            "problems": counts["problems"],
            "edit_failures": failures_by_half[half],
            "unparsed_shell": unparsed_by_half[half],
            "extras_removed": recovery["extra_removed_by_half"][half],
            "worktrees": sorted(worktree for (item_half, worktree) in trees if item_half == half),
        }
        print(
            f"Reconstructed {name}/{half}: exact {counts['exact']}, "
            f"replayed-only {counts['replayed_only']}, missing {counts['missing']}, "
            f"mismatched {counts['mismatched']}, extras removed {recovery['extra_removed_by_half'][half]}, "
            f"edit failures {failures_by_half[half]}, unparsed shell {unparsed_by_half[half]}."
        )
        for problem in counts["problems"]:
            print(f"  {name}/{half} {problem}")
        if counts["problems"]:
            problems.append(
                f"{name}/{half} reconstruction failed at the verification stage: " + ", ".join(counts["problems"])
            )
    if problems:
        raise SystemExit(" ".join(problems))
    return report


def transcript_slug(title):
    """Return the transcript file slug for one session title."""
    return re.sub(r"[^a-z0-9]+", "-", (title or "session").lower()).strip("-") or "session"


def add_transcripts(target, half, branch, exports):
    """Add the top-level transcripts a branch worktree owns to a prepared tree dir."""
    folder = target / "transcripts"
    for entry in exports:
        info = entry["data"].get("info") or {}
        if info.get("parentID"):
            continue
        if entry["worktree"] == branch or (branch == "main" and entry["worktree"] == "root"):
            folder.mkdir(parents=True, exist_ok=True)
            filename = f"{transcript_slug(info.get('title'))}-{info.get('id')}.json"
            (folder / filename).write_text(entry["text"], encoding="utf-8")


def filtered_root(source, staging, name):
    """Build a workflow branch tree dir from a reconstructed root under its tracked paths.

    The tracked paths follow the root `.gitignore` shape: the `.gitignore`, the `TOOLS` symlink,
    the run summary and run data, and the `LOCAL`, `PLANS`, `PUBLISHING` and `USER-STORIES`
    folders, without `PLANS/README.md` and `PUBLISHING/export.py`.
    """
    target = staging / name
    target.mkdir(parents=True, exist_ok=True)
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
    return target


def commit_tree(tree_dir, seed, refname, message, staging):
    """Commit one prepared tree dir and fetch it into the seed under `refname`."""
    try:
        git("init", "-q", cwd=tree_dir)
        git("add", "-A", cwd=tree_dir)
        if not git("status", "--porcelain", cwd=tree_dir).strip():
            raise SystemExit(f"recording {refname} failed at the seed record stage: the tree holds no tracked file")
        git("commit", "-q", "-m", message, cwd=tree_dir)
        bundle = staging / (refname.replace("/", "-") + ".bundle")
        git("bundle", "create", str(bundle), "HEAD", cwd=tree_dir)
        git("fetch", "-q", "--no-tags", str(bundle), f"+HEAD:refs/heads/{refname}", cwd=seed)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"recording {refname} failed at the seed record stage: {error.stderr.strip()}")
    print(f"Recorded {refname} in the seed.")


def record_branches(name, exports_by_half, out_root, config):
    """Record reconstructed project and workflow branches in the seed from the written trees.

    Each project branch tree gains the transcripts of the top-level sessions that ran in its
    worktree, with half root sessions on the `main` branch. Each workflow branch takes the
    tracked paths of the reconstructed half root. A branch with no reconstructed worktree
    records no branch, and the record stage checks both half roots before the first fetch.
    """
    seed = config["seed"]
    branches = config.get("branches") or ["main", *PLANS]
    present = {}
    for half in HALVES:
        if not (out_root / half / "root").is_dir():
            raise SystemExit(
                f"recording {name}/{half} failed at the seed record stage: the reconstructed root is absent"
            )
        present[half] = [branch for branch in branches if (out_root / half / branch).is_dir()]
        for branch in branches:
            if branch not in present[half]:
                print(f"{name}/{half}/{branch} has no reconstructed worktree. No branch is recorded for it.")
    with tempfile.TemporaryDirectory(prefix="toy-salvage-record-") as staging_text:
        staging = Path(staging_text)
        for half in HALVES:
            exports = exports_by_half.get(half) or []
            root_source = out_root / half / "root"
            prepared = filtered_root(root_source, staging, f"{half}-workflow")
            commit_tree(prepared, seed, f"{name}/{half}/workflow", f"Record {name}/{half} workflow root", staging)
            for branch in present[half]:
                source = out_root / half / branch
                prepared = staging / f"{half}-{branch}"
                shutil.copytree(source, prepared, symlinks=True)
                add_transcripts(prepared, half, branch, exports)
                commit_tree(prepared, seed, f"{name}/{half}/{branch}", f"Record {name}/{half}/{branch}", staging)


def salvage_run(number, database=None, raw=None, config=None, reconstruct=False, snapshot_root=None):
    """Archive run `number`, and reconstruct its worktrees from the same exports when asked.

    `database` optionally names the session database in place of `database_path()`. `raw`
    optionally names the archive root in place of `toy/raw/`. `config` optionally supplies the
    settings object in place of the settings from `toy/toy.json`. `snapshot_root` optionally names
    the snapshot store in place of the folder beside the database. Without `reconstruct`, a half
    with a `project.git` folder records its seed branches from the surviving worktrees. With
    `reconstruct`, the archive stage runs first, the reconstruction stages run on the same
    exports, and the seed branches record from the reconstructed trees.
    """
    config = settings() if config is None else config
    database = database_path() if database is None else database
    raw_root = RAW if raw is None else raw
    name = pair_name(number, config["model"])
    folders = pair_folders(number, config["model"])
    pair = config["runs"] / name
    pair_roots = [config["runs"] / folder for folder in folders]
    found = load_sessions(database, pair_roots)
    if not any(found[half] for half in HALVES):
        raise SystemExit(
            f"no sessions for run {number} ({name}) in the session database {database}. Nothing was archived."
        )
    for half in HALVES:
        if not found[half]:
            raise SystemExit(
                f"run {number} ({name}) has no sessions in the {half} half of the session database "
                f"{database}. Nothing was archived."
            )
    exports_by_half, run_data_by_half, clocks, recordable = {}, {}, {}, {}
    for half in HALVES:
        exports = export_sessions(found[half])
        infos = [entry["data"]["info"] for entry in exports]
        started = min(info["time"]["created"] for info in infos)
        ended = max(session_end(info) for info in infos)
        exports_by_half[half] = exports
        run_data_by_half[half] = run_data(exports, started, ended)
        clocks[half] = (started, ended)
        recordable[half] = (pair / half / "project.git").is_dir()
    if not reconstruct:
        for half in HALVES:
            if recordable[half]:
                started, ended = clocks[half]
                write_summary(pair / half, {}, started=started, ended=ended, exports=exports_by_half[half])
    archive_pair(pair, exports_by_half, run_data=run_data_by_half, raw=raw_root)
    if reconstruct:
        out_root = raw_root / name / "reconstructed"
        root_for_snapshots = snapshot_root if snapshot_root is not None else Path(database).parent / "snapshot"
        pair_started = min(clocks[half][0] for half in HALVES)
        summary_clocks = {half: (pair_started, clocks[half][1]) for half in HALVES}
        reconstruct_run(
            name, exports_by_half, folders, config, out_root,
            snapshot_root=root_for_snapshots, clocks=summary_clocks,
        )
        record_branches(name, exports_by_half, out_root, config)
        print(f"Reconstructed run {number} ({name}) under {out_root} and recorded its branches in the seed.")
    else:
        for half in HALVES:
            if recordable[half]:
                record_half(pair / half, f"{name}/{half}", exports_by_half[half], config)
                print(f"Recorded the seed branches of {name}/{half} from {pair / half}.")
            else:
                print(
                    f"{name}/{half} has no project repository at {pair / half}. "
                    "Its sessions are archived without seed branches."
                )
    print(f"Archived run {number} ({name}) under {raw_root}.")


def main(argv):
    """Run the salvage command and return its exit status."""
    reconstruct = "--reconstruct" in argv
    rest = [arg for arg in argv if arg != "--reconstruct"]
    if len(rest) == 1 and rest[0].isdigit():
        salvage_run(int(rest[0]), reconstruct=reconstruct)
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
