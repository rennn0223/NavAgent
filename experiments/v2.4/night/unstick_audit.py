#!/usr/bin/env python3
"""Post-hoc audit (round 17, errata E4 supplement D/E): per episode of a night, whether unstick triggered, how
many BackUp requests were sent and what the behavior server answered (error code, distance moved, elapsed sim s).
Splits the night at a cell start time (the external resume of night 2 at 2026-12-16T23:07Z). Read only.
    python3 experiments/v2.4/night/unstick_audit.py RUNS_DIR [--split 2026-12-16T23:07] [--out FILE]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def episodes(runs: Path, split: str | None):
    for run in sorted(runs.glob("rep*_stage*/*/*/")):
        if "_interrupted_" in str(run.relative_to(runs)) or not (run / "manifest.json").exists():
            continue
        m = json.loads((run / "manifest.json").read_text())
        seg = "post" if split and m["started_at"] >= split else "pre"
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(s) for s in f.read_text().splitlines() if s.strip()]
            summ = [e for e in ev if e.get("event") == "summary"]
            goals = [g for e in ev if e.get("event") == "unstick" for g in e.get("goals", [])]
            steps = [s for g in goals if g.get("triggered") for s in g.get("steps", [])]
            yield {"segment": seg, "cell": str(run.relative_to(runs).parent), "task": f.stem.rsplit("_t", 1)[0],
                   "status": summ[-1].get("status") if summ else None, "unstick_on": "unstick" in m,
                   "goals": len(goals), "triggered": sum(bool(g.get("triggered")) for g in goals),
                   "backups": len(steps),
                   "backup_codes": sorted({s.get("error_code") for s in steps if s.get("error_code") is not None}),
                   "backup_moved_m": round(sum(s.get("distance_traveled_m") or 0 for s in steps), 3),
                   "backup_max_elapsed_s": max([s.get("elapsed_sim_s") or 0 for s in steps], default=None)}


def summary(rows: list[dict]) -> dict:
    out = {}
    for seg in ("pre", "post"):
        r = [x for x in rows if x["segment"] == seg]
        if not r:
            continue
        out[seg] = {"episodes": len(r), "unstick_on": sum(x["unstick_on"] for x in r),
                    "goals": sum(x["goals"] for x in r), "triggered": sum(x["triggered"] for x in r),
                    "backups": sum(x["backups"] for x in r),
                    "backup_codes": sorted({c for x in r for c in x["backup_codes"]}),
                    "backup_moved_m": round(sum(x["backup_moved_m"] for x in r), 3),
                    "stuck": [f'{x["cell"]} {x["task"]} triggered={x["triggered"]}' for x in r if x["status"] == "STUCK"]}
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    split = a[a.index("--split") + 1] if "--split" in a else None
    out = a[a.index("--out") + 1] if "--out" in a else None
    rows = list(episodes(Path(a[0]), split))
    res = {"note": "post-hoc analysis (事後分析)", "split": split, "summary": summary(rows), "episodes": rows}
    print(json.dumps(res["summary"], ensure_ascii=False, indent=1))
    if out:
        Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
