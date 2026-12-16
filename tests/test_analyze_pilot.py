"""analyze_pilot.py first-decision classes and courses (rules in PREDICTIONS_pilot4b.md 分析方式; round 15)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "v2.4" / "takeover"))
import analyze_pilot as A  # noqa: E402


def ep(task, turns, status, success):
    ev = [{"event": "start", "task": {"id": task}}]
    for k, (call, res) in enumerate(turns, 1):
        ev.append({"event": "contract_error", "turn": k} if call is None else {"event": "turn", "turn": k, "call": call,
                                                                                "result": res})
        ev.append({"event": "decision", "latency_s": 1.0, "ttft_s": 0.1})
    ev.append({"event": "summary", "status": status, "success": success, "turns": len(turns), "wall_s": 20.0})
    d = tempfile.mkdtemp()
    p = Path(d) / f"{task}_t0.jsonl"
    p.write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return A.episode(p)


FIND = ({"tool": "find", "args": {"label": "x"}}, {"objects": []})


class Classes(unittest.TestCase):
    def test_skip_find_then_corrected(self):
        r = ep("info-desk", [({"tool": "go_to", "args": {"id": "information desk"}}, {"error": "UNKNOWN_ID"}), FIND],
               "DONE", True)
        self.assertEqual((r["first_class"], r["course"]), ("skip_find", "corrected"))

    def test_relation_missing_wrong_object_and_stuck(self):
        no_near = ({"tool": "find", "args": {"label": "sofa"}}, {"objects": []})
        r = ep("N1", [no_near], "DONE", False)
        self.assertEqual((r["first_class"], r["course"], r["false_success"]), ("relation_missing", "wrong_object", True))
        r = ep("N4", [({"tool": "find", "args": {"label": "plant", "near": None}}, {"objects": []})], "STUCK", False)
        self.assertEqual((r["first_class"], r["course"], r["false_success"]), ("relation_missing", "stuck", False))
        bad_ref = ({"tool": "find", "args": {"label": "sofa", "near": "coffee table"}}, {"error": "UNKNOWN_ID_OR_LABEL"})
        self.assertEqual(ep("N3", [bad_ref], "DONE", True)["first_class"], "relation_missing")

    def test_near_on_main_task_is_ok_and_invalid_first(self):
        self.assertEqual(ep("sofa-behind", [FIND], "DONE", True)["first_class"], "ok")
        self.assertEqual(ep("info-desk", [(None, None), FIND], "DONE", True)["first_class"], "invalid")


if __name__ == "__main__":
    unittest.main()
