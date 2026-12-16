"""v2.4 ablation night 1 (round 16, user approval 2026-12-16): stage flags, per-run check, run script, supervisor."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import check_v24 as C  # noqa: E402
from navagent.agent import SYSTEM, SYSTEM_M1N, TOOLSET_VERSION  # noqa: E402


def fake_run(tmp, stage, part="nk", n=None, status="DONE", **over):
    mem, ts, sort, retry, unstick, poll, strat, ref = C.STAGES[stage]
    agent = {"strategy": strat, "toolset": ts, "version": TOOLSET_VERSION[ts],
             "prompt_sha256": hashlib.sha256((SYSTEM_M1N if ts == "m1n" else SYSTEM).encode()).hexdigest(),
             "llm": {"model": "Qwen/Qwen4-35B-A3B-FP8", "endpoint": "http://127.0.0.1:8001/v1",
                     "latency_control": {"target_s": 4.0}}}
    if not (ref == "current" and not poll):        # Agent.manifest(): absent for the defaults
        agent.update(find_ref=ref, arrival_poll=poll)
    memory = {"condition": "oracle"}
    if mem == "v2.1":
        memory["version"] = "v2.1"
    else:
        memory["score_memory"] = {"version": "v2.1"}
    m = {"agent": agent, "git_state": {"dirty": False}, "memory": memory, "reset_mode": {"mode": "converge-sim"},
         "contacts": {}, "nav2_params_running": {"fingerprint": C.FP_V18},
         "environment": {"version": "1.8", "scan_sector_deg": 360.0}}
    if sort != "ring" or retry:
        m["approach"] = {"sort": sort, "retry": retry}
    if unstick:
        m["unstick"] = {}
    m.update(over)
    d = Path(tmp)
    (d / "manifest.json").write_text(json.dumps(m))
    (d / "summary.json").write_text(json.dumps({"llm_served": {}}))
    tasks = ["N1", "N3", "N4", "K1"] if part == "nk" else sorted(C.M1_TASKS)
    for t in tasks[: n if n is not None else len(tasks)]:
        ev = [{"event": "start", "task": {"id": t}}, {"event": "goal"}, {"event": "unstick", "goals": []},
              {"event": "summary", "status": status, "contacts": {}, **({"scoring": "answer_id"} if part == "nk" else {})}]
        (d / f"{t}_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return d


class Stages(unittest.TestCase):
    def test_each_stage_adds_one_module(self):
        """PROPOSAL_ablation §3: every stage differs from the previous in exactly one flag; 8g parallels 8."""
        order = ["0", "1", "2", "3", "4", "5", "6", "7", "8"]
        for a, b in zip(order, order[1:]):
            diff = [i for i, (x, y) in enumerate(zip(C.STAGES[a], C.STAGES[b])) if x != y]
            self.assertEqual(len(diff), 1, (a, b, diff))
        diff = [i for i, (x, y) in enumerate(zip(C.STAGES["8"], C.STAGES["8g"])) if x != y]
        self.assertEqual(diff, [6])

    def test_round16_find_ref_committed_for_8_and_8g(self):
        self.assertEqual(C.STAGES["8"][7], "committed")
        self.assertEqual(C.STAGES["8g"][7], "committed")
        self.assertEqual(C.STAGES["7"][7], "current")

    def test_stage0_is_the_minimal_version(self):
        self.assertEqual(C.runner_args("0"), "--memory-version v1 --score-memory v2.1 --toolset m1 --approach-sort ring "
                                             "--approach-retry 0 --strategy S0 --find-ref current")
        self.assertIn("--unstick --arrival-poll", C.runner_args("8g"))


class Check(unittest.TestCase):
    def test_good_runs_pass_for_every_stage(self):
        for st in C.STAGES:
            for part in ("m1", "nk"):
                with tempfile.TemporaryDirectory() as t:
                    self.assertEqual(C.problems(fake_run(t, st, part), st, part, env={}), [], (st, part))

    def test_wrong_stage_flags_fail(self):
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "7"), "8", "nk", env={})
            self.assertTrue(any("agent" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "2"), "3", "nk", env={})
            self.assertTrue(any("approach" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "0"), "1", "nk", env={})
            self.assertTrue(any("memory v1 != v2.1" in x for x in p))

    def test_contract_error_is_an_outcome_llm_error_and_count_fail(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(C.problems(fake_run(t, "0", status="CONTRACT_ERROR"), "0", "nk", env={}), [])
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(C.problems(fake_run(t, "0", status="LLM_ERROR"), "0", "nk", env={}))
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(any("episode logs" in x for x in C.problems(fake_run(t, "3", n=2), "3", "nk", env={})))
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(C.problems(fake_run(t, "3", n=1), "3", "nk", dev=True, env={}), [])

    def test_fingerprint_and_environment(self):
        with tempfile.TemporaryDirectory() as t:
            d = fake_run(t, "5", nav2_params_running={"fingerprint": "ce917dcd"})
            self.assertTrue(any("v1.8" in x for x in C.problems(d, "5", "nk", env={})))


class Scripts(unittest.TestCase):
    def test_run_script_uses_check_args_l4_and_35b(self):
        src = (ROOT / "experiments/v2.4/night/run_v24.sh").read_text()
        self.assertIn("--target-latency 4", src)
        self.assertIn("$CHECK --args $st", src)
        self.assertNotIn("8002", src)
        self.assertIn("BASE=(0 1 2 3 4 5 6 7 8 8g)", src)

    def test_order_puts_each_stage_in_four_positions(self):
        base = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "8g"]
        shifts = {1: 0, 2: 5, 3: 2, 4: 7}
        for s in base:
            pos = {(base.index(s) - k) % 10 for k in shifts.values()}
            self.assertEqual(len(pos), 4)

    def test_supervisor_v18_recovery_env(self):
        src = (ROOT / "experiments/v2.4/night/night_supervisor.sh").read_text()
        self.assertIn("RECOVERY_EXPECT_FP=" + C.FP_V18, src)
        self.assertIn("env_v1.8/check_snap.json", src)
        self.assertIn("V24 NIGHT1 DONE", src)

    def test_recovery_checks_default_unchanged_and_override(self):
        code = "import sys; sys.path.insert(0, 'experiments/v2.3'); import recovery_checks as R; print(R.EXPECT[:8], R.REF_SNAP.parent.name)"
        env = {k: v for k, v in os.environ.items() if not k.startswith("RECOVERY_")}
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["ce917dcd", "env_v1.7"])
        env.update(RECOVERY_EXPECT_FP=C.FP_V18, RECOVERY_REF_SNAP=str(ROOT / "experiments/v2.3/env_v1.8/check_snap.json"))
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["43d7473e", "env_v1.8"])


if __name__ == "__main__":
    unittest.main()
