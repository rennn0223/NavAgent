"""Round 13 tools (user decisions 2026-12-16): stall diagnosis probe plan and analysis (decision 1), post-hoc paired
analyses of the v2.3 formal round (report items b, d)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("experiments/v2.3/r12", "experiments/v2.3/env_v1.5_r10"):
    sys.path.insert(0, str(ROOT / p))
import posthoc_v23 as ph  # noqa: E402
import stall_analysis as sa  # noqa: E402


def ep(group, task, L, rep, t):
    return {"group": group, "task": task, "L": L, "rep": rep, "episode_sim_s": t}


class PosthocTests(unittest.TestCase):
    def test_paired_difference_matches_same_L_and_rep(self):
        """Item b: S1 - S0 is paired on (task, L, rep); unpaired episodes are ignored."""
        E = [ep("S0", "K1", 1.0, 1, 10.0), ep("S1-v2.2", "K1", 1.0, 1, 17.0), ep("S1-v2.2", "K1", 1.0, 2, 99.0)]
        r = ph.paired(E, ("K1",))
        self.assertEqual(r["K1 S1-v2.2 all"]["n"], 1)
        self.assertEqual(r["K1 S1-v2.2 all"]["median_diff_s"], 7.0)
        self.assertEqual(r["K1 S1-v2.2 all"]["n_slower"], 1)

    def test_main4_saving_sign(self):
        """Item d: saving = S0 - S1 (positive = S1 faster)."""
        E = []
        for t in ph.MAIN4:
            for rep in (1, 2, 3):
                for L in (1.0, 2.0, 4.0, 8.0):
                    E += [ep("S0", t, L, rep, 30.0), ep("S1-v2.2", t, L, rep, 22.0), ep("S1g-v2.2", t, L, rep, 31.0)]
        r = ph.main4_saving(E)
        self.assertEqual(r["S1-v2.2 L4"]["median_saving_s"], 8.0)
        self.assertEqual(r["S1g-v2.2 L4"]["n_faster"], 0)


class StallAnalysisTests(unittest.TestCase):
    def test_weighted_scores(self):
        t = {"scores": {"PathAlign": [3.0, 0.8], "GoalAlign": [1.0, 0.6]}}
        self.assertEqual(sa.weighted(t), {"PathAlign": 2.4, "GoalAlign": 0.6})

    def test_band_classification_end_to_end(self):
        """Decision 1: evaluations are joined with the probe trace by wall time and binned by AMCL distance to goal."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            probe = {"block": "x", "rep": 1, "result": "succeeded", "max_recoveries": 0, "wall_s": 1, "end_est_dist_m": 0.5,
                     "goals": [{"x": 0.0, "y": 0.0}],
                     "trace": {"rows": [[100.0, 0.12, 0, 0, 0.12, 0, 0, 1], [100.5, 0.12, 0, 0, 0.12, 0, 0, 1]]}}
            (d / "p.jsonl").write_text(json.dumps(probe) + "\n")
            rot = {"vx": 0.0, "wz": 0.05, "total": 1.0, "scores": {}}
            (d / "e.jsonl").write_text(json.dumps({"tw": 100.2, "n": 1, "best": 0, "best_traj": rot}) + "\n")
            (d / "nav.log").write_text("")
            sa.main([str(d / "p.jsonl"), str(d / "e.jsonl"), str(d / "nav.log"), "0", "--out", str(d / "o.json")])
            bands = json.loads((d / "o.json").read_text())["winner_by_distance_band"]
            self.assertEqual(bands["0.10-0.13"]["rot"], 1)


class StallPlanTests(unittest.TestCase):
    def test_plan_stall_targets(self):
        """Decision 1: info-desk, Sofa8, Plant8 (from K1's start), 3 runs each, P2 + retry 2."""
        import approach_probe as ap
        runs = ap.plan("stall")
        self.assertEqual(len(runs), 9)
        self.assertEqual({r["object"] for r in runs}, {"SM_InformationDesk_A_232", "SM_Sofa8_330", "SM_Plant8"})
        self.assertTrue(all(r["rule"] == "path-binned+retry2" for r in runs))


if __name__ == "__main__":
    unittest.main()
