"""Test discard stops and the resume refusal on synthetic run folders."""

import importlib.util
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import drive
import run
import service
from record import baseline_name, model_name, pair_name, parse_run_name

SESSION = "ses_synthetic"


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
            settings = {"runs": runs, "seed": root / "seed"}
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
                patch.object(run, "settings", lambda: settings),
                patch.object(run, "recorded_runs", lambda seed: set()),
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
            settings = {"runs": runs, "seed": root / "seed"}
            interrupted = []
            with (
                patch.object(run, "settings", lambda: settings),
                patch.object(run, "recorded_runs", lambda seed: set()),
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
            settings = {"runs": runs, "seed": root / "seed"}
            interrupted = []
            collections = {"count": 0}

            def fake_sessions(directory):
                # The first pass collects once per root for the snapshot and holds no session.
                collections["count"] += 1
                return [{"id": SESSION}] if collections["count"] > 2 else []

            def fake_active():
                return set() if SESSION in interrupted else {SESSION}

            with (
                patch.object(run, "settings", lambda: settings),
                patch.object(run, "recorded_runs", lambda seed: set()),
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
        """Assert resume refuses while the runs folder holds another pair and starts no drive."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            (runs / "rt-deepseek-v4.1-flash-003").mkdir(parents=True)
            (runs / "rt-deepseek-v4.1-flash-004" / "serial").mkdir(parents=True)
            (runs / "rt-deepseek-v4.1-flash-004" / "parallel").mkdir(parents=True)
            settings = {"runs": runs, "seed": root / "seed"}
            driven = []
            with (
                patch.object(run, "settings", lambda: settings),
                patch.object(run, "recorded_runs", lambda seed: set()),
                patch.object(run, "drive_and_record", driven.append),
            ):
                with self.assertRaises(SystemExit):
                    run.resume(4)
            self.assertEqual(driven, [])

    def test_archive_pair_refuses_a_run_less_index_entry(self):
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
            with patch.object(run, "RAW", raw):
                with self.assertRaises(SystemExit) as raised:
                    run.archive_pair(pair, {"serial": [], "parallel": []})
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

    def test_external_form_field_stalls_the_pair(self):
        """Assert an external-field form stalls through new_output without spending a reply."""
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

    def test_user_test_writing_stalls_past_the_start_wait(self):
        """Assert the writing stage stalls once its start wait passes with no writer."""
        stalls = []
        lookups = []

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return {
                    "stage": "writing",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                }

            def set_user_test_stage(self, plan, stage, since=None, seen=None):
                return None

            def user_test_writer(self, plan):
                lookups.append(plan)
                return None

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        self.assertTrue(drive.drive_user_test(StubRun(), "plan-a", "plan plan-a"))
        self.assertEqual(lookups, ["plan-a"])
        self.assertEqual(stalls, [("plan plan-a", "", "the user test suite writer did not finish")])

    def test_user_test_writing_with_busy_writer_does_not_stall_past_the_start_wait(self):
        """Assert a busy writer past the start wait keeps the writing stage handled with no stall."""
        stalls = []
        stage_changes = []

        class StubRun:
            sessions = {"plan plan-a": "ses_plan"}

            def user_test_due(self, plan):
                return True

            def user_test_stage(self, plan):
                return {
                    "stage": "writing",
                    "since": time.time() - drive.USER_TEST_START_WAIT - 1,
                    "seen": False,
                }

            def set_user_test_stage(self, plan, stage, since=None, seen=None):
                stage_changes.append((plan, stage))

            def user_test_writer(self, plan):
                return {"id": "ses_writer"}

            def stall(self, key, message, reason):
                stalls.append((key, message, reason))

        with patch.object(drive, "idle", lambda session, active=None: session != "ses_writer"):
            self.assertTrue(drive.drive_user_test(StubRun(), "plan-a", "plan plan-a"))
        self.assertEqual(stalls, [])
        self.assertEqual(stage_changes, [])

    def test_run_naming_round_trips(self):
        """Assert pair and baseline names parse back and foreign names parse to None."""
        self.assertEqual(model_name(), "deepseek-v4.1-flash")
        self.assertEqual(parse_run_name(pair_name(9, "deepseek-v4.1-flash")), ("pair", "deepseek-v4.1-flash", 9))
        self.assertEqual(parse_run_name(baseline_name(1, "deepseek-v4.1-flash")), ("baseline", "deepseek-v4.1-flash", 1))
        self.assertIsNone(parse_run_name("run009"))
        self.assertIsNone(parse_run_name("px-deepseek-v4.1-flash-001"))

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
            self.assertTrue(drive.Run(root).release_due("plan-x"))
            write_table("active")
            self.assertFalse(drive.Run(root).release_due("plan-x"))
            write_table("done")
            self.assertTrue(drive.Run(root).release_due("plan-x"))


if __name__ == "__main__":
    unittest.main()
