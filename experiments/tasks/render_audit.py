"""Audit: does each object in the oracle dump actually appear in the camera image? (found while checking the task
draft wording, 2026-12-13). For every non-structure object in the lobby, take the tour frames in which its box
centre projects inside the image at 1.2-7 m, and measure the share of pixels inside the projected box whose depth
lies within the object's own depth range (+-0.3 m) and whose height is inside the object's height range and above
0.15 m (so the floor under the object does not count). An object that is rendered fills part of its box at its own
depth; one that is not rendered shows what lies behind it; an occluded one shows what lies in front.
Verdict: rendered if the match share >= 0.05, else occluded / not_rendered by whether nearer or farther pixels
dominate (medians over up to 8 views). Ground truth is read for this audit only (NTB-6).
Needs numpy: run with Isaac Sim's python.

    ~/isaacsim-5.1.0/python.sh experiments/tasks/render_audit.py --tour <tour> --objects <objects.json> --out <json>
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from view_check import project  # noqa: E402

STRUCTURE = {"glass wall", "wall", "pillar", "door"}
LOBBY = (-16.0, -12.5, 6.0, 13.5)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tour", type=Path, required=True)
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames-per-object", type=int, default=8)
    a = ap.parse_args(argv)
    cam = json.loads((a.tour / "camera.json").read_text())
    frames = [json.loads(x) for x in (a.tour / "frames.jsonl").read_text().splitlines()]
    cache = {}
    res = {}
    for o in json.loads(a.objects.read_text())["objects"]:
        x0, y0, x1, y1 = o["box"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if o["label"] in STRUCTURE or not (LOBBY[0] <= cx <= LOBBY[2] and LOBBY[1] <= cy <= LOBBY[3]):
            continue
        z0, z1 = o.get("z", [0.0, 1.0])
        z0, z1 = max(0.0, z0), max(z1, 0.3)
        corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        views = []
        for f in frames:
            c = project(cam, f["gt"], [(cx, cy, (z0 + z1) / 2)])[0]
            if c is None or not (1.2 <= c[2] <= 7.0) or not (20 <= c[0] <= cam["width"] - 20 and 20 <= c[1] <= cam["height"] - 20):
                continue
            pc = project(cam, f["gt"], corners)
            if any(p is None for p in pc):
                continue
            views.append((abs(c[0] - cam["cx"]), f, pc))
        views.sort(key=lambda v: v[0])
        shares = []
        for _, f, pc in views[: a.frames_per_object]:
            if f["file"] not in cache:
                cache[f["file"]] = np.load(a.tour / "frames" / f["file"])["depth"].astype(np.float32)
            dep = cache[f["file"]]
            us, vs, ds = [p[0] for p in pc], [p[1] for p in pc], [p[2] for p in pc]
            u0, u1 = max(0, int(min(us))), min(cam["width"] - 1, int(max(us)))
            v0, v1 = max(0, int(min(vs))), min(cam["height"] - 1, int(max(vs)))
            if u1 <= u0 or v1 <= v0:
                continue
            patch = dep[v0:v1 + 1, u0:u1 + 1]
            vv = np.arange(v0, v1 + 1, dtype=np.float32)[:, None]
            height = cam["mount_xyz_base_link"][2] - (vv - cam["cy"]) * patch / cam["fy"]   # pixel height above floor
            ok = (np.isfinite(patch) & (patch >= min(ds) - 0.3) & (patch <= max(ds) + 0.3)
                  & (height >= max(z0, 0.15)) & (height <= z1 + 0.1))
            fin = np.isfinite(patch)
            shares.append((float(ok.mean()), float((fin & (patch < min(ds) - 0.3)).mean()),
                           float(((~fin) | (patch > max(ds) + 0.3)).mean())))
        med = [round(float(np.median([x[i] for x in shares])), 3) if shares else None for i in range(3)]
        verdict = None
        if shares:
            verdict = ("rendered" if med[0] >= 0.05 else "occluded" if med[1] > med[2] else "not_rendered")
        res[o["id"]] = {"label": o["label"], "centre": [round(cx, 2), round(cy, 2)], "views": len(shares),
                        "depth_match_median": med[0], "nearer_median": med[1], "behind_median": med[2],
                        "verdict": verdict}
    a.out.write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
