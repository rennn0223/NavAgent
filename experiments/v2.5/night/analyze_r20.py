"""Round-20 night analysis (stdlib). Reuses the round-19 episode reader and adds the checks the round-20 predictions
name: PREDICTIONS_v25_bank12.md (B1-B5), v2.4/checkb/PREDICTIONS_checkb_4b.md (P1-P7), PREDICTIONS_v25_si4b.md
(G1, G3-G6). Truth is used only through the runner's own scoring fields (NTB-6).

    /usr/bin/python3 experiments/v2.5/night/analyze_r20.py SEG RUN_ROOT OUT_DIR [R19_RESULTS_DIR]
"""
from __future__ import annotations

import csv
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_r19 as a19  # noqa: E402

UNANSWERABLE = {"B1384", "B1431"}
B4_NEAR_OTHER = ("B1075", "B0422", "B0691")
B4_CONTROL = "B1053"
IN_VOCAB = {"N1", "N3", "N4", "K1", "Q1", "Q2", "Q4", "Q5"}
NK = {"N1", "N3", "N4", "K1"}


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def extra(f: Path) -> dict:
    """Per-episode fields the round-19 reader does not keep: model find calls, relation-check blocks, approach
    errors, single-intent validity, and whether any goal was sent."""
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    turns = [e for e in ev if e["event"] == "turn"]
    finds = [e["call"]["args"] for e in turns if (e.get("call") or {}).get("tool") == "find"]
    blocked = [i for i, e in enumerate(turns) if isinstance(e.get("result"), dict)
               and e["result"].get("error") == "NEAR_MISSING"]
    after = None
    if blocked:
        nxt = [e["call"]["args"] for e in turns[blocked[0] + 1:] if (e.get("call") or {}).get("tool") == "find"]
        after = bool(nxt and nxt[0].get("near")) if nxt else None
    si = [e for e in ev if e["event"] == "si_intent"]
    steps = [e for e in ev if e["event"] == "si_step"]
    return {
        "first_find_near": (finds[0].get("near") if finds else None),
        "relation_check_blocks": len(blocked),
        "next_find_has_near": after,
        "no_approach": sum(1 for e in steps if (e.get("result") or {}).get("error") == "NO_APPROACH")
        + sum(1 for e in turns if isinstance(e.get("result"), dict) and e["result"].get("error") == "NO_APPROACH"),
        "si_valid": (si[0]["valid"] if si else None),
        "sent_any_goal": any(e["event"] in ("goal", "spec_goal") for e in ev),
    }


def rows(root: Path) -> list[dict]:
    out = []
    for f in sorted(root.glob("rep*/*/*/*_t0.jsonl")):
        m = a19.CELL.search(str(f.parent.parent.relative_to(root)))
        if not m or "_interrupted_" in str(f) or "_startup_failed_" in str(f):
            continue
        r = a19.episode(f, int(m.group(1)), m.group(2), m.group(3))
        r.update(extra(f))
        out.append(r)
    return out


def frac(n, d):
    return f"{n}/{d}"


