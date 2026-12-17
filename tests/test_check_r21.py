"""Round-21 cells and flags (user approval 2026-12-18): bank12b = 12 items x SIS1g/SIS0/A/AS0 x L 4 x 3 = 144 on
the 35B, one dev episode per group (B0006), SI groups must log si 1.1.0, no 4B flags, and run order
preflight -> bank12b."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import check_r21 as C  # noqa: E402


class Cells(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(sum(c["n"] for c in C.cells("bank12b")), 144)
        dev = C.cells("bank12b", True)
        self.assertEqual([(c["group"], c["only"], c["n"]) for c in dev],
                         [(g, "B0006", 1) for g in ("SIS1g", "SIS0", "A", "AS0")])
        self.assertEqual(len(C.BANK12B), 12)

    def test_flags_35b_only(self):
        for g in ("SIS1g", "SIS0", "A", "AS0"):
            a = C.runner_args(g, "4")
            self.assertIn("--target-latency 4.0", a)
            self.assertNotIn("8002", a)
            self.assertNotIn("--relation-check", a)
            self.assertEqual("--mode single-intent" in a, g.startswith("SI"))

    def test_si_version(self):
        from navagent.agent import TOOLSET_VERSION
        self.assertEqual(C.SI_VERSION, TOOLSET_VERSION["si"])

    def test_run_order(self):
        s = (ROOT / "experiments/v2.5/night/round21.sh").read_text()
        self.assertLess(s.index("preflight_r21.sh"), s.index('SEGS="bank12b"'))
        self.assertNotIn("serve_4b", s)
        self.assertNotIn("docker", s)


if __name__ == "__main__":
    unittest.main()
