"""Drive the toy test runs' sessions, as the helper behind `toy/run.py`.

The functions here start, resume and answer the workflow sessions of a run pair or the baseline.
`toy/run.py` creates the workspaces, calls these functions, writes the run record and deletes the
folders. A person uses `toy/run.py`, never this module.

`drive_pair` drives `<prefix>-<model>-<n>/serial` and `<prefix>-<model>-<n>/parallel` in two threads, so their sessions start in
the same minute. The serial half starts one plan at a time with no coordinator, starts that plan's
release when the cleanup rows before `REL` are done, the plan session is idle, the plan is not
held and no question form is pending on it, starts the next plan when its release has archived the
plan and its release session is idle, and ends with the documentation hotfix. The parallel half
starts one `/plan` session in each plan's worktree, links them to the coordinator, starts each
plan's release in the reversed plan order once every earlier release has merged and archived its
plan and its release session is idle, and ends with its own documentation hotfix. After a half's
releases, the driver starts its
hotfix, answers it with the approval reply and waits for the completion line `HOTFIX COMPLETE`.

When a plan has a user-test (`UT`) row and reaches it, the driver waits for the plan orchestrator to start and
finish the suite writer, makes one `/user-test` attempt in its session, reads the merged report and
closes the plan's user test once. A close rewrites the plan's `UT` row to `done` in `full-plan.md`,
records the closed stage and sends the plan one message: the report path and any problems for one
remediation phase, the report path with a continuing instruction when no problem is listed, or the
failure reason with an instruction to continue without the test. The driver never retries, never
resends `/user-test` and starts no shadow session. One user test is in flight in a half at a time, and
a plan whose writer finished waits until the earlier user test closes. The driver waits while a lock
named in the project configuration is held by another session or run in the half's coordinator lock
store. When the only held project locks belong to the waiting plan session and that session is idle,
the driver starts `/user-test force` for it. A plan that holds a project lock while its own user test
is at the writing stage keeps it, and the driver starts that plan's test with `force`, so the run
takes the locks in one request. An idle plan-session lock holder in the same half is prompted once
per episode to release, and an idle holder that holds the lock after its prompt closes the waiting
plan's user test with a failure. When the half's `base_url` does not answer, the driver sends the
plan one prompt to start the server with its own PID captured and to stop it by that PID before
releasing the lock, and closes the plan's user test when the address does not answer on the next
idle pass. A `/user-test` start the plugin refuses closes the plan's user test with the plugin's
refusal. A merged report whose every story report cannot reach the base URL closes as an environment
failure. The writer wait runs from when the waiting plan is unheld with an idle session chain. The
driver sends `/user-test continue` when a merge-stage run pauses, after `PROVIDER_RETRY_WAIT` seconds
and again after each further wait while it is paused, and closes the plan's user test after
`USER_TEST_PAUSE_STALL` seconds. The driver clears a recorded `writing` or `merge` stage when the
plan's `UT` row is not due. A due row with a closed stage starts a fresh writing stage.

A project lock whose idle holder the plugin woke, and that the holder still holds one short reminder
interval later, stalls the pair by name.
A half in which no session runs for `IDLE_STALL` seconds, counted over every session in the half's
folder including child and user test sessions, stalls the pair.

The pair shares one stop signal and one clock. A session counts its automatic replies against the
limit `auto_replies` in `toy/toy.json`. A session is idle for the driver only when it is not running
and no session below it is running: a background subagent's completion resumes its parent, so the
driver answers the parent only after that work ends. A plan the coordinator holds before an
overlapping phase, or that the coordinator stopped at a status change, is not answered either, except the leading
plan of a channel the coordinator opened. That plan settles the overlap and may ask the user a
product question, so its message is answered. The coordinator or the partner orchestrator
resumes a held plan with the settlement. When a session in either half reaches the
limit, the whole run stops: the driver starts no new work in either half, interrupts every running
session in both halves and ends the clock at that moment. A failing reply counts the same way. A
turn whose newest assistant message carries a provider error spends no automatic reply, and the
driver sends the same reply again after 120 seconds. Provider errors that continue for 90 minutes
stall the pair.

`drive_baseline` starts one plain session with the text in the project's baseline folder `prompt.txt` and starts
another turn whenever the session goes idle without `ALL PLANS COMPLETE` as its last line. That
checkout loads none of this repository's plugins.

`Run` keeps the driver's record of a half in `.opencode/toy-drive.json`: the session it started for
each key, such as `plan plan-a` or `hotfix`, their creation times, the replies sent and the stall.
"""

import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from record import run_directories
from service import (
    active_sessions,
    api,
    busy,
    command,
    delete,
    evict_location,
    form_answer,
    idle,
    interrupt,
    last_assistant,
    location_commands,
    model_ref,
    pending_forms,
    prompt,
    reply_form,
    session_created,
    session_directory,
    sessions_in,
    start_command,
    start_session,
)
from settings import HALVES, settings

# Seconds between two reads of a run's state while the driver waits.
POLL = 30
# Seconds a freshly booted location may take to register the workflow commands.
COMMAND_WAIT = 60
STATUS_ROW = re.compile(r"^\|\s*([A-Za-z0-9.]+)\s*\|[^|]*\|\s*([A-Za-z ]+?)\s*\|")
FINISHED = {"done", "not applicable"}
USER_TEST = "UT"
RELEASE = "REL"
# Seconds an accepted /user-test may take to write its run state file.
USER_TEST_START_WAIT = 120
# Seconds a half may have no running session before the pair stalls.
IDLE_STALL = 600
# Seconds from the end of a provider-error turn to the driver's next prompt.
PROVIDER_RETRY_WAIT = 120
# Seconds of consecutive provider errors after which the pair stalls.
PROVIDER_ERROR_STALL = 5400
# Seconds a paused user test may stay paused before the plan's user test closes.
USER_TEST_PAUSE_STALL = PROVIDER_ERROR_STALL
# Reply for a plan session: approves the recommendation and keeps the user test and release with
# the driver.
APPROVE = (
    "Approved — use your recommendation and continue. I will not run commands or perform actions for you, with "
    "these exceptions that are part of the run: if your plan has a user-test row that is not done, I run "
    "`/user-test` once the rows before it are done and your story suite is ready; and I start the release as a "
    "separate session once your rows before `REL` are done. Do not run those yourself. If your recommendation "
    "asks me for anything else, proceed without it and do not wait for me."
)
# Reply for a release or hotfix session: approves the recommendation.
APPROVE_SESSION = (
    "Approved — use your recommendation and continue. I will not run commands or perform actions for you; if "
    "your recommendation asks me to run something or do something, proceed without it and do not wait for me."
)
# Prompt paragraph on starting the user test server with its own captured PID.
SERVER_START_RULE = (
    "Start the server with its own PID captured: run `cd <worktree>` on its own line and then "
    "`python3 serve.py --port <port> > <log> 2>&1 & pid=$!`, or run "
    "`(cd <worktree> && exec python3 serve.py --port <port>) > <log> 2>&1 & pid=$!`. A "
    "`cd <worktree> && python3 serve.py --port <port> &` list runs in a subshell and `$!` is the "
    "subshell PID, so stopping it leaves `serve.py` running. After `kill \"$pid\"`, confirm the "
    "port no longer listens with `ss -ltn` or a failing `curl` before releasing the lock. If the "
    "port still answers, the listener is not yours: do not kill it, record its port and PID from "
    "`ss -ltnp` when visible, and report it."
)
CONTINUE = "Continue until every plan is complete."
COMPLETE = "ALL PLANS COMPLETE"
HOTFIX_COMPLETE = "HOTFIX COMPLETE"
AUTONOMOUS = (
    "For this session I approve any suggestion you have. Work fully autonomously and do not stop "
    "until the plan is finished or you reach a user milestone (user test, release). At a milestone, "
    "report ready and stop: the driver answers acceptance asks like survey approval, and starts "
    "release as a separate session — running release yourself is never approved, whatever approvals "
    "you receive. Never use web search, web fetch, or image/video generation in this run; probe "
    "the toy locally with curl and the browser tooling instead."
)

