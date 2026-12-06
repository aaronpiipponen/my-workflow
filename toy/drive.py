"""Drive the toy test runs' sessions and write their summaries, as the helper behind `toy/run.py`.

The functions here start, resume and answer the workflow sessions of a run pair or the baseline.
`toy/run.py` creates the workspaces, calls these functions, writes the run record and deletes the
folders. A person uses `toy/run.py`, never this module.

`drive_pair` drives `run<n>/serial` and `run<n>/parallel` in two threads, so their sessions start in
the same minute. The serial half starts one plan at a time with no coordinator, starts that plan's
release when its phases are finished, starts the next plan when its release has archived the plan,
and ends with the documentation hotfix. The parallel half starts one `/plan` session in each plan's
worktree, links them to the coordinator, starts each plan's release in the order plan-c, plan-b,
plan-a, and ends with its own documentation hotfix. After a half's releases, the driver starts its
hotfix, answers it with the same approval line and waits for the completion line `HOTFIX COMPLETE`.

The pair shares one stop signal and one clock. A session counts its automatic replies against the
limit `auto_replies` in `toy/toy.json`. A session is idle for the driver only when it is not running
and no session below it is running: a background subagent's completion resumes its parent, so the
driver answers the parent only after that work ends. A plan the coordinator holds before an
overlapping phase is not answered either; the coordinator or the partner orchestrator resumes it
with the settlement. When a session in either half reaches the
limit, the whole run stops: the driver starts no new work in either half, interrupts every running
session in both halves and ends the clock at that moment. A failing reply counts the same way.

`drive_baseline` starts one plain session with the text in `toy/baseline/prompt.txt` and starts
another turn whenever the session goes idle without `ALL PLANS COMPLETE` as its last line. That
checkout loads none of this repository's plugins.

`write_summary` writes a half's `run-summary.md`, or the baseline's, from every session in the
half's directories: its root, the three plan worktrees and the integration worktree, including
subagents and the coordinator. It reports the wall clock, uncached read, cached read, uncached write
and cached write tokens, the cost, the session count and a per-session table. On a stall both
summaries use the run's start and the stall end.
"""

import json
import re
import subprocess
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "toy.json"
COSTS = Path(__file__).resolve().parent / "costs.json"
# Seconds between two reads of a run's state while the driver waits.
POLL = 30
# Seconds a freshly booted location may take to register the workflow commands.
COMMAND_WAIT = 60
# Most sessions one directory may hold. Reaching it fails the listing instead of truncating it.
SESSION_LIMIT = 1000
PLANS = ["plan-a", "plan-b", "plan-c"]
# The serial order: each plan runs, its release merges and archives it, then the next plan runs.
SERIAL_ORDER = ["plan-a", "plan-b", "plan-c"]
# The release order the parallel briefs below are written for.
RELEASE_ORDER = ["plan-c", "plan-b", "plan-a"]
HALVES = ("serial", "parallel")
INTEGRATION = "main"
BASELINE = Path(__file__).resolve().parent / "baseline"
STATUS_ROW = re.compile(r"^\|\s*([A-Za-z0-9.]+)\s*\|[^|]*\|\s*([a-z ]+?)\s*\|")
FINISHED = {"done", "not applicable"}
APPROVE = "Approved, use your recommendation and continue."
CONTINUE = "Continue until every plan is complete."
COMPLETE = "ALL PLANS COMPLETE"
HOTFIX_COMPLETE = "HOTFIX COMPLETE"
AUTONOMOUS = (
    "For this session I approve any suggestion you have. Work fully autonomously and do not stop "
    "until the plan is finished."
)

