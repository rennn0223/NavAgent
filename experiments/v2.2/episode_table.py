"""Per-episode summary table of v2.2-style sweeps (one run dir per L/rep/group). Stdlib; logs only.

Columns: group, task, L, rep, status, success, false_arrival, episode_sim_s, blocking (registered), first_go_to,
expected (instruction-pose expected choice), retarget_class, est_pose_err_m, localise_ok, costmap_ok, final_amcl_err_m, turns (LLM decisions).
false_arrival comes from classify.py (scoring truth, as in all reports); final_amcl_err_m is the summary's est_err_m
(estimate vs truth at the end, an evaluation field).

    python3 experiments/v2.2/episode_table.py OBJECTS_JSON SWEEP_DIR --csv out.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage4"))
sys.path.insert(0, str(Path(__file__).parent))
import analyze_s0_s1 as an  # noqa: E402
import analyze_v22 as av  # noqa: E402
import classify  # noqa: E402

COLS = ["group", "task", "L", "rep", "status", "success", "false_arrival", "episode_sim_s", "blocking", "first_go_to",
        "expected", "retarget_class", "est_pose_err_m", "localise_ok", "costmap_ok", "final_amcl_err_m", "turns"]


def rows(objects: Path, sweep: Path) -> list[dict]:
    out = []
    for run in sorted(sweep.glob("L*_rep*_*/*/")):
        m = re.match(r"L([\d.]+)_rep(\d+)_(.+)", run.parent.name)
        man = json.loads((run / "manifest.json").read_text())
        group = av.group_of(man["agent"])
        cls = {e["task"]: e for e in classify.classify_run(run, objects)["episodes"]}
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            if not ev or ev[-1].get("event") != "summary":
                continue
            s, task = ev[-1], f.name.rsplit("_t", 1)[0]
            st = next(e for e in ev if e["event"] == "start")
            rw = st.get("reset_wait") or {}
            e = an.episode(f)
            d = av.episode(ev)
            out.append({"group": group, "task": task, "L": float(m.group(1)), "rep": int(m.group(2)),
                        "status": s["status"], "success": s["success"],
                        "false_arrival": bool(cls.get(task, {}).get("false_arrival")),
                        "episode_sim_s": round(e["T"]["sim"], 2), "blocking": round(e["blocking"]["sim"] / e["T"]["sim"], 4),
                        "first_go_to": d["first_go_to"], "expected": d["first_expected"],
                        "retarget_class": ",".join(r["cls"] or "?" for r in d["retargets"]),
                        "est_pose_err_m": st.get("est_pose_err_m"), "localise_ok": rw.get("localise_ok"),
                        "costmap_ok": rw.get("costmap_ok"), "final_amcl_err_m": s.get("est_err_m"),
                        "turns": s.get("turns")})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objects", type=Path)
    ap.add_argument("sweep", type=Path)
    ap.add_argument("--csv", type=Path, required=True)
    a = ap.parse_args(argv)
    rs = rows(a.objects, a.sweep)
    with a.csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, COLS)
        w.writeheader()
        w.writerows(rs)
    print(f"{len(rs)} episodes -> {a.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
