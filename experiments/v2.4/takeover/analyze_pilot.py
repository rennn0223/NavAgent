"""4B simulation pilot analysis (round 15; rules fixed in PREDICTIONS_pilot4b.md "分析方式"). Stdlib.

Per episode: success, false success (DONE but not success), status, turns, wall time, contract errors, per-reply
latency / TTFT (decision events), the first decision's error class and what happened after it.
First-decision classes: skip_find (go_to/done with an id not in memory, before any find), relation_missing (N/K find
without near, or near that is not a memory id/label -> UNKNOWN_ID_OR_LABEL), invalid (contract error), other_tool,
ok. Course after an error: corrected (a later find, then success), wrong_object (DONE on a non-answer / not success),
gave_up (ask_user / give_up), stuck (STUCK), other.

    python3 experiments/v2.4/takeover/analyze_pilot.py RUNS_DIR --out OUT.json
"""
from __future__ import annotations

import argparse
import glob
import json
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

MAIN3 = {"sofa-behind", "reception-from-c2", "sofa-from-c3"}
NK = {"N1", "N3", "N4", "K1"}


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1) + 0.5))] if xs else None


def episode(path: Path) -> dict:
    ev = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    start = next(e for e in ev if e["event"] == "start")
    summ = next(e for e in ev if e["event"] == "summary")
    task = start["task"]["id"]
    turns = [e for e in ev if e["event"] in ("turn", "contract_error")]
    first = turns[0] if turns else None
    cls = "none"
    if first is not None:
        if first["event"] == "contract_error":
            cls = "invalid"
        else:
            c, r = first["call"], first.get("result") or {}
            if c["tool"] in ("go_to", "done") and r.get("error") == "UNKNOWN_ID":
                cls = "skip_find"
            elif c["tool"] == "find" and task in NK and (not c["args"].get("near") or r.get("error")):
                cls = "relation_missing"
            elif c["tool"] == "find":
                cls = "ok"
            else:
                cls = "other_tool"
    success = bool(summ.get("success"))
    status = summ["status"]
    course = None
    if cls not in ("ok", "none"):
        later_find = any(e["event"] == "turn" and e["call"]["tool"] == "find" for e in turns[1:])
        if success:
            course = "corrected" if (later_find or cls == "relation_missing") else "succeeded_other"
        elif status == "DONE":
            course = "wrong_object"
        elif status in ("ASKED", "GAVE_UP"):
            course = "gave_up"
        elif status == "STUCK":
            course = "stuck"
        else:
            course = status.lower()
    dec = [e for e in ev if e["event"] == "decision"]
    return {"task": task, "status": status, "success": success, "false_success": status == "DONE" and not success,
            "turns": summ["turns"], "wall_s": summ.get("wall_s"), "chosen": summ.get("chosen_id"),
            "contract_errors": sum(e["event"] == "contract_error" for e in ev), "first_class": cls, "course": course,
            "first_call": None if first is None or first["event"] != "turn" else first["call"],
            "latency_s": [d["latency_s"] for d in dec if d.get("latency_s") is not None],
            "ttft_s": [d["ttft_s"] for d in dec if d.get("ttft_s") is not None],
            "file": str(path)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    rows = []
    for f in sorted(glob.glob(str(a.runs / "rep*_*/*/*/*_t0.jsonl"))):
        g = Path(f).parts[-4].split("_", 1)[1]
        rows.append({"group": g, "rep": Path(f).parts[-4].split("_")[0], **episode(Path(f))})
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    per_task = {t: {"n": len(v), "success": sum(r["success"] for r in v), "false_success": sum(r["false_success"] for r in v),
                    "by_group": {g: f"{sum(r['success'] for r in v if r['group'] == g)}/{sum(r['group'] == g for r in v)}"
                                 for g in sorted({r['group'] for r in v})},
                    "first_class": dict(Counter(r["first_class"] for r in v)),
                    "course": dict(Counter(r["course"] for r in v if r["course"])),
                    "status": dict(Counter(r["status"] for r in v)),
                    "turns_median": st.median(r["turns"] for r in v),
                    "wall_s_median": st.median(r["wall_s"] for r in v if r["wall_s"] is not None),
                    "contract_errors": sum(r["contract_errors"] for r in v)} for t, v in sorted(by.items())}
    lat = [x for r in rows for x in r["latency_s"]]
    tt = [x for r in rows for x in r["ttft_s"]]
    out = {"n": len(rows), "success": sum(r["success"] for r in rows),
           "false_success": sum(r["false_success"] for r in rows),
           "by_group": {g: {"success": sum(r["success"] for r in rows if r["group"] == g),
                            "n": sum(r["group"] == g for r in rows),
                            "wall_s_median": st.median(r["wall_s"] for r in rows if r["group"] == g)}
                        for g in sorted({r["group"] for r in rows})},
           "main3": f"{sum(r['success'] for r in rows if r['task'] in MAIN3)}/{sum(r['task'] in MAIN3 for r in rows)}",
           "nk": f"{sum(r['success'] for r in rows if r['task'] in NK)}/{sum(r['task'] in NK for r in rows)}",
           "contract_errors": sum(r["contract_errors"] for r in rows),
           "contract_error_endings": sum(r["status"] == "CONTRACT_ERROR" for r in rows),
           "latency_s": {"n": len(lat), "p10": pct(lat, .1), "p50": pct(lat, .5), "p90": pct(lat, .9), "max": max(lat, default=None)},
           "ttft_s": {"p50": pct(tt, .5), "p90": pct(tt, .9)},
           "per_task": per_task,
           "errors": [{k: r[k] for k in ("group", "rep", "task", "first_class", "first_call", "course", "status",
                                         "success", "chosen", "turns")} for r in rows if r["first_class"] not in ("ok",)]}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_task", "errors")}, ensure_ascii=False))
    for t, v in per_task.items():
        print(t, v)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
