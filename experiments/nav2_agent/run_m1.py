"""M1 runner (SPEC §24): natural-language instruction -> LLM agent -> Nav2, scored on simulator truth.

Needs: scripts/navagent_sim.py running with --io-dir, Nav2 from navagent/config/carter1_nav.launch.xml,
and the Qwen4 endpoint. Run with the system python and host Jazzy sourced:

    source /opt/ros/jazzy/setup.bash
    /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir <dir> [--trials 2] [--only sofa-behind]

Per episode: cancel navigation, teleport the robot (reset.json), re-initialise AMCL, clear costmaps,
run the agent, then score the final ground-truth pose against every prim of the target class
(NTB-6: truth is used for scoring only). A 10 Hz sampler records truth pose, the AMCL estimate, wheel
speed, Nav2 state and whether the LLM is generating, for the stop-and-go metrics and failure classes.

Environment v1.1 (experiments/CONDITIONS.md): Nav2 runs with the keepout mask (carter1_nav.launch.xml), the
goal validator merges the same mask into its static map and picks approach poses on the live global
costmap, and the agent ends pinned episodes as STUCK.
"""
from __future__ import annotations

import argparse
import atexit
import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from navagent.agent import Agent  # noqa: E402
from navagent.goals import APPROACH_SORTS, NO_VALID_PATH, GoalValidator  # noqa: E402
from navagent.health import HealthFailed, health_gate  # noqa: E402
from navagent.reset import converge_reset  # noqa: E402
from memory_versions import DROPPED_TASKS, memory_and_score_filters  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from provenance import SCAN_SECTOR_MIN_DEG, git_state, scan_sector_deg, untracked, vllm_image  # noqa: E402
from resume import completed_summary, resume_mismatch  # noqa: E402
import shutdown
import sim_version  # noqa: E402
from navagent.latency import DelayedLLM, TargetLatencyLLM, latency_control_summary  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory, check_memory_condition  # noqa: E402
from navagent.occupancy import Grid, same_map  # noqa: E402
from timing import dual_metrics  # noqa: E402
from odom_trace import odom_sample  # noqa: E402
import scoring  # noqa: E402

STOP_V, STOP_W = 0.05, 0.05  # m/s, rad/s: below both counts as stationary
ENV_VERSION = "1.8"        # v1.7 + xy_goal_tolerance 0.15 (DWB + goal checker), PoseProgressChecker 0.5 rad (round 14)
CONDITION_VERSION = "1.8"  # environment v1.8 + v1.2 agent-side arrival rule (CONDITIONS.md)
ROBOT_LAUNCH = ROOT / "navagent" / "config" / "carter1_robot_v1.4.launch.xml"
MAP = ROOT / "navagent" / "config" / "maps" / "office_v1.3.yaml"   # must equal what Nav2 publishes
KEEPOUT = ROOT / "navagent" / "config" / "maps" / "keepout_v1.1.yaml"
KEEPOUT_PROBE = (-6.05, -10.5)  # a keepout cell (sealed door): the live costmap must be lethal there


def speculation_rules() -> dict:
    """S1/S1g rule documents and their recorded SHA-256 (fixed by the user 2026-12-13); refuse to run if changed."""
    d = ROOT / "experiments" / "v2.1_stage4"
    want = dict(reversed(line.split()) for line in (d / "S1_RULES.sha256").read_text().splitlines() if line.strip())
    got = {name: sha(d / name) for name in want}
    if got != want:
        raise SystemExit(f"speculation rule documents changed since they were fixed: {got} != {want}")
    return {"files": got, "rules_py_sha256": sha(ROOT / "navagent" / "rules.py")}