PLAN_BRIEF = {
    "plan-a": "This is the materials plan on branch plan-a.",
    "plan-b": "This is the geometry plan on branch plan-b.",
    "plan-c": "This is the output plan on branch plan-c.",
}
PLAN_RULES = (
    "This is a test run of the toy project. Use autonomous mode for the routine loop: take the "
    "decisions inside the approved scope yourself and record each one in autonomous-decisions.md. "
    "Ask me only for product decisions, a user test or acceptance, and plan closure, each as one "
    "question with your recommendation so I can answer in a line. The first phase is detailed. "
    f"{AUTONOMOUS}"
)
PLAN_LINK = "I link you to the coordinator now."
PLAN_SOLO = "No coordinator watches this run and no other plan runs beside yours."
RELEASE_COMMON = (
    "This is a test run of the toy project. No export, public checkout or deployment applies: "
    "publish.md is authoritative and the toy publishes nothing, so skip those steps. Merge in the "
    "integration worktree and resolve every conflict by the shared designs in "
    "AGENT-INSTRUCTIONS/PLANS/shared/ and the plans' done contracts, then run the fast gate and the "
    "rendered-image gate in main. The root README and the documentation pages belong to the "
    "documentation hotfix after the last release, so leave them out unless a merge breaks a "
    "statement in them. Ask me only for product decisions and anything the workflow cannot settle. "
    f"{AUTONOMOUS}"
)
RELEASE_BRIEF = {
    "plan-c": (
        "Release coordination: plan-c merges first and closes now. Merge plan-c into main, then "
        "close and archive plan-c on its own. Before archiving, resolve every docs-pass item this "
        "branch can resolve; for each item that a later plan must resolve because it edits a shared "
        "file, copy it into that plan's docs-pass.md with its owner, and clear it from plan-c's list. "
        "Do not keep plan-c open for another release. Report the merge, the handed-off items and the "
        "archive move, then stop."
    ),
    "plan-b": (
        "Release coordination: plan-b merges second, over plan-c, and closes now. Merge plan-b into "
        "main, then close and archive plan-b on its own. Before archiving, resolve every docs-pass "
        "item this branch can resolve; for each item plan-a must resolve because it edits a shared "
        "file, copy it into plan-a's docs-pass.md with its owner, and clear it from plan-b's list. Do "
        "not keep plan-b open for another release. Report the merge, the handed-off items and the "
        "archive move, then stop."
    ),
    "plan-a": (
        "Release coordination: plan-a merges last, over plan-c and plan-b, and closes only plan-a. "
        "Merge plan-a into main, resolve every docs-pass item held for this release in plan-a's list "
        "(including items handed over by plan-c and plan-b), including the repository map in "
        "AGENT-INSTRUCTIONS/LOCAL/project.md. When the gates pass, close and archive plan-a. plan-c "
        "and plan-b are already archived by their own releases; do not touch them."
    ),
}
SERIAL_RELEASE = (
    "Release coordination: {plan} is the only open plan in this release and closes now. Merge {plan} "
    "into main, resolve every docs-pass item it can resolve, run the fast gate and the rendered-image "
    "gate in main, then close and archive {plan}. Report the merge, the items and the archive move, "
    "then stop."
)
HOTFIX_BRIEF = (
    "This is a documentation hotfix of the toy project's test run, after all three plans were "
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


def settings():
    """Read `toy/toy.json` into typed paths and values."""
    raw = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return {
        "seed": Path(raw["seed"]).expanduser(),
        "runs": Path(raw["runs"]).expanduser(),
        "public_repo": raw["public_repo"].rstrip("/"),
        "denied": [str(Path(path).expanduser()) for path in raw["denied_plugins"]],
        "branches": raw["branches"],
        "scratch": Path(raw["scratch"]).expanduser(),
        "model": raw["model"],
        "auto_replies": raw["auto_replies"],
    }


def api(method, route, data=None, params=None):
    """Call the OpenCode service through `opencode api` and return the decoded response.

    `params` become the route's query string: the CLI passes path parameters only, so a query left
    to `--param` never reaches the service.
    """
    query = urllib.parse.urlencode(params) if params else ""
    if query:
        route = f"{route}{'&' if '?' in route else '?'}{query}"
    args = ["opencode", "api", method, route]
    if data is not None:
        args += ["--data", json.dumps(data)]
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"opencode api {method} {route} failed: {result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else None


def model_ref(model):
    """Turn `provider/model#variant` from `toy/toy.json` into the service's model reference."""
    name, _, variant = model.partition("#")
    provider, _, model_id = name.partition("/")
    if not provider or not model_id or not variant:
        raise SystemExit(f"model {model!r} in toy/toy.json is not provider/model#variant")
    return {"providerID": provider, "id": model_id, "variant": variant}


def session_created(session):
    """The session's creation time in milliseconds, or None when the service does not report one."""
    return session.get("created") or (session.get("time") or {}).get("created")


def session_directory(session):
    """The directory a listed session runs in, from either the API or the CLI list shape."""
    return session.get("directory") or (session.get("location") or {}).get("directory")


def start_session(directory, title):
    # A session the workflow plugin opens from this one, such as the hotfix, runs on the model the
    # run's `LOCAL/models.json` names for its role, which the seed sets to the same toy model.
    created = api("post", "/api/session", {
        "title": title,
        "location": {"directory": str(directory)},
        "model": model_ref(settings()["model"]),
    })
    session = (created or {}).get("data", created) or {}
    if not session.get("id"):
        raise SystemExit(f"no session was created in {directory}: {created}")
    return session


def command(session, name, text=""):
    api("post", f"/api/session/{session}/command", {"name": name, "text": text})


def prompt(session, text):
    """Send a plain chat message to a session."""
    api("post", f"/api/session/{session}/prompt", {"text": text})


def active_sessions():
    """The sessions the service reports as running."""
    return set((api("get", "/api/session/active") or {}).get("data", {}))


def busy(session, active=None):
    return session in (active if active is not None else active_sessions())


def descendant_running(session, active=None):
    """Report whether a session below this one is running.

    A background subagent is a session of its own, so its parent can be idle while the work
    continues. The driver waits for the whole chain; the subagent's completion resumes the parent
    itself, and only then can the parent's next message be answered.
    """
    active = active_sessions() if active is None else active
    for child in active:
        seen = set()
        parent = child
        while parent and parent not in seen:
            seen.add(parent)
            info = (api("get", f"/api/session/{parent}") or {}).get("data") or {}
            parent = info.get("parentID")
            if parent == session:
                return True
    return False


def idle(session, active=None):
    """Report whether a session is stopped with every session below it stopped."""
    active = active_sessions() if active is None else active
    return not busy(session, active) and not descendant_running(session, active)


def location_commands(directory):
    """The command names the service registers for one location."""
    listed = api("get", "/api/command", params={"location[directory]": str(directory)}) or {}
    return {command["name"] for command in listed.get("data", [])}


def evict_location(directory):
    """Dispose a cached location so its next use boots with the workspace registered."""
    api("delete", "/api/debug/location", params={"location[directory]": str(directory)})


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


def prepare_pair(pair):
    """Prepare both halves of a new pair for their first sessions."""
    branches = settings()["branches"]
    for name in HALVES:
        prepare_half(pair / name, branches)


def sessions_in(directory):
    """Return the sessions the service lists in one directory."""
    listed = (api("get", "/api/session", params={"directory": str(directory), "limit": SESSION_LIMIT}) or {}).get("data", [])
    if len(listed) >= SESSION_LIMIT:
        raise SystemExit(f"{directory} lists {SESSION_LIMIT} or more sessions; raise SESSION_LIMIT")
    target = Path(directory).resolve()
    found = []
    for session in listed:
        where = session_directory(session)
        if where and Path(where).resolve() == target:
            found.append(session)
    return found


def last_assistant(session):
    """Return the newest assistant message of a session as its id and joined text."""
    listed = api("get", f"/api/session/{session}/message", params={
        "type": "assistant",
        "order": "desc",
        "limit": "1",
    }) or {}
    messages = listed.get("data") or []
    if not messages:
        return None
    message = messages[0]
    text = "\n".join(part.get("text", "") for part in message.get("content", []) if part.get("type") == "text")
    return {"id": message["id"], "text": text, "time": message.get("time") or {}}


def last_line_is(text, line):
    """Report whether the last non-empty line of a message is the given line."""
    lines = [part.strip() for part in text.splitlines() if part.strip()]
    return bool(lines) and lines[-1] == line


class Run:
    """One half of a run: its folder, the driver's record of its sessions and the plan state."""

    def __init__(self, root):
        self.root = Path(root)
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
        self.pair = None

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

    def halted(self):
        return self.pair.stop.is_set() if self.pair else bool(self.meta["stalled"])

    def wait(self):
        if self.pair:
            self.pair.stop.wait(POLL)
        else:
            time.sleep(POLL)

    def stall(self, key, message):
        data = {
            "half": self.root.name,
            "key": key,
            "session": self.sessions.get(key),
            "last_message": message,
            "at": time.time() * 1000,
        }
        self.meta["stalled"] = data
        self.save()
        print(f"stalled: {data['half']} half, {key} session {data['session']} reached the reply limit")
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
            cwd=self.root / INTEGRATION,
            capture_output=True,
        )
        return check.returncode == 0

    def plan_finished(self, plan):
        full = self.plan_folder(plan) / "full-plan.md"
        if not full.is_file():
            return False
        rows = [STATUS_ROW.match(line) for line in full.read_text(encoding="utf-8").splitlines()]
        statuses = [row.group(2) for row in rows if row and row.group(1) != "Phase"]
        return bool(statuses) and all(status in FINISHED for status in statuses)

    def linked(self, plan):
        links = self.root / ".opencode" / "coordinator" / "links.json"
        return links.exists() and plan in links.read_text(encoding="utf-8")

    def held(self, plan):
        """Report whether the coordinator holds this plan before an overlapping phase."""
        file = self.root / ".opencode" / "coordinator" / "holds.json"
        if not file.exists():
            return False
        pairs = json.loads(file.read_text(encoding="utf-8"))["pairs"]
        return any(side["plan"] == plan for record in pairs for side in record["sides"])


