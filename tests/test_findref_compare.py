"""Round 17 B (post-hoc): findref_compare.py reads find_shadow and turn calls; night2_tables.py pairs groups vs A."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.4/night"))
import findref_compare as F
import night2_tables as N2


def ep(d: Path, stage: str, rep: int, task: str, ref: str, shown, other, goto, gate=None):
    run = d / f"rep{rep}_stage{stage}" / "m1" / "20261216T000000Z_x"
    run.mkdir(parents=True, exist_ok=True)
    (run / "manifest.json").write_text("{}")
    sh = {"event": "find_shadow", "find_ref": ref, "label": "sofa", "instruction_pose": {"x": 0, "y": 0}}
    if ref == "committed":
        sh.update(committed_pose={"x": 0, "y": 0}, committed={"min_displayed": shown}, current={"min_displayed": other})
    else:
        sh.update(current={"min_displayed": shown}, instruction={"min_displayed": other})
    ev = [{"event": "s1g_gate", "pass": gate}] if gate is not None else []
    ev += [sh, {"event": "turn", "call": str({"tool": "find", "args": {"label": "sofa"}})},
           {"event": "turn", "call": str({"tool": "go_to", "args": {"id": goto}})}, {"event": "summary", "status": "DONE"}]
    (run / f"{task}_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev))


class FindRef(unittest.TestCase):
    def test_shadow_difference_and_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            ep(r, "7", 1, "sofa-behind", "current", ["S6"], ["S9"], "S6")
            ep(r, "8", 1, "sofa-behind", "committed", ["S9"], ["S6"], "S9")
            a, b = F.load(r, "7"), F.load(r, "8")
            self.assertTrue(a[("sofa-behind", 1)]["shadows"][0]["top_differs"])
            c = F.compare(a, b)
            self.assertEqual((c["pairs"], c["different"], c["different_with_shadow_difference"],
                              c["different_targets"]), (1, 1, 1, 1))

    def test_same_calls_counted(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            ep(r, "xref", 1, "sofa-behind", "current", ["S9"], ["S9"], "S9", gate=False)
            ep(r, "A", 1, "sofa-behind", "committed", ["S9"], ["S9"], "S9", gate=False)
            c = F.compare(F.load(r, "xref"), F.load(r, "A"))
            self.assertEqual((c["same_calls"], c["different"]), (1, 0))
            self.assertEqual(F.shadow_stats(F.load(r, "A"))["shown_differs"], 0)


class Night2Tables(unittest.TestCase):
    def test_pairs_are_against_anchor(self):
        self.assertEqual(N2.PAIRS[0], ("A", "xfloor"))
        self.assertEqual(len(N2.PAIRS), 7)
        self.assertEqual(N2.COLS[-1], "segment")


if __name__ == "__main__":
    unittest.main()