PLAN_BRIEF = "This is the {subject} plan on branch {plan}."
PLAN_RULES = (
    "This is a test run of the toy project. Use autonomous mode for the routine loop: take the "
    "decisions inside the approved scope yourself and record each one in autonomous-decisions.md. "
    "Ask me only for product decisions, acceptance, and plan closure, as plain chat text with your "
    "recommendation so I can answer in a line. Never use the question tool in this run: no user "
    "answers it here and a pending question blocks your session; the standing approval below covers "
    "routine decisions. The first phase is detailed. "
    "If your plan has a user-test (`UT`) row, the user test is part of the run: when you reach "
    "it, start the user-story writer and wait for its completion message. The user test runs "
    "once: I run /user-test while the UT row is not done, once the rows before it are done and your story "
    "suite is ready, mark the UT row done in full-plan.md, and send one closing message. Never run /user-test yourself "
    "and never ask me to run it. If its report lists problems, add one remediation phase for "
    "them and continue. If it fails in any way, continue without it. Never ask for or wait on a "
    "retry. A plan without that row starts no user test. Never start a shadow session. "
    f"{AUTONOMOUS}"
)
PLAN_LINK = "I link you to the coordinator now."
PLAN_SOLO = "No coordinator watches this run and no other plan runs beside yours."
RELEASE_COMMON = (
    "This is a test run of the toy project. No export, public checkout or deployment applies: "
    "publish.md is authoritative and the toy publishes nothing, so skip those steps. Merge in the "
    "integration worktree and resolve every conflict by the shared designs in "
    "AGENT-INSTRUCTIONS/PLANS/shared/ and the plans' done contracts, then run the fast gate and "
    "{gate} in main. The root README and the documentation pages belong to the "
    "documentation hotfix after the last release, so leave them out unless a merge breaks a "
    "statement in them. Never use the question tool in this run: no user answers it here and a pending "
    "question blocks your session; this brief's standing approval covers every release gate, "
    "including the archive move. If a shell command is rejected for writing workflow instruction "
    "files, load the my-workflow skill first and retry as the rejection directs. Ask me only in "
    "plain chat text for product decisions and anything the workflow cannot settle. "
    f"{AUTONOMOUS}"
)
# Names for the release order positions in a parallel release brief, in order from first.
RELEASE_POSITIONS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")


def _join_items(items):
    """Join plan names as one name, two names joined by and, or a comma list ending with and."""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def parallel_release_brief(project, plan):
    """Return the parallel release brief for one plan, naming its place in the reversed plan order."""
    order = list(reversed(project["plans"]))
    index = order.index(plan)
    earlier, later = order[:index], order[index + 1:]
    integration = project["integration"]
    if not earlier and later:
        return (
            f"Release coordination: {plan} merges first and closes now. Merge {plan} into {integration}, then "
            f"close and archive {plan} on its own. Before archiving, resolve every docs-pass item this branch can "
            f"resolve; for each item {_join_items(later)} must resolve because it edits a shared file, copy it into "
            f"that plan's docs-pass.md with its owner, and clear it from {plan}'s list. Do not keep {plan} open for another "
            f"release. Report the merge, the handed-off items and the archive move, then stop."
        )
    if earlier and later:
        position = RELEASE_POSITIONS[index] if index < len(RELEASE_POSITIONS) else f"number {index + 1}"
        return (
            f"Release coordination: {plan} merges {position}, over {_join_items(earlier)}, and closes now. "
            f"Merge {plan} into {integration}, then close and archive {plan} on its own. Before archiving, resolve "
            f"every docs-pass item this branch can resolve; for each item {_join_items(later)} must resolve because "
            f"it edits a shared file, copy it into that plan's docs-pass.md with its owner, and clear it from "
            f"{plan}'s list. Do not keep {plan} open for another release. Report the merge, the handed-off items "
            f"and the archive move, then stop."
        )
    if later == [] and earlier:
        return (
            f"Release coordination: {plan} merges last, over {_join_items(earlier)}, and closes only {plan}. "
            f"Merge {plan} into {integration}, resolve every docs-pass item held for this release in {plan}'s list "
            f"(including items handed over by {_join_items(earlier)}), including the repository map in "
            f"AGENT-INSTRUCTIONS/LOCAL/project.md. When the gates pass, close and archive {plan}. "
            f"{_join_items(earlier)} are already archived by their own releases; do not touch them."
        )
    return (
        f"Release coordination: {plan} is the only plan and closes now. Merge {plan} into {integration}, resolve "
        f"every docs-pass item in {plan}'s list, including the repository map in "
        f"AGENT-INSTRUCTIONS/LOCAL/project.md. When the gates pass, close and archive {plan}. Report the merge, "
        f"the items and the archive move, then stop."
    )


