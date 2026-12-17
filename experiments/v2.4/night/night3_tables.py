"""Night-3 tables (round 17, user request 2026-12-17): one CSV row per episode (derived fields only, no raw logs) and
the per-group table plus prediction checks C1-C7 from analyze_n23.py. 事後分析 of logs; simulator truth for evaluation
only (NTB-6).

    /usr/bin/python3 experiments/v2.4/night/night3_tables.py OBJECTS_JSON RUNS OUT_DIR
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_n23 as N  # noqa: E402

GROUPS = N.N3_GROUPS + ("Ainstr",)
COLS = ["group", "part", "task", "rep", "status", "success", "false_report", "episode_sim_s", "turns", "first_go_to",
        "chosen_id", "path_m", "retries", "unstick_triggered", "unstick_backups", "unstick_backups_ok",
        "contact_class", "min_clear_m", "t_leave_s", "start_class", "after_class"]


def csv_rows(R: list[dict]) -> list[dict]:
    out = [{k: (int(r[k]) if isinstance(r.get(k), bool) else r.get(k)) for k in COLS} for r in R]
    return sorted(out, key=lambda x: (GROUPS.index(x["group"]), N.SUPP.index(x["task"]), x["rep"]))


def main() -> None:
    objects, runs, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    R = N.rows(objects, runs)
    with (out / "night3_episodes.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(csv_rows(R))
    T = N.group_table(R, GROUPS, N.SUPP)
    res = {"note": "事後分析; simulator truth for evaluation only", "n": len(R), "groups": T,
           "prediction_checks": N.checks_n3(T, R)}
    (out / "night3_tables.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(len(R), "episodes")


if __name__ == "__main__":
    main()