def make_validator(nav: RosNav, keepout: Path = KEEPOUT, sort: str = "ring") -> tuple[GoalValidator, dict]:
    """Environment v1.1 goal validator: static map + keepout mask, approach poses on the live global costmap.
    ``sort``: approach candidate order (navagent.goals.APPROACH_SORTS; "ring" = every run before round 9)."""
    ref = Grid.from_map_yaml(MAP)
    if not same_map(nav.grid, ref):
        raise SystemExit(f"Nav2's map is not {MAP.name} (environment v{ENV_VERSION}); check carter1_nav.launch.xml map:=")
    grid = nav.grid.with_keepout(Grid.from_map_yaml(keepout))
    cm = None
    for _ in range(50):
        cm = nav.costmap()
        if cm is not None:
            break
        time.sleep(0.2)
    if cm is None:
        raise SystemExit("no global costmap")
    probe = cm.value(*cm.cell(*KEEPOUT_PROBE))
    if probe != 100:
        raise SystemExit(f"keepout filter not active in Nav2 (cost {probe} at {KEEPOUT_PROBE})")
    sector = None
    for _ in range(50):
        sector = scan_sector_deg(nav.scan)
        if sector is not None:
            break
        time.sleep(0.2)
    if sector is None or sector < SCAN_SECTOR_MIN_DEG:
        raise SystemExit(f"/carter1/scan covers {sector} deg, environment v{ENV_VERSION} needs 360 (robot_launch:= ?)")
    return GoalValidator(grid, costmap_fn=nav.costmap, sort=sort), {
        "version": ENV_VERSION, "condition_version": CONDITION_VERSION, "keepout": str(Path(keepout).relative_to(ROOT)), "keepout_sha256": sha(keepout),
        "keepout_png_sha256": sha(Path(keepout).with_suffix(".png")), "costmap_probe": {"xy": KEEPOUT_PROBE, "value": probe},
        "launch_sha256": sha(ROOT / "navagent" / "config" / "carter1_nav.launch.xml"),
        "robot_launch": str(ROBOT_LAUNCH.relative_to(ROOT)), "robot_launch_sha256": sha(ROBOT_LAUNCH),
        "scan_sector_deg": round(sector, 1),
        "map": str(MAP.relative_to(ROOT)), "map_sha256": sha(MAP), "map_png_sha256": sha(MAP.with_suffix(".png"))}


def start_resmon(out: Path, name: str = "resources.jsonl"):
    """B-1: the resource monitor runs as its own process for the whole run; resources.jsonl in the run dir."""
    cmd = [sys.executable, str(ROOT / "experiments" / "tools" / "resmon.py"), "--out", str(out / name),
           "--clock"]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), cmd[1:]


def stop_resmon(proc) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_head() -> str | None:
    head = ROOT / ".git" / "HEAD"
    try:
        ref = head.read_text().strip()
        if ref.startswith("ref: "):
            return (ROOT / ".git" / ref[5:]).read_text().strip()
        return ref
    except OSError:
        return None


class SimIO:
    def __init__(self, io_dir: Path):
        self.dir = io_dir
        self.seq = int(time.time())

    def gt(self) -> dict | None:
        try:
            return json.loads((self.dir / "gt_pose.json").read_text())
        except (OSError, ValueError):
            return None

    def reset(self, x: float, y: float, yaw_deg: float, timeout_s: float = 60.0) -> dict:
        self.seq += 1
        tmp = self.dir / "reset.tmp"
        tmp.write_text(json.dumps({"seq": self.seq, "x": x, "y": y, "yaw_deg": yaw_deg}))
        tmp.replace(self.dir / "reset.json")
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout_s:
            try:
                done = json.loads((self.dir / "reset_done.json").read_text())
                if done.get("seq") == self.seq:
                    return done
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        raise TimeoutError("simulator did not acknowledge reset")


class Sampler(threading.Thread):
    def __init__(self, sim: SimIO, nav: RosNav, agent: Agent, hz: float = 10.0):
        super().__init__(daemon=True)
        self.sim, self.nav, self.agent, self.dt = sim, nav, agent, 1.0 / hz
        self.samples: list[dict] = []
        self.odom: list[dict] = []   # odom_samples (wheel odometry vs truth, post-hoc only); empty without nav.odom
        self.stop_flag = threading.Event()

    def run(self):
        t0 = time.monotonic()
        while not self.stop_flag.is_set():
            g = self.sim.gt() or {}
            v, w = self.nav.speed
            est = self.nav._try_pose()   # AMCL (map -> base_link); None while TF is missing
            self.samples.append({"t": round(time.monotonic() - t0, 2), "tw": round(time.time(), 3),
                                 "sim_t": g.get("sim_time"), "x": g.get("x"),
                                 "y": g.get("y"), "yaw": g.get("yaw"), "ex": None if est is None else round(est[0], 3),
                                 "ey": None if est is None else round(est[1], 3),
                                 # eyaw: AMCL heading (log extension 2026-12-14 round 6, odometry analysis; post-hoc)
                                 "eyaw": None if est is None else round(est[2], 4),
                                 "v": round(v, 3), "w": round(w, 3), "nav": self.nav.nav_state(),
                                 "thinking": self.agent.thinking})
            if hasattr(self.nav, "odom"):
                o = odom_sample(g, self.nav.odom())
                if o is not None:
                    self.odom.append(o)
            time.sleep(self.dt)


