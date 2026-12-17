"""Night-2 tables (round 17 A, user request 2026-12-17), same format as night1_tables.py; the "stage" column holds the
group (A, xfloor, xnear, xP2, xretry, xunstick, xpoll, xref). 事後分析 of logs; simulator truth for evaluation only
(NTB-6). No raw logs are written: one row per episode with derived fields only, plus "segment" (pre / post: cell
started before / after the external resume at 2026-12-16T23:07Z, errata E4).

    /usr/bin/python3 experiments/v2.4/night/night2_tables.py OBJECTS_JSON RUNS OUT_DIR
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_v24 as A  # noqa: E402
import night1_tables as N1  # noqa: E402

GROUPS = ("A", "xfloor", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref")
PAIRS = tuple(("A", g) for g in GROUPS[1:])
RESUME = "2026-12-16T23:07"
COLS = N1.COLS + ["segment"]


def episode_rows(objects: Path, runs: Path) -> list[dict]:
    A.STAGES = GROUPS
    R = N1.episode_rows(objects, runs)
    for r in R:
        run = next((runs / f"rep{r['rep']}_stage{r['stage']}").glob(
            ("m1" if r["task"] in N1.TASKS[:5] else "nk") + "/*/manifest.json"))
        r["segment"] = "post" if json.loads(run.read_text())["started_at"] >= RESUME else "pre"
    return R


def main() -> None:
    objects, runs, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    R = episode_rows(objects, runs)
    with (out / "night2_episodes.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(R)
    N1.PAIRS = PAIRS
    A.STAGES = GROUPS
    res = {"note": "事後分析; simulator truth for evaluation only", "n": len(R), "task_group": N1.task_stage(R),
           "paired_vs_A": N1.paired(R)}
    (out / "night2_tables.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(len(R), "episodes")


if __name__ == "__main__":
    main()