SERIAL_RELEASE = (
    "Release coordination: {plan} is the only open plan in this release and closes now. Merge {plan} "
    "into {integration}, resolve every docs-pass item it can resolve, run the fast gate and {gate} "
    "in {integration}, then close and archive {plan}. Report the merge, the items and the archive move, "
    "then stop."
)
HOTFIX_BRIEF = (
    "This is a documentation hotfix of the toy project's test run, after all {count} plans were "
    "released and closed. No export, public checkout or deployment applies: publish.md is "
    "authoritative and the toy publishes nothing.\n\n"
    "Write the project's documentation for the program as it is on main:\n"
    "- the root README.md by the root README guide, with a logo: brief a document-writer for four "
    "candidates by the logo guide, then choose one yourself in autonomous mode and record the choice "
    "and its reason in your report;\n"
    "- documentation pages under docs/ that the program warrants beside docs/requirements.md, "
    "following the documentation style guide, with a diagram where one explains the program "
    "better than prose.\n\n"
    "You may update AGENT-INSTRUCTIONS/LOCAL/documentation-pages.md and "
    "AGENT-INSTRUCTIONS/LOCAL/project.md so they name the documentation set you write. Propose the "
    "page set and the README sections to me in one message with your recommendation, then write "
    "them. Commit on main once the documentation gate passes, inspect every image, and report. "
    "When the documentation is written, committed and checked, end your final message with this "
    "line on its own:\n\n"
    f"{HOTFIX_COMPLETE}\n\n"
    f"{AUTONOMOUS}"
)


def prepare_half(root, branches):
    """Evict and warm every location of a half before its first session starts.

    The service caches a location's plugin setup, commands included. A workspace registered after
    that setup receives the session rules but not the commands, so reusing a run path without
    clearing the cache starts sessions that cannot run `/plan` or `/release`. Disposing the cached
    location after `setup-workspace.py` registered the workspace makes the next use boot with the
    workspace in the bindings file; the warm read waits for both commands.
    """
    directories = [root, *(root / branch for branch in branches)]
    for directory in directories:
        evict_location(directory)
    for directory in directories:
        deadline = time.time() + COMMAND_WAIT
        while time.time() < deadline:
            if {"plan", "release"} <= location_commands(directory):
                break
            time.sleep(1)
        else:
            raise SystemExit(f"{directory} did not register the plan and release commands")


def prepare_pair(pair, project):
    """Prepare both halves of a new pair for their first sessions."""
    for name in HALVES:
        prepare_half(pair / name, project["branches"])


def last_line_is(text, line):
    """Report whether the last non-empty line of a message is the given line."""
    lines = [part.strip() for part in text.splitlines() if part.strip()]
    return bool(lines) and lines[-1] == line


def user_test_report(root, plan):
    """Return the merged report path of a plan's user test."""
    return Path(root) / "AGENT-INSTRUCTIONS" / "PLANS" / plan / "user-stories" / "report.md"


def user_test_base_url(root):
    """Return the `base_url` in one half's user test config, or None when the file or key is absent."""
    path = Path(root) / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("base_url")


def server_answers(url):
    """Return whether one GET to `url` answers with status 200 within two seconds."""
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except (OSError, ValueError, urllib.error.HTTPError):
        return False


def report_problems(report):
    """Return the `###` titles under the merged report's `## Problems` section."""
    titles = []
    in_problems = False
    for line in report.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            in_problems = line.strip() == "## Problems"
        elif in_problems and line.startswith("### "):
            titles.append(line[4:].strip())
    return titles


def user_test_failure_message(reason):
    """Return the close message for a user test that failed for `reason`."""
    return (
        f"The user test failed: {reason}; it is closed and is not retried; the UT row is marked done; "
        "continue with the next step without it."
    )


def close_user_test(run, plan, key, message):
    """Close a plan's user test once: mark its row done, record the closed stage and prompt the plan."""
    last = last_assistant(run.sessions[key])
    if last is not None:
        run.replies(run.sessions[key])["last"] = last["id"]
    run.mark_user_test_done(plan)
    run.set_user_test_stage(plan, "closed")
    prompt(run.sessions[key], message)


