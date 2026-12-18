"""Spoken-sentence offline test preparation (round 22 【三】, user decision 2026-12-18): file validation, the oov
outcome classes, and the freeze guard. Fakes only; no model, no git writes."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/spoken"))
import spoken_offline as so  # noqa: E402

LABELS = ["barrier", "sofa", "table", "door", "water cooler"]


def item(**kw):
    t = {"id": "S1", "kind": "class", "lang": "zh", "instruction": "去欄杆", "start_name": "c1",
         "target_class": "barrier", "expect": {"steps": [{"class": "barrier", "near": None}]},
         "oov": [{"word": "欄杆", "class": "barrier"}]}
    t.update(kw)
    return t


class ValidateTests(unittest.TestCase):
    def test_valid_file(self):
        self.assertEqual(so.validate({"version": "1.0.0", "tasks": [item()]}, LABELS), [])

    def test_problems_listed(self):
        bad = item(id="S1", kind="rel", start_name="zz", oov=[{"word": "", "class": "railing"}])
        errs = so.validate({"version": "1.0.0", "tasks": [bad, item(id="S1")]}, LABELS)
        self.assertTrue(any("start_name" in e for e in errs))
        self.assertTrue(any("needs answers" in e for e in errs))
        self.assertTrue(any("oov without word" in e for e in errs))
        self.assertTrue(any("'railing'" in e for e in errs))
        self.assertTrue(any("duplicate id" in e for e in errs))


class OovTests(unittest.TestCase):
    def outcome(self, rec, cls="barrier"):
        return so.oov_outcome(item(oov=[{"word": "欄杆", "class": cls}]), rec)[0]

    def test_classes(self):
        step = {"valid": True, "intent": {"steps": [{"class": "barrier", "relation": None}], "unanswerable": None}}
        wrong = {"valid": True, "intent": {"steps": [{"class": "door", "relation": None}], "unanswerable": None}}
        ask = {"valid": True, "intent": {"steps": [], "unanswerable": "Did you mean barrier?"}}
        ref = {"valid": True, "intent": {"steps": [], "unanswerable": "No such label."}}
        self.assertEqual(self.outcome(step)["outcome"], "mapped")
        self.assertTrue(self.outcome(step)["ok"])
        self.assertEqual(self.outcome(wrong)["outcome"], "wrong")
        self.assertEqual(self.outcome(ask)["outcome"], "asked")
        self.assertEqual(self.outcome(ref)["outcome"], "refused")
        self.assertEqual(self.outcome({"valid": False})["outcome"], "invalid")
        self.assertTrue(self.outcome(ref, cls=None)["ok"])
        self.assertFalse(self.outcome(wrong, cls=None)["ok"])

    def test_alias_coverage(self):
        self.assertTrue(so.alias_covered("欄杆", "barrier"))
        self.assertFalse(so.alias_covered("販賣機", None))


class FreezeTests(unittest.TestCase):
    def test_missing_or_mismatched_sha_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tasks_x.json"
            p.write_text("{}")
            self.assertIn("missing", so.frozen(p))
            (Path(d) / "tasks_x.sha256").write_text("0" * 64 + "  tasks_x.json\n")
            self.assertIn("does not match", so.frozen(p))


if __name__ == "__main__":
    unittest.main()