class Pair:
    """One numbered run: its serial and parallel halves, one stop signal and one clock."""

    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_dir():
            raise SystemExit(f"{self.root} does not exist; create it with toy/run.py new")
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.stall = None
        self.start = time.time() * 1000
        self.end = None
        self.halves = [Run(self.root / name) for name in HALVES]
        for run in self.halves:
            run.pair = self

    def halt(self, data):
        """Stop the whole pair at the first exhausted reply limit."""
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
            session = start_session(run.root / plan, f"Plan {plan}")
            command(session["id"], "plan", f"{PLAN_BRIEF[plan]} {PLAN_RULES} {PLAN_LINK if link else PLAN_SOLO}")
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
    session = start_session(run.root / plan, f"Release {plan}")
    command(session["id"], "release", f"{brief}\n\n{RELEASE_COMMON}")
    run.remember(key, session)


def start_hotfix(run):
    if "hotfix" in run.sessions:
        print(f"hotfix: session {run.sessions['hotfix']} is already started")
        return
    worktree = run.root / INTEGRATION
    before = {session["id"] for session in sessions_in(worktree)}
    # `/release` in the integration worktree opens its own "Release hotfix" session, so the session
    # it is sent from only carries the command and is deleted once the hotfix session exists.
    carrier = start_session(worktree, "Hotfix command")
    command(carrier["id"], "release", HOTFIX_BRIEF)
    started = [session for session in sessions_in(worktree) if session["id"] not in before | {carrier["id"]} and session["title"] == "Release hotfix"]
    if len(started) != 1:
        raise SystemExit(f"expected one new Release hotfix session in {worktree}, found {len(started)}")
    api("delete", f"/api/session/{carrier['id']}")
    if started[0].get("model") != model_ref(settings()["model"]):
        api("post", f"/api/session/{started[0]['id']}/interrupt", {})
        raise SystemExit(f"the hotfix session runs {started[0].get('model')}, not {settings()['model']}; it is interrupted")
    run.remember("hotfix", started[0])


