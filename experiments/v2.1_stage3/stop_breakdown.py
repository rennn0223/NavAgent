"""Where does the stopped time go? (user request 2026-12-13, before the B-3b report). Stdlib.

Every 10 Hz sample interval in which the robot stands still (|v| < 0.05 m/s and |w| < 0.05 rad/s) gets one class:
  llm        : the LLM is generating (agent.thinking)
  proximity  : not thinking; inside the still stretch that ends in an ARRIVED_BY_PROXIMITY arrival
               (from the last moving sample before the arrival to the arrival event)
  nav_pause  : not thinking; Nav2 has an active goal but the robot does not move
  other      : not thinking; no active goal (gaps between tools, after cancel, before the first goal ...)
Durations in wall and sim time (sim via timing.Clock). Shares are of the episode length (first to last sample);
"stopped_while_active" (the runner's metric) is also recomputed for reference.

    python3 experiments/v2.1_stage3/stop_breakdown.py runs/<run> ... --json out.json --md out.md
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import Clock, still  # noqa: E402

CLASSES = ("llm", "proximity", "nav_pause", "other")


def episode(path: Path) -> dict | None:
    ev = [json.loads(x) for x in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp or len(smp) < 2:
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    prox_windows = []
    for a in (e for e in ev if e["event"] == "arrival" and e.get("how") == "ARRIVED_BY_PROXIMITY"):
        t_arr = a["at"]
        moving = [s["tw"] for s in smp if s["tw"] <= t_arr and not still(s)]
        prox_windows.append((moving[-1] if moving else smp[0]["tw"], t_arr))
    out = {c: {"wall": 0.0, "sim": 0.0} for c in CLASSES}
    active_wall = active_still_wall = 0.0
    for s, n, s0, s1 in zip(smp, smp[1:], sim, sim[1:]):
        dw, ds = n["tw"] - s["tw"], (s1 - s0) if None not in (s0, s1) else 0.0
        if s["nav"] == "active":
            active_wall += dw
            if still(s):
                active_still_wall += dw
        if not still(s):
            continue
        if s["thinking"]:
            c = "llm"
        elif any(a <= s["tw"] <= b for a, b in prox_windows):
            c = "proximity"
        elif s["nav"] == "active":
            c = "nav_pause"
        else:
            c = "other"
        out[c]["wall"] += dw
        out[c]["sim"] += ds
    T = {"wall": smp[-1]["tw"] - smp[0]["tw"], "sim": (sim[-1] - sim[0]) if None not in (sim[0], sim[-1]) else None}
    calls = sum(1 for e in ev if e["event"] == "decision")
    return {"episode": path.stem, "T": T, "stopped": out, "calls": calls,
            "stopped_while_active_wall": active_still_wall / active_wall if active_wall else None}


def summarise(eps: list[dict]) -> dict:
    res = {"episodes": len(eps), "calls_per_episode": round(st.mean(e["calls"] for e in eps), 2)}
    for base in ("wall", "sim"):
        tot_T = sum(e["T"][base] for e in eps)
        res[base] = {"episode_s_mean": round(tot_T / len(eps), 2)}
        for c in CLASSES:
            tot = sum(e["stopped"][c][base] for e in eps)
            res[base][c] = {"s_per_episode": round(tot / len(eps), 2), "share_pooled": round(tot / tot_T, 3)}
        all_stop = sum(sum(e["stopped"][c][base] for c in CLASSES) for e in eps)
        res[base]["stopped_share_pooled"] = round(all_stop / tot_T, 3)
        res[base]["stopped_share_median"] = round(st.median(sum(e["stopped"][c][base] for c in CLASSES) / e["T"][base]
                                                            for e in eps), 3)
    res["stopped_while_active_wall_median"] = round(st.median(e["stopped_while_active_wall"] for e in eps
                                                              if e["stopped_while_active_wall"] is not None), 3)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    out = {}
    for run in a.runs:
        eps = [e for e in (episode(p) for p in sorted(run.glob("*_t*.jsonl"))) if e]
        tasks = sorted({e["episode"].rsplit("_t", 1)[0] for e in eps})
        out[run.name] = {"all": summarise(eps),
                         "by_task": {t: summarise([e for e in eps if e["episode"].rsplit("_t", 1)[0] == t]) for t in tasks}}
    md = ["| run | episodes | calls/ep | episode s | stopped share | LLM | proximity | Nav2 pause | other | stopped while active (runner metric, median) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in out.items():
        for base in ("wall", "sim"):
            x = r["all"][base]
            md.append(f"| {name} ({base}) | {r['all']['episodes']} | {r['all']['calls_per_episode']} | {x['episode_s_mean']} | "
                      f"{x['stopped_share_pooled']} | " + " | ".join(f"{x[c]['s_per_episode']} s ({x[c]['share_pooled']})" for c in CLASSES)
                      + f" | {r['all']['stopped_while_active_wall_median'] if base == 'wall' else ''} |")
    text = "\n".join(md) + "\n"
    if a.json:
        a.json.write_text(json.dumps(out, indent=1) + "\n")
    if a.md:
        a.md.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
