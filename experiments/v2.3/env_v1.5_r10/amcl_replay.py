"""Round 10 item E, step 2 (user decision 2026-12-15): offline AMCL replay of a recorded drive with a SECOND AMCL.
Report only; the running AMCL and its parameters are not touched.

Isolation (all three, any one of them is sufficient on its own):
  1. every replay process runs with ROS_DOMAIN_ID=REPLAY_DOMAIN (the live system uses the default domain 0), so DDS
     discovery never connects it to the running graph;
  2. inside that domain everything lives in the /amcl_replay namespace and the bag is played with every topic
     remapped (/carter1/scan -> /amcl_replay/scan_in, /carter1/tf -> /amcl_replay/tf, ...); AMCL's /tf, /tf_static are
     remapped to /amcl_replay/tf, /amcl_replay/tf_static;
  3. AMCL runs with tf_broadcast: false.
Before and after each replay set the script checks, on domain 0, that /carter1/tf has exactly the publishers it had
before (Isaac's TF publisher and /carter1/amcl) - i.e. no second map->odom publisher; it aborts otherwise.

Processes per replay (domain REPLAY_DOMAIN): nav2_map_server (office_v1.3) -> /amcl_replay/map; nav2_amcl with the
running AMCL parameters (exported, carter1/amcl) plus the configuration's overrides; a gate node that forwards scans
(all, or only while the recorded odometry, odom->base_link from the recorded TF, is at rest), publishes the initial pose (truth at the bag start, stamped
with the first odometry message) and logs odometry and /amcl_replay/amcl_pose; `ros2 bag play`.

Errors (est - truth) along / across the true heading and heading error, binned by true path length (1 m), as in
env_v1.4/odom_vs_amcl.py. The estimate between AMCL updates = last map->odom (from amcl_pose and the odometry at its
stamp) applied to the current odometry, as the TF tree would give it.

    /usr/bin/python3 amcl_replay.py --rec DIR [DIR ...] --params NAV2_PARAMS.json --out OUT.json [--reps 2]
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import os
import shutil
import signal
import statistics as st
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPLAY_DOMAIN = "77"
NS = "/amcl_replay"
MAP_YAML = ROOT / "navagent/config/maps/office_v1.3.yaml"
STILL_V, STILL_W = 0.01, 0.01   # m/s, rad/s: "at rest" for the stationary-scans-only configuration
BIN_M = 1.0
CONFIGS = {                     # one change at a time from the running values, then one combination
    "baseline": {},
    "lmd5": {"laser_likelihood_max_dist": 5.0},
    "lmd10": {"laser_likelihood_max_dist": 10.0},
    "sigma0.1": {"sigma_hit": 0.1},
    "alpha0.05": {"alpha1": 0.05, "alpha2": 0.05, "alpha3": 0.05, "alpha4": 0.05},
    "still_only": {"__still_only": True},
    "combo": {"laser_likelihood_max_dist": 5.0, "alpha1": 0.05, "alpha2": 0.05, "alpha3": 0.05, "alpha4": 0.05},
}

GATE = r'''
import json, math, sys, rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data, QoSProfile, DurabilityPolicy
from sensor_msgs.msg import LaserScan
from geometry_msgs.msg import PoseWithCovarianceStamped
NS, still_only, x0, y0, yaw0, log = sys.argv[1], sys.argv[2] == "1", *map(float, sys.argv[3:6]), sys.argv[6]
STILL_V, STILL_W = float(sys.argv[7]), float(sys.argv[8])
rclpy.init()
n = Node("gate", namespace=NS)
f = open(log, "w")
st = {"odom": None, "init": False, "n": 0}
pub_scan = n.create_publisher(LaserScan, NS + "/scan", qos_profile_sensor_data)
pub_init = n.create_publisher(PoseWithCovarianceStamped, NS + "/initialpose", 10)
def yaw(q): return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
class _O:   # odometry sample from odom->base_link in the recorded TF (the bag has no odometry topic)
    pass
def on_tf(msg):
    for tr in msg.transforms:
        if tr.header.frame_id != "odom" or tr.child_frame_id != "base_link":
            continue
        t = tr.header.stamp.sec + tr.header.stamp.nanosec * 1e-9
        x, y, th = tr.transform.translation.x, tr.transform.translation.y, yaw(tr.transform.rotation)
        prev = st["odom"]
        v = w = 0.0
        if prev is not None and t > prev.t:
            dt = t - prev.t
            v = math.hypot(x - prev.x, y - prev.y) / dt
            w = math.atan2(math.sin(th - prev.yaw), math.cos(th - prev.yaw)) / dt
        if prev is not None and t <= prev.t:
            continue
        o = _O(); o.t, o.x, o.y, o.yaw, o.v, o.w = t, x, y, th, v, w
        st["odom"] = o
        f.write(json.dumps({"k": "odom", "t": t, "x": x, "y": y, "yaw": th, "v": v, "w": w}) + "\n")
        st["n"] += 1
        if st["n"] in (1, 5, 10):   # three times while the robot is still at rest (discovery may drop the first)
            ip = PoseWithCovarianceStamped()
            ip.header.frame_id = "map"
            ip.header.stamp = tr.header.stamp
            ip.pose.pose.position.x, ip.pose.pose.position.y = x0, y0
            ip.pose.pose.orientation.z, ip.pose.pose.orientation.w = math.sin(yaw0 / 2), math.cos(yaw0 / 2)
            ip.pose.covariance[0] = ip.pose.covariance[7] = 0.0025
            ip.pose.covariance[35] = 0.0007
            pub_init.publish(ip)
            st["init"] = st["n"] >= 10
def on_scan(m):
    o = st["odom"]
    if not st["init"] or o is None:
        return
    if still_only and (abs(o.v) > STILL_V or abs(o.w) > STILL_W):
        return
    pub_scan.publish(m)
def on_pose(m):
    p = m.pose.pose
    f.write(json.dumps({"k": "amcl", "t": m.header.stamp.sec + m.header.stamp.nanosec * 1e-9, "x": p.position.x,
                        "y": p.position.y, "yaw": yaw(p.orientation)}) + "\n")
    f.flush()
from tf2_msgs.msg import TFMessage
n.create_subscription(TFMessage, NS + "/tf", on_tf, 200)
n.create_subscription(LaserScan, NS + "/scan_in", on_scan, qos_profile_sensor_data)
n.create_subscription(PoseWithCovarianceStamped, NS + "/amcl_pose", on_pose, 10)
rclpy.spin(n)
'''


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def live_tf_publishers() -> list[str]:
    """Publishers of /carter1/tf on the live domain (0)."""
    env = {k: v for k, v in os.environ.items() if k != "ROS_DOMAIN_ID"}
    r = subprocess.run(["ros2", "topic", "info", "-v", "/carter1/tf"], capture_output=True, text=True, env=env, timeout=60)
    lines = r.stdout.splitlines()
    out, cur = [], None
    for i, l in enumerate(lines):
        if l.startswith("Node name:"):
            cur = l.split(":", 1)[1].strip()
        if l.startswith("Endpoint type: PUBLISHER") and cur:
            out.append(cur)
    return sorted(out)


def write_params(path: Path, base: dict, cfg: dict) -> None:
    p = {k: v for k, v in base.items() if not k.startswith(("qos", "/bond", "bond", "start_type"))}
    p.update({k: v for k, v in cfg.items() if not k.startswith("__")})
    p.update({"tf_broadcast": False, "use_sim_time": True, "set_initial_pose": False, "always_reset_initial_pose": False,
              "map_topic": f"{NS}/map", "scan_topic": f"{NS}/scan", "autostart_node": False})
    lines = [f"{NS}/amcl:", "  ros__parameters:"] + [f"    {k}: {json.dumps(v)}" for k, v in sorted(p.items())]
    path.write_text("\n".join(lines) + "\n")


def lifecycle(node: str, env: dict) -> None:
    for tr in ("configure", "activate"):
        for _ in range(20):
            r = subprocess.run(["ros2", "lifecycle", "set", node, tr], capture_output=True, text=True, env=env, timeout=30)
            if "successful" in r.stdout.lower():
                break
            time.sleep(1.0)
        else:
            raise RuntimeError(f"lifecycle {tr} {node}: {r.stdout.strip()} {r.stderr.strip()[:200]}")


def replay(rec: Path, cfg_name: str, cfg: dict, base: dict, work: Path) -> Path:
    env = dict(os.environ, ROS_DOMAIN_ID=REPLAY_DOMAIN)
    truth = [json.loads(l) for l in (rec / "truth.jsonl").read_text().splitlines()]
    t0 = truth[0]
    pf = work / "amcl.yaml"
    write_params(pf, base, cfg)
    log = work / "gate.jsonl"
    procs = []
    try:
        procs.append(subprocess.Popen(["ros2", "run", "nav2_map_server", "map_server", "--ros-args", "-r", f"__ns:={NS}",
                                       "-p", f"yaml_filename:={MAP_YAML}", "-p", "use_sim_time:=true"],
                                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True))
        procs.append(subprocess.Popen(["ros2", "run", "nav2_amcl", "amcl", "--ros-args", "-r", f"__ns:={NS}",
                                       "-r", f"/tf:={NS}/tf", "-r", f"/tf_static:={NS}/tf_static",
                                       "--params-file", str(pf)],
                                      env=env, stdout=(work / "amcl.log").open("w"), stderr=subprocess.STDOUT,
                                      start_new_session=True))
        gp = work / "gate.py"
        gp.write_text(GATE)
        procs.append(subprocess.Popen([sys.executable, str(gp), NS, "1" if cfg.get("__still_only") else "0",
                                       str(t0["x"]), str(t0["y"]), str(t0["yaw"]), str(log), str(STILL_V), str(STILL_W)],
                                      env=env, stdout=subprocess.DEVNULL, stderr=(work / "gate.err").open("w"),
                                      start_new_session=True))
        time.sleep(3.0)
        lifecycle(f"{NS}/map_server", env)
        lifecycle(f"{NS}/amcl", env)
        time.sleep(2.0)
        bag = rec / "bag"
        subprocess.run(["ros2", "bag", "play", str(bag), "--remap",
                        f"/carter1/scan:={NS}/scan_in", f"/carter1/odom:={NS}/odom", f"/carter1/tf:={NS}/tf",
                        f"/carter1/amcl_pose:={NS}/live_amcl_pose"],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900, check=True)
        time.sleep(2.0)
    finally:
        for p in reversed(procs):
            try:
                os.killpg(p.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
        for p in procs:
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
    return log


def errors(rec: Path, log: Path) -> dict:
    truth = [json.loads(l) for l in (rec / "truth.jsonl").read_text().splitlines()]
    g = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    odom = sorted((e for e in g if e["k"] == "odom"), key=lambda e: e["t"])
    amcl = sorted((e for e in g if e["k"] == "amcl"), key=lambda e: e["t"])
    if not odom or not amcl:
        return {"error": "no odometry or no AMCL pose in the replay log", "n_odom": len(odom), "n_amcl": len(amcl)}
    ot = [e["t"] for e in odom]

    def odom_at(t):
        i = min(max(bisect.bisect_left(ot, t), 0), len(ot) - 1)
        return odom[i]
    # map->odom after each AMCL update
    corr = []
    for a in amcl:
        o = odom_at(a["t"])
        th = wrap(a["yaw"] - o["yaw"])
        tx = a["x"] - (o["x"] * math.cos(th) - o["y"] * math.sin(th))
        ty = a["y"] - (o["x"] * math.sin(th) + o["y"] * math.cos(th))
        corr.append((a["t"], th, tx, ty))
    ct = [c[0] for c in corr]
    rows, s, prev = [], 0.0, None
    for tr in truth:
        t = tr["sim_time"]
        k = bisect.bisect_right(ct, t) - 1
        if k < 0:
            continue
        _, th, tx, ty = corr[k]
        o = odom_at(t)
        ex = tx + o["x"] * math.cos(th) - o["y"] * math.sin(th)
        ey = ty + o["x"] * math.sin(th) + o["y"] * math.cos(th)
        eyaw = wrap(o["yaw"] + th)
        if prev is not None:
            s += math.hypot(tr["x"] - prev["x"], tr["y"] - prev["y"])
        prev = tr
        dx, dy, h = ex - tr["x"], ey - tr["y"], tr["yaw"]
        rows.append({"s": s, "along": dx * math.cos(h) + dy * math.sin(h), "cross": -dx * math.sin(h) + dy * math.cos(h),
                     "head": math.degrees(wrap(eyaw - tr["yaw"]))})
    bins: dict[int, list[dict]] = {}
    for r in rows:
        bins.setdefault(int(r["s"] // BIN_M), []).append(r)
    out = []
    for b in sorted(bins):
        rs = bins[b]
        out.append({"bin_m": [b * BIN_M, (b + 1) * BIN_M], "n": len(rs),
                    **{k: round(st.median(r[k] for r in rs), 3) for k in ("along", "cross", "head")}})
    end = rows[-1] if rows else None
    return {"n_amcl_updates": len(amcl), "path_m": round(s, 2), "bins": out,
            "end": None if end is None else {k: round(end[k], 3) for k in ("along", "cross", "head")}}


def live_errors(rec: Path) -> dict:
    """The running AMCL during the recorded drive (estimate sampled with the truth in truth.jsonl), same binning."""
    truth = [json.loads(l) for l in (rec / "truth.jsonl").read_text().splitlines()]
    rows, s, prev = [], 0.0, None
    for tr in truth:
        if tr.get("ex") is None:
            continue
        if prev is not None:
            s += math.hypot(tr["x"] - prev["x"], tr["y"] - prev["y"])
        prev = tr
        dx, dy, h = tr["ex"] - tr["x"], tr["ey"] - tr["y"], tr["yaw"]
        rows.append({"s": s, "along": dx * math.cos(h) + dy * math.sin(h), "cross": -dx * math.sin(h) + dy * math.cos(h),
                     "head": math.degrees(wrap(tr["eyaw"] - tr["yaw"]))})
    bins: dict[int, list[dict]] = {}
    for r in rows:
        bins.setdefault(int(r["s"] // BIN_M), []).append(r)
    return {"path_m": round(s, 2), "bins": [{"bin_m": [b * BIN_M, (b + 1) * BIN_M], "n": len(bins[b]),
                                             **{k: round(st.median(r[k] for r in bins[b]), 3) for k in ("along", "cross", "head")}}
                                            for b in sorted(bins)]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rec", type=Path, nargs="+", required=True)
    ap.add_argument("--params", type=Path, required=True, help="running-parameter export (check_a / runner)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--configs", default=",".join(CONFIGS))
    a = ap.parse_args(argv)
    base = json.loads(a.params.read_text())["snapshot"]["/carter1/amcl"]
    before = live_tf_publishers()
    print("live /carter1/tf publishers before:", before, flush=True)
    if len(before) != 2 or not any(p == "amcl" for p in before):
        raise SystemExit(f"unexpected live /carter1/tf publishers {before}: not replaying")
    res = {"label": "offline AMCL replay, report only (round 10 item E)", "replay_domain": REPLAY_DOMAIN,
           "live_tf_publishers_before": before, "configs": {k: CONFIGS[k] for k in a.configs.split(",")},
           "live_amcl_during_recording": {rec.name: live_errors(rec) for rec in a.rec}, "runs": []}
    for rec in a.rec:
        for name in a.configs.split(","):
            for rep in range(a.reps):
                work = Path(tempfile.mkdtemp(prefix=f"replay_{rec.name}_{name}_", dir=rec))
                log = replay(rec, name, CONFIGS[name], base, work)
                e = errors(rec, log)
                now = live_tf_publishers()
                res["runs"].append({"rec": rec.name, "config": name, "rep": rep + 1, **e, "live_tf_publishers_after": now})
                print(json.dumps({"rec": rec.name, "config": name, "rep": rep + 1, "end": e.get("end"),
                                  "n_amcl_updates": e.get("n_amcl_updates"), "tf_pub_after": now}), flush=True)
                if now != before:
                    a.out.write_text(json.dumps(res, indent=1) + "\n")
                    raise SystemExit(f"live /carter1/tf publishers changed {before} -> {now}: stopped")
    res["live_tf_publishers_after"] = live_tf_publishers()
    a.out.write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
