"""Upper bound for speculative motion (S2), from existing logs only (user decision 2026-12-13, reply on
docs/PROPOSAL_latency_axis.md, item 1). No new runs, no strategy code. Stdlib.

Only the "llm" stop class of stop_breakdown.py is split (robot still AND the LLM is generating):
  a_start : before the first navigation goal is sent (first `goal` event)
  b_mid   : from the first goal to the LAST arrival event (go_to in progress, re-targeting, finding again)
  c_end   : after the last arrival event (SUCCEEDED or ARRIVED_BY_PROXIMITY) to the end of the episode
Episodes without any goal: everything is a_start. Episodes with goals but no arrival: everything after the first
goal is b_mid.
Speculative motion can recover at most a_start and part of b_mid; c_end cannot be recovered. The bound reported is
(a_start + b_mid) / episode length, per episode (mean and median) and pooled, in sim time (primary) and wall time,
for all episodes and for episodes with >= 1 valid action (experiments/CONDITIONS.md stop-share definition).
It is an upper bound on STOPPED time that could become driving time, not on episode time saved: driving during
the wait shortens the later drive by at most the distance covered, which is less when the guess is wrong.

    python3 experiments/v2.1_stage3/upper_bound.py --json out.json --md out.md
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import Clock, still  # noqa: E402

RUNS = {"Qwen3.5-4B": "20261213T065446Z_6aa145c6", "Qwen4-35B-A3B": "20261213T063635Z_38f0608f",
        "Qwen3.5-27B": "20261213T071013Z_29638a20"}
PHASES = ("a_start", "b_mid", "c_end")


def episode(path: Path) -> dict | None:
    ev = [json.loads(x) for x in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp or len(smp) < 2:
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    goals = [e["at"] for e in ev if e["event"] == "goal"]
    arrivals = [e["at"] for e in ev if e["event"] == "arrival"]
    t_goal = goals[0] if goals else float("inf")
    t_arr = arrivals[-1] if arrivals else float("inf")
    out = {p: {"wall": 0.0, "sim": 0.0} for p in PHASES}
    for s, n, s0, s1 in zip(smp, smp[1:], sim, sim[1:]):
        if not (still(s) and s["thinking"]):
            continue
        p = "a_start" if s["tw"] < t_goal else ("c_end" if s["tw"] >= t_arr else "b_mid")
        out[p]["wall"] += n["tw"] - s["tw"]
        out[p]["sim"] += (s1 - s0) if None not in (s0, s1) else 0.0
    T = {"wall": smp[-1]["tw"] - smp[0]["tw"], "sim": (sim[-1] - sim[0]) if None not in (sim[0], sim[-1]) else None}
    valid = any(e["event"] == "decision" and e.get("tool") for e in ev)
    status = next((e.get("status") for e in ev if e["event"] == "summary"), None)
    return {"episode": path.stem, "T": T, "llm": out, "valid": valid, "status": status,
            "goals": len(goals), "arrivals": len(arrivals)}


def summarise(eps: list[dict]) -> dict:
    res = {"episodes": len(eps)}
    for base in ("sim", "wall"):
        r = {}
        for p in PHASES + ("a+b", "llm_total"):
            ps = {"a+b": ("a_start", "b_mid"), "llm_total": PHASES}.get(p, (p,))
            per = [sum(e["llm"][q][base] for q in ps) / e["T"][base] for e in eps]
            r[p] = {"s_per_episode": round(st.mean(sum(e["llm"][q][base] for q in ps) for e in eps), 2),
                    "share_mean": round(st.mean(per), 3), "share_median": round(st.median(per), 3),
                    "share_pooled": round(sum(sum(e["llm"][q][base] for q in ps) for e in eps)
                                          / sum(e["T"][base] for e in eps), 3)}
        r["episode_s_mean"] = round(st.mean(e["T"][base] for e in eps), 2)
        res[base] = r
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", type=Path, default=ROOT / "experiments" / "nav2_agent" / "runs")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    out = {}
    for model, run in RUNS.items():
        eps = [e for e in (episode(p) for p in sorted((a.runs_dir / run).glob("*_t*.jsonl"))) if e]
        tasks = sorted({e["episode"].rsplit("_t", 1)[0] for e in eps})
        out[model] = {"run": run, "all": summarise(eps), "valid": summarise([e for e in eps if e["valid"]]),
                      "by_task_sim_a+b_mean": {t: summarise([e for e in eps if e["episode"].startswith(t + "_t")])["sim"]["a+b"]["share_mean"]
                                               for t in tasks},
                      "episodes": eps}
    md = ["| model | set | n | time | LLM stop total | (a) start | (b) mid | (c) end | **(a)+(b) mean / median / pooled** |",
          "|---|---|---|---|---|---|---|---|---|"]
    for model, r in out.items():
        for sel in ("all", "valid"):
            x = r[sel]
            for base in ("sim", "wall"):
                y = x[base]
                cell = lambda p: f"{y[p]['s_per_episode']} s ({y[p]['share_mean']})"
                md.append(f"| {model} | {sel} | {x['episodes']} | {base} | {cell('llm_total')} | {cell('a_start')} | "
                          f"{cell('b_mid')} | {cell('c_end')} | **{y['a+b']['share_mean']} / {y['a+b']['share_median']} / "
                          f"{y['a+b']['share_pooled']}** |")
    text = "\n".join(md) + "\n\n(s per episode = mean seconds; share in brackets = mean of per-episode shares)\n"
    if a.json:
        a.json.write_text(json.dumps(out, indent=1) + "\n")
    if a.md:
        a.md.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
