"""Vision-only navigation episodes, headless.

camera RGB -> OWLv2 detections -> text-only LLM action -> validated -> motion primitive -> repeat
Success is judged from simulator ground truth (never shown to the policy).

Run with Isaac Sim's Python (outside conda):
    env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh experiments/vision_nav/run_episodes.py \
        --tasks experiments/vision_nav/tasks.json [--only sofa-behind] [--max-steps 10]
Output: experiments/vision_nav/runs/<UTC>_<id>/{manifest.json, <task>.jsonl, frames/, summary.json}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

ap = argparse.ArgumentParser()
ap.add_argument("--tasks", type=Path, default=HERE / "tasks.json")
ap.add_argument("--only", nargs="*", help="task ids to run")
ap.add_argument("--max-steps", type=int)
ap.add_argument("--dome-intensity", type=float, default=1000.0, help="added dome light (0 = stock lighting only)")
ap.add_argument("--trials", type=int, default=1, help="episodes per task (sampling temperature > 0)")
ap.add_argument("--endpoint", default="http://127.0.0.1:8001/v1")
ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
ap.add_argument("--runs-dir", type=Path, default=HERE / "runs")
ap.add_argument("--no-frames", action="store_true", help="do not save camera frames")
ap.add_argument("--detector", choices=["owlv2", "oracle"], default="owlv2",
                help="oracle = simulator ground-truth 2D boxes (upper bound for perception)")
args = ap.parse_args()

from isaacsim import SimulationApp  # noqa: E402

app = SimulationApp({"headless": True, "width": 320, "height": 240, "anti_aliasing": 0})

import cv2  # noqa: E402
from detector import BASE_VOCAB, Detector, OracleDetector, oracle_label  # noqa: E402
import policy as policy_mod  # noqa: E402
from policy import AHEAD_DEG, FORWARD_M, POLICY_VERSION, TURN_DEG, LLMPolicy, PolicyError  # noqa: E402
from sim_env import SimEnv  # noqa: E402

spec = json.loads(args.tasks.read_text())
tasks = [t for t in spec["tasks"] if not args.only or t["id"] in args.only]
run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8]
run_dir = args.runs_dir / run_id
(run_dir / "frames").mkdir(parents=True, exist_ok=True)

t_boot = time.time()
env = SimEnv(app, str(REPO / spec["scene"]), dome_intensity=args.dome_intensity,
             label_fn=oracle_label if args.detector == "oracle" else None)
detector = OracleDetector() if args.detector == "oracle" else Detector()
boot_s = time.time() - t_boot


def class_instances(label: str) -> list[str]:
    """Outermost environment prims whose oracle class is ``label`` (same mapping the oracle detector uses)."""
    out = []
    for prim in env.stage.Traverse():
        path = str(prim.GetPath())
        if path.startswith("/World/office/") and oracle_label(prim.GetName()) == label \
                and oracle_label(prim.GetParent().GetName()) != label:
            out.append(path)
    return out


def git_head() -> str | None:
    """Commit the code was run from (read from .git, no subprocess); None if unavailable."""
    try:
        head = (REPO / ".git" / "HEAD").read_text().strip()
        if head.startswith("ref: "):
            ref = REPO / ".git" / head[5:]
            if ref.exists():
                return ref.read_text().strip()
            packed = (REPO / ".git" / "packed-refs").read_text().splitlines()
            return next((ln.split()[0] for ln in packed if ln.endswith(" " + head[5:])), None)
        return head
    except OSError:
        return None


manifest = {
    "git_head": git_head(),
    "run_id": run_id, "started_at": datetime.now(timezone.utc).isoformat(), "boot_seconds": round(boot_s, 1),
    "tasks_file": str(args.tasks), "trials": args.trials, "tasks_sha256": hashlib.sha256(args.tasks.read_bytes()).hexdigest(),
    "scene": spec["scene"], "pruned": env.pruned, "drive": {"wheel_radius": env.wheel_radius, "wheel_base": env.wheel_base},
    "camera": {"hfov_deg": env.hfov_deg, "resolution_hw": list(env.sensor.resolution)},
    "lighting": {"added_dome_light_intensity": env.dome_intensity},
    "detector": {"kind": detector.kind, "decoding": getattr(detector, "decoding", None),
                 "model": detector.model_id, "threshold": detector.threshold,
                 "max_area_frac": getattr(detector, "max_area_frac", None),
                 "base_vocab": BASE_VOCAB, "oracle_labeled_prims": env.labeled},
    "policy": {"version": POLICY_VERSION, "ahead_deg": AHEAD_DEG,
               "near": {"bottom": policy_mod.NEAR_BOTTOM, "size": policy_mod.NEAR_SIZE},
               "obstacle_cue": {"bottom": policy_mod.OBSTACLE_BOTTOM, "bearing_deg": policy_mod.OBSTACLE_BEARING,
                                "size": policy_mod.OBSTACLE_SIZE}, "endpoint": args.endpoint, "model": args.model, "forward_m": FORWARD_M, "turn_deg": TURN_DEG,
               "sampling": LLMPolicy().sampling, "thinking": False},
}
(run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
print(f"[vision_nav] run {run_id} boot {boot_s:.0f}s", flush=True)

results = []
for task, trial in [(t, k) for t in tasks for k in range(args.trials)]:
    max_steps = args.max_steps or task.get("max_steps", spec["defaults"]["max_steps"])
    radius = task.get("success_radius_m", spec["defaults"]["success_radius_m"])
    targets = class_instances(task["target_class"])
    if not targets:
        results.append({"task": task["id"], "trial": trial, "status": "CONFIG_ERROR", "reason": "no prims of target_class"})
        print(f"[vision_nav] {task['id']}: no prims of class {task['target_class']!r}", flush=True)
        continue
    boxes = {p: env.xy_aabb(p) for p in targets}
    start_d = min(env.dist_to_box(task["start"]["x"], task["start"]["y"], b) for b in boxes.values())
    min_d = spec["defaults"].get("min_start_dist_m", 0.0)
    if start_d < min_d:  # v0.3: reception-from-c3 started 0.66 m from a reception table and "succeeded" in place
        results.append({"task": task["id"], "trial": trial, "status": "CONFIG_ERROR",
                        "reason": f"start {start_d:.2f} m from target < min_start_dist_m {min_d}"})
        print(f"[vision_nav] {task['id']}: start too close to target ({start_d:.2f} m)", flush=True)
        continue
    env.reset(**{k: task["start"][k] for k in ("x", "y", "yaw_deg")})
    policy = LLMPolicy(endpoint=args.endpoint, model=args.model)
    queries = list(dict.fromkeys([task["goal"]] + BASE_VOCAB))
    log_path = run_dir / f"{task['id']}_t{trial}.jsonl"
    status, steps, path_len = "MAX_STEPS", 0, 0.0
    with log_path.open("x") as log:
        def emit(event, **data):
            log.write(json.dumps({"at": time.time(), "event": event, **data}, ensure_ascii=False) + "\n")
            log.flush(); os.fsync(log.fileno())
        emit("start", task=task, trial=trial, targets=targets, boxes=boxes, max_steps=max_steps, radius_m=radius)
        for steps in range(1, max_steps + 1):
            x, y, yaw = env.pose()
            rgb, oboxes, oinfo = env.observe()
            t0 = time.monotonic()
            dets = detector(rgb, queries, env.hfov_deg, boxes=oboxes, info=oinfo)
            det_s = time.monotonic() - t0
            frame = None
            if not args.no_frames:
                frame = f"frames/{task['id']}_t{trial}_{steps:03d}.jpg"
                cv2.imwrite(str(run_dir / frame), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
            gt = {"x": round(x, 3), "y": round(y, 3), "yaw_deg": round(yaw * 57.29578, 1),
                  "dist_to_target_m": round(min(env.dist_to_box(x, y, b) for b in boxes.values()), 3)}
            try:
                rec = policy.decide(task["goal"], dets)
            except PolicyError as e:
                emit("step", step=steps, gt=gt, detections=dets, detect_s=round(det_s, 3), frame=frame, policy_error=e.code,
                     policy_raw=(e.raw or "")[:4000] if e.raw is not None else None)
                status = e.code
                break
            action = rec["action"]["action"]
            if action == "FORWARD":
                exe = env.forward(FORWARD_M)
                path_len += exe["moved_m"]
                if exe.get("blocked"):
                    policy.note_blocked()
            elif action in ("TURN_LEFT", "TURN_RIGHT"):
                exe = env.turn(TURN_DEG if action == "TURN_LEFT" else -TURN_DEG)
            else:
                exe = {}
            emit("step", step=steps, gt=gt, detections=dets, detect_s=round(det_s, 3), frame=frame, policy=rec, executed=exe)
            print(f"[vision_nav] {task['id']}/t{trial} #{steps} d={gt['dist_to_target_m']:.2f}m "
                  f"saw={[d['label'] for d in dets[:3]]} -> {action} ({rec['latency_s']}s)", flush=True)
            if action == "STOP":
                status = "STOPPED"
                break
        x, y, yaw = env.pose()
        final_d = min(env.dist_to_box(x, y, b) for b in boxes.values())
        success = status == "STOPPED" and final_d <= radius
        res = {"task": task["id"], "trial": trial, "status": status, "success": success, "steps": steps,
               "final_dist_m": round(final_d, 3), "path_len_m": round(path_len, 2),
               "final_pose": {"x": round(x, 3), "y": round(y, 3), "yaw_deg": round(yaw * 57.29578, 1)}}
        emit("summary", **res)
    results.append(res)
    print(f"[vision_nav] {task['id']}/t{trial}: {res}", flush=True)

import resource  # noqa: E402

summary = {"run_id": run_id, "finished_at": datetime.now(timezone.utc).isoformat(),
           "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2), "results": results,
           "success": sum(r.get("success", False) for r in results), "total": len(results),
           "per_task": {t["id"]: f"{sum(r.get('success', False) for r in results if r['task'] == t['id'])}"
                                  f"/{sum(r['task'] == t['id'] for r in results)}" for t in tasks}}
(run_dir / "summary.json").write_text(json.dumps(summary, indent=1))
print(f"[vision_nav] done: {summary['success']}/{summary['total']} -> {run_dir}", flush=True)
env.close()
app.close()
