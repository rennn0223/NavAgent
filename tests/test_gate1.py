"""Gate 1 expansion (user decision 2026-12-13, MODEL_PREDICTION.md gate 1): prompt set and screening summary."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "gate1"))
import build_prompts as bp  # noqa: E402
import screen  # noqa: E402

LABELS = ["sofa", "plant", "reception desk"]


class Gate1PromptTests(unittest.TestCase):
    def test_at_least_60_distinct_first_turn_prompts_no_formal_items(self):
        """User 2026-12-13: >= 60 different first-turn prompts; formal-set (DRAFT N/K) items never included."""
        ps = bp.build(LABELS, LABELS)
        keys = {str(p["messages"]) for p in ps}
        self.assertGreaterEqual(len(keys), 60)
        self.assertEqual(len(keys), len(ps))
        for p in ps:
            self.assertNotIn(p["messages"][1]["content"], bp.FORMAL)
            self.assertNotEqual(p["task"], "water-cooler-far")
            self.assertEqual(p["messages"][0]["content"], bp.SYSTEM_M3 if p["toolset"] == "m3" else bp.SYSTEM)

    def test_identical_label_lists_merge_memory_conditions(self):
        ps = bp.build(LABELS, LABELS)
        self.assertTrue(all(p["memory"] == ["oracle_v2.1", "camera"] for p in ps))
        self.assertEqual(len(bp.build(LABELS, LABELS[:2])), 2 * len(ps))


class Gate1V2Tests(unittest.TestCase):
    """User decision 2026-12-14 round 5 (item 1): m1n prompt with a near example, >= 10 new relation instructions,
    frozen SHA-256, no v2.3 formal instruction in any new Gate 1 set."""

    def test_v2_set_m1n_relations_and_no_formal_instruction(self):
        import json
        ps = bp.build_v2(LABELS, LABELS)
        rel = json.loads((ROOT / "experiments/gate1/relations_v2.json").read_text())["tasks"]
        self.assertGreaterEqual(len(rel), 10)
        self.assertEqual(len({p["task"] for p in ps}), 10 + len(rel))
        self.assertTrue(all(p["messages"][0]["content"] == bp.SYSTEM_M1N for p in ps))
        self.assertEqual(bp.formal_overlap(ps), [])

    def test_formal_set_covers_run_v23_m1_tasks_and_nk(self):
        f = bp.formal_instructions()
        self.assertIn("去服務台（information desk）", f)     # info-desk, a v2.3 formal m1 task
        self.assertIn("去茶几旁邊的沙發", f)                # N1
        self.assertEqual(len(bp.formal_overlap(bp.build(LABELS, LABELS))), 25)   # v0/v1 grids held the 5 L1 tasks

    def test_frozen_v2_file_matches_sha(self):
        import hashlib
        want = (ROOT / "experiments/gate1/PROMPTS_m1n_v2.sha256").read_text().split()[0]
        got = hashlib.sha256((ROOT / "experiments/gate1/prompts_m1n_v2.json").read_bytes()).hexdigest()
        self.assertEqual(got, want)

    def test_m1_v2_set_same_grid_as_m1n_with_m1_system_prompt(self):
        """User decision 2026-12-14 round 6 (item 2): the m1 prompt on the same 110-prompt v2 set, side by side with
        m1n 0.3.0; frozen by SHA-256; no formal instruction."""
        import hashlib
        a = bp.build_v2(LABELS, LABELS, "m1")
        b = bp.build_v2(LABELS, LABELS)
        self.assertEqual([p["id"] for p in a], [p["id"] for p in b])
        self.assertEqual([p["messages"][1] for p in a], [p["messages"][1] for p in b])
        self.assertTrue(all(p["messages"][0]["content"] == bp.SYSTEM and p["toolset"] == "m1" for p in a))
        self.assertEqual(bp.formal_overlap(a), [])
        want = (ROOT / "experiments/gate1/PROMPTS_m1_v2.sha256").read_text().split()[0]
        got = hashlib.sha256((ROOT / "experiments/gate1/prompts_m1_v2.json").read_bytes()).hexdigest()
        self.assertEqual(got, want)


class Gate1SummaryTests(unittest.TestCase):
    def test_three_consecutive_invalid_flags_prompt_and_wilson(self):
        """Episode-level estimate: >= 3 consecutive invalid replies (MAX_CONTRACT_ERRORS) flags a prompt."""
        rows = [{"id": "a", "valid": v, "error": None if v else "x"} for v in (True, False, False, False, True)]
        rows += [{"id": "b", "valid": v, "error": None if v else "x"} for v in (False, True, False, True, False)]
        s = screen.summarise(rows)
        self.assertEqual(s["prompts_with_3_consecutive_invalid"], 1)
        self.assertEqual(s["flagged"], ["a"])
        self.assertEqual(screen.wilson(0, 75)[0], 0.0)
        self.assertAlmostEqual(screen.wilson(0, 75)[1], 0.0487, places=3)



class ScreenTimingTests(unittest.TestCase):
    """Round 14 (user decision 2026-12-16, item 2): the 4B Gate 1 reports per-reply latency and tok/s."""

    def test_timing_from_meta(self):
        t = screen.timing({"latency_s": 1.0, "ttft_s": 0.1, "finish_reason": "stop",
                           "usage": {"prompt_tokens": 700, "completion_tokens": 37}})
        self.assertEqual(t["completion_tokens"], 37)
        self.assertEqual(t["decode_tok_s"], 40.0)          # 36 tokens after the first in 0.9 s

    def test_timing_without_usage(self):
        t = screen.timing({})
        self.assertIsNone(t["decode_tok_s"])
        self.assertIsNone(t["latency_s"])

    def test_timing_summary_quantiles(self):
        rows = [{"latency_s": float(i), "ttft_s": None, "completion_tokens": None, "decode_tok_s": None}
                for i in range(1, 12)]
        s = screen.timing_summary(rows)
        self.assertEqual(s["latency_s"]["p50"], 6.0)
        self.assertEqual(s["latency_s"]["max"], 11.0)
        self.assertIsNone(s["ttft_s"])


if __name__ == "__main__":
    unittest.main()