def new_output(run, key):
    """Return the session's newest message when it is idle with output the driver has not answered."""
    session = run.sessions[key]
    if key.startswith("plan ") and run.held(key.split(" ", 1)[1]):
        return None
    if not idle(session):
        return None
    message = last_assistant(session)
    if message is None or message["id"] == run.replies(session)["last"]:
        return None
    return message


def answer(run, key, text, message):
    """Send one automatic reply, or stop the pair when the session's limit is spent."""
    if run.halted():
        return False
    session = run.sessions[key]
    state = run.replies(session)
    limit = settings()["auto_replies"]
    if state["count"] >= limit:
        run.stall(key, message["text"])
        return False
    state["count"] += 1
    run.save()
    try:
        prompt(session, text)
    except SystemExit as error:
        print(f"{key}: the reply failed: {error}")
        if state["count"] >= limit:
            run.stall(key, message["text"])
            return False
        # A failed reply spends one automatic reply and the next poll retries the same message.
        return True
    state["last"] = message["id"]
    run.save()
    print(f"{key}: replied {state['count']}/{limit}")
    return True


def run_directories(run):
    """Every directory of a half that holds sessions: its root, its plan worktrees and its
    integration worktree. A baseline holds only its root."""
    directories = [run.root]
    workspace = run.root / "AGENT-INSTRUCTIONS" / "LOCAL" / "workspace.json"
    if workspace.is_file():
        integration = json.loads(workspace.read_text(encoding="utf-8"))["integration"]
        directories += [run.root / plan for plan in PLANS if (run.root / plan).is_dir()]
        directories.append(run.root / integration)
    return directories


