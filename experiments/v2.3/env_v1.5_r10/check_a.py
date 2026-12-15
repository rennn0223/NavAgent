"""Round 10 check a after the simulator + Nav2 restart (user approval 2026-12-15): /carter1/scan covers 360 deg, no
returns from the robot's own body behind it (< 0.5 m in the rear half), scan subscribers, running-parameter
fingerprint (expected 8767e3a0..., environment v1.5). Read only.

    /usr/bin/python3 check_a.py --out OUT.json --params-out PARAMS.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
EXPECT_FP = "8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--params-out", type=Path, required=True)
    ap.add_argument("--expect-fp", default=EXPECT_FP, help="expected fingerprint; 'none' = record only (new version)")
    a = ap.parse_args(argv)
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import LaserScan
    import nav2_params
    rclpy.init()
    node = rclpy.create_node("check_a_r10")
    scans = []
    node.create_subscription(LaserScan, "/carter1/scan", scans.append, qos_profile_sensor_data)
    t0 = time.monotonic()
    while len(scans) < 10 and time.monotonic() - t0 < 60:
        rclpy.spin_once(node, timeout_sec=0.5)
    out = {"scans": len(scans)}
    if scans:
        s = scans[-1]
        out.update({"beams": len(s.ranges), "span_deg": round(math.degrees(s.angle_max - s.angle_min), 1)})
        rear = []
        for m in scans:
            n = 0
            for i, r in enumerate(m.ranges):
                ang = m.angle_min + i * m.angle_increment
                if abs(ang) > math.pi / 2 and math.isfinite(r) and r < 0.5:
                    n += 1
            rear.append(n)
        out["rear_returns_lt_0.5m_per_scan"] = rear
    subs = node.get_subscriptions_info_by_topic("/carter1/scan")
    out["scan_subscribers"] = sorted(f"{i.node_namespace.rstrip('/')}/{i.node_name}" for i in subs)
    fp = None
    for _ in range(3):
        snap = nav2_params.export()
        fp = nav2_params.fingerprint(snap)
        if fp == a.expect_fp or (a.expect_fp == "none" and len(snap) >= 22):
            break
        time.sleep(5)
    out.update({"fingerprint": fp, "fingerprint_ok": fp == a.expect_fp if a.expect_fp != "none" else None,
                "nodes": len(snap)})
    a.params_out.write_text(json.dumps({"fingerprint": fp, "snapshot": snap}, indent=1, sort_keys=True) + "\n")
    out["ok"] = bool(scans) and out["span_deg"] >= 359 and max(out["rear_returns_lt_0.5m_per_scan"]) == 0 \
        and (a.expect_fp == "none" or fp == a.expect_fp) and any("amcl" in x for x in out["scan_subscribers"])
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out), flush=True)
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
