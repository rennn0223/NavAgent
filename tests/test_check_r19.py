"""Round-19 night cells and run flags (user approval 2026-12-17): episode counts per segment, group definitions
(AS0 = A with S0; SIS1g / SIS0 = A / AS0 in single-intent mode), latency control off only in the 'real' segment,
and the supervisor defaults that keep the v2.4 behaviour."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import check_r19 as C  # noqa: E402


def episodes(seg, dev=False):
    return sum(c["n"] for c in C.cells(seg, dev))


class Cells(unittest.TestCase):
    def test_episode_counts(self):
        self.assertEqual(episodes("supp11"), 18)
        self.assertEqual(episodes("ref"), 2 * 3 * 2 * 3)
        self.assertEqual(episodes("si9"), 216)
        self.assertEqual(episodes("real"), 108)
        self.assertEqual([episodes(s, True) for s in ("supp11", "ref", "si9", "real")], [5, 3, 4, 4])

    def test_every_cell_once_per_repeat(self):
        for seg in ("supp11", "ref", "si9", "real"):
            cs = C.cells(seg)
            base = C.segment_cells(seg)
            for rep in (1, 2, 3):
                got = sorted((c["group"], c["L"], c["part"]) for c in cs if c["name"].startswith(f"rep{rep}_"))
                self.assertEqual(got, sorted(base))
            self.assertEqual(len({c["name"] for c in cs}), len(cs))

    def test_groups(self):
        a, as0 = C.runner_args("A", "4"), C.runner_args("AS0", "4")
        self.assertEqual(a.replace("--strategy S1g", "--strategy S0"), as0)
        self.assertEqual(C.runner_args("SIS1g", "8"), C.runner_args("A", "8").replace(
            "--arrival-poll", "--arrival-poll --mode single-intent"))
        self.assertIn("--mode single-intent", C.runner_args("SIS0", "4"))
        self.assertIn("--target-latency 8.0", C.runner_args("xref", "8"))
        self.assertNotIn("--target-latency", C.runner_args("A", "real"))
        self.assertIn("--find-ref current", C.runner_args("xref", "4"))

    def test_supervisor_defaults(self):
        s = (ROOT / "experiments/v2.4/night/night_supervisor.sh").read_text()
        self.assertIn("${RUN_SH:-experiments/v2.4/night/run_v24.sh}", s)
        self.assertIn("DONE_MARK=${DONE_MARK:-V24 NIGHT$NIGHT DONE}", s)


if __name__ == "__main__":
    unittest.main()
