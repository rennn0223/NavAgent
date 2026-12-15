"""run_v23.sh order and check_run (PROPOSAL_v2.3 §f; design approved 2026-12-14 round 4)."""
import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "v2.3"))
import check_run  # noqa: E402
from navagent.agent import SYSTEM_M1N, TOOLSET_VERSION  # noqa: E402


def script_order():
    sh = (ROOT / "experiments/v2.3/run_v23.sh").read_text()
    rows = {int(r): [int(x) for x in v.split()] for r, v in re.findall(r'\[(\d)\]="([\d ]+)"', sh)}
    groups = re.search(r"GROUPS_LIST=\(([^)]*)\)", sh).group(1).split()
    out = []
    for rep in (1, 2, 3):
        for pos, L in enumerate(rows[rep]):
            out.append((rep, L, [groups[(rep - 1 + pos + j) % 3] for j in range(3)]))
    return out


class OrderTests(unittest.TestCase):
    def test_matches_proposal_table(self):
        """§f run-order table == the order run_v23.sh produces."""
        md = (ROOT / "experiments/v2.2/PROPOSAL_v2.3.md").read_text()
        table = re.findall(r"\| \d+–\d+ \| (\d) \| (\d) \| ([^|]+) \|", md)
        want = [(int(r), int(L), [g.strip() for g in gs.split(",")]) for r, L, gs in table]
        self.assertEqual(len(want), 12)
        self.assertEqual(script_order(), want)

    def test_balance(self):
        """Each group in each within-(rep, L) position 4 times; each L once per repeat."""
        from collections import Counter
        c = Counter((j, g) for _, _, gs in script_order() for j, g in enumerate(gs))
        self.assertEqual(set(c.values()), {4})
        for rep in (1, 2, 3):
            self.assertEqual(sorted(L for r, L, _ in script_order() if r == rep), [1, 2, 4, 8])


def _run(tmp, part="nk", **over):
    d = Path(tmp)
    agent = {"strategy": "S1", "find_ref": "instruction", "arrival_poll": True, "toolset": "m1n", "toolset_name": "m1n",
             "version": TOOLSET_VERSION["m1n"], "prompt_sha256": hashlib.sha256(SYSTEM_M1N.encode()).hexdigest(),
             "llm": {"latency_control": {"target_s": 4.0}}}
    agent.update(over.pop("agent", {}))
    m = {"agent": agent, "git_state": {"dirty": False}, "memory": {"version": "v2.1"},
         "reset_mode": {"mode": "converge-sim"}, "unstick": {}, "nav2_params_running": {"fingerprint": "abc"}}
    m.update(over)
    (d / "manifest.json").write_text(json.dumps(m))
    (d / "summary.json").write_text(json.dumps({"llm_served": {}}))
    tasks = ["N1", "N3", "N4", "K1"] if part == "nk" else sorted(check_run.M1_TASKS)   # tasks_nk 0.3.0 (round 11)
    for t in tasks:
        ev = [{"event": "start", "task": {"id": t}, "est_pose_err_m": 0.1, "isaac_sim": {"ok": True}},
              {"event": "goal"}, {"event": "unstick", "goals": []},
              {"event": "samples", "samples": [{"x": 0, "y": 0, "yaw": 0}]},
              {"event": "summary", "status": "DONE", **({"scoring": "answer_id"} if part == "nk" else {})}]
        (d / f"{t}_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return d


class CheckRunTests(unittest.TestCase):
    def test_good_run_passes(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(check_run.problems(_run(t), "S1-v2.2", 4.0, "nk", env={}), [])
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(check_run.problems(_run(t, part="m1"), "S1-v2.2", 4.0, "m1", env={}), [])

    def test_catches_wrong_toolset_fp_and_group(self):
        with tempfile.TemporaryDirectory() as t:
            p = check_run.problems(_run(t, agent={"toolset": "m1", "toolset_name": "m1"}), "S1-v2.2", 4.0, "nk",
                                   env={"EXPECT_FP": "zzz"})
            self.assertTrue(any("toolset" in x for x in p))
            self.assertTrue(any("nav2 running params changed" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(check_run.problems(_run(t), "S0", 4.0, "nk", env={}))
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(any("contacts off" in x for x in check_run.problems(_run(t), "S1-v2.2", 4.0, "nk",
                                                                                 env={"CONTACTS": "1"})))

    def test_nk_part_has_four_episodes_after_n2_retired(self):
        """Round 11 item 1: tasks_nk.json 0.3.0 has 4 tasks, so an nk run with 5 logs (or 3) is wrong."""
        with tempfile.TemporaryDirectory() as t:
            d = _run(t)
            (d / "N2_t0.jsonl").write_text((d / "N1_t0.jsonl").read_text())
            self.assertTrue(any("5 episode logs, want 4" in x for x in check_run.problems(d, "S1-v2.2", 4.0, "nk", env={})))

    def test_expect_approach(self):
        """Round 11 item 2: E3 / formal round use --approach-sort path-binned --approach-retry 2."""
        with tempfile.TemporaryDirectory() as t:
            p = check_run.problems(_run(t, part="m1"), "S1-v2.2", 4.0, "m1", env={"EXPECT_APPROACH": "path-binned:2"})
            self.assertEqual(p, ["approach ring:0 != path-binned:2"])
        with tempfile.TemporaryDirectory() as t:
            d = _run(t, part="m1", approach={"sort": "path-binned", "retry": 2})
            self.assertEqual(check_run.problems(d, "S1-v2.2", 4.0, "m1", env={"EXPECT_APPROACH": "path-binned:2"}), [])


if __name__ == "__main__":
    unittest.main()