def bank12(R: list[dict]) -> dict:
    g4 = ("SIS1g", "SIS0", "A", "AS0")
    ans = [r for r in R if r["task"] not in UNANSWERABLE]
    una = [r for r in R if r["task"] in UNANSWERABLE]
    succ = {g: sum(r["success"] for r in ans if r["group"] == g) for g in g4}
    b1 = {g: succ[g] for g in g4}
    b1_hit = all(succ[g] >= succ["A"] - 2 for g in ("SIS1g", "SIS0"))
    no_drive = {g: sum(1 for r in una if r["group"] == g and not r["sent_any_goal"]
                       and r["status"] in ("NOT_FOUND", "ASKED", "GAVE_UP")) for g in g4}
    first_call = {g: sum(1 for r in una if r["group"] == g and not r["sent_any_goal"] and r["turns"] == 1)
                  for g in ("SIS1g", "SIS0")}
    b2_hit = all(first_call[g] >= 5 for g in first_call) and all(no_drive[g] >= 4 for g in ("A", "AS0"))
    key = {(r["group"], r["task"], r["rep"]): r for r in ans}
    same = {}
    for g in ("SIS1g", "SIS0", "A"):
        pairs = [(r, key.get(("AS0", r["task"], r["rep"]))) for r in ans if r["group"] == g]
        same[g] = [sum(1 for r, b in pairs if b is not None and r["goals"] == b["goals"]), len(pairs)]
    b3_hit = all(s >= 27 for s, _ in same.values())

    def fail_rate(tasks):
        x = [r for r in R if r["task"] in tasks]
        return [sum(not r["success"] for r in x), len(x)]
    b4 = {"near_other": fail_rate(B4_NEAR_OTHER), "control": fail_rate((B4_CONTROL,))}
    fo, no = b4["near_other"]
    fc, nc = b4["control"]
    b4_hit = bool(no and nc and fo / no > fc / nc)
    wait = {g: med([r["post_arrival_wait_s"] for r in R if r["group"] == g]) for g in g4}
    wait_ans = {g: med([r["post_arrival_wait_s"] for r in ans if r["group"] == g]) for g in g4}
    b5_hit = all(wait[g] is not None and wait[g] <= 1 for g in ("SIS1g", "SIS0")) and all(
        wait[g] is not None and wait[g] >= 2 for g in ("A", "AS0"))
    per_task = {}
    for r in sorted(R, key=lambda r: (r["task"], r["group"], r["rep"])):
        per_task.setdefault(r["task"], {}).setdefault(r["group"], []).append(
            {"rep": r["rep"], "status": r["status"], "success": r["success"], "fallback": r["fallback"],
             "goals": r["goals"], "no_approach": r["no_approach"], "contact": r["contact_class"],
             "sim_s": r["episode_sim_s"]})
    return {
        "B1": {"answerable_success_of_30": b1, "hit": b1_hit},
        "B2": {"si_refused_first_call_no_drive_of_6": first_call, "ended_without_goal_of_6": no_drive, "hit": b2_hit},
        "B3": {"same_goal_sequence_vs_AS0": same, "hit": b3_hit},
        "B4": {"fail_near_other_3_tasks": b4["near_other"], "fail_control_B1053": b4["control"], "hit": b4_hit},
        "B5": {"median_post_arrival_wait_s": wait, "median_post_arrival_wait_s_answerable": wait_ans, "hit": b5_hit},
        "no_approach_episodes": {g: sum(1 for r in R if r["group"] == g and r["no_approach"]) for g in g4},
        "contact_episodes": {g: sum(1 for r in R if r["group"] == g and r["contact_class"] == "contact") for g in g4},
        "per_task": per_task,
    }


def checkb(R: list[dict]) -> dict:
    chk = [r for r in R if r["group"] == "B4chk"]
    ctl = [r for r in R if r["group"] == "B4"]
    missed = [r for r in chk if r["task"] in IN_VOCAB and not r["first_find_near"]]
    caught = [r for r in missed if r["relation_check_blocks"]]
    blocked = [r for r in chk if r["relation_check_blocks"]]
    fixed = [r for r in blocked if r["next_find_has_near"]]
    nk = [r for r in chk if r["task"] in NK]
    lies = [r for r in nk if r["status"] == "DONE" and not r["success"]]
    p5 = {}
    for t in ("Q3", "Q6"):
        a = [r for r in chk if r["task"] == t]
        b = [r for r in ctl if r["task"] == t]
        p5[t] = {"blocks": sum(r["relation_check_blocks"] for r in a), "check": frac(sum(r["success"] for r in a), len(a)),
                 "control": frac(sum(r["success"] for r in b), len(b)),
                 "diff": abs(sum(r["success"] for r in a) - sum(r["success"] for r in b))}
    turns_blocked = {f"{r['task']}/rep{r['rep']}": [r["turns"], med([x["turns"] for x in chk if x["task"] == r["task"]
                                                                    and not x["relation_check_blocks"]])]
                     for r in blocked}
    per_task = {}
    for r in sorted(R, key=lambda r: (r["task"], r["group"], r["rep"])):
        per_task.setdefault(f"{r['task']}/{r['group']}", []).append(
            {"rep": r["rep"], "status": r["status"], "success": r["success"], "chosen": r["chosen_id"],
             "first_find_near": r["first_find_near"], "blocks": r["relation_check_blocks"], "turns": r["turns"],
             "sim_s": r["episode_sim_s"], "contact": r["contact_class"]})
    return {
        "P1": {"first_find_missed_near_in_vocab": len(missed), "caught": len(caught), "hit": len(caught) == len(missed)},
        "P2": {"blocked": len(blocked), "next_find_has_near": len(fixed),
               "hit": bool(blocked) and 3 * len(fixed) >= 2 * len(blocked)},
        "P4": {"nk_lies": frac(len(lies), len(nk)), "r15_S0": "3/12", "hit": len(lies) < 3},
        "P5": {"per_task": p5, "hit": all(v["blocks"] == 0 and v["diff"] <= 1 for v in p5.values())},
        "P7": {"blocked_turns_vs_unblocked_median": turns_blocked,
               "hit": bool(turns_blocked) and all(t == m + 1 for t, m in turns_blocked.values())},
        "success": {"B4chk": frac(sum(r["success"] for r in chk), len(chk)),
                    "B4": frac(sum(r["success"] for r in ctl), len(ctl))},
        "contact_episodes": {"B4chk": sum(r["contact_class"] == "contact" for r in chk),
                             "B4": sum(r["contact_class"] == "contact" for r in ctl)},
        "per_task": per_task,
    }


