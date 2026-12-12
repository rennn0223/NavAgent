"""B-3 question without a simulator rerun: how much stop-and-wait would each model cause? Stdlib only.

From the v1.2 episodes (10 Hz samples + decision events): for each LLM call, its wall duration and the share
of it the robot stood still (v < 0.05 m/s and w < 0.05 rad/s). Stopped time that overlaps an LLM call is
"waiting for the LLM"; the rest of the stopped time is not attributed to the LLM.
Projection for a model M: each call's duration is replaced by M's median completion time for that decision
type (B-3a replay, warm), with the same still share; the episode grows by the extra still time only (calls made
while driving overlap with motion). This assumes the same decisions and the same robot behaviour, i.e. it only
answers "how big is the latency lever", not how the task outcome would change (that is B-3b).

    python3 experiments/v2.1_stage2/latency_impact.py --b3a <b3a summary json> --json out.json --md out.md <run dir>...
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import still  # noqa: E402

# Configs whose latencies are projected; the replay medians are warm (see REPORT on Qwen4 warm-up).
CONFIGS = ["q35_4b_pc_on", "qwen4_pc_on", "q35_27b_pc_on"]


def episode(path: Path) -> dict | None:
    ev = [json.loads(line) for line in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp:
        return None
    tw = [s["tw"] for s in smp]
    calls = []
    for d in (e for e in ev if e["event"] == "decision"):
        if d.get("t_send") is None or d.get("t_done") is None:
            continue
        inside = [s for s in smp if d["t_send"] <= s["tw"] <= d["t_done"]]
        sf = sum(still(s) for s in inside) / len(inside) if inside else 1.0
        calls.append({"tool": d.get("tool"), "dur": d["t_done"] - d["t_send"], "still_frac": sf})
    T = tw[-1] - tw[0]
    dt = [b - a for a, b in zip(tw, tw[1:])]
    stopped = sum(d for s, d in zip(smp, dt) if still(s))
    llm_still = sum(c["dur"] * c["still_frac"] for c in calls)
    return {"episode": path.stem, "T": T, "stopped": stopped, "llm_still": llm_still, "calls": calls}


def project(ep: dict, lat: dict) -> dict:
    extra = 0.0
    for c in ep["calls"]:
        new = lat.get(c["tool"], lat.get("_all"))
        extra += (new - c["dur"]) * c["still_frac"]
    T = ep["T"] + extra
    stopped = ep["stopped"] + extra
    return {"T": T, "stopped_frac": stopped / T, "llm_wait_frac": (ep["llm_still"] + extra) / T}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--b3a", required=True, type=Path)
    ap.add_argument("--json", required=True, type=Path)
    ap.add_argument("--md", required=True, type=Path)
    a = ap.parse_args(argv)
    b3a = json.loads(a.b3a.read_text())
    lats = {}
    for c in CONFIGS:
        if c not in b3a:
            continue
        s = b3a[c]["summary"]["first"]
        lats[c] = {t: v["total_s"] for t, v in s["by_tool"].items()}
        lats[c]["_all"] = s["total_s"]
    out, md = {}, []
    for run in a.runs:
        eps = [e for e in (episode(p) for p in sorted(run.glob("*_t*.jsonl"))) if e]
        calls = [c for e in eps for c in e["calls"]]
        logged = {t: st.median([c["dur"] for c in calls if c["tool"] == t]) for t in sorted({c["tool"] for c in calls if c["tool"]})}
        row = {"episodes": len(eps), "calls": len(calls),
               "logged_call_s_median": {k: round(v, 3) for k, v in logged.items()},
               "still_share_of_call_time": round(sum(c["dur"] * c["still_frac"] for c in calls) / sum(c["dur"] for c in calls), 3),
               "as_run": {"stopped_frac": round(st.median(e["stopped"] / e["T"] for e in eps), 3),
                          "llm_wait_frac": round(st.median(e["llm_still"] / e["T"] for e in eps), 3),
                          "episode_s": round(st.median(e["T"] for e in eps), 1)},
               "projected": {}}
        for c, lat in lats.items():
            pr = [project(e, lat) for e in eps]
            row["projected"][c] = {"stopped_frac": round(st.median(p["stopped_frac"] for p in pr), 3),
                                   "llm_wait_frac": round(st.median(p["llm_wait_frac"] for p in pr), 3),
                                   "episode_s": round(st.median(p["T"] for p in pr), 1),
                                   "call_s": {k: round(v, 3) for k, v in lat.items()}}
        out[run.name] = row
        md.append(f"### {run.name} ({row['episodes']} episodes, {row['calls']} LLM calls; "
                  f"{row['still_share_of_call_time']:.0%} of LLM call time was spent standing still)\n")
        md.append("| latency source | call s: find / go_to / wait / done | stopped share of episode | waiting-for-LLM share | episode s (median, wall) |")
        md.append("|---|---|---|---|---|")
        lg = row["logged_call_s_median"]
        ar = row["as_run"]
        md.append(f"| as run (Qwen4, simulator on) | {' / '.join(str(lg.get(k)) for k in ('find', 'go_to', 'wait', 'done'))} | "
                  f"{ar['stopped_frac']} | {ar['llm_wait_frac']} | {ar['episode_s']} |")
        for c, p in row["projected"].items():
            cs = p["call_s"]
            md.append(f"| {c} (B-3a, simulator off) | {' / '.join(str(cs.get(k)) for k in ('find', 'go_to', 'wait', 'done'))} | "
                      f"{p['stopped_frac']} | {p['llm_wait_frac']} | {p['episode_s']} |")
        md.append("")
    a.json.write_text(json.dumps(out, indent=1))
    a.md.write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
