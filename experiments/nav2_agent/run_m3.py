"""M3 runner (SPEC §24-25): L2-L5 instructions with camera memory, live mapping, verify and explore.

Needs: navagent_sim.py with --camera and --io-dir, Nav2, the perception worker writing <io>/obs.jsonl
(``scripts/navagent_perception.py --detector vlm``), and Qwen4 with image input. System python, Jazzy:

    /usr/bin/python3 experiments/nav2_agent/run_m3.py --io-dir <io> --memory runs/<tour>/memory_vlm_t0_h5_est.json

Per episode the live map and the camera coverage restart from the prior (the tour's memory and the area
the tour saw). Live detections are placed with the AMCL pose at the frame's time (never truth: NTB-6).
Scoring uses truth: every step must be reached (within the success radius of one of its targets) in
order, and the last one also needs the agent's done.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provenance import git_state, untracked, vllm_image  # noqa: E402
import sim_version  # noqa: E402
from run_m1 import HealthFailed, running_params, Sampler, SimIO, git_head, health_gate, make_validator, motion_metrics, sha, start_resmon, stop_resmon  # noqa: E402

from navagent.agent import Agent  # noqa: E402
from navagent.explore import Coverage  # noqa: E402
from navagent.goals import GoalError, GoalValidator, Pose  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient  # noqa: E402
from navagent.mapping import LABELS, LiveMemory, ObjectMap  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402
from memory_versions import floor_filter  # noqa: E402
from navagent.ros_backend import RosNav  # noqa: E402
from navagent.vlm_detector import VlmVerifier  # noqa: E402

LIVE_MIN_HITS = 2
EXPLORE_DRIVE_S = 90.0
EXPLORE_HEADING_S = 20.0
EXPLORE_OBS_WAIT_S = 15.0   # per heading: wait until the perception worker has processed a frame there
AE_PERCENTILE, AE_GAMMA = 99.0, 0.6


def frame_jpeg(frames: Path, not_before: float, timeout_s: float = 30.0) -> tuple[bytes, float]:
    w0 = time.monotonic()
    while True:
        files = sorted(f for f in frames.glob("*.npz") if ".tmp" not in f.name)
        if files and float(files[-1].stem) >= not_before:
            try:
                rgb = np.load(files[-1])["rgb"].astype(np.float32)
                t = float(files[-1].stem)
                break
            except (OSError, ValueError, KeyError, EOFError):
                pass
        if time.monotonic() - w0 > timeout_s:
            raise TimeoutError("no camera frame")
        time.sleep(0.05)
    hi = max(float(np.percentile(rgb, AE_PERCENTILE)), 1.0)
    img = (np.clip(rgb / hi, 0, 1) ** AE_GAMMA * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="JPEG", quality=90)
    return buf.getvalue(), t


class LiveMapper(threading.Thread):
    """Tails obs.jsonl: each processed frame updates the live object map and the camera coverage."""

    def __init__(self, obs_path: Path, nav: RosNav, live: ObjectMap, cov: Coverage, t_start: float):
        super().__init__(daemon=True)
        self.path, self.nav, self.live, self.cov, self.t_start = obs_path, nav, live, cov, t_start
        self.stop_flag = threading.Event()
        self.frames = self.no_pose = 0
        self.last_sim_t = -1.0
        self.lock = threading.Lock()

    def run(self):
        with self.path.open() as fh:
            fh.seek(0, 2)  # only frames from now on
            buf = ""
            while not self.stop_flag.is_set():
                chunk = fh.readline()
                if not chunk:
                    time.sleep(0.1)
                    continue
                buf += chunk
                if not buf.endswith("\n"):
                    continue
                line, buf = buf, ""
                try:
                    obs = json.loads(line)
                except ValueError:
                    continue
                if obs["sim_time"] < self.t_start:
                    continue
                pose = None
                for _ in range(20):
                    pose = self.nav.pose_at(obs["sim_time"])
                    if pose is not None:
                        break
                    time.sleep(0.05)
                if pose is None:
                    self.no_pose += 1
                    continue
                with self.lock:
                    self.live.add(obs, pose)
                    self.cov.observe(pose)
                    self.frames += 1
                    self.last_sim_t = obs["sim_time"]


class Backends:
    """verify (looker) and explore (explorer) for the agent; deterministic except the VLM answer."""

    def __init__(self, nav: RosNav, frames: Path, verifier: VlmVerifier, memory: LiveMemory, mapper: LiveMapper,
                 cov: Coverage, validator: GoalValidator, log, save_prefix: Path | None = None):
        self.nav, self.frames, self.verifier, self.memory = nav, frames, verifier, memory
        self.save_prefix, self.n_verify = save_prefix, 0
        self.mapper, self.cov, self.validator, self.log = mapper, cov, validator, log
        self.visited: list[tuple[float, float]] = []

    def sim_now(self) -> float:
        return self.nav.node.get_clock().now().nanoseconds / 1e9

    def _drive(self, pose: Pose, timeout_s: float) -> str:
        self.nav.navigate(pose)
        res = self.nav.wait_result(timeout_s)
        if res == "active":
            self.nav.cancel()
            res = "timeout"
        return res

    def look(self, obj: MemoryObject) -> bool:
        x, y, yaw = self.nav.pose()
        cx, cy = obj.center
        want = math.atan2(cy - y, cx - x)
        turned = None
        if abs((want - yaw + math.pi) % (2 * math.pi) - math.pi) > math.radians(15):
            try:
                turned = self._drive(self.validator.check_point(x, y, want), 20.0)
            except GoalError as e:
                turned = "invalid:" + e.code
        t_from = self.sim_now() + 0.3
        try:
            jpeg, ft = frame_jpeg(self.frames, t_from)
        except TimeoutError:
            self.log("verify_detail", id=obj.id, error="NO_FRAME")
            return False
        ok, meta = self.verifier.verify(jpeg, obj.label)
        if self.save_prefix is not None:  # the exact image the verifier saw, for inspection
            self.n_verify += 1
            Path(f"{self.save_prefix}_verify{self.n_verify}_{obj.id}_{'yes' if ok else 'no'}.jpg").write_bytes(jpeg)
        self.log("verify_detail", id=obj.id, label=obj.label, turned=turned, frame_t=ft,
                 answer=meta.get("answer"), error=meta.get("error"), latency_s=meta.get("latency_s"))
        return ok

    def explore(self) -> dict:
        x, y, _ = self.nav.pose()
        before = self.memory.label_counts()
        with self.mapper.lock:
            frac0 = self.cov.explored_frac()
            vps = self.cov.viewpoints((x, y), self.validator, limit=3, exclude=self.visited)
        if not vps:
            return {"error": "NOTHING_LEFT_TO_EXPLORE", "explored_frac": round(frac0, 3)}
        vp = vps[0]
        self.visited.append((vp["pose"].x, vp["pose"].y))
        self.log("explore_target", pose={"x": vp["pose"].x, "y": vp["pose"].y, "yaw": vp["pose"].yaw},
                 gain=vp["gain"], distance_m=vp["distance_m"])  # log only; not sent to the LLM
        res = self._drive(vp["pose"], EXPLORE_DRIVE_S)
        headings = []
        if res == "succeeded":
            px, py, _ = self.nav.pose()
            for k in range(4):
                yaw = vp["pose"].yaw + k * math.pi / 2
                if k:
                    try:
                        r = self._drive(self.validator.check_point(px, py, yaw), EXPLORE_HEADING_S)
                    except GoalError:
                        continue
                    if r != "succeeded":
                        continue
                n0, w0 = self.mapper.frames, time.monotonic()
                t0 = self.sim_now()
                while time.monotonic() - w0 < EXPLORE_OBS_WAIT_S and not (
                        self.mapper.frames > n0 and self.mapper.last_sim_t > t0):
                    time.sleep(0.1)
                headings.append(round(math.degrees(yaw) % 360))
        after = self.memory.label_counts()
        new = {k: v - before.get(k, 0) for k, v in after.items() if v > before.get(k, 0)}
        with self.mapper.lock:
            frac1 = self.cov.explored_frac()
        return {"drive": res, "new_objects": new, "explored_frac": round(frac1, 3),
                "explored_gain": round(frac1 - frac0, 3)}


def step_targets(step: dict, truth: list[MemoryObject]) -> list[MemoryObject]:
    if "classes" in step:
        return [o for o in truth if o.label in step["classes"]]
    rel = step["relation"]
    refs = [o for o in truth if o.label == rel["of"]]
    return [o for o in truth if o.label == rel["label"] and
            any(min(o.dist(*r.center), r.dist(*o.center)) <= rel["within_m"] for r in refs)]


def score(task: dict, truth, samples, final_gt, status: str, radius: float) -> dict:
    xs = [(s["x"], s["y"]) for s in samples if s["x"] is not None]
    steps = [step_targets(st, truth) for st in task["steps"]]
    reached_at, t = [], 0
    for i, targets in enumerate(steps):
        idx = next((k for k in range(t, len(xs)) if min(o.dist(*xs[k]) for o in targets) <= radius), None)
        reached_at.append(idx)
        if idx is None:
            break
        t = idx
    final_d = min(o.dist(final_gt["x"], final_gt["y"]) for o in steps[-1])
    in_order = len(reached_at) == len(steps) and all(r is not None for r in reached_at)
    return {"success": status == "DONE" and final_d <= radius and in_order,
            "final_dist_m": round(final_d, 3), "steps_reached": sum(r is not None for r in reached_at),
            "n_steps": len(steps), "n_targets": [len(s) for s in steps]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--memory", required=True, type=Path, help="prior camera memory (build_memory.py, est pose)")
    ap.add_argument("--tasks", type=Path, default=Path(__file__).with_name("tasks_m3.json"))
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--vllm-container", default="qwen4-vllm",
                    help="model server container, inspected read-only for the manifest (image digest)")
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="env NAVAGENT_LLM_ENDPOINT")
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("runs"))
    args = ap.parse_args(argv)

    spec = json.loads(args.tasks.read_text())
    tasks = [t for t in spec["tasks"] if not args.only or t["id"] in args.only.split(",")]
    radius, max_turns = spec["defaults"]["success_radius_m"], spec["defaults"]["max_turns"]
    snap = json.loads(args.memory.read_text())
    if snap.get("pose") != "est":
        raise SystemExit("prior memory must be built from estimated poses (NTB-6)")
    tour_dir = args.memory.parent
    sim = SimIO(args.io_dir)
    dump = json.loads((args.io_dir / "objects.json").read_text())
    try:                       # scoring truth: memory version from the task file (tasks_m3 0.2.0: v2.1, user 2026-12-13)
        keep, floor_rule = floor_filter(spec["defaults"].get("memory_version", "v1"))
    except ValueError as e:
        raise SystemExit(str(e))
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]
             if keep is None or keep(o)]
    perception = json.loads((args.io_dir / "perception.json").read_text())

    gs = git_state(ROOT)                            # user 2026-12-13: never run from an uncommitted tree
    if gs["dirty"] is not False:
        raise SystemExit(f"working tree not clean (tracked changes: {gs['modified']}); commit first")
    isaac = sim_version.isaac_sim()                 # user 2026-12-13: every run records which Isaac Sim serves it
    if not isaac["ok"]:
        raise SystemExit(f"cannot identify the running Isaac Sim (navagent_sim.py): {isaac}")
    nav = RosNav("carter1")
    nav.wait_ready(120)
    validator, env = make_validator(nav)
    llm = ChatClient(args.endpoint, args.model, stream=True)   # stream: B-2 time to first token
    verifier = VlmVerifier(args.endpoint, args.model, vocab=LABELS)
    tour_poses = [json.loads(line)["est"] for line in (tour_dir / "frames.jsonl").read_text().splitlines()]

    run_id = "m3_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:6]
    out = args.out / run_id
    out.mkdir(parents=True)
    resmon, resmon_cmd = start_resmon(out)
    params = ROOT / "navagent" / "config" / "nav2_carter1.yaml"
    print(f"run {run_id}: {len(tasks)} tasks x {args.trials} trials", flush=True)

    results, manifest_written, stopped = [], False, None
    for task in tasks:
        if stopped:
            break
        for trial in range(args.trials):
            with (out / f"{task['id']}_t{trial}.jsonl").open("w") as fh:
                def emit(event, **data):
                    fh.write(json.dumps({"at": round(time.time(), 3), "event": event, **data}, ensure_ascii=False) + "\n")
                    fh.flush()

                st = task["start"]
                nav.cancel()
                time.sleep(1.0)
                nav.reset_state()
                done = sim.reset(st["x"], st["y"], st["yaw_deg"])
                for _ in range(3):
                    nav.set_initial_pose(st["x"], st["y"], math.radians(st["yaw_deg"]))
                    time.sleep(1.0)
                nav.clear_costmaps()
                time.sleep(2.0)
                try:
                    health_gate(nav, emit, out, f"{task['id']}_t{trial}")
                except HealthFailed as e:
                    stopped = str(e)
                    break

                cov = Coverage(nav.grid)
                for p in tour_poses:
                    if p:
                        cov.observe(p)
                live = ObjectMap(min_hits=LIVE_MIN_HITS)
                prior = SemanticMemory.from_sim_dump(args.memory, vocab=LABELS)
                memory = LiveMemory(prior, live, vocab=LABELS)
                t_start = nav.node.get_clock().now().nanoseconds / 1e9
                mapper = LiveMapper(args.io_dir / "obs.jsonl", nav, live, cov, t_start)
                mapper.start()
                be = Backends(nav, args.io_dir / "frames", verifier, memory, mapper, cov, validator, emit,
                              save_prefix=out / f"{task['id']}_t{trial}")
                agent = Agent(llm, memory, validator, nav, log=emit, max_turns=max_turns, toolset="m3",
                              looker=be.look, explorer=be.explore)
                if not manifest_written:
                    manifest = {"run_id": run_id, "git_head": git_head(), "git_state": git_state(ROOT), "git_untracked": untracked(ROOT), "vllm_image": vllm_image(args.vllm_container), "condition": "M3",
                                "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                "tasks_file": str(args.tasks.relative_to(ROOT)), "tasks_sha256": sha(args.tasks),
                                "tasks_version": spec["version"], "trials": args.trials, "success_radius_m": radius,
                                "agent": agent.manifest(), "verifier": verifier.manifest(),
                                "memory": {"condition": "camera prior + live", "prior": str(args.memory),
                                           "prior_sha256": sha(args.memory), "prior_detector": snap.get("detector"),
                                           "prior_params": snap.get("params"), "live_min_hits": LIVE_MIN_HITS,
                                           "live_perception": perception.get("detector"),
                                           "coverage_seed": "tour est poses"},
                                "explore": {"drive_s": EXPLORE_DRIVE_S, "heading_s": EXPLORE_HEADING_S},
                                "nav2_params_sha256": sha(params), "scene": dump.get("scene"), "isaac_sim": isaac, "environment": env,
                                "resmon": resmon_cmd, "truth_floor_rule": floor_rule,
                                "truth_objects": len(truth), "nav2_params_running": running_params(out)}
                    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
                    manifest_written = True
                emit("start", task=task, trial=trial, reset=done, isaac_sim=sim_version.isaac_sim(), prior_objects=len(prior.objects))
                sampler = Sampler(sim, nav, agent)
                sampler.start()
                outcome = agent.run(task["instruction"])
                nav.cancel()
                time.sleep(1.0)
                sampler.stop_flag.set()
                sampler.join()
                mapper.stop_flag.set()
                g = sim.gt()
                sc = score(task, truth, sampler.samples, g, outcome["status"], radius)
                summary = {"task": task["id"], "level": task["level"], "trial": trial, "status": outcome["status"],
                           "turns": outcome["turns"], **sc,
                           "final_gt": {k: round(g[k], 3) for k in ("x", "y", "yaw")},
                           "live_frames": mapper.frames, "live_objects": len(live.objects()),
                           "rejected": sorted(memory.rejected), "verified": sorted(agent.verified),
                           "explored_frac": round(cov.explored_frac(), 3), "arrivals": agent.arrivals,
                           "stuck": outcome.get("stuck"), **motion_metrics(sampler.samples)}
                emit("samples", samples=sampler.samples)
                if sampler.odom:   # log extension (2026-12-14): wheel odometry vs truth, post-hoc diagnosis only
                    emit("odom_samples", samples=sampler.odom)
                emit("summary", **summary)
            results.append(summary)
            print(json.dumps(summary, ensure_ascii=False), flush=True)

    n_ok = sum(r["success"] for r in results)
    (out / "summary.json").write_text(json.dumps({"run_id": run_id, "success": n_ok, "n": len(results),
                                                   "stopped_by_health_check": stopped, "llm_served": llm.served_summary(), "verifier_served": verifier.client.served_summary(), "results": results}, ensure_ascii=False, indent=1))
    print(f"success {n_ok}/{len(results)}  -> {out}", flush=True)
    stop_resmon(resmon)
    nav.close()
    return 0 if stopped is None else 3


if __name__ == "__main__":
    sys.exit(main())
