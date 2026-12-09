"""Test the boundary, child-wait and validation rules on synthetic session records."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build
import normalize
import source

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
    """Hold the three synthetic-fixture checks of the analysis layer."""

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

    def test_validation_rejects_token_mismatch(self):
        """Assert a token total that disagrees with run data draws a token-totals fault."""
        session = {
            "id": "s1", "parent": None, "role": "plan", "owner": "s1",
            "created": 0, "ended": 10, "wall_ms": 10, "model_ms": 0, "tool_ms": 0,
            "child_wait_ms": 0, "other_ms": 10, "normalized_ms": None,
            "tokens": dict(ZERO_TOKENS), "cost": 0.0,
        }
        measures = {
            "tokens": {**ZERO_TOKENS, "uncached_read": 999},
            "cost": 0.0,
            "by_owner": {"s1": {"sessions": 1, "tokens": dict(ZERO_TOKENS), "cost": 0.0, "model_ms": 0, "role": "plan"}},
        }
        empty_measures = {"tokens": dict(ZERO_TOKENS), "cost": 0.0, "by_owner": {}}
        dataset = {
            "schema_version": 1,
            "run": "rt-deepseek-v4.1-flash-008",
            "coverage": "exports",
            "halves": {
                "serial": {"measures": measures, "sessions": [session]},
                "parallel": {"measures": empty_measures, "sessions": []},
            },
        }
        run_data = {
            "serial": {
                "started": 0, "ended": 10000,
                "sessions": [{"id": "s1", "parent": None, "created": 0, "ended": 10,
                              "tokens": {**ZERO_TOKENS, "uncached_read": 1}, "cost": 0.0}],
            },
            "parallel": {"started": 0, "ended": 10, "sessions": []},
        }
        faults = build.validate_dataset(dataset, run_data)
        self.assertTrue(any(fault.startswith("token-totals") for fault in faults), faults)


if __name__ == "__main__":
    unittest.main()
