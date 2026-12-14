"""Per-run infrastructure check for run_v22.sh (stdlib). Exit 1 with a reason on any failure."""
import json
import os
import sys
from pathlib import Path

WANT = {"S0": ("S0", "current"), "S1-old": ("S1", "current"), "S1-v2.2": ("S1", "instruction"),
        "S1g-v2.2": ("S1g", "instruction")}


def problems(run: Path, group: str, L: float, env=None) -> list[str]:
    """env (default os.environ), all optional, for the v1.4 E1 baseline (round 5): EXPECT_FP (running Nav2
    fingerprint), CONTACTS=1 (contacts on), EXPECT_ENV (environment version + 360 deg scan). Unset: v2.2 checks only."""
    env = os.environ if env is None else env
    out = []
    m = json.loads((run / "manifest.json").read_text())
    fp = (m.get("nav2_params_running") or {}).get("fingerprint")
    if env.get("EXPECT_FP") and fp != env["EXPECT_FP"]:
        out.append(f"nav2 running params {str(fp)[:12]} != {env['EXPECT_FP'][:12]}")
    if env.get("CONTACTS") == "1" and "contacts" not in m:
        out.append("contacts off")
    if env.get("EXPECT_ENV"):   # environment v1.4 runs (round 5): version and 360 deg scan in the manifest
        e = m.get("environment") or {}
        if e.get("version") != env["EXPECT_ENV"]:
            out.append(f"environment {e.get('version')} != {env['EXPECT_ENV']}")
        if (e.get("scan_sector_deg") or 0) < 359:
            out.append(f"scan sector {e.get('scan_sector_deg')} deg")
    a = m["agent"]
    if (a.get("strategy"), a.get("find_ref")) != WANT[group] or a.get("arrival_poll") is not True:
        out.append(f"flags {a.get('strategy')}/{a.get('find_ref')}/{a.get('arrival_poll')} != {group}")
    if a["llm"]["latency_control"]["target_s"] != L:
        out.append("target latency")
    if m["git_state"]["dirty"] is not False or m["memory"].get("version") != "v2.1" or \
            (m.get("reset_mode") or {}).get("mode") != "converge":
        out.append("dirty tree / memory / reset mode")
    s = json.loads((run / "summary.json").read_text())
    if s.get("stopped_by_health_check"):
        out.append(f"stopped: {s['stopped_by_health_check']}")
    eps = sorted(run.glob("*_t0.jsonl"))
    if len(eps) != 5:
        out.append(f"{len(eps)} episode logs, want 5")
    for f in eps:
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        if ev[-1].get("event") != "summary":
            out.append(f"{f.name}: no summary")
        elif ev[-1]["status"] in ("LLM_ERROR", "CONTRACT_ERROR"):
            out.append(f"{f.name}: {ev[-1]['status']}")
        st = next((e for e in ev if e["event"] == "start"), {})
        if "est_pose_err_m" not in st or not st.get("isaac_sim", {}).get("ok"):
            out.append(f"{f.name}: start event incomplete")
    served = s.get("llm_served") or {}
    if served.get("mismatch"):
        out.append(f"served-model mismatch {served}")
    return out


if __name__ == "__main__":
    p = problems(Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]))
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