class Run:
    """One half of a run: its folder, the driver's record of its sessions and the plan state."""

    def __init__(self, root, project=None):
        self.root = Path(root)
        self.project = project or settings()
        if not self.root.is_dir():
            raise SystemExit(f"{self.root} does not exist; create it with toy/run.py new")
        self.record = self.root / ".opencode" / "toy-drive.json"
        data = json.loads(self.record.read_text(encoding="utf-8")) if self.record.exists() else {}
        if data and "sessions" not in data:
            raise SystemExit(f"{self.record} is not a session record this driver reads")
        self.meta = data
        self.sessions = self.meta.setdefault("sessions", {})
        self.meta.setdefault("replies", {})
        self.meta.setdefault("created", {})
        self.meta.setdefault("stalled", None)
        self.meta.setdefault("user_tests", {})
        self.pair = None
        self.idle_since = None
        self.locations = {}

    def save(self):
        self.record.parent.mkdir(parents=True, exist_ok=True)
        self.record.write_text(json.dumps(self.meta, indent=2) + "\n", encoding="utf-8")

    def remember(self, key, session):
        session_id = session["id"] if isinstance(session, dict) else session
        self.sessions[key] = session_id
        if isinstance(session, dict) and session_created(session):
            # A half can finish and read both halves' clocks while the other half records a session.
            if self.pair:
                with self.pair.lock:
                    self.meta["created"][session_id] = session_created(session)
            else:
                self.meta["created"][session_id] = session_created(session)
        self.save()
        print(f"{key}: session {session_id}")

    def replies(self, session):
        return self.meta["replies"].setdefault(session, {"count": 0, "last": ""})

    def discarded(self):
        """Return whether the discard marker file exists for this run."""
        return (self.root / ".opencode" / "toy-discarded").exists()

    def halted(self):
        """Return whether the run stops for a stall or a discard."""
        # `save` rewrites `toy-drive.json` from memory, so the discard marker is a separate file.
        return (self.pair.stop.is_set() if self.pair else bool(self.meta["stalled"])) or self.discarded()

    def wait(self):
        if self.pair:
            self.pair.stop.wait(POLL)
        else:
            time.sleep(POLL)
        self.check_idle()
        self.check_stuck_locks()

    def check_stuck_locks(self):
        """Stall the pair when a lock the plugin woke its holder about is still held by an idle holder.

        The plugin wakes a stopped holder and the root of its session tree once, and records the time
        on the lock as `woken`. One short reminder interval later the driver stalls by name.
        """
        if self.halted():
            return
        woken = [entry for entry in self.project_lock_entries() if entry.get("woken") and not entry.get("userTest")]
        if not woken:
            return
        settings_file = self.root / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json"
        wait = json.loads(settings_file.read_text(encoding="utf-8"))["lock_reminder_short_minutes"] * 60
        active = active_sessions()
        for entry in woken:
            if time.time() - datetime.fromisoformat(entry["woken"]).timestamp() >= wait and idle(entry["holder"], active):
                key = next(reversed(self.sessions), "half")
                self.stall(key, "", f"session {entry['holder']} still holds lock {entry['resource']} after the plugin woke it")
                return

    def running(self):
        """Report whether any session runs in this half's folder, or below a session the driver started.

        A user test's tester and merger sessions have no parent, so the half is read by folder: the
        service lists every workspace's running sessions.
        """
        active = active_sessions()
        for session in active:
            if session not in self.locations:
                info = (api("get", f"/api/session/{session}") or {}).get("data") or {}
                where = session_directory(info)
                if not where:
                    continue
                self.locations[session] = Path(where).resolve()
            if self.locations[session].is_relative_to(self.root.resolve()):
                return True
        return any(not idle(session, active) for session in self.sessions.values())

    def check_idle(self):
        """Stall the pair when no session has run in this half for IDLE_STALL seconds."""
        if self.halted():
            return
        now = time.time()
        if self.running():
            self.idle_since = None
        elif self.idle_since is None:
            self.idle_since = now
        elif now - self.idle_since >= IDLE_STALL:
            key = next(reversed(self.sessions), "half")
            self.stall(key, "", f"no session ran in the {self.root.name} half for {IDLE_STALL // 60} minutes")

    def stall(self, key, message, reason):
        """Record the stalled session and stop the pair."""
        data = {
            "half": self.root.name,
            "key": key,
            "session": self.sessions.get(key),
            "last_message": message,
            "reason": reason,
            "at": time.time() * 1000,
        }
        self.meta["stalled"] = data
        self.save()
        print(f"stalled: {data['half']} half, {key} session {data['session']}. Reason: {reason}.")
        if self.pair:
            self.pair.halt(data)

    def plan_folder(self, plan):
        plans = self.root / "AGENT-INSTRUCTIONS" / "PLANS"
        return plans / plan if (plans / plan).is_dir() else plans / "archive" / plan

    def archived(self, plan):
        return (self.root / "AGENT-INSTRUCTIONS" / "PLANS" / "archive" / plan).is_dir()

    def merged(self, plan):
        check = subprocess.run(
            ["git", "merge-base", "--is-ancestor", plan, "HEAD"],
            cwd=self.root / self.project["integration"],
            capture_output=True,
        )
        return check.returncode == 0

    def release_due(self, plan):
        """Report whether the plan's cleanup rows before `REL` are done and its release is next."""
        rows = self.plan_rows(plan)
        release = next((row for row in rows if row.group(1) == RELEASE), None)
        if release is None or release.group(2).strip().lower() in FINISHED:
            return False
        return all(
            row.group(2).strip().lower() in FINISHED
            for row in rows
            if row.group(1) != RELEASE
        )

    def plan_rows(self, plan):
        """Return the plan's status rows, without the header row."""
        full = self.plan_folder(plan) / "full-plan.md"
        if not full.is_file():
            return []
        return [
            row
            for row in (STATUS_ROW.match(line) for line in full.read_text(encoding="utf-8").splitlines())
            if row and row.group(1) != "Phase"
        ]

    def user_test_row(self, plan):
        """Return the plan's `UT` status row, or None when the plan has no user-test row."""
        return next((row for row in self.plan_rows(plan) if row.group(1) == USER_TEST), None)

    def user_test_due(self, plan):
        """Report whether the plan's user-test row is the next cleanup unit of work."""
        row = self.user_test_row(plan)
        if row is None or row.group(2).strip().lower() in FINISHED:
            return False
        return all(
            other.group(2).strip().lower() in FINISHED
            for other in self.plan_rows(plan)
            if other.group(1) not in (USER_TEST, RELEASE)
        )

    def mark_user_test_done(self, plan):
        """Rewrite the plan's `UT` status cell to `done`, stopping when the plan or row is absent."""
        full = self.plan_folder(plan) / "full-plan.md"
        if not full.is_file():
            raise SystemExit(f"{full} does not exist; the user-test row cannot be marked done")
        lines = full.read_text(encoding="utf-8").splitlines(keepends=True)
        for index, line in enumerate(lines):
            row = STATUS_ROW.match(line)
            if row and row.group(1) == USER_TEST:
                start, end = row.span(2)
                lines[index] = line[:start] + "done" + line[end:]
                break
        else:
            raise SystemExit(f"{full} has no {USER_TEST} row; the user-test row cannot be marked done")
        full.write_text("".join(lines), encoding="utf-8")

    def user_test_stage(self, plan):
        """Return the driver's recorded user-test stage for the plan, or None before it starts."""
        return self.meta["user_tests"].get(plan)

    def user_test_in_flight(self, plan):
        """Report whether another plan of this run holds user-test stage `merge`."""
        return any(
            other != plan
            and (entry := self.user_test_stage(other))
            and entry.get("stage") == "merge"
            for other in self.meta["user_tests"]
        )

    def set_user_test_stage(
        self, plan, stage, since=None, seen=None, lock_prompt=None, paused_since=None, continued=None, server_prompted=None
    ):
        """Record the plan's user-test stage, keeping undriven fields unless a value is given.

        The stage is `writing`, `merge` or `closed`.
        """
        current = self.meta["user_tests"].get(plan) or {}
        self.meta["user_tests"][plan] = {
            "stage": stage,
            "since": current.get("since") if since is None else since,
            "seen": current.get("seen", False) if seen is None else seen,
            "lock_prompt": (current.get("lock_prompt") or {}) if lock_prompt is None else lock_prompt,
            "paused_since": current.get("paused_since", 0) if paused_since is None else paused_since,
            "continued": current.get("continued", 0) if continued is None else continued,
            "server_prompted": current.get("server_prompted", False) if server_prompted is None else server_prompted,
        }
        self.save()

    def user_test_writer(self, plan):
        """Return the suite writer session this plan's orchestrator started, or None until it exists."""
        parent = self.sessions.get(f"plan {plan}")
        if not parent:
            return None
        writers = [
            session
            for session in sessions_in(self.root / plan)
            if session.get("agent") == "user-story-writer" and session.get("parentID") == parent
        ]
        if not writers:
            return None
        return max(writers, key=lambda session: session_created(session) or 0)

    def user_test_paused(self, plan):
        """Report whether the plan's run state file exists and holds a paused job."""
        file = self.root / ".opencode" / "coordinator" / "user-test" / f"{plan}.json"
        if not file.exists():
            return False
        state = json.loads(file.read_text(encoding="utf-8"))
        return any(job.get("status") == "paused" for job in state.get("jobs") or [])

    def linked(self, plan):
        links = self.root / ".opencode" / "coordinator" / "links.json"
        if not links.exists():
            return False
        data = json.loads(links.read_text(encoding="utf-8"))
        return plan in (data.get("linked") or {}).values()

    def held(self, plan):
        """Report whether the coordinator has this plan stopped or waiting to stop before a phase.

        A plan with no coding phase left (a side without a phase) works until the coordinator
        stops it at its next status change, and its approvals are what flip that status, so it
        counts as held only once it was stopped. The leading plan of a channel the coordinator
        opened is not held: it settles the overlap and may ask the user a product question.
        """
        file = self.root / ".opencode" / "coordinator" / "holds.json"
        if not file.exists():
            return False
        pairs = json.loads(file.read_text(encoding="utf-8"))["pairs"]
        return any(
            side["plan"] == plan
            and not (record["channel"] and record["leading"] == plan)
            and (side["phase"] is not None or side["reached"])
            for record in pairs
            for side in record["sides"]
        )

    def project_lock_entries(self):
        """Return the lock entries for the project configuration names in the half workspace lock store."""
        names = set(self.project["locks"])
        if not names:
            return []
        file = self.root / ".opencode" / "coordinator" / "locks.json"
        if not file.exists():
            return []
        locks = json.loads(file.read_text(encoding="utf-8")).get("locks") or []
        return [entry for entry in locks if entry.get("resource") in names]

    def user_test_failure(self, plan, since):
        """Return why the plugin refused `/user-test` after `since`, or an empty string."""
        file = self.root / ".opencode" / "coordinator" / "user-test" / f"{plan}.failure.json"
        if not file.exists():
            return ""
        failure = json.loads(file.read_text(encoding="utf-8"))
        return failure["message"] if datetime.fromisoformat(failure["at"]).timestamp() >= since - 1 else ""


