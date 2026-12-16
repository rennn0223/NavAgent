#!/usr/bin/env python3
"""Checks a-f after an automatic recovery in the v2.3 formal round (user pre-approval 2026-12-15 round 11).
Runs the same scripts as the manual restarts (check_a.py, post_restart_checks.py c / d / snap, compare_snaps.py) and
judges them automatically; exit 0 only if every check is normal:
  a: 360 deg scan, no rear returns, amcl subscribed, running-parameter fingerprint == EXPECT (v1.7 ce917dcd...);
  b: collider census written by the restarted simulator (contacts_census.json);
  c: >= 1 contact event on the wall bump;  d: both poses have scan beams and voxel columns in the box;
  e/f: global costmap lethal Jaccard >= 0.95 for every patch against the v1.7 reference snapshot.
    /usr/bin/python3 experiments/v2.3/recovery_checks.py IO_DIR OUT_DIR
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import os
# Defaults: v1.7 (the v2.3 formal round). The v2.4 ablation nights (environment v1.8, round 16) set
# RECOVERY_EXPECT_FP / RECOVERY_REF_SNAP; unset, nothing changes.
EXPECT = os.environ.get("RECOVERY_EXPECT_FP", "ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba")
REF_SNAP = Path(os.environ.get("RECOVERY_REF_SNAP", str(ROOT / "experiments/v2.3/env_v1.7/check_snap.json")))


def judge(out: Path, io: Path) -> list[str]:
    bad = []
    a = json.loads((out / "check_a.json").read_text())
    if not a.get("ok") or a.get("fingerprint") != EXPECT:
        bad.append(f"a: ok={a.get('ok')} fp={str(a.get('fingerprint'))[:12]}")
    cen = json.loads((io / "contacts_census.json").read_text()) if (io / "contacts_census.json").exists() else {}
    if not cen.get("objects"):
        bad.append("b: no collider census")
    c = json.loads((out / "check_c.json").read_text())
    if not c.get("n_events"):
        bad.append("c: no contact event")
    for p in json.loads((out / "check_d.json").read_text())["poses"]:
        if not p["scan_beams_ending_in_box"] or not p["voxel_marked_cols_in_box"]:
            bad.append(f"d: {p['name']} empty")
    ef = json.loads((out / "compare_ef.json").read_text())
    for k, v in ef.items():
        if isinstance(v, dict) and "global" in v and v["global"]["lethal_jaccard"] < 0.95:
            bad.append(f"e/f: {k} global Jaccard {v['global']['lethal_jaccard']}")
    return bad


def main() -> int:
    io, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    py = "/usr/bin/python3"
    steps = [[py, str(ROOT / "experiments/v2.3/env_v1.5_r10/check_a.py"), "--out", str(out / "check_a.json"),
              "--params-out", str(out / "nav2_params.json"), "--expect-fp", EXPECT]]
    for c in ("c", "d", "snap"):
        steps.append([py, str(ROOT / "experiments/v2.3/env_v1.4/post_restart_checks.py"), "--io", str(io), c,
                      "--out", str(out / f"check_{c}.json")])
    steps.append([py, str(ROOT / "experiments/v2.3/env_v1.5/compare_snaps.py"), str(REF_SNAP), str(out / "check_snap.json"),
                  str(ROOT / "navagent/config/maps/office_v1.3.png"), "--out", str(out / "compare_ef.json")])
    for s in steps:
        r = subprocess.run(s, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
        if r.returncode != 0:
            print(f"CHECK STEP FAILED: {Path(s[1]).name} {s[-3:]} rc={r.returncode}")
            return 1
    bad = judge(out, io)
    for b in bad:
        print("CHECK:", b)
    print("RECOVERY CHECKS", "OK" if not bad else "ABNORMAL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
