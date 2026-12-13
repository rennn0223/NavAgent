"""Descriptive curves over L (v2.2 conditions): blocking (registered) and episode time per group, main 4 tasks.
Median per (group, L) with min-max range. Input: per-episode CSVs from episode_table.py. Two separate charts
(no shared axis). Needs matplotlib (/usr/bin/python3).

    /usr/bin/python3 experiments/v2.2/curves.py OUT_PNG CSV ...
"""
import csv
import statistics as st
import sys

MAIN = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3"}
GROUPS = [("S0", "#257de0", "o"), ("S1-old", "#f47230", "s"), ("S1-v2.2", "#00b894", "^")]   # palette.md slots 1-3


def table(paths):
    rows = [r for p in paths for r in csv.DictReader(open(p)) if r["task"] in MAIN]
    out = {}
    for g, _, _ in GROUPS:
        for L in sorted({float(r["L"]) for r in rows}):
            sel = [r for r in rows if r["group"] == g and float(r["L"]) == L]
            if sel:
                b = [float(r["blocking"]) for r in sel]
                t = [float(r["episode_sim_s"]) for r in sel]
                out[(g, L)] = {"n": len(sel), "blocking": (st.median(b), min(b), max(b)), "time": (st.median(t), min(t), max(t))}
    return out


def main(out_png, *paths):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tab = table(paths)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, key, ylab in ((axes[0], "blocking", "blocking share (median, min-max)"),
                          (axes[1], "time", "episode time, sim s (median, min-max)")):
        for i, (g, c, m) in enumerate(GROUPS):
            pts = sorted((L, v[key]) for (gg, L), v in tab.items() if gg == g)
            xs = [L * (1 + (i - 1) * 0.04) for L, _ in pts]          # small dodge so range bars do not overlap
            med = [v[0] for _, v in pts]
            ax.errorbar(xs, med, yerr=[[v[0] - v[1] for _, v in pts], [v[2] - v[0] for _, v in pts]], color=c, marker=m,
                        ms=7, lw=2, capsize=3, elinewidth=1, label=g, mec="white", mew=1)
            if key == "blocking":   # right chart: S1 end points coincide at L = 8; the legend covers it
                ax.annotate(g, (xs[-1], med[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9, color="#333333")
        ax.set_xscale("log", base=2)
        ax.set_xticks([1, 2, 4, 8], ["1", "2", "4", "8"])
        ax.set_xlabel("target LLM latency L (s)")
        ax.set_ylabel(ylab)
        ax.grid(color="#e5e5e5", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].legend(frameon=False, fontsize=9)
    fig.suptitle("v2.2 conditions, main 4 tasks, 12 episodes per point", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out_png, dpi=130)
    print("group | L | n | blocking median (min-max) | time median (min-max)")
    for (g, L), v in sorted(tab.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        b, t = v["blocking"], v["time"]
        print(f"{g} | {L:g} | {v['n']} | {b[0]:.3f} ({b[1]:.3f}-{b[2]:.3f}) | {t[0]:.1f} ({t[1]:.1f}-{t[2]:.1f})")


if __name__ == "__main__":
    main(*sys.argv[1:])