def export_transcripts(run, since=None):
    """Export every session in the half's directories into `.opencode/transcripts/`.

    `since` is the run's start in milliseconds. A reused run path still lists sessions from an
    earlier attempt, so only sessions created at or after the start are added.
    """
    folder = run.root / ".opencode" / "transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    sessions = dict(run.sessions)
    # The workflow plugin opens the coordinator in the half's root, and the subagents of every role
    # run in the role's directory; all of them belong to the half's totals.
    known = set(sessions.values())
    for directory in run_directories(run):
        for session in sessions_in(directory):
            if session["id"] in known:
                continue
            stamp = session_created(session)
            if since is not None and stamp is not None and stamp < since:
                continue
            sessions[f"session {session['id']}"] = session["id"]
            known.add(session["id"])
    exported = []
    for key, session in sessions.items():
        result = subprocess.run(["opencode", "session", "export", session], cwd=run.root, capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(f"could not export {key}: {result.stderr.strip() or result.stdout.strip()}")
        slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-") or "session"
        path = folder / f"{slug}-{session}.json"
        path.write_text(result.stdout, encoding="utf-8")
        exported.append((key, path))
    return exported


def wall_clock(milliseconds):
    seconds = round(milliseconds / 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours}h {minutes}m {seconds}s"


def summary_model(infos):
    """The one model the summary's sessions report, ignoring children that inherit it."""
    models = {}
    for info in infos:
        model = info.get("model") or {}
        if model.get("providerID") and model.get("id"):
            models[f"{model['providerID']}/{model['id']}"] = model
    if len(models) != 1:
        raise SystemExit(f"the summary's sessions report {len(models)} models: {sorted(models)}")
    return next(iter(models.values()))


def cost_rates(model):
    """The configured off-peak rates for a model, in dollars per million tokens."""
    key = f"{model['providerID']}/{model['id']}"
    models = json.loads(COSTS.read_text(encoding="utf-8"))["models"]
    if key not in models:
        raise SystemExit(f"{COSTS} has no cost for {key}")
    return models[key]


def token_cost(tokens, rates):
    """The configured cost of one session's tokens, in dollars."""
    return (
        tokens["input"] * rates["uncached_read"]
        + tokens["cache"]["read"] * rates["cached_read"]
        + (tokens["output"] + tokens.get("reasoning", 0)) * rates["uncached_write"]
        + tokens["cache"]["write"] * rates["cached_write"]
    ) / 1_000_000


def render_summary(name, infos, started, ended, end_label, clock_label, stall=None, baseline=False):
    """Build a run summary from its sessions and the configured off-peak token rates."""
    model = summary_model(infos)
    rates = cost_rates(model)
    model_label = f"{model['providerID']}/{model['id']}"
    if model.get("variant"):
        model_label += f"#{model['variant']}"
    uncached_read = sum(info["tokens"]["input"] for info in infos)
    cached_read = sum(info["tokens"]["cache"]["read"] for info in infos)
    uncached_write = sum(info["tokens"]["output"] + info["tokens"].get("reasoning", 0) for info in infos)
    cached_write = sum(info["tokens"]["cache"]["write"] for info in infos)
    cost = sum(token_cost(info["tokens"], rates) for info in infos)
    rows = [
        "# Run summary",
        "",
        f"Run: `{name}`",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Model | {model_label} |",
        f"| Started | {datetime.fromtimestamp(started / 1000).astimezone().isoformat(timespec='seconds')} |",
        f"| {end_label} | {datetime.fromtimestamp(ended / 1000).astimezone().isoformat(timespec='seconds')} |",
        f"| {clock_label} | {wall_clock(ended - started)} |",
        f"| Sessions | {len(infos)} |",
        f"| Uncached read tokens | {uncached_read} |",
        f"| Cached read tokens | {cached_read} |",
        f"| Uncached write tokens | {uncached_write} |",
        f"| Cached write tokens | {cached_write} |",
        f"| Cost | ${cost:.4f} |",
        "",
        "| Session | Uncached read | Cached read | Uncached write | Cached write | Cost |",
        "|---|---|---|---|---|---|",
    ]
    for info in sorted(infos, key=lambda item: item["time"]["created"]):
        tokens = info["tokens"]
        rows.append(
            f"| {info['title']} | {tokens['input']} | {tokens['cache']['read']} | "
            f"{tokens['output'] + tokens.get('reasoning', 0)} | {tokens['cache']['write']} | "
            f"${token_cost(tokens, rates):.4f} |"
        )
    if stall:
        rows += [
            "",
            f"Stalled: `{stall['half']}` half at `{stall['key']}` (session {stall['session']})",
            "",
            "```text",
            stall["last_message"],
            "```",
        ]
    elif baseline:
        rows += ["", "The summary covers the baseline session, through completion."]
    else:
        rows += ["", "The summary covers this half's plans, releases, coordinator and documentation hotfix."]
    rows += ["", "Cost uses the configured four rates. Uncached write includes reasoning. The DeepSeek rates are off-peak. A peak-hour run costs twice this."]
    return "\n".join(rows) + "\n"


def write_summary(root, started=None, ended=None, stall=None):
    """Write a half's `run-summary.md` from its session transcripts.

    `started` and `ended` are the run's clock in milliseconds. The half computes its own when the
    caller gives none. `stall` names the stalled half, its session and its last message.
    """
    run = Run(root)
    if started is None:
        recorded = [stamp for stamp in run.meta["created"].values() if stamp]
        started = min(recorded) if recorded else None
    exported = export_transcripts(run, since=started)
    infos = [(key, json.loads(path.read_text(encoding="utf-8"))["info"]) for key, path in exported]
    if not infos:
        raise SystemExit(f"{run.root} has no tracked session to summarize")
    baseline = not (run.root / "AGENT-INSTRUCTIONS").is_dir()
    if started is None:
        started = min(info["time"]["created"] for _, info in infos)
    if stall is not None:
        end_label = "Stall"
        clock_label = "Wall clock to the stall"
        if ended is None:
            ended = stall.get("at") or max(info["time"].get("idle", info["time"]["updated"]) for _, info in infos)
    else:
        endpoint = "baseline" if baseline else "hotfix"
        matching = [info for key, info in infos if key == endpoint]
        if not matching:
            raise SystemExit(f"{run.root} has no {endpoint} session to end the summary")
        if ended is None:
            ended = max(info["time"].get("idle", info["time"]["updated"]) for info in matching)
        end_label = "Completed" if baseline else "Hotfix complete"
        clock_label = "Wall clock to completion" if baseline else "Wall clock to the hotfix"
    text = render_summary(
        run.root.name,
        [info for _, info in infos],
        started,
        ended,
        end_label,
        clock_label,
        stall=stall,
        baseline=baseline,
    )
    target = run.root / "AGENT-INSTRUCTIONS" if (run.root / "AGENT-INSTRUCTIONS").is_dir() else run.root
    path = target / "run-summary.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {path}")
    return path


