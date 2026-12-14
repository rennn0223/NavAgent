"""POST-HOC (user request 2026-12-14, item 5): AMCL error in the 240 v2.2-condition episodes. Evaluation truth
(samples x/y) used for diagnosis only. Error = |AMCL estimate - truth| per 10 Hz sample.
Per episode: final error (summary est_err_m), max error, driven distance (truth path), turning (integral |w| dt over
sim time), localise_ok; grouped by task, group, distance and turning bins, localise_ok. Plot: error vs cumulative
driven distance, one panel per task, all groups (lines thin, coloured by group).

    /usr/bin/python3 experiments/v2.2/diag/amcl_error.py RUNS_ROOT OUT_DIR
"""
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_v22 as av  # noqa: E402

TASKS = ["sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3", "info-desk"]
GROUPS = [("S0", "#257de0"), ("S1-old", "#f47230"), ("S1-v2.2", "#00b894"), ("S1g-v2.2", "#8a63d2")]


def episode(f: Path, group: str, L: float):
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    if not ev or ev[-1].get("event") != "summary":
        return None
    stt = next(e for e in ev if e["event"] == "start")
    smp = [s for s in next(e for e in ev if e["event"] == "samples")["samples"] if s.get("ex") is not None and s.get("x") is not None]
    cum, series, d = 0.0, [], 0.0
    for a, b in zip(smp, smp[1:]):
        d = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
        cum += d
        series.append((round(cum, 3), round(math.hypot(b["ex"] - b["x"], b["ey"] - b["y"]), 3)))
    turn = sum(abs(a["w"]) * ((b["sim_t"] or 0) - (a["sim_t"] or 0)) for a, b in zip(smp, smp[1:]))
    return {"task": stt["task"]["id"], "group": group, "L": L, "status": ev[-1]["status"], "success": ev[-1]["success"],
            "final_err_m": ev[-1].get("est_err_m"), "max_err_m": max((e for _, e in series), default=None),
            "path_m": round(cum, 2), "turn_rad": round(turn, 2), "localise_ok": stt.get("reset_wait", {}).get("localise_ok"),
            "series": series[::3]}


def main(root, out):
    out = Path(out)
    recs = []
    for sweep in ("v22", "v22_L12", "v22_S1g"):
        for run in sorted((Path(root) / sweep).glob("*/*/")):
            man = json.loads((run / "manifest.json").read_text())
            g, L = av.group_of(man["agent"]), man["agent"]["llm"]["latency_control"]["target_s"]
            for f in sorted(run.glob("*_t0.jsonl")):
                r = episode(f, g, L)
                if r:
                    recs.append({**r, "sweep": sweep})
    (out / "amcl_error.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "series"} for r in recs], indent=0) + "\n")
    med = lambda xs: None if not xs else round(st.median(xs), 2)

    def line(name, g):
        return (f"{name} | {len(g)} | {sum(r['success'] for r in g)} | {med([r['final_err_m'] for r in g])} | "
                f"{med([r['max_err_m'] for r in g])} | {sum(r['final_err_m'] > 0.5 for r in g)} | {med([r['path_m'] for r in g])} | {med([r['turn_rad'] for r in g])}")
    print("group | n | success | final err med | max err med | final > 0.5 m | path med | turn med")
    for t in TASKS:
        print(line(t, [r for r in recs if r["task"] == t]))
    for g, _ in GROUPS:
        print(line(g, [r for r in recs if r["group"] == g]))
        print(line(g + " (main 4)", [r for r in recs if r["group"] == g and r["task"] != "info-desk"]))
    for lo, hi in ((0, 6), (6, 8), (8, 10), (10, 99)):
        print(line(f"path {lo}-{hi} m", [r for r in recs if lo <= r["path_m"] < hi]))
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99)):
        print(line(f"turn {lo}-{hi} rad", [r for r in recs if lo <= r["turn_rad"] < hi]))
    for v in (True, False):
        print(line(f"localise_ok={v}", [r for r in recs if r["localise_ok"] is v]))
        print(line(f"localise_ok={v} (info-desk)", [r for r in recs if r["localise_ok"] is v and r["task"] == "info-desk"]))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 5, figsize=(18, 4), sharey=True)
    for ax, t in zip(axes, TASKS):
        for g, c in GROUPS:
            for r in [r for r in recs if r["task"] == t and r["group"] == g]:
                if r["series"]:
                    xs, ys = zip(*r["series"])
                    ax.plot(xs, ys, color=c, lw=0.8, alpha=0.55)
        ax.set_title(f"{t} (n = {sum(r['task'] == t for r in recs)})", fontsize=10)
        ax.set_ylim(-0.05, 2.5)
        big = [r for r in recs if r["task"] == t and (r["max_err_m"] or 0) > 2.5]
        if big:   # clipped so the other 239 episodes stay readable
            ax.annotate(f"{len(big)} episode above 2.5 m (max {max(r['max_err_m'] for r in big):.1f} m), clipped",
                        (0.02, 0.97), xycoords="axes fraction", va="top", fontsize=8, color="#555555")
        ax.set_xlabel("driven distance, truth (m)")
        ax.grid(color="#e5e5e5", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("AMCL error (m)")
    from matplotlib.lines import Line2D
    fig.legend(handles=[Line2D([], [], color=c, lw=2, label=g) for g, c in GROUPS], loc="lower center", ncol=4, frameon=False)
    fig.suptitle("AMCL error vs driven distance, 240 episodes (v2.2 conditions; POST-HOC, truth used for diagnosis only)", fontsize=11)
    fig.tight_layout(rect=(0, 0.08, 1, 0.93))
    fig.savefig(out / "amcl_error_vs_distance.png", dpi=120)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
