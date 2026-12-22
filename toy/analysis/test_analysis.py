"""Test the boundary, child-wait, quality, normalized replay and validation rules on synthetic
session records."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import source
import build
import normalize

REGISTRY = {
    "raytracer": {"id": "raytracer", "prefix": "rt", "model": "opencode-go/deepseek-v4.1-flash#low"},
    "physics": {"id": "physics", "prefix": "px", "model": "meta/muse-ember-1.1#low"},
}
MODEL = {"providerID": "opencode-go", "id": "deepseek-v4.1-flash", "variant": "low"}
ZERO_INFO_TOKENS = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
ZERO_TOKENS = {"uncached_read": 0, "cached_read": 0, "uncached_write": 0, "cached_write": 0}


def record(session_id, parent, created, ended, messages):
    """Return one unified session record with zero tokens and the toy model."""
    return {
        "id": session_id,
        "parent": parent,
        "role": "plan",
        "created": created,
        "ended": ended,
        "tokens": dict(ZERO_TOKENS),
        "cost": None,
        "model": dict(MODEL),
        "info": {"id": session_id, "model": dict(MODEL), "tokens": {**ZERO_INFO_TOKENS, "cache": {"read": 0, "write": 0}}},
        "messages": messages,
    }


class AnalysisTest(unittest.TestCase):
    """The synthetic-fixture checks of the analysis layer."""

    def test_boundary_drops_later_messages(self):
        """Assert the boundary drops a whole record and the messages past it in kept records."""
        first = record("first", None, 100, 900, [
            {"type": "user", "time": {"created": 100}},
            {"type": "assistant", "time": {"created": 200}},
            {"type": "assistant", "time": {"created": 1500}},
        ])
        second = record("second", None, 2000, 2100, [
            {"type": "user", "time": {"created": 2000}},
        ])
        kept, dropped = source.apply_boundary([first, second], 1000)
        self.assertEqual([item["id"] for item in kept], ["first"])
        self.assertEqual([message["time"]["created"] for message in kept[0]["messages"]], [100, 200])
        self.assertEqual(dropped, {"sessions": 1, "messages": 1})
        self.assertEqual(len(first["messages"]), 3)

    def test_child_wait_is_not_model_time(self):
        """Assert child time outside generation counts as child wait and generation as model time."""
        parent = record("parent", None, 0, 10000, [
            {"type": "assistant", "time": {"created": 0, "firstToken": 1000, "completed": 3000}, "content": []},
        ])
        child = record("child", "parent", 4000, 7000, [])
        by_id = {item["id"]: item for item in (parent, child)}
        measures = normalize.session_measures(parent, by_id)
        self.assertEqual(measures["model_ms"], 2000)
        self.assertEqual(measures["child_wait_ms"], 3000)

    def test_validation_rejects_dataset_faults(self):
        """Assert faults for a token mismatch, missing quality, missing normalized time and a missing archive dataset."""
        def session(session_id, parent, normalized):
            return {
                "id": session_id, "parent": parent, "role": "plan",
                "owner": session_id if parent is None else parent,
                "created": 0, "ended": 10, "wall_ms": 10, "model_ms": 0, "tool_ms": 0,
                "child_wait_ms": 0, "other_ms": 10, "normalized_ms": normalized,
                "tokens": dict(ZERO_TOKENS), "cost": 0.0,
            }

        def measures(normalized=0):
            return {
                "started": 0,
                "ended": 10000,
                "tokens": dict(ZERO_TOKENS),
                "cost": 0.0,
                "time": {"normalized_ms": normalized},
                "by_owner": {
                    "s1": {"sessions": 1, "tokens": dict(ZERO_TOKENS), "cost": 0.0, "model_ms": 0, "role": "plan"}
                },
            }

        def dataset():
            return {
                "schema_version": 1,
                "run": "rt-deepseek-v4.1-flash-008",
                "coverage": "exports",
                "halves": {
                    "serial": {"measures": measures(), "sessions": [session("s1", None, 0)]},
                    "parallel": {
                        "measures": {
                            "started": 0,
                            "ended": 10,
                            "tokens": dict(ZERO_TOKENS),
                            "cost": 0.0,
                            "time": {"normalized_ms": 0},
                            "by_owner": {},
                        },
                        "sessions": [],
                    },
                },
                "quality": {"available": True, "branches": {}, "details": {}},
            }

        run_data = {
            "serial": {
                "started": 0, "ended": 10000,
                "sessions": [{"id": "s1", "parent": None, "created": 0, "ended": 10,
                              "tokens": dict(ZERO_TOKENS), "cost": 0.0}],
            },
            "parallel": {"started": 0, "ended": 10, "sessions": []},
        }
        self.assertEqual(build.validate_dataset(dataset(), run_data), [])

        boundary_run_data = {
            **run_data,
            "serial": {
                **run_data["serial"],
                "sessions": run_data["serial"]["sessions"] + [
                    {"id": "s2", "parent": None, "created": 20000, "ended": 20010,
                     "tokens": {**ZERO_TOKENS, "uncached_read": 5}, "cost": 1.0}
                ],
            },
        }
        self.assertEqual(build.validate_dataset(dataset(), boundary_run_data), [])

        token_fault = dataset()
        token_fault["halves"]["serial"]["measures"]["tokens"]["uncached_read"] = 999
        faults = build.validate_dataset(token_fault, run_data)
        self.assertTrue(any(fault.startswith("token-totals") for fault in faults), faults)

        quality_fault = dataset()
        del quality_fault["quality"]
        faults = build.validate_dataset(quality_fault, run_data)
        self.assertTrue(any(fault.startswith("quality:") for fault in faults), faults)

        normalized_fault = dataset()
        del normalized_fault["halves"]["serial"]["measures"]["time"]["normalized_ms"]
        faults = build.validate_dataset(normalized_fault, run_data)
        self.assertTrue(any(fault.startswith("normalized-time:") for fault in faults), faults)

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "analysis"
            output.mkdir(parents=True)
            (output / "rt-deepseek-v4.1-flash-008.json").write_text(
                json.dumps(dataset()), encoding="utf-8"
            )
            with (
                patch.object(build, "OUTPUT", output),
                patch.object(
                    build.source,
                    "archived_runs",
                    lambda registry=None: {
                        "rt-deepseek-v4.1-flash-008": "exports",
                        "rt-deepseek-v4.1-flash-009": "exports",
                    },
                ),
                patch.object(build.source, "load_run_data", lambda run_id, registry: run_data),
            ):
                faults = build.validate(REGISTRY)
            self.assertIn(
                "missing-dataset: archived run rt-deepseek-v4.1-flash-009 has no dataset file",
                faults,
            )


    def test_baseline_run_loads_as_its_own_dataset(self):
        """Assert a baseline archive loads with one baseline half and names toy, condition and model in quality details."""
        run_id = "px-baseline-muse-ember-1.1-001"
        with tempfile.TemporaryDirectory() as temporary:
            raw = Path(temporary) / "raw"
            baseline_folder = raw / run_id / "baseline"
            baseline_folder.mkdir(parents=True)
            run_data = {
                "started": 1000,
                "ended": 5000,
                "sessions": [{
                    "id": "ses_base", "parent": None, "role": "baseline", "title": "Baseline",
                    "created": 1000, "ended": 5000,
                    "tokens": {"uncached_read": 100, "cached_read": 5, "uncached_write": 10, "cached_write": 2},
                    "cost": 0.00821,
                }],
                "events": [],
            }
            (baseline_folder / "run-data.json").write_text(json.dumps(run_data), encoding="utf-8")
            export = {
                "info": {
                    "id": "ses_base", "parentID": None, "agent": "baseline", "title": "Baseline",
                    "model": {"providerID": "meta", "id": "muse-ember-1.1", "variant": "low"},
                    "tokens": {"input": 100, "output": 8, "reasoning": 2, "cache": {"read": 5, "write": 2}},
                    "time": {"created": 1000, "idle": 5000},
                },
                "messages": [{"type": "assistant", "time": {"created": 1000, "completed": 2000}, "content": []}],
            }
            export_path = raw / "sessions" / "baseline" / "ses_base.json"
            export_path.parent.mkdir(parents=True)
            export_path.write_text(json.dumps(export), encoding="utf-8")
            (raw / "sessions-index.json").write_text(json.dumps([
                {"run": run_id, "half": "baseline", "id": "ses_base", "export": "sessions/baseline/ses_base.json"}
            ]), encoding="utf-8")
            original_raw = source.RAW
            source.RAW = raw
            try:
                loaded = source.load_run(run_id, REGISTRY)
                self.assertEqual(list(loaded["halves"]), ["baseline"])
                self.assertEqual(loaded["toy"], "physics")
                parts = {"requirements": 40.0, "code": 20.0, "tests": 10.0, "docs": 20.0, "hygiene": 10.0}
                branch = "px-muse-ember-1.1-001/baseline/main"
                dataset = build.build_dataset(run_id, [(branch, "scored", parts)], REGISTRY)
            finally:
                source.RAW = original_raw
            self.assertEqual(dataset["toy"], "physics")
            self.assertEqual(set(dataset["quality"]["branches"]), {branch})
            details = dataset["quality"]["details"][branch]
            self.assertEqual(details["toy"], "physics")
            self.assertEqual(details["condition"], "baseline")
            self.assertEqual(details["model"], "muse-ember-1.1")
            self.assertEqual(details["total"], 100.0)
            pair_branch = "px-muse-ember-1.1-001/parallel/main"
            pair_parts = {"requirements": 30.0, "code": 20.0, "tests": 10.0, "docs": 20.0, "hygiene": 10.0}
            quality = build.quality_for(
                "px-muse-ember-1.1-001",
                [(pair_branch, "scored", pair_parts), (branch, "scored", parts)],
                REGISTRY,
                anchor_branch=branch,
            )
            self.assertEqual(set(quality["branches"]), {pair_branch})
            self.assertEqual(set(quality["details"]), {pair_branch})
            pair_details = quality["details"][pair_branch]
            self.assertEqual(pair_details["anchor"], branch)
            self.assertEqual(pair_details["delta_total"], -10.0)

    def test_quality_records_the_rubric_version_and_paired_deltas(self):
        """Assert the quality section carries the rubric version when given and paired deltas record rounded values."""
        branch = "px-muse-ember-1.1-001/parallel/main"
        rows = [(branch, "scored", {"requirements": 50.0, "code": 15.0})]
        versioned = build.quality_for("px-muse-ember-1.1-001", rows, REGISTRY, rubric_version=3)
        self.assertEqual(versioned["rubric_version"], 3)
        plain = build.quality_for("px-muse-ember-1.1-001", rows, REGISTRY)
        self.assertNotIn("rubric_version", plain)
        anchor_branch = "px-muse-ember-1.1-001/baseline/main"
        anchor_parts = {"requirements": 40.0, "code": 20.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}
        run_parts = {"requirements": 40.0, "code": 20.0, "tests": 15.0, "docs": 15.0, "hygiene": 10.0}
        paired = {
            branch: {
                "parts": {"requirements": 10.04, "code": -1.24, "tests": 0.06, "docs": 2.0, "hygiene": 0.0},
                "total": 10.86,
            }
        }
        paired_quality = build.quality_for(
            "px-muse-ember-1.1-001",
            [(branch, "scored", run_parts), (anchor_branch, "scored", anchor_parts)],
            REGISTRY,
            anchor_branch=anchor_branch,
            rubric_version=4,
            paired=paired,
        )
        self.assertEqual(paired_quality["rubric_version"], 4)
        details = paired_quality["details"][branch]
        self.assertEqual(details["anchor"], anchor_branch)
        self.assertEqual(details["delta_total"], 10.9)
        self.assertEqual(
            details["delta_parts"],
            {"requirements": 10.0, "code": -1.2, "tests": 0.1, "docs": 2.0, "hygiene": 0.0},
        )


    def test_normalized_time_reprices_generation_and_keeps_tool_time(self):
        """Assert that replay prices write tokens at 100 tokens per second, keeps tool time, and drops provider waits and retry gaps."""
        session = record("ses_timed", None, 0, 100000, [
            {"type": "user", "time": {"created": 1000}},
            {
                "type": "assistant",
                "time": {"created": 1000, "firstToken": 11000, "completed": 12000},
                "tokens": {"output": 30, "reasoning": 10},
                "content": [{
                    "type": "tool", "name": "shell",
                    "time": {"created": 12000, "ran": 12000, "completed": 12500},
                    "state": {"status": "completed", "metadata": {}},
                }],
            },
            {
                "type": "assistant", "finish": "error", "error": {"type": "provider"},
                "retry": {"attempt": 1, "at": 60000},
                "time": {"created": 20000, "completed": 20500}, "content": [],
            },
            {
                "type": "assistant",
                "time": {"created": 70000, "firstToken": 80000, "streamed": 80500, "completed": 81000},
                "tokens": {"output": 20, "reasoning": 0}, "content": [],
            },
        ])
        half_ms, by_session = normalize.normalized_times([session], "px-timer-001", "serial")
        expected = round((30 + 10 + 20) * 1000 / 100) + 500
        self.assertEqual(expected, 1100)
        self.assertEqual(half_ms, expected)
        self.assertEqual(by_session, {"ses_timed": expected})

    def test_normalized_time_recurses_children_and_preserves_overlap(self):
        """Assert replay follows nested children and foreground waits, keeps overlapping work parallel, and links a failed resumed spawn by its input session."""
        def tool(name, created, ran, completed, session_id=None):
            metadata = {"sessionID": session_id} if session_id is not None else {}
            return {
                "type": "tool", "name": name,
                "time": {"created": created, "ran": ran, "completed": completed},
                "state": {"status": "completed", "metadata": metadata},
            }

        parent = record("parent", None, 0, 100000, [
            {
                "type": "assistant",
                "time": {"created": 0, "firstToken": 0, "completed": 1000},
                "tokens": {"output": 10, "reasoning": 0},
                "content": [tool("subagent", 1000, 1000, 1500, "child")],
            },
            {
                "type": "assistant",
                "time": {"created": 2000, "firstToken": 2000, "completed": 3000},
                "tokens": {"output": 30, "reasoning": 0}, "content": [],
            },
            {
                "type": "assistant",
                "time": {"created": 10000, "firstToken": 10000, "completed": 11000},
                "tokens": {"output": 20, "reasoning": 0}, "content": [],
            },
            {
                "type": "assistant",
                "time": {"created": 11000, "firstToken": 11000, "completed": 12000},
                "tokens": {"output": 5, "reasoning": 0},
                "content": [tool("subagent_foreground", 12000, 12000, 90000, "fgtask")],
            },
            {
                "type": "assistant",
                "time": {"created": 95000, "firstToken": 95000, "completed": 96000},
                "tokens": {"output": 10, "reasoning": 0}, "content": [],
            },
        ])
        child = record("child", "parent", 1500, 7000, [
            {
                "type": "assistant",
                "time": {"created": 2000, "firstToken": 2000, "completed": 3000},
                "tokens": {"output": 20, "reasoning": 0},
                "content": [tool("phase_subagent", 3000, 3000, 3500, "grand")],
            },
            {
                "type": "assistant",
                "time": {"created": 6000, "firstToken": 6000, "completed": 7000},
                "tokens": {"output": 10, "reasoning": 0}, "content": [],
            },
        ])
        grand = record("grand", "child", 3500, 4600, [
            {
                "type": "assistant",
                "time": {"created": 4000, "firstToken": 4000, "completed": 4500},
                "tokens": {"output": 15, "reasoning": 0},
                "content": [tool("shell", 4500, 4500, 4600)],
            },
        ])
        foreground = record("fgtask", "parent", 12000, 14100, [
            {
                "type": "assistant",
                "time": {"created": 13000, "firstToken": 13000, "completed": 14000},
                "tokens": {"output": 40, "reasoning": 0},
                "content": [tool("shell", 14000, 14000, 14100)],
            },
        ])
        half_ms, by_session = normalize.normalized_times(
            [parent, child, grand, foreground], "px-nested-001", "serial"
        )
        self.assertEqual(half_ms, 2600)
        self.assertEqual(by_session, {"parent": 2600, "child": 1050, "grand": 250, "fgtask": 500})

        error_tool = {
            "type": "tool", "name": "subagent_foreground",
            "time": {"created": 5000, "ran": 5000, "completed": 6000},
            "state": {"status": "error", "input": {"sessionID": "kid"}},
        }
        resumed_parent = record("parent", None, 0, 9000, [
            {
                "type": "assistant",
                "time": {"created": 0, "firstToken": 0, "completed": 1000},
                "tokens": {"output": 10, "reasoning": 0},
                "content": [tool("subagent_foreground", 1000, 1000, 1500, "kid")],
            },
            {
                "type": "assistant",
                "time": {"created": 2000, "firstToken": 2000, "completed": 3000},
                "tokens": {"output": 20, "reasoning": 0}, "content": [],
            },
            {
                "type": "assistant",
                "time": {"created": 4000, "firstToken": 4000, "completed": 5000},
                "tokens": {"output": 10, "reasoning": 0}, "content": [error_tool],
            },
            {
                "type": "assistant",
                "time": {"created": 7000, "firstToken": 7000, "completed": 8000},
                "tokens": {"output": 10, "reasoning": 0}, "content": [],
            },
        ])
        resumed_child = record("kid", "parent", 1100, 6700, [
            {
                "type": "assistant",
                "time": {"created": 1100, "firstToken": 1100, "completed": 1600},
                "tokens": {"output": 10, "reasoning": 0}, "content": [],
            },
            {
                "type": "assistant",
                "time": {"created": 6100, "firstToken": 6100, "completed": 6600},
                "tokens": {"output": 10, "reasoning": 0}, "content": [],
            },
        ])
        half_ms, by_session = normalize.normalized_times(
            [resumed_parent, resumed_child], "px-resumed-001", "serial"
        )
        self.assertEqual(half_ms, 700)
        self.assertEqual(by_session, {"parent": 700, "kid": 200})

    def test_archived_runs_excludes_a_run_with_an_invalidated_marker(self):
        """Assert archived_runs omits a run folder holding an invalidated marker and keeps the unmarked run."""
        with tempfile.TemporaryDirectory() as temporary:
            raw = Path(temporary) / "raw"
            for run_id, marked in (
                ("px-muse-ember-1.1-001", True),
                ("px-muse-ember-1.1-002", False),
            ):
                for half in ("serial", "parallel"):
                    folder = raw / run_id / half
                    folder.mkdir(parents=True)
                    (folder / "run-data.json").write_text("{}", encoding="utf-8")
                if marked:
                    (raw / run_id / "invalidated.json").write_text(
                        json.dumps({"run": run_id, "reason": "harness bug"}), encoding="utf-8"
                    )
            self.assertEqual(
                source.archived_runs(raw, REGISTRY),
                {"px-muse-ember-1.1-002": "run-data"},
            )


if __name__ == "__main__":
    unittest.main()
