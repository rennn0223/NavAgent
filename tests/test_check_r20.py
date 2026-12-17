"""Round-20 cells (bank-12 segment: 12 items x 4 groups x L 4 x 3 = 144, 35B) and run flags (user approval 2026-12-17): check (b) with the 4B 48 episodes (B4chk: N/K + Q1-Q6 with
--relation-check; B4: Q1-Q6 without), 4B single intent 54 episodes (SIS1g settings on the 4B, L = 4 and no latency
control), model flags pointing at the 4B service only for the 4B groups, and the round-19 segments unchanged."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import check_r20 as C  # noqa: E402


def episodes(seg, dev=False):
    return sum(c["n"] for c in C.cells(seg, dev))


class Cells(unittest.TestCase):
    def test_episode_counts(self):
        self.assertEqual(episodes("checkb"), 48)
        self.assertEqual(episodes("si4b"), 54)
        self.assertEqual([episodes("checkb", True), episodes("si4b", True)], [2, 1])
        self.assertEqual(episodes("si9"), 216)
        self.assertEqual(episodes("bank12"), 144)
        self.assertEqual(episodes("bank12", True), 4)

    def test_check_b_groups(self):
        got = {(c["group"], c["part"]) for c in C.cells("checkb")}
        self.assertEqual(got, {("B4chk", "nk"), ("B4chk", "rel"), ("B4", "rel")})
        self.assertTrue(all(c["L"] == "real" for c in C.cells("checkb")))

    def test_flags(self):
        chk = C.runner_args("B4chk", "real")
        self.assertIn("--relation-check", chk)
        self.assertIn("--strategy S0", chk)
        self.assertNotIn("--target-latency", chk)
        self.assertIn("--endpoint http://127.0.0.1:8002/v1 --model Qwen/Qwen3.5-4B", chk)
        self.assertNotIn("--relation-check", C.runner_args("B4", "real"))
        si = C.runner_args("SI4B", "4")
        self.assertIn("--mode single-intent", si)
        self.assertIn("--strategy S1g", si)
        self.assertIn("--target-latency 4.0", si)
        self.assertIn(":8002", si)
        self.assertNotIn(":8002", C.runner_args("AS0", "4"))
        self.assertNotIn("--relation-check", C.runner_args("AS0", "4"))

    def test_run_script_defaults_unchanged(self):
        s = (ROOT / "experiments/v2.5/night/run_r19.sh").read_text()
        self.assertIn("CHECK=${CHECK:-experiments/v2.5/night/check_r19.py}", s)
        self.assertIn("ROUND=${ROUND:-19}", s)
        r = subprocess.run(["bash", "-n", str(ROOT / "experiments/v2.5/night/chain_r19.sh")])
        self.assertEqual(r.returncode, 0)

    def test_round20_order_and_4b_only(self):
        """round20.sh (order changed round 20 cont.): preflight, bank12 (35B), then the 4B start, 4B segments, the 4B
        final test, then stop the 4B and L1; only navagent-4b is
        started or stopped (the 35B container name never appears in a docker stop/rm)."""
        p = ROOT / "experiments/v2.5/night/round20.sh"
        self.assertEqual(subprocess.run(["bash", "-n", str(p)]).returncode, 0)
        s = p.read_text()
        order = [s.index(x) for x in ("preflight_r20.sh", 'SEGS="bank12"', "serve_4b.sh", 'SEGS="checkb si4b"',
                                      "final_4B.jsonl", "\nstop4b\n", "r20_L1")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("qwen4-vllm", s)
        self.assertIn("--host", (ROOT / "experiments/v2.4/takeover/serve_4b.sh").read_text())
        self.assertIn("--host 127.0.0.1 --port 8002", (ROOT / "experiments/v2.4/takeover/serve_4b.sh").read_text())


if __name__ == "__main__":
    unittest.main()