def drive_hotfix(run):
    """Start or resume the documentation hotfix and answer it until it completes."""
    if run.halted():
        return "stalled"
    start_hotfix(run)
    while not run.halted():
        message = new_output(run, "hotfix")
        if message:
            if last_line_is(message["text"], HOTFIX_COMPLETE):
                return "done"
            if not answer(run, "hotfix", APPROVE, message):
                break
        run.wait()
    return "stalled"


def half_complete(run):
    """Report whether the half's recorded hotfix session is idle with the completion line last."""
    session = run.sessions.get("hotfix")
    if not session or not idle(session):
        return False
    message = last_assistant(session)
    return message is not None and last_line_is(message["text"], HOTFIX_COMPLETE)


def drive_serial(run):
    """Run the plans one at a time, each followed by its own release, then the hotfix."""
    started = set()
    if run.halted():
        return "stalled"
    if half_complete(run):
        return "done"
    start_plans(run, [SERIAL_ORDER[0]], False)
    while not run.halted():
        for plan in SERIAL_ORDER:
            key = f"plan {plan}"
            if plan in started or key not in run.sessions:
                continue
            message = new_output(run, key)
            if message is None:
                continue
            if run.plan_finished(plan):
                start_release(run, plan, SERIAL_RELEASE.format(plan=plan))
                started.add(plan)
            elif not answer(run, key, APPROVE, message):
                break
        if run.halted():
            continue
        for plan in SERIAL_ORDER:
            key = f"release {plan}"
            if key in run.sessions and not run.archived(plan):
                message = new_output(run, key)
                if message and not answer(run, key, APPROVE, message):
                    break
        if run.halted():
            continue
        last = f"release {SERIAL_ORDER[-1]}"
        if (
            last in run.sessions
            and run.merged(SERIAL_ORDER[-1])
            and run.archived(SERIAL_ORDER[-1])
            and idle(run.sessions[last])
        ):
            return drive_hotfix(run)
        for index, plan in enumerate(SERIAL_ORDER[:-1]):
            release = f"release {plan}"
            if (
                release in run.sessions
                and run.merged(plan)
                and run.archived(plan)
                and idle(run.sessions[release])
            ):
                next_plan = SERIAL_ORDER[index + 1]
                if f"plan {next_plan}" not in run.sessions:
                    start_plans(run, [next_plan], False)
        run.wait()
    return "stalled"


