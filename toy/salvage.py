"""Archive the sessions of one toy run that has no seed record.

Usage:
    python toy/salvage.py <n>

The command reads the seed, the runs folder and the model from `toy/toy.json` through
`toy/settings.py`. It locates the OpenCode session database from `XDG_DATA_HOME`, or from
`.local/share/opencode` under the home folder when `XDG_DATA_HOME` has no value. It reads the
database in read-only mode and groups the sessions of run `<n>` by half from their directories
under the pair folder.

The command exports each session through the OpenCode command line, builds each half's run data
from the exports, and writes the archive through `archive_pair` in `toy/run.py`, under `toy/raw/`.
A half with a `project.git` folder on disk also gets its summary and run data written in the half,
and its seed branches recorded through `record_half` in `toy/record.py`. A half without a
`project.git` folder gets its sessions archived without seed branches, and the command prints
that outcome for the half.
The command fails when the database holds no session for the run or for a half of the run.
"""

import json
import os
import sqlite3
import sys
import urllib.parse
from pathlib import Path

from record import pair_name, record_half, run_data, session_end, write_summary
from run import RAW, archive_pair
from service import export_session
from settings import settings

# The halves of a pair run, in archive order.
HALVES = ("serial", "parallel")


def database_path():
    """Return the OpenCode session database path for the operating system user.

    `XDG_DATA_HOME` names the data home when it has a value. The home folder's `.local/share`
    folder names the data home in its absence.
    """
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "opencode" / "opencode.db"


def find_sessions(database, pair):
    """Return the sessions of one pair folder grouped by half, as session ids with their directories.

    A session belongs to a half when its directory sits under that half's folder in the pair
    folder. The database opens in read-only mode.
    """
    if not database.is_file():
        raise SystemExit(f"the OpenCode session database {database} does not exist")
    pair_root = pair.resolve()
    name_pattern = pair.name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    found = {half: [] for half in HALVES}
    seen = set()
    connection = sqlite3.connect(f"file:{urllib.parse.quote(str(database), safe='/')}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "select id, directory from session_v2 where directory like ? escape '\\' order by time_created, id",
            (f"%{name_pattern}/%",),
        ).fetchall()
    except sqlite3.Error as error:
        raise SystemExit(f"could not read the OpenCode session database {database}: {error}")
    finally:
        connection.close()
    for session_id, directory in rows:
        if not session_id or not directory or session_id in seen:
            continue
        try:
            relative = Path(directory).resolve().relative_to(pair_root)
        except ValueError:
            continue
        if not relative.parts or relative.parts[0] not in HALVES:
            continue
        seen.add(session_id)
        found[relative.parts[0]].append((session_id, Path(directory)))
    return found


def build_exports(found_sessions):
    """Export the given sessions and return one export entry per session.

    Each entry holds the export key, the session directory, the export text and the parsed export,
    in the shape `export_half` in `toy/record.py` returns.
    """
    exports = []
    for session_id, directory in found_sessions:
        text = export_session(session_id)
        exports.append({
            "key": f"session {session_id}",
            "directory": directory,
            "text": text,
            "data": json.loads(text),
        })
    return exports


def salvage_run(number, database=None, raw=None, config=None):
    """Archive run `number` and record its seed branches for each half with a project repository.

    `database` optionally names the session database in place of `database_path()`. `raw`
    optionally names the archive root in place of `toy/raw/`. `config` optionally supplies the
    settings object in place of the settings from `toy/toy.json`. A half records its seed branches
    when its `project.git` folder exists on disk, and gets its sessions archived without seed
    branches in its absence. The archive step changes no file in the pair folder. The recording
    step writes the half's summary, run data and transcripts in the half.
    """
    config = settings() if config is None else config
    database = database_path() if database is None else database
    raw_root = RAW if raw is None else raw
    name = pair_name(number, config["model"])
    pair = config["runs"] / name
    found = find_sessions(database, pair)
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
    exports_by_half = {}
    run_data_by_half = {}
    clocks = {}
    recordable = {}
    for half in HALVES:
        exports = build_exports(found[half])
        infos = [entry["data"]["info"] for entry in exports]
        started = min(info["time"]["created"] for info in infos)
        ended = max(session_end(info) for info in infos)
        exports_by_half[half] = exports
        run_data_by_half[half] = run_data(exports, started, ended)
        clocks[half] = (started, ended)
        recordable[half] = (pair / half / "project.git").is_dir()
    for half in HALVES:
        if recordable[half]:
            started, ended = clocks[half]
            write_summary(pair / half, {}, started=started, ended=ended, exports=exports_by_half[half])
    archive_pair(pair, exports_by_half, run_data=run_data_by_half, raw=raw_root)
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
    if len(argv) == 1 and argv[0].isdigit():
        salvage_run(int(argv[0]))
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