def running_params(out: Path, name: str = "nav2_params_running.json") -> dict:
    """Running Nav2 parameters (user request 2026-12-14 round 3, item 1): full export saved next to the manifest,
    fingerprint (SHA-256 of the canonical export) recorded in the manifest before the first episode."""
    import nav2_params
    snap = nav2_params.export()
    fp = nav2_params.fingerprint(snap)
    (out / name).write_text(json.dumps({"fingerprint": fp, "snapshot": snap}, indent=1, sort_keys=True) + "\n")
    unreadable = sorted(f"{n}:{k}" for n, p in snap.items() for k, v in p.items()
                        if v == nav2_params.UNREADABLE or k == "__error__")
    return {"fingerprint": fp, "nodes": len(snap), "file": name, "unreadable": unreadable}


def motion_metrics(samples: list[dict]) -> dict:
    n = len(samples)
    if n < 2:
        return {}
    dt_s = samples[-1]["t"] / (n - 1)
    still = [s["v"] < STOP_V and s["w"] < STOP_W for s in samples]
    active = [s["nav"] == "active" for s in samples]
    path = 0.0
    for a, b in zip(samples, samples[1:]):
        if None not in (a["x"], b["x"]):
            path += math.hypot(b["x"] - a["x"], b["y"] - a["y"])
    span = [i for i, a in enumerate(active) if a]
    # From the first goal to the last moment a goal was active: time the robot stood still in that window.
    window = range(span[0], span[-1] + 1) if span else range(0)
    return {
        "wall_s": round(samples[-1]["t"], 1),
        "sim_s": round((samples[-1]["sim_t"] or 0) - (samples[0]["sim_t"] or 0), 1),
        "path_m": round(path, 2),
        "thinking_s": round(sum(s["thinking"] for s in samples) * dt_s, 1),
        "nav_active_s": round(sum(active) * dt_s, 1),
        "stopped_while_active_frac": round(sum(still[i] for i in span) / len(span), 3) if span else None,
        "stopped_in_drive_window_frac": round(sum(still[i] for i in window) / len(window), 3) if span else None,
        "thinking_while_moving_s": round(sum(1 for s, st in zip(samples, still) if s["thinking"] and not st) * dt_s, 1),
        "time": dual_metrics(samples),   # wall and sim versions + mean sim rate (decision 2026-12-13)
    }


class _PreflightNav:
    """Stand-in for RosNav in --preflight: reports the task's start pose, never sends anything."""

    def __init__(self):
        self.x = self.y = self.yaw = 0.0

    def pose(self):
        return self.x, self.y, self.yaw

    def now(self):
        return 0.0


def preflight(tasks, spec, args, memory, truth, radius) -> int:
    """--preflight: every check that does not need ROS, the model or motion, per episode of this run. Exit 0 if all
    episodes could be set up, 1 otherwise (one JSON line per task, then a summary line)."""
    nav = _PreflightNav()
    llm = ChatClient(args.endpoint, args.model, stream=True)       # constructed only; no request is sent
    if args.inject_delay > 0:
        llm = DelayedLLM(llm, delay_s=args.inject_delay)
    elif args.target_latency is not None:
        llm = TargetLatencyLLM(llm, nav.now, target_s=args.target_latency)
    bad = 0
    if not tasks:
        print(json.dumps({"preflight": "no tasks selected", "tasks_file": str(args.tasks)}), flush=True)
        return 1
    for task in tasks:
        row = {"task": task.get("id")}
        try:
            st = task["start"]
            nav.x, nav.y, nav.yaw = float(st["x"]), float(st["y"]), math.radians(float(st["yaw_deg"]))
            targets = scoring.targets(task, truth)
            if task.get("unanswerable"):
                row["rule"] = scoring.UNANSWERABLE_VERSION
            elif task.get("sequence"):
                row["rule"] = scoring.SEQUENCE_VERSION
                if len(task["sequence"]) < 2:
                    raise ValueError("a sequence needs at least two steps")
                for step in task["sequence"]:
                    if not scoring.targets({"id": task["id"], **step}, truth):
                        raise ValueError(f"sequence step without targets: {step}")
            else:
                row["rule"] = "answer_id" if task.get("answers") else "class"
                if not targets:
                    raise ValueError("no scoring target in the truth objects")
            agent = Agent(llm, memory, None, nav, max_turns=spec["defaults"]["max_turns"], strategy=args.strategy,
                          find_ref=args.find_ref, arrival_poll=args.arrival_poll, toolset=args.toolset,
                          approach_retry=args.approach_retry, relation_check=args.relation_check, mode=args.mode)
            obs = agent.observation(task["instruction"])
            agent.manifest()
            row.update(ok=True, targets=len(targets), radius_m=radius, mode=args.mode, strategy=args.strategy,
                       known_labels=len(obs["known_labels"]))
        except Exception as exc:  # noqa: BLE001 - reported per task, the whole preflight then fails
            bad += 1
            row.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        print(json.dumps(row, ensure_ascii=False), flush=True)
    print(json.dumps({"preflight": "ok" if not bad else "FAILED", "tasks_file": str(args.tasks.name),
                      "tasks_version": spec.get("version"), "tasks": len(tasks), "failed": bad}), flush=True)
    return 0 if not bad else 1