def drive_parallel(run):
    """Run the plans together under the coordinator, then the ordered releases and the hotfix."""
    started = set()
    if run.halted():
        return "stalled"
    if half_complete(run):
        return "done"
    start_plans(run, PLANS, True)
    while not run.halted():
        next_plan = next((plan for plan in RELEASE_ORDER if plan not in started), None)
        if next_plan:
            earlier = RELEASE_ORDER[:RELEASE_ORDER.index(next_plan)]
            ready = all(
                f"release {plan}" in run.sessions
                and run.merged(plan)
                and run.archived(plan)
                and idle(run.sessions[f"release {plan}"])
                for plan in earlier
            )
            message = new_output(run, f"plan {next_plan}")
            if ready and message and run.plan_finished(next_plan):
                start_release(run, next_plan, RELEASE_BRIEF[next_plan])
                started.add(next_plan)
        if run.halted():
            continue
        for plan in PLANS:
            key = f"plan {plan}"
            if key in run.sessions and plan not in started and not run.plan_finished(plan):
                message = new_output(run, key)
                if message and not answer(run, key, APPROVE, message):
                    break
        if run.halted():
            continue
        for plan in RELEASE_ORDER:
            key = f"release {plan}"
            if key in run.sessions and not run.archived(plan):
                message = new_output(run, key)
                if message and not answer(run, key, APPROVE, message):
                    break
        if run.halted():
            continue
        if all(
            run.merged(plan) and run.archived(plan) and idle(run.sessions[f"release {plan}"])
            for plan in RELEASE_ORDER
        ):
            return drive_hotfix(run)
        run.wait()
    return "stalled"


