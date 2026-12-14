"""Baseline B2 runner (SPEC §25): VLM + velocity sequences + lidar reflex, after Unitree RobotSkills'
navigation skill. Same tasks, starts, scoring and stop-and-go sampler as run_m1.py; no map, no memory.

Needs navagent_sim.py with --camera and --io-dir (no perception worker), Nav2 running (its velocity
smoother + collision monitor carry our commands; no Nav2 goals are sent), and the Qwen4 endpoint with
image input and tool calling. System python, host Jazzy sourced:

    /usr/bin/python3 experiments/nav2_agent/run_seq_baseline.py --io-dir <dir> [--only sofa-behind]

Durations in velocity plans are simulation seconds (the simulator runs slower than real time); LLM
latency is wall time. Both clocks are logged.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import io
import json
import math
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_m1 import Sampler, SimIO, git_head, motion_metrics, sha  # noqa: E402

from navagent.llm import DEFAULT_ENDPOINT  # noqa: E402
from navagent import seq_baseline as sb  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402
from navagent.ros_backend import RosNav  # noqa: E402

BASELINE_VERSION = "0.1.0"
LIDAR_X = -0.232            # front_3d_lidar in base_link (tf)
MAX_STEPS = 40
EPISODE_WALL_S = 600.0
KEEP_IMAGES = 4              # Unitree maxImagesPerRequest
AE_PERCENTILE, AE_GAMMA = 99.0, 0.6  # same image processing as the M2 detectors

SYSTEM = """You control a wheeled robot (Nova Carter, 0.75 m long, 0.5 m wide) in an office building, using
only its forward camera (90 degree horizontal field of view, mounted 0.55 m high; the image centre is
straight ahead). Your task is the user's instruction. You have no map.

Tools:
- observe(): returns the current camera frame.
- submit_sequence(segments, observe_after_s): segments = [{"vx": m/s, "vyaw": rad/s, "duration": s}, ...].
  vx in [-0.2, 0.6], |vyaw| <= 0.5 (positive = turn left), at most 20 s and 5 m per call. Returns right
  away while the robot keeps executing; after observe_after_s seconds you get a new frame. A new
  sequence replaces the running one. Prefer this for continuous motion.
- turn(angle_deg): turn in place (positive = left), returns a frame when finished.
- move(distance_m): drive straight up to 3 m (negative = backward), returns a frame when finished.
- stop(): stop now.
- done(note): you have arrived: the target is in front of you and within about 1 m.
- give_up(reason): you cannot complete the task.

Rules:
1. Never collide. A lidar reflex limits forward speed near obstacles (stops at 0.45 m) but does not see
   glass or very low objects; turning in place is not limited.
2. Thinking takes time while the robot moves: make each sequence cover the suggested_horizon_s in the
   tool result, so the robot does not stop between your decisions, but do not drive blind into the unknown.
