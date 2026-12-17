#!/usr/bin/env python3
"""Post-hoc (事後分析; round 17 B, user request 2026-12-17): does the find reference point (find_ref committed vs
current) change the model's decisions, with and without the S1g gate?

Two views, both from the logs only (no model requests, no simulator):
1. Within each episode (find_shadow): for every find call, the list the model was shown (its find_ref) and the list
   the other reference point would have shown. "shown_differs" = the displayed ids (min_displayed, in order) differ;
   "top_differs" = the first id differs. Committed = the pose when the instruction was committed; for the 9
   single-step tasks it equals the instruction pose (checked per episode: committed_eq_instruction), so for
   find_ref current runs the instruction list stands in for the committed one.
2. Between paired runs (same task, same repeat) of two settings: the tool-call sequence and the target ids
   (find label, go_to id) are the same or not. A paired difference with no shown_differs in either episode cannot
   come from the reference point (it is sampling variation at temperature 0.7).

    python3 experiments/v2.4/night/findref_compare.py RUNS_N1 RUNS_N2 [--out FILE]
Pairs: night 1 stage 7 (S1, current) vs 8 (S1, committed), 8 vs 8g (gate, both committed);
night 2 xref (S1g, current) vs A (S1g, committed).
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

PAIRS = (("n1", "7", "n1", "8"), ("n1", "8", "n1", "8g"), ("n2", "xref", "n2", "A"))


def _lit(s):
    try:
        return ast.literal_eval(s) if isinstance(s, str) else s
    except (ValueError, SyntaxError):
        return None


def episode(f: Path) -> dict:
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    calls = []
    for e in ev:
        if e.get("event") != "turn":
            continue
        c = _lit(e.get("call")) or {}
        a = c.get("args") or {}
        calls.append((c.get("tool"), a.get("id") or a.get("label")))
    shadows = []
    for e in ev:
        if e.get("event") != "find_shadow":
            continue
        ref = e.get("find_ref")
        cur = (e.get("current") or {}).get("min_displayed")
        com = (e.get("committed") or {}).get("min_displayed")
        ins = (e.get("instruction") or {}).get("min_displayed")
        eq = e.get("committed_pose") is None or e.get("committed_pose") == e.get("instruction_pose")
        other_committed = com if com is not None else ins
        shown, other = (cur, other_committed) if ref == "current" else (com, cur)
        shadows.append({"label": e.get("label"), "near": e.get("near"), "find_ref": ref,
                        "committed_eq_instruction": eq, "shown": shown, "other": other,
                        "shown_differs": shown != other,
                        "top_differs": bool(shown and other and shown[0] != other[0])})
    gate = [e.get("pass") for e in ev if e.get("event") == "s1g_gate"]
    summ = [e for e in ev if e.get("event") == "summary"]
    return {"calls": calls, "shadows": shadows, "gate_pass": gate[0] if gate else None,
            "status": summ[-1].get("status") if summ else None}


def load(runs: Path, stage: str) -> dict:
    out = {}
    for run in sorted(runs.glob(f"rep*_stage{stage}/*/*/")):
        if "_interrupted_" in str(run) or not (run / "manifest.json").exists():
            continue
        rep = int(run.parent.parent.name.split("_")[0][3:])
        for f in run.glob("*_t0.jsonl"):
            out[(f.name[:-9], rep)] = episode(f)
    return out


def compare(a: dict, b: dict) -> dict:
    keys = sorted(set(a) & set(b))
    diffs, n_same = [], 0
    for k in keys:
        x, y = a[k], b[k]
        sh = any(s["shown_differs"] for s in x["shadows"] + y["shadows"])
        if x["calls"] == y["calls"]:
            n_same += 1
            continue
        diffs.append({"task": k[0], "rep": k[1], "calls_a": x["calls"], "calls_b": y["calls"],
                      "status_a": x["status"], "status_b": y["status"], "gate_a": x["gate_pass"],
                      "gate_b": y["gate_pass"], "any_shadow_differs": sh,
                      "targets_differ": [c for c in x["calls"] if c[0] == "go_to"] != [c for c in y["calls"] if c[0] == "go_to"]})
    return {"pairs": len(keys), "same_calls": n_same, "different": len(diffs),
            "different_with_shadow_difference": sum(d["any_shadow_differs"] for d in diffs),
            "different_targets": sum(d["targets_differ"] for d in diffs), "episodes": diffs}


def shadow_stats(eps: dict) -> dict:
    sh = [s for e in eps.values() for s in e["shadows"]]
    return {"episodes": len(eps), "find_calls": len(sh), "shown_differs": sum(s["shown_differs"] for s in sh),
            "top_differs": sum(s["top_differs"] for s in sh),
            "committed_ne_instruction": sum(not s["committed_eq_instruction"] for s in sh),
            "differs_by_task": sorted({f'{t}' for (t, r), e in eps.items() for s in e["shadows"] if s["shown_differs"]})}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    runs = {"n1": Path(a[0]), "n2": Path(a[1])}
    out = a[a.index("--out") + 1] if "--out" in a else None
    cache = {}

    def get(n, s):
        if (n, s) not in cache:
            cache[(n, s)] = load(runs[n], s)
        return cache[(n, s)]
    res = {"note": "post-hoc analysis (事後分析); logs only", "shadow": {}, "pairs": {}}
    for n, s in (("n1", "7"), ("n1", "8"), ("n1", "8g"), ("n2", "xref"), ("n2", "A")):
        res["shadow"][f"{n}:{s}"] = shadow_stats(get(n, s))
    for n1, s1, n2, s2 in PAIRS:
        res["pairs"][f"{n1}:{s1} vs {n2}:{s2}"] = compare(get(n1, s1), get(n2, s2))
    print(json.dumps({"shadow": res["shadow"], "pairs": {k: {x: v[x] for x in v if x != "episodes"}
                                                          for k, v in res["pairs"].items()}}, ensure_ascii=False, indent=1))
    if out:
        Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
