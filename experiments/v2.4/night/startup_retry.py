"""Startup-connection retry for the v2.4 nights (round 16, user decision 2026-12-16; PREDICTIONS_v24.errata.md E2).

A runner call may be restarted ONCE only when all hold:
  - it exited non-zero before its first episode: the cell has no episode log (*_t*.jsonl) and no manifest.json;
  - its run.log holds the wait_ready timeout (map / navigation action / TF not ready: "TimeoutError: not ready:");
  - the simulator and Nav2 are still running and the running Nav2 parameter fingerprint is still EXPECT_FP;
  - this cell has not been retried yet and the night has used fewer than MAX_NIGHT retries.
Any other failure keeps the original stop rules (run_v24.sh / night_supervisor.sh).

    python3 startup_retry.py decide CELL_DIR STATE_JSON CELL_NAME   -> prints one JSON line; exit 0 = retry, 1 = stop
`decide` records every decision (time, error line, infrastructure state) in STATE_JSON; on "retry" it also prints the
run note to merge into the retried cell's manifest (NAVAGENT_RUN_NOTE).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXPECT_FP = "43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936"
MAX_CELL, MAX_NIGHT = 1, 3
SIGNATURE = "TimeoutError: not ready:"


def eligible(cell: Path) -> tuple[bool, str]:
    """(True, error line) if the failed cell matches the startup-timeout pattern."""
    if any(cell.glob("*/*_t*.jsonl")) or any(cell.glob("*_t*.jsonl")):
        return False, "episode output present"
    if any(cell.glob("*/manifest.json")) or (cell / "manifest.json").exists():
        return False, "manifest present"
    try:
        log = (cell / "run.log").read_text(errors="replace")
    except OSError:
        return False, "no run.log"
    line = next((x.strip() for x in log.splitlines() if SIGNATURE in x), None)
    if line is None:
        return False, "not a startup-connection timeout"
    return True, line[:300]


def infra(expect_fp: str = EXPECT_FP) -> dict:
    if os.environ.get("STARTUP_RETRY_INFRA_JSON"):     # tests/test_v24_night.py only (no ROS in unit tests)
        return json.loads(os.environ["STARTUP_RETRY_INFRA_JSON"])
    up = lambda pat: subprocess.run(["pgrep", "-f", pat], capture_output=True).returncode == 0
    out = {"sim": up("scripts/navagent_sim.py"),
           "nav": up("component_container_isolated") and up("carter1_nav.launch.xml"), "fingerprint": None}
    if out["sim"] and out["nav"]:
        try:
            sys.path.insert(0, str(ROOT / "experiments/nav2_agent"))
            import rclpy
            import nav2_params
            rclpy.init()
            try:
                out["fingerprint"] = nav2_params.fingerprint(nav2_params.export())
            finally:
                rclpy.shutdown()
        except Exception as exc:          # recorded, and the retry is refused
            out["fingerprint_error"] = type(exc).__name__
    out["ok"] = out["sim"] and out["nav"] and out["fingerprint"] == expect_fp
    return out


def decide(cell: Path, state_path: Path, name: str, infra_fn=infra, now=None) -> dict:
    state = json.loads(state_path.read_text()) if state_path.exists() else {"total": 0, "cells": {}, "events": []}
    ok, err = eligible(cell)
    ev = {"time": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cell": name, "error": err}
    if not ok:
        ev["decision"] = "stop"
    elif state["cells"].get(name, 0) >= MAX_CELL:
        ev["decision"], ev["reason"] = "stop", "cell already retried once"
    elif state["total"] >= MAX_NIGHT:
        ev["decision"], ev["reason"] = "stop", f"night limit {MAX_NIGHT} reached"
    else:
        ev["infra"] = infra_fn()
        if not ev["infra"]["ok"]:
            ev["decision"], ev["reason"] = "stop", "simulator / Nav2 / fingerprint check failed"
        else:
            ev["decision"] = "retry"
            state["total"] += 1
            state["cells"][name] = state["cells"].get(name, 0) + 1
            ev["retry_no"] = state["total"]
    state["events"].append(ev)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n")
    return ev


def run_note(ev: dict, previous: str | None) -> str:
    """Manifest run note of the retried cell: the previous note (e.g. an automatic recovery) plus startup_retry."""
    note = {}
    if previous:
        try:
            note = json.loads(previous)
        except ValueError:
            note = {"previous_note": previous}
    note["startup_retry"] = {k: ev[k] for k in ("time", "error", "retry_no", "infra") if k in ev}
    return json.dumps(note, ensure_ascii=False)


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "decide":
        sys.exit(__doc__)
    e = decide(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    print(json.dumps(e, ensure_ascii=False))
    if e["decision"] == "retry":
        print("NOTE " + run_note(e, os.environ.get("NAVAGENT_RUN_NOTE")))
    sys.exit(0 if e["decision"] == "retry" else 1)
