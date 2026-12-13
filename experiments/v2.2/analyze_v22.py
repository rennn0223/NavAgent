"""v2.2 analysis (PREDICTIONS_v2.2.md, user decisions 2026-12-14). Stdlib; reads run logs only (no truth).

Expected choice of a decision = in the `find_shadow` event of the last find before that decision, the "instruction"
output's object with the minimum displayed distance, first listed on ties (single object). Sensitivity version:
the whole tie set (`min_displayed`).

Per cell (group x task x L):
- deviation: first go_to != expected choice (tie-set version: first go_to not in the tie set);
  an episode whose first go_to has no find before it is counted separately ("no_find"), not as a deviation;
- retargets (a) to != expected, (b) to == expected; (b) with the speculation not on the first listed object
  (e.g. the first had no legal approach pose) is also listed separately ("b_spec_not_first");
- every go_to == expected (instruction pose) and == the expected choice of the output the LLM saw;
- S0 shadow agreement (instruction output == current output);
- S1-v2.2 first go_to == S0 majority (per task, 6 episodes over both L; tie -> L1 choice).

    python3 experiments/v2.2/analyze_v22.py RUN_DIR ... [--json out.json]
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

MAIN = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")
L1_S0_CHOICE = {"sofa-behind": "SM_Sofa9_331", "reception-from-c2": "SM_ReceptionInscription2",
                "sofa-from-c2": "SM_Sofa8_330", "sofa-from-c3": "SM_Sofa11_333", "info-desk": "SM_InformationDesk_A_232"}


def group_of(agent: dict) -> str:
    s = agent.get("strategy", "S0")
    if s == "S0":
        return "S0"
    return f"{s}-v2.2" if agent.get("find_ref") == "instruction" else f"{s}-old"


def expected(shadow: dict, which: str = "instruction") -> tuple[str | None, list[str]]:
    ties = shadow[which]["min_displayed"]
    return (ties[0] if ties else None), ties


def episode(events: list[dict]) -> dict:
    """Decision-level facts of one episode log (events in log order)."""
    last_shadow = None
    spec = next((e for e in events if e["event"] == "spec_goal"), None)
    out = {"first_go_to": None, "first_expected": None, "first_ties": [], "no_find": False, "go_tos": [],
           "retargets": [], "shadow_agree": [], "spec": spec["id"] if spec else None}
    for e in events:
        if e["event"] == "find_shadow":
            last_shadow = e
            out["shadow_agree"].append(e["instruction"] == e["current"])
        elif e["event"] == "retarget":
            exp, ties = expected(last_shadow) if last_shadow else (None, [])
            first = last_shadow["instruction"]["ids"][0] if last_shadow and last_shadow["instruction"]["ids"] else None
            out["retargets"].append({"to": e["to"], "spec": e["id"], "expected": exp, "ties": ties,
                                     "cls": None if exp is None else ("a" if e["to"] != exp else "b"),
                                     "cls_ties": None if exp is None else ("a" if e["to"] not in ties else "b"),
                                     "spec_not_first": e["id"] != first})
        elif e["event"] == "turn" and e["call"]["tool"] == "go_to":
            gid = e["call"]["args"].get("id")
            if last_shadow is None:
                rec = {"id": gid, "expected": None, "ties": [], "seen_expected": None}
            else:
                exp, ties = expected(last_shadow)
                seen = expected(last_shadow, "instruction" if last_shadow["find_ref"] == "instruction" else "current")[0]
                rec = {"id": gid, "expected": exp, "ties": ties, "seen_expected": seen}
            out["go_tos"].append(rec)
            if out["first_go_to"] is None:
                out["first_go_to"], out["first_expected"], out["first_ties"] = gid, rec["expected"], rec["ties"]
                out["no_find"] = last_shadow is None
    return out


def load(run: Path, skipped: list | None = None) -> tuple[str, float, dict[str, list[dict]]]:
    man = json.loads((run / "manifest.json").read_text())
    L = man["agent"]["llm"].get("latency_control", {}).get("target_s")
    eps = defaultdict(list)
    for f in sorted(run.glob("*_t*.jsonl")):
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        if not ev or ev[-1].get("event") != "summary":
            if skipped is not None:
                skipped.append(f"{run.name}/{f.name}")
            continue
        eps[f.name.rsplit("_t", 1)[0]].append(episode(ev))
    return group_of(man["agent"]), L, eps


def cell(eps: list[dict]) -> dict:
    with_go = [e for e in eps if e["first_go_to"] is not None]
    judged = [e for e in with_go if not e["no_find"]]
    rts = [r for e in eps for r in e["retargets"]]
    gts = [g for e in eps for g in e["go_tos"] if g["expected"] is not None]
    sh = [a for e in eps for a in e["shadow_agree"]]
    return {"n": len(eps), "no_go_to": len(eps) - len(with_go), "no_find": len(with_go) - len(judged),
            "deviation": sum(e["first_go_to"] != e["first_expected"] for e in judged),
            "deviation_ties": sum(e["first_go_to"] not in e["first_ties"] for e in judged),
            "retargets": len(rts), "a": sum(r["cls"] == "a" for r in rts), "b": sum(r["cls"] == "b" for r in rts),
            "a_ties": sum(r["cls_ties"] == "a" for r in rts), "b_ties": sum(r["cls_ties"] == "b" for r in rts),
            "b_spec_not_first": sum(r["cls"] == "b" and r["spec_not_first"] for r in rts),
            "go_to_eq_expected": f"{sum(g['id'] == g['expected'] for g in gts)}/{len(gts)}",
            "go_to_in_ties": f"{sum(g['id'] in g['ties'] for g in gts)}/{len(gts)}",
            "go_to_eq_seen_expected": f"{sum(g['id'] == g['seen_expected'] for g in gts)}/{len(gts)}",
            "shadow_agree": f"{sum(sh)}/{len(sh)}",
            "first_go_to": dict(Counter(e["first_go_to"] for e in with_go))}


def analyse(runs: list[Path]) -> dict:
    data = defaultdict(lambda: defaultdict(list))       # group -> (task, L) -> episodes
    skipped: list[str] = []
    for r in runs:
        g, L, eps = load(r, skipped)
        for task, es in eps.items():
            data[g][(task, L)] += es
    out = {"skipped_no_summary": {"n": len(skipped), "files": skipped},
           "cells": {}, "totals_main": {}, "s0_majority": {}, "v22_vs_s0_majority": {}}
    for g, cells in data.items():
        for (task, L), es in sorted(cells.items()):
            out["cells"][f"{g} | {task} | L={L:g}"] = cell(es)
        main = [e for (task, _), es in cells.items() if task in MAIN for e in es]
        out["totals_main"][g] = {k: v for k, v in cell(main).items() if k != "first_go_to"}
    for task in sorted({t for cells in data.values() for (t, _) in cells}):
        c = Counter(e["first_go_to"] for (t, _), es in data.get("S0", {}).items() if t == task for e in es
                    if e["first_go_to"] is not None)
        top = c.most_common(2)
        if top and (len(top) == 1 or top[0][1] > top[1][1]):
            out["s0_majority"][task] = {"id": top[0][0], "source": "this round S0", "counts": dict(c)}
        else:
            out["s0_majority"][task] = {"id": L1_S0_CHOICE.get(task), "source": "L1 (no majority)", "counts": dict(c)}
    for g in [g for g in data if g.endswith("-v2.2")]:
        rows = {}
        for (task, L), es in sorted(data[g].items()):
            want = out["s0_majority"].get(task, {}).get("id")
            rows[f"{task} | L={L:g}"] = f"{sum(e['first_go_to'] == want for e in es)}/{len(es)}"
        main = [e for (task, _), es in data[g].items() if task in MAIN for e in es]
        rows["main_total"] = f"{sum(e['first_go_to'] == out['s0_majority'].get(t, {}).get('id') for (t, _), es in data[g].items() if t in MAIN for e in es)}/{len(main)}"
        out["v22_vs_s0_majority"][g] = rows
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    out = analyse(a.runs)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.json:
        a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
