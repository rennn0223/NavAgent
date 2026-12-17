"""Round 15 item 2 (user approval 2026-12-16): navigation probes of the supplementary task draft
(experiments/tasks/tasks_supp_v24.json). Nav2 goals only, no LLM, not part of any experiment, environment v1.8;
truth for evaluation only (NTB-6).

Per task, 2 runs: reset to the start (AMCL initial pose = truth, clear costmaps), then for every step (one, or two for
sequence tasks) pick the object the way an agent following find would: the first find result (memory v2.1, toolset
m1n, `near` for relation tasks) from the current AMCL pose - for the second step of a sequence task that is the
arrival pose (find_ref committed); the instruction-pose choice is recorded too. Approach P2 + retry 2 and unstick on
(the v2.3 settings). Recorded: start legality (base cost, footprint lethal cells, AMCL error), the chosen object and
whether it is an answer, unstick records, retries, Nav2 errors, recoveries, time, end distance truth / AMCL.

--p1-search: no driving. At candidate starts reset the robot, wait for the live global costmap, and compute the P2
and ring approach poses for the nearest reception desk prim (P1 needs a start where they differ by a detour).

    /usr/bin/python3 supp_probe.py --io IO --out OUT.jsonl [--only F1,R2] [--reps 2]
    /usr/bin/python3 supp_probe.py --io IO --out OUT.jsonl --p1-search
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag")]
TASKS = ROOT / "experiments/tasks/tasks_supp_v24.json"
TIMEOUT_S = 240.0
RETRIES = 2
NEAR_LABEL = {"coffee table": "table"}
P1_CANDIDATES = [(x, y) for x in (-1.0, 0.0, 1.0, 2.0, 3.0, 4.0) for y in (-4.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 4.0)]


def first(mem, args, xy):
    from navagent.agent import Agent
    res, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), args, xy)
    return (ids or [None])[0], res.get("objects", [])[:3]


def reset(nav, sim, s):
    sim.reset(s["x"], s["y"], s["yaw_deg"])
    time.sleep(1.0)
    g = sim.gt()
    nav.set_initial_pose(g["x"], g["y"], g["yaw"])
    time.sleep(3.0)
    nav.clear_costmaps()
    time.sleep(2.0)
    return g


def drive(nav, sim, v, mo, out_leg, retries=RETRIES):
    """P2 + retry (default 2) to one object; returns the final state."""
    from navagent.goals import NO_VALID_PATH, GoalError
    failed, state = [], None
    while True:
        ex, ey, _ = nav.pose()
        try:
            p = v.approach(mo, (ex, ey), exclude=failed)
        except GoalError as e:
            out_leg["errors"].append({"pick": e.code})
            return state or "no_pose"
        out_leg["goals"].append({"x": p.x, "y": p.y, "yaw": p.yaw, "dist_box": round(mo.dist(p.x, p.y), 3),
                                 "robot_est": [round(ex, 3), round(ey, 3)]})
        err0 = nav.last_error()
        nav.navigate(p)
        tg = time.monotonic()
        state = "active"
        while state == "active" and time.monotonic() - tg < TIMEOUT_S:
            state = nav.wait_result(0.25)
            g = sim.gt()
            if g:
                out_leg["min_true_dist_m"] = round(min(out_leg.get("min_true_dist_m", 1e9), mo.dist(g["x"], g["y"])), 3)
        if state == "active":
            nav.cancel()
            return "timeout"
        if state != "failed":
            return state
        err = nav.last_error()
        code = err.get("code") if err and err is not err0 else None
        out_leg["errors"].append({"code": code})
        if code == NO_VALID_PATH and out_leg["retries_used"] < retries:
            failed.append(p)
            out_leg["retries_used"] += 1
            continue
        return state


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--tasks", type=Path, default=TASKS, help="task file (default: tasks_supp_v24.json)")
    ap.add_argument("--p1-search", action="store_true")
    ap.add_argument("--object", default=None, help="drive the last step to this object instead of find's first")
    ap.add_argument("--tag", default="", help="suffix for the task name in the output (e.g. -Plant10)")
    ap.add_argument("--retries", type=int, default=RETRIES, help="approach retries after NO_VALID_PATH (round 19)")
    a = ap.parse_args(argv)
    from navagent import goals as G
    from navagent import unstick as U
    from navagent.goals import GoalError, GoalValidator
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from navagent.ros_backend import RosNav
    from memory_versions import floor_filter
    from run_m1 import SimIO, make_validator
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(a.io / "objects.json", exclude_labels=STRUCTURE, include=keep)
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(120)
    base, _ = make_validator(nav)
    p2 = GoalValidator(base.grid, costmap_fn=base.costmap_fn, sort="path-binned")
    ring = GoalValidator(base.grid, costmap_fn=base.costmap_fn, sort="ring")
    cf = a.io / "contacts.jsonl"

    if a.p1_search:
        for x, y in P1_CANDIDATES:
            cm0 = nav.costmap()
            if cm0 is None or G.cost_at(cm0, x, y) != 0 or not base.grid.is_clear(x, y, 0.4):
                continue
            yaw = math.degrees(math.atan2(0.0 - y, -2.2 - x))          # facing the counter
            reset(nav, sim, {"x": x, "y": y, "yaw_deg": yaw})
            time.sleep(2.0)
            ex, ey, _ = nav.pose()
            oid, _ = first(mem, {"label": "reception desk"}, (ex, ey))
            o = mem.get(oid)
            row = {"start": [x, y, round(yaw)], "object": oid}
            cm = nav.costmap()
            for name, v in (("ring", ring), ("p2", p2)):
                try:
                    q = v.approach(o, (ex, ey))
                    ln = G.path_lengths(cm, (ex, ey), [(q.x, q.y)])[0]
                    row[name] = {"x": q.x, "y": q.y, "path_m": None if ln is None else round(ln, 2)}
                except GoalError as e:
                    row[name] = {"error": e.code}
            r, b = row["ring"], row["p2"]
            row["detour"] = ("x" in r and "x" in b and math.hypot(r["x"] - b["x"], r["y"] - b["y"]) >= 1.0
                             and r["path_m"] is not None and b["path_m"] is not None and r["path_m"] - b["path_m"] >= 1.0)
            with a.out.open("a") as f:
                f.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)
        import os
        os._exit(0)

    nav.unstick = True
    spec = json.loads(a.tasks.read_text())
    tasks = [t for t in spec["tasks"] if not a.only or t["id"] in a.only.split(",")]
    done = {(d["task"], d["rep"]) for d in (json.loads(x) for x in (a.out.read_text().splitlines()
                                                                     if a.out.exists() else []))}
    for rep in range(1, a.reps + 1):
        for t in tasks:
            if (t["id"] + a.tag, rep) in done:
                continue
            g0 = reset(nav, sim, t["start"])
            ex, ey, eyaw = nav.pose()
            cm = nav.costmap()
            out = {"task": t["id"] + a.tag, "rep": rep, "start": t["start"], "retries_max": a.retries,
                   "start_check": {"est_err_m": round(math.hypot(ex - g0["x"], ey - g0["y"]), 3),
                                   "base_cost": U.cost_at(cm, ex, ey), "footprint_lethal": U.footprint_lethal(cm, (ex, ey, eyaw))},
                   "legs": []}
            n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
            u0, fb0 = len(nav.unstick_log()), len(nav.goal_feedback())
            t0 = time.monotonic()
            instr_xy = (ex, ey)
            steps = t.get("sequence") or [{"target_class": t["target_class"]}]
            for k, step in enumerate(steps):
                args = {"label": step["target_class"]}
                if t.get("relation") and k == len(steps) - 1:   # the memory has no "coffee table" label: 35B uses
                    ref = t["relation"]["reference"]               # "table" (round 14 replay); first probe run used
                    args["near"] = NEAR_LABEL.get(ref, ref)        # the raw reference and found nothing (no_find)
                cx, cy, _ = nav.pose()
                oid, shown = first(mem, args, (cx, cy))
                if a.object and k == len(steps) - 1:              # --object: reachability of a given answer object
                    leg_forced_from = oid
                    oid = a.object
                leg = {"step": k + 1, "find": args, "chosen": oid, "shown": shown, "goals": [], "errors": [],
                       "retries_used": 0}
                if a.object and k == len(steps) - 1:
                    leg["forced"] = {"object": a.object, "find_first_was": leg_forced_from}
                if k > 0:
                    leg["chosen_from_instruction_pose"] = first(mem, args, instr_xy)[0]
                if t.get("answers") and k == len(steps) - 1:
                    leg["chosen_in_answers"] = oid in t["answers"]
                if oid is None:
                    leg["result"] = "no_find"
                    out["legs"].append(leg)
                    break
                mo = mem.get(oid)
                leg["result"] = drive(nav, sim, p2, mo, leg, a.retries)
                time.sleep(1.0)
                g = sim.gt()
                fx, fy, _ = nav.pose()
                leg.update(end_gt=[round(g["x"], 3), round(g["y"], 3)], end_true_dist_m=round(mo.dist(g["x"], g["y"]), 3),
                           end_est_dist_m=round(mo.dist(fx, fy), 3))
                out["legs"].append(leg)
                if leg["result"] != "succeeded":
                    break
            fb = nav.goal_feedback()[fb0:]
            ev = [json.loads(x) for x in (cf.read_text().splitlines()[n0:] if cf.exists() else []) if x.strip()]
            out.update(wall_s=round(time.monotonic() - t0, 1),
                       reached=all(l["result"] == "succeeded" for l in out["legs"]) and len(out["legs"]) == len(steps),
                       unstick=nav.unstick_log()[u0:],
                       max_recoveries=max((f["max_recoveries"] for f in fb), default=None),
                       contacts=[e for e in ev if e["type"] in ("found", "pair")])
            with a.out.open("a") as f:
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
            print(json.dumps({"task": t["id"] + a.tag, "rep": rep, "reached": out["reached"], "wall_s": out["wall_s"],
                              "start": out["start_check"],
                              "legs": [(l["chosen"], l["result"], l["retries_used"], l.get("end_true_dist_m"))
                                       for l in out["legs"]],
                              "unstick": [len(u["steps"]) for u in out["unstick"]]}, ensure_ascii=False), flush=True)
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