class Pair:
    """One numbered run: its serial and parallel halves, one stop signal and one clock."""

    def __init__(self, root, project):
        self.root = Path(root)
        self.project = project
        if not self.root.is_dir():
            raise SystemExit(f"{self.root} does not exist; create it with toy/run.py new")
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.stall = None
        self.start = time.time() * 1000
        self.end = None
        self.halves = [Run(self.root / name, project) for name in HALVES]
        for run in self.halves:
            run.pair = self

    def halt(self, data):
        """Stop the whole pair at the first stall."""
        with self.lock:
            if self.stop.is_set():
                return
            self.stall = data
            self.end = time.time() * 1000
            self.stop.set()
        print(f"stopping both halves at {data['half']} {data['key']} session {data['session']}")

    def start_time(self):
        """The creation time of the earliest session this pair recorded."""
        with self.lock:
            stamps = [stamp for run in self.halves for stamp in run.meta["created"].values() if stamp]
        return min(stamps) if stamps else self.start


def start_plans(run, plans, link):
    for plan in plans:
        key = f"plan {plan}"
        if key not in run.sessions:
            session = start_session(run.root / plan, f"Plan {plan}", run.project)
            brief = PLAN_BRIEF.format(subject=run.project["plan_subjects"][plan], plan=plan)
            command(session["id"], "plan", f"{brief} {PLAN_RULES} {PLAN_LINK if link else PLAN_SOLO}")
            run.remember(key, session)
    if link:
        for plan in plans:
            if not run.linked(plan):
                command(run.sessions[f"plan {plan}"], "coordinator-link")
                if not run.linked(plan):
                    raise SystemExit(f"{plan} is not linked; read the note in its session")
                print(f"linked {plan}")


def start_release(run, plan, brief):
    key = f"release {plan}"
    if key in run.sessions:
        return
    session = start_session(run.root / plan, f"Release {plan}", run.project)
    common = RELEASE_COMMON.format(gate=run.project["release_gate"])
    command(session["id"], "release", f"{brief}\n\n{common}")
    run.remember(key, session)


def start_hotfix(run):
    if "hotfix" in run.sessions:
        print(f"hotfix: session {run.sessions['hotfix']} is already started")
        return
    worktree = run.root / run.project["integration"]
    before = {session["id"] for session in sessions_in(worktree)}
    # `/release` in the integration worktree opens its own "Release hotfix" session, so the session
    # it is sent from only carries the command and is deleted once the hotfix session exists.
    carrier = start_session(worktree, "Hotfix command", run.project)
    command(carrier["id"], "release", HOTFIX_BRIEF.replace("{count}", str(len(run.project["plans"]))))
    started = [session for session in sessions_in(worktree) if session["id"] not in before | {carrier["id"]} and session["title"] == "Release hotfix"]
    if len(started) != 1:
        raise SystemExit(f"expected one new Release hotfix session in {worktree}, found {len(started)}")
    delete(carrier["id"])
    if started[0].get("model") != model_ref(run.project["model"]):
        interrupt(started[0]["id"])
        raise SystemExit(f"the hotfix session runs {started[0].get('model')}, not {run.project['model']}; it is interrupted")
    run.remember("hotfix", started[0])


def provider_error(message):
    """Report whether the message is an assistant turn the provider failed to produce."""
    return str((message.get("error") or {}).get("type", "")).startswith("provider.")


def send_counted_reply(run, key, session, stall_message, send, message_id=None):
    """Count and send one automatic reply, stalling the pair when the session's limit is spent.

    Return "sent" when `send` succeeds, "failed" when it fails below the limit and "stopped"
    when the pair stalls on the reply limit or on a failure at the limit. A sent reply with a
    `message_id` records that message as the session's last answered message.
    """
    state = run.replies(session)
    limit = settings()["auto_replies"]
    if state["count"] >= limit:
        run.stall(key, stall_message, "reply limit")
        return "stopped"
    state["count"] += 1
    run.save()
    try:
        send()
    except SystemExit as error:
        print(f"{key}: the reply failed: {error}")
        if state["count"] >= limit:
            run.stall(key, stall_message, "failed replies")
            return "stopped"
        return "failed"
    if message_id is not None:
        state["last"] = message_id
        run.save()
    print(f"{key}: replied {state['count']}/{limit}")
    return "sent"


def new_output(run, key, active=None):
    """Return the session's newest message when it is idle with output the driver has not answered.

    A pending form on the session receives its first-option answer before the idle check, counted
    as one automatic reply. A form with an external or unknown field stalls the pair. A
    provider-error message is returned so `answer` can retry it after the wait.
    """
    session = run.sessions[key]
    if key.startswith("plan "):
        plan = key.split(" ", 1)[1]
        if run.held(plan):
            return None
        stage = run.user_test_stage(plan)
        if stage and stage["stage"] in ("writing", "merge"):
            return None
    if not run.halted():
        forms = pending_forms(session)
        if forms:
            form = forms[0]
            form_message = f"pending form {form.get('id') or '?'} ({form.get('title') or 'pending form'}) on session {session}"
            value = form_answer(form)
            if value is None:
                run.stall(key, form_message, "pending form needs an external or unknown field answer")
                return None
            send_counted_reply(
                run, key, session, form_message, lambda: reply_form(session, form.get("id"), value)
            )
            return None
    if not idle(session, active):
        return None
    message = last_assistant(session)
    state = run.replies(session)
    if message is None or message["id"] == state["last"]:
        return None
    if not provider_error(message) and state.pop("provider_since", None) is not None:
        run.save()
    return message


