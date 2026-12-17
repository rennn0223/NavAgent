"""Round 17: night-3 CSV rows (experiments/v2.4/night/night3_tables.py): derived fields only, booleans as 0/1, order
group -> task -> rep."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import night3_tables as T  # noqa: E402


class CsvRows(unittest.TestCase):
    def test_order_and_types(self):
        R = [{"group": "Ainstr", "task": "M1", "rep": 1, "success": False, "false_report": True, "samples": [1]},
             {"group": "A", "task": "M1", "rep": 2, "success": True, "false_report": False},
             {"group": "A", "task": "F3b", "rep": 1, "success": True, "false_report": False}]
        out = T.csv_rows(R)
        self.assertEqual([(r["group"], r["task"], r["rep"]) for r in out], [("A", "F3b", 1), ("A", "M1", 2),
                                                                          ("Ainstr", "M1", 1)])
        self.assertEqual((out[2]["success"], out[2]["false_report"]), (0, 1))
        self.assertEqual(list(out[0]), T.COLS)


if __name__ == "__main__":
    unittest.main()
