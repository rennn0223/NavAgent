"""POST-HOC diagnostic (2026-12-13, after the R2 stop at L = 8 s; not a pre-registered metric).

The proximity arrival rule (navagent/stuck.py: estimated pose within PROX_M of the target box, still within STILL_M
for STILL_S of simulated time, goal active) is evaluated only on agent ticks, and there are no ticks while an LLM
request runs. So when Nav2 stalls short of its goal, "arrival" can be logged up to one LLM call late, and the
stationary wait in between counts as blocking (phase b).

Here the same rule is applied to the 10 Hz samples. For each episode with a logged arrival:
  t_rule  = first sample time at which the rule holds for the target of that arrival
  lag     = logged arrival - t_rule (sim s)
  blocking_rule = blocking share with the last arrival moved to t_rule (still-while-thinking time between t_rule and
                  the logged arrival moves from b to c)
Reported next to the registered metric, never instead of it.

    python3 experiments/v2.1_stage4/arrival_lag.py IO/objects.json RUN ...
"""
import json
import math
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from navagent.stuck import PROX_M, STILL_M, STILL_S  # noqa: E402
from timing import Clock, still  # noqa: E402


def box_dist(b, x, y):
    return math.hypot(max(b[0] - x, 0, x - b[2]), max(b[1] - y, 0, y - b[3]))


def episode(path: Path, boxes: dict) -> dict | None:
    ev = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp or len(smp) < 2 or ev[-1].get("event") != "summary":
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    first_goal = min([e["at"] for e in ev if e["event"] in ("goal", "spec_goal")] or [math.inf])
    adopted = any(e["event"] == "spec_adopted" for e in ev)
    arrs = [e for e in ev if e["event"] == "arrival" or (adopted and e["event"] == "spec_arrival")]
    if not arrs:
        return None
    last = max(arrs, key=lambda e: e["at"])
    target = last.get("target") or last.get("id")
    b = boxes.get(target)
    if b is None:
        return None
    # earliest sample (after the last goal was sent before this arrival) where the rule holds
    goals = [e["at"] for e in ev if e["event"] in ("goal", "spec_goal") and e["at"] <= last["at"]]
    g0 = max(goals) if goals else first_goal
    t_rule = None
    for i, s in enumerate(smp):
        if s["tw"] < g0 or s["tw"] > last["at"] or s.get("ex") is None:
            continue
        if box_dist(b, s["ex"], s["ey"]) > PROX_M:
            continue
        win = [p for p, ps in zip(smp[:i + 1], sim[:i + 1]) if ps is not None and sim[i] - ps <= STILL_S]
        if sim[i] - sim[smp.index(win[0])] < STILL_S - 0.15:
            continue
        if all(math.hypot(p["ex"] - s["ex"], p["ey"] - s["ey"]) < STILL_M for p in win if p.get("ex") is not None):
            t_rule = s["tw"]
            break
    T = sim[-1] - sim[0]
    b_reg = b_rule = 0.0
    t_rule_eff = min(t_rule, last["at"]) if t_rule is not None else last["at"]
    for s, n, s0, s1 in zip(smp, smp[1:], sim, sim[1:]):
        if s0 is None or s1 is None or not (still(s) and s["thinking"]):   # phases a + b
            continue
        if s["tw"] < last["at"]:
            b_reg += s1 - s0
        if s["tw"] < t_rule_eff:
            b_rule += s1 - s0
    lag = None if t_rule is None else round(ck.sim(last["at"]) - ck.sim(t_rule), 2)
    return {"lag_sim_s": lag, "blocking": b_reg / T, "blocking_rule": b_rule / T}


def run_key(m: dict) -> str:
    """Group and L of a run; v2.2 groups by find_ref (S1-old / S1-v2.2)."""
    ref = {"current": "-old", "instruction": "-v2.2"}.get(m["agent"].get("find_ref"), "")
    strat = m["agent"].get("strategy", "S0")
    return f'{strat}{ref if strat != "S0" else ""} L={m["agent"]["llm"].get("latency_control", {}).get("target_s")}'


def summarise(rows: list[dict]) -> dict:
    """Cell summary; a cell without any logged arrival (e.g. all STUCK) gives n = 0 and None medians."""
    lags = [e["lag_sim_s"] for e in rows if e["lag_sim_s"] is not None]
    med = (lambda xs: round(st.median(xs), 3) if xs else None)
    return {"n": len(rows),
            "blocking_median_registered_approx": med([e["blocking"] for e in rows]),
            "blocking_median_rule_at_10hz": med([e["blocking_rule"] for e in rows]),
            "lag_sim_s_median": round(st.median(lags), 2) if lags else None,
            "lag_sim_s_max": max(lags) if lags else None, "lag_measured": len(lags),
            "lag_over_1s": sum(l > 1 for l in lags)}


def main(argv=None) -> int:
    argv = list(argv or sys.argv[1:])
    dest = Path(__file__).with_name("arrival_lag.json")     # default: the stage-4 result file
    if "--json" in argv:                                      # other runs (v2.2, dev runs) write elsewhere
        i = argv.index("--json")
        dest = Path(argv[i + 1])
        del argv[i:i + 2]
    boxes = {o["id"]: o["box"] for o in json.loads(Path(argv[0]).read_text())["objects"]}
    rows: dict[str, list] = {}
    runs: dict[str, list] = {}
    for r in map(Path, argv[1:]):             # runs of the same group and L are merged (v2.2: one dir per rep)
        key = run_key(json.loads((r / "manifest.json").read_text()))
        runs.setdefault(key, []).append(r.name)
        rows.setdefault(key, []).extend({**e, "episode": f"{r.name}/{f.name}"}
                                        for f in sorted(r.glob("*_t?.jsonl")) if (e := episode(f, boxes)))
    out = {}
    for key in rows:
        rr = runs[key]
        out[key] = {"run": rr[0] if len(rr) == 1 else rr, **summarise(rows[key])}
        print(key, out[key])
        if len(rr) > 1:
            out[key]["episodes"] = [{"episode": e["episode"], "lag_sim_s": e["lag_sim_s"]} for e in rows[key]]
    dest.write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
