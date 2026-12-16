"""Round 17 B (user request 2026-12-17): figures from existing logs, no reruns. 事後分析; simulator truth (robot path)
is drawn for illustration only (NTB-6).

  1. top view: one sofa-from-c2 episode waiting for the model (S0) next to one moving first (S1), with the path segments
     driven while each LLM turn was thinking
  2. timeline of the same pair: LLM turns (top) and robot moving / still (bottom), episode time marked
  Night 1 (v1.8, L = 4): stage 6 vs stage 8, repeat 1. v2.3 (v1.7, L = 8): S0 vs S1-v2.2, repeat 1.
  3. staircase: the ten night-1 stages, success / false reports / STUCK / median episode time (small multiples)

    /usr/bin/python3 experiments/v2.4/figures/make_figs.py RUNS_DIR NIGHT1_ANALYSIS_JSON OUT_DIR
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
MAP = ROOT / "navagent/config/maps/office_v1.3.png"
RES, ORIGIN = 0.05, (-29.975, -39.975)
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
PATH_C, THINK_C, MOVE_C = "#257de0", "#f47230", "#00b894"
SEG_C = ("#257de0", "#f47230")
STILL_EPS = 0.02


def load(path: Path) -> dict:
    ev = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    smp = next(e["samples"] for e in ev if e["event"] == "samples")
    smp = [s for s in smp if s.get("x") is not None and s.get("sim_t") is not None]
    t0 = smp[0]["sim_t"]
    tw = np.array([s["tw"] for s in smp])
    ts = np.array([s["sim_t"] - t0 for s in smp])
    to_sim = lambda w: float(np.interp(w, tw, ts))
    turns = [{"tool": e["tool"], "a": to_sim(e["t_send"]), "b": to_sim(e["at"])}
             for e in ev if e["event"] == "decision" and e.get("t_send")]
    start = next(e for e in ev if e["event"] == "start")
    goals = [e for e in ev if e["event"] in ("goal", "spec_goal")]
    summ = ev[-1]
    return {"smp": smp, "t": ts, "x": np.array([s["x"] for s in smp]), "y": np.array([s["y"] for s in smp]),
            "v": np.array([abs(s.get("v") or 0.0) for s in smp]), "think": np.array([bool(s["thinking"]) for s in smp]),
            "turns": turns, "start": start["task"]["start"], "goal": goals[-1]["pose"] if goals else None,
            "goal_id": summ.get("chosen_id"), "T": ts[-1], "status": summ["status"], "success": summ["success"]}


def turn_of(E: dict, t: float):
    for k, u in enumerate(E["turns"]):
        if u["a"] <= t <= u["b"]:
            return k
    return None


def topview(ax, E: dict, title: str, box):
    im = np.array(Image.open(MAP).convert("L"))
    H, W = im.shape
    x0, x1, y0, y1 = box
    ext = [ORIGIN[0], ORIGIN[0] + W * RES, ORIGIN[1], ORIGIN[1] + H * RES]
    ax.imshow(np.where(im < 100, 0.80, 1.0), cmap="gray", vmin=0, vmax=1, extent=ext, origin="upper")
    ax.plot(E["x"], E["y"], color=GRID, lw=6, solid_capstyle="round", zorder=1)
    marks = []
    for k, u in enumerate(E["turns"]):
        m = (E["t"] >= u["a"]) & (E["t"] <= u["b"])
        c = SEG_C[k % 2]
        if m.sum() >= 2:
            ax.plot(E["x"][m], E["y"][m], color=c, lw=3, solid_capstyle="butt", zorder=2)
        i = int(np.searchsorted(E["t"], u["a"]))
        i = min(i, len(E["t"]) - 1)
        moved = np.hypot(np.diff(E["x"][m]), np.diff(E["y"][m])).sum() if m.sum() >= 2 else 0.0
        lab = f"turn {k + 1} {u['tool']}" + (" — robot still" if moved < 0.2 else f" — {moved:.1f} m")
        if marks and np.hypot(E["x"][i] - marks[-1][0], E["y"][i] - marks[-1][1]) < 0.3:
            marks[-1][2].append(lab)
        else:
            marks.append([E["x"][i], E["y"][i], [lab]])
    for x, y, labs in marks:
        ax.plot(x, y, "o", ms=4, color=INK, zorder=4)
        ax.annotate("\n".join(labs), (x, y), xytext=(-8, 0), textcoords="offset points", ha="right", va="center",
                    fontsize=7, color=INK, zorder=5)
    s = E["start"]
    ax.plot(s["x"], s["y"], "o", ms=8, mfc="white", mec=INK, mew=1.5, zorder=4)
    ax.annotate("start", (s["x"], s["y"]), xytext=(8, 0), textcoords="offset points", fontsize=8, color=INK)
    if E["goal"]:
        g = E["goal"]
        ax.plot(g["x"], g["y"], "s", ms=8, mfc=INK, mec="white", mew=1.5, zorder=4)
        ax.annotate(f"goal ({E['goal_id']})", (g["x"], g["y"]), xytext=(6, 6), textcoords="offset points",
                    fontsize=8, color=INK)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_title(f"{title}\nepisode {E['T']:.1f} s (sim), {E['status']}", fontsize=9, color=INK, loc="left")
    ax.tick_params(labelsize=7, colors=INK2)
    for sp in ax.spines.values():
        sp.set_color(GRID)
    ax.set_xlabel("x (m)", fontsize=8, color=INK2)
    ax.set_ylabel("y (m)", fontsize=8, color=INK2)


def timeline(ax_llm, ax_mv, E: dict, title: str, tmax: float):
    for k, u in enumerate(E["turns"]):
        ax_llm.barh(0, u["b"] - u["a"], left=u["a"], height=0.6, color=THINK_C, edgecolor="white", lw=2)
        ax_llm.text((u["a"] + u["b"]) / 2, 0, f"{k + 1} {u['tool']}", ha="center", va="center", fontsize=7, color=INK)
    mv = E["v"] > STILL_EPS
    i = 0
    while i < len(mv):
        j = i
        while j + 1 < len(mv) and mv[j + 1] == mv[i]:
            j += 1
        if mv[i]:
            ax_mv.barh(0, E["t"][j] - E["t"][i], left=E["t"][i], height=0.6, color=MOVE_C, edgecolor="white", lw=1)
        i = j + 1
    for a in (ax_llm, ax_mv):
        a.set_xlim(0, tmax)
        a.set_yticks([])
        a.axvline(E["T"], color=INK, lw=1, ls="--")
        for sp in ("top", "right", "left"):
            a.spines[sp].set_visible(False)
        a.spines["bottom"].set_color(GRID)
        a.tick_params(labelsize=7, colors=INK2)
    ax_llm.set_ylabel("LLM", fontsize=8, color=INK2, rotation=0, ha="right", va="center")
    ax_mv.set_ylabel("robot\nmoving", fontsize=8, color=INK2, rotation=0, ha="right", va="center")
    ax_llm.set_title(f"{title} — episode {E['T']:.1f} s (dashed line)", fontsize=9, color=INK, loc="left")
    ax_llm.tick_params(labelbottom=False)


def pair(a: Path, b: Path, la: str, lb: str, tag: str, note: str, out: Path):
    A, B = load(a), load(b)
    xs = np.concatenate([A["x"], B["x"]])
    ys = np.concatenate([A["y"], B["y"]])
    box = (xs.min() - 3.5, xs.max() + 1.5, ys.min() - 1.0, ys.max() + 1.0)
    fig, axs = plt.subplots(1, 2, figsize=(9, 6.2))
    topview(axs[0], A, la, box)
    topview(axs[1], B, lb, box)
    note = ("Path segments alternate blue / orange, one segment per LLM turn (the turn is thinking while the robot "
            "drives that segment); dots mark where each turn starts. " + note)
    fig.suptitle(f"sofa-from-c2, {tag}: top view (robot path = simulator truth)", fontsize=10, color=INK, x=0.02,
                 ha="left")
    fig.text(0.02, 0.01, note, fontsize=7, color=INK2, wrap=True)
    fig.tight_layout(rect=(0, 0.06, 1, 0.95))
    fig.savefig(out / f"topview_{tag.replace(' ', '').replace('=', '')}.png", dpi=150)
    plt.close(fig)
    tmax = max(A["T"], B["T"]) * 1.04
    fig, axs = plt.subplots(4, 1, figsize=(10, 4.6), gridspec_kw={"hspace": 0.9})
    timeline(axs[0], axs[1], A, la, tmax)
    timeline(axs[2], axs[3], B, lb, tmax)
    axs[1].tick_params(labelbottom=False)
    for a in (axs[3],):
        a.set_xlabel("simulated time since the instruction (s)", fontsize=8, color=INK2)
    fig.suptitle(f"sofa-from-c2, {tag}: LLM turns and robot motion", fontsize=10, color=INK, x=0.02, ha="left")
    fig.savefig(out / f"timeline_{tag.replace(' ', '').replace('=', '')}.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return {k: {"T": E["T"], "turns": [(u["tool"], round(u["a"], 2), round(u["b"], 2)) for u in E["turns"]],
                "status": E["status"]} for k, E in ((la, A), (lb, B))}


def staircase(an: dict, out: Path):
    st = an["stages"]
    order = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "8g"]
    names = {"0": "0 base", "1": "1 +floor", "2": "2 +near", "3": "3 +P2", "4": "4 +retry", "5": "5 +unstick",
             "6": "6 +poll", "7": "7 +S1", "8": "8 +ref", "8g": "8g = 8 with S1g"}
    panels = [("success", "success (of 36)", (0, 40)), ("false_reports", "false reports", None),
              ("stuck", "STUCK", None), ("episode_sim_s_median", "median episode time (s, sim)", None)]
    fig, axs = plt.subplots(2, 2, figsize=(10, 6), sharex=True)
    x = np.arange(len(order))
    for ax, (k, lab, lim) in zip(axs.flat, panels):
        y = [st[g][k] for g in order]
        ax.step(x, y, where="mid", color=PATH_C, lw=2)
        ax.plot(x, y, "o", ms=5, color=PATH_C, mec="white", mew=1)
        for xi, yi in zip(x, y):
            ax.annotate(f"{yi:g}", (xi, yi), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=7,
                        color=INK)
        ax.set_title(lab, fontsize=9, color=INK, loc="left")
        if lim:
            ax.set_ylim(*lim)
        else:
            ax.set_ylim(0, max(y) * 1.2 + 1)
        ax.grid(axis="y", color=GRID, lw=0.8)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(GRID)
        ax.tick_params(labelsize=7, colors=INK2)
        ax.set_xticks(x, [names[g] for g in order], rotation=40, ha="right")
    fig.suptitle("v2.4 night 1: ten stages, 36 episodes each (9 tasks x 4), L = 4, environment v1.8", fontsize=10,
                 color=INK, x=0.02, ha="left")
    fig.text(0.02, 0.005, "Stages are cumulative (each adds one module); 8g replaces S1 of stage 8 with S1g. Median "
             "episode time pools 9 tasks of different lengths: see RESULTS_night1_supp.md (paired comparison).",
             fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(out / "staircase_night1.png", dpi=150)
    plt.close(fig)


def main():
    runs, an, out = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    g = lambda p: next(runs.glob(p))
    info = {"L4": pair(g("v24_night1/rep1_stage6/m1/*/sofa-from-c2_t0.jsonl"),
                       g("v24_night1/rep1_stage8/m1/*/sofa-from-c2_t0.jsonl"),
                       "stage 6: waits for the model (S0)", "stage 8: moves first (S1, committed)", "L = 4",
                       "v2.4 night 1, repeat 1, environment v1.8.", out),
            "L8": pair(g("v23/rep1_L8_S0/m1/*/sofa-from-c2_t0.jsonl"),
                       g("v23/rep1_L8_S1-v2.2/m1/*/sofa-from-c2_t0.jsonl"),
                       "S0: waits for the model", "S1-v2.2: moves first", "L = 8",
                       "v2.3 formal round, repeat 1, environment v1.7 (not directly comparable with v1.8).", out)}
    staircase(an, out)
    (out / "figs_info.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
