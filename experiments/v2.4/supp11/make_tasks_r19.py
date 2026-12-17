"""Round 19 (user decisions 2026-12-17): new versions of two frozen task files, written from the old ones.

tasks_supp_v24.json 1.0.0 -> 1.1.0:
- U1 and M1: 「服務台」 -> 「資訊服務台」 (night-3 ambiguity: 服務台 also reads as the reception desk; 35B validity check
  6/6 find information desk, experiments/v2.4/supp11/results/validity.jsonl); answers unchanged.
- R1 retired: no start outside the success radius triggers the approach retry. Candidates W (-6.2, 5.6),
  N (-4.4, 5.4), E (-1.8, 5.5) (r1_offline.py), each probed with pure navigation, retry 2 and retry 0 twice each:
  12/12 reached, 0 retries (results/r1_probe.jsonl). Rule (user, round 19): no retry at W, N or E -> R1 retires
  like N2 and no new start is searched. Kept under "retired", not run.
- Other tasks unchanged.
tasks_rel_v24.json 1.0.0 -> 1.0.1: Q3 「服務台」 -> 「資訊服務台」 (same ambiguity; the set has not been sent to a
model yet).

    /usr/bin/python3 experiments/v2.4/supp11/make_tasks_r19.py
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
T = ROOT / "experiments/tasks"
OLD, NEW = "服務台", "資訊服務台"
R1_REASON = "成功半徑外的起點都不觸發接近點重試,第 19 輪純導航複查"
R1_EVIDENCE = ("starts W (-6.2, 5.6), N (-4.4, 5.4), E (-1.8, 5.5), yaw -90 deg; pure navigation P2, retry 2 and retry 0, "
               "2 runs each: 12/12 reached, 0 retries (experiments/v2.4/supp11/results/r1_probe.jsonl)")


def rename(t):
    assert OLD in t["instruction"] and NEW not in t["instruction"], t["id"]
    t["instruction"] = t["instruction"].replace(OLD, NEW)


def supp(d):
    d = copy.deepcopy(d)
    assert d["version"] == "1.0.0"
    d["version"] = "1.1.0"
    d["note"] += (" 1.1.0 (user decisions 2026-12-17 round 19): U1 and M1 say 資訊服務台 instead of 服務台 (answers "
                  "unchanged); R1 retired (no start outside the success radius triggers the retry), kept under "
                  "\"retired\", not run.")
    keep = []
    for t in d["tasks"]:
        if t["id"] in ("U1", "M1"):
            rename(t)
        if t["id"] == "R1":
            d.setdefault("retired", []).append({"task": t, "version_retired": "1.1.0", "reason": R1_REASON,
                                                "evidence": R1_EVIDENCE, "decision": "user, 2026-12-17 round 19"})
            continue
        keep.append(t)
    d["tasks"] = keep
    return d


def rel(d):
    d = copy.deepcopy(d)
    assert d["version"] == "1.0.0"
    d["version"] = "1.0.1"
    d["note"] += (" 1.0.1 (user decision 2026-12-17 round 19): Q3 says 資訊服務台 instead of 服務台 (服務台 also reads as "
                  "the reception desk, as U1 / M1 on night 3); the set had not been sent to a model before.")
    for t in d["tasks"]:
        if t["id"] == "Q3":
            rename(t)
    return d


def write(name, d):
    p = T / name
    text = json.dumps(d, ensure_ascii=False, indent=2) + "\n"
    p.write_text(text)
    h = hashlib.sha256(text.encode()).hexdigest()
    (T / name.replace(".json", ".sha256")).write_text(f"{h}  experiments/tasks/{name}\n")
    print(name, d["version"], h)


if __name__ == "__main__":
    write("tasks_supp_v24.json", supp(json.loads((T / "tasks_supp_v24.json").read_text())))
    write("tasks_rel_v24.json", rel(json.loads((T / "tasks_rel_v24.json").read_text())))
