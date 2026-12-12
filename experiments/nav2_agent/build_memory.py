"""Build camera object memory from a recorded tour and score it against simulator truth (SPEC M2).

    python3 experiments/nav2_agent/build_memory.py --tour runs/<tour_id> --detector owl --threshold 0.15

Uses obs_<detector>.jsonl (navagent_detect_offline.py) and the AMCL pose recorded with each frame.
Detections recorded before environment v1.1 have no ``depth_extent_m``; they are lifted again from the
tour's saved depth frames (same boxes, same p_base), so v1.1 memory boxes need no new tour or detector run.
``--pose gt`` substitutes the true pose: an analysis condition only (separates detection error from
localisation error), never used for task runs (NTB-6). Writes memory_<detector>_<tag>.json, loadable by
SemanticMemory.from_sim_dump (run_m1.py --memory), and prints precision / recall.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from navagent.mapping import GATE_M, MIN_HITS, ObjectMap, score_memory  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402

# Recall is counted for the task classes, on truth objects inside the toured lobby.
RECALL_CLASSES = ("sofa", "reception desk", "information desk", "water cooler")
LOBBY = (-16.0, -13.0, 6.0, 13.0)  # x0, y0, x1, y1


def relift(tour: Path, fr: dict, dets: list[dict]) -> list[dict]:
    """Old detections -> lifted again with the v1.1 lift (adds depth_extent_m)."""
    import numpy as np
    from navagent.owl_detector import lift
    cam = json.loads((tour / "camera.json").read_text())
    depth = np.load(tour / "frames" / fr["file"])["depth"].astype(np.float32)
    raw = [{k: v for k, v in d.items() if k not in ("p_base", "depth_m", "width_m", "depth_extent_m")} for d in dets]
    return lift(raw, depth, cam)


def build(tour: Path, detector: str, threshold: float, min_hits: int, gate: float, pose: str):
    frames = {round(f["sim_time"], 3): f for f in map(json.loads, (tour / "frames.jsonl").read_text().splitlines())}
    om = ObjectMap(gate_m=gate, min_hits=min_hits)
    skipped = relifted = 0
    for line in (tour / f"obs_{detector}.jsonl").read_text().splitlines():
        obs = json.loads(line)
        fr = frames.get(round(obs["sim_time"], 3))
        p = fr and fr.get(pose)
        if not p:
            skipped += 1
            continue
        obs["dets"] = [d for d in obs["dets"] if d["score"] >= threshold]
        if obs["dets"] and any("depth_extent_m" not in d for d in obs["dets"]):
            obs["dets"] = relift(tour, fr, obs["dets"])
            relifted += 1
        om.add(obs, tuple(p))
    build.relifted = relifted
    return om, skipped


def recall(objects: list[MemoryObject], truth: list[MemoryObject], radius: float = 1.0) -> dict:
    out = {}
    x0, y0, x1, y1 = LOBBY
    for c in RECALL_CLASSES:
        inst = [t for t in truth if t.label == c and x0 <= t.center[0] <= x1 and y0 <= t.center[1] <= y1]
        mem = [o for o in objects if o.label == c]
        found = sum(any(t.dist(*o.center) <= radius for o in mem) for t in inst)
        out[c] = {"truth": len(inst), "found": found}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tour", required=True, type=Path)
    ap.add_argument("--detector", required=True)
    ap.add_argument("--threshold", type=float, default=0.0)
    ap.add_argument("--min-hits", type=int, default=MIN_HITS)
    ap.add_argument("--gate", type=float, default=GATE_M)
    ap.add_argument("--pose", choices=("est", "gt"), default="est")
    ap.add_argument("--tag", default="")
    args = ap.parse_args(argv)

    om, skipped = build(args.tour, args.detector, args.threshold, args.min_hits, args.gate, args.pose)
    dump = json.loads((args.tour / "objects.json").read_text())
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]]
    objs = om.objects()
    score = score_memory(objs, truth)
    rec = recall(objs, truth)
    snap = om.snapshot()
    snap.update({"tour": args.tour.name, "detector": args.detector, "threshold": args.threshold, "pose": args.pose,
                 "frames_skipped": skipped, "frames_relifted": getattr(build, "relifted", 0),
                 "score": score, "recall": rec})
    tag = args.tag or f"t{args.threshold:g}_h{args.min_hits}_{args.pose}"
    path = args.tour / f"memory_{args.detector}_{tag}.json"
    path.write_text(json.dumps(snap, indent=1))
    print(json.dumps({"memory": path.name, "objects": score["objects"], "precision": score["precision"],
                      "recall": {k: f"{v['found']}/{v['truth']}" for k, v in rec.items()},
                      "per_class": {k: f"{v['correct']}/{v['objects']}" for k, v in score["per_class"].items()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