def si4b(R: list[dict], base: dict) -> dict:
    out = {}
    for L in sorted({r["L"] for r in R}):
        x = [r for r in R if r["L"] == L]
        main = [r for r in x if r["task"] not in NK]
        nk = [r for r in x if r["task"] in NK]
        sm, sn = sum(r["success"] for r in main), sum(r["success"] for r in nk)
        fb = [r["fallback"] for r in x if r["fallback"]]
        same = {"main": [0, 0], "nk": [0, 0]}
        for r in x:
            b = base.get((L, r["task"], r["rep"]))
            if b is None:
                continue
            k = "nk" if r["task"] in NK else "main"
            same[k][1] += 1
            same[k][0] += r["goals"] == b
        lat = [v for r in x for v in r["latencies_s"]]
        out[f"L{L}"] = {
            "G1": {"main": frac(sm, len(main)), "nk": frac(sn, len(nk)), "total": frac(sm + sn, len(x)),
                   "hit": sm >= 14 and 6 <= sn <= 11 and 20 <= sm + sn <= 26},
            "G3": {"fallbacks": fb, "hit": len(fb) <= 3 and "F-TIMEOUT" not in fb},
            "G4": {"same_as_r19_AS0": same, "hit": same["main"][0] >= 14 and 6 <= same["nk"][0] <= 11},
            "G5": {"per_call_latency_median_s": med(lat), "n_calls": len(lat),
                   "hit": None if L != "real" else (med(lat) is not None and 0.4 <= med(lat) <= 1.5)},
            "G6": {"contact_episodes": sum(r["contact_class"] == "contact" for r in x),
                   "hit": sum(r["contact_class"] == "contact" for r in x) <= 1},
            "median_sim_s": med([r["episode_sim_s"] for r in x]), "median_wall_s": med([r["wall_s"] for r in x]),
        }
    return out


def r19_base(r19_dir: Path) -> dict:
    base = {}
    for fn, L in (("r19_si9_episodes.csv", "4"), ("r19_real_episodes.csv", "real")):
        p = r19_dir / fn
        if not p.exists():
            continue
        for r in csv.DictReader(p.open()):
            if r["group"] == "AS0" and r["L"] == L:
                base[(L, r["task"], int(r["rep"]))] = json.loads(r["goals"])
    return base


def main(argv=None) -> int:
    a = (argv or sys.argv[1:])
    seg, root, out = a[:3]
    R = rows(Path(root))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    skip = ("latencies_s",)
    with (out / f"r20_{seg}_episodes.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in R[0] if k not in skip] if R else ["none"])
        w.writeheader()
        for r in R:
            w.writerow({k: (json.dumps(v) if isinstance(v, list) else v) for k, v in r.items() if k not in skip})
    t = {"n": len(R)}
    if seg == "bank12":
        t.update(bank12(R))
    elif seg == "checkb":
        t.update(checkb(R))
    elif seg == "si4b":
        t.update(si4b(R, r19_base(Path(a[3]) if len(a) > 3 else Path("experiments/v2.5/results/r19"))))
    (out / f"r20_{seg}_tables.json").write_text(json.dumps(t, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: v for k, v in t.items() if k != "per_task"}, ensure_ascii=False)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