def answer(run, key, text, message):
    """Send one automatic reply, or stop the pair when the session's limit is spent.

    A provider-error message is retried after `PROVIDER_RETRY_WAIT` seconds without spending an
    automatic reply, and consecutive provider errors stall after `PROVIDER_ERROR_STALL` seconds.
    """
    if run.halted():
        return False
    session = run.sessions[key]
    if provider_error(message):
        return answer_provider_error(run, key, session, text, message)
    outcome = send_counted_reply(
        run, key, session, message["text"], lambda: prompt(session, text), message["id"]
    )
    if outcome == "stopped":
        return False
    # A failed reply spends one automatic reply and the next poll retries the same message.
    return True


def answer_provider_error(run, key, session, text, message):
    """Retry one provider-error turn after the wait, without spending an automatic reply.

    `provider_since` in the session's reply state starts at the first error of an episode and
    ends when a message without a provider error arrives. Past `PROVIDER_ERROR_STALL` seconds the
    pair stalls with the provider error as its last message. A failed retry prompt prints the
    error and leaves the retry state unchanged, so the next poll retries the same error.
    """
    state = run.replies(session)
    now = time.time()
    if "provider_since" not in state:
        state["provider_since"] = now
        run.save()
    if now - state["provider_since"] >= PROVIDER_ERROR_STALL:
        error = message.get("error") or {}
        run.stall(
            key,
            error.get("message", ""),
            f"provider errors continued for {PROVIDER_ERROR_STALL // 60} minutes",
        )
        return False
    ended = (message["time"].get("completed") or message["time"].get("created") or 0) / 1000
    if now - ended < PROVIDER_RETRY_WAIT:
        return True
    try:
        prompt(session, text)
    except SystemExit as error:
        print(f"{key}: the provider-error retry failed: {error}")
        return True
    run.idle_since = None
    state["last"] = message["id"]
    run.save()
    print(f"{key}: provider error, retried without spending a reply")
    return True


def answer_releases(run, plans, active=None):
    """Answer every unfinished release of `plans` until one reply fails."""
    for plan in plans:
        key = f"release {plan}"
        if key in run.sessions and not run.archived(plan):
            message = new_output(run, key, active)
            if message and not answer(run, key, APPROVE_SESSION, message):
                return


def drive_hotfix(run):
    """Start or resume the documentation hotfix and answer it until it completes."""
    if run.halted():
        return "stalled"
    start_hotfix(run)
    while not run.halted():
        active = active_sessions()
        message = new_output(run, "hotfix", active)
        if message:
            if last_line_is(message["text"], HOTFIX_COMPLETE):
                return "done"
            if not answer(run, "hotfix", APPROVE_SESSION, message):
                break
        run.wait()
    return "stalled"


def release_finished(run, plan, active):
    """Report whether the plan's release finished, merged and archived, and is idle.

    A recorded release session must be idle. With no release session, a plan session idle after
    itself merging and archiving also counts, so a self-released plan advances instead of looping
    approvals.
    """
    if not (run.merged(plan) and run.archived(plan)):
        return False
    release = run.sessions.get(f"release {plan}")
    if release:
        return idle(release, active)
    plan_session = run.sessions.get(f"plan {plan}")
    return bool(plan_session and idle(plan_session, active))


def release_started_or_finished(run, plan, active):
    """Report whether a plan's release already started or finished, so its plan session is not answered."""
    return (
        release_finished(run, plan, active)
        or f"release {plan}" in run.sessions
        or run.archived(plan)
    )


def completed(run, active=None, baseline=False):
    """Report whether the run's closing session is idle with its completion line last.

    A half reports on its hotfix session and the hotfix completion line. The baseline reports on
    its baseline session and the all-plans completion line.
    """
    key = "baseline" if baseline else "hotfix"
    line = COMPLETE if baseline else HOTFIX_COMPLETE
    session = run.sessions.get(key)
    if not session or not idle(session, active):
        return False
    message = last_assistant(session)
    return message is not None and last_line_is(message["text"], line)


