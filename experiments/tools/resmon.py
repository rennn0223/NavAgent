"""Resource monitor (B-1). A separate process; the agent never imports it.

Once per second, appends one JSON line to --out:
  t                 wall time (epoch s)
  gpu_util_pct      GPU utilisation (nvidia-smi)
  mem_total_mb / mem_used_mb / mem_available_mb    unified memory (/proc/meminfo; used = total - available)
  cpu_pct           whole-machine CPU use since the last sample (100 = all cores)
  procs             per category: pids, rss_mb, cpu_pct (100 = one core), gpu_mb (nvidia-smi compute apps)
  sim_rate          simulated seconds per wall second over the last period (/clock), when --clock is given
Categories: vllm, isaac_sim, perception, nav2, runner (run_m1/run_m3), resmon (this process: its own overhead).
GB10 reports no framebuffer memory, so GPU memory per process comes from the compute-apps query only.

    /usr/bin/python3 experiments/tools/resmon.py --out runs/<run>/resources.jsonl --clock
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

CATEGORIES = [
    ("resmon", re.compile(r"resmon\.py")),
    ("vllm", re.compile(r"vllm|VLLM::")),
    ("perception", re.compile(r"navagent_perception\.py")),
    ("isaac_sim", re.compile(r"navagent_sim\.py|isaac-sim|kit/kit")),
    ("nav2", re.compile(r"component_container|nav2_|amcl|map_server|lifecycle_manager")),
    ("runner", re.compile(r"run_m1\.py|run_m3\.py|run_tour\.py")),
]
TICK = os.sysconf("SC_CLK_TCK")
PAGE_MB = os.sysconf("SC_PAGE_SIZE") / 2 ** 20
NCPU = os.cpu_count() or 1


def meminfo() -> dict:
    out = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            out[k] = int(v.split()[0]) / 1024
    return {"mem_total_mb": round(out["MemTotal"]), "mem_available_mb": round(out["MemAvailable"]),
            "mem_used_mb": round(out["MemTotal"] - out["MemAvailable"])}


def cpu_total() -> tuple[int, int]:
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    return sum(v), v[3] + v[4]   # total, idle + iowait


def classify(pid: int) -> str | None:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return None
    if not cmd:
        try:
            with open(f"/proc/{pid}/comm") as f:
                cmd = f.read()
        except OSError:
            return None
    for name, rx in CATEGORIES:
        if rx.search(cmd):
            return name
    return None


def proc_stat(pid: int) -> tuple[int, float] | None:
    try:
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().rsplit(")", 1)[1].split()
    except OSError:
        return None
    return int(parts[11]) + int(parts[12]), int(parts[21]) * PAGE_MB   # utime + stime (ticks), rss (MB)


def nvidia() -> tuple[float | None, dict[int, float]]:
    util, apps = None, {}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        util = float(out[0]) if out and out[0].strip().replace(".", "").isdigit() else None
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        for line in out:
            p, m = [x.strip() for x in line.split(",")[:2]]
            if p.isdigit() and m.replace(".", "").isdigit():
                apps[int(p)] = float(m)
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        pass
    return util, apps


class SimClock:
    """Latest /clock value (ROS 2); only imported with --clock so the monitor also runs without ROS."""

    def __init__(self):
        import rclpy
        from rclpy.qos import qos_profile_sensor_data
        from rosgraph_msgs.msg import Clock
        rclpy.init(args=None)
        self.node = rclpy.create_node("resmon")
        self.sim = None
        self.node.create_subscription(Clock, "/clock", self._cb, qos_profile_sensor_data)
        threading.Thread(target=rclpy.spin, args=(self.node,), daemon=True).start()

    def _cb(self, msg):
        self.sim = msg.clock.sec + msg.clock.nanosec * 1e-9


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--period", type=float, default=1.0)
    ap.add_argument("--clock", action="store_true", help="also measure the simulation rate from /clock (needs ROS 2)")
    ap.add_argument("--duration", type=float, default=0.0, help="stop after this many seconds (0: until SIGTERM)")
    args = ap.parse_args()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *a: stop.set())
    signal.signal(signal.SIGINT, lambda *a: stop.set())
    clock = SimClock() if args.clock else None
    prev_tot, prev_idle = cpu_total()
    prev_ticks: dict[int, int] = {}
    prev_wall, prev_sim = time.time(), None
    t_end = time.time() + args.duration if args.duration > 0 else None
    with open(args.out, "a") as f:
        while not stop.wait(args.period):
            now = time.time()
            tot, idle = cpu_total()
            rec = {"t": round(now, 3), **meminfo(),
                   "cpu_pct": round(100.0 * (1 - (idle - prev_idle) / max(1, tot - prev_tot)), 1)}
            prev_tot, prev_idle = tot, idle
            util, gpu_apps = nvidia()
            rec["gpu_util_pct"] = util
            procs: dict[str, dict] = {}
            ticks: dict[int, int] = {}
            dt = now - prev_wall
            for d in os.listdir("/proc"):
                if not d.isdigit():
                    continue
                pid = int(d)
                cat = classify(pid)
                if cat is None:
                    continue
                st = proc_stat(pid)
                if st is None:
                    continue
                ticks[pid] = st[0]
                p = procs.setdefault(cat, {"pids": 0, "rss_mb": 0.0, "cpu_pct": 0.0, "gpu_mb": 0.0})
                p["pids"] += 1
                p["rss_mb"] += st[1]
                if pid in prev_ticks and dt > 0:
                    p["cpu_pct"] += 100.0 * (st[0] - prev_ticks[pid]) / TICK / dt
                p["gpu_mb"] += gpu_apps.get(pid, 0.0)
            prev_ticks = ticks
            rec["procs"] = {k: {kk: (round(vv, 1) if isinstance(vv, float) else vv) for kk, vv in v.items()}
                            for k, v in sorted(procs.items())}
            if clock is not None:
                sim = clock.sim
                rec["sim_time"] = sim
                rec["sim_rate"] = round((sim - prev_sim) / dt, 3) if (sim is not None and prev_sim is not None
                                                                       and dt > 0) else None
                prev_sim = sim
            prev_wall = now
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if t_end is not None and now >= t_end:
                break
    if clock is not None:
        os._exit(0)   # rclpy spin thread; nothing left to flush


if __name__ == "__main__":
    sys.exit(main())
