"""Where does the wall time of an L1 run go? (user request 2026-12-13; existing logs only). Stdlib.

Per episode cycle (wall seconds), from the event timestamps:
  reset_localize : end of the previous episode (its last log line; run start for the first) -> `health` event.
                   run_m1 does: cancel + sleep 1 s, simulator reset (teleport), 3 x (initial pose + sleep 1 s),
                   clear costmaps, sleep 2 s. 6 s of it are fixed sleeps.
  health         : `health` -> `start` (Nav2 health check, decision 2026-12-13)
  episode        : `start` -> last sample, split by the 10 Hz samples into
                   driving (moving), llm_wait (still while the LLM generates), other_still (still otherwise)
                   and pre_sample (start -> first sample)
  teardown       : last sample -> last log line (cancel + sleep 1 s, ground truth, summary, writing the log)
Nav2 is not restarted between episodes (it stays up for the whole run), so "Nav2 start-up" is 0 per episode.

    python3 experiments/v2.1_stage4/time_budget.py RUN ... --json out.json
"""
import argparse
import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import still  # noqa: E402

KEYS = ("reset_localize", "health", "pre_sample", "driving", "llm_wait", "other_still", "teardown")


def run_budget(run: Path) -> dict:
    man = json.loads((run / "manifest.json").read_text())
    t_prev = dt.datetime.fromisoformat(man["started_at"]).timestamp()
    files = sorted(run.glob("*_t*.jsonl"), key=lambda p: json.loads(p.open().readline())["at"])
    rows = []
    for f in files:
        ev = [json.loads(x) for x in f.read_text().splitlines()]
        h = next((e["at"] for e in ev if e["event"] == "health"), None)
        s = next((e["at"] for e in ev if e["event"] == "start"), None)
        smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
        end = ev[-1]["at"]
        if None in (h, s) or not smp:
            t_prev = end
            continue
        r = dict.fromkeys(KEYS, 0.0)
        r["reset_localize"] = h - t_prev
        r["health"] = s - h
        r["pre_sample"] = smp[0]["tw"] - s
        for a, b in zip(smp, smp[1:]):
            d = b["tw"] - a["tw"]
            r["driving" if not still(a) else ("llm_wait" if a["thinking"] else "other_still")] += d
        r["teardown"] = end - smp[-1]["tw"]
        r["total"] = end - t_prev
        rows.append(r)
        t_prev = end
    mean = {k: round(st.mean(r[k] for r in rows), 2) for k in KEYS + ("total",)}
    return {"run": run.name, "strategy": man["agent"].get("strategy", "S0"),
            "L": man["agent"]["llm"].get("latency_control", {}).get("target_s"), "episodes": len(rows),
            "mean_s": mean, "share": {k: round(mean[k] / mean["total"], 3) for k in KEYS}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    res = [run_budget(r) for r in a.runs]
    for r in res:
        print(r["run"], r["strategy"], r["L"], r["episodes"], r["mean_s"])
    if a.json:
        a.json.write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