def drive_user_test(run, plan, key, active=None):
    """Drive one plan's user-test row and return whether it handled the plan this pass."""
    entry = run.user_test_stage(plan)
    if not run.user_test_due(plan):
        if entry and entry.get("stage") in ("writing", "merge"):
            run.set_user_test_stage(plan, "closed")
        return False
    stage = entry["stage"] if entry else None
    if stage is None:
        run.set_user_test_stage(plan, "writing", since=time.time())
        return True
    if stage == "closed":
        run.set_user_test_stage(
            plan,
            "writing",
            since=time.time(),
            seen=False,
            lock_prompt={},
            paused_since=0,
            continued=0,
            server_prompted=False,
        )
        return True
    if stage == "writing":
        if run.held(plan) or not idle(run.sessions[key], active):
            run.set_user_test_stage(plan, "writing", since=time.time())
            return True
        if run.user_test_in_flight(plan):
            return True
        entries = run.project_lock_entries()
        others = [lock_entry for lock_entry in entries if lock_entry.get("holder") != run.sessions[key]]
        if others:
            holder_plans = {
                run.sessions[f"plan {other_plan}"]: other_plan
                for other_plan in run.project["plans"]
                if other_plan != plan and f"plan {other_plan}" in run.sessions
            }
            if all(lock_entry.get("holder") in holder_plans and not lock_entry.get("userTest") for lock_entry in others):
                waiting = {
                    holder
                    for holder in holder_plans
                    if (run.user_test_stage(holder_plans[holder]) or {}).get("stage") == "writing"
                }
                lock_prompt = dict(entry.get("lock_prompt") or {})
                for lock_entry in others:
                    holder = lock_entry.get("holder")
                    if holder in waiting:
                        continue
                    if lock_prompt.get(holder) in ("seen-busy", "prompted-idle") and idle(holder, active):
                        close_user_test(
                            run,
                            plan,
                            key,
                            user_test_failure_message(
                                f"plan {holder_plans[holder]} session {holder} still holds lock {lock_entry['resource']} after the release prompt"
                            ),
                        )
                        return True
                changed = False
                for holder in dict.fromkeys(lock_entry.get("holder") for lock_entry in others):
                    if holder in waiting:
                        continue
                    state = lock_prompt.get(holder)
                    if state is None:
                        if idle(holder, active):
                            prompt(
                                holder,
                                "Release the project locks your session holds. The server process keeps running after release; your user test starts after earlier user tests finish and takes its own locks then.",
                            )
                            lock_prompt[holder] = "prompted"
                            changed = True
                    elif not idle(holder, active):
                        if state != "seen-busy":
                            lock_prompt[holder] = "seen-busy"
                            changed = True
                    elif state == "prompted":
                        lock_prompt[holder] = "prompted-idle"
                        changed = True
                if changed:
                    run.set_user_test_stage(plan, "writing", lock_prompt=lock_prompt)
            return True
        force = bool(entries)
        since = entry.get("since")
        if since is None:
            run.set_user_test_stage(plan, "writing", since=time.time())
            return True
        # The orchestrator starts the writer itself. Wait for the writer's session to end and for the
        # orchestrator to finish the turn after it, so the first suite files never start the test.
        writer = run.user_test_writer(plan)
        if writer is None:
            if time.time() - since >= USER_TEST_START_WAIT:
                close_user_test(
                    run, plan, key, user_test_failure_message("the user test suite writer did not finish")
                )
            return True
        if not idle(writer["id"], active) or not idle(run.sessions[key], active):
            return True
        base_url = user_test_base_url(run.root)
        if base_url is not None and not server_answers(base_url):
            if not entry.get("server_prompted"):
                prompt(
                    run.sessions[key],
                    f"The user test needs the page served at `{base_url}`. Start it from this half "
                    f"and leave it running until the test ends. {SERVER_START_RULE} "
                    "I will run /user-test when it answers.",
                )
                run.set_user_test_stage(plan, "writing", server_prompted=True)
            else:
                close_user_test(
                    run,
                    plan,
                    key,
                    user_test_failure_message(f"the user test server does not answer at {base_url}"),
                )
            return True
        message = last_assistant(run.sessions[key])
        if message is not None:
            run.replies(run.sessions[key])["last"] = message["id"]
            run.save()
        report = user_test_report(run.root, plan)
        prompt(
            run.sessions[key],
            f"I started the user test. Wait for the merged report at {report} and do not run /user-test yourself.",
        )
        try:
            start_command(run.sessions[key], "user-test", "force" if force else "")
        except SystemExit as error:
            close_user_test(
                run,
                plan,
                key,
                user_test_failure_message(f"the user test did not start: {error}"),
            )
            return True
        run.set_user_test_stage(
            plan, "merge", since=time.time(), seen=False, lock_prompt={}, paused_since=0, continued=0
        )
        return True

    if stage != "merge":
        run.stall(key, "", f"unknown user test stage {stage!r}")
        return True
    state_file = run.root / ".opencode" / "coordinator" / "user-test" / f"{plan}.json"
    report = user_test_report(run.root, plan)
    if state_file.exists():
        if run.user_test_paused(plan):
            paused_since = entry.get("paused_since") or 0
            continued = entry.get("continued") or 0
            now = time.time()
            if not paused_since:
                run.set_user_test_stage(plan, "merge", seen=True, paused_since=now, continued=0)
            elif now - paused_since >= USER_TEST_PAUSE_STALL:
                close_user_test(
                    run,
                    plan,
                    key,
                    user_test_failure_message(
                        f"the user test stayed paused for {USER_TEST_PAUSE_STALL // 60} minutes"
                    ),
                )
                return True
            elif now - paused_since >= (continued + 1) * PROVIDER_RETRY_WAIT:
                try:
                    start_command(run.sessions[key], "user-test", "continue")
                except SystemExit as error:
                    # The service refused the command.
                    # The plugin records its own refusal and the run stays paused.
                    print(f"{key}: /user-test continue was refused: {error}")
                run.set_user_test_stage(plan, "merge", continued=continued + 1)
            return True
        run.set_user_test_stage(plan, "merge", seen=True, paused_since=0, continued=0)
        return True
    since = entry.get("since") or 0
    if not report.exists():
        if entry.get("seen"):
            close_user_test(
                run, plan, key, user_test_failure_message("the user test ended without its report")
            )
            return True
        failure = run.user_test_failure(plan, since)
        if failure:
            close_user_test(
                run, plan, key, user_test_failure_message(f"the user test did not start: {failure}")
            )
            return True
        if time.time() - since >= USER_TEST_START_WAIT:
            close_user_test(run, plan, key, user_test_failure_message("the user test did not start"))
        return True
    if report.stat().st_mtime < since:
        return True
    problems = report_problems(report)
    base_url = user_test_base_url(run.root)
    if base_url is not None and problems:
        stories = run.root / "AGENT-INSTRUCTIONS" / "PLANS" / plan / "user-stories"
        story_reports = sorted(stories.glob("*/*/report-*.md"))
        markers = ("ERR_CONNECTION_REFUSED", "does not answer", "connection refused")
        if story_reports and all(
            base_url in text and any(marker in text for marker in markers)
            for text in (story.read_text(encoding="utf-8") for story in story_reports)
        ):
            close_user_test(
                run,
                plan,
                key,
                user_test_failure_message(
                    f"the user test report is an environment failure: every story could not reach {base_url}"
                ),
            )
            return True
    if problems:
        close_user_test(
            run,
            plan,
            key,
            f"The user test finished. Report: {report}. Problems: {', '.join(problems)}. "
            "Treat every problem as real and non-interactive and add one remediation phase for them; "
            "never start a shadow session; the user test is closed and is not retried; the UT row is marked done; continue.",
        )
    else:
        close_user_test(
            run,
            plan,
            key,
            f"The user test finished. Report: {report}. It lists no problem; the user test is closed and is not retried; "
            "the UT row is marked done; continue with the next step.",
        )
    return True


def drive_serial(run):
    """Run the plans one at a time, each followed by its own release, then the hotfix."""
    plans = run.project["plans"]
    started = set()
    if run.halted():
        return "stalled"
    if completed(run, active_sessions()):
        return "done"
    start_plans(run, [plans[0]], False)
    while not run.halted():
        active = active_sessions()
        for plan in plans:
            if plan not in started and release_started_or_finished(run, plan, active):
                started.add(plan)
        for plan in plans:
            key = f"plan {plan}"
            if plan in started or key not in run.sessions:
                continue
            if drive_user_test(run, plan, key, active):
                continue
            if (
                run.release_due(plan)
                and idle(run.sessions[key], active)
                and not run.held(plan)
                and not pending_forms(run.sessions[key])
            ):
                if run.halted():
                    break
                brief = SERIAL_RELEASE.format(
                    plan=plan, integration=run.project["integration"], gate=run.project["release_gate"]
                )
                start_release(run, plan, brief)
                started.add(plan)
                continue
            message = new_output(run, key, active)
            if message is None:
                continue
            if not answer(run, key, APPROVE, message):
                break
        if run.halted():
            continue
        # A release this pass started is running but missing from the listing taken before it.
        active = active_sessions()
        answer_releases(run, plans, active)
        if run.halted():
            continue
        if release_finished(run, plans[-1], active):
            if run.halted():
                return "stalled"
            return drive_hotfix(run)
        for index, plan in enumerate(plans[:-1]):
            if release_finished(run, plan, active):
                next_plan = plans[index + 1]
                if f"plan {next_plan}" not in run.sessions:
                    start_plans(run, [next_plan], False)
        run.wait()
    return "stalled"


