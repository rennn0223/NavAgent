"""Thesis table and figures over L = 1, 2, 4, 8 s (v2.2 conditions; three groups; main 4 tasks).
L = 1, 2 come from block 3 (2026-12-14, runs/v22_L12) and L = 4, 8 from the v2.2 formal round (2026-12-14,
runs/v22): two different rounds, marked on the figures and in the table.
Lower-bound line "turns x L": each LLM decision takes L simulated seconds (target-latency control), so an episode
with k decisions lasts at least k x L; drawn on the episode-time figure (median k of the group). Blocking is a share,
not a duration, so no turns x L line is drawn there; its S0 analogue is noted in the table instead.

    /usr/bin/python3 experiments/v2.2/thesis_fig.py OUT_DIR
"""
import csv
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).parent
SRC = [(HERE / "block3_L12/results/episodes.csv", "block 3"), (HERE / "results/episodes_v22.csv", "v2.2 formal")]
MAIN = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3"}
GROUPS = [("S0", "#257de0", "o"), ("S1-old", "#f47230", "s"), ("S1-v2.2", "#00b894", "^")]


def load():
    rows = []
    for p, rnd in SRC:
        for r in csv.DictReader(open(p)):
            if r["task"] in MAIN:
                rows.append({**r, "round": rnd})
    return rows


def table(rows):
    out = []
    for g, _, _ in GROUPS:
        for L in (1.0, 2.0, 4.0, 8.0):
            s = [r for r in rows if r["group"] == g and float(r["L"]) == L]
            b = [float(r["blocking"]) for r in s]
            t = [float(r["episode_sim_s"]) for r in s]
            k = st.median(int(r["turns"]) for r in s)
            out.append({"group": g, "L": L, "round": s[0]["round"], "n": len(s),
                        "success": f"{sum(r['success'] == 'True' for r in s)}/{len(s)}",
                        "false_arrival": sum(r["false_arrival"] == "True" for r in s),
                        "deviation": sum(r["first_go_to"] != r["expected"] for r in s) if g != "S0" else None,
                        "retargets": sum(1 for r in s if r["retarget_class"]),
                        "blocking_med": round(st.median(b), 3), "blocking_min": round(min(b), 3), "blocking_max": round(max(b), 3),
                        "time_med": round(st.median(t), 1), "time_min": round(min(t), 1), "time_max": round(max(t), 1),
                        "turns_med": k, "turns_x_L": k * L})
    return out


def main(out):
    out = Path(out)
    rows = load()
    tab = table(rows)
    with (out / "thesis_table.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, list(tab[0]))
        w.writeheader()
        w.writerows(tab)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for key, ylab, fname in (("blocking", "blocking share (median, min-max)", "thesis_blocking.png"),
                             ("time", "episode time, sim s (median, min-max)", "thesis_episode_time.png")):
        fig, ax = plt.subplots(figsize=(6.4, 4.4))
        ax.axvspan(0.75, 2.8, color="#f2f2f2", zorder=0)
        ax.text(1.42, 0.98, "block 3", transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=8, color="#555555")
        ax.text(5.6, 0.98, "v2.2 formal round", transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=8, color="#555555")
        for i, (g, c, m) in enumerate(GROUPS):
            pts = [r for r in tab if r["group"] == g]
            xs = [r["L"] * (1 + (i - 1) * 0.04) for r in pts]
            med = [r[key + "_med"] for r in pts]
            ax.errorbar(xs, med, yerr=[[r[key + "_med"] - r[key + "_min"] for r in pts], [r[key + "_max"] - r[key + "_med"] for r in pts]],
                        color=c, marker=m, ms=7, lw=2, capsize=3, elinewidth=1, label=g, mec="white", mew=1, zorder=3)
        if key == "time":
            Ls = [1, 2, 4, 8]
            k = st.median(r["turns_med"] for r in tab)
            ax.plot(Ls, [k * L for L in Ls], ls="--", color="#555555", lw=1.2, zorder=2,
                    label=f"lower bound: turns x L (median turns = {k:g})")
        ax.set_xscale("log", base=2)
        ax.set_xticks([1, 2, 4, 8], ["1", "2", "4", "8"])
        ax.set_xlim(0.75, 10)
        ax.set_xlabel("target LLM latency L (s)")
        ax.set_ylabel(ylab)
        ax.grid(color="#e5e5e5", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0.0, 0.93))
        ax.set_title("main 4 tasks, 12 episodes per point; L = 1, 2 and L = 4, 8 from different rounds", fontsize=9)
        fig.tight_layout()
        fig.savefig(out / fname, dpi=150)
    for r in tab:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1])
