"""4B simulation pilot (round 15, user approval 2026-12-16): per-run check and run script."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "experiments" / "v2.4" / "takeover"), str(ROOT / "experiments" / "v2.3")]
import check_pilot  # noqa: E402
import check_run  # noqa: E402
from tests.test_run_v23 import _run  # noqa: E402

LLM4B = {"endpoint": "http://127.0.0.1:8002/v1", "model": "Qwen/Qwen3.5-4B"}


def pilot_run(tmp, part="nk", llm=None, status="DONE", strategy="S1g"):
    d = _run(tmp, part=part, agent={"llm": llm if llm is not None else dict(LLM4B), "strategy": strategy,
                                    "find_ref": "instruction" if strategy != "S0" else "current"})
    if status != "DONE":
        f = sorted(d.glob("*_t0.jsonl"))[0]
        ev = [json.loads(x) for x in f.read_text().splitlines()]
        ev[-1]["status"] = status
        f.write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return d


class CheckPilot(unittest.TestCase):
    def test_good_pilot_run_passes_without_latency_control(self):
        for part in ("nk", "m1"):
            with tempfile.TemporaryDirectory() as t:
                self.assertEqual(check_pilot.problems(pilot_run(t, part), "S1g-v2.2", part, env={}), [])
            with tempfile.TemporaryDirectory() as t:
                self.assertEqual(check_pilot.problems(pilot_run(t, part, strategy="S0"), "S0", part, env={}), [])

    def test_contract_error_is_an_outcome_llm_error_is_not(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(check_pilot.problems(pilot_run(t, status="CONTRACT_ERROR"), "S1g-v2.2", "nk", env={}), [])
        with tempfile.TemporaryDirectory() as t:
            p = check_pilot.problems(pilot_run(t, status="LLM_ERROR"), "S1g-v2.2", "nk", env={})
            self.assertTrue(any("LLM_ERROR" in x for x in p))

    def test_latency_control_wrong_model_or_endpoint_fail(self):
        with tempfile.TemporaryDirectory() as t:
            p = check_pilot.problems(pilot_run(t, llm={**LLM4B, "latency_control": {"target_s": 1.0}}), "S1g-v2.2",
                                     "nk", env={})
            self.assertTrue(any("latency control on" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            p = check_pilot.problems(pilot_run(t, llm={"endpoint": "http://127.0.0.1:8001/v1",
                                                       "model": "Qwen/Qwen4-35B-A3B-FP8"}), "S1g-v2.2", "nk", env={})
            self.assertTrue(any("model" in x for x in p) and any("endpoint" in x for x in p))

    def test_check_run_reports_missing_latency_control_instead_of_crashing(self):
        """Round 15 fix in experiments/v2.3/check_run.py: a manifest without latency_control used to raise KeyError."""
        with tempfile.TemporaryDirectory() as t:
            p = check_run.problems(pilot_run(t), "S1g-v2.2", 4.0, "nk", env={})
            self.assertIn("target latency", p)

    def test_run_script_uses_4b_without_latency_control_and_v23_settings(self):
        src = (ROOT / "experiments/v2.4/takeover/run_pilot4b.sh").read_text()
        for s in ("--endpoint http://127.0.0.1:8002/v1", "--model Qwen/Qwen3.5-4B", "--vllm-container navagent-4b",
                  "--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick",
                  "--approach-sort path-binned --approach-retry 2", '[S1g-v2.2]="--strategy S1g --find-ref instruction"',
                  "check_pilot.py"):
            self.assertIn(s, src)
        self.assertNotIn("--target-latency", src)
        self.assertNotIn("--inject-delay", src)
        self.assertIn("43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936", src)   # v1.8


if __name__ == "__main__":
    unittest.main()
