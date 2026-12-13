"""B-3b predictions in SIMULATED time (written before B-3b runs). Stdlib.

Same stop-share model as docs/MODEL_PREDICTION.md section 4, but every quantity in sim time, because B-3b holds
each reply until the simulator clock has advanced the target latency L (run_m1 --target-latency-dist):
  per v1.2 oracle episode (the base): sim length T, stopped sim time, and per LLM call its sim duration d_i and
  the share s_i of it the robot stood still (10 Hz samples; wall -> sim by timing.Clock)
  projected: extra = sum_i (L_i - d_i) * s_i, stop share = (stopped + extra) / (T + extra)
  L_i = the model's B-3a median completion time for that decision type (b3a_latency_dist.json); the runs draw L
  at random from the full distribution, so episode-level spread is wider than this median projection.
Assumes the same decisions and robot behaviour as v1.2 (K and s unchanged); a different model changes both,
which is exactly what B-3b tests.

    python3 experiments/v2.1_stage3/predict_b3b.py --base runs/20261212T180114Z_3d70ad97
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import Clock, still  # noqa: E402


def episode_sim(path: Path):
    ev = [json.loads(x) for x in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp:
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    T = sim[-1] - sim[0]
    stopped = sum(b - a for s, a, b in zip(smp, sim, sim[1:]) if still(s))
    calls = []
    for d in (e for e in ev if e["event"] == "decision"):
        if d.get("t_send") is None or d.get("t_done") is None:
            continue
        inside = [s for s in smp if d["t_send"] <= s["tw"] <= d["t_done"]]
        sf = sum(still(s) for s in inside) / len(inside) if inside else 1.0
        calls.append({"tool": d.get("tool"), "d": ck.sim(d["t_done"]) - ck.sim(d["t_send"]), "s": sf})
    return {"T": T, "stopped": stopped, "calls": calls, "rate": ck.rate}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--dist", type=Path, default=ROOT / "experiments" / "v2.1_stage2" / "b3a_latency_dist.json")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("predictions_b3b.json"))
    a = ap.parse_args(argv)
    eps = [e for e in (episode_sim(p) for p in sorted(a.base.glob("*_t*.jsonl"))) if e]
    dist = json.loads(a.dist.read_text())["models"]
    calls = [c for e in eps for c in e["calls"]]
    out = {"base_run": a.base.name, "episodes": len(eps), "calls": len(calls),
           "base_sim": {"stop_share_median": round(st.median(e["stopped"] / e["T"] for e in eps), 3),
                        "call_sim_s_median": round(st.median(c["d"] for c in calls), 3),
                        "still_share_of_calls": round(sum(c["d"] * c["s"] for c in calls) / sum(c["d"] for c in calls), 3),
                        "episode_sim_s_median": round(st.median(e["T"] for e in eps), 1)},
           "models": {}}
    for m, v in dist.items():
        lat = v["by_tool_median_s"]
        pr = []
        for e in eps:
            extra = sum((lat.get(c["tool"], v["median_s"]) - c["d"]) * c["s"] for c in e["calls"])
            T = e["T"] + extra
            llm = sum(lat.get(c["tool"], v["median_s"]) * c["s"] for c in e["calls"])
            pr.append(((e["stopped"] + extra) / T, llm / T, T))
        out["models"][m] = {"L_by_tool_s": lat, "stop_share_sim": round(st.median(p[0] for p in pr), 3),
                            "llm_wait_share_sim": round(st.median(p[1] for p in pr), 3),
                            "episode_sim_s": round(st.median(p[2] for p in pr), 1)}
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
