"""Summarise vision_nav run directories (stdlib only).

    python3 experiments/vision_nav/analyze.py experiments/vision_nav/runs/<run_id> [...]

Per episode: start/final distance to the nearest target, action counts, how often the goal was in view,
and the step at which it was first seen. Distances come from the logged ground truth (never shown to the policy).
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path


def episode(path: Path) -> dict:
    steps, summary, start = [], None, None
    for line in path.open():
        e = json.loads(line)
        if e["event"] == "step":
            steps.append(e)
        elif e["event"] == "summary":
            summary = e
        elif e["event"] == "start":
            start = e
    acts = collections.Counter(s.get("policy", {}).get("action", {}).get("action", s.get("policy_error", "?")) for s in steps)
    seen = []
    for s in steps:
        user = json.loads(s["policy"]["user"]) if "policy" in s else {}
        seen.append(user.get("goal_view") is not None if "goal_view" in user
                    else any(d["label"] == start["task"]["goal"] for d in s["detections"]))
    return {"episode": path.stem, "status": summary and summary["status"], "success": bool(summary and summary["success"]),
            "start_d": steps[0]["gt"]["dist_to_target_m"] if steps else None,
            "final_d": summary and summary["final_dist_m"], "steps": len(steps),
            # closest approach: separates "never got there" from "got there but did not recognise it"
            "min_d": min([s["gt"]["dist_to_target_m"] for s in steps] + ([summary["final_dist_m"]] if summary else [])),
            "path_m": summary and summary["path_len_m"],
            "goal_seen": f"{sum(seen)}/{len(seen)}", "first_seen": next((i + 1 for i, v in enumerate(seen) if v), None),
            "actions": dict(acts),
            "blocked": sum(1 for s in steps if (s.get("executed") or {}).get("blocked"))}


def main(argv: list[str]) -> None:
    for run in map(Path, argv):
        man = json.loads((run / "manifest.json").read_text())
        pol, det = man["policy"], man["detector"]
        print(f"== {run.name}  policy={pol.get('version', '0.1.0')} detector={det['kind']}")
        rows = [episode(p) for p in sorted(run.glob("*.jsonl"))]
        for r in rows:
            print("  {episode:24s} {status:10s} {ok} start={start_d:.2f} final={final_d:.2f} min={min_d:.2f} steps={steps:2d} "
                  "path={path_m:.1f} seen={goal_seen:6s} first={first_seen} blocked={blocked} {actions}".format(
                      ok="OK " if r["success"] else "-- ", **r))
        radius = man.get("radius_m", 1.0)
        reached = sum(1 for r in rows if r["min_d"] is not None and r["min_d"] <= radius)
        print(f"  success {sum(r['success'] for r in rows)}/{len(rows)}  reached<= {radius} m at some step "
              f"{reached}/{len(rows)}")


if __name__ == "__main__":
    main(sys.argv[1:])