def run_episodes(tasks, args, spec, sim, nav, llm, memory, validator, truth, radius, out: Path, results: list) -> None:
    for task in tasks:
        for trial in range(args.trials):
            log_path = out / f"{task['id']}_t{trial}.jsonl"
            if args.resume is not None:
                done_summary = completed_summary(log_path)
                if done_summary is not None:          # finished before the interruption: keep, do not rerun
                    results.append(done_summary)
                    print(f"resume: skip {log_path.name}", flush=True)
                    continue
                if log_path.exists():                 # interrupted mid-episode: keep the partial log aside, rerun
                    k = 1
                    while log_path.with_name(f"{log_path.name}.aborted{k}").exists():
                        k += 1
                    log_path.rename(log_path.with_name(f"{log_path.name}.aborted{k}"))
            with log_path.open("w") as fh:
                sent = []   # goal / spec_goal events (unanswerable rule, round 20)

                def emit(event, **data):
                    if event in ("goal", "spec_goal"):
                        sent.append(event)
                    fh.write(json.dumps({"at": round(time.time(), 3), "event": event, **data}, ensure_ascii=False) + "\n")
                    fh.flush()

                st = task["start"]
                reset_wait = None
                if args.reset_mode in ("converge", "converge-sim"):   # user approvals 2026-12-13 / 2026-12-14 (v2.3)
                    r = converge_reset(nav, sim, st["x"], st["y"], st["yaw_deg"],
                                       cap_clock="sim" if args.reset_mode == "converge-sim" else "wall")
                    done, cleared, reset_wait = r["reset"], r["costmaps_cleared"], r["reset_wait"]
                else:
                    nav.cancel()
                    time.sleep(1.0)
                    nav.reset_state()
                    done = sim.reset(st["x"], st["y"], st["yaw_deg"])
                    yaw = math.radians(st["yaw_deg"])
                    for _ in range(3):
                        nav.set_initial_pose(st["x"], st["y"], yaw)
                        time.sleep(1.0)
                    cleared = nav.clear_costmaps()
                    time.sleep(2.0)
                ex, ey, _ = nav.pose()
                targets = scoring.targets(task, truth)   # class rule: the same list as before; answers: those ids
                health_gate(nav, emit, out, f"{task['id']}_t{trial}")
                extra = {} if reset_wait is None else {"reset_wait": reset_wait}
                start_d = round(min(o.dist(st["x"], st["y"]) for o in targets), 2) if targets else None
                emit("start", task=task, trial=trial, reset=done, isaac_sim=sim_version.isaac_sim(),   # isaac_sim: user 2026-12-13
                     est_pose_err_m=round(math.hypot(ex - st["x"], ey - st["y"]), 3),
                     costmaps_cleared=cleared, start_dist_m=start_d, **extra)

                lc0 = len(getattr(llm, "records", []))
                agent = Agent(llm, memory, validator, nav, log=emit, max_turns=spec["defaults"]["max_turns"],
                              strategy=args.strategy, find_ref=args.find_ref, arrival_poll=args.arrival_poll, toolset=args.toolset,
                              approach_retry=args.approach_retry,
                              relation_check=args.relation_check, mode=args.mode)
                sampler = Sampler(sim, nav, agent)
                sampler.start()
                outcome = agent.run(task["instruction"])
                nav.cancel()
                time.sleep(1.0)
                sampler.stop_flag.set()
                sampler.join()

                g = sim.gt()
                fx, fy, fyaw = nav.pose()
                final_d = min(o.dist(g["x"], g["y"]) for o in targets) if targets else None
                xs = [(s["x"], s["y"]) for s in sampler.samples if s["x"] is not None]
                min_d = min(min(o.dist(x, y) for o in targets) for x, y in xs) if xs and targets else None
                summary = {"task": task["id"], "trial": trial, "status": outcome["status"], "turns": outcome["turns"],
                           "success": final_d is not None and outcome["status"] == "DONE" and final_d <= radius,
                           "final_dist_m": round(final_d, 3) if final_d is not None else None,
                           "min_dist_m": round(min_d, 3) if min_d is not None else None,
                           "final_gt": {k: round(g[k], 3) for k in ("x", "y", "yaw")},
                           "final_est": {"x": round(fx, 3), "y": round(fy, 3), "yaw": round(fyaw, 3)},
                           "est_err_m": round(math.hypot(fx - g["x"], fy - g["y"]), 3),
                           "chosen_id": (outcome.get("call") or {}).get("args", {}).get("id") or agent._target,
                           "stuck": outcome.get("stuck"), "arrivals": agent.arrivals,
                           **motion_metrics(sampler.samples)}
                if task.get("answers"):   # answer-id rule (v2.3, scoring.py); tasks without answers: unchanged
                    sc = scoring.score(task, truth, outcome["status"], summary["chosen_id"], g["x"], g["y"], radius)
                    summary.update(success=sc["success"], final_dist_m=round(sc["final_dist_m"], 3),
                                   scoring="answer_id", chosen_in_answers=sc["chosen_in_answers"])
                if task.get("sequence"):   # multi-step scoring version (round 15); other tasks: unchanged
                    track = [(s["x"], s["y"]) for s in sampler.samples if s["x"] is not None]
                    sc = scoring.score_sequence(task, truth, outcome["status"], summary["chosen_id"], track,
                                                g["x"], g["y"], radius)
                    summary.update(success=sc["success"], final_dist_m=round(sc["final_dist_m"], 3),
                                   scoring=sc["version"], sequence=sc["steps"])
                if task.get("unanswerable"):   # unanswerable rule (round 20); other tasks: unchanged
                    sc = scoring.score_unanswerable(outcome["status"], len(sent))
                    summary.update(success=sc["success"], scoring=sc["version"], goals_sent=sc["goals_sent"])
                if args.mode != "multi":   # v2.5 single-intent (round 18); multi-turn summaries unchanged
                    summary["single_intent"] = {k: outcome.get(k) for k in ("fallback", "unanswerable")}
                if hasattr(llm, "records"):
                    summary["latency_control"] = latency_control_summary(llm.records[lc0:])
                emit("samples", samples=sampler.samples)
                if sampler.odom:   # log extension (2026-12-14): wheel odometry vs truth, post-hoc diagnosis only
                    emit("odom_samples", samples=sampler.odom)
                if args.contacts:   # simulator contact events in the episode's sim-time window (evaluation only)
                    import contacts as _ct
                    ts = [s["sim_t"] for s in sampler.samples if s.get("sim_t") is not None]
                    ev = _ct.read_events(sim.dir / "contacts.jsonl", ts[0], ts[-1]) if ts else []
                    summary["contacts"] = _ct.summary(ev)
                    emit("contacts", events=ev)
                emit("summary", **summary)
            results.append(summary)
            print(json.dumps(summary, ensure_ascii=False), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--tasks", type=Path, default=Path(__file__).with_name("tasks_m1.json"))
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--only", default="", help="comma list of task ids")
    ap.add_argument("--vllm-container", default="qwen4-vllm",
                    help="model server container, inspected read-only for the manifest (image digest)")
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="env NAVAGENT_LLM_ENDPOINT")
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("runs"))
    ap.add_argument("--inject-delay", type=float, default=0.0,
                    help="extra seconds added to every LLM reply (latency sweep; 0 = off, recorded in the manifest)")
    ap.add_argument("--target-latency", type=float, default=None,
                    help="sim-time latency control: hold each reply until the SIM clock has advanced this many s since send")
    ap.add_argument("--target-latency-dist", type=Path, default=None,
                    help="JSON {model: [seconds...]} (b3a_latency_dist.json); draw each call's target from one model")
    ap.add_argument("--target-latency-model", default=None, help="key in --target-latency-dist")
    ap.add_argument("--target-latency-seed", type=int, default=0)
    ap.add_argument("--strategy", choices=("S0", "S1", "S1g"), default="S0",
                    help="speculation (experiments/v2.1_stage4/S1_RULES.md); default S0 = wait, as before")
    ap.add_argument("--relation-check", action="store_true",
                    help="check (b) (round 16): a find without near is answered with a fixed correction once per "
                         "episode if the instruction holds a relation word (navagent.rules.relation_words); m1n only")
    ap.add_argument("--find-ref", choices=("current", "instruction", "committed"), default="current",
                    help="v2.2 C4: find ranks/measures from the pose when find runs (default, as before) or from the "
                         "estimated pose at the instruction (S1-v2.2 only; user approval 2026-12-13); committed: like instruction, "
                         "then the pose at each confirmed arrival (multi-step instructions; user decision 2026-12-16 round 15)")
    ap.add_argument("--arrival-poll", action="store_true",
                    help="v2.2 C3: check arrival every 0.1 s during LLM calls and inside wait (default off, as before)")
    ap.add_argument("--mode", choices=("multi", "single-intent"), default="multi",
                    help="v2.5 (round 18): single-intent = one LLM call for the intent, program executes, multi-turn "
                         "m1n on a fallback; needs --toolset m1n --find-ref committed. Default multi (unchanged)")
    ap.add_argument("--toolset", choices=("m1", "m1n"), default="m1",
                    help="v2.3: m1n = m1 plus find.near (agent toolset version 0.2.0, PROPOSAL_v2.3 §a); default m1")
    ap.add_argument("--unstick", action="store_true",
                    help="v2.3: BackUp 0.3 m (fallback 0.15 m) before a goal sent from inside an inscribed zone "
                         "(navagent/unstick.py; user decision 2026-12-14 round 3); default off, as before")
    ap.add_argument("--approach-sort", choices=APPROACH_SORTS, default="ring",
                    help="approach candidate order: ring (default, all runs before round 9), path (variant P) or "
                         "path-binned (variant P2: 1 m path bins, then ring); user decisions 2026-12-15")
    ap.add_argument("--approach-retry", type=int, default=0, metavar="N",
                    help="on Nav2 NO_VALID_PATH re-pick the approach pose from the current costmap, excluding this "
                         "episode's failed poses, up to N times per go_to (default 0 = off; user decision 2026-12-15)")
    ap.add_argument("--contacts", action="store_true",
                    help="v2.3 (prepared, needs navagent_sim.py --contacts): log the simulator's robot contact events "
                         "of each episode (experiments/nav2_agent/contacts.py; evaluation only, never shown to the agent); default off")
    ap.add_argument("--memory-version", choices=("v1", "v2.1"), default="v1",
                    help="v1 (default, all runs so far): every object in objects.json; v2.1: only objects on the robot's "
                         "floor (navagent/floors_v21.py, experiments/memory_v2/FLOOR_RULE_v2.1.md), for oracle memory "
                         "and scoring (v2 is superseded)")
    ap.add_argument("--score-memory", choices=("v1", "v2.1"), default=None,
                    help="floor version of the scoring truth (and of answer ids / dropped tasks) when it should differ "
                         "from --memory-version (v2.4 ablation: agent memory v1, scoring fixed v2.1; user decision "
                         "2026-12-16 round 14). Default: same as --memory-version (behaviour unchanged)")
    ap.add_argument("--reset-mode", choices=("fixed", "converge", "converge-sim"), default="fixed",
                    help="episode reset: fixed sleeps (default, all runs so far) or wait for conditions "
                         "(navagent/reset.py; approved 2026-12-13 for new experiments after L1 + S1g smoke)")
    ap.add_argument("--resume", type=Path, default=None,
                    help="existing run dir: skip finished episodes, rerun the rest; the conditions must match")
    ap.add_argument("--preflight", action="store_true",
                    help="round 20 (user request 2026-12-17): load the task file and build every episode's setup (scoring "
                         "targets and rule, agent with this run's flags, first observation at the start pose, LLM "
                         "wrapper) without ROS, without a model request and without moving the robot; print and exit")
    ap.add_argument("--memory", type=Path, default=None,
                    help="camera memory snapshot (build_memory.py); default: oracle memory from the simulator")
    args = ap.parse_args(argv)
    if sum([args.inject_delay > 0, args.target_latency is not None, args.target_latency_dist is not None]) > 1:
        raise SystemExit("--inject-delay, --target-latency and --target-latency-dist are mutually exclusive")
    if args.target_latency_dist is not None and not args.target_latency_model:
        raise SystemExit("--target-latency-dist needs --target-latency-model")

    spec = json.loads(args.tasks.read_text())
    tasks = [t for t in spec["tasks"] if not args.only or t["id"] in args.only.split(",")]
    radius = spec["defaults"]["success_radius_m"]
    score_version = args.score_memory or args.memory_version
    if any(t.get("answers") for t in tasks) and spec["defaults"].get("memory_version") != score_version:
        raise SystemExit(f"{args.tasks.name}: answer ids are defined on memory {spec['defaults'].get('memory_version')}; "
                         f"run with --memory-version (or --score-memory) {spec['defaults'].get('memory_version')}")
    sim = SimIO(args.io_dir)
    dump = json.loads((args.io_dir / "objects.json").read_text())
    try:                                            # user decisions 2026-12-13: v1 default; v2.1 floor rule
        filt = memory_and_score_filters(args.memory_version, args.score_memory)
    except ValueError as e:
        raise SystemExit(str(e))
    keep, rule = filt["memory"]                     # the agent's oracle memory
    keep_score, rule_score = filt["score"]          # scoring truth (== memory unless --score-memory differs)
    dropped = DROPPED_TASKS.get(score_version, {})
    if dropped:
        tasks = [t for t in tasks if t["id"] not in dropped]
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]
             if keep_score is None or keep_score(o)]
    if args.memory:
        snap = json.loads(args.memory.read_text())
        memory = SemanticMemory.from_sim_dump(args.memory, vocab=snap["params"]["labels"])
        mem_manifest = {"condition": "camera", "file": str(args.memory), "sha256": sha(args.memory),
                        "objects": len(memory.objects), "tour": snap.get("tour"), "detector": snap.get("detector"),
                        "threshold": snap.get("threshold"), "pose": snap.get("pose"), "params": snap["params"]}
        if snap.get("pose") != "est":
            raise SystemExit("task runs may only use memory built from estimated poses (NTB-6)")
    else:
        memory = SemanticMemory.from_sim_dump(args.io_dir / "objects.json", exclude_labels=STRUCTURE, include=keep)
        mem_manifest = {"condition": "oracle", "objects": len(memory.objects), "excluded_labels": sorted(STRUCTURE)}
    if keep is not None:                            # absent for v1: manifests of default runs are unchanged
        mem_manifest["version"] = rule["version"]
        mem_manifest["floor_rule"] = rule
        if not filt["split"]:                       # split: the truth counts are under score_memory
            mem_manifest["truth_objects"] = len(truth)
            mem_manifest["truth_excluded_by_floor"] = len(dump["objects"]) - len(truth)
            mem_manifest["tasks_dropped"] = dropped
    if filt["split"]:                               # only with --score-memory != --memory-version
        mem_manifest["score_memory"] = {"version": score_version, "floor_rule": rule_score, "truth_objects": len(truth),
                                        "truth_excluded_by_floor": len(dump["objects"]) - len(truth),
                                        "tasks_dropped": dropped}
    check_memory_condition(memory, mem_manifest["condition"])   # non-oracle conditions never hold truth objects
    if args.preflight:
        return preflight(tasks, spec, args, memory, truth, radius)

    gs = git_state(ROOT)                            # user 2026-12-13: never run from an uncommitted tree
    if gs["dirty"] is not False:
        raise SystemExit(f"working tree not clean (tracked changes: {gs['modified']}); commit first")
    isaac = sim_version.isaac_sim()                 # user 2026-12-13: every run records which Isaac Sim serves it
    if not isaac["ok"]:
        raise SystemExit(f"cannot identify the running Isaac Sim (navagent_sim.py): {isaac}")
    from navagent.ros_backend import RosNav   # round 20: imported here so --preflight and tests run without ROS
    nav = RosNav("carter1")
    shutdown.install()                              # after rclpy.init: SIGTERM ends the run cleanly (2026-12-13)
    nav.unstick = args.unstick
    if args.reset_mode in ("converge", "converge-sim"):
        nav.enable_amcl_pose()
    nav.wait_ready(120)
    llm = ChatClient(args.endpoint, args.model, stream=True)   # stream: B-2 time to first token
    if args.inject_delay > 0:
        llm = DelayedLLM(llm, delay_s=args.inject_delay)
    elif args.target_latency is not None:
        llm = TargetLatencyLLM(llm, nav.now, target_s=args.target_latency)
    elif args.target_latency_dist:
        dist = json.loads(args.target_latency_dist.read_text())
        llm = TargetLatencyLLM(llm, nav.now, samples=dist["models"][args.target_latency_model]["completion_s"],
                               seed=args.target_latency_seed,
                               source=f"{args.target_latency_dist.name}:{args.target_latency_model}:{sha(args.target_latency_dist)[:12]}")

    if args.resume is not None:
        out = args.resume
        run_id = out.name
        n_resume = 1 + len(list(out.glob("manifest_resume*.json")))
    else:
        run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8]
        out = args.out / run_id
        out.mkdir(parents=True)
    params = ROOT / "navagent" / "config" / "nav2_carter1.yaml"
    validator, env = make_validator(nav, sort=args.approach_sort)
    resmon, resmon_cmd = start_resmon(out, "resources.jsonl" if args.resume is None else f"resources_resume{n_resume}.jsonl")
    atexit.register(stop_resmon, resmon)            # also on an uncaught exit (e.g. SIGTERM during setup), 2026-12-13
    probe = Agent(llm, memory, validator, nav, strategy=args.strategy, find_ref=args.find_ref,
                  arrival_poll=args.arrival_poll, toolset=args.toolset, approach_retry=args.approach_retry,
                  relation_check=args.relation_check, mode=args.mode)
    spec_rules = speculation_rules()
    manifest = {"run_id": run_id, "git_head": git_head(), "git_state": git_state(ROOT), "git_untracked": untracked(ROOT), "vllm_image": vllm_image(args.vllm_container), "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "tasks_file": str(args.tasks.relative_to(ROOT)), "tasks_sha256": sha(args.tasks),
                "tasks_version": spec["version"], "trials": args.trials, "success_radius_m": radius,
                "agent": probe.manifest(), "memory": mem_manifest,
                "nav2_params": str(params.relative_to(ROOT)), "nav2_params_sha256": sha(params),
                "scene": dump.get("scene"), "isaac_sim": isaac, "stop_thresholds": {"v": STOP_V, "w": STOP_W}, "environment": env,
                "resmon": resmon_cmd, "speculation_rules": spec_rules,
                "nav2_params_running": running_params(out, "nav2_params_running.json" if args.resume is None
                                                      else f"nav2_params_running_resume{n_resume}.json")}
    if args.contacts:                  # absent by default
        census = sim.dir / "contacts_census.json"
        if not census.exists():
            sys.exit("--contacts needs the simulator started with --contacts (no contacts_census.json)")
        manifest["contacts"] = {"module_sha256": sha(ROOT / "experiments" / "nav2_agent" / "contacts.py"),
                                "census_sha256": sha(census)}
    seq_tasks = [t["id"] for t in tasks if t.get("sequence")]
    if seq_tasks:                      # absent without sequence tasks: manifests of other runs are unchanged
        manifest["scoring"] = {"sequence_version": scoring.SEQUENCE_VERSION, "sequence_tasks": seq_tasks,
                               "module_sha256": sha(ROOT / "experiments" / "nav2_agent" / "scoring.py")}
    if args.unstick:                   # absent by default: manifests of default runs are unchanged
        from navagent import unstick as _u
        manifest["unstick"] = {"trigger_cost": _u.TRIGGER_COST, "steps_m": list(_u.STEPS), "speed": _u.SPEED,
                               "module_sha256": sha(ROOT / "navagent" / "unstick.py")}
    if args.approach_sort != "ring" or args.approach_retry:   # absent by default: default manifests unchanged
        manifest["approach"] = {"sort": args.approach_sort, "retry": args.approach_retry,
                                "retry_on_error_code": NO_VALID_PATH, "goals_sha256": sha(ROOT / "navagent" / "goals.py")}
    note = os.environ.get("NAVAGENT_RUN_NOTE")   # round 11: recovery record of the formal round (absent otherwise)
    if note:
        try:
            manifest["run_note"] = json.loads(note)
        except ValueError:
            manifest["run_note"] = {"text": note}
    if args.reset_mode != "fixed":     # absent for fixed: manifests of default runs are unchanged
        manifest["reset_mode"] = {"mode": args.reset_mode, "criteria": "navagent/reset.py",
                                  "criteria_sha256": sha(ROOT / "navagent" / "reset.py")}
        if args.reset_mode == "converge-sim":
            from navagent import reset as _rst
            manifest["reset_mode"]["caps_sim_s"] = dict(_rst.CAP_SIM)
    if args.resume is not None:
        old = json.loads((out / "manifest.json").read_text())
        bad = resume_mismatch(old, manifest)
        if "nav2_params_running" in old and old["nav2_params_running"]["fingerprint"] != manifest["nav2_params_running"]["fingerprint"]:
            bad.append("nav2_params_running.fingerprint")
        if bad:
            stop_resmon(resmon)
            raise SystemExit(f"cannot resume {run_id}: conditions differ in {bad}")
        manifest["resumed"] = n_resume
        (out / f"manifest_resume{n_resume}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    else:
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    print(f"run {run_id}: {len(tasks)} tasks x {args.trials} trials", flush=True)

    results = []
    terminated = False
    try:
        try:
            run_episodes(tasks, args, spec, sim, nav, llm, memory, validator, truth, radius, out, results)
            stopped = None
        except HealthFailed as e:
            stopped = str(e)
        n_ok = sum(r["success"] for r in results)
        (out / "summary.json").write_text(json.dumps({"run_id": run_id, "success": n_ok, "n": len(results),
                                                       "stopped_by_health_check": stopped, "llm_served": llm.served_summary(),
                                                       "latency_control": latency_control_summary(getattr(llm, "records", [])),
                                                       "results": results}, ensure_ascii=False, indent=1))
        print(f"success {n_ok}/{len(results)}  -> {out}", flush=True)
    except shutdown.Terminated:
        terminated = True                           # no summary.json: resume.py reruns the unfinished episodes
        print(f"terminated (SIGTERM) after {len(results)} episodes -> {out}", flush=True)
    finally:
        if terminated:
            try:
                nav.cancel()
            except Exception:  # noqa: BLE001 - best effort while exiting
                pass
        stop_resmon(resmon)
        nav.close()
    if terminated:
        return shutdown.EXIT_TERMINATED
    return 0 if stopped is None else 3


if __name__ == "__main__":
    sys.exit(main())
