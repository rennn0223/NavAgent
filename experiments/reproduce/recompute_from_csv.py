"""REPRODUCE.md layer 1: recompute the committed result tables from the committed per-episode CSVs. Stdlib only.

No model, no simulator, no raw logs. The episode CSVs (experiments/v2.5/results/r19, r20, r21) are what the night
analysis scripts wrote from the raw logs; this script reads them back, calls the SAME table functions
(analyze_r19.tables, analyze_r20.bank12 / si4b / checkb, analyze_r21.bank12b, r22_posthoc.clean_all) and compares
every top-level key with the committed *_tables.json / clean_pairs.json. It also reruns the round-21 si 1.1.0 rescoring
(posthoc/rescore_si110.py) from the committed final-test outputs and score file.
What this shows: the committed tables follow from the committed per-episode data and the committed scripts. It does
not re-derive the per-episode rows from the raw logs (not public) and does not rescore offline tests that need the
simulator's object dump (objects.json, not in the repo).
Fields that need the per-call latencies (not in the CSVs) are reported as "needs raw logs", not as a match.
Writing nothing into the repository: the report goes to stdout (and to --out if given, outside the repo).

    python3 experiments/reproduce/recompute_from_csv.py [--out REPORT.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "experiments" / "v2.5" / "results"
sys.path.insert(0, str(ROOT / "experiments" / "v2.5" / "night"))
sys.path.insert(0, str(ROOT / "experiments" / "v2.5" / "posthoc"))
import analyze_r19 as a19  # noqa: E402
import analyze_r20 as a20  # noqa: E402
import analyze_r21 as a21  # noqa: E402
import r22_posthoc as r22  # noqa: E402
import rescore_si110 as rs  # noqa: E402

STR = {"group", "L", "task", "status", "fallback", "first_go_to", "chosen_id", "contact_class", "spec",
       "first_find_near"}
INT = {"rep", "turns", "relation_check_blocks", "no_approach"}
FLOAT = {"episode_sim_s", "wall_s", "post_arrival_wait_s", "latency_sum_s"}
BOOL = {"success", "unstick_triggered", "next_find_has_near", "si_valid", "sent_any_goal"}
LIST = {"goals"}
def load(path: Path) -> list[dict]:
    out = []
    for raw in csv.DictReader(path.open(encoding="utf-8")):
        r = {}
        for k, v in raw.items():
            if v == "":
                r[k] = [] if k in LIST else None
            elif k in STR:
                r[k] = v
            elif k in INT:
                r[k] = int(v)
            elif k in FLOAT:
                r[k] = float(v)
            elif k in BOOL:
                r[k] = v == "True"
            elif k in LIST:
                r[k] = json.loads(v)
            else:
                raise KeyError(f"{path.name}: unknown column {k}")
        r["latencies_s"] = []
        out.append(r)
    return out


def compare(name: str, got: dict, committed: dict, needs_raw=()) -> dict:
    """Compare the recomputed table with the committed one, per top-level key and, where a path in ``needs_raw``
    points inside a key, per second-level key ("L4.G5"). Paths in ``needs_raw`` depend on the per-call latencies,
    which the CSVs do not hold: they are reported, not compared."""
    rep = {}
    for k, want in committed.items():
        split = isinstance(want, dict) and any(p.startswith(k + ".") for p in needs_raw)
        for sk, w in (want.items() if split else [(None, want)]):
            path = k if sk is None else f"{k}.{sk}"
            have = got.get(k, {}) if sk is not None else None
            if path in needs_raw:
                rep[path] = "needs raw logs"
            elif k not in got or (sk is not None and sk not in have):
                rep[path] = "MISSING"
            else:
                g = got[k] if sk is None else have[sk]
                rep[path] = "match" if json.loads(json.dumps(g)) == w else "MISMATCH"
    return {"table": name, "keys": rep}


def run() -> list[dict]:
    def table(rel):
        return json.loads((RES / rel).read_text())
    reports = []
    for seg in ("si9", "real", "ref", "supp11"):
        R = load(RES / "r19" / f"r19_{seg}_episodes.csv")
        reports.append(compare(f"r19_{seg}", a19.tables(seg, R), table(f"r19/r19_{seg}_tables.json"),
                               ("per_call_latency_median_s",)))
    R = load(RES / "r20" / "r20_bank12_episodes.csv")
    reports.append(compare("r20_bank12", {"n": len(R), **a20.bank12(R)}, table("r20/r20_bank12_tables.json")))
    R = load(RES / "r20" / "r20_si4b_episodes.csv")
    reports.append(compare("r20_si4b", {"n": len(R), **a20.si4b(R, a20.r19_base(RES / "r19"))},
                           table("r20/r20_si4b_tables.json"), ("L4.G5", "Lreal.G5")))
    R = load(RES / "r20" / "r20_checkb_episodes.csv")
    reports.append(compare("r20_checkb", {"n": len(R), **a20.checkb(R)}, table("r20/r20_checkb_tables.json")))
    R = load(RES / "r21" / "r21_bank12b_episodes.csv")
    reports.append(compare("r21_bank12b", {"n": len(R), **a21.bank12b(R)}, table("r21/r21_bank12b_tables.json")))
    reports.append(compare("r22_clean_pairs", r22.clean_all(), table("r22/clean_pairs.json")))
    score = table("final/score_final_35B_4B_keyword.json")
    tasks = json.loads((ROOT / "experiments" / "tasks" / "tasks_bank_v25_test.json").read_text())
    kinds = {t["id"]: t.get("kind") for t in tasks["tasks"]}
    runs = {}
    for name, fn in (("35B", "final_35B_si1.0.1.jsonl"), ("4B", "final_4B_si1.0.1.jsonl")):
        recs = [json.loads(x) for x in (RES / "final" / fn).read_text().splitlines() if x.strip()]
        runs[name] = rs.rescore(score["runs"][name], recs, kinds)
    reports.append(compare("final_si110_rescore", {"runs": runs},
                           {"runs": table("final/posthoc_si110_rescore.json")["runs"]}))
    return reports


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    reports = run()
    bad = 0
    for rep in reports:
        counts = {}
        for v in rep["keys"].values():
            counts[v] = counts.get(v, 0) + 1
        bad += counts.get("MISMATCH", 0) + counts.get("MISSING", 0)
        print(f"{rep['table']:<18} " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items())))
        for k, v in rep["keys"].items():
            if v != "match":
                print(f"    {k}: {v}")
    if args.out:
        args.out.write_text(json.dumps(reports, indent=1) + "\n")
    print("all recomputable keys match" if bad == 0 else f"{bad} key(s) differ")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
