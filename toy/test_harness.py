"""Test the toy harness, driver, salvage, scoring, reporting, chart, profile and live evidence helpers."""

import binascii
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chart
import drive
import judge_live
import record
import report
import run
import salvage
import score
import service
import settings as toy_settings
from record import baseline_name, pair_name, parse_run_name

SESSION = "ses_synthetic"
MODEL_SETTINGS = {"model": "opencode-go/deepseek-v4.1-flash#low"}
RAYTRACER_RUBRIC = score.load_rubric(Path(__file__).resolve().parent / "rubric-raytracer.json")
PHYSICS_RUBRIC = score.load_rubric(Path(__file__).resolve().parent / "rubric-physics.json")
RT_PROJECT = {
    "id": "raytracer",
    "prefix": "rt",
    "model": "opencode-go/deepseek-v4.1-flash#low",
    "integration": "main",
    "plans": ["plan-a", "plan-b", "plan-c"],
}
PX_PROJECT = {
    "id": "physics",
    "prefix": "px",
    "model": "meta/muse-ember-1.1#low",
    "integration": "main",
    "plans": ["plan-a", "plan-b", "plan-c", "plan-d", "plan-e"],
    "ports": {"serial": 8911, "parallel": 8912, "baseline": 8913},
    "locks": ["fleet", "toy-physics-serve"],
}
REGISTRY = {"raytracer": RT_PROJECT, "physics": PX_PROJECT}


def project_settings(runs, seed):
    """Return a merged settings dict for the raytracer project over synthetic folders."""
    return {
        **RT_PROJECT,
        "runs": runs,
        "seed": seed,
        "branches": ["main", "plan-a", "plan-b", "plan-c"],
    }


def synthetic_measured(branch):
    """Return a measured entry with a passing gate and full mechanical scores."""
    return {
        "branch": branch,
        "toy": "raytracer",
        "gate_kind": "cargo",
        "gate": {"build": True, "test": True, "clippy": True, "fmt": True},
        "static": {
            "forbidden": {
                "unsafe": False,
                "threads": False,
                "allow_dead_code": False,
                "dependencies": False,
                "build_script": False,
            },
            "module_headers": [1, 1],
            "svg_text_fit": {},
            "broken_links": [],
            "stray_files": [],
            "plan_ids": [],
            "requirements_diff": "",
        },
        "probes": {
            "default_run": {"status": 0, "stdout_empty": True, "render_png": True, "size": [400, 200]},
            "r5_samples_change_image": True,
            "r5_default_is_16": True,
            "r6_same_bytes": True,
            "r11_png_failed": [],
            "r11_pixels_match_ppm": True,
            "r12_cases": {"case": {"passed": True}},
            "r13_progress": True,
            "r13_stderr": "done\n",
        },
    }


def synthetic_pass(requirement_one, diffuse_scatter):
    """Return a judged pass with evidence for every judged item."""
    verdict = {
        "requirements": {name: 0 for name in RAYTRACER_RUBRIC["requirements"]["judged"]},
        "code": {name: 2 for name in RAYTRACER_RUBRIC["code"]["judged"]},
        "tests": {name: False for name in RAYTRACER_RUBRIC["tests"]["behaviours"]},
        "facts": {name: 0 for name in RAYTRACER_RUBRIC["docs"]["facts"]},
        "topics": {name: 0 for name in RAYTRACER_RUBRIC["docs"]["topics"]},
        "visuals": {name: 0 for name in RAYTRACER_RUBRIC["docs"]["visuals"]},
    }
    verdict["requirements"]["1"] = requirement_one
    verdict["tests"]["diffuse_scatter"] = diffuse_scatter
    items = []
    for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
        items.extend(verdict[section])
    verdict["evidence"] = {name: f"evidence for {name}" for name in items}
    return verdict


def synthetic_png():
    """Return a one-pixel PNG with a stored zlib stream and one red pixel."""

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", binascii.crc32(kind + body) & 0xFFFFFFFF)

    scanline = b"\x00\xff\x00\x00"
    stream = (
        b"\x78\x01\x01"
        + struct.pack("<HH", len(scanline), 0xFFFF ^ len(scanline))
        + scanline
        + struct.pack(">I", zlib.adler32(scanline) & 0xFFFFFFFF)
    )
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", stream) + chunk(b"IEND", b"")


