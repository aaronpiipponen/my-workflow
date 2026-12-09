"""Test discard stops and the resume refusal on synthetic run folders."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run

SESSION = "ses_synthetic"


class HarnessTest(unittest.TestCase):
    """Hold the three synthetic discard and resume checks."""

    def test_discard_interrupts_waits_and_deletes(self):
        """Assert discard interrupts a busy pair session, writes both markers and deletes the folder."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            pair = runs / "run004"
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
            pair = runs / "run004"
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

    def test_resume_refuses_while_another_pair_exists(self):
        """Assert resume refuses while the runs folder holds another pair and starts no drive."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / "runs"
            (runs / "run003").mkdir(parents=True)
            (runs / "run004" / "serial").mkdir(parents=True)
            (runs / "run004" / "parallel").mkdir(parents=True)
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


if __name__ == "__main__":
    unittest.main()
