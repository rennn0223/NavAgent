"""Per-run check for the v2.4 ablation nights (round 16, user approval 2026-12-16; PROPOSAL_ablation.md §3). Stdlib.
Night 2 (anchor + 7 leave-one-out groups, 9 tasks) and night 3 (supplementary set tasks_supp_v24.json 1.0.0: the night-2
groups + stage 0, part "supp"; old-rule control group "Ainstr" = anchor with find_ref instruction, M1 and M3 only, part
"ctl") added in round 17 (user approval 2026-12-17; PREDICTIONS_v24.md night 2 / night 3).

Checks the manifest flags of one runner call against the stage it belongs to, the environment (v1.8 fingerprint,
360 deg scan, contacts, converge-sim reset, latency control L), the episode count and the end states. CONTRACT_ERROR
endings are outcomes (stage 0/1 use toolset m1); LLM_ERROR fails.

    python3 experiments/v2.4/night/check_v24.py RUN_DIR STAGE PART [--dev]
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
FP_V18 = "43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936"
L = 4.0
N_EPISODES = {"m1": 5, "nk": 4, "supp": 8, "ctl": 2}
M1_TASKS = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3", "info-desk"}
NK_TASKS = {"N1", "N3", "N4", "K1"}
SUPP_TASKS = {"F3b", "F5", "R1", "U1", "U2", "M1", "M3", "P1"}
CTL_TASKS = {"M1", "M3"}
SEQ_TASKS = {"M1", "M3"}
PART_TASKS = {"m1": M1_TASKS, "nk": NK_TASKS, "supp": SUPP_TASKS, "ctl": CTL_TASKS}

# stage -> (memory, toolset, approach sort, retry, unstick, arrival_poll, strategy, find_ref)
STAGES = {
    "0": ("v1", "m1", "ring", 0, False, False, "S0", "current"),
    "1": ("v2.1", "m1", "ring", 0, False, False, "S0", "current"),
    "2": ("v2.1", "m1n", "ring", 0, False, False, "S0", "current"),
    "3": ("v2.1", "m1n", "path-binned", 0, False, False, "S0", "current"),
    "4": ("v2.1", "m1n", "path-binned", 2, False, False, "S0", "current"),
    "5": ("v2.1", "m1n", "path-binned", 2, True, False, "S0", "current"),
    "6": ("v2.1", "m1n", "path-binned", 2, True, True, "S0", "current"),
    "7": ("v2.1", "m1n", "path-binned", 2, True, True, "S1", "current"),
    "8": ("v2.1", "m1n", "path-binned", 2, True, True, "S1", "committed"),
    "8g": ("v2.1", "m1n", "path-binned", 2, True, True, "S1g", "committed"),
    # night 2 / 3 (PROPOSAL_ablation.md §3): anchor A = 8g; each "x" group differs from A in exactly one flag
    "A": ("v2.1", "m1n", "path-binned", 2, True, True, "S1g", "committed"),
    "xfloor": ("v1", "m1n", "path-binned", 2, True, True, "S1g", "committed"),
    "xnear": ("v2.1", "m1", "path-binned", 2, True, True, "S1g", "committed"),
    "xP2": ("v2.1", "m1n", "ring", 2, True, True, "S1g", "committed"),
    "xretry": ("v2.1", "m1n", "path-binned", 0, True, True, "S1g", "committed"),
    "xunstick": ("v2.1", "m1n", "path-binned", 2, False, True, "S1g", "committed"),
    "xpoll": ("v2.1", "m1n", "path-binned", 2, True, False, "S1g", "committed"),
    "xref": ("v2.1", "m1n", "path-binned", 2, True, True, "S1g", "current"),
    # night 3 old-rule control (PREDICTIONS_v24.md C4): anchor with find_ref instruction, M1 and M3 only
    "Ainstr": ("v2.1", "m1n", "path-binned", 2, True, True, "S1g", "instruction"),
}


def runner_args(stage: str) -> str:
    """The run_m1.py flags of one stage (run_v24.sh takes them from here)."""
    mem, ts, sort, retry, unstick, poll, strat, ref = STAGES[stage]
    a = [f"--memory-version {mem}", "--score-memory v2.1", f"--toolset {ts}", f"--approach-sort {sort}",
         f"--approach-retry {retry}", f"--strategy {strat}", f"--find-ref {ref}"]
    if unstick:
        a.append("--unstick")
    if poll:
        a.append("--arrival-poll")
    return " ".join(a)


def problems(run: Path, stage: str, part: str, dev: bool = False, env=os.environ) -> list[str]:
    from navagent.agent import SYSTEM, SYSTEM_M1N, TOOLSET_VERSION
    mem, ts, sort, retry, unstick, poll, strat, ref = STAGES[stage]
    out = []
    m = json.loads((run / "manifest.json").read_text())
    a = m["agent"]
    if (a.get("strategy"), a.get("find_ref", "current"), bool(a.get("arrival_poll", False))) != (strat, ref, poll):
        out.append(f"agent {a.get('strategy')}/{a.get('find_ref', 'current')}/poll={a.get('arrival_poll')} != stage {stage}")
    if (a.get("toolset"), a.get("version")) != (ts, TOOLSET_VERSION[ts]):
        out.append(f"toolset {a.get('toolset')}/{a.get('version')} != {ts}")
    want_prompt = SYSTEM_M1N if ts == "m1n" else SYSTEM
    if a.get("prompt_sha256") != hashlib.sha256(want_prompt.encode()).hexdigest():
        out.append("prompt sha")
    if (a["llm"].get("latency_control") or {}).get("target_s") != L:
        out.append("target latency")
    if a["llm"].get("model") != "Qwen/Qwen4-35B-A3B-FP8" or ":8001" not in str(a["llm"].get("endpoint")):
        out.append("model/endpoint is not the 35B service")
    if m["git_state"]["dirty"] is not False:
        out.append("dirty tree")
    mm = m["memory"]
    got_mem = mm.get("version", "v1")
    if got_mem != mem:
        out.append(f"memory {got_mem} != {mem}")
    score = (mm.get("score_memory") or {}).get("version", got_mem)
    if score != "v2.1":
        out.append(f"score memory {score} != v2.1")
    ap = m.get("approach") or {}
    if (ap.get("sort", "ring"), ap.get("retry", 0)) != (sort, retry):
        out.append(f"approach {ap.get('sort', 'ring')}:{ap.get('retry', 0)} != {sort}:{retry}")
    if ("unstick" in m) != unstick:
        out.append(f"unstick {'on' if 'unstick' in m else 'off'} != stage {stage}")
    if (m.get("reset_mode") or {}).get("mode") != "converge-sim":
        out.append("reset mode")
    if "contacts" not in m:
        out.append("contacts off")
    fp = (m.get("nav2_params_running") or {}).get("fingerprint")
    if fp != env.get("EXPECT_FP", FP_V18):
        out.append(f"nav2 running params {str(fp)[:12]} != v1.8")
    e = m.get("environment") or {}
    if e.get("version") != "1.8" or (e.get("scan_sector_deg") or 0) < 359:
        out.append(f"environment {e.get('version')} / scan {e.get('scan_sector_deg')}")
    s = json.loads((run / "summary.json").read_text())
    if s.get("stopped_by_health_check"):
        out.append(f"stopped: {s['stopped_by_health_check']}")
    if (s.get("llm_served") or {}).get("mismatch"):
        out.append("served-model mismatch")
    eps = sorted(run.glob("*_t0.jsonl"))
    if not dev and len(eps) != N_EPISODES[part]:
        out.append(f"{len(eps)} episode logs, want {N_EPISODES[part]}")
    for f in eps:
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        last = ev[-1] if ev else {}
        if last.get("event") != "summary":
            out.append(f"{f.name}: no summary")
            continue
        if last["status"] == "LLM_ERROR":
            out.append(f"{f.name}: LLM_ERROR")
        st = next((x for x in ev if x["event"] == "start"), {})
        tid = st.get("task", {}).get("id")
        if tid not in PART_TASKS[part]:
            out.append(f"{f.name}: task {tid} not in part {part}")
        if part == "nk" and last.get("scoring") != "answer_id":
            out.append(f"{f.name}: not scored by answer id")
        if tid in SEQ_TASKS and part in ("supp", "ctl") and not last.get("sequence"):
            out.append(f"{f.name}: sequence task without sequence scoring")
        if unstick and any(x["event"] == "goal" for x in ev) and not any(x["event"] == "unstick" for x in ev):
            out.append(f"{f.name}: goals sent but no unstick record")
        if "contacts" not in last:
            out.append(f"{f.name}: no contact summary")
    return out


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if x != "--dev"]
    if args and args[0] == "--args":
        print(runner_args(args[1]))
        sys.exit(0)
    p = problems(Path(args[0]), args[1], args[2], dev="--dev" in sys.argv)
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
