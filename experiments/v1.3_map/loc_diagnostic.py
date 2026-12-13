"""Localization diagnostic along the info-desk route (user request 2026-12-13): where do scan and map stop agreeing?
No parameter or map change; diagnosis only. Needs matplotlib: run with Isaac Sim's python.

For every recorded scan (scan_record.py, simulator truth pose + AMCL estimate), on the v1.3 map:
  match_truth : share of beams whose range agrees with a ray cast on the map from the TRUTH pose (tolerance 0.3 m)
                -> is the map consistent with the scene seen from here?
  match_amcl  : the same from the AMCL pose -> how well AMCL's own hypothesis explains the scan
  AMCL yaw / position error vs truth
  spot beams  : mismatched beams (truth pose) ending within 0.5 m of each of the two remaining mismatches
Truth is used for analysis only (NTB-6).

    ~/isaacsim-5.1.0/python.sh experiments/v1.3_map/loc_diagnostic.py --scans runs/scan_overlay_v13/scans.jsonl \
        --map navagent/config/maps/office_v1.3.yaml --out experiments/v1.3_map/loc_diagnostic
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage2"))
from navagent.occupancy import Grid  # noqa: E402
from scan_overlay import TOL, beams, raycast  # noqa: E402

SPOTS = {"S1 (-5.5, -8.75)": (-5.5, -8.75), "S2 (-7.5, -11.75)": (-7.5, -11.75)}
SPOT_R = 0.5
MATCH_ONSET = 0.80       # onset = first scan, after which match_truth stays below this for >= 3 scans
YAW_ONSET_DEG = 2.0
DIVERGE = 0.10           # divergence onset: AMCL-pose match below truth-pose match by > 0.10 for >= 3 scans


def score(g, scan, pose, lidar):
    n = ok = 0
    mism = []
    for ang, ox, oy, r in beams(scan, pose, lidar):
        exp = raycast(g, ox, oy, ang, scan["range_max"])
        n += 1
        if abs(r - exp) <= TOL:
            ok += 1
        else:
            mism.append((ox + r * math.cos(ang), oy + r * math.sin(ang)))
    return (ok / n if n else None), mism


def yaw_err(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi) * 180 / math.pi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scans", type=Path, required=True)
    ap.add_argument("--map", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    g = Grid.from_map_yaml(a.map)
    lines = [json.loads(s) for s in a.scans.read_text().splitlines()]
    lidar = lines[0]["lidar_in_base_link"]
    rows = []
    for s in lines[1:]:
        if s["truth"][0] is None or s["est"][0] is None:
            continue
        mt, mism = score(g, s, s["truth"], lidar)
        ma, _ = score(g, s, s["est"], lidar)
        spot = {k: sum(1 for x, y in mism if math.hypot(x - p[0], y - p[1]) <= SPOT_R) for k, p in SPOTS.items()}
        rows.append({"trial": s["trial"], "x": s["truth"][0], "y": s["truth"][1], "match_truth": mt, "match_amcl": ma,
                     "yaw_err_deg": yaw_err(s["est"][2], s["truth"][2]),
                     "pos_err_m": math.hypot(s["est"][0] - s["truth"][0], s["est"][1] - s["truth"][1]), "spot": spot})
    out = {"map": a.map.name, "scans": len(rows), "tolerance_m": TOL, "spots": SPOTS, "trials": {}}
    for tr in sorted({r["trial"] for r in rows}):
        rs = [r for r in rows if r["trial"] == tr]
        d = 0.0
        for i, r in enumerate(rs):
            if i:
                d += math.hypot(r["x"] - rs[i - 1]["x"], r["y"] - rs[i - 1]["y"])
            r["s"] = d
        m_on = next((r for i, r in enumerate(rs) if all(q["match_truth"] < MATCH_ONSET for q in rs[i:i + 3])), None)
        y_on = next((r for i, r in enumerate(rs) if all(q["yaw_err_deg"] > YAW_ONSET_DEG for q in rs[i:i + 3])), None)
        d_on = next((r for i, r in enumerate(rs) if all(q["match_truth"] - q["match_amcl"] > DIVERGE for q in rs[i:i + 3])), None)
        seen = {k: [round(r["x"], 2) for r in rs if r["spot"][k] >= 5] for k in SPOTS}
        out["trials"][tr] = {
            "scans": len(rs), "path_m": round(d, 2),
            "match_onset": None if m_on is None else {"x": round(m_on["x"], 2), "y": round(m_on["y"], 2), "s": round(m_on["s"], 2)},
            "divergence_onset": None if d_on is None else {"x": round(d_on["x"], 2), "y": round(d_on["y"], 2), "s": round(d_on["s"], 2)},
            "yaw_onset": None if y_on is None else {"x": round(y_on["x"], 2), "y": round(y_on["y"], 2), "s": round(y_on["s"], 2)},
            "spot_seen_from_x": {k: [min(v), max(v)] if v else None for k, v in seen.items()},
            "rows": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()} for r in rs]}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".json").write_text(json.dumps(out, indent=1) + "\n")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    trials = sorted(out["trials"])
    fig, ax = plt.subplots(4, 1, figsize=(9, 12), sharex=False, gridspec_kw={"height_ratios": [1.3, 1, 1, 0.8]})
    # top-down: route coloured by match_truth, spots
    xs0, ys0, x1, y1 = -11, -13, -2, -5
    occ = [(g.ox + (c + 0.5) * g.res, g.oy + (r + 0.5) * g.res) for r in range(g.h) for c in range(g.w)
           if g.data[r * g.w + c] == 100 and xs0 <= g.ox + (c + 0.5) * g.res <= x1 and ys0 <= g.oy + (r + 0.5) * g.res <= y1]
    ax[0].scatter([p[0] for p in occ], [p[1] for p in occ], s=1, c="0.6", marker="s")
    for tr in trials:
        rs = out["trials"][tr]["rows"]
        sc = ax[0].scatter([r["x"] for r in rs], [r["y"] for r in rs], c=[r["match_truth"] for r in rs], cmap="RdYlGn",
                           vmin=0.5, vmax=1.0, s=14, marker="o" if tr == trials[0] else "^", label=f"trial {tr}")
    for k, (sx, sy) in SPOTS.items():
        ax[0].add_patch(plt.Circle((sx, sy), SPOT_R, fill=False, color="tab:blue", lw=1.5))
        ax[0].annotate(k.split()[0], (sx, sy), xytext=(4, 4), textcoords="offset points", color="tab:blue")
    ax[0].set_xlim(xs0, x1); ax[0].set_ylim(ys0, y1); ax[0].set_aspect("equal")
    ax[0].set_title("route on map v1.3 (colour: beam match, truth pose)\ncircles: remaining mismatches S1, S2", fontsize=10)
    fig.colorbar(sc, ax=ax[0], fraction=0.03, label="beam match (truth pose)")
    ax[0].legend(loc="lower left", fontsize=8)
    for tr in trials:
        rs = out["trials"][tr]["rows"]
        x = [r["x"] for r in rs]
        ax[1].plot(x, [r["match_truth"] for r in rs], "-", label=f"t{tr} truth pose")
        ax[1].plot(x, [r["match_amcl"] for r in rs], "--", label=f"t{tr} AMCL pose")
        ax[2].plot(x, [r["yaw_err_deg"] for r in rs], "-", label=f"t{tr} yaw err (deg)")
        ax[2].plot(x, [10 * r["pos_err_m"] for r in rs], ":", label=f"t{tr} position err x10 (m)")
        for k in SPOTS:
            ax[3].plot(x, [r["spot"][k] for r in rs], "-" if k.startswith("S1") else "--", label=f"t{tr} {k.split()[0]}")
    for i, lab in ((1, "beam match share"), (2, "AMCL error"), (3, "mismatched beams at spot")):
        ax[i].set_ylabel(lab); ax[i].invert_xaxis(); ax[i].grid(alpha=0.3); ax[i].legend(fontsize=7, ncol=2)
        ax[i].set_xlabel("truth x (m)  (robot drives from x = -3 towards x = -9)")
        ax[i].axvline(-5.2, color="k", lw=0.8, ls=":")
    ax[1].axhline(MATCH_ONSET, color="r", lw=0.8)
    fig.tight_layout()
    fig.savefig(a.out.with_suffix(".png"), dpi=110)
    summ = {tr: {k: v for k, v in t.items() if k != "rows"} for tr, t in out["trials"].items()}
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
