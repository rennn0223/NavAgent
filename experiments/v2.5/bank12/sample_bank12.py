"""Bank-12 sample for v2.5 simulation part 2 (round 20 part 4 item 2; user approval 2026-12-17). Stdlib.

The rule and the seed are committed before the sample is drawn (this file). Source: the final test set
experiments/tasks/tasks_bank_v25_test.json 1.0.0 (SHA-256 2d487956...). Rule (PREDICTIONS_v25_bank12_DRAFT.md):
  - 12 items: class 4, rel 4, kw_norel 2, unanswerable 2; per kind half zh, half en;
  - starts only c1, c2, c3, b1, b2, each at least once; no two items with the same instruction;
  - items whose find_first or any answer is a known unreachable object (SM_Plant10: N2 retired round 10;
    SM_Plant15: round-19 FR3 STUCK) are not eligible (fixed before drawing).
Draw: random.Random(SEED); per kind and language, shuffle the eligible items and take the first k; repeat with the
next draw of the same generator until the start constraint holds (the attempt number is recorded).

    python3 experiments/v2.5/bank12/sample_bank12.py OUT_TASKS.json
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "experiments/tasks/tasks_bank_v25_test.json"
SRC_SHA = "2d487956cc2e909e4c8cb8b2ec1d1b3dd84759b1f2cb7b1c00f98b3880954982"
SEED = 20261217
QUOTA = {"class": 4, "rel": 4, "kw_norel": 2, "unanswerable": 2}
STARTS = ("c1", "c2", "c3", "b1", "b2")
UNREACHABLE = {"SM_Plant10", "SM_Plant15"}
VERSION = "1.0.0"


def eligible(t: dict) -> bool:
    ids = set(t.get("answers") or []) | {t.get("find_first")}
    return t["kind"] in QUOTA and t["start_name"] in STARTS and not (ids & UNREACHABLE)


def draw(tasks: list[dict], seed: int = SEED, max_attempts: int = 1000) -> tuple[list[dict], int]:
    rng = random.Random(seed)
    pool = [t for t in tasks if eligible(t)]
    for attempt in range(1, max_attempts + 1):
        pick = []
        for kind, k in QUOTA.items():
            for lang in ("zh", "en"):
                c = [t for t in pool if t["kind"] == kind and t["lang"] == lang]
                rng.shuffle(c)
                pick += c[: k // 2]
        if {t["start_name"] for t in pick} >= set(STARTS) and len({t["instruction"] for t in pick}) == len(pick):
            return pick, attempt
    raise SystemExit("no sample satisfies the constraints")


def main(argv=None) -> int:
    out = Path((argv or sys.argv[1:])[0])
    raw = SRC.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SRC_SHA:
        raise SystemExit("source test set changed")
    doc = json.loads(raw)
    pick, attempt = draw(doc["tasks"])
    tasks = []
    for t in pick:
        t = dict(t)
        if t["kind"] == "unanswerable":
            t["unanswerable"] = True
        tasks.append(t)
    res = {"version": VERSION, "part": "bank12", "defaults": doc["defaults"],
           "note": "v2.5 simulation part 2 sample (round 20). Drawn by experiments/v2.5/bank12/sample_bank12.py; "
                   "frozen, do not edit (new version).",
           "source": {"file": "tasks_bank_v25_test.json", "version": doc["version"], "sha256": SRC_SHA},
           "sample": {"seed": SEED, "attempt": attempt, "quota": QUOTA, "starts": list(STARTS),
                      "excluded_objects": sorted(UNREACHABLE)},
           "tasks": tasks}
    text = json.dumps(res, ensure_ascii=False, indent=1) + "\n"
    out.write_text(text)
    out.with_suffix(".sha256").write_text(f"{hashlib.sha256(text.encode()).hexdigest()}  {out.name}\n")
    for t in tasks:
        print(t["id"], t["kind"], t["lang"], t["start_name"], t["instruction"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
