"""Analysis of the L1 x {S0, S1} x L sweep and the S1g smoke test (PREDICTIONS.md). Stdlib.

Per run (= cell): success / false arrivals / failure classes (classify.py), blocking wait share, post-arrival
confirmation delay and total stop share (CONDITIONS.md, with the speculation phase rules of PREDICTIONS.md), episode
length, overruns, find rank of the first go_to, and for S1: adoption, retargets, speculative distance (odometry
path length from spec_goal to the LLM's first go_to or the end).
Path-based metrics (share of the speculative distance that was used, extra path) need Nav2 paths: see
spec_paths.py; this script merges its output if given.

    python3 experiments/v2.1_stage4/analyze_s0_s1.py RUN ... --truth <objects.json> --json out.json --md out.md
"""
import argparse
import json
import math
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
import classify  # noqa: E402
from timing import Clock, still  # noqa: E402


def episode(path: Path) -> dict | None:
    ev = [json.loads(x) for x in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp or len(smp) < 2:
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    first_goal = min([e["at"] for e in ev if e["event"] in ("goal", "spec_goal")] or [math.inf])
    adopted = any(e["event"] == "spec_adopted" for e in ev)
    arr = [e["at"] for e in ev if e["event"] == "arrival"]
    if adopted:
        arr += [e["at"] for e in ev if e["event"] == "spec_arrival"]
    last_arr = max(arr) if arr else math.inf
    ph = {p: {"wall": 0.0, "sim": 0.0} for p in "abc"}
    stopped = {"wall": 0.0, "sim": 0.0}
    for s, n, s0, s1 in zip(smp, smp[1:], sim, sim[1:]):
        if not still(s):
            continue
        dw, ds = n["tw"] - s["tw"], (s1 - s0) if None not in (s0, s1) else 0.0
        stopped["wall"] += dw
        stopped["sim"] += ds
        if s["thinking"]:
            p = "a" if s["tw"] < first_goal else ("c" if s["tw"] >= last_arr else "b")
            ph[p]["wall"] += dw
            ph[p]["sim"] += ds
    T = {"wall": smp[-1]["tw"] - smp[0]["tw"], "sim": sim[-1] - sim[0]}
    spec = next((e for e in ev if e["event"] == "spec_goal"), None)
    spec_end = min([e["at"] for e in ev if e["event"] in ("spec_adopted", "retarget", "spec_dropped", "spec_unused")]
                   or [smp[-1]["tw"]])
    spec_dist = None
    if spec:
        pts = [(s["x"], s["y"]) for s in smp if spec["at"] <= s["tw"] <= spec_end]
        spec_dist = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    drive = sum(math.dist((a["x"], a["y"]), (b["x"], b["y"])) for a, b in zip(smp, smp[1:]))
    goals = [e for e in ev if e["event"] == "goal"]
    lc = [e["latency_control"] for e in ev if e["event"] == "decision" and e.get("latency_control")]
    gate = next((e for e in ev if e["event"] == "s1g_gate"), None)
    return {"episode": path.stem, "T": T,
            "valid": any(e["event"] == "decision" and e.get("tool") for e in ev),
            "blocking": {b: ph["a"][b] + ph["b"][b] for b in T}, "post": {b: ph["c"][b] for b in T},
            "stopped": stopped, "phases": ph,
            "spec_goal": spec and spec["id"], "spec_adopted": adopted,
            "retargets": sum(e["event"] == "retarget" for e in ev),
            "spec_arrived": any(e["event"] == "spec_arrival" for e in ev),
            "spec_dist_m": None if spec_dist is None else round(spec_dist, 2), "drive_m": round(drive, 2),
            "first_go_to_rank": goals[0].get("find_rank") if goals else None,
            "first_go_to_id": goals[0]["id"] if goals else None,
            "gate": gate and {k: gate[k] for k in ("pass", "failed", "qualifiers")},
            "calls": len(lc), "overruns": sum(bool(x.get("overrun")) for x in lc)}


def q(v):
    v = [x for x in v if x is not None]
    return {"mean": round(st.mean(v), 3), "median": round(st.median(v), 3), "n": len(v)} if v else None


def summarise(run: Path, truth: Path) -> dict:
    man = json.loads((run / "manifest.json").read_text())
    eps = [e for e in (episode(p) for p in sorted(run.glob("*_t*.jsonl"))) if e]
    cls = classify.summarise(classify.classify_run(run, truth))
    out = {"run": run.name, "strategy": man["agent"].get("strategy", "S0"),
           "L": man["agent"]["llm"].get("latency_control", {}).get("target_s"),
           "success": cls["success"], "n": cls["n"], "false_arrival": cls["false_arrival"],
           "classes": cls["classes"], "semantic_correct": cls["semantic_correct"],
           "calls": sum(e["calls"] for e in eps), "overruns": sum(e["overruns"] for e in eps)}
    for sel, E in (("all", eps), ("valid", [e for e in eps if e["valid"]])):
        r = {}
        for b in ("sim", "wall"):
            r[b] = {"blocking_share": q([e["blocking"][b] / e["T"][b] for e in E]),
                    "post_arrival_s": q([e["post"][b] for e in E]),
                    "post_arrival_share": q([e["post"][b] / e["T"][b] for e in E]),
                    "stop_share": q([e["stopped"][b] / e["T"][b] for e in E]),
                    "episode_s": q([e["T"][b] for e in E])}
        out[sel] = r
    spec = [e for e in eps if e["spec_goal"]]
    out["speculation"] = {"episodes_with_spec": len(spec),
                          "adopted": sum(e["spec_adopted"] for e in spec),
                          "retargets": sum(e["retargets"] for e in eps),
                          "spec_arrived": sum(e["spec_arrived"] for e in spec),
                          "spec_dist_m": q([e["spec_dist_m"] for e in spec]),
                          "drive_m": q([e["drive_m"] for e in eps])}
    ranks = [e["first_go_to_rank"] for e in eps if e["first_go_to_id"]]
    out["first_go_to_rank1"] = [sum(r == 1 for r in ranks), len(ranks)]
    out["episodes"] = eps
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--truth", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    res = [summarise(r, a.truth) for r in a.runs]
    md = ["| L | strategy | run | success | false arr. | blocking (sim) mean / median | post-arrival s (sim) median | "
          "stop share (sim) mean / median | episode sim s median | adopted / spec | retargets | first go_to rank 1 | overruns |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(res, key=lambda r: (r["L"] or 0, r["strategy"])):
        s = r["all"]["sim"]
        sp = r["speculation"]
        md.append(f"| {r['L']} | {r['strategy']} | `{r['run']}` | {r['success']}/{r['n']} | {r['false_arrival']} | "
                  f"{s['blocking_share']['mean']} / {s['blocking_share']['median']} | {s['post_arrival_s']['median']} | "
                  f"{s['stop_share']['mean']} / {s['stop_share']['median']} | {s['episode_s']['median']} | "
                  f"{sp['adopted']} / {sp['episodes_with_spec']} | {sp['retargets']} | "
                  f"{r['first_go_to_rank1'][0]}/{r['first_go_to_rank1'][1]} | {r['overruns']}/{r['calls']} |")
    text = "\n".join(md) + "\n"
    if a.json:
        a.json.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    if a.md:
        a.md.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