3. Search by turning and looking. Move toward places where the target is likely.
4. Call done only when the camera shows the target close in front of you. Never claim arrival otherwise.
5. Call exactly one tool per reply."""

TOOLS = [
    {"type": "function", "function": {"name": "observe", "description": "Get the current camera frame.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "submit_sequence", "description": "Execute velocity segments; returns immediately.",
        "parameters": {"type": "object", "properties": {
            "segments": {"type": "array", "items": {"type": "object", "properties": {
                "vx": {"type": "number"}, "vyaw": {"type": "number"}, "duration": {"type": "number"}},
                "required": ["duration"]}},
            "observe_after_s": {"type": "number"}}, "required": ["segments"]}}},
    {"type": "function", "function": {"name": "turn", "description": "Turn in place (positive = left).",
                                      "parameters": {"type": "object", "properties": {
                                          "angle_deg": {"type": "number"}}, "required": ["angle_deg"]}}},
    {"type": "function", "function": {"name": "move", "description": "Drive straight (negative = backward).",
                                      "parameters": {"type": "object", "properties": {
                                          "distance_m": {"type": "number"}}, "required": ["distance_m"]}}},
    {"type": "function", "function": {"name": "stop", "description": "Stop now.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "done", "description": "Arrived at the target.",
                                      "parameters": {"type": "object", "properties": {
                                          "note": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "give_up", "description": "Cannot complete the task.",
                                      "parameters": {"type": "object", "properties": {
                                          "reason": {"type": "string"}}}}},
]


class Robot:
    """Camera frames, sim clock, reflex executor."""

    def __init__(self, nav: RosNav, io_dir: Path):
        self.nav, self.frames = nav, io_dir / "frames"
        self.ex = sb.Executor(nav.send_velocity, self.clearance, clock=self.sim_now)
        self.ex.start()

    def sim_now(self) -> float:
        return self.nav.node.get_clock().now().nanoseconds / 1e9

    def clearance(self):
        s = self.nav.scan
        if s is None or time.monotonic() - s[0] > 2.0:
            return None
        return sb.front_clearance(s[1], s[2], s[3], LIDAR_X, range_min=s[4], range_max=s[5])

    def wait_sim(self, seconds: float, wall_cap: float = 120.0):
        t_end, w0 = self.sim_now() + seconds, time.monotonic()
        while self.sim_now() < t_end and time.monotonic() - w0 < wall_cap:
            time.sleep(0.05)

    def frame_jpeg(self, not_before: float) -> tuple[bytes, float]:
        """Newest frame written at or after sim time ``not_before`` (waits up to 30 s wall)."""
        w0 = time.monotonic()
        while True:
            files = sorted(f for f in self.frames.glob("*.npz") if ".tmp" not in f.name)
            if files and float(files[-1].stem) >= not_before - 0.6:
                try:
                    rgb = np.load(files[-1])["rgb"].astype(np.float32)
                    t = float(files[-1].stem)
                    break
                except (OSError, ValueError, KeyError, EOFError):
                    pass
            if time.monotonic() - w0 > 30:
                raise TimeoutError("no camera frame")
            time.sleep(0.05)
        hi = max(float(np.percentile(rgb, AE_PERCENTILE)), 1.0)
        img = (np.clip(rgb / hi, 0, 1) ** AE_GAMMA * 255).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(img).save(buf, format="JPEG", quality=85)
        return buf.getvalue(), t


class SeqAgent:
    def __init__(self, robot: Robot, endpoint: str, model: str, log):
        self.robot, self.endpoint, self.model, self.log = robot, endpoint.rstrip("/"), model, log
        self.thinking = False
        self.latency_ema = None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def manifest(self) -> dict:
        return {"baseline": "B2 velocity-sequence (Unitree RobotSkills navigation style)",
                "version": BASELINE_VERSION, "model": self.model, "system_sha256": sha_text(SYSTEM),
                "tools": [t["function"]["name"] for t in TOOLS], "keep_images": KEEP_IMAGES,
                "max_steps": MAX_STEPS, "episode_wall_s": EPISODE_WALL_S, "thinking": False,
                "caps": {"vx": sb.MAX_VX, "vx_back": sb.MAX_VX_BACK, "vyaw": sb.MAX_VYAW, "plan_s": sb.MAX_PLAN_S,
                         "blind_m": sb.MAX_BLIND_M},
                "reflex": {"stop_m": sb.STOP_M, "slow_m": sb.SLOW_M, "source": "/carter1/scan",
                           "plus": "Nav2 velocity_smoother + collision_monitor"},
                "image": {"ae": [AE_PERCENTILE, AE_GAMMA], "format": "jpeg q85"}}

    def _chat(self, messages):
        body = {"model": self.model, "messages": messages, "tools": TOOLS, "tool_choice": "auto",
                "max_tokens": 600, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5,
                "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(self.endpoint + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        t0 = time.monotonic()
        self.thinking = True
        try:
            with self.opener.open(req, timeout=120) as r:
                out = json.load(r)
        finally:
            self.thinking = False
        lat = time.monotonic() - t0
        self.latency_ema = lat if self.latency_ema is None else 0.7 * self.latency_ema + 0.3 * lat
        msg = out["choices"][0]["message"]
        return msg, lat, out.get("usage", {})

    def _image_msg(self, jpeg: bytes, caption: str) -> dict:
        return {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}},
            {"type": "text", "text": caption}]}

    @staticmethod
    def _prune_images(messages):
        idx = [i for i, m in enumerate(messages) if isinstance(m.get("content"), list)]
        for i in idx[:-KEEP_IMAGES]:
            text = next((c["text"] for c in messages[i]["content"] if c["type"] == "text"), "")
            messages[i] = {"role": "user", "content": text + " [image omitted]"}

    def _state(self) -> dict:
        c = self.robot.clearance()
        return {"remaining_s": round(self.robot.ex.remaining(), 1),
                "clearance_front_m": None if c is None else round(c, 2),
                "suggested_horizon_s": round(max(2.0, 1.5 * (self.latency_ema or 4.0)), 1)}

    def _blocking(self, segs) -> dict:
        self.robot.ex.submit(segs)
        total = sum(s.duration for s in segs)
        t_end = self.robot.sim_now() + total
        w0 = time.monotonic()
        while self.robot.sim_now() < t_end and time.monotonic() - w0 < 180:
            time.sleep(0.05)
        self.robot.ex.clear()
        self.robot.wait_sim(0.5)
        return {"finished": True}

    def run(self, instruction: str) -> dict:
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Instruction: {instruction}"}]
        jpeg, ft = self.robot.frame_jpeg(self.robot.sim_now())
        messages.append(self._image_msg(jpeg, f"Camera frame (t={ft:.1f}). State: {json.dumps(self._state())}"))
        w0, errors = time.monotonic(), 0
        for step in range(1, MAX_STEPS + 1):
            if time.monotonic() - w0 > EPISODE_WALL_S:
                return {"status": "TIMEOUT", "turns": step - 1}
            self._prune_images(messages)
            try:
                msg, lat, usage = self._chat(messages)
            except Exception as e:  # noqa: BLE001 - provider errors end the episode, body never read
                self.log("llm_error", step=step, error=type(e).__name__)
                return {"status": "LLM_ERROR", "turns": step}
            calls = msg.get("tool_calls") or []
            self.log("turn", step=step, latency_s=round(lat, 2), usage=usage,
                     content=(msg.get("content") or "")[:300],
                     calls=[{"name": c["function"]["name"], "args": c["function"]["arguments"][:500]} for c in calls])
            if not calls:
                errors += 1
                messages.append({"role": "assistant", "content": msg.get("content") or ""})
                messages.append({"role": "user", "content": "Call exactly one tool."})
                if errors >= 3:
                    return {"status": "CONTRACT_ERROR", "turns": step}
                continue
            call = calls[0]
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": [call]})
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
            except ValueError:
                args = None
            result, frame_after = self._execute(name, args)
            result.update(self._state())
            self.log("tool", step=step, name=name, result=result)
            messages.append({"role": "tool", "tool_call_id": call.get("id", f"c{step}"), "content": json.dumps(result)})
            if name in ("done", "give_up") and result.get("ok"):
                self.robot.ex.clear()
                return {"status": "DONE" if name == "done" else "GAVE_UP", "turns": step}
            if frame_after is not None:
                jpeg, ft = self.robot.frame_jpeg(frame_after)
                messages.append(self._image_msg(jpeg, f"Camera frame (t={ft:.1f}) after {name}."))
        return {"status": "MAX_TURNS", "turns": MAX_STEPS}

    def _execute(self, name, args):
        r, now = self.robot, self.robot.sim_now
        if not isinstance(args, dict):
            return {"ok": False, "error": "BAD_ARGUMENTS"}, None
        try:
            if name == "observe":
                return {"ok": True}, now()
            if name == "submit_sequence":
                segs = sb.guard_segments(args.get("segments"))
                after = float(args.get("observe_after_s", 2.0))
                after = min(max(after if math.isfinite(after) else 2.0, 0.5), 10.0)
                mode = r.ex.submit(segs)
                r.wait_sim(after)
                return {"ok": True, "mode": mode, "blocked_ticks": r.ex.blocked_ticks}, now()
            if name == "turn":
                a = float(args["angle_deg"])
                if not math.isfinite(a) or not 5 <= abs(a) <= 360:
                    raise sb.SeqError("BAD_ANGLE")
                w = math.copysign(0.4, a)
                return {"ok": True, **self._blocking([sb.Segment(0.0, w, math.radians(abs(a)) / 0.4)])}, now()
            if name == "move":
                d = float(args["distance_m"])
                if not math.isfinite(d) or not 0.05 <= abs(d) <= 3.0:
                    raise sb.SeqError("BAD_DISTANCE")
                v = 0.4 if d > 0 else -0.2
                b0 = r.ex.blocked_ticks
                res = self._blocking([sb.Segment(v, 0.0, abs(d) / abs(v))])
                return {"ok": True, **res, "blocked": r.ex.blocked_ticks > b0}, now()
            if name == "stop":
                r.ex.clear()
                r.wait_sim(0.5)
                return {"ok": True}, now()
            if name in ("done", "give_up"):
                r.ex.clear()
                return {"ok": True}, None
            return {"ok": False, "error": "UNKNOWN_TOOL"}, None
        except sb.SeqError as e:
            return {"ok": False, "error": e.code}, None
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "BAD_ARGUMENTS"}, None


def sha_text(s: str) -> str:
    import hashlib
    return hashlib.sha256(s.encode()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--tasks", type=Path, default=Path(__file__).with_name("tasks_m1.json"))
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="env NAVAGENT_LLM_ENDPOINT")
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("runs"))
    args = ap.parse_args(argv)

    spec = json.loads(args.tasks.read_text())
    if any(t.get("answers") for t in spec["tasks"]):   # v2.3 answer-id tasks are scored by run_m1/scoring.py only
        raise SystemExit("run_seq_baseline scores by target class only; task files with \"answers\" are not supported")
    tasks = [t for t in spec["tasks"] if not args.only or t["id"] in args.only.split(",")]
    radius = spec["defaults"]["success_radius_m"]
    sim = SimIO(args.io_dir)
    dump = json.loads((args.io_dir / "objects.json").read_text())
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]]
    nav = RosNav("carter1")
    nav.wait_ready(120)
    robot = Robot(nav, args.io_dir)

    run_id = "b2_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:6]
    out = args.out / run_id
    out.mkdir(parents=True)
    probe = SeqAgent(robot, args.endpoint, args.model, lambda *a, **k: None)
    manifest = {"run_id": run_id, "git_head": git_head(), "condition": "B2", "tasks_file": str(args.tasks.relative_to(ROOT)),
                "tasks_sha256": sha(args.tasks), "tasks_version": spec["version"], "trials": args.trials,
                "success_radius_m": radius, "agent": probe.manifest(), "scene": dump.get("scene"),
                "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    print(f"run {run_id}: {len(tasks)} tasks x {args.trials} trials", flush=True)

    results = []
    for task in tasks:
        for trial in range(args.trials):
            with (out / f"{task['id']}_t{trial}.jsonl").open("w") as fh:
                def emit(event, **data):
                    fh.write(json.dumps({"at": round(time.time(), 3), "event": event, **data}, ensure_ascii=False) + "\n")
                    fh.flush()

                st = task["start"]
                nav.cancel()
                robot.ex.clear()
                time.sleep(1.0)
                done = sim.reset(st["x"], st["y"], st["yaw_deg"])
                for _ in range(3):  # keeps AMCL sane for the sampler / other conditions; B2 never reads the map pose
                    nav.set_initial_pose(st["x"], st["y"], math.radians(st["yaw_deg"]))
                    time.sleep(1.0)
                targets = [o for o in truth if o.label == task["target_class"]]
                emit("start", task=task, trial=trial, reset=done,
                     start_dist_m=round(min(o.dist(st["x"], st["y"]) for o in targets), 2))
                agent = SeqAgent(robot, args.endpoint, args.model, emit)
                sampler = Sampler(sim, nav, agent)
                sampler.start()
                sim0, blocked0 = robot.sim_now(), robot.ex.blocked_ticks
                outcome = agent.run(task["instruction"])
                robot.ex.clear()
                time.sleep(1.0)
                sampler.stop_flag.set()
                sampler.join()
                g = sim.gt()
                final_d = min(o.dist(g["x"], g["y"]) for o in targets)
                xs = [(s["x"], s["y"]) for s in sampler.samples if s["x"] is not None]
                min_d = min(min(o.dist(x, y) for o in targets) for x, y in xs) if xs else None
                mm = motion_metrics(sampler.samples)
                summary = {"task": task["id"], "trial": trial, "condition": "B2", "status": outcome["status"],
                           "turns": outcome["turns"], "success": outcome["status"] == "DONE" and final_d <= radius,
                           "final_dist_m": round(final_d, 3), "min_dist_m": round(min_d, 3) if min_d is not None else None,
                           "final_gt": {k: round(g[k], 3) for k in ("x", "y", "yaw")},
                           "sim_s_total": round(robot.sim_now() - sim0, 1), "reflex_blocked_ticks": robot.ex.blocked_ticks - blocked0,
                           "stopped_frac": round(sum(s["v"] < 0.05 and s["w"] < 0.05 for s in sampler.samples)
                                                 / max(1, len(sampler.samples)), 3), **mm}
                emit("samples", samples=sampler.samples)
                emit("summary", **summary)
            results.append(summary)
            print(json.dumps(summary, ensure_ascii=False), flush=True)

    n_ok = sum(r["success"] for r in results)
    (out / "summary.json").write_text(json.dumps({"run_id": run_id, "success": n_ok, "n": len(results),
                                                   "results": results}, ensure_ascii=False, indent=1))
    print(f"success {n_ok}/{len(results)}  -> {out}", flush=True)
    robot.ex.stop_flag.set()
    time.sleep(0.2)
    nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
