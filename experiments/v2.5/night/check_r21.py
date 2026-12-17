"""Per-run check and cell list for round 21 (user approval 2026-12-18). Stdlib. Built on check_r19 / check_r20.

Segment:
  bank12b  v2.5 simulation part 2, second sample (PREDICTIONS_v25_bank12b.md): tasks_bank12b_v25.json 1.0.0
           (12 items) x {SIS1g, SIS0, A, AS0} x L = 4 x 3 reps -> 144, 35B, si 1.1.0.
Dev checks (not counted): one episode per group (B0006).

    python3 check_r21.py --cells bank12b [--dev]
    python3 check_r21.py --args GROUP L
    python3 check_r21.py RUN_DIR GROUP L PART N [--dev]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_r19 as R  # noqa: E402
import check_r20 as R20  # noqa: E402,F401

SI_VERSION = "1.1.0"
TASKS_BANK12B = "experiments/tasks/tasks_bank12b_v25.json"
BANK12B_VERSION = "1.0.0"
_b = R.ROOT / TASKS_BANK12B
BANK12B = {t["id"]: t for t in json.loads(_b.read_text())["tasks"]} if _b.exists() else {}
R.PARTS["bank12b"] = (TASKS_BANK12B, "", set(BANK12B))
DEV_TASK = "B0006"


def segment_cells(seg: str) -> list[tuple[str, str, str]]:
    if seg == "bank12b":
        return [(g, "4", "bank12b") for g in R.SI4]
    raise SystemExit(f"unknown segment {seg}")


def cells(seg: str, dev: bool = False) -> list[dict]:
    base = segment_cells(seg)
    if dev:
        return [{"name": f"dev_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": R.PARTS[p][0],
                 "only": DEV_TASK, "n": 1} for g, L, p in base]
    out = []
    for rep in range(1, R.REPS + 1):
        k = ((rep - 1) * len(base)) // R.REPS
        for g, L, p in base[k:] + base[:k]:
            f, only, ids = R.PARTS[p]
            out.append({"name": f"rep{rep}_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": f, "only": only,
                        "n": len(ids)})
    return out


def runner_args(group: str, L: str) -> str:
    return R.runner_args(group, L)


def problems(run: Path, group: str, L: str, part: str, n: int, dev: bool = False, env=os.environ) -> list[str]:
    out = list(R.problems(run, group, L, part, n, dev, env))
    m = json.loads((run / "manifest.json").read_text())
    a = m["agent"]
    if a.get("relation_check"):
        out.append("relation check on")
    if group in R.SI_GROUPS and (a.get("single_intent") or {}).get("version") != SI_VERSION:
        out.append(f"si version {(a.get('single_intent') or {}).get('version')} != {SI_VERSION}")
    if part == "bank12b":
        if m.get("tasks_version") != BANK12B_VERSION:
            out.append(f"task file version {m.get('tasks_version')} != {BANK12B_VERSION}")
        for f in sorted(run.glob("*_t0.jsonl")):
            last = json.loads(f.read_text().splitlines()[-1])
            t = BANK12B.get(last.get("task"), {})
            want = "unans-1" if t.get("unanswerable") else "answer_id" if t.get("answers") else None
            if last.get("scoring") != want:
                out.append(f"{f.name}: scoring {last.get('scoring')} != {want}")
    return out


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if x != "--dev"]
    dev = "--dev" in sys.argv
    if args[0] == "--cells":
        for c in cells(args[1], dev):
            print(c["name"], c["group"], c["L"], c["part"], c["tasks"], c["only"] or "-", c["n"])
        sys.exit(0)
    if args[0] == "--args":
        print(runner_args(args[1], args[2]))
        sys.exit(0)
    p = problems(Path(args[0]), args[1], args[2], args[3], int(args[4]), dev)
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
