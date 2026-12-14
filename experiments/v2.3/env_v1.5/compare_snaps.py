"""Round 7 checks e / f: compare costmap patches (post_restart_checks.py snap) of v1.4 (before) and v1.5 (after).
f: static objects (sofa / wall): lethal cells, before vs after, local and global; inflation now present in local.
e: the plant (partly off the static map): lethal cells not within 0.1 m of an occupied static-map cell, and
   inflated / inscribed cells within 0.8 m (local inflation radius) of those cells. Truth is evaluation only (NTB-6).

    python3 compare_snaps.py BEFORE.json AFTER.json MAP_YAML_DIR_PNG --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

RES = 0.05


def static_cells(png: Path, ox: float, oy: float, res: float) -> set[tuple[int, int]]:
    """Occupied static-map cells as 0.05 m world-grid keys (map: PGM/PNG via Pillow; tool-side only)."""
    from PIL import Image
    im = Image.open(png).convert("L")
    w, h = im.size
    px = im.load()
    out = set()
    for j in range(h):
        for i in range(w):
            if (255 - px[i, h - 1 - j]) / 255.0 > 0.65:
                out.add((round((ox + (i + 0.5) * res) / RES), round((oy + (j + 0.5) * res) / RES)))
    return out


def keyset(p: dict, pred) -> set[tuple[int, int]]:
    return {tuple(int(v) for v in k.split(",")) for k, x in p.items() if pred(x)}


def near(c, s: set, r_cells: int) -> bool:
    return any((c[0] + a, c[1] + b) in s for a in range(-r_cells, r_cells + 1) for b in range(-r_cells, r_cells + 1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("map_png", type=Path)
    ap.add_argument("--origin", default="-29.975,-39.975")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    ox, oy = (float(v) for v in a.origin.split(","))
    st = static_cells(a.map_png, ox, oy, 0.05)
    B, A = json.loads(a.before.read_text()), json.loads(a.after.read_text())
    out = {}
    for oid in A:
        r = {}
        for layer in ("local", "global"):
            lb, la = keyset(B[oid][layer], lambda x: x == 100), keyset(A[oid][layer], lambda x: x == 100)
            infl_a = keyset(A[oid][layer], lambda x: 1 <= x <= 99)
            infl_b = keyset(B[oid][layer], lambda x: 1 <= x <= 99)
            off_a = {c for c in la if not near(c, st, 2)}
            off_b = {c for c in lb if not near(c, st, 2)}
            r[layer] = {"lethal_before": len(lb), "lethal_after": len(la), "lethal_both": len(lb & la),
                        "lethal_jaccard": round(len(lb & la) / max(1, len(lb | la)), 3),
                        "static_lethal_kept_after": round(len({c for c in lb if near(c, st, 0)} & la)
                                                         / max(1, len({c for c in lb if near(c, st, 0)})), 3),
                        "inflated_or_inscribed_before": len(infl_b), "inflated_or_inscribed_after": len(infl_a),
                        "lethal_off_static_before": len(off_b), "lethal_off_static_after": len(off_a),
                        "inflated_within_0.8m_of_off_static_after": sum(1 for c in infl_a if near(c, off_a, 16))}
        out[oid] = r
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    for k, v in out.items():
        print(k)
        for layer, x in v.items():
            print("  ", layer, x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
