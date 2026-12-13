"""POST-HOC diagnostic (overnight item 2a, 2026-12-14): sofa-behind retarget -> STUCK.
For every sofa-behind episode of L1 and v2.2 (all groups): retarget pose and speed, goal (approach) poses, Nav2
error, STUCK reason and pose, and the truth path near the stuck point. x/y in samples are truth (evaluation
field, diagnostic use only); ex/ey are the estimate. Stdlib."""
import json
import math
import sys
from pathlib import Path


def nearest_sample(samples, at):
    return min(samples, key=lambda s: abs(s["tw"] - at))


def main(paths):
    out = []
    for p in map(Path, paths):
        ev = [json.loads(x) for x in p.read_text().splitlines()]
        man = json.loads((p.parent / "manifest.json").read_text())
        a = man["agent"]
        grp = "S0" if a.get("strategy", "S0") == "S0" else ("S1-v2.2" if a.get("find_ref") == "instruction" else "S1-old")
        L = a["llm"]["latency_control"]["target_s"]
        smp = next(e for e in ev if e["event"] == "samples")["samples"]
        rt = next((e for e in ev if e["event"] == "retarget"), None)
        goals = [{"id": e["id"], "pose": e["pose"], "adopted": e.get("adopted", False),
                  "est_at_send": None} for e in ev if e["event"] == "goal"]
        for g, e in zip(goals, [e for e in ev if e["event"] == "goal"]):
            s = nearest_sample(smp, e["at"])
            g["est_at_send"] = {"x": round(s["ex"], 2), "y": round(s["ey"], 2), "v": round(s["v"], 2), "w": round(s["w"], 2)}
        sp = next((e for e in ev if e["event"] == "spec_goal"), None)
        rec = {"episode": f"{p.parent.parent.name}/{p.name}" if "v22" in str(p) else p.parent.name + "/" + p.name,
               "group": grp, "L": L, "status": ev[-1]["status"], "spec": None if not sp else {"id": sp["id"], "pose": sp["pose"]},
               "goals": goals, "stuck": next((e for e in ev if e["event"] == "stuck"), None)}
        if rt:
            s = nearest_sample(smp, rt["at"])
            rec["retarget"] = {"to": rt["to"], "est": rt["pose"], "speed_v": round(s["v"], 2), "w": round(s["w"], 2),
                               "nav": s["nav"]}
        if rec["stuck"]:
            st = rec["stuck"]
            gx, gy = st["goal"]["x"], st["goal"]["y"]
            rec["stuck_summary"] = {"reason": st["reason"], "pose": st["pose"], "goal": st["goal"], "nav_error": st["nav_error"],
                                    "dist_to_goal_m": round(math.hypot(st["pose"]["x"] - gx, st["pose"]["y"] - gy), 2)}
            del rec["stuck"]
            # truth path after the retarget: min distance ever reached to the approach goal
            t0 = rt["at"] if rt else 0
            rec["min_truth_dist_to_goal_after_retarget_m"] = round(min(math.hypot(s["x"] - gx, s["y"] - gy) for s in smp if s["tw"] >= t0), 2)
            rec["min_est_dist_to_goal_after_retarget_m"] = round(min(math.hypot(s["ex"] - gx, s["ey"] - gy) for s in smp if s["tw"] >= t0 and s.get("ex") is not None), 2)
        else:
            rec.pop("stuck")
        out.append(rec)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
