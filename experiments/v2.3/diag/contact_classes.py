"""Round 9 item F (user approval 2026-12-15): classify the contact events of round 6/7 (checks, E1, E2, idle).
事後分析, read-only; truth for evaluation only.

For every "found" event in contacts.jsonl: the episode it falls in (by the sim_t span of the episode's samples), the
summed impulse and min separation as logged, and the truth footprint clearance (clearance.py, Nova Carter footprint)
to the touched object's box at the nearest truth sample (episode samples; for the wall checks the check's own truth
pose at the event; for the idle period the last known pose). Also the robot's truth speed around the event.

    NAVAGENT_SCRATCH=... python3 contact_classes.py --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "experiments/v2.3/diag")]
from clearance import clearance  # noqa: E402

CHECKS = {"v1.4 check c (wall)": ROOT / "experiments/v2.3/env_v1.4/checks_r6/check_c.json",
          "v1.5 check c (wall)": ROOT / "experiments/v2.3/env_v1.5/check_c.json"}
CHECK_D = ROOT / "experiments/v2.3/env_v1.4/checks_r6/check_d.json"


def episodes(run_dirs):
    out = []
    for rd in run_dirs:
        for f in sorted(rd.glob("*/*/*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            smp = [s for e in ev if e["event"] == "samples" for s in e["samples"] if s.get("sim_t") is not None]
            if smp:
                out.append({"name": f"{rd.name}/{f.parts[-3]}/{f.stem}", "t0": smp[0]["sim_t"], "t1": smp[-1]["sim_t"],
                            "samples": smp})
    return out


def prim_id(path: str) -> str:
    return path.split("/")[3]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    io = Path(os.environ["NAVAGENT_SCRATCH"]) / "io"
    objs = {o["id"]: o for o in json.loads((io / "objects.json").read_text())["objects"]}
    found = [json.loads(x) for x in (io / "contacts.jsonl").read_text().splitlines() if x.strip()]
    found = [e for e in found if e["type"] == "found"]
    eps = episodes([ROOT / "experiments/nav2_agent/runs/v15_E1", ROOT / "experiments/nav2_agent/runs/v15_E2"])
    checks = {k: json.loads(p.read_text()) for k, p in CHECKS.items()}
    d_last = json.loads(CHECK_D.read_text())["poses"][-1]["gt"]
    rows = []
    for e in found:
        oid = prim_id(e["other"])
        box = objs[oid]["box"]
        row = {"sim_t": e["sim_t"], "body": e["body"].split("/")[-1], "object": oid, "impulse": e["impulse"],
               "points": e["points"], "min_separation_m": e["min_separation"]}
        ep = next((x for x in eps if x["t0"] - 1 <= e["sim_t"] <= x["t1"] + 1), None)
        chk = next((k for k, c in checks.items() if any(abs(c_e["sim_t"] - e["sim_t"]) < 1e-3 for c_e in c["events"])), None)
        if ep:
            s = min(ep["samples"], key=lambda q: abs(q["sim_t"] - e["sim_t"]))
            near = [q for q in ep["samples"] if abs(q["sim_t"] - e["sim_t"]) <= 1.0]
            row.update({"context": ep["name"], "pose_source": "episode truth sample", "dt_s": round(s["sim_t"] - e["sim_t"], 3),
                        "truth_clearance_m": round(clearance(s["x"], s["y"], s["yaw"], box), 3),
                        "speed_mps": round(max(abs(q.get("v") or 0) for q in near), 3) if near else None})
        elif chk:
            g = checks[chk]["at_event"]["gt"]
            row.update({"context": chk, "pose_source": "check truth at event",
                        "truth_clearance_m": round(clearance(g["x"], g["y"], g["yaw"], box), 3),
                        "speed_mps": checks[chk]["drive_mps"], "stopped_by_wall": True})
        else:
            row.update({"context": "idle (after round 6 check d)", "pose_source": "last known truth (check d, 199 s)",
                        "truth_clearance_m": round(clearance(d_last["x"], d_last["y"], d_last["yaw"], box), 3),
                        "speed_mps": None})
        rows.append(row)
    a.out.write_text(json.dumps({"label": "事後分析; contact events (found) of rounds 6/7", "rows": rows}, indent=1) + "\n")
    for r in rows:
        print(f"{r['sim_t']:>9} {r['context'][:40]:<40} {r['body']:<18} {r['object'][:30]:<30} imp={r['impulse']} "
              f"sep={r['min_separation_m']} clr={r['truth_clearance_m']} v={r.get('speed_mps')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