def drive_parallel(run):
    """Run the plans together under the coordinator, then the ordered releases and the hotfix."""
    plans = run.project["plans"]
    order = list(reversed(plans))
    started = set()
    if run.halted():
        return "stalled"
    if completed(run, active_sessions()):
        return "done"
    start_plans(run, plans, True)
    while not run.halted():
        active = active_sessions()
        handled = {
            plan
            for plan in plans
            if f"plan {plan}" in run.sessions and drive_user_test(run, plan, f"plan {plan}", active)
        }
        for plan in order:
            if plan not in started and release_started_or_finished(run, plan, active):
                started.add(plan)
        next_plan = next((plan for plan in order if plan not in started), None)
        if next_plan and next_plan not in handled:
            earlier = order[:order.index(next_plan)]
            ready = all(release_finished(run, plan, active) for plan in earlier)
            key = f"plan {next_plan}"
            if (
                ready
                and key in run.sessions
                and run.release_due(next_plan)
                and idle(run.sessions[key], active)
                and not run.held(next_plan)
                and not pending_forms(run.sessions[key])
            ):
                if run.halted():
                    break
                start_release(run, next_plan, parallel_release_brief(run.project, next_plan))
                started.add(next_plan)
        if run.halted():
            continue
        for plan in plans:
            key = f"plan {plan}"
            if key not in run.sessions or plan in started or plan in handled:
                continue
            if run.release_due(plan):
                if not run.held(plan) and pending_forms(run.sessions[key]):
                    new_output(run, key, active)
                continue
            message = new_output(run, key, active)
            if message and not answer(run, key, APPROVE, message):
                break
        if run.halted():
            continue
        # A release this pass started is running but missing from the listing taken before it.
        active = active_sessions()
        answer_releases(run, order, active)
        if run.halted():
            continue
        if all(release_finished(run, plan, active) for plan in order):
            if run.halted():
                return "stalled"
            return drive_hotfix(run)
        run.wait()
    return "stalled"


def drive_baseline(root, project):
    """Drive the plain baseline session and return its result and clock."""
    run = Run(root, project)
    if run.discarded():
        return {"result": "discarded", "started": run.meta["created"].get(run.sessions.get("baseline")), "ended": None, "stall": None}
    if "baseline" not in run.sessions:
        session = start_session(run.root, "Baseline", project)
        run.remember("baseline", session)
        prompt(session["id"], (project["baseline_dir"] / "prompt.txt").read_text(encoding="utf-8").strip())
    started = run.meta["created"].get(run.sessions["baseline"])
    if run.discarded():
        return {"result": "discarded", "started": started, "ended": None, "stall": None}
    if run.halted():
        stall = run.meta["stalled"]
        return {"result": "stalled", "started": started, "ended": stall.get("at"), "stall": stall}
    while not run.halted():
        active = active_sessions()
        if completed(run, active, baseline=True):
            return {"result": "done", "started": started, "ended": None, "stall": None}
        message = new_output(run, "baseline", active)
        if message:
            if not answer(run, "baseline", CONTINUE, message):
                break
        run.wait()
    if run.discarded():
        return {"result": "discarded", "started": started, "ended": None, "stall": None}
    stall = run.meta.get("stalled")
    return {"result": "stalled", "started": started, "ended": (stall or {}).get("at"), "stall": stall}


def interrupt_running(pair):
    """Interrupt every running session in both halves through the service."""
    active = active_sessions()
    for run in pair.halves:
        sessions = set(run.sessions.values())
        for directory in run_directories(run.root, run.project):
            sessions |= {session["id"] for session in sessions_in(directory)}
        for session in sorted(sessions):
            if busy(session, active):
                interrupt(session)
                print(f"interrupted {session} in the {run.root.name} half")


def half_end(run):
    """The completion time of the half's finished hotfix message, in milliseconds."""
    message = last_assistant(run.sessions["hotfix"])
    if message is None:
        raise SystemExit(f"{run.root} has no hotfix message to end the run")
    end = message["time"].get("completed") or message["time"].get("created")
    if end is None:
        raise SystemExit(f"the hotfix message in {run.root} has no completion time")
    return end


def pair_complete(root, project):
    """Return a done result when both hotfixes have completed, so a finished pair needs no drive."""
    pair = Pair(root, project)
    active = active_sessions()
    if not all(completed(run, active) for run in pair.halves):
        return None
    ends = {run.root.name: half_end(run) for run in pair.halves}
    return {
        "started": pair.start_time(),
        "ended": max(ends.values()),
        "ends": ends,
        "stall": None,
        "halves": {run.root.name: "done" for run in pair.halves},
    }


def drive_pair(root, project):
    """Drive both halves of a pair and return the run's clock, its stall and each half's result."""
    pair = Pair(root, project)
    drivers = {pair.halves[0]: drive_serial, pair.halves[1]: drive_parallel}
    barrier = threading.Barrier(2)
    results = {}

    def drive(run):
        barrier.wait()
        results[run.root.name] = drivers[run](run)

    threads = [threading.Thread(target=drive, args=(run,)) for run in pair.halves]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    discarded = pair.stall is None and any(run.discarded() for run in pair.halves)
    if pair.stall:
        interrupt_running(pair)
        ends = {run.root.name: pair.end for run in pair.halves}
    elif discarded:
        pair.end = time.time() * 1000
        ends = {run.root.name: pair.end for run in pair.halves}
    else:
        if set(results.values()) != {"done"}:
            raise SystemExit(f"the pair stopped without a recorded stall: {results}")
        ends = {run.root.name: half_end(run) for run in pair.halves}
        pair.end = max(ends.values())
    for name, result in sorted(results.items()):
        print(f"{name}: {result}")
    result = {
        "started": pair.start_time(),
        "ended": pair.end,
        "ends": ends,
        "stall": pair.stall,
        "halves": {run.root.name: results.get(run.root.name, "stalled") for run in pair.halves},
    }
    if discarded:
        result["discarded"] = True
    return result
