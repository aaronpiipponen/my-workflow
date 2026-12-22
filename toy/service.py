"""Call the OpenCode service for the toy harness: sessions, commands, prompts, state and exports.

Every call goes through `opencode api` or `opencode session export`, so the harness needs only the
running service and its command-line client. A failed call stops the command with the service's
error.
"""

import json
import subprocess
import urllib.parse
from pathlib import Path

from settings import settings

# Most sessions one directory may hold. Reaching it fails the listing instead of truncating it.
SESSION_LIMIT = 1000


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
    """Turn `provider/model#variant` from `toy/projects.json` into the service's model reference."""
    name, _, variant = model.partition("#")
    provider, _, model_id = name.partition("/")
    if not provider or not model_id or not variant:
        raise SystemExit(f"model {model!r} in toy/projects.json is not provider/model#variant")
    return {"providerID": provider, "id": model_id, "variant": variant}


def session_created(session):
    """The session's creation time in milliseconds, or None when the service does not report one."""
    return session.get("created") or (session.get("time") or {}).get("created")


def session_directory(session):
    """The directory a listed session runs in, from either the API or the CLI list shape."""
    return session.get("directory") or (session.get("location") or {}).get("directory")


def start_session(directory, title, project=None):
    """Start one session in a directory on a project's model, or on the default project's model."""
    # A session the workflow plugin opens from this one, such as the hotfix, runs on the model the
    # run's `LOCAL/models.json` names for its role, which the seed sets to the same toy model.
    created = api("post", "/api/session", {
        "title": title,
        "location": {"directory": str(directory)},
        "model": model_ref((project or settings())["model"]),
    })
    session = (created or {}).get("data", created) or {}
    if not session.get("id"):
        raise SystemExit(f"no session was created in {directory}: {created}")
    return session


def command(session, name, text=""):
    api("post", f"/api/session/{session}/command", {"name": name, "text": text})


def start_command(session, name, text="", wait=30):
    """Send a command and return when the service accepts it or `wait` seconds pass.

    A command whose handler drives work for longer than `wait` keeps running in the service. The
    client stops waiting, so the caller follows the work through its own state instead of the call.
    """
    args = ["opencode", "api", "post", f"/api/session/{session}/command", "--data", json.dumps({"name": name, "text": text})]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=wait)
    except subprocess.TimeoutExpired:
        return
    if result.returncode != 0:
        raise SystemExit(f"opencode api post /api/session/{session}/command failed: {result.stderr.strip() or result.stdout.strip()}")


def prompt(session, text):
    """Send a plain chat message to a session."""
    api("post", f"/api/session/{session}/prompt", {"text": text})


def pending_forms(session):
    """Return a session's pending forms, or an empty list when the service reports none."""
    response = api("get", f"/api/session/{session}/form") or {}
    return response.get("data") or []


def reply_form(session, form_id, answer):
    """Send an answer to one pending form of a session."""
    api("post", f"/api/session/{session}/form/{form_id}/reply", {"answer": answer})


def form_answer(form):
    """Return the first-option answer of a pending form, or None when no first value exists.

    A hidden field contributes no key. A non-hidden external field, or a field type outside
    `string`, `multiselect`, `boolean`, `integer`, `number` and `external`, makes the whole
    form unanswerable.
    """
    answer = {}
    for field in form.get("fields") or []:
        field_type = field.get("type")
        if field.get("hidden"):
            continue
        if field_type == "external":
            return None
        key = field.get("key")
        if not isinstance(key, str) or not key:
            return None
        if field_type in ("string", "multiselect"):
            options = field.get("options")
            if options:
                first = options[0]
                if not isinstance(first, dict) or "value" not in first:
                    return None
                answer[key] = [first["value"]] if field_type == "multiselect" else first["value"]
            elif field_type == "multiselect":
                return None
            else:
                answer[key] = field["default"] if "default" in field else ""
        elif field_type == "boolean":
            answer[key] = field["default"] if "default" in field else True
        elif field_type in ("integer", "number"):
            if "default" in field:
                answer[key] = field["default"]
            else:
                minimum = field.get("minimum")
                answer[key] = minimum if isinstance(minimum, (int, float)) and not isinstance(minimum, bool) else 0
        else:
            return None
    return answer


def interrupt(session):
    api("post", f"/api/session/{session}/interrupt", {})


def delete(session):
    api("delete", f"/api/session/{session}")


def active_sessions():
    """The sessions the service reports as running."""
    return set((api("get", "/api/session/active") or {}).get("data") or {})


def busy(session, active=None):
    return session in (active if active is not None else active_sessions())


def descendant_running(session, active=None):
    """Report whether a session below this one is running.

    A background subagent is a session of its own, so its parent can be idle while the work
    continues. The driver waits for the whole chain; the subagent's completion resumes the parent
    itself, and only then can the parent's next message be answered. Each session's parent is read
    once per call, so several active children sharing a chain cost one read per session.
    """
    active = active_sessions() if active is None else active
    parents = {}
    for child in active:
        seen = set()
        parent = child
        while parent and parent not in seen:
            seen.add(parent)
            if parent not in parents:
                info = (api("get", f"/api/session/{parent}") or {}).get("data") or {}
                parents[parent] = info.get("parentID")
            parent = parents[parent]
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
    return {command["name"] for command in listed.get("data") or []}


def evict_location(directory):
    """Dispose a cached location so its next use boots with the workspace registered."""
    api("delete", "/api/debug/location", params={"location[directory]": str(directory)})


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
    """Return the newest assistant message of a session as its id and joined text.

    A turn the provider failed carries its `error` object, and a completed turn carries an empty one.
    """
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
    return {"id": message["id"], "text": text, "time": message.get("time") or {}, "error": message.get("error") or {}}


def export_session(session):
    """Return one session's full export as text: its info and every message."""
    result = subprocess.run(["opencode", "session", "export", session], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"could not export {session}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout
