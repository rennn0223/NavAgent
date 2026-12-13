"""Wording check for the task draft (experiments/tasks/DRAFT.md): for each object, the tour frame that shows it
best (ground-truth pose; task authoring only, never an agent path, NTB-6), with the object's 3-D box projected.
Needs numpy + PIL: run with Isaac Sim's python.

    ~/isaacsim-5.1.0/python.sh experiments/tasks/view_check.py --tour <runs/tour_dir> --objects <objects.json> \
        --out experiments/tasks/view_check ID [ID ...]
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.owl_detector import auto_exposure  # noqa: E402


def project(cam, pose, pts):
    """World points -> pixel (u, v, depth) for the camera at base pose (x, y, yaw)."""
    x0, y0, yaw = pose
    mx, my, mz = cam["mount_xyz_base_link"]
    cx_w, cy_w = x0 + mx * math.cos(yaw) - my * math.sin(yaw), y0 + mx * math.sin(yaw) + my * math.cos(yaw)
    out = []
    for X, Y, Z in pts:
        dx, dy = X - cx_w, Y - cy_w
        fwd = dx * math.cos(yaw) + dy * math.sin(yaw)
        left = -dx * math.sin(yaw) + dy * math.cos(yaw)
        up = Z - mz
        if fwd <= 0.1:
            out.append(None)
            continue
        out.append((cam["cx"] - cam["fx"] * left / fwd, cam["cy"] - cam["fy"] * up / fwd, fwd))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tour", type=Path, required=True)
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("ids", nargs="+")
    a = ap.parse_args(argv)
    cam = json.loads((a.tour / "camera.json").read_text())
    frames = [json.loads(x) for x in (a.tour / "frames.jsonl").read_text().splitlines()]
    objs = {o["id"]: o for o in json.loads(a.objects.read_text())["objects"]}
    a.out.mkdir(parents=True, exist_ok=True)
    report = {}
    for oid in a.ids:
        o = objs[oid]
        x0, y0, x1, y1 = o["box"]
        z0, z1 = o.get("z", [0.0, 1.0])
        z0, z1 = max(0.0, z0), max(z1, 0.3)
        corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        centre = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        cands = []
        for f in frames:
            pc = project(cam, f["gt"], [centre])[0]
            if pc is None:
                continue
            u, v, d = pc
            if not (1.2 <= d <= 7.0) or not (40 <= u <= cam["width"] - 40 and 40 <= v <= cam["height"] - 40):
                continue
            cands.append((abs(u - cam["cx"]) / cam["cx"] + abs(d - 3.5) / 3.5, f["file"], f, u, v, d))
        if not cands:
            report[oid] = None
            continue
        best = None
        for _, _, f, u, v, d in sorted(cands)[:60]:   # best-scoring view whose centre pixel is not occluded
            npz = np.load(a.tour / "frames" / f["file"])
            dv = float(npz["depth"][int(v), int(u)])
            seen = dv if math.isfinite(dv) else None
            if best is None:
                best = (f, u, v, d, seen, npz)
            if seen is not None and seen >= d - 0.5:
                best = (f, u, v, d, seen, npz)
                break
        f, u, v, d, seen, npz = best
        img = Image.fromarray(auto_exposure(npz["rgb"]))
        dr = ImageDraw.Draw(img)
        pc = [p for p in project(cam, f["gt"], corners) if p]
        if pc:
            us, vs = [p[0] for p in pc], [p[1] for p in pc]
            dr.rectangle([max(0, min(us)), max(0, min(vs)), min(639, max(us)), min(479, max(vs))], outline=(255, 0, 0), width=3)
        dr.text((8, 8), f"{oid} ({o['label']})  d={d:.1f} m", fill=(255, 255, 0))
        name = f"{oid}.jpg"
        img.save(a.out / name, quality=80)
        report[oid] = {"frame": f["file"], "pose_gt": f["gt"], "distance_m": round(d, 2),
                       "depth_at_centre_m": None if seen is None else round(seen, 2),
                       "occluded": None if seen is None else bool(seen < d - 0.5), "image": name}
    (a.out / "view_check.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
