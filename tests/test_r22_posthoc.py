"""Round-22 post-hoc helpers (user decision 2026-12-18 round 22 【一】1-2): clean-pair filter and contact location.
Fake rows and events only; positions are simulator truth used for analysis (NTB-6)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/posthoc"))
import r22_posthoc as p  # noqa: E402


def row(group, task, rep, status="DONE", fallback="", goals=("G",), sim=10.0, wall=15.0, success=True):
    return {"group": group, "task": task, "rep": rep, "status": status, "fallback": fallback, "goals": list(goals),
            "episode_sim_s": sim, "wall_s": wall, "success": success}


class CleanPairTests(unittest.TestCase):
    def test_pair_dropped_if_any_group_fell_back_or_stuck(self):
        """Round 22 【一】1: a (task, rep) is kept only if none of the four groups fell back or ended STUCK."""
        R = [row(g, "T1", 1) for g in p.G4]
        R += [row("SIS1g", "T2", 1), row("SIS0", "T2", 1, fallback="F-STUCK"), row("A", "T2", 1), row("AS0", "T2", 1)]
        R += [row("SIS1g", "T3", 1), row("SIS0", "T3", 1), row("A", "T3", 1), row("AS0", "T3", 1, status="STUCK")]
        R += [row("SIS1g", "T4", 1), row("SIS0", "T4", 1), row("A", "T4", 1)]
        c = p.clean_pairs(R)
        self.assertEqual(c["pairs"], 1)
        self.assertEqual(c["dropped"], ["T2/rep1", "T3/rep1", "T4/rep1"])

    def test_paired_difference_and_sameness(self):
        R = [row("SIS1g", "T1", 1, sim=10), row("SIS0", "T1", 1, sim=11), row("A", "T1", 1, sim=18, goals=("H",)),
             row("AS0", "T1", 1, sim=20)]
        c = p.clean_pairs(R, answerable={"T1"})
        self.assertEqual(c["median_diff_vs_SIS1g_sim_s"], {"SIS0": 1, "A": 8, "AS0": 10})
        self.assertEqual(c["same_goals_vs_AS0"], {"SIS1g": [1, 1], "SIS0": [1, 1], "A": [0, 1]})


class ContactLocationTests(unittest.TestCase):
    def test_progress_and_object_of_first_contact(self):
        """Round 22 【一】2: contact pair -> scene object, progress along the driven path, distance to the goal."""
        samples = [{"sim_t": 100.0 + i, "x": 0.0, "y": float(i)} for i in range(11)]
        ev = [{"event": "goal", "pose": {"x": 0.0, "y": 10.0}},
              {"event": "samples", "samples": samples},
              {"event": "contacts", "events": [
                  {"type": "pair", "other": "/World/office/SM_Door_X/SM_Door", "t_found": 104.0, "sim_t": 104.5,
                   "max_impulse": 3.0, "min_separation": 0.0},
                  {"type": "pair", "other": "/World/office/SM_Door_X/SM_Door", "t_found": 104.2, "sim_t": 104.6,
                   "max_impulse": 2.0, "min_separation": 0.0},
                  {"type": "pair", "other": "/World/office/SM_Wall/SM_Wall", "t_found": 106.0, "sim_t": 106.1,
                   "max_impulse": 0.0, "min_separation": 0.01},
                  {"type": "pair", "other": "/World/office/SM_Box/SM_Box", "t_found": None, "sim_t": 108.0,
                   "max_impulse": 1.0, "min_separation": 0.0}]}]
        c = p.episode_contacts(ev)
        self.assertEqual([x["object"] for x in c], ["SM_Door_X", "SM_Box"])
        self.assertEqual(c[0]["progress"], 0.4)
        self.assertEqual(c[0]["to_goal_m"], 6.0)
        self.assertEqual(c[1]["progress"], 0.8)


if __name__ == "__main__":
    unittest.main()
