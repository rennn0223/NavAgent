"""Round 10 item C (user decision 2026-12-15): approach-rule probes. Nav2 goals only, no LLM, not part of any
experiment; truth for evaluation only (NTB-6).

Rules: ring (current), path (P), path-binned (P2), path-binned+retry2 (P2 with the NO_VALID_PATH retry of
navagent.agent, re-implemented here without the LLM: on a 208 failure the pose is re-picked from the current costmap
and the AMCL pose, excluding this run's failed poses, at most 2 times).
Plan (rules interleaved inside each block):
  reception-from-c2: ring, path, path-binned, path-binned+retry2 x 5
  info-desk:         ring, path, path-binned x 3
  N2 Plant10, Plant14 (start N2): path-binned+retry2 x 3
  the other approach poses reached in the round 7 re-check: path-binned x 1
Per run: reset to the start, AMCL initial pose = truth, clear costmaps, pick the pose, NavigateToPose (240 s per goal).
Recorded: reached, goals (chosen poses), Nav2 errors, max recoveries, time, truth min footprint clearance during the
drive (all floor objects, clearance.py) and to the target, end distance base_link -> target box with truth and with the
AMCL estimate (the scoring distance, success radius 1.0 m), contact lines.

    /usr/bin/python3 approach_probe.py --io IO --out OUT.jsonl [--only BLOCK]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag")]
TIMEOUT_S = 240.0
RULES = {"ring": ("ring", 0), "path": ("path", 0), "path-binned": ("path-binned", 0),
         "path-binned+retry2": ("path-binned", 2)}
RECHECK = ROOT / "experiments/v2.3/env_v1.5/results/approach_drive.json"


def plan_v16(by) -> list[dict]:
    """Round 11 v1.6 probes (P2 + retry 2): reception-from-c2 x5, info-desk x3, Sofa11 from c3 x3, Sofa9 / Sofa8 x2;
    rule `g` (v1.7 check g): info-desk and sofa-from-c2 x2."""
    out = []
    for block, key, n in (("reception", ("reception-from-c2", "SM_ReceptionInscription2"), 5),
                          ("info-desk", ("info-desk", "SM_InformationDesk_A_232"), 3),
                          ("sofa", ("sofa-from-c3", "SM_Sofa11_333"), 3),
                          ("sofa", ("sofa-behind", "SM_Sofa9_331"), 2),
                          ("sofa", ("sofa-from-c2", "SM_Sofa8_330"), 2)):
        r = by[key]
        out += [{"block": block, "task": r["task"], "object": r["object"], "start": r["start"],
                 "rule": "path-binned+retry2", "rep": i + 1} for i in range(n)]
    return out


def plan_g(by) -> list[dict]:
    out = []
    for i in range(2):
        for key in (("info-desk", "SM_InformationDesk_A_232"), ("sofa-from-c2", "SM_Sofa8_330")):
            r = by[key]
            out.append({"block": "g", "task": r["task"], "object": r["object"], "start": r["start"],
                        "rule": "path-binned+retry2", "rep": i + 1})
    return out


def plan_nk() -> list[dict]:
    """Round 11 item A: every answer object and S1's guess of N1, N3, N4, K1 (tasks_nk.json 0.3.0), 2 runs each,
    P2 + retry 2, from the task start."""
    spec = json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())
    out = []
    for i in range(2):
        for t in spec["tasks"]:
            st = {"x": t["start"]["x"], "y": t["start"]["y"], "yaw_deg": t["start"]["yaw_deg"]}
            for o in dict.fromkeys(t["answers"] + [t["s1_guess"]]):
                role = "answer" if o in t["answers"] else "s1_guess"
                out.append({"block": f"nk-{role}", "task": t["id"], "object": o, "start": st,
                            "rule": "path-binned+retry2", "rep": i + 1})
    return out


def plan_stall(by) -> list[dict]:
    """Round 12 decision 1: near-goal stall diagnosis, Nav2 goals only (not experiment episodes): info-desk, Sofa8 from
    c2 (sofa-from-c2), Plant8 from K1's start (the one formal failure), 3 runs each, interleaved, P2 + retry 2."""
    k1 = next(t for t in json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"] if t["id"] == "K1")
    targets = [("info-desk", by[("info-desk", "SM_InformationDesk_A_232")]["start"], "info-desk", "SM_InformationDesk_A_232"),
               ("sofa8", by[("sofa-from-c2", "SM_Sofa8_330")]["start"], "sofa-from-c2", "SM_Sofa8_330"),
               ("plant8", {"x": k1["start"]["x"], "y": k1["start"]["y"], "yaw_deg": k1["start"]["yaw_deg"]}, "K1", "SM_Plant8")]
    return [{"block": b, "task": t, "object": o, "start": st, "rule": "path-binned+retry2", "rep": i + 1}
            for i in range(3) for b, st, t, o in targets]


def plan(which: str = "r10") -> list[dict]:
    rows = json.loads(RECHECK.read_text())["rows"]
    by = {(r["task"], r["object"]): r for r in rows}
    if which == "nk":
        return plan_nk()
    if which == "v16":
        return plan_v16(by)
    if which == "g":
        return plan_g(by)
    if which == "stall":
        return plan_stall(by)
    out = []

    def add(block, key, rules, n):
        r = by[key]
        for i in range(n):
            for rule in rules:                       # interleaved: one of each rule per repetition
                out.append({"block": block, "task": r["task"], "object": r["object"], "start": r["start"],
                            "rule": rule, "rep": i + 1})
    add("reception", ("reception-from-c2", "SM_ReceptionInscription2"), list(RULES), 5)
    add("info-desk", ("info-desk", "SM_InformationDesk_A_232"), ["ring", "path", "path-binned"], 3)
    for i in range(3):
        for k in (("N2", "SM_Plant10"), ("N2", "SM_Plant14")):
            r = by[k]
            out.append({"block": "N2", "task": r["task"], "object": r["object"], "start": r["start"],
                        "rule": "path-binned+retry2", "rep": i + 1})
    for r in rows:
        if r["result"] == "succeeded" and r["task"] != "info-desk":
            out.append({"block": "others", "task": r["task"], "object": r["object"], "start": r["start"],
                        "rule": "path-binned", "rep": 1})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--trace", action="store_true", help="round 11: keep a 4 Hz wall-time trace (truth, AMCL) per run")
    ap.add_argument("--plan", choices=("r10", "v16", "g", "nk", "stall"), default="r10")
    a = ap.parse_args(argv)
    runs = [r for r in plan(a.plan) if not a.only or r["block"] in a.only.split(",")]
    if a.list_only:
        print(json.dumps(runs, indent=1))
        return 0
    from clearance import Index, body_objects, clearance, min_clearance
    from navagent.goals import NO_VALID_PATH, GoalError, GoalValidator
    from navagent.memory import MemoryObject
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO, make_validator
    dump = json.loads((a.io / "objects.json").read_text())["objects"]
    objs = {o["id"]: o for o in dump}
    floor = body_objects(dump, lambda o: o["z"][1] > 0.05 and o["label"] not in ("floor", "ceiling"))
    index = Index(floor)
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(120)
    base, _ = make_validator(nav)
    cf = a.io / "contacts.jsonl"
    done = {(d["block"], d["task"], d["object"], d["rule"], d["rep"])
            for d in (json.loads(x) for x in (a.out.read_text().splitlines() if a.out.exists() else []))}
    for run in runs:
        if (run["block"], run["task"], run["object"], run["rule"], run["rep"]) in done:
            continue
        sort, retries = RULES[run["rule"]]
        v = GoalValidator(base.grid, costmap_fn=base.costmap_fn, sort=sort)
        s = run["start"]
        sim.reset(s["x"], s["y"], s["yaw_deg"])
        time.sleep(1.0)
        g = sim.gt()
        nav.set_initial_pose(g["x"], g["y"], g["yaw"])
        time.sleep(3.0)
        nav.clear_costmaps()
        time.sleep(2.0)
        o = objs[run["object"]]
        mo = MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
        out = dict(run, goals=[], errors=[], retries_used=0)
        n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
        t0, poses, failed, trace = time.monotonic(), [], [], []
        nfb0 = len(nav.goal_feedback())
        state = None
        while True:
            ex, ey, _ = nav.pose()
            try:
                p = v.approach(mo, (ex, ey), exclude=failed)
            except GoalError as e:
                out["errors"].append({"pick": e.code})
                state = state or "no_pose"
                break
            gcm = nav.costmap()
            gv = gcm.value(*gcm.cell(p.x, p.y)) if gcm else None
            out["goals"].append({"x": p.x, "y": p.y, "yaw": p.yaw, "dist_box": round(mo.dist(p.x, p.y), 3), "cost": gv,
                                 "robot_est": [round(ex, 3), round(ey, 3)]})
            err0 = nav.last_error()
            nav.navigate(p)
            tg = time.monotonic()
            state = "active"
            while state == "active" and time.monotonic() - tg < TIMEOUT_S:
                state = nav.wait_result(0.25)
                gt = sim.gt()
                if gt:
                    poses.append((gt["sim_time"], gt["x"], gt["y"], gt["yaw"]))
                    if a.trace:
                        px, py, pyaw = nav.pose()
                        trace.append([round(time.time(), 2), round(gt["x"], 3), round(gt["y"], 3), round(gt["yaw"], 3),
                                      round(px, 3), round(py, 3), round(pyaw, 3), len(out["goals"])])
            if state == "active":
                nav.cancel()
                state = "timeout"
                break
            if state != "failed":
                break
            err = nav.last_error()
            code = err.get("code") if err and err is not err0 else None
            out["errors"].append({"code": code})
            if code == NO_VALID_PATH and out["retries_used"] < retries:
                failed.append(p)
                out["retries_used"] += 1
                continue
            break
        time.sleep(1.0)
        g = sim.gt()
        ex, ey, eyaw = nav.pose()
        fb = nav.goal_feedback()[nfb0:]
        ev = [json.loads(x) for x in (cf.read_text().splitlines()[n0:] if cf.exists() else []) if x.strip()]
        mc = min_clearance(index, poses + [(g["sim_time"], g["x"], g["y"], g["yaw"])])
        out.update({"result": state, "reached": state == "succeeded", "wall_s": round(time.monotonic() - t0, 1),
                    "max_recoveries": max((f["max_recoveries"] for f in fb), default=None),
                    "end_gt": [round(g["x"], 3), round(g["y"], 3), round(g["yaw"], 4)],
                    "end_est": [round(ex, 3), round(ey, 3), round(eyaw, 4)],
                    "end_true_dist_m": round(mo.dist(g["x"], g["y"]), 3),
                    "end_est_dist_m": round(mo.dist(ex, ey), 3),
                    "end_true_body_clearance_target_m": round(clearance(g["x"], g["y"], g["yaw"], o["box"]), 3),
                    "min_clearance_drive": mc["footprint"] if mc else None,
                    "contacts": [e for e in ev if e["type"] in ("found", "pair")]})
        if a.trace:
            out["trace"] = {"cols": ["tw", "x", "y", "yaw", "ex", "ey", "eyaw", "goal_n"], "rows": trace}
        with a.out.open("a") as f:
            f.write(json.dumps(out) + "\n")
        print(json.dumps({k: out[k] for k in ("block", "object", "rule", "rep", "result", "retries_used", "max_recoveries",
                                               "wall_s", "end_true_dist_m", "end_est_dist_m")}), flush=True)
    sys.stdout.flush()
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
