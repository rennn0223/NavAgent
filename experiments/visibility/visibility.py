"""Object visibility labels (method: VISIBILITY.md, user decision 2026-12-13). Needs numpy: run with Isaac Sim's
python. Ground truth (poses, object boxes) is read for labelling only (NTB-6).

    ~/isaacsim-5.1.0/python.sh experiments/visibility/visibility.py --tour <tour> --objects <objects.json> \
        --out experiments/visibility/visibility.json --md experiments/visibility/not_covered.md
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.labels import STRUCTURE  # noqa: E402

MIN_D, MAX_D = 0.3, 8.0       # navagent/owl_detector.py MIN_DEPTH / MAX_DEPTH
MIN_AREA = 256                # px^2, too_small
MATCH, MIN_FRAMES = 0.10, 2   # visible: >= 2 frames with match share >= 0.10 ...
MIN_FRAME_SHARE = 0.25        # ... and those frames >= 25 % of the frames in view (revision before commit)
TOL, FLOOR = 0.3, 0.15        # m


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def project(cam, pose, pts):
    x0, y0, yaw = pose
    mx, my, mz = cam["mount_xyz_base_link"]
    c, s = math.cos(yaw), math.sin(yaw)
    cx, cy = x0 + mx * c - my * s, y0 + mx * s + my * c
    out = []
    for X, Y, Z in pts:
        dx, dy = X - cx, Y - cy
        fwd, left, up = dx * c + dy * s, -dx * s + dy * c, Z - mz
        out.append(None if fwd <= 0.05 else (cam["cx"] - cam["fx"] * left / fwd, cam["cy"] - cam["fy"] * up / fwd, fwd))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tour", type=Path, required=True)
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--md", type=Path, required=True)
    a = ap.parse_args(argv)
    cam = json.loads((a.tour / "camera.json").read_text())
    W, H = cam["width"], cam["height"]
    frames = [json.loads(x) for x in (a.tour / "frames.jsonl").read_text().splitlines()]
    objs = [o for o in json.loads(a.objects.read_text())["objects"] if o["label"] not in STRUCTURE]
    geo = []
    for o in objs:
        x0, y0, x1, y1 = o["box"]
        z0, z1 = o.get("z", [0.0, 1.0])
        z0, z1 = max(0.0, z0), max(z1, 0.3)
        geo.append(([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)],
                    ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), z0, z1))
    st = [{"h_cov": 0, "v_any": 0, "big": 0, "match_frames": 0, "m": 0, "n": 0, "b": 0, "px": 0} for _ in objs]
    vv_cache = np.arange(H, dtype=np.float32)[:, None]
    for f in frames:
        dep = None
        for i, (corners, centre, z0, z1) in enumerate(geo):
            pc = project(cam, f["gt"], corners)
            ce = project(cam, f["gt"], [centre])[0]
            vis = [p for p in pc if p]
            if not vis or ce is None or not (MIN_D <= ce[2] <= MAX_D):
                continue
            us, vs, ds = [p[0] for p in vis], [p[1] for p in vis], [p[2] for p in vis]
            if max(us) < 0 or min(us) > W - 1:
                continue
            st[i]["h_cov"] += 1
            if max(vs) < 0 or min(vs) > H - 1:
                continue
            st[i]["v_any"] += 1
            u0, u1 = max(0, int(min(us))), min(W - 1, int(max(us)))
            v0, v1 = max(0, int(min(vs))), min(H - 1, int(max(vs)))
            if (u1 - u0 + 1) * (v1 - v0 + 1) < MIN_AREA:
                continue
            st[i]["big"] += 1
            if dep is None:
                dep = np.load(a.tour / "frames" / f["file"])["depth"].astype(np.float32)
            patch = dep[v0:v1 + 1, u0:u1 + 1]
            fin = np.isfinite(patch)
            height = cam["mount_xyz_base_link"][2] - (vv_cache[v0:v1 + 1] - cam["cy"]) * patch / cam["fy"]
            m = fin & (patch >= min(ds) - TOL) & (patch <= max(ds) + TOL) & (height >= max(z0, FLOOR)) & (height <= z1 + 0.1)
            nr = fin & (patch < min(ds) - TOL)
            bh = (~fin) | (patch > max(ds) + TOL)
            share = float(m.mean())
            st[i]["match_frames"] += share >= MATCH
            st[i]["m"] += int(m.sum()); st[i]["n"] += int(nr.sum()); st[i]["b"] += int(bh.sum()); st[i]["px"] += m.size
    res, counts = {}, {}
    for o, s in zip(objs, st):
        if s["h_cov"] == 0:
            vis, why = False, "not_covered"
        elif s["v_any"] == 0:
            vis, why = False, "out_of_fov"
        elif s["big"] == 0:
            vis, why = False, "too_small"
        elif s["match_frames"] >= MIN_FRAMES and s["match_frames"] >= MIN_FRAME_SHARE * s["big"]:
            vis, why = True, None
        else:
            vis, why = False, ("occluded" if s["n"] > s["b"] else "not_rendered")
        px = max(1, s["px"])
        res[o["id"]] = {"label": o["label"], "visible": vis, "reason": why, "frames_in_view": s["big"],
                        "frames_match": s["match_frames"], "match": round(s["m"] / px, 3),
                        "nearer": round(s["n"] / px, 3), "behind": round(s["b"] / px, 3)}
        counts.setdefault(o["label"], {}).setdefault(why or "visible", 0)
        counts[o["label"]][why or "visible"] += 1
    out = {"method": "experiments/visibility/VISIBILITY.md", "method_sha256": sha(Path(__file__).with_name("VISIBILITY.md")),
           "script_sha256": sha(Path(__file__)), "tour": a.tour.name,
           "frames_jsonl_sha256": sha(a.tour / "frames.jsonl"), "camera_sha256": sha(a.tour / "camera.json"),
           "objects_sha256": sha(a.objects), "objects_labelled": len(res),
           "params": {"depth_range_m": [MIN_D, MAX_D], "min_area_px2": MIN_AREA, "match_share": MATCH,
                      "min_frames": MIN_FRAMES, "min_frame_share": MIN_FRAME_SHARE, "depth_tol_m": TOL, "floor_m": FLOOR},
           "counts_by_label": counts, "objects": res}
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    nc = sorted((v["label"], k) for k, v in res.items() if v["reason"] == "not_covered")
    md = [f"# 巡檢沒拍到的物件（not_covered，{len(nc)} 個）", "",
          f"巡檢 `{a.tour.name}`（lobby-v1）。判定方法見 `VISIBILITY.md`。要不要補拍，之後由使用者決定。", "",
          "| 類別 | 數量 | 物件 id |", "|---|---|---|"]
    by = {}
    for lab, k in nc:
        by.setdefault(lab, []).append(k)
    for lab, ks in sorted(by.items()):
        md.append(f"| {lab} | {len(ks)} | {', '.join(ks)} |")
    a.md.write_text("\n".join(md) + "\n")
    print(json.dumps(counts, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
