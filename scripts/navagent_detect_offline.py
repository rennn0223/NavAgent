"""Run a detector over a recorded tour (SPEC M2), so detectors are compared on identical frames.

Isaac Sim's python (numpy/PIL/torch bundled):

    env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh scripts/navagent_detect_offline.py \
        --tour experiments/nav2_agent/runs/<tour_id> --detector owl|vlm

Writes <tour>/obs_<detector>.jsonl in the online worker's format ({"sim_time", "detect_s", "dets"}) plus
<tour>/detector_<detector>.json (manifest). Both detectors see the auto-exposed image. OWLv2 keeps every
score >= 0.05 so the mapping threshold can be chosen afterwards; the VLM gives no scores (1.0).
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from navagent.llm import DEFAULT_ENDPOINT  # noqa: E402
from navagent.owl_detector import auto_exposure, lift  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--tour", required=True, type=Path)
ap.add_argument("--detector", required=True, choices=("owl", "vlm"))
ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="env NAVAGENT_LLM_ENDPOINT")
ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--resume", action="store_true", help="keep existing obs lines and continue after them")
ap.add_argument("--workers", type=int, default=1, help="parallel VLM requests (the server batches up to 4)")
args = ap.parse_args()

cam = json.loads((args.tour / "camera.json").read_text())
frames = [json.loads(line) for line in (args.tour / "frames.jsonl").read_text().splitlines()]
if args.limit:
    frames = frames[:args.limit]

if args.detector == "owl":
    from navagent.owl_detector import OwlDetector
    det = OwlDetector(threshold=0.05)
    manifest = det.manifest()
else:
    from PIL import Image
    from navagent.vlm_detector import VlmDetector
    det = VlmDetector(args.endpoint, args.model)
    manifest = det.manifest()
manifest["preprocess"] = "auto_exposure(p99, gamma 0.6)"
manifest["frames"] = len(frames)

out_path = args.tour / f"obs_{args.detector}.jsonl"
done_t = set()
if args.resume and out_path.exists():
    lines = out_path.read_text().splitlines()
    good = []
    for line in lines:
        try:
            done_t.add(json.loads(line)["sim_time"])
            good.append(line)
        except (ValueError, KeyError):
            break  # a line cut off when the previous run was stopped
    out_path.write_text("".join(g + "\n" for g in good))
errors = 0
t_all = time.time()
todo = [fr for fr in frames if fr["sim_time"] not in done_t]


def process(fr):
    data = np.load(args.tour / "frames" / fr["file"])
    rgb = auto_exposure(data["rgb"])
    t0 = time.time()
    if args.detector == "owl":
        dets, meta = det.detect(rgb), {}
    else:
        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, format="PNG")
        dets, meta = det.detect(buf.getvalue())
    dets = lift(dets, data["depth"].astype(np.float32), cam)
    rec = {"sim_time": fr["sim_time"], "detect_s": round(time.time() - t0, 3), "dets": dets}
    if "error" in meta:
        rec["error"] = meta["error"]
    return rec


with out_path.open("a" if args.resume else "w") as out:
    if args.detector == "vlm" and args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(args.workers) as pool:
            results = pool.map(process, todo)  # keeps frame order
            for i, rec in enumerate(results):
                errors += "error" in rec
                out.write(json.dumps(rec) + "\n")
                out.flush()
                if i % 20 == 0:
                    print(f"[detect {args.detector}] {i}/{len(todo)} last {len(rec['dets'])} dets", flush=True)
    else:
        for i, fr in enumerate(todo):
            rec = process(fr)
            errors += "error" in rec
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if i % 20 == 0:
                print(f"[detect {args.detector}] {i}/{len(todo)} last {len(rec['dets'])} dets", flush=True)
manifest["workers"] = args.workers
manifest["errors"] = errors
manifest["wall_s"] = round(time.time() - t_all, 1)
(args.tour / f"detector_{args.detector}.json").write_text(json.dumps(manifest, indent=1))
print(f"[detect {args.detector}] done: {len(frames)} frames, {errors} errors, {manifest['wall_s']} s -> {out_path}")
