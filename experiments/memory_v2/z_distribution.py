"""z distribution of all objects in the simulator dump (user request 2026-12-13: find the gap between the robot's
floor and the floor below before fixing a floor rule). Stdlib; writes an SVG and a JSON summary.

    python3 experiments/memory_v2/z_distribution.py IO/objects.json
"""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv=None) -> int:
    src = Path((argv or sys.argv[1:])[0])
    objs = json.loads(src.read_text())["objects"]
    objs.sort(key=lambda o: (o["z"][0], o["z"][1]))
    tops = sorted(o["z"][1] for o in objs)
    bots = sorted(o["z"][0] for o in objs)

    def gaps(vals, k=6):
        g = [(round(b - a, 3), round(a, 3), round(b, 3)) for a, b in zip(vals, vals[1:])]
        return sorted(g, reverse=True)[:k]

    summary = {"source": str(src), "n": len(objs),
               "largest_gaps_in_top_z": gaps(tops), "largest_gaps_in_bottom_z": gaps(bots),
               "max_top_at_or_below_0": max(t for t in tops if t <= 0.0),
               "min_top_above_0": min(t for t in tops if t > 0.0),
               "bottom_z_counts_0.1m": sorted(Counter(round(b, 1) for b in bots).items()),
               "top_z_counts_0.1m": sorted(Counter(round(t, 1) for t in tops).items())}
    (HERE / "z_distribution.json").write_text(json.dumps(summary, indent=1) + "\n")

    # SVG: one vertical segment per object (z range), objects sorted by bottom then top; y axis = z
    W, H, L, R, T, B = 1100, 620, 60, 20, 30, 50
    zlo, zhi = -6.0, 10.0
    X = lambda i: L + (W - L - R) * i / max(1, len(objs) - 1)
    Y = lambda z: T + (H - T - B) * (zhi - z) / (zhi - zlo)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
         f'<rect width="{W}" height="{H}" fill="white"/>',
         f'<text x="{L}" y="18" font-size="14">Object z ranges in objects.json ({len(objs)} objects, sorted by bottom z)</text>']
    for z in range(int(zlo), int(zhi) + 1):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(z):.1f}" y2="{Y(z):.1f}" stroke="#ddd"/>'
                 f'<text x="{L - 8}" y="{Y(z) + 4:.1f}" text-anchor="end">{z}</text>')
    for z, lab in ((0.0, "robot floor z = 0"), (3.0, "z = 3.0"), (-0.3, "lower level tops -0.3"), (3.3, "upper level 3.3")):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(z):.1f}" y2="{Y(z):.1f}" stroke="#c33" stroke-dasharray="4 3"/>'
                 f'<text x="{W - R - 4}" y="{Y(z) - 3:.1f}" text-anchor="end" fill="#c33">{lab}</text>')
    for i, o in enumerate(objs):
        c = "#1f6fb4" if o["z"][1] > 0.0 and o["z"][0] < 3.0 else "#999"
        s.append(f'<line x1="{X(i):.1f}" x2="{X(i):.1f}" y1="{Y(o["z"][1]):.1f}" y2="{Y(o["z"][0]):.1f}" stroke="{c}" stroke-width="1"/>')
    s.append(f'<text x="{(L + W) / 2}" y="{H - 15}" text-anchor="middle">objects (sorted)</text>'
             f'<text x="15" y="{H / 2}" transform="rotate(-90 15 {H / 2})" text-anchor="middle">z (m)</text></svg>')
    (HERE / "z_distribution.svg").write_text("\n".join(s) + "\n")
    print(json.dumps({k: summary[k] for k in ("n", "largest_gaps_in_top_z", "max_top_at_or_below_0", "min_top_above_0")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