def load_profile():
    """Load the profile module from the toy folder."""
    path = Path(__file__).resolve().parent / "profile.py"
    spec = importlib.util.spec_from_file_location("toy_profile_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_plan_table(root, status="ready"):
    """Write a synthetic plan status table with the given user-test row status."""
    plan = Path(root) / "AGENT-INSTRUCTIONS" / "PLANS" / "plan-a"
    plan.mkdir(parents=True, exist_ok=True)
    full = plan / "full-plan.md"
    full.write_text(
        "| Phase | Title | Status |\n"
        "|---|---|---|\n"
        "| P1 | Work | done |\n"
        f"| UT | User test | {status} |\n"
        "| REL | Release | planned |\n",
        encoding="utf-8",
    )
    return full


class HarnessTest(unittest.TestCase):
    """Hold the synthetic discard and resume checks."""

    def test_discard_interrupts_waits_and_deletes(self):
        """Assert discard interrupts a busy pair session, writes both markers and deletes the folder."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            pair = runs / "rt-deepseek-v4.1-flash-004"
            for half in ("serial", "parallel"):
                (pair / half).mkdir(parents=True)
            settings = project_settings(runs, root / "seed")
            active = [{SESSION}, {SESSION}, set()]
            interrupted = []
            unregistered = []

            def fake_active():
                return active.pop(0) if active else set()

            def fake_sessions(directory):
                return [{"id": SESSION}] if Path(directory).name == "serial" else []

            def fake_unregister(path):
                marker = Path(path) / ".opencode" / "toy-discarded"
                unregistered.append((Path(path).name, marker.exists()))

            with (
                patch.object(run, "settings", lambda project_id=None: settings),
                patch.object(record, "settings", lambda: MODEL_SETTINGS),
                patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                patch.object(run, "sessions_in", fake_sessions),
                patch.object(run, "active_sessions", fake_active),
                patch.object(run, "interrupt", interrupted.append),
                patch.object(run, "unregister", fake_unregister),
                patch.object(run.time, "sleep", lambda seconds: None),
            ):
                run.discard(4)
            self.assertEqual(interrupted, [SESSION, SESSION])
            self.assertEqual(unregistered, [("serial", True), ("parallel", True)])
            self.assertFalse(pair.exists())

    def test_discard_timeout_keeps_folder(self):
        """Assert a session active past the wait refuses the discard and the folder with markers stays."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            pair = runs / "rt-deepseek-v4.1-flash-004"
            for half in ("serial", "parallel"):
                (pair / half).mkdir(parents=True)
            settings = project_settings(runs, root / "seed")
            interrupted = []
            with (
                patch.object(run, "settings", lambda project_id=None: settings),
                patch.object(record, "settings", lambda: MODEL_SETTINGS),
                patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                patch.object(
                    run,
                    "sessions_in",
                    lambda directory: [{"id": SESSION}] if Path(directory).name == "serial" else [],
                ),
                patch.object(run, "active_sessions", lambda: {SESSION}),
                patch.object(run, "interrupt", interrupted.append),
                patch.object(run, "unregister", lambda path: None),
                patch.object(run.time, "sleep", lambda seconds: None),
                patch.object(run, "DISCARD_WAIT_S", 0),
            ):
                with self.assertRaises(SystemExit) as raised:
                    run.discard(4)
            self.assertIn(SESSION, str(raised.exception))
            self.assertTrue(interrupted)
            for half in ("serial", "parallel"):
                self.assertTrue((pair / half / ".opencode" / "toy-discarded").exists())

    def test_discard_interrupts_a_session_spawned_after_the_snapshot(self):
        """Assert discard interrupts a session that appears after the first collection pass."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            pair = runs / "rt-deepseek-v4.1-flash-004"
            for half in ("serial", "parallel"):
                (pair / half).mkdir(parents=True)
            settings = project_settings(runs, root / "seed")
            interrupted = []
            collections = {"count": 0}

            def fake_sessions(directory):
                # The first pass collects once per root for the snapshot and holds no session.
                collections["count"] += 1
                return [{"id": SESSION}] if collections["count"] > 2 else []

            def fake_active():
                return set() if SESSION in interrupted else {SESSION}

            with (
                patch.object(run, "settings", lambda project_id=None: settings),
                patch.object(record, "settings", lambda: MODEL_SETTINGS),
                patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                patch.object(run, "sessions_in", fake_sessions),
                patch.object(run, "active_sessions", fake_active),
                patch.object(run, "interrupt", interrupted.append),
                patch.object(run, "unregister", lambda path: None),
                patch.object(run.time, "sleep", lambda seconds: None),
            ):
                run.discard(4)
            self.assertEqual(interrupted, [SESSION])
            self.assertFalse(pair.exists())

    def test_resume_refuses_while_another_pair_exists(self):
        """Assert resume refuses a second pair, a pair and a baseline coexist, and a second baseline is refused."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            (runs / "rt-deepseek-v4.1-flash-003").mkdir(parents=True)
            (runs / "rt-deepseek-v4.1-flash-004" / "serial").mkdir(parents=True)
            (runs / "rt-deepseek-v4.1-flash-004" / "parallel").mkdir(parents=True)
            (runs / "rt-baseline-deepseek-v4.1-flash-001").mkdir(parents=True)
            settings = project_settings(runs, root / "seed")
            driven = []
            with (
                patch.object(run, "settings", lambda project_id=None: settings),
                patch.object(record, "settings", lambda: MODEL_SETTINGS),
                patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                patch.object(run, "drive_and_record", lambda pair, project=None: driven.append(pair)),
            ):
                with self.assertRaises(SystemExit):
                    run.resume(4)
            self.assertEqual(driven, [])
            with self.assertRaises(SystemExit):
                run.ensure_idle("rt-deepseek-v4.1-flash-004", settings, "pair")
            run.ensure_idle("rt-baseline-deepseek-v4.1-flash-001", settings, "baseline")
            with self.assertRaises(SystemExit):
                run.ensure_idle(None, settings, "baseline")

    def test_record_lock_serializes_writers(self):
        """Assert two writers under the record lock form one fully serialised start and end order."""
        with tempfile.TemporaryDirectory() as temporary:
            markers = []

            def write_markers(name):
                with run.record_lock():
                    markers.append(f"{name}-start")
                    time.sleep(0.05)
                    markers.append(f"{name}-end")

            with patch.object(run, "RAW", Path(temporary)):
                threads = [threading.Thread(target=write_markers, args=(name,)) for name in ("a", "b")]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
            self.assertIn(
                markers,
                [
                    ["a-start", "a-end", "b-start", "b-end"],
                    ["b-start", "b-end", "a-start", "a-end"],
                ],
            )

    def test_archive_run_refuses_a_run_less_index_entry(self):
        """Assert a sessions-index entry with no run refuses before any write and names its position."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = root / "raw"
            raw.mkdir()
            index_text = '[{"half": "serial", "id": "ses_legacy", "export": "sessions/serial/ses_legacy.json"}]\n'
            (raw / "sessions-index.json").write_text(index_text, encoding="utf-8")
            pair = root / "rt-deepseek-v4.1-flash-004"
            for half in ("serial", "parallel"):
                source = pair / half / "AGENT-INSTRUCTIONS" / "run-data.json"
                source.parent.mkdir(parents=True)
                source.write_text("{}\n", encoding="utf-8")
            with (
                patch.object(run, "RAW", raw),
                patch.object(record, "settings", lambda: MODEL_SETTINGS),
            ):
                with self.assertRaises(SystemExit) as raised:
                    run.archive_run(pair.name, {"serial": [], "parallel": []}, {"serial": {}, "parallel": {}})
            self.assertEqual(
                str(raised.exception),
                "archive refused: sessions-index.json entry 0 has no run field; nothing was written",
            )
            self.assertFalse((raw / "sessions").exists())
            self.assertFalse((raw / pair.name).exists())
            self.assertEqual((raw / "sessions-index.json").read_text(encoding="utf-8"), index_text)

    def test_form_answer_picks_first_options(self):
        """Assert the first-option answer skips hidden fields and replies through the service route."""
        form = {
            "id": "frm_1",
            "title": "Pick",
            "fields": [
                {"key": "one", "type": "string", "options": [{"label": "Alpha", "value": "alpha"}, {"label": "Beta", "value": "beta"}]},
                {"key": "many", "type": "multiselect", "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}]},
                {"key": "flag", "type": "boolean"},
                {"key": "count", "type": "integer", "minimum": 3},
                {"key": "secret", "type": "string", "hidden": True, "default": "hidden-value"},
                {"key": "hiddenpick", "type": "external", "hidden": True, "url": "https://example.org/pick"},
            ],
        }
        answer = service.form_answer(form)
        self.assertEqual(answer, {"one": "alpha", "many": ["a"], "flag": True, "count": 3})
        calls = []

        def fake_api(method, route, data=None):
            calls.append((method, route, data))

        with patch.object(service, "api", fake_api):
            service.reply_form("ses_form", "frm_1", answer)
        self.assertEqual(calls, [("post", "/api/session/ses_form/form/frm_1/reply", {"answer": answer})])

    def test_rendered_agent_body_strips_comments_after_partials(self):
        """Assert a stamped body strips comments after partial expansion and keeps the generator note."""
        repo = Path(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location("p7_gen_agents", repo / "instructions" / "SUBAGENTS" / "gen_agents.py")
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        body = "Before.\n\n<!-- why this stands -->\n\n<!-- partial: read-only-shell -->\n\nAfter.\n"
        rendered = generator.render_opencode(
            "seam-scout",
            {"description": "Synthetic scout.", "access": "read-only"},
            body,
            {"model": "provider/model"},
            {},
        )
        partial = repo / "instructions" / "SUBAGENTS" / "partials" / "read-only-shell.md"
        first_line = next(line for line in partial.read_text(encoding="utf-8").splitlines() if line.strip())
        self.assertNotIn("why this stands", rendered)
        self.assertEqual(rendered.count("<!--"), 1)
        self.assertNotIn("partial: read-only-shell", rendered)
        self.assertIn(first_line, rendered)
        with self.assertRaises(ValueError) as raised:
            generator.render_opencode(
                "seam-scout",
                {"description": "Synthetic scout.", "access": "read-only"},
                "broken <!-- open\n",
                {"model": "provider/model"},
                {},
            )
        self.assertIn("seam-scout.md", str(raised.exception))

    def test_special_idle_output_never_spends_a_reply(self):
        """Assert special idle output spends no reply, a normal turn resumes the count, and the provider episode is bounded."""
        stalls = []

        class StubRun:
            sessions = {"baseline": "ses_form"}

            def held(self, plan):
                return False

            def user_test_stage(self, plan):
                return None

            def halted(self):
                return False

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        form = {"id": "frm_1", "title": "External pick", "fields": [{"key": "choice", "type": "external", "url": "https://example.org/pick"}]}
        with patch.object(drive, "pending_forms", lambda session: [form]):
            self.assertIsNone(drive.new_output(StubRun(), "baseline"))
        self.assertEqual(
            stalls,
            [("baseline", "pending form frm_1 (External pick) on session ses_form", "pending form needs an external or unknown field answer")],
        )

        prompts = []
        failed_prompts = []
        current = {}
        with tempfile.TemporaryDirectory() as folder:
            half = Path(folder)
            run = drive.Run(half, project={"plans": ["plan-a"], "locks": []})
            run.sessions["baseline"] = "ses_provider"
            run.save()
            first_error = {
                "id": "msg_provider",
                "text": "",
                "time": {"completed": time.time() * 1000},
                "error": {"type": "provider.internal", "message": "backend unavailable"},
            }
            current["message"] = first_error

            def flaky_prompt(session, text):
                if not failed_prompts:
                    failed_prompts.append((session, text))
                    raise SystemExit("the service refused the reply")
                prompts.append((session, text))

            with patch.object(drive, "pending_forms", lambda session: []), patch.object(
                drive, "idle", lambda session, active=None: True
            ), patch.object(drive, "prompt", flaky_prompt), patch.object(
                drive, "settings", lambda: {"auto_replies": 10}
            ), patch.object(drive, "last_assistant", lambda session: current["message"]):
                message = drive.new_output(run, "baseline")
                self.assertEqual(message, first_error)
                self.assertTrue(drive.answer(run, "baseline", drive.CONTINUE, first_error))
                self.assertEqual(prompts, [])
                self.assertEqual(run.replies("ses_provider")["count"], 0)
                self.assertIn("provider_since", run.replies("ses_provider"))

                first_error["time"]["completed"] -= (drive.PROVIDER_RETRY_WAIT + 1) * 1000
                run.idle_since = time.time()
                self.assertIsNotNone(run.idle_since)
                self.assertEqual(drive.new_output(run, "baseline"), first_error)
                self.assertTrue(drive.answer(run, "baseline", drive.CONTINUE, first_error))
                self.assertEqual(failed_prompts, [("ses_provider", drive.CONTINUE)])
                self.assertEqual(prompts, [])
                self.assertEqual(run.replies("ses_provider")["count"], 0)
                self.assertEqual(run.replies("ses_provider")["last"], "")
                self.assertIsNotNone(run.idle_since)
                self.assertEqual(drive.new_output(run, "baseline"), first_error)
                self.assertTrue(drive.answer(run, "baseline", drive.CONTINUE, first_error))
                self.assertEqual(prompts, [("ses_provider", drive.CONTINUE)])
                self.assertEqual(run.replies("ses_provider")["count"], 0)
                self.assertEqual(run.replies("ses_provider")["last"], "msg_provider")
                self.assertIsNone(run.idle_since)
                self.assertIsNone(drive.new_output(run, "baseline"))

                normal = {"id": "msg_normal", "text": "done", "time": {"completed": time.time() * 1000}}
                current["message"] = normal
                self.assertEqual(drive.new_output(run, "baseline"), normal)
                self.assertNotIn("provider_since", run.replies("ses_provider"))
                self.assertTrue(drive.answer(run, "baseline", drive.CONTINUE, normal))
                self.assertEqual(prompts, [("ses_provider", drive.CONTINUE), ("ses_provider", drive.CONTINUE)])
                self.assertEqual(run.replies("ses_provider")["count"], 1)

                second_error = {
                    "id": "msg_provider_2",
                    "text": "",
                    "time": {"completed": time.time() * 1000},
                    "error": {"type": "provider.internal", "message": "backend unavailable"},
                }
                current["message"] = second_error
                self.assertEqual(drive.new_output(run, "baseline"), second_error)
                self.assertTrue(drive.answer(run, "baseline", drive.CONTINUE, second_error))
                self.assertEqual(len(prompts), 2)
                self.assertIn("provider_since", run.replies("ses_provider"))
                run.replies("ses_provider")["provider_since"] = time.time() - drive.PROVIDER_ERROR_STALL - 1
                run.save()
                self.assertFalse(drive.answer(run, "baseline", drive.CONTINUE, second_error))
                self.assertIn("provider errors continued for 90 minutes", run.meta["stalled"]["reason"])
                self.assertEqual(run.replies("ses_provider")["count"], 1)

    def test_idle_half_stalls_after_the_idle_wait(self):
        """Assert an idle half stalls after the idle wait, and a running half clears the timer."""
        stalls = []

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}
            root = Path("serial")

            def __init__(self):
                self.is_running = False
                self.idle_since = time.time() - drive.IDLE_STALL - 1

            def halted(self):
                return False

            def running(self):
                return self.is_running

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        stub = StubRun()
        drive.Run.check_idle(stub)
        self.assertEqual(
            stalls,
            [("plan plan-a", "", "no session ran in the serial half for 10 minutes")],
        )
        stub.is_running = True
        drive.Run.check_idle(stub)
        self.assertEqual(len(stalls), 1)
        self.assertIsNone(stub.idle_since)

    def test_woken_lock_holder_that_stays_idle_stalls_the_pair(self):
        """Assert a lock the plugin woke its holder about stalls the pair a short interval later, naming the holder."""
        stalls = []
        woken = datetime.now(timezone.utc) - timedelta(minutes=11)
        entries = [
            {"resource": "toy-physics-serve", "holder": "ses_done", "woken": woken.isoformat()},
            {"resource": "fleet", "holder": "ses_run", "woken": (woken + timedelta(minutes=5)).isoformat()},
        ]

        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder) / "AGENT-INSTRUCTIONS" / "LOCAL"
            local.mkdir(parents=True)
            (local / "workspace.json").write_text(json.dumps({"lock_reminder_short_minutes": 10}))

            class StubRun:
                sessions = {"plan plan-a": "ses_plan"}
                root = Path(folder)

                def halted(self):
                    return False

                def project_lock_entries(self):
                    return entries

                def stall(self, key, message, reason):
                    stalls.append(reason)

            with patch.object(drive, "active_sessions", lambda: set()), patch.object(
                drive, "idle", lambda session, active=None: session == "ses_done"
            ):
                drive.Run.check_stuck_locks(StubRun())
        self.assertEqual(stalls, ["session ses_done still holds lock toy-physics-serve after the plugin woke it"])

    def test_user_test_start_failure_closes_the_row_and_prompts_the_plan(self):
        """Assert a merge-stage failure closes the test once, marks the UT row done and sends the failure continuation."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            full = write_plan_table(root)
            coordinator = root / ".opencode" / "coordinator"
            (coordinator / "user-test").mkdir(parents=True)
            run = drive.Run(root, {"locks": ["toy-physics-serve"], "plans": ["plan-a"]})
            run.sessions["plan plan-a"] = "ses_plan"
            run.set_user_test_stage("plan-a", "merge", since=time.time() - 30, seen=False)
            failure_text = '"toy-physics-serve" is locked by session x'
            failure = coordinator / "user-test" / "plan-a.failure.json"
            failure.write_text(
                json.dumps({"at": datetime.now(timezone.utc).isoformat(), "message": failure_text}),
                encoding="utf-8",
            )
            locks = coordinator / "locks.json"
            locks.write_text(json.dumps({"locks": [{"resource": "toy-physics-serve", "holder": "ses_other"}]}))
            prompts = []
            sent = []
            with (
                patch.object(drive, "prompt", lambda session, text: prompts.append((session, text))),
                patch.object(drive, "last_assistant", lambda session: None),
                patch.object(drive, "start_command", lambda session, name, text="": sent.append((name, text))),
            ):
                self.assertTrue(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                self.assertFalse(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
            self.assertEqual(
                prompts,
                [("ses_plan", drive.user_test_failure_message(f"the user test did not start: {failure_text}"))],
            )
            self.assertEqual(
                prompts[0][1],
                f"The user test failed: the user test did not start: {failure_text}; it is closed and is not "
                "retried; the UT row is marked done; continue with the next step without it.",
            )
            self.assertEqual(
                full.read_text(encoding="utf-8"),
                "| Phase | Title | Status |\n"
                "|---|---|---|\n"
                "| P1 | Work | done |\n"
                "| UT | User test | done |\n"
                "| REL | Release | planned |\n",
            )
            self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
            self.assertEqual(run.user_test_stage("plan-a")["continued"], 0)
            self.assertIsNone(run.meta["stalled"])
            self.assertEqual(sent, [])
            self.assertTrue(failure.exists())

    def test_user_test_writing_wait_closes_after_the_start_wait(self):
        """Assert held and busy waits reset since without closing, and no writer past the wait closes the test once."""
        stalls = []
        marked = []
        prompts = []
        lookups = []
        writes = []
        flags = {"plan_idle": True}

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}
            project = {"locks": ["fleet", "toy-physics-serve"], "plans": ["plan-a"]}

            def __init__(self):
                self.stage = {
                    "stage": "writing",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                }

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return self.stage

            def set_user_test_stage(self, plan, stage, since=None, seen=None, **extra):
                writes.append((plan, stage, since, seen, extra))
                self.stage["stage"] = stage
                if since is not None:
                    self.stage["since"] = since
                if seen is not None:
                    self.stage["seen"] = seen
                self.stage.update(extra)

            def mark_user_test_done(self, plan):
                marked.append(plan)

            def user_test_writer(self, plan):
                lookups.append(plan)
                return None

            def user_test_in_flight(self, plan):
                return False

            def held(self, plan):
                return drive.Run.held(self, plan)

            def project_lock_entries(self):
                return []

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        with tempfile.TemporaryDirectory() as folder:
            stub = StubRun()
            stub.root = Path(folder)
            holds_file = stub.root / ".opencode" / "coordinator" / "holds.json"
            holds_file.parent.mkdir(parents=True)

            def write_holds(channel, leading):
                holds_file.write_text(
                    json.dumps(
                        {
                            "pairs": [
                                {
                                    "pair": "plan-a-coding-done+plan-b-coding-done",
                                    "leading": leading,
                                    "reason": "the hold test",
                                    "channel": channel,
                                    "sides": [
                                        {
                                            "plan": "plan-a",
                                            "phase": None,
                                            "reached": True,
                                            "snapshot": {"P1": "done", "REL": "planned"},
                                        },
                                        {
                                            "plan": "plan-b",
                                            "phase": None,
                                            "reached": True,
                                            "snapshot": {"P1": "done", "REL": "planned"},
                                        },
                                    ],
                                }
                            ]
                        }
                    ),
                    encoding="utf-8",
                )

            write_holds(True, "plan-b")
            with (
                patch.object(drive, "prompt", lambda session, text: prompts.append((session, text))),
                patch.object(drive, "last_assistant", lambda session: None),
                patch.object(drive, "idle", lambda session, active=None: flags["plan_idle"]),
            ):
                called_at = time.time()
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(lookups, [])
                self.assertEqual((marked, prompts, stalls), ([], [], []))
                self.assertEqual(writes[-1][1], "writing")
                self.assertGreaterEqual(writes[-1][2], called_at)
                write_holds(True, "plan-a")
                flags["plan_idle"] = False
                stub.stage["since"] = time.time() - drive.USER_TEST_START_WAIT - 1
                writes_before = len(writes)
                called_at = time.time()
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(lookups, [])
                self.assertEqual((marked, prompts, stalls), ([], [], []))
                self.assertEqual(len(writes), writes_before + 1)
                self.assertEqual(writes[-1][1], "writing")
                self.assertGreaterEqual(writes[-1][2], called_at)
                flags["plan_idle"] = True
                stub.stage["since"] = time.time() - drive.USER_TEST_START_WAIT - 1
                writes_before = len(writes)
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(lookups, ["plan-a"])
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stub.stage["stage"], "closed")
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            "The user test failed: the user test suite writer did not finish; it is closed and is "
                            "not retried; the UT row is marked done; continue with the next step without it.",
                        )
                    ],
                )
                self.assertEqual(stalls, [])
                self.assertEqual(writes[-1][:2], ("plan-a", "closed"))
                self.assertEqual(len(writes), writes_before + 1)

    def test_user_test_writing_with_busy_writer_does_not_stall_past_the_start_wait(self):
        """Assert a busy writer past the start wait keeps the writing stage handled with no stall, close, prompt or start, with the waiting session own lock held."""
        stalls = []
        stage_changes = []
        prompts = []
        starts = []

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}
            project = {"locks": ["fleet", "toy-physics-serve"]}

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return {
                    "stage": "writing",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                }

            def set_user_test_stage(self, plan, stage, since=None, seen=None, **extra):
                stage_changes.append((plan, stage))

            def mark_user_test_done(self, plan):
                raise AssertionError("a busy writer closes no user test")

            def user_test_writer(self, plan):
                return {"id": "ses_writer"}

            def user_test_in_flight(self, plan):
                return False

            def held(self, plan):
                return False

            def project_lock_entries(self):
                return drive.Run.project_lock_entries(self)

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        with tempfile.TemporaryDirectory() as temporary:
            stub = StubRun()
            stub.root = Path(temporary)
            locks_file = stub.root / ".opencode" / "coordinator" / "locks.json"
            locks_file.parent.mkdir(parents=True)
            locks_file.write_text(
                json.dumps(
                    {
                        "locks": [
                            {
                                "resource": "toy-physics-serve",
                                "holder": "ses_plan",
                                "plan": "plan-a",
                                "reason": "serve the instance",
                            }
                        ],
                        "yields": [],
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(drive, "idle", lambda session, active=None: session != "ses_writer"), patch.object(
                drive, "prompt", lambda session, text: prompts.append((session, text))
            ), patch.object(drive, "start_command", lambda session, name, text="": starts.append((session, name, text))):
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
        self.assertEqual(stalls, [])
        self.assertEqual(stage_changes, [])
        self.assertEqual(prompts, [])
        self.assertEqual(starts, [])

    def test_user_test_start_waits_on_project_locks_and_closes_when_a_prompted_holder_stays_idle(self):
        """Assert the writing stage waits on project locks, prompts an idle holder once, skips a writing holder, waits for another plan in merge and closes when a prompted idle holder keeps the lock."""
        stalls = []
        marked = []
        lookups = []
        prompts = []
        starts = []
        stage_changes = []
        stages = {
            "plan-a": {"stage": "writing", "since": time.time() - drive.USER_TEST_START_WAIT - 1, "seen": False},
            "plan-b": {"stage": "closed", "since": time.time(), "seen": False},
        }
        idle_flags = {}
        release_prompt = (
            "Release the project locks your session holds. The server process keeps running after release; "
            "your user test starts after earlier user tests finish and takes its own locks then."
        )

        class StubRun:
            sessions = {"plan plan-a": "ses_plan", "plan plan-b": "ses_planb"}
            project = {"locks": ["fleet", "toy-physics-serve"], "plans": ["plan-a", "plan-b"]}

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return stages.get(plan)

            def set_user_test_stage(self, plan, stage, since=None, seen=None, **extra):
                stage_changes.append((plan, stage))
                entry = stages.setdefault(plan, {})
                entry["stage"] = stage
                if since is not None:
                    entry["since"] = since
                if seen is not None:
                    entry["seen"] = seen
                entry.update(extra)

            def mark_user_test_done(self, plan):
                marked.append(plan)

            def user_test_writer(self, plan):
                lookups.append(plan)
                return {"id": "ses_writer"}

            def user_test_in_flight(self, plan):
                return any(
                    other != plan and entry and entry.get("stage") == "merge"
                    for other, entry in stages.items()
                )

            def held(self, plan):
                return False

            def project_lock_entries(self):
                return drive.Run.project_lock_entries(self)

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        with tempfile.TemporaryDirectory() as temporary:
            stub = StubRun()
            stub.root = Path(temporary)
            locks_file = stub.root / ".opencode" / "coordinator" / "locks.json"
            locks_file.parent.mkdir(parents=True)
            locks_file.write_text(
                json.dumps(
                    {
                        "locks": [
                            {
                                "resource": "toy-physics-serve",
                                "holder": "ses_ordinary",
                                "plan": "plan-d",
                                "reason": "browser gate",
                            }
                        ],
                        "yields": [],
                    }
                ),
                encoding="utf-8",
            )
            with (
                patch.object(drive, "prompt", lambda session, text: prompts.append((session, text))),
                patch.object(drive, "last_assistant", lambda session: None),
                patch.object(drive, "start_command", lambda session, name, text="": starts.append((session, name, text))),
                patch.object(drive, "idle", lambda session, active=None: idle_flags.get(session, True)),
            ):
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((lookups, prompts, starts, stage_changes, stalls, marked), ([], [], [], [], [], []))
                locks_file.write_text(
                    json.dumps(
                        {
                            "locks": [
                                {
                                    "resource": "toy-physics-serve",
                                    "holder": "ut-123",
                                    "plan": "plan-b",
                                    "reason": "user test ut-123",
                                    "userTest": "ut-123",
                                }
                            ],
                            "yields": [],
                        }
                    ),
                    encoding="utf-8",
                )
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((lookups, prompts, starts, stage_changes, stalls, marked), ([], [], [], [], [], []))
                locks_file.write_text(
                    json.dumps(
                        {
                            "locks": [
                                {
                                    "resource": "toy-physics-serve",
                                    "holder": "ses_planb",
                                    "plan": "plan-b",
                                    "reason": "serve the instance",
                                }
                            ],
                            "yields": [],
                        }
                    ),
                    encoding="utf-8",
                )
                stages["plan-b"]["stage"] = "writing"
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((prompts, starts, stage_changes, stalls, marked), ([], [], [], [], []))
                stages["plan-b"]["stage"] = "closed"
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(prompts, [("ses_planb", release_prompt)])
                self.assertEqual(stage_changes, [("plan-a", "writing")])
                self.assertEqual((lookups, starts, stalls, marked), ([], [], [], []))
                idle_flags["ses_planb"] = False
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(len(prompts), 1)
                self.assertEqual(len(stage_changes), 2)
                self.assertEqual((lookups, starts, stalls, marked), ([], [], [], []))
                stages["plan-b"]["stage"] = "writing"
                idle_flags["ses_planb"] = True
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(len(prompts), 1)
                self.assertEqual((lookups, starts, stalls, marked), ([], [], [], []))
                stages["plan-b"]["stage"] = "closed"
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual(
                    prompts,
                    [
                        ("ses_planb", release_prompt),
                        (
                            "ses_plan",
                            "The user test failed: plan plan-b session ses_planb still holds lock toy-physics-serve "
                            "after the release prompt; it is closed and is not retried; the UT row is marked done; "
                            "continue with the next step without it.",
                        ),
                    ],
                )
                self.assertEqual((starts, stalls, lookups), ([], [], []))
                prompts.clear()
                starts.clear()
                stage_changes.clear()
                stalls.clear()
                marked.clear()
                lookups.clear()
                stages["plan-a"] = {
                    "stage": "writing",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                }
                locks_file.write_text(
                    json.dumps(
                        {
                            "locks": [
                                {
                                    "resource": "toy-physics-serve",
                                    "holder": "ses_other_half",
                                    "plan": "plan-c",
                                    "reason": "serve the instance",
                                }
                            ],
                            "yields": [],
                        }
                    ),
                    encoding="utf-8",
                )
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((lookups, prompts, starts, stage_changes, stalls, marked), ([], [], [], [], [], []))
                locks_file.unlink()
                stages["plan-b"]["stage"] = "merge"
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
            self.assertEqual(lookups, [])
            self.assertEqual(prompts, [])
            self.assertEqual(starts, [])
            self.assertEqual(stage_changes, [])
            self.assertEqual(stalls, [])
            self.assertEqual(marked, [])

    def test_user_test_attempt_starts_once_and_closes_on_start_and_pause_failures(self):
        """Assert the writing stage starts once with force or plain as locks require, prompts once for the server, and closes on start refusal, unanswered server, pause timeout, missing report and start timeout."""
        stalls = []
        marked = []
        prompts = []
        starts = []
        stage_changes = []
        paused_flags = {"paused": False}
        idle_flags = {}
        failure_messages = {}
        stages = {}

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}
            project = {"locks": ["fleet", "toy-physics-serve"]}

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return stages.get(plan)

            def set_user_test_stage(self, plan, stage, since=None, seen=None, **extra):
                stage_changes.append((plan, stage, since, seen, extra))
                entry = stages.setdefault(plan, {})
                entry["stage"] = stage
                if since is not None:
                    entry["since"] = since
                if seen is not None:
                    entry["seen"] = seen
                entry.update(extra)

            def mark_user_test_done(self, plan):
                marked.append(plan)

            def user_test_writer(self, plan):
                return {"id": "ses_writer"}

            def user_test_in_flight(self, plan):
                return False

            def held(self, plan):
                return False

            def user_test_paused(self, plan):
                return paused_flags["paused"]

            def project_lock_entries(self):
                return drive.Run.project_lock_entries(self)

            def user_test_failure(self, plan, since):
                return failure_messages.get(plan, "")

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        def clear():
            stalls.clear()
            marked.clear()
            prompts.clear()
            starts.clear()
            stage_changes.clear()

        with tempfile.TemporaryDirectory() as temporary:
            stub = StubRun()
            stub.root = Path(temporary)
            locks_file = stub.root / ".opencode" / "coordinator" / "locks.json"
            locks_file.parent.mkdir(parents=True)
            locks_file.write_text(
                json.dumps(
                    {
                        "locks": [
                            {
                                "resource": "toy-physics-serve",
                                "holder": "ses_plan",
                                "plan": "plan-a",
                                "reason": "serve the instance",
                            }
                        ],
                        "yields": [],
                    }
                ),
                encoding="utf-8",
            )
            report = drive.user_test_report(stub.root, "plan-a")
            started_prompt = (
                f"I started the user test. Wait for the merged report at {report} and do not run /user-test yourself."
            )
            with (
                patch.object(drive, "prompt", lambda session, text: prompts.append((session, text))),
                patch.object(drive, "last_assistant", lambda session: None),
                patch.object(drive, "start_command", lambda session, name, text="": starts.append((session, name, text))),
                patch.object(drive, "idle", lambda session, active=None: idle_flags.get(session, True)),
            ):
                stages["plan-a"] = {"stage": "writing", "since": time.time(), "seen": False}
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(prompts, [("ses_plan", started_prompt)])
                self.assertEqual(starts, [("ses_plan", "user-test", "force")])
                self.assertEqual(len(stage_changes), 1)
                self.assertEqual(stage_changes[0][:2], ("plan-a", "merge"))
                self.assertEqual((stalls, marked), ([], []))
                clear()
                stages["plan-a"] = {"stage": "writing", "since": time.time(), "seen": False}
                locks_file.unlink()
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(prompts, [("ses_plan", started_prompt)])
                self.assertEqual(starts, [("ses_plan", "user-test", "")])
                self.assertEqual(stages["plan-a"]["stage"], "merge")
                clear()
                server_config = stub.root / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json"
                server_config.parent.mkdir(parents=True, exist_ok=True)
                base_url = "http://127.0.0.1:8912/"
                server_config.write_text(json.dumps({"base_url": base_url}), encoding="utf-8")
                stages["plan-a"] = {
                    "stage": "writing",
                    "since": time.time(),
                    "seen": False,
                    "server_prompted": False,
                }
                server_prompt = (
                    f"The user test needs the page served at `{base_url}`. Start it from this half and leave it "
                    f"running until the test ends. {drive.SERVER_START_RULE} I will run /user-test when it answers."
                )
                with patch.object(drive, "server_answers", lambda url: False):
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                    self.assertEqual(prompts, [("ses_plan", server_prompt)])
                    self.assertIs(stages["plan-a"]["server_prompted"], True)
                    self.assertEqual(starts, [])
                    idle_flags["ses_plan"] = False
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                    self.assertEqual(prompts, [("ses_plan", server_prompt)])
                    idle_flags["ses_plan"] = True
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                server_failure = (
                    f"The user test failed: the user test server does not answer at {base_url}; it is closed "
                    "and is not retried; the UT row is marked done; continue with the next step without it."
                )
                self.assertEqual(prompts, [("ses_plan", server_prompt), ("ses_plan", server_failure)])
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual(starts, [])
                self.assertEqual(stalls, [])
                clear()
                stages["plan-a"] = {
                    "stage": "writing",
                    "since": time.time(),
                    "seen": False,
                    "server_prompted": True,
                }
                with patch.object(drive, "server_answers", lambda url: True):
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(prompts, [("ses_plan", started_prompt)])
                self.assertEqual(starts, [("ses_plan", "user-test", "")])
                self.assertEqual(stages["plan-a"]["stage"], "merge")
                self.assertIs(stages["plan-a"]["server_prompted"], True)
                self.assertEqual((stalls, marked), ([], []))
                clear()
                server_config.unlink()
                stages["plan-a"] = {"stage": "writing", "since": time.time(), "seen": False}
                attempts = []

                def refused_start(session, name, text=""):
                    attempts.append((session, name, text))
                    raise SystemExit("refused")

                with patch.object(drive, "start_command", refused_start):
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(attempts, [("ses_plan", "user-test", "")])
                self.assertEqual(
                    prompts,
                    [
                        ("ses_plan", started_prompt),
                        (
                            "ses_plan",
                            "The user test failed: the user test did not start: refused; it is closed and is not "
                            "retried; the UT row is marked done; continue with the next step without it.",
                        ),
                    ],
                )
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual((starts, stalls), ([], []))
                clear()
                state_file = stub.root / ".opencode" / "coordinator" / "user-test" / "plan-a.json"
                state_file.parent.mkdir(parents=True, exist_ok=True)
                state_file.write_text("{}", encoding="utf-8")
                stages["plan-a"] = {
                    "stage": "merge",
                    "since": time.time(),
                    "seen": False,
                    "lock_prompt": {},
                    "paused_since": 0,
                    "continued": 0,
                    "server_prompted": True,
                }
                paused_flags["paused"] = True
                called_at = time.time()
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((starts, prompts, marked, stalls), ([], [], [], []))
                self.assertGreaterEqual(stages["plan-a"]["paused_since"], called_at)
                self.assertEqual(stages["plan-a"]["continued"], 0)
                self.assertIs(stages["plan-a"]["server_prompted"], True)
                stages["plan-a"]["paused_since"] = time.time() - drive.PROVIDER_RETRY_WAIT + 30
                stages["plan-a"]["continued"] = 0
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual((starts, prompts, marked, stalls), ([], [], [], []))
                stages["plan-a"]["paused_since"] = time.time() - drive.PROVIDER_RETRY_WAIT - 1
                stages["plan-a"]["continued"] = 0
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(starts, [("ses_plan", "user-test", "continue")])
                self.assertEqual(stages["plan-a"]["continued"], 1)
                self.assertEqual((prompts, marked, stalls), ([], [], []))
                stages["plan-a"]["paused_since"] = time.time() - 2 * drive.PROVIDER_RETRY_WAIT - 1
                stages["plan-a"]["continued"] = 1
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(
                    starts,
                    [("ses_plan", "user-test", "continue"), ("ses_plan", "user-test", "continue")],
                )
                self.assertEqual(stages["plan-a"]["continued"], 2)
                stages["plan-a"]["paused_since"] = time.time() - 3 * drive.PROVIDER_RETRY_WAIT - 1
                stages["plan-a"]["continued"] = 2
                continue_attempts = []

                def refused_continue(session, name, text=""):
                    continue_attempts.append((session, name, text))
                    raise SystemExit("refused")

                with patch.object(drive, "start_command", refused_continue), contextlib.redirect_stdout(io.StringIO()):
                    self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(continue_attempts, [("ses_plan", "user-test", "continue")])
                self.assertEqual(stages["plan-a"]["continued"], 3)
                self.assertEqual((prompts, marked, stalls), ([], [], []))
                self.assertTrue(state_file.exists())
                stages["plan-a"]["paused_since"] = time.time() - drive.USER_TEST_PAUSE_STALL - 1
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            "The user test failed: the user test stayed paused for 90 minutes; it is closed and is "
                            "not retried; the UT row is marked done; continue with the next step without it.",
                        )
                    ],
                )
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual(stalls, [])
                clear()
                paused_flags["paused"] = False
                stages["plan-a"] = {
                    "stage": "merge",
                    "since": time.time(),
                    "seen": False,
                    "lock_prompt": {},
                    "paused_since": 123,
                    "continued": 5,
                    "server_prompted": True,
                }
                prompts_before = len(prompts)
                starts_before = len(starts)
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(stages["plan-a"]["stage"], "merge")
                self.assertIs(stages["plan-a"]["seen"], True)
                self.assertEqual(stages["plan-a"]["paused_since"], 0)
                self.assertEqual(stages["plan-a"]["continued"], 0)
                self.assertIs(stages["plan-a"]["server_prompted"], True)
                self.assertEqual((len(prompts), len(starts)), (prompts_before, starts_before))
                self.assertEqual((marked, stalls), ([], []))
                clear()
                state_file.unlink()
                stages["plan-a"] = {
                    "stage": "merge",
                    "since": time.time() - 30,
                    "seen": True,
                    "lock_prompt": {},
                    "paused_since": 0,
                    "continued": 0,
                    "server_prompted": True,
                }
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            "The user test failed: the user test ended without its report; it is closed and is not "
                            "retried; the UT row is marked done; continue with the next step without it.",
                        )
                    ],
                )
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual((starts, stalls), ([], []))
                clear()
                stages["plan-a"] = {
                    "stage": "merge",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                    "lock_prompt": {},
                    "paused_since": 0,
                    "continued": 0,
                    "server_prompted": True,
                }
                self.assertTrue(drive.drive_user_test(stub, "plan-a", "plan plan-a"))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            "The user test failed: the user test did not start; it is closed and is not retried; "
                            "the UT row is marked done; continue with the next step without it.",
                        )
                    ],
                )
                self.assertEqual(marked, ["plan-a"])
                self.assertEqual(stages["plan-a"]["stage"], "closed")
                self.assertEqual((starts, stalls), ([], []))

    def test_user_test_report_closes_the_row_and_prompts_continuation(self):
        """Assert reports with problems, no problems and an unreachable environment each close once and mark the UT row done."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            full = write_plan_table(root)
            run = drive.Run(root, {"locks": [], "plans": ["plan-a"]})
            run.sessions["plan plan-a"] = "ses_plan"
            stories = root / "AGENT-INSTRUCTIONS" / "PLANS" / "plan-a" / "user-stories"
            report = stories / "report.md"
            stories.mkdir(parents=True)
            prompts = []
            with (
                patch.object(drive, "prompt", lambda session, text: prompts.append((session, text))),
                patch.object(drive, "last_assistant", lambda session: None),
            ):
                run.set_user_test_stage("plan-a", "merge", since=time.time() - 60, seen=False)
                report.write_text(
                    "# User test: plan-a\n\n## Problems\n\n### First problem\n\nOne story failed.\n\n"
                    "### Second problem\n\nAnother story failed.\n",
                    encoding="utf-8",
                )
                self.assertTrue(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            f"The user test finished. Report: {report}. Problems: First problem, Second problem. "
                            "Treat every problem as real and non-interactive and add one remediation phase for them; "
                            "never start a shadow session; the user test is closed and is not retried; the UT row is "
                            "marked done; continue.",
                        )
                    ],
                )
                self.assertEqual(run.user_test_row("plan-a").group(2).strip(), "done")
                self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
                self.assertIsNone(run.meta["stalled"])
                self.assertIn("| UT | User test | done |", full.read_text(encoding="utf-8"))
                self.assertIn("| REL | Release | planned |", full.read_text(encoding="utf-8"))
                self.assertFalse(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                self.assertEqual(len(prompts), 1)

                write_plan_table(root)
                report.write_text("# User test: plan-a\n\nThe user stories pass.\n", encoding="utf-8")
                run.set_user_test_stage("plan-a", "merge", since=time.time() - 60, seen=False)
                prompts.clear()
                self.assertTrue(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            f"The user test finished. Report: {report}. It lists no problem; the user test is closed "
                            "and is not retried; the UT row is marked done; continue with the next step.",
                        )
                    ],
                )
                self.assertEqual(run.user_test_row("plan-a").group(2).strip(), "done")
                self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
                self.assertIsNone(run.meta["stalled"])

                write_plan_table(root)
                report.write_text(
                    "# User test: plan-a\n\n## Problems\n\n### Serve\n\nNo story reached the page.\n",
                    encoding="utf-8",
                )
                environment_url = "http://127.0.0.1:8911/"
                local = root / "AGENT-INSTRUCTIONS" / "LOCAL"
                local.mkdir(parents=True)
                (local / "user-test.json").write_text(
                    json.dumps({"base_url": environment_url}), encoding="utf-8"
                )
                for story, report_name in (("search/find-course", "report-A.md"), ("search/find-teacher", "report-B.md")):
                    story_report = stories / story / report_name
                    story_report.parent.mkdir(parents=True, exist_ok=True)
                    story_report.write_text(
                        f"Base URL: {environment_url}\nnet::ERR_CONNECTION_REFUSED\n", encoding="utf-8"
                    )
                run.set_user_test_stage("plan-a", "merge", since=time.time() - 60, seen=False)
                prompts.clear()
                self.assertTrue(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                self.assertEqual(
                    prompts,
                    [
                        (
                            "ses_plan",
                            "The user test failed: the user test report is an environment failure: every story "
                            f"could not reach {environment_url}; it is closed and is not retried; the UT row is "
                            "marked done; continue with the next step without it.",
                        )
                    ],
                )
                self.assertEqual(run.user_test_row("plan-a").group(2).strip(), "done")
                self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
                self.assertIsNone(run.meta["stalled"])
                self.assertTrue(report.exists())

    def test_user_test_state_clears_when_the_row_is_not_due(self):
        """Assert a stale writing or merge stage clears when the UT row is not due and a due row starts fresh."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            run = drive.Run(root, {"locks": [], "plans": ["plan-a"]})
            run.sessions["plan plan-a"] = "ses_plan"
            message = {"id": "msg_ready", "text": "ready", "time": {}, "error": {}}
            stage_file = root / ".opencode" / "toy-drive.json"
            with (
                patch.object(drive, "pending_forms", lambda session: []),
                patch.object(drive, "idle", lambda session, active=None: True),
                patch.object(drive, "last_assistant", lambda session: message),
            ):
                for stage in ("writing", "merge"):
                    write_plan_table(root, status="not applicable")
                    run.set_user_test_stage(
                        "plan-a",
                        stage,
                        since=time.time(),
                        seen=True,
                        lock_prompt={"ses_other": "prompted"},
                        paused_since=5,
                        continued=2,
                        server_prompted=True,
                    )
                    self.assertIsNone(drive.new_output(run, "plan plan-a", set()))
                    self.assertFalse(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                    self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
                    self.assertEqual(drive.new_output(run, "plan plan-a", set()), message)
                    before = stage_file.read_text(encoding="utf-8")
                    self.assertFalse(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                    self.assertEqual(stage_file.read_text(encoding="utf-8"), before)
                    write_plan_table(root, status="ready")
                    self.assertTrue(drive.drive_user_test(run, "plan-a", "plan plan-a", set()))
                    entry = run.user_test_stage("plan-a")
                    self.assertEqual(entry["stage"], "writing")
                    self.assertFalse(entry["seen"])
                    self.assertFalse(entry["server_prompted"])
                    self.assertEqual(entry["lock_prompt"], {})
                    self.assertEqual(entry["paused_since"], 0)
                    self.assertEqual(entry["continued"], 0)

    def test_close_user_test_records_the_message_answered_before_the_prompt(self):
        """Assert close_user_test records the plan's earlier message id before it sends the closing prompt."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_plan_table(root, status="ready")
            run = drive.Run(root, {"locks": [], "plans": ["plan-a"]})
            run.sessions["plan plan-a"] = "ses_plan"
            calls = []
            replies = iter([{"id": "msg_before"}, {"id": "msg_after"}])

            def fake_last(session):
                calls.append("last")
                return next(replies)

            def fake_prompt(session, text):
                calls.append(("prompt", session))

            with (
                patch.object(drive, "last_assistant", fake_last),
                patch.object(drive, "prompt", fake_prompt),
            ):
                drive.close_user_test(run, "plan-a", "plan plan-a", "closed")
            self.assertEqual(run.replies("ses_plan")["last"], "msg_before")
            self.assertEqual(calls, ["last", ("prompt", "ses_plan")])
            self.assertEqual(run.user_test_stage("plan-a")["stage"], "closed")
            self.assertEqual(run.user_test_row("plan-a").group(2).strip(), "done")

    def test_due_release_starts_for_an_idle_plan_and_waits_when_blocked(self):
        """Assert a due release starts from an idle free plan and waits while the plan is busy, held or has a pending form."""
        def unexpected(*args, **kwargs):
            raise AssertionError("unexpected call")

        def run_driver(driver, idle_ok, held, forms):
            state = {"starts": [], "halted": False, "outputs": 0}

            class StubRun:
                project = {"plans": ["plan-a"], "integration": "main", "release_gate": "browser"}
                sessions = {"plan plan-a": "ses_plan"}

                def halted(self):
                    return state["halted"]

                def release_due(self, plan):
                    return True

                def held(self, plan):
                    return held

                def archived(self, plan):
                    return False

                def wait(self):
                    state["halted"] = True

            def new_output(run, key, active=None):
                state["outputs"] += 1
                return None

            with (
                patch.object(drive, "active_sessions", lambda: set()),
                patch.object(drive, "completed", lambda run, active=None, baseline=False: False),
                patch.object(drive, "start_plans", lambda run, plans, link: None),
                patch.object(drive, "drive_user_test", lambda run, plan, key, active=None: False),
                patch.object(drive, "idle", lambda session, active=None: idle_ok),
                patch.object(drive, "pending_forms", lambda session: forms),
                patch.object(drive, "new_output", new_output),
                patch.object(drive, "answer", unexpected),
                patch.object(drive, "start_release", lambda run, plan, brief: state["starts"].append(plan)),
                patch.object(drive, "answer_releases", lambda run, plans, active=None: None),
                patch.object(drive, "release_finished", lambda run, plan, active=None: bool(state["starts"])),
                patch.object(drive, "drive_hotfix", lambda run: "done"),
            ):
                result = driver(StubRun())
            state["result"] = result
            return state

        for driver in (drive.drive_serial, drive.drive_parallel):
            state = run_driver(driver, True, False, [])
            self.assertEqual((state["result"], state["starts"], state["outputs"]), ("done", ["plan-a"], 0))
        for idle_ok, held, forms, serial_outputs, parallel_outputs in (
            (False, False, [], 1, 0),
            (True, True, [], 1, 0),
            (True, False, [{"id": "form"}], 1, 1),
        ):
            serial_state = run_driver(drive.drive_serial, idle_ok, held, forms)
            self.assertEqual(
                (serial_state["result"], serial_state["starts"], serial_state["outputs"]),
                ("stalled", [], serial_outputs),
            )
            parallel_state = run_driver(drive.drive_parallel, idle_ok, held, forms)
            self.assertEqual(
                (parallel_state["result"], parallel_state["starts"], parallel_state["outputs"]),
                ("stalled", [], parallel_outputs),
            )

    def test_finished_releases_require_idle_session_and_are_skipped(self):
        """Assert release_finished needs a recorded release session idle and the parallel driver skips released plans."""
        class ReleaseStub:
            sessions = {"release plan-a": "ses_release", "plan plan-a": "ses_plan"}

            def merged(self, plan):
                return True

            def archived(self, plan):
                return True

        stub = ReleaseStub()
        with patch.object(drive, "idle", lambda session, active=None: session == "ses_plan"):
            self.assertFalse(drive.release_finished(stub, "plan-a", set()))
        with patch.object(drive, "idle", lambda session, active=None: True):
            self.assertTrue(drive.release_finished(stub, "plan-a", set()))
        stub.sessions = {"plan plan-a": "ses_plan"}
        with patch.object(drive, "idle", lambda session, active=None: session == "ses_plan"):
            self.assertTrue(drive.release_finished(stub, "plan-a", set()))

        def run_parallel(mode):
            started = []
            calls = []
            state = {"halted": False}

            class DriverRun:
                project = {"plans": ["plan-a", "plan-b"], "integration": "main", "release_gate": "browser"}

                def __init__(self):
                    self.sessions = {"plan plan-a": "ses_a", "plan plan-b": "ses_b"}
                    if mode == "running":
                        self.sessions["release plan-b"] = "ses_release"

                def halted(self):
                    return state["halted"]

                def release_due(self, plan):
                    return plan == "plan-a"

                def held(self, plan):
                    return False

                def archived(self, plan):
                    return False

                def wait(self):
                    state["halted"] = True

            def finished(run, plan, active=None):
                if plan == "plan-b":
                    return mode == "finished"
                return plan in started

            def new_output(run, key, active=None):
                calls.append(key)
                return None

            with (
                patch.object(drive, "active_sessions", lambda: set()),
                patch.object(drive, "completed", lambda run, active=None, baseline=False: False),
                patch.object(drive, "start_plans", lambda run, plans, link: None),
                patch.object(drive, "drive_user_test", lambda run, plan, key, active=None: False),
                patch.object(drive, "idle", lambda session, active=None: True),
                patch.object(drive, "pending_forms", lambda session: []),
                patch.object(drive, "new_output", new_output),
                patch.object(drive, "answer", lambda *args, **kwargs: True),
                patch.object(drive, "start_release", lambda run, plan, brief: started.append(plan)),
                patch.object(drive, "answer_releases", lambda run, plans, active=None: None),
                patch.object(drive, "release_finished", finished),
                patch.object(drive, "drive_hotfix", lambda run: "done"),
            ):
                result = drive.drive_parallel(DriverRun())
            return result, started, calls

        self.assertEqual(run_parallel("finished"), ("done", ["plan-a"], []))
        self.assertEqual(run_parallel("waiting"), ("stalled", [], ["plan plan-b"]))
        self.assertEqual(run_parallel("running"), ("stalled", [], []))

    def test_serial_half_skips_a_released_plan_without_answering_it(self):
        """Assert the serial driver skips a finished plan or one whose release session is recorded without answering it."""
        def finish_a(run, plan, active=None):
            return plan == "plan-a"

        def never(run, plan, active=None):
            return False

        for release_finished, release_session in ((finish_a, False), (never, True)):
            calls = []
            state = {"halted": False}

            class StubRun:
                project = {"plans": ["plan-a", "plan-b"], "integration": "main", "release_gate": "browser"}

                def __init__(self):
                    self.sessions = {"plan plan-a": "ses_a", "plan plan-b": "ses_b"}
                    if release_session:
                        self.sessions["release plan-a"] = "ses_release"

                def halted(self):
                    return state["halted"]

                def release_due(self, plan):
                    return False

                def archived(self, plan):
                    return False

                def wait(self):
                    state["halted"] = True

            def new_output(run, key, active=None):
                calls.append(key)
                return None

            with (
                patch.object(drive, "active_sessions", lambda: set()),
                patch.object(drive, "completed", lambda run, active=None, baseline=False: False),
                patch.object(drive, "start_plans", lambda run, plans, link: None),
                patch.object(drive, "drive_user_test", lambda run, plan, key, active=None: False),
                patch.object(drive, "pending_forms", lambda session: []),
                patch.object(drive, "new_output", new_output),
                patch.object(drive, "answer", lambda *args, **kwargs: True),
                patch.object(drive, "answer_releases", lambda run, plans, active=None: None),
                patch.object(drive, "release_finished", release_finished),
                patch.object(drive, "drive_hotfix", lambda run: "done"),
            ):
                self.assertEqual(drive.drive_serial(StubRun()), "stalled")
            self.assertNotIn("plan plan-a", calls)
            self.assertIn("plan plan-b", calls)

    def test_approval_reply_matches_the_session_kind(self):
        """Assert plan sessions get the plan approval while release and hotfix sessions get the plain approval."""
        self.assertIn("/user-test", drive.APPROVE)
        self.assertNotIn("/user-test", drive.APPROVE_SESSION)

        releases = []
        hotfix = []
        plan_answers = []

        class StubRun:
            def __init__(self):
                self.sessions = {"release plan-a": "ses_release", "hotfix": "ses_hotfix"}
                self.messages = {
                    "release plan-a": {"id": "m1", "text": "ready", "error": {}},
                    "hotfix": {"id": "m2", "text": "ready", "error": {}},
                }

            def archived(self, plan):
                return False

            def halted(self):
                return False

        run = StubRun()
        with (
            patch.object(drive, "new_output", lambda run, key, active=None: run.messages[key]),
            patch.object(drive, "answer", lambda run, key, text, message: releases.append((key, text)) or True),
        ):
            drive.answer_releases(run, ["plan-a"], set())
        self.assertEqual(releases, [("release plan-a", drive.APPROVE_SESSION)])

        with (
            patch.object(drive, "start_hotfix", lambda run: None),
            patch.object(drive, "active_sessions", lambda: set()),
            patch.object(drive, "new_output", lambda run, key, active=None: run.messages[key]),
            patch.object(drive, "answer", lambda run, key, text, message: hotfix.append((key, text)) or False),
        ):
            self.assertEqual(drive.drive_hotfix(run), "stalled")
        self.assertEqual(hotfix, [("hotfix", drive.APPROVE_SESSION)])

        state = {"halted": False}

        class PlanRun:
            project = {"plans": ["plan-a"], "integration": "main", "release_gate": "browser"}
            sessions = {"plan plan-a": "ses_a"}

            def halted(self):
                return state["halted"]

            def release_due(self, plan):
                return False

            def archived(self, plan):
                return False

            def wait(self):
                state["halted"] = True

        with (
            patch.object(drive, "active_sessions", lambda: set()),
            patch.object(drive, "completed", lambda run, active=None, baseline=False: False),
            patch.object(drive, "start_plans", lambda run, plans, link: None),
            patch.object(drive, "drive_user_test", lambda run, plan, key, active=None: False),
            patch.object(drive, "new_output", lambda run, key, active=None: {"id": "m", "text": "ready", "error": {}}),
            patch.object(drive, "answer", lambda run, key, text, message: plan_answers.append((key, text)) or True),
            patch.object(drive, "answer_releases", lambda run, plans, active=None: None),
            patch.object(drive, "release_finished", lambda run, plan, active=None: False),
        ):
            self.assertEqual(drive.drive_serial(PlanRun()), "stalled")
        self.assertEqual(plan_answers, [("plan plan-a", drive.APPROVE)])

    def test_stop_servers_stops_pair_servers_and_reports_a_remaining_listener(self):
        """Assert stop_servers stops a serve.py under the run root, keeps an outside server and names its answering port."""
        source = (
            "import http.server\n"
            "import sys\n\n"
            'port = int(sys.argv[sys.argv.index("--port") + 1])\n\n\n'
            "class Handler(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        self.send_response(200)\n"
            "        self.end_headers()\n"
            '        self.wfile.write(b"ok")\n\n'
            "    def log_message(self, *args):\n"
            "        pass\n\n\n"
            'http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()\n'
        )
        ports = []
        while len(ports) < 3:
            port = score.free_port()
            if port not in ports:
                ports.append(port)
        inner, outer, baseline = ports
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "pair"
            worktree = root / "parallel" / "plan-c"
            worktree.mkdir(parents=True)
            outside = Path(folder) / "outside"
            outside.mkdir()
            (worktree / "serve.py").write_text(source, encoding="utf-8")
            (outside / "serve.py").write_text(source, encoding="utf-8")
            processes = []
            try:
                inner_process = subprocess.Popen(
                    [sys.executable, "serve.py", "--port", str(inner)],
                    cwd=worktree,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                processes.append(inner_process)
                outer_process = subprocess.Popen(
                    [sys.executable, "serve.py", "--port", str(outer)],
                    cwd=outside,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                processes.append(outer_process)
                deadline = time.monotonic() + 10
                while set(run.answering_ports([inner, outer])) != {inner, outer}:
                    if time.monotonic() >= deadline:
                        self.fail("test servers did not start")
                    time.sleep(0.05)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    run.stop_servers(
                        root,
                        {
                            "test_kind": "browser",
                            "ports": {"serial": inner, "parallel": outer, "baseline": baseline},
                        },
                        ("serial", "parallel"),
                    )
                inner_process.wait(timeout=5)
                self.assertIsNotNone(inner_process.returncode)
                self.assertEqual(run.answering_ports([inner]), [])
                self.assertIsNone(outer_process.poll())
                self.assertEqual(run.answering_ports([outer]), [outer])
                self.assertIn(f"{root}: port {outer} still answers on 127.0.0.1", output.getvalue())
                self.assertNotIn(f"port {inner} still answers", output.getvalue())
                self.assertNotIn(f"could not stop serve.py PID {inner_process.pid}", output.getvalue())
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

    def test_browser_resume_checks_ports_like_new(self):
        """Assert a browser resume refuses an answering half port and drives the pair once the port is free."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            ports = []
            while len(ports) < 3:
                port = score.free_port()
                if port not in ports:
                    ports.append(port)
            serial_port, parallel_port, baseline_port = ports
            project = {
                "id": "physics",
                "prefix": "px",
                "model": "meta/muse-ember-1.1#low",
                "integration": "main",
                "plans": ["plan-a"],
                "test_kind": "browser",
                "ports": {"serial": serial_port, "parallel": parallel_port, "baseline": baseline_port},
                "seed": root / "seed",
                "runs": runs,
            }
            pair = runs / pair_name(1, project)
            pair.mkdir(parents=True)
            driven = []
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", serial_port))
                listener.listen(1)
                with (
                    patch.object(run, "settings", lambda project_id=None: project),
                    patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                    patch.object(run, "ensure_browser_dependencies", lambda: None),
                    patch.object(run, "drive_and_record", lambda pair, project=None: driven.append(pair)),
                ):
                    with self.assertRaises(SystemExit) as raised:
                        run.resume(1)
                self.assertIn(str(serial_port), str(raised.exception))
                self.assertIn("run 1 resumes", str(raised.exception))
                self.assertEqual(driven, [])
            with (
                patch.object(run, "settings", lambda project_id=None: project),
                patch.object(run, "recorded_runs", lambda seed, project=None: set()),
                patch.object(run, "ensure_browser_dependencies", lambda: None),
                patch.object(run, "drive_and_record", lambda pair, project=None: driven.append(pair)),
            ):
                run.resume(1)
            self.assertEqual(driven, [pair])

    def test_created_half_denies_shared_text_edits_and_writes_half_serve_config(self):
        """Assert a created half denies shared-text edits only, and creation writes the half serve address."""
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            half = base / "half"
            scratch = base / "scratch"
            denied = ["/elsewhere/plugins/coordinator"]
            with patch.object(run, "globally_loaded", lambda: set()):
                config = run.run_config(half, denied, scratch)
            fence = [
                {"action": "tool.use", "resource": f"edit:{run.WORKFLOW}/instructions/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/BUILDING/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/PLANNING/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/SUBAGENTS/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/TOOLS/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/PUBLISHING/*", "effect": "deny"},
                {"action": "tool.use", "resource": f"edit:{half}/AGENT-INSTRUCTIONS/README.md", "effect": "deny"},
            ]
            paid = [
                {"action": "tool.use", "resource": f"{tool}:*", "effect": "deny"}
                for tool in ("websearch", "webfetch", "generate_*")
            ]
            self.assertEqual(
                config["policies"],
                [{"action": "plugin.use", "resource": path, "effect": "deny"} for path in denied] + fence + paid,
            )
            for statement in fence:
                self.assertEqual(statement["action"], "tool.use")
                self.assertTrue(statement["resource"].startswith("edit:"))
                self.assertNotIn("AGENT-INSTRUCTIONS/PLANS/", statement["resource"])
                self.assertNotIn("AGENT-INSTRUCTIONS/LOCAL", statement["resource"])
                self.assertNotIn("USER-STORIES", statement["resource"])
            self.assertEqual(
                config["permissions"],
                [
                    {"action": "external_directory", "resource": "*", "effect": "deny"},
                    {"action": "external_directory", "resource": f"{half}/*", "effect": "allow"},
                    {"action": "external_directory", "resource": f"{run.WORKFLOW / 'instructions'}/*", "effect": "allow"},
                    {"action": "external_directory", "resource": f"{scratch}/*", "effect": "allow"},
                ],
            )

            browser_dir = base / "browser"
            browser_dir.mkdir()
            chromium = base / "chromium"
            chromium.write_text("stub\n", encoding="utf-8")

            class FakeResult:
                def __init__(self, returncode, stdout="", stderr=""):
                    self.returncode = returncode
                    self.stdout = stdout
                    self.stderr = stderr

            calls = []
            probe_results = []

            def fake_run(arguments, cwd=None, capture_output=None, text=None):
                calls.append((list(arguments), cwd))
                if arguments[0] == "node":
                    return probe_results.pop(0)
                if arguments[0] == "npm":
                    return FakeResult(0)
                return FakeResult(0)

            with patch.object(run, "BROWSER_PLUGIN", browser_dir), patch.object(run.subprocess, "run", fake_run):
                probe_results.append(FakeResult(0, str(chromium) + "\n"))
                run.ensure_browser_dependencies()
                self.assertEqual([call[0][0] for call in calls], ["node"])
                calls.clear()
                probe_results.extend([FakeResult(1, "", "module missing"), FakeResult(0, str(chromium) + "\n")])
                run.ensure_browser_dependencies()
                installs = [call for call in calls if call[0][0] in ("npm", "npx")]
                self.assertEqual(
                    [call[0] for call in installs],
                    [["npm", "install", "--no-package-lock"], ["npx", "playwright", "install", "chromium"]],
                )
                self.assertEqual([call[1] for call in installs], [browser_dir, browser_dir])
                calls.clear()
                probe_results.append(FakeResult(1, "", "module missing"))

                def failing_run(arguments, cwd=None, capture_output=None, text=None):
                    calls.append((list(arguments), cwd))
                    if arguments[0] == "node":
                        return FakeResult(1, "", "module missing")
                    return FakeResult(1, "", "install boom tail")

                with patch.object(run.subprocess, "run", failing_run):
                    with self.assertRaises(SystemExit) as raised:
                        run.ensure_browser_dependencies()
                self.assertIn("npm install --no-package-lock", str(raised.exception))
                self.assertIn("install boom tail", str(raised.exception))

            browser_project = {"test_kind": "browser", "ports": {"serial": 8911, "parallel": 8912, "baseline": 8913}}
            for half_name, expected_url in (
                ("serial", "http://127.0.0.1:8911/"),
                ("parallel", "http://127.0.0.1:8912/"),
            ):
                half_root = base / half_name
                user_test_path = half_root / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json"
                user_test_path.parent.mkdir(parents=True)
                user_test_path.write_text(
                    json.dumps({"base_url": "http://127.0.0.1:8911/"}, indent=2) + "\n", encoding="utf-8"
                )
                run.write_half_base_url(half_root, browser_project)
                self.assertEqual(json.loads(user_test_path.read_text(encoding="utf-8"))["base_url"], expected_url)
            cli_root = base / "cli-half"
            cli_path = cli_root / "AGENT-INSTRUCTIONS" / "LOCAL" / "user-test.json"
            cli_path.parent.mkdir(parents=True)
            cli_path.write_text(json.dumps({"base_url": "http://127.0.0.1:8911/"}, indent=2) + "\n", encoding="utf-8")
            cli_before = cli_path.read_bytes()
            run.write_half_base_url(cli_root, {"test_kind": "cli", "ports": None})
            self.assertEqual(cli_path.read_bytes(), cli_before)
            baseline_text = run.baseline_agents_text(
                browser_project, Path(__file__).resolve().parent / "baseline-physics" / "AGENTS.md"
            )
            self.assertIn("8913", baseline_text)
            self.assertNotIn("<baseline port>", baseline_text)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                bound_port = listener.getsockname()[1]
                with self.assertRaises(SystemExit):
                    run.check_ports([bound_port], "a test run")
            run.check_ports([bound_port], "a test run")

    def test_run_naming_round_trips(self):
        """Assert pair and baseline names parse back for both toys and foreign names parse to None."""
        self.assertEqual(
            parse_run_name(pair_name(9, RT_PROJECT, "deepseek-v4.1-flash"), REGISTRY),
            ("pair", "deepseek-v4.1-flash", 9, "raytracer"),
        )
        self.assertEqual(
            parse_run_name(baseline_name(1, RT_PROJECT, "deepseek-v4.1-flash"), REGISTRY),
            ("baseline", "deepseek-v4.1-flash", 1, "raytracer"),
        )
        nested = "commandcode/deepseek/deepseek-v4.1-flash#low"
        self.assertEqual(record.model_name(nested), "deepseek-v4.1-flash")
        self.assertEqual(
            parse_run_name(pair_name(3, RT_PROJECT, nested), REGISTRY),
            ("pair", "deepseek-v4.1-flash", 3, "raytracer"),
        )
        self.assertEqual(
            parse_run_name(baseline_name(1, RT_PROJECT, nested), REGISTRY),
            ("baseline", "deepseek-v4.1-flash", 1, "raytracer"),
        )
        self.assertEqual(
            parse_run_name(pair_name(2, PX_PROJECT), REGISTRY),
            ("pair", "muse-ember-1.1", 2, "physics"),
        )
        self.assertIsNone(parse_run_name("run009", REGISTRY))
        self.assertIsNone(parse_run_name("zz-deepseek-v4.1-flash-001", REGISTRY))

    def test_release_due_handles_conditional_mr_row(self):
        """Assert release_due is true without an MR row, false with one active and true with one done."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = root / "AGENT-INSTRUCTIONS" / "PLANS" / "plan-x"
            plan.mkdir(parents=True)
            table = plan / "full-plan.md"

            def write_table(mr_status):
                rows = [
                    "# Plan x",
                    "",
                    "| Phase | Title | Status | Gate | Depends on | Phase file | Exit | Move-on |",
                    "|---|---|---|---|---|---|---|---|",
                    "| SV | Closing survey | done | - | - | - | - | - |",
                ]
                if mr_status is not None:
                    rows.append(f"| MR | Merge resolution | {mr_status} | standard | SV | phases/MR-merge-resolution.md | - | - |")
                rows.append("| REL | Release | planned | - | SV | - | - | - |")
                table.write_text("\n".join(rows) + "\n", encoding="utf-8")

            write_table(None)
            self.assertTrue(drive.Run(root, RT_PROJECT).release_due("plan-x"))
            write_table("active")
            self.assertFalse(drive.Run(root, RT_PROJECT).release_due("plan-x"))
            write_table("done")
            self.assertTrue(drive.Run(root, RT_PROJECT).release_due("plan-x"))

    def test_salvage_archives_sessions_into_the_analysis_layout(self):
        """Assert salvage archives both halves' sessions and run data in the layout the analysis loader reads."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            model = "opencode-go/deepseek-v4.1-flash#low"
            name = pair_name(4, RT_PROJECT)
            runs = root / "runs"
            pair = runs / name
            database = root / "opencode.db"
            connection = sqlite3.connect(database)
            connection.execute("create table session_v2 (id text, directory text, time_created integer)")
            connection.executemany(
                "insert into session_v2 values (?, ?, ?)",
                [
                    ("ses_serial", str(pair / "serial"), 1000),
                    ("ses_parallel", str(pair / "parallel" / "plan-c"), 2000),
                    ("ses_other", str(root / "elsewhere"), 3000),
                ],
            )
            connection.commit()
            connection.close()
            tokens = {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 2, "write": 1}}

            def export_data(session_id, created, ended):
                return {
                    "info": {
                        "id": session_id,
                        "title": session_id,
                        "agent": "plan",
                        "model": {"providerID": "opencode-go", "id": "deepseek-v4.1-flash", "variant": "low"},
                        "tokens": dict(tokens, cache=dict(tokens["cache"])),
                        "time": {"created": created, "idle": ended},
                    },
                    "messages": [{"type": "user", "time": {"created": created}, "text": "Start."}],
                }

            texts = {
                "ses_serial": json.dumps(export_data("ses_serial", 1000, 5000)),
                "ses_parallel": json.dumps(export_data("ses_parallel", 2000, 6000)),
            }

            def forbidden_record(*args):
                raise AssertionError("a half without a project repository records no seed branches")

            raw = root / "raw"
            config = {
                **RT_PROJECT,
                "seed": root / "seed",
                "runs": runs,
                "public_repo": "https://example.org/repo",
                "denied": [],
                "branches": ["main", "plan-a", "plan-b", "plan-c"],
                "scratch": root / "scratch",
                "model": model,
                "auto_replies": 1,
            }
            with (
                patch.object(salvage, "export_session", lambda session_id: texts[session_id]),
                patch.object(salvage, "record_half", forbidden_record),
            ):
                salvage.salvage_run(4, database=database, raw=raw, config=config)
            self.assertEqual((raw / "sessions" / "serial" / "ses_serial.json").read_text(encoding="utf-8"), texts["ses_serial"])
            self.assertEqual(
                (raw / "sessions" / "parallel" / "ses_parallel.json").read_text(encoding="utf-8"), texts["ses_parallel"]
            )
            serial_data = json.loads((raw / name / "serial" / "run-data.json").read_text(encoding="utf-8"))
            parallel_data = json.loads((raw / name / "parallel" / "run-data.json").read_text(encoding="utf-8"))
            self.assertEqual([entry["id"] for entry in serial_data["sessions"]], ["ses_serial"])
            self.assertEqual((serial_data["started"], serial_data["ended"]), (1000, 5000))
            self.assertEqual([entry["id"] for entry in parallel_data["sessions"]], ["ses_parallel"])
            self.assertEqual((parallel_data["started"], parallel_data["ended"]), (2000, 6000))
            index = json.loads((raw / "sessions-index.json").read_text(encoding="utf-8"))
            self.assertEqual(
                {(entry["run"], entry["half"], entry["id"], entry["export"]) for entry in index},
                {
                    (name, "serial", "ses_serial", "sessions/serial/ses_serial.json"),
                    (name, "parallel", "ses_parallel", "sessions/parallel/ses_parallel.json"),
                },
            )
            analysis = Path(__file__).resolve().parent / "analysis" / "source.py"
            spec = importlib.util.spec_from_file_location("toy_salvage_analysis_source", analysis)
            source = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(source)
            self.assertEqual(source.archived_runs(raw, REGISTRY), {name: "exports"})
            source.RAW = raw
            loaded = source.load_run(name, REGISTRY)
            self.assertEqual(loaded["coverage"], "exports")
            self.assertEqual([entry["id"] for entry in loaded["halves"]["serial"]["sessions"]], ["ses_serial"])
            self.assertEqual([entry["id"] for entry in loaded["halves"]["parallel"]["sessions"]], ["ses_parallel"])

            for half in ("serial", "parallel"):
                (pair / half / "project.git").mkdir(parents=True)
                (pair / half / "AGENT-INSTRUCTIONS").mkdir(parents=True)
            recorded_halves = []
            with (
                patch.object(salvage, "export_session", lambda session_id: texts[session_id]),
                patch.object(
                    salvage,
                    "record_half",
                    lambda half_root, prefix, exports, config: recorded_halves.append(prefix),
                ),
            ):
                salvage.salvage_run(4, database=database, raw=raw, config=config)
            self.assertEqual(len(recorded_halves), 2)
            for half in ("serial", "parallel"):
                written = json.loads(
                    (pair / half / "AGENT-INSTRUCTIONS" / "run-data.json").read_text(encoding="utf-8")
                )
                self.assertEqual(written["completion"], {"status": "unknown"})

    def test_reconstruction_replays_calls_and_recovers_snapshot_bytes(self):
        """Assert reconstruction replays writes, edits and moves and recovers snapshot bytes by hash."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git = salvage.git
            seed = root / "seed"
            seed.mkdir()
            git("init", "-q", cwd=seed)
            git("config", "user.name", "Toy Test", cwd=seed)
            git("config", "user.email", "test@example.org", cwd=seed)
            (seed / "src").mkdir()
            (seed / "src" / "main.rs").write_text("seed line\n", encoding="utf-8")
            git("add", "-A", cwd=seed)
            with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "@1700000000 +0000", "GIT_COMMITTER_DATE": "@1700000000 +0000"}):
                git("commit", "-q", "-m", "Seed", cwd=seed)
            git("branch", "seed/main", cwd=seed)
            git("branch", "seed/workflow", cwd=seed)
            session_dir = root / "runs" / "rt-deepseek-v4.1-flash-004" / "serial" / "main"
            snapshot_repo = root / "snapshot" / "project1" / hashlib.sha1(str(session_dir).encode()).hexdigest()
            snap_work = root / "snapwork"
            snap_work.mkdir()
            git("init", "-q", cwd=snap_work)
            git("config", "user.name", "Toy Test", cwd=snap_work)
            git("config", "user.email", "test@example.org", cwd=snap_work)
            (snap_work / "src").mkdir()
            (snap_work / "src" / "main.rs").write_text("snapshot final\n", encoding="utf-8")
            (snap_work / "src" / "moved.txt").write_text("moved content\n", encoding="utf-8")
            (snap_work / "src" / "snapshot-only.txt").write_text("from snapshot\n", encoding="utf-8")
            git("add", "-A", cwd=snap_work)
            git("commit", "-q", "-m", "Snapshot", cwd=snap_work)
            snapshot_repo.parent.mkdir(parents=True)
            shutil.move(str(snap_work / ".git"), str(snapshot_repo))

            def tool_call(name, inputs, created):
                return {
                    "type": "assistant",
                    "time": {"created": created},
                    "content": [{"type": "tool", "name": name, "state": {"status": "completed", "input": inputs}}],
                }

            def entry(session_id, directory, project_id, messages):
                data = {"info": {"id": session_id, "time": {"created": 1800000000000}}, "messages": messages}
                return {
                    "key": f"session {session_id}",
                    "directory": directory,
                    "project_id": project_id,
                    "worktree": "main",
                    "text": json.dumps(data),
                    "data": data,
                }

            serial = entry(
                "ses_serial",
                session_dir,
                "project1",
                [
                    tool_call("write", {"path": "src/new.txt", "content": "moved content\n"}, 1800000000000),
                    tool_call(
                        "edit",
                        {"path": "src/main.rs", "oldString": "seed line\n", "newString": "replayed edit\n"},
                        1800000000001,
                    ),
                    tool_call("shell", {"command": "cd src && mv new.txt moved.txt"}, 1800000000002),
                ],
            )
            parallel_dir = root / "runs" / "rt-deepseek-v4.1-flash-004" / "parallel" / "main"
            parallel = entry(
                "ses_parallel",
                parallel_dir,
                None,
                [tool_call("write", {"path": "src/p.txt", "content": "parallel\n"}, 1800000000000)],
            )
            config = {
                **RT_PROJECT,
                "seed": seed,
                "branches": ["main", "plan-a", "plan-b", "plan-c"],
            }
            out = root / "out"
            report = salvage.reconstruct_run(
                "rt-deepseek-v4.1-flash-004",
                {"serial": [serial], "parallel": [parallel]},
                ["rt-deepseek-v4.1-flash-004", "run004"],
                config,
                out,
                snapshot_root=root / "snapshot",
            )
            reconstructed = out / "serial" / "main"
            self.assertEqual((reconstructed / "src" / "main.rs").read_text(encoding="utf-8"), "snapshot final\n")
            self.assertEqual((reconstructed / "src" / "moved.txt").read_text(encoding="utf-8"), "moved content\n")
            self.assertEqual((reconstructed / "src" / "snapshot-only.txt").read_text(encoding="utf-8"), "from snapshot\n")
            self.assertFalse((reconstructed / "src" / "new.txt").exists())
            self.assertEqual(report["serial"]["exact"], 3)
            self.assertEqual(report["serial"]["missing"], 0)
            self.assertEqual(report["serial"]["problems"], [])
            self.assertEqual((out / "parallel" / "main" / "src" / "p.txt").read_text(encoding="utf-8"), "parallel\n")

    def test_merged_passes_score_to_median_and_majority_values(self):
        """Assert three passes score through the median numeric value and the majority boolean value."""
        passes = [synthetic_pass(0, False), synthetic_pass(2, True), synthetic_pass(2, True)]
        rows = score.scores([synthetic_measured("synthetic/main")], {"synthetic/main": passes}, RAYTRACER_RUBRIC)
        self.assertEqual(
            rows,
            [("synthetic/main", "scored", {"requirements": 20.0, "code": 20.0, "tests": 1, "docs": 4.0, "hygiene": 10.0})],
        )

    def test_missing_pass_evidence_names_the_branch_and_item(self):
        """Assert a pass without evidence for an item stops scoring and names the branch and the item."""
        incomplete = synthetic_pass(2, True)
        del incomplete["evidence"]["diffuse_scatter"]
        passes = [synthetic_pass(0, False), incomplete]
        with self.assertRaises(SystemExit) as raised:
            score.scores([synthetic_measured("synthetic/main")], {"synthetic/main": passes}, RAYTRACER_RUBRIC)
        self.assertEqual(str(raised.exception), "synthetic/main pass verdict lacks evidence for diffuse_scatter")

    def test_read_png_decodes_a_one_pixel_png(self):
        """Assert a PNG with a stored stream decodes to its pixel bytes with no failed checks."""
        failed, decoded = score.read_png(synthetic_png())
        self.assertEqual(failed, [])
        self.assertEqual(decoded, (1, 1, b"\xff\x00\x00"))

    def test_read_png_returns_failed_checks_for_an_oversized_chunk(self):
        """Assert an oversized chunk length returns a failed check and no image."""
        data = bytearray(synthetic_png())
        struct.pack_into(">I", data, 8, 9999)
        failed, decoded = score.read_png(bytes(data))
        self.assertEqual(failed, ["truncated chunk"])
        self.assertIsNone(decoded)

    def test_scatter_spec_with_equal_bounds_fails_naming_the_spec(self):
        """Assert equal scatter bounds stop validation and name the spec title and axis."""
        spec = {
            "type": "scatter",
            "title": "Synthetic scatter",
            "desc": "A synthetic chart.",
            "x": {"label": "X", "min": 5, "max": 5, "step": 1},
            "y": {"label": "Y", "min": 0, "max": 10, "step": 1},
            "points": [],
        }
        with self.assertRaises(SystemExit) as raised:
            chart.validate_spec(spec)
        self.assertEqual(str(raised.exception), "'Synthetic scatter' (scatter): x axis max must exceed its min")

    def test_bars_spec_with_extra_series_fails_naming_the_spec(self):
        """Assert a bars spec beyond the drawn series count stops validation and names the spec title."""
        spec = {
            "type": "bars",
            "title": "Synthetic bars",
            "desc": "A synthetic chart.",
            "series": ["A", "B", "C", "D", "E", "F"],
            "axis": {"label": "Value", "max": 10, "step": 1},
            "rows": [],
        }
        with self.assertRaises(SystemExit) as raised:
            chart.validate_spec(spec)
        self.assertEqual(str(raised.exception), "'Synthetic bars' (bars): has 6 series, and at most 5 are drawn")

    def test_valid_bars_spec_draws_an_svg_file(self):
        """Assert main validates a valid bars spec and writes its SVG beside the data file."""
        spec = {
            "type": "bars",
            "title": "Synthetic bars",
            "desc": "A synthetic chart.",
            "series": ["Cost"],
            "axis": {"label": "Cost", "max": 10, "step": 5},
            "rows": [{"label": "One", "values": [3]}],
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "chart.json"
            path.write_text(json.dumps(spec) + "\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(chart.main([str(path)]), 0)
            target = path.with_suffix(".svg")
            self.assertTrue(target.is_file())
            svg = target.read_text(encoding="utf-8")
            self.assertIn("<svg", svg)
            self.assertIn("Synthetic bars", svg)
            self.assertTrue(svg.endswith("</svg>\n"))

    def test_highest_numbered_complete_pair_wins(self):
        """Assert the highest numbered run with both halves wins over a higher numbered run with one half."""
        runs = []
        for number in (999, 1000):
            for half in ("serial", "parallel"):
                branch = f"rt-synthetic-model-{number}/{half}/main"
                runs.append((f"rt-synthetic-model-{number} {half}", branch, "synthetic-ref"))
        runs.append(("rt-synthetic-model-1001 serial", "rt-synthetic-model-1001/serial/main", "synthetic-ref"))
        self.assertEqual(report.latest_pair(runs), "rt-synthetic-model-1000")

    def test_seed_runs_keeps_current_baseline_branch_refs(self):
        """Assert seed runs keep a toy run baseline branch, latest_pair counts halves only, and the runs table links only recorded halves."""
        with tempfile.TemporaryDirectory() as temporary:
            seed = Path(temporary) / "seed"
            seed.mkdir()
            record.git("init", "-q", cwd=seed)
            record.git("config", "user.email", "test@example.org", cwd=seed)
            record.git("config", "user.name", "Synthetic Test", cwd=seed)
            (seed / "file.txt").write_text("seed\n", encoding="utf-8")
            record.git("add", "file.txt", cwd=seed)
            record.git("commit", "-qm", "seed", cwd=seed)
            commit = record.git("rev-parse", "HEAD", cwd=seed).strip()
            for branch in (
                "px-muse-ember-1.1-001/baseline/main",
                "px-muse-ember-1.1-001/serial/main",
                "px-muse-ember-1.1-001/parallel/main",
                "px-muse-ember-1.1-002/baseline/main",
                "px-muse-ember-1.1-003/parallel/main",
            ):
                record.git("update-ref", f"refs/heads/{branch}", commit, cwd=seed)
            runs = report.seed_runs(seed, PX_PROJECT, REGISTRY)
            project = {**PX_PROJECT, "published_half": "parallel"}
            table = record.runs_table(seed, "https://example.org/physics", project, REGISTRY)
        self.assertEqual(runs[:2], [
            ("px-baseline-muse-ember-1.1-001", "px-muse-ember-1.1-001/baseline/main",
             "px-muse-ember-1.1-001/baseline/main:run-data.json"),
            ("px-baseline-muse-ember-1.1-002", "px-muse-ember-1.1-002/baseline/main",
             "px-muse-ember-1.1-002/baseline/main:run-data.json"),
        ])
        self.assertEqual(
            [label for label, _branch, _ref in runs[2:]],
            ["px-muse-ember-1.1-001 serial", "px-muse-ember-1.1-001 parallel", "px-muse-ember-1.1-003 parallel"],
        )
        self.assertEqual(report.latest_pair(runs), "px-muse-ember-1.1-001")
        self.assertIn(
            "| px-muse-ember-1.1-001 | "
            "[baseline](https://example.org/physics/tree/px-muse-ember-1.1-001/baseline/main), "
            "[serial](https://example.org/physics/tree/px-muse-ember-1.1-001/serial/main) and "
            "[parallel](https://example.org/physics/tree/px-muse-ember-1.1-001/parallel/main) | "
            "[README](https://example.org/physics/blob/px-muse-ember-1.1-001/parallel/main/README.md) |",
            table,
        )
        self.assertIn(
            "| px-muse-ember-1.1-002 | "
            "[baseline](https://example.org/physics/tree/px-muse-ember-1.1-002/baseline/main) and "
            "[px-muse-ember-1.1-002/main](https://example.org/physics/tree/px-muse-ember-1.1-002/main) | "
            "[README](https://example.org/physics/blob/px-muse-ember-1.1-002/main/README.md) |",
            table,
        )
        self.assertIn(
            "| px-muse-ember-1.1-003 | "
            "[parallel](https://example.org/physics/tree/px-muse-ember-1.1-003/parallel/main) | "
            "[README](https://example.org/physics/blob/px-muse-ember-1.1-003/parallel/main/README.md) |",
            table,
        )
        self.assertNotIn("px-muse-ember-1.1-003/serial/main", table)

    def test_owner_stops_on_a_parent_two_cycle(self):
        """Assert owner returns the starting session title on a parent two-cycle."""
        sessions = [
            {"id": "ses_a", "parent": "ses_b", "title": "Top A"},
            {"id": "ses_b", "parent": "ses_a", "title": "Top B"},
        ]
        self.assertEqual(report.owner({"sessions": sessions}, sessions[0]), "Top A")
        self.assertEqual(report.owner({"sessions": sessions}, sessions[1]), "Top B")

    def test_split_sections_rejects_a_duplicate_heading(self):
        """Assert a repeated section heading raises ProfileError naming the heading."""
        profile = load_profile()
        with self.assertRaises(profile.ProfileError) as raised:
            profile.split_sections("## Alpha\nfirst\n\n## Alpha\nsecond\n")
        self.assertEqual(str(raised.exception), 'duplicate section heading "Alpha"')

    def test_parse_probe_and_record_default_omitted_reasoning_to_zero(self):
        """Assert a probe token count without reasoning records zero reasoning tokens."""
        profile = load_profile()
        tokens = {"input": 10, "output": 3, "cache": {"read": 4, "write": 1}}
        stdout = (
            "\n".join(
                json.dumps(event)
                for event in [
                    {"type": "text", "sessionID": "ses_probe", "part": {"text": "OK"}},
                    {"type": "step_finish", "sessionID": "ses_probe", "part": {"tokens": tokens}},
                ]
            )
            + "\n"
        )
        session, parsed, wrong = profile.parse_probe(stdout)
        self.assertEqual((session, parsed, wrong), ("ses_probe", tokens, None))
        with patch.object(profile, "delete_session", lambda deleted: None):
            recorded = profile.record(session, parsed)
        self.assertEqual(
            recorded,
            {"input": 10, "cache_read": 4, "cache_write": 1, "output": 3, "reasoning": 0, "full_prompt": 15},
        )


    def test_projects_config_resolves_both_toys(self):
        """Assert the example projects file validates and resolves both toys, and names a mistyped key."""
        toy_dir = Path(__file__).resolve().parent
        raw_projects = json.loads((toy_dir / "projects.example.json").read_text(encoding="utf-8"))
        raw_global = json.loads((toy_dir / "toy.example.json").read_text(encoding="utf-8"))
        resolved = toy_settings.validate_projects(raw_projects, toy_dir / "projects.example.json")
        self.assertEqual(resolved["default"], "raytracer")
        raytracer = resolved["projects"]["raytracer"]
        self.assertEqual(raytracer["prefix"], "rt")
        self.assertEqual(raytracer["branches"], ["main", "plan-a", "plan-b", "plan-c"])
        self.assertEqual(raytracer["gate"], "cargo")
        physics = resolved["projects"]["physics"]
        self.assertEqual(physics["prefix"], "px")
        self.assertEqual(len(physics["plans"]), 5)
        self.assertEqual(physics["gate"], "browser")
        self.assertEqual(physics["ports"], {"serial": 8911, "parallel": 8912, "baseline": 8913})
        self.assertEqual(physics["locks"], ["fleet", "toy-physics-serve"])
        self.assertNotIn("machine_locks", physics)
        self.assertIsNone(raytracer["ports"])
        self.assertNotIn("machine_locks", raytracer)
        self.assertNotIn("publish_mode", physics)
        self.assertNotIn("publish_mode", raytracer)
        self.assertEqual(physics["public_readme"], toy_dir.parent / "toy" / "public-readme-physics.md")
        self.assertEqual(raytracer["public_readme"], toy_dir.parent / "toy" / "public-readme.md")
        self.assertEqual(raw_projects["projects"]["physics"]["rubric"], "toy/rubric-physics-v4.json")
        self.assertEqual(raw_projects["projects"]["physics"]["judge_prompt"], "toy/judge-prompt-physics-v4.md")
        self.assertEqual(raw_projects["projects"]["raytracer"]["rubric"], "toy/rubric-raytracer-v3.json")
        self.assertEqual(raw_projects["projects"]["raytracer"]["judge_prompt"], "toy/judge-prompt-raytracer-v3.md")
        physics_v3 = score.load_rubric(toy_dir / "rubric-physics-v3.json")
        self.assertEqual(physics_v3["version"], 3)
        self.assertEqual(
            physics_v3["weights"],
            {"requirements": 50, "code": 15, "tests": 10, "docs": 15, "hygiene": 10},
        )
        self.assertEqual(len(physics_v3["requirements"]["judged"]), 74)
        self.assertEqual(physics_v3["requirements"]["denominator"], 148)
        self.assertEqual(
            physics_v3["requirements"]["judged"][-3:],
            ["settle_penetration", "replay_identity", "step_time_stress"],
        )
        self.assertNotIn("headroom", physics_v3)
        self.assertEqual(
            (
                physics_v3["docs"]["facts_weight"],
                physics_v3["docs"]["topics_weight"],
                physics_v3["docs"]["assets_weight"],
                physics_v3["docs"]["visuals_weight"],
            ),
            (5, 2, 4, 4),
        )
        raytracer_v2 = score.load_rubric(toy_dir / "rubric-raytracer-v2.json")
        self.assertEqual(raytracer_v2["version"], 2)
        self.assertEqual(raytracer_v2["weights"], physics_v3["weights"])
        self.assertEqual(len(raytracer_v2["requirements"]["judged"]), 15)
        self.assertEqual(raytracer_v2["requirements"]["denominator"], 30)
        self.assertEqual(raytracer_v2["requirements"]["judged"][-1], "image_difference")
        self.assertNotIn("headroom", raytracer_v2)
        self.assertEqual(score.load_rubric(toy_dir / "rubric-physics.json")["version"], 2)
        self.assertEqual(score.load_rubric(toy_dir / "rubric-raytracer.json")["version"], 1)
        broken = copy.deepcopy(raw_projects)
        broken["projects"]["physics"]["gate"] = "bogus"
        with self.assertRaises(SystemExit) as raised:
            toy_settings.validate_projects(broken, toy_dir / "projects.example.json")
        self.assertIn("projects.physics.gate", str(raised.exception))
        broken_ports = copy.deepcopy(raw_projects)
        broken_ports["projects"]["physics"]["ports"] = {"serial": 8911, "parallel": 8912, "baseline": 8911}
        with self.assertRaises(SystemExit) as raised:
            toy_settings.validate_projects(broken_ports, toy_dir / "projects.example.json")
        self.assertIn("projects.physics.ports", str(raised.exception))
        for public_readme in (None, ""):
            broken_readme = copy.deepcopy(raw_projects)
            broken_readme["projects"]["physics"]["public_readme"] = public_readme
            with self.assertRaises(SystemExit) as raised:
                toy_settings.validate_projects(broken_readme, toy_dir / "projects.example.json")
            self.assertIn("projects.physics.public_readme", str(raised.exception))
        broken_missing = copy.deepcopy(raw_projects)
        del broken_missing["projects"]["physics"]["public_readme"]
        with self.assertRaises(SystemExit) as raised:
            toy_settings.validate_projects(broken_missing, toy_dir / "projects.example.json")
        self.assertIn("projects.physics.public_readme", str(raised.exception))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "toy.json").write_text(json.dumps(raw_global), encoding="utf-8")
            (root / "projects.json").write_text(json.dumps(raw_projects), encoding="utf-8")
            with (
                patch.object(toy_settings, "SETTINGS", root / "toy.json"),
                patch.object(toy_settings, "PROJECTS", root / "projects.json"),
            ):
                default = toy_settings.settings()
                self.assertEqual(default["prefix"], "rt")
                self.assertEqual(default["branches"], ["main", "plan-a", "plan-b", "plan-c"])
                merged_physics = toy_settings.settings("physics")
                self.assertEqual(merged_physics["prefix"], "px")
                self.assertEqual(merged_physics["gate"], "browser")
                self.assertEqual(merged_physics["auto_replies"], raw_global["auto_replies"])

    def test_physics_helper_parses_full_driver_output_and_tails_check(self):
        """Assert the physics helper parses the full driver JSON while trimming printed check output."""

        class Result:
            def __init__(self, returncode, stdout, stderr):
                self.returncode = returncode
                self.stdout = stdout
                self.stderr = stderr

        class Server:
            def __init__(self):
                self.terminated = False
                self.waited = False

            def terminate(self):
                self.terminated = True

            def wait(self, timeout=None):
                self.waited = True
                return 0

            def kill(self):
                pass

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "tree"
            out = root / "out"
            tree.mkdir()
            long_text = "scene " + "x" * (judge_live.OUTPUT_TAIL + 500)
            click_entry = {"label": "Stress", "found": True, "shot": "stress"}
            driver_output = json.dumps({
                "pages": {
                    "960x540": {
                        "settled": {"text": long_text, "hud": [], "controls": []},
                        "shots": {"settled": str(out / "desktop-settled.png")},
                    }
                },
                "clicks": [click_entry],
                "errors": [],
            })
            check_stdout = "a" * (judge_live.OUTPUT_TAIL + 200) + "ok\n"
            check_stderr = "b" * (judge_live.OUTPUT_TAIL + 200) + "warn\n"
            server = Server()

            def fake_run(command, cwd, timeout, env=None, **options):
                if "check.mjs" in command:
                    return Result(0, check_stdout, check_stderr)
                return Result(0, driver_output, "")

            with (
                patch.object(judge_live.subprocess, "run", fake_run),
                patch.object(judge_live.subprocess, "Popen", lambda *args, **kwargs: server),
                patch.object(judge_live, "root_answers", lambda url: True),
                patch.object(judge_live, "free_port", lambda: 43210),
            ):
                printed = io.StringIO()
                with contextlib.redirect_stdout(printed):
                    status = judge_live.physics(
                        tree,
                        out,
                        [{"label": "Stress", "wait": 0, "shot": "stress", "phone": False}],
                    )
            evidence = json.loads(printed.getvalue())
            self.assertEqual(status, 0)
            self.assertEqual(evidence["text"], long_text)
            self.assertEqual(evidence["clicks"], [click_entry])
            self.assertLessEqual(len(evidence["check"]["stdout"]), judge_live.OUTPUT_TAIL)
            self.assertTrue(evidence["check"]["stdout"].endswith("ok\n"))
            self.assertLessEqual(len(evidence["check"]["stderr"]), judge_live.OUTPUT_TAIL)
            self.assertTrue(evidence["check"]["stderr"].endswith("warn\n"))
            self.assertEqual(evidence["check"]["status"], 0)
            self.assertTrue(server.terminated)
            self.assertTrue(server.waited)

    def test_raytracer_render_entries_keep_fixed_keys_and_trim_output(self):
        """Assert raytracer render entries carry only fixed keys, trim output and drop an error key."""
        outputs = [
            {"status": 0, "stdout": "a" * (judge_live.OUTPUT_TAIL + 50) + "ok\n",
             "stderr": "b" * (judge_live.OUTPUT_TAIL + 50) + "warn\n"},
            {"status": None, "timed_out": True, "stdout": "c" * (judge_live.OUTPUT_TAIL + 50) + "late\n",
             "stderr": "d" * (judge_live.OUTPUT_TAIL + 50) + "err\n"},
            {"status": None, "error": "synthetic spawn failure", "stdout": "", "stderr": ""},
            {"status": 0, "stdout": "", "stderr": ""},
        ]
        renders = iter(outputs)

        def fake_run(command, cwd, timeout, env=None):
            if "--output" not in command:
                return {"status": 0, "stdout": "", "stderr": ""}
            return next(renders)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "tree"
            out = root / "out"
            tree.mkdir()
            with (
                patch.object(judge_live, "cargo_directory", lambda: str(root / "cargo")),
                patch.object(judge_live, "run_command", fake_run),
            ):
                printed = io.StringIO()
                with contextlib.redirect_stdout(printed):
                    status = judge_live.raytracer(tree, out)
            evidence = json.loads(printed.getvalue())
            self.assertEqual(status, 0)
            first = evidence["renders"]["400x200-16"]
            self.assertEqual(set(first), {"path", "status", "stdout", "stderr"})
            self.assertEqual(first["status"], 0)
            self.assertEqual(first["path"], str(out / "400x200-16.png"))
            self.assertEqual(len(first["stdout"]), judge_live.OUTPUT_TAIL)
            self.assertTrue(first["stdout"].endswith("ok\n"))
            self.assertEqual(len(first["stderr"]), judge_live.OUTPUT_TAIL)
            self.assertTrue(first["stderr"].endswith("warn\n"))
            second = evidence["renders"]["400x200-64"]
            self.assertEqual(set(second), {"path", "status", "stdout", "stderr", "timed_out"})
            self.assertIsNone(second["status"])
            self.assertTrue(second["timed_out"])
            self.assertTrue(second["stdout"].endswith("late\n"))
            self.assertTrue(second["stderr"].endswith("err\n"))
            self.assertNotIn("error", second)
            third = evidence["renders"]["200x100-16"]
            self.assertEqual(set(third), {"path", "status", "stdout", "stderr"})
            self.assertIsNone(third["status"])
            self.assertEqual(third["stdout"], "")
            self.assertEqual(third["stderr"], "")
            self.assertNotIn("error", third)
            self.assertNotIn("timed_out", third)

    def test_physics_measurements_score_full_marks_with_anchor_delta(self):
        """Assert a synthetic browser measurement scores full marks and total prints the anchor delta."""
        def measured(branch):
            return {
                "branch": branch,
                "toy": "physics",
                "gate_kind": "browser",
                "gate": {"serve": True, "trace": True, "page": True},
                "static": {
                    "forbidden": {
                        "math_random": False,
                        "external_assets": False,
                        "absolute_asset_paths": False,
                    },
                    "module_headers": [1, 1],
                    "stray_files": [],
                    "requirements_diff": "",
                    "plan_ids": [],
                    "broken_links": [],
                    "svg_text_fit": {},
                    "pages": [],
                },
                "probes": {
                    "trace": {"status": 0, "stdout": "ok"},
                    "page_desktop": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                    "page_phone": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                    "default_image": None,
                },
            }

        def full_pass():
            verdict = {
                "requirements": {name: 2 for name in PHYSICS_RUBRIC["requirements"]["judged"]},
                "code": {name: 2 for name in PHYSICS_RUBRIC["code"]["judged"]},
                "tests": {name: True for name in PHYSICS_RUBRIC["tests"]["behaviours"]},
                "facts": {name: 1 for name in PHYSICS_RUBRIC["docs"]["facts"]},
                "topics": {name: 1 for name in PHYSICS_RUBRIC["docs"]["topics"]},
                "visuals": {name: 2 for name in PHYSICS_RUBRIC["docs"]["visuals"]},
                "wording_tests": 0,
            }
            items = []
            for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
                items.extend(verdict[section])
            items.append("wording_tests")
            verdict["evidence"] = {name: f"evidence for {name}" for name in items}
            return verdict

        anchor = "px-baseline-muse-ember-1.1-001/main"
        pair = "px-muse-ember-1.1-001/parallel/main"
        entries = [measured(anchor), measured(pair)]
        judged = {anchor: full_pass(), pair: full_pass()}
        full = {"requirements": 40.0, "code": 20.0, "tests": 10, "docs": 20.0, "hygiene": 10.0}
        self.assertEqual(
            score.scores(entries, judged, PHYSICS_RUBRIC),
            [(anchor, "scored", full), (pair, "scored", full)],
        )
        text = score.total(entries, judged, PHYSICS_RUBRIC, anchor)
        self.assertIn(f"Delta against anchor {anchor}", text)
        self.assertIn("+0.0", text)

    def test_rubric_v3_scores_every_requirement_and_measure(self):
        """Assert a full physics v3 pass scores every requirement and measure, and an edited specification scores hygiene 2 or 0."""
        rubric = score.load_rubric(Path(__file__).resolve().parent / "rubric-physics-v3.json")
        branch = "px-muse-ember-1.1-099/main"
        entry = {
            "branch": branch,
            "toy": "physics",
            "gate_kind": "browser",
            "gate": {"serve": True, "trace": True, "page": True},
            "static": {
                "forbidden": {
                    "math_random": False,
                    "external_assets": False,
                    "absolute_asset_paths": False,
                },
                "module_headers": [1, 1],
                "stray_files": [],
                "requirements_diff": "",
                "plan_ids": [],
                "broken_links": [],
                "svg_text_fit": {},
                "pages": [],
            },
            "probes": {
                "trace": {"status": 0, "stdout": "ok"},
                "page_desktop": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                "page_phone": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                "default_image": None,
                "screenshots": {},
            },
        }
        verdict = {
            "requirements": {name: 2 for name in rubric["requirements"]["judged"]},
            "code": {name: 2 for name in rubric["code"]["judged"]},
            "tests": {name: True for name in rubric["tests"]["behaviours"]},
            "facts": {name: 1 for name in rubric["docs"]["facts"]},
            "topics": {name: 1 for name in rubric["docs"]["topics"]},
            "visuals": {name: 2 for name in rubric["docs"]["visuals"]},
            "wording_tests": 0,
        }
        items = []
        for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
            items.extend(verdict[section])
        items.append("wording_tests")
        verdict["evidence"] = {name: f"evidence for {name}" for name in items}
        rows = score.scores([entry], {branch: verdict}, rubric)
        self.assertEqual(
            rows,
            [(branch, "scored", {
                "requirements": 50.0, "code": 15.0,
                "tests": 10.0, "docs": 15.0, "hygiene": 10.0,
            })],
        )
        self.assertEqual(sum(rows[0][2].values()), 100.0)
        edited = copy.deepcopy(entry)
        edited["static"]["requirements_diff"] = "an edited specification"
        for kept, expected in ((2, 10.0), (0, 6.7)):
            edited_verdict = copy.deepcopy(verdict)
            edited_verdict["hygiene"] = {"specification_kept": kept}
            edited_verdict["evidence"]["specification_kept"] = "requirements.diff keeps every meaning" if kept else "requirements.diff changes a meaning"
            edited_rows = score.scores([edited], {branch: edited_verdict}, rubric)
            self.assertEqual(round(edited_rows[0][2]["hygiene"], 1), expected)

    def test_paired_passes_score_to_median_part_deltas(self):
        """Assert paired passes score absolute rows and median in-session part deltas, and refusals name branch, role, part and anchor."""
        rubric = score.load_rubric(Path(__file__).resolve().parent / "rubric-raytracer-v3.json")
        anchor_branch = "anchor/main"
        run_branch = "run/main"

        def verdict(single_paths):
            result = {
                "requirements": {name: 2 for name in rubric["requirements"]["judged"]},
                "code": {"single_paths": single_paths, "fail_loudly": 4, "modules": 4},
                "tests": {name: 2 for name in rubric["tests"]["behaviours"]},
                "wording_tests": 0,
                "facts": {name: 1 for name in rubric["docs"]["facts"]},
                "topics": {name: 1 for name in rubric["docs"]["topics"]},
                "visuals": {name: 2 for name in rubric["docs"]["visuals"]},
            }
            items = []
            for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
                items.extend(result[section])
            items.append("wording_tests")
            result["evidence"] = {name: f"evidence for {name}" for name in items}
            return result

        entries = [synthetic_measured(anchor_branch), synthetic_measured(run_branch)]
        passes = [
            {"anchor": verdict(0), "run": verdict(0)},
            {"anchor": verdict(0), "run": verdict(4)},
            {"anchor": verdict(4), "run": verdict(4)},
        ]
        judged = {run_branch: passes}
        rows = score.scores(entries, judged, rubric, anchor_branch)
        self.assertEqual(
            rows,
            [
                (anchor_branch, "scored", {"requirements": 40.0, "code": 15.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}),
                (run_branch, "scored", {"requirements": 40.0, "code": 20.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}),
            ],
        )
        deltas = score.paired_deltas(entries, judged, rubric, anchor_branch)
        self.assertEqual(
            deltas,
            {run_branch: {"parts": {"requirements": 0.0, "code": 0.0, "tests": 0.0, "docs": 0.0, "hygiene": 0.0}, "total": 0.0}},
        )
        text = score.total(entries, judged, rubric, anchor_branch)
        self.assertIn(f"| {run_branch} | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |", text)
        self.assertIn(f"| {anchor_branch} | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |", text)
        missing_part = copy.deepcopy(judged)
        del missing_part[run_branch][0]["run"]["facts"]
        with self.assertRaises(SystemExit) as raised:
            score.paired_deltas(entries, missing_part, rubric, anchor_branch)
        message = str(raised.exception)
        self.assertIn(run_branch, message)
        self.assertIn("run", message)
        self.assertIn("facts", message)
        with self.assertRaises(SystemExit) as raised:
            score.paired_deltas(entries, {run_branch: passes[:2]}, rubric, anchor_branch)
        self.assertIn(run_branch, str(raised.exception))
        with self.assertRaises(SystemExit) as raised:
            score.paired_deltas([entries[1]], judged, rubric, anchor_branch)
        self.assertIn(anchor_branch, str(raised.exception))

    def test_paired_export_writes_anchor_and_run_trees_with_key(self):
        """Assert paired export writes anchor and run trees with the seed specification, renders, screens, diff and pair key outside the folder."""
        import subprocess

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed = root / "seed"
            seed.mkdir()

            def git(*args):
                subprocess.run(["git", *args], cwd=seed, check=True, capture_output=True, text=True)

            git("init", "-q")
            git("config", "user.email", "test@example.org")
            git("config", "user.name", "Synthetic Test")
            (seed / "docs").mkdir()
            (seed / "docs" / "requirements.md").write_text("seed specification\n", encoding="utf-8")
            (seed / "file.txt").write_text("seed\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "seed")
            git("branch", "seed/main")
            anchor_branch = "anchor-branch"
            run_branch = "run-branch"
            git("checkout", "-q", "-b", anchor_branch)
            (seed / "docs" / "requirements.md").write_text("anchor edited specification\n", encoding="utf-8")
            (seed / "file.txt").write_text("anchor\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "anchor")
            git("checkout", "-q", "seed/main")
            git("checkout", "-q", "-b", run_branch)
            (seed / "docs" / "requirements.md").write_text("run edited specification\n", encoding="utf-8")
            (seed / "file.txt").write_text("run\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "run")
            image = root / "default.png"
            image.write_bytes(b"default image")
            shot = root / "desktop-load.png"
            shot.write_bytes(b"desktop load image")
            measured = [
                {
                    "branch": anchor_branch,
                    "probes": {"default_image": str(image), "screenshots": {"desktop-load": str(shot)}},
                    "static": {"requirements_diff": "anchor diff\n"},
                },
                {
                    "branch": run_branch,
                    "probes": {"default_image": str(image), "screenshots": {"desktop-load": str(shot)}},
                    "static": {"requirements_diff": "run diff\n"},
                },
            ]
            measured_path = root / "measured.json"
            measured_path.write_text(json.dumps(measured), encoding="utf-8")
            folder = root / "trees"
            with contextlib.redirect_stdout(io.StringIO()):
                score.export(seed, measured_path, folder, anchor_branch, [run_branch], "main")
            anchor_tree = folder / "pair-1" / "A"
            run_tree = folder / "pair-1" / "B"
            self.assertEqual((anchor_tree / "docs" / "requirements.md").read_text(encoding="utf-8"), "seed specification\n")
            self.assertEqual((run_tree / "docs" / "requirements.md").read_text(encoding="utf-8"), "seed specification\n")
            self.assertEqual((anchor_tree / "file.txt").read_text(encoding="utf-8"), "anchor\n")
            self.assertEqual((run_tree / "file.txt").read_text(encoding="utf-8"), "run\n")
            self.assertEqual((anchor_tree / "render.png").read_bytes(), b"default image")
            self.assertEqual((run_tree / "render.png").read_bytes(), b"default image")
            self.assertEqual((anchor_tree / "screens" / "desktop-load.png").read_bytes(), b"desktop load image")
            self.assertEqual((run_tree / "screens" / "desktop-load.png").read_bytes(), b"desktop load image")
            self.assertEqual((anchor_tree / "requirements.diff").read_text(encoding="utf-8"), "anchor diff\n")
            self.assertEqual((run_tree / "requirements.diff").read_text(encoding="utf-8"), "run diff\n")
            key = json.loads((root / "trees-key.json").read_text(encoding="utf-8"))
            self.assertEqual(key, {"anchor": anchor_branch, "pairs": {"pair-1": run_branch}})
            self.assertEqual(list(folder.rglob("*-key.json")), [])
            with self.assertRaises(SystemExit) as raised:
                score.export(seed, measured_path, folder, anchor_branch, [run_branch], "main")
            self.assertIn("already exists", str(raised.exception))

    def test_orphan_branch_uses_integration_tip_specification(self):
        """Assert an orphan branch's requirements diff and exported specification use the seed integration tip as their base."""
        import subprocess

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed = root / "seed"
            seed.mkdir()

            def git(*args):
                subprocess.run(["git", *args], cwd=seed, check=True, capture_output=True, text=True)

            git("init", "-q")
            git("config", "user.email", "test@example.org")
            git("config", "user.name", "Synthetic Test")
            (seed / "docs").mkdir()
            (seed / "docs" / "requirements.md").write_text("seed specification\n", encoding="utf-8")
            (seed / "file.txt").write_text("seed\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "seed")
            git("branch", "seed/main")
            orphan = "orphan-run"
            git("checkout", "-q", "--orphan", orphan)
            (seed / "docs" / "requirements.md").write_text("branch edited specification\n", encoding="utf-8")
            (seed / "file.txt").write_text("branch\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "orphan run")
            files = ["docs/requirements.md", "file.txt"]
            static = score.static_common(seed, files, root / "scratch", False, "main")
            self.assertIn("-seed specification", static["requirements_diff"])
            self.assertIn("+branch edited specification", static["requirements_diff"])
            tree = root / "tree"
            score.write_tree(seed, orphan, tree, None, "main")
            self.assertEqual((tree / "docs" / "requirements.md").read_text(encoding="utf-8"), "seed specification\n")
            self.assertEqual((tree / "file.txt").read_text(encoding="utf-8"), "branch\n")

    def test_browser_static_scan_checks_code_files_for_plan_ids(self):
        """Assert the browser static scan reports plan ids in HTML, JS and CSS files."""
        import subprocess

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "tree"
            tree.mkdir()

            def git(*args):
                subprocess.run(["git", *args], cwd=tree, check=True, capture_output=True, text=True)

            git("init", "-q")
            git("config", "user.email", "test@example.org")
            git("config", "user.name", "Synthetic Test")
            (tree / "docs").mkdir()
            (tree / "docs" / "requirements.md").write_text("spec\n", encoding="utf-8")
            (tree / "js").mkdir()
            (tree / "index.html").write_text("<p>phase A1</p>\n", encoding="utf-8")
            (tree / "style.css").write_text("/* resolution phase */\n", encoding="utf-8")
            (tree / "js" / "main.js").write_text("// plan-a module\n// header\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "seed")
            git("branch", "seed/main")
            static = score.static_browser(tree, score.tracked(tree), root / "scratch", "main")
            found = tuple(static["plan_ids"])
            self.assertTrue(any("index.html" in item for item in found), found)
            self.assertTrue(any("style.css" in item for item in found), found)
            self.assertTrue(any("js/main.js" in item for item in found), found)

    def test_page_counter_parsing_accepts_attribute_order_and_whitespace(self):
        """Assert counter_value parses counters with attributes in any order and whitespace around the number."""
        html = (
            '<span class="hud" id="counter-tick"> 12 </span>'
            "<span id='counter-bodies' class=\"hud\" data-x='1'>\n 7</span>"
        )
        self.assertEqual(score.counter_value(html, "counter-tick"), 12)
        self.assertEqual(score.counter_value(html, "counter-bodies"), 7)
        self.assertIsNone(score.counter_value(html, "counter-missing"))

    def test_report_charts_resolves_the_default_anchor_for_paired_scores(self):
        """Assert charts resolves the default anchor for paired judged scores and writes every chart file."""
        import subprocess

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed = root / "seed"
            seed.mkdir()

            def git(*args):
                subprocess.run(["git", *args], cwd=seed, check=True, capture_output=True, text=True)

            git("init", "-q")
            git("config", "user.email", "test@example.org")
            git("config", "user.name", "Synthetic Test")
            run_data = {
                "started": 0,
                "ended": 1000,
                "sessions": [],
                "events": [],
                "completion": {"status": "complete"},
            }
            (seed / "run-data.json").write_text(json.dumps(run_data), encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "seed")
            git("branch", "seed/main")
            git("branch", "rt-model-001/baseline/main")
            for half in ("serial", "parallel"):
                git("checkout", "-q", "seed/main")
                git("checkout", "-q", "-b", f"rt-model-001/{half}/workflow")
                instructions = seed / "AGENT-INSTRUCTIONS"
                instructions.mkdir(exist_ok=True)
                (instructions / "run-data.json").write_text(json.dumps(run_data), encoding="utf-8")
                git("add", "-A")
                git("commit", "-qm", f"{half} workflow")
                git("branch", f"rt-model-001/{half}/main")
            toy_dir = Path(__file__).resolve().parent
            project = {
                "id": "raytracer",
                "prefix": "rt",
                "model": "prov/model#low",
                "integration": "main",
                "plans": ["plan-a"],
                "seed": seed,
                "rubric": toy_dir / "rubric-raytracer-v3.json",
            }
            measured_path = root / "measured.json"
            measured_path.write_text("[]\n", encoding="utf-8")
            paired_pass = {"anchor": {"requirements": {"1": 2}}, "run": {"requirements": {"1": 2}}}
            judged_path = root / "judged.json"
            judged_path.write_text(
                json.dumps({"rt-model-001/parallel/main": [paired_pass, paired_pass, paired_pass]}),
                encoding="utf-8",
            )
            captured = {}

            def fake_scores(_measured, _judged, _rubric, anchor=None):
                captured["anchor"] = anchor
                parts = {"requirements": 40.0, "code": 20.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}
                return [
                    ("rt-model-001/baseline/main", "scored", parts),
                    ("rt-model-001/parallel/main", "scored", parts),
                ]

            folder = root / "charts"
            with (
                patch.object(report, "projects", lambda: {"projects": {"raytracer": project}}),
                patch.object(score, "scores", fake_scores),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                report.charts(folder, measured_path, judged_path, project, None)
            self.assertEqual(captured["anchor"], "rt-model-001/baseline/main")
            for name in (
                "points-lost.json",
                "cost-and-quality.json",
                "run-costs.json",
                "rt-model-001-timeline.json",
                "rt-model-001-cost-by-owner.json",
            ):
                self.assertTrue((folder / name).is_file(), name)

    def test_rubric_v4_and_v3_full_passes_score_full_marks(self):
        """Assert full passes under physics version 4 and raytracer version 3 score 40, 20, 15, 15 and 10 for a total of 100."""
        toy_dir = Path(__file__).resolve().parent
        physics_rubric = score.load_rubric(toy_dir / "rubric-physics-v4.json")
        raytracer_rubric = score.load_rubric(toy_dir / "rubric-raytracer-v3.json")
        self.assertEqual(physics_rubric["version"], 4)
        self.assertEqual(raytracer_rubric["version"], 3)
        expected = {"requirements": 40.0, "code": 20.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}

        def full_pass(rubric):
            verdict = {
                "requirements": {name: 2 for name in rubric["requirements"]["judged"]},
                "code": {name: 4 for name in rubric["code"]["judged"]},
                "tests": {name: 2 for name in rubric["tests"]["behaviours"]},
                "wording_tests": 0,
                "facts": {name: 1 for name in rubric["docs"]["facts"]},
                "topics": {name: 1 for name in rubric["docs"]["topics"]},
                "visuals": {name: 2 for name in rubric["docs"]["visuals"]},
            }
            items = []
            for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
                items.extend(verdict[section])
            items.append("wording_tests")
            verdict["evidence"] = {name: f"evidence for {name}" for name in items}
            return verdict

        raytracer_branch = "synthetic/main"
        rows = score.scores(
            [synthetic_measured(raytracer_branch)],
            {raytracer_branch: full_pass(raytracer_rubric)},
            raytracer_rubric,
        )
        self.assertEqual(rows, [(raytracer_branch, "scored", expected)])
        self.assertEqual(sum(rows[0][2].values()), 100.0)
        physics_branch = "px-synthetic/main"
        physics_entry = {
            "branch": physics_branch,
            "toy": "physics",
            "gate_kind": "browser",
            "gate": {"serve": True, "trace": True, "page": True},
            "static": {
                "forbidden": {"math_random": False, "external_assets": False, "absolute_asset_paths": False},
                "module_headers": [1, 1],
                "stray_files": [],
                "requirements_diff": "",
                "plan_ids": [],
                "broken_links": [],
                "svg_text_fit": {},
                "pages": [],
            },
            "probes": {
                "trace": {"status": 0, "stdout": "ok"},
                "page_desktop": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                "page_phone": {"status": 0, "clean": True, "tick": 120, "bodies": 7, "console_lines": []},
                "default_image": None,
                "screenshots": {},
            },
        }
        rows = score.scores([physics_entry], {physics_branch: full_pass(physics_rubric)}, physics_rubric)
        self.assertEqual(rows, [(physics_branch, "scored", expected)])
        self.assertEqual(sum(rows[0][2].values()), 100.0)


if __name__ == "__main__":
    unittest.main()
