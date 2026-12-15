"""Round 10 contact validation (user decision 2026-12-15; not part of any experiment, truth for evaluation only).

bump1, bump2: check c of post_restart_checks.py (teleport 0.40 m from wall SM_Wall_6m44, drive 0.1 m/s on
              /carter1/cmd_vel until the first "found" event, then zero velocity), 3 s against the wall, then teleport
              away so the pair is lost and its "pair" line (max PERSIST impulse, min separation) is written.
near:         teleport so the footprint front edge is 0.05 m from the same wall, stand 5 s, teleport away.
Round 11 (user decision 2026-12-15 item 3, report only): --near-only --gap 0.021 adds one stop 0.01-0.02 m short
(round 10: a 0.05 m gap gave a truth clearance of 0.044 m).
Reported per trial: found/lost/pair lines, max impulse and min separation over all pairs, truth footprint clearance.

    /usr/bin/python3 contact_validation.py --io IO --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag"),
                str(ROOT / "experiments/v2.3/env_v1.4")]
AWAY = (2.5, 0.0, 0.0)          # c2: open floor
NEAR_GAP = 0.05                 # m, footprint front edge to the wall box
FRONT = 0.14                    # m, footprint front edge ahead of base_link


def _events(cf: Path, n0: int) -> list[dict]:
    return [json.loads(s) for s in (cf.read_text().splitlines()[n0:] if cf.exists() else []) if s.strip()]


def _agg(ev: list[dict]) -> dict:
    pairs = [e for e in ev if e["type"] == "pair"]
    seps = [e["min_separation"] for e in pairs if e["min_separation"] is not None]
    return {"found": sum(e["type"] == "found" for e in ev), "lost": sum(e["type"] == "lost" for e in ev),
            "pairs": pairs, "max_impulse": max((e["max_impulse"] for e in pairs), default=None),
            "min_separation": min(seps, default=None),
            "found_min_separation": min((e["min_separation"] for e in ev if e["type"] == "found"), default=None)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--near-only", action="store_true", help="skip the two bumps")
    ap.add_argument("--gap", type=float, default=NEAR_GAP, help="near stop: footprint front edge to wall box, m")
    a = ap.parse_args(argv)
    from clearance import clearance
    from navagent.ros_backend import RosNav
    from post_restart_checks import WALL, WALL_POSE, check_c
    from run_m1 import SimIO
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(60)
    objs = json.loads((a.io / "objects.json").read_text())["objects"]
    wall = next(o for o in objs if o["id"] == WALL)
    cf = a.io / "contacts.jsonl"
    out = {"label": "contact validation, not part of any experiment (round 10)", "trials": []}
    for name in (() if a.near_only else ("bump1", "bump2")):
        n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
        c = check_c(nav, sim, objs, a.io)
        time.sleep(3.0)
        sim.reset(*AWAY)
        time.sleep(2.0)
        out["trials"].append({"trial": name, "at_event": c.get("at_event"), "end_clearance_to_wall_m": c["end_clearance_to_wall_m"],
                              **_agg(_events(cf, n0))})
        print(json.dumps(out["trials"][-1])[:600], flush=True)
    n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
    x_wall = wall["box"][2]                    # the wall's east face; the robot faces west (yaw 180)
    sim.reset(x_wall + a.gap + FRONT, WALL_POSE[1], WALL_POSE[2])
    time.sleep(1.0)
    g0 = sim.gt()
    time.sleep(5.0)
    g1 = sim.gt()
    sim.reset(*AWAY)
    time.sleep(2.0)
    out["trials"].append({"trial": f"near_{a.gap}m", "gt": g1, "moved_m": round(abs(g1["x"] - g0["x"]) + abs(g1["y"] - g0["y"]), 4),
                          "clearance_to_wall_m": round(clearance(g1["x"], g1["y"], g1["yaw"], wall["box"]), 3),
                          **_agg(_events(cf, n0))})
    print(json.dumps(out["trials"][-1])[:600], flush=True)
    a.out.write_text(json.dumps(out, indent=1, default=str) + "\n")
    import os
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
