"""Per-run check for run_v23.sh (stdlib; PROPOSAL_v2.3 §f, round 4). Exit 1 with reasons on any failure.

    python3 experiments/v2.3/check_run.py RUN_DIR GROUP L PART      PART: m1 | nk
Env: EXPECT_FP (Nav2 running-parameter fingerprint to require), CONTACTS=1 (contacts must be on),
     EXPECT_ENV=1.5 (environment version and a 360 deg scan in the manifest; round 5, v1.5 from round 7),
     EXPECT_APPROACH=path-binned:2 (manifest "approach" sort and retry; round 11, P2 + retry 2 for E3 and the formal round).
"""
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
WANT = {"S0": ("S0", "current"), "S1-v2.2": ("S1", "instruction"), "S1g-v2.2": ("S1g", "instruction")}
N_EPISODES = {"m1": 5, "nk": 4}   # nk: tasks_nk.json 0.3.0, N2 retired (user decision 2026-12-15 round 11)
M1_TASKS = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3", "info-desk"}


def problems(run: Path, group: str, L: float, part: str, env=os.environ) -> list[str]:
    from navagent.agent import SYSTEM_M1N, TOOLSET_VERSION
    out = []
    m = json.loads((run / "manifest.json").read_text())
    a = m["agent"]
    if (a.get("strategy"), a.get("find_ref", "current")) != WANT[group]:
        out.append(f"flags {a.get('strategy')}/{a.get('find_ref')} != {group}")
    if a.get("arrival_poll") is not True:
        out.append("arrival_poll off")
    want_v = TOOLSET_VERSION["m1n"]   # 0.3.0 since round 5 (prompt example); E2 and v2.3 runs use the current prompt
    if (a.get("toolset"), a.get("toolset_name"), a.get("version")) != ("m1n", "m1n", want_v):
        out.append(f"toolset {a.get('toolset')}/{a.get('toolset_name')}/{a.get('version')} != m1n/{want_v}")
    if a.get("prompt_sha256") != hashlib.sha256(SYSTEM_M1N.encode()).hexdigest():
        out.append("prompt sha != SYSTEM_M1N")
    if (a["llm"].get("latency_control") or {}).get("target_s") != L:   # absent: reported, no KeyError (round 15)
        out.append("target latency")
    if m["git_state"]["dirty"] is not False:
        out.append("dirty tree")
    if m["memory"].get("version") != "v2.1":
        out.append("memory version")
    if (m.get("reset_mode") or {}).get("mode") != "converge-sim":
        out.append("reset mode")
    if "unstick" not in m:
        out.append("unstick off")
    fp = (m.get("nav2_params_running") or {}).get("fingerprint")
    if not fp:
        out.append("no nav2_params_running fingerprint")
    elif env.get("EXPECT_FP") and fp != env["EXPECT_FP"]:
        out.append(f"nav2 running params changed: {fp[:12]} != {env['EXPECT_FP'][:12]}")
    if env.get("CONTACTS") == "1" and "contacts" not in m:
        out.append("contacts off")
    if env.get("EXPECT_ENV"):   # environment v1.4 runs (round 5): version and 360 deg scan in the manifest
        e = m.get("environment") or {}
        if e.get("version") != env["EXPECT_ENV"]:
            out.append(f"environment {e.get('version')} != {env['EXPECT_ENV']}")
        if (e.get("scan_sector_deg") or 0) < 359:
            out.append(f"scan sector {e.get('scan_sector_deg')} deg")
    if env.get("EXPECT_APPROACH"):
        ap = m.get("approach") or {}
        got = f"{ap.get('sort', 'ring')}:{ap.get('retry', 0)}"
        if got != env["EXPECT_APPROACH"]:
            out.append(f"approach {got} != {env['EXPECT_APPROACH']}")
    s = json.loads((run / "summary.json").read_text())
    if s.get("stopped_by_health_check"):
        out.append(f"stopped: {s['stopped_by_health_check']}")
    eps = sorted(run.glob("*_t0.jsonl"))
    if len(eps) != N_EPISODES[part]:
        out.append(f"{len(eps)} episode logs, want {N_EPISODES[part]}")
    for f in eps:
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        last = ev[-1] if ev else {}
        if last.get("event") != "summary":
            out.append(f"{f.name}: no summary")
            continue
        if last["status"] in ("LLM_ERROR", "CONTRACT_ERROR"):
            out.append(f"{f.name}: {last['status']}")
        st = next((e for e in ev if e["event"] == "start"), {})
        if "est_pose_err_m" not in st or not st.get("isaac_sim", {}).get("ok"):
            out.append(f"{f.name}: start event incomplete")
        tid = st.get("task", {}).get("id")
        if part == "m1" and tid not in M1_TASKS:
            out.append(f"{f.name}: task {tid} not in the m1 part")
        if part == "nk" and last.get("scoring") != "answer_id":
            out.append(f"{f.name}: not scored by answer id")
        if part == "m1" and "scoring" in last:
            out.append(f"{f.name}: m1 task scored by answer id")
        if any(e["event"] == "goal" for e in ev) and not any(e["event"] == "unstick" for e in ev):
            out.append(f"{f.name}: goals sent but no unstick record")
        if not any(e["event"] == "samples" and e["samples"] and "yaw" in e["samples"][0] for e in ev):
            out.append(f"{f.name}: samples without true yaw")
    served = s.get("llm_served") or {}
    if served.get("mismatch"):
        out.append(f"served-model mismatch {served}")
    return out


if __name__ == "__main__":
    p = problems(Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]), sys.argv[4])
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