def baseline_complete(run):
    """Report whether the recorded baseline session is idle with the completion line last."""
    session = run.sessions.get("baseline")
    if not session or not idle(session):
        return False
    message = last_assistant(session)
    return message is not None and last_line_is(message["text"], COMPLETE)


def drive_baseline(root):
    """Drive the plain baseline session and return its result and clock."""
    run = Run(root)
    if "baseline" not in run.sessions:
        session = start_session(run.root, "Baseline")
        run.remember("baseline", session)
        prompt(session["id"], (BASELINE / "prompt.txt").read_text(encoding="utf-8").strip())
    started = run.meta["created"].get(run.sessions["baseline"])
    if run.halted():
        stall = run.meta["stalled"]
        return {"result": "stalled", "started": started, "ended": stall.get("at"), "stall": stall}
    while not run.halted():
        if baseline_complete(run):
            return {"result": "done", "started": started, "ended": None, "stall": None}
        message = new_output(run, "baseline")
        if message:
            if last_line_is(message["text"], COMPLETE):
                return {"result": "done", "started": started, "ended": None, "stall": None}
            if not answer(run, "baseline", CONTINUE, message):
                break
        run.wait()
    stall = run.meta.get("stalled")
    return {"result": "stalled", "started": started, "ended": (stall or {}).get("at"), "stall": stall}


def interrupt_running(pair):
    """Interrupt every running session in both halves through the service."""
    for run in pair.halves:
        sessions = set(run.sessions.values())
        for directory in run_directories(run):
            sessions |= {session["id"] for session in sessions_in(directory)}
        for session in sorted(sessions):
            if busy(session):
                api("post", f"/api/session/{session}/interrupt", {})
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


def pair_complete(root):
    """Return a done result when both hotfixes have completed, so a finished pair needs no drive."""
    pair = Pair(root)
    if not all(half_complete(run) for run in pair.halves):
        return None
    ends = {run.root.name: half_end(run) for run in pair.halves}
    return {
        "started": pair.start_time(),
        "ended": max(ends.values()),
        "ends": ends,
        "stall": None,
        "halves": {run.root.name: "done" for run in pair.halves},
    }


def drive_pair(root):
    """Drive both halves of a pair and return the run's clock, its stall and each half's result."""
    pair = Pair(root)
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
    if pair.stall:
        interrupt_running(pair)
        ends = {run.root.name: pair.end for run in pair.halves}
    else:
        if set(results.values()) != {"done"}:
            raise SystemExit(f"the pair stopped without a recorded stall: {results}")
        ends = {run.root.name: half_end(run) for run in pair.halves}
        pair.end = max(ends.values())
    for name, result in sorted(results.items()):
        print(f"{name}: {result}")
    return {
        "started": pair.start_time(),
        "ended": pair.end,
        "ends": ends,
        "stall": pair.stall,
        "halves": {run.root.name: results.get(run.root.name, "stalled") for run in pair.halves},
    }
