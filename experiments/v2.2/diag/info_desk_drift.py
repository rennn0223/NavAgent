"""POST-HOC diagnostic (overnight item 2b, 2026-12-14): AMCL error over time in info-desk episodes, S0 vs S1.

Error = |estimate - truth| per 10 Hz sample. The truth (x, y in the samples) is an evaluation field: used here only
for this post-hoc diagnosis, never by the agent. Episodes: L1 stage-4 runs (S0, S1 at L = 1, 2, 4, 8 s; S1 there is
S1-old) and the v2.2 formal runs (S0, S1-old, S1-v2.2 at L = 4, 8 s).
Per episode: error at start / end of the speculative motion / arrival / done, truth path length, turning (|w| dt
integrated over sim time), final error (summary est_err_m).

    /usr/bin/python3 experiments/v2.2/diag/info_desk_drift.py OUT_DIR RUN ...
"""
from __future__ import annotations

import json
import math
import statistics as st
import sys
from pathlib import Path

SPEC_END = ("spec_adopted", "retarget", "spec_unused", "spec_dropped")


def group(agent: dict, run: Path) -> str:
    s = agent.get("strategy", "S0")
    if s == "S0":
        return "S0"
    return "S1-v2.2" if agent.get("find_ref") == "instruction" else "S1-old"


def episode(p: Path) -> dict | None:
    ev = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
    if not ev or ev[-1].get("event") != "summary":
        return None
    man = json.loads((p.parent / "manifest.json").read_text())
    smp = [s for s in next(e for e in ev if e["event"] == "samples")["samples"] if s.get("ex") is not None]
    t0 = smp[0]["sim_t"]

    def err_at(tw):
        s = min(smp, key=lambda s: abs(s["tw"] - tw))
        return round(math.hypot(s["ex"] - s["x"], s["ey"] - s["y"]), 3), round(s["sim_t"] - t0, 2)

    sp = next((e for e in ev if e["event"] == "spec_goal"), None)
    se = next((e for e in ev if e["event"] in SPEC_END), None)
    arr = [e for e in ev if e["event"] in ("arrival", "spec_arrival")]
    done = next((e for e in ev if e["event"] == "turn" and e["call"]["tool"] == "done"), None)
    path = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(smp, smp[1:]))
    turn = sum(abs(a["w"]) * (b["sim_t"] - a["sim_t"]) for a, b in zip(smp, smp[1:]))
    rec = {"run": p.parent.name, "group": group(man["agent"], p.parent),
           "L": man["agent"]["llm"]["latency_control"]["target_s"], "success": ev[-1]["success"],
           "status": ev[-1]["status"], "path_m": round(path, 2), "turn_rad": round(turn, 2),
           "final_err_m": ev[-1].get("est_err_m"), "err_start": err_at(smp[0]["tw"])[0],
           "series": [(round(s["sim_t"] - t0, 2), round(math.hypot(s["ex"] - s["x"], s["ey"] - s["y"]), 3)) for s in smp[::5]]}
    if sp and se:
        rec["spec"] = {"t_start": err_at(sp["at"])[1], "t_end": err_at(se["at"])[1], "err_end": err_at(se["at"])[0],
                       "how": se["event"]}
    if arr:
        a = arr[-1]
        rec["arrival"] = {"t": err_at(a["at"])[1], "err": err_at(a["at"])[0]}
    if done:
        rec["done"] = {"t": err_at(done["at"])[1], "err": err_at(done["at"])[0]}
    return rec


def main(out: Path, runs: list[Path]) -> int:
    out.mkdir(parents=True, exist_ok=True)
    recs = [r for run in runs for f in sorted(run.glob("info-desk_t*.jsonl")) if (r := episode(f))]
    (out / "info_desk_drift.json").write_text(json.dumps(recs, indent=1) + "\n")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    groups = ["S0", "S1-old", "S1-v2.2"]
    col = {True: "#257de0", False: "#f47230"}            # reference palette slots 1-2: success / failure
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, g in zip(axes, groups):
        rs = [r for r in recs if r["group"] == g]
        for r in rs:
            t, e = zip(*r["series"])
            ax.plot(t, e, color=col[r["success"]], lw=1.2, alpha=0.8)
            if "spec" in r:
                ax.plot([r["spec"]["t_end"]], [r["spec"]["err_end"]], "o", ms=6, mfc="white", mec="#555555")
            if "done" in r:
                ax.plot([r["done"]["t"]], [r["done"]["err"]], "s", ms=6, color=col[r["success"]], mec="white")
        ax.set_title(f"{g} (n = {len(rs)})", fontsize=11)
        ax.set_xlabel("sim time since start (s)")
        ax.grid(color="#e5e5e5", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("AMCL error |estimate - truth| (m)")
    from matplotlib.lines import Line2D
    fig.legend(handles=[Line2D([], [], color=col[True], label="success"), Line2D([], [], color=col[False], label="failure"),
                        Line2D([], [], ls="", marker="o", mfc="white", mec="#555555", label="end of speculative motion"),
                        Line2D([], [], ls="", marker="s", color="#555555", label="done")],
               loc="lower center", ncol=4, frameon=False, fontsize=9)
    fig.suptitle("info-desk: AMCL error over time (POST-HOC; truth used for diagnosis only)", fontsize=11)
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))
    fig.savefig(out / "info_desk_drift.png", dpi=130)
    # summary table
    print("group | n | success | path m (median) | turn rad (median) | err at spec end (median) | err at done (median) | final err (median)")
    for g in groups:
        rs = [r for r in recs if r["group"] == g]
        med = lambda xs: round(st.median(xs), 2) if xs else None
        print(g, len(rs), sum(r["success"] for r in rs), med([r["path_m"] for r in rs]), med([r["turn_rad"] for r in rs]),
              med([r["spec"]["err_end"] for r in rs if "spec" in r]), med([r["done"]["err"] for r in rs if "done" in r]),
              med([r["final_err_m"] for r in rs]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]))
