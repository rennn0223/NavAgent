"""Per-run check and cell list for the round-19 night (user approval 2026-12-17). Stdlib.

Segments, in run order (a segment starts only if the previous one ended normally with fewer than two automatic
recoveries; chain_r19.sh):
  supp11  tasks_supp_v24.json 1.1.0: U1 x {A, xunstick, 0}, M1 x {A, Ainstr, xref}, L = 4, 3 reps -> 18
  ref     tasks_ref_v25.json 1.0.0 (FR2, FR3): {AS0, A, xref} x L {4, 8} x 3 reps -> 36
  si9     the 9 formal tasks (tasks_m1 five + tasks_nk four): {SIS1g, SIS0, A, AS0} x L {4, 8} x 3 reps -> 216
  real    as si9 without --target-latency (the 35B's own response time), 3 reps -> 108
Groups: check_v24.STAGES plus
  AS0   = A with strategy S0 (multi-turn, no move before the model; find_ref committed)
  SIS1g = A in --mode single-intent (si 1.0.1)
  SIS0  = AS0 in --mode single-intent
Cell order per repeat: the segment's (group, part, L) list rotated by the repeat (every cell takes a different
position across repeats). Dev checks (not counted): one episode per group (DEV_CELLS).

    python3 check_r19.py --cells SEG [--dev]          one line per cell: name group L part tasks only n
    python3 check_r19.py --args GROUP L               run_m1.py flags of a group (L = 'real': no latency control)
    python3 check_r19.py RUN_DIR GROUP L PART N [--dev]
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/v2.4/night")]
from check_v24 import FP_V18, M1_TASKS, NK_TASKS, STAGES  # noqa: E402

GROUPS = dict(STAGES)
GROUPS["AS0"] = ("v2.1", "m1n", "path-binned", 2, True, True, "S0", "committed")
GROUPS["SIS1g"] = STAGES["A"]
GROUPS["SIS0"] = GROUPS["AS0"]
SI_GROUPS = {"SIS1g", "SIS0"}
TASKS_M1 = "experiments/nav2_agent/tasks_m1.json"
TASKS_NK = "experiments/tasks/tasks_nk.json"
TASKS_SUPP = "experiments/tasks/tasks_supp_v24.json"
TASKS_REF = "experiments/tasks/tasks_ref_v25.json"
M1_ONLY = "sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"
SUPP_VERSION, REF_VERSION = "1.1.0", "1.0.0"
SEQ_TASKS = {"M1"}
REF_TASKS = {"FR2", "FR3"}
SI4 = ["SIS1g", "SIS0", "A", "AS0"]

# part -> (task file, --only, task ids)
PARTS = {
    "m1": (TASKS_M1, M1_ONLY, M1_TASKS),
    "nk": (TASKS_NK, "", NK_TASKS),
    "u1": (TASKS_SUPP, "U1", {"U1"}),
    "ms": (TASKS_SUPP, "M1", {"M1"}),
    "ref": (TASKS_REF, "", REF_TASKS),
}


def segment_cells(seg: str) -> list[tuple[str, str, str]]:
    """(group, L, part) of one repeat, before rotation."""
    if seg == "supp11":
        return [(g, "4", "u1") for g in ("A", "xunstick", "0")] + [(g, "4", "ms") for g in ("A", "Ainstr", "xref")]
    if seg == "ref":
        return [(g, L, "ref") for L in ("4", "8") for g in ("AS0", "A", "xref")]
    if seg == "si9":
        return [(g, L, p) for L in ("4", "8") for g in SI4 for p in ("m1", "nk")]
    if seg == "real":
        return [(g, "real", p) for g in SI4 for p in ("m1", "nk")]
    raise SystemExit(f"unknown segment {seg}")


# dev checks: one episode per group (group, L, part, only)
DEV_CELLS = {
    "supp11": [("A", "4", "ms", "M1"), ("Ainstr", "4", "ms", "M1"), ("xref", "4", "ms", "M1"),
               ("xunstick", "4", "u1", "U1"), ("0", "4", "u1", "U1")],
    "ref": [(g, "4", "ref", "FR3") for g in ("AS0", "A", "xref")],
    "si9": [(g, "4", "m1", "sofa-from-c2") for g in SI4],
    "real": [(g, "real", "m1", "sofa-from-c2") for g in SI4],
}
REPS = 3


def cells(seg: str, dev: bool = False) -> list[dict]:
    out = []
    if dev:
        for g, L, p, only in DEV_CELLS[seg]:
            out.append({"name": f"dev_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": PARTS[p][0],
                        "only": only, "n": 1})
        return out
    base = segment_cells(seg)
    for rep in range(1, REPS + 1):
        k = ((rep - 1) * len(base)) // REPS
        for g, L, p in base[k:] + base[:k]:
            f, only, ids = PARTS[p]
            out.append({"name": f"rep{rep}_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": f, "only": only,
                        "n": len(ids)})
    return out


def runner_args(group: str, L: str) -> str:
    mem, ts, sort, retry, unstick, poll, strat, ref = GROUPS[group]
    a = [f"--memory-version {mem}", "--score-memory v2.1", f"--toolset {ts}", f"--approach-sort {sort}",
         f"--approach-retry {retry}", f"--strategy {strat}", f"--find-ref {ref}",
         "--reset-mode converge-sim", "--contacts", "--trials 1"]
    if unstick:
        a.append("--unstick")
    if poll:
        a.append("--arrival-poll")
    if group in SI_GROUPS:
        a.append("--mode single-intent")
    if L != "real":
        a.append(f"--target-latency {float(L)}")
    return " ".join(a)


def problems(run: Path, group: str, L: str, part: str, n: int, dev: bool = False, env=os.environ) -> list[str]:
    from navagent.agent import SYSTEM, SYSTEM_M1N, SYSTEM_SI, TOOLSET_VERSION
    mem, ts, sort, retry, unstick, poll, strat, ref = GROUPS[group]
    out = []
    m = json.loads((run / "manifest.json").read_text())
    a = m["agent"]
    if (a.get("strategy"), a.get("find_ref", "current"), bool(a.get("arrival_poll", False))) != (strat, ref, poll):
        out.append(f"agent {a.get('strategy')}/{a.get('find_ref', 'current')}/poll={a.get('arrival_poll')} != {group}")
    if (a.get("toolset"), a.get("version")) != (ts, TOOLSET_VERSION[ts]):
        out.append(f"toolset {a.get('toolset')}/{a.get('version')} != {ts}")
    if a.get("prompt_sha256") != hashlib.sha256((SYSTEM_M1N if ts == "m1n" else SYSTEM).encode()).hexdigest():
        out.append("prompt sha")
    si = a.get("single_intent")
    if group in SI_GROUPS:
        if a.get("mode") != "single-intent" or not si or si.get("version") != TOOLSET_VERSION["si"] \
                or si.get("prompt_sha256") != hashlib.sha256(SYSTEM_SI.encode()).hexdigest():
            out.append("single-intent manifest")
    elif si or a.get("mode", "multi") != "multi":
        out.append("multi-turn group ran in single-intent mode")
    lc = (a["llm"].get("latency_control") or {}).get("target_s")
    if (L == "real" and lc is not None) or (L != "real" and lc != float(L)):
        out.append(f"target latency {lc} != {L}")
    if a["llm"].get("model") != "Qwen/Qwen4-35B-A3B-FP8" or ":8001" not in str(a["llm"].get("endpoint")):
        out.append("model/endpoint is not the 35B service")
    if m["git_state"]["dirty"] is not False:
        out.append("dirty tree")
    mm = m["memory"]
    if mm.get("version", "v1") != mem:
        out.append(f"memory {mm.get('version', 'v1')} != {mem}")
    if (mm.get("score_memory") or {}).get("version", mm.get("version", "v1")) != "v2.1":
        out.append("score memory != v2.1")
    ap = m.get("approach") or {}
    if (ap.get("sort", "ring"), ap.get("retry", 0)) != (sort, retry):
        out.append(f"approach {ap.get('sort', 'ring')}:{ap.get('retry', 0)} != {sort}:{retry}")
    if ("unstick" in m) != unstick:
        out.append(f"unstick {'on' if 'unstick' in m else 'off'} != {group}")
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
    tv = m.get("tasks_version")
    want_v = {"u1": SUPP_VERSION, "ms": SUPP_VERSION, "ref": REF_VERSION}.get(part)
    if want_v and tv != want_v:
        out.append(f"task file version {tv} != {want_v}")
    s = json.loads((run / "summary.json").read_text())
    if s.get("stopped_by_health_check"):
        out.append(f"stopped: {s['stopped_by_health_check']}")
    if (s.get("llm_served") or {}).get("mismatch"):
        out.append("served-model mismatch")
    eps = sorted(run.glob("*_t0.jsonl"))
    if len(eps) != n:
        out.append(f"{len(eps)} episode logs, want {n}")
    for f in eps:
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        last = ev[-1] if ev else {}
        if last.get("event") != "summary":
            out.append(f"{f.name}: no summary")
            continue
        if last["status"] == "LLM_ERROR":
            out.append(f"{f.name}: LLM_ERROR")
        tid = next((x for x in ev if x["event"] == "start"), {}).get("task", {}).get("id")
        if tid not in PARTS[part][2]:
            out.append(f"{f.name}: task {tid} not in part {part}")
        if part in ("nk", "ref") and last.get("scoring") != "answer_id":
            out.append(f"{f.name}: not scored by answer id")
        if tid in SEQ_TASKS and not last.get("sequence"):
            out.append(f"{f.name}: sequence task without sequence scoring")
        if unstick and any(x["event"] == "goal" for x in ev) and not any(x["event"] == "unstick" for x in ev):
            out.append(f"{f.name}: goals sent but no unstick record")
        if "contacts" not in last:
            out.append(f"{f.name}: no contact summary")
        if group in SI_GROUPS and not any(x["event"] == "si_intent" for x in ev) \
                and not any(x["event"] == "llm_error" for x in ev):
            out.append(f"{f.name}: single-intent group without si_intent record")
    return out


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if x != "--dev"]
    dev = "--dev" in sys.argv
    if args[0] == "--cells":
        for c in cells(args[1], dev):
            print(c["name"], c["group"], c["L"], c["part"], c["tasks"], c["only"] or "-", c["n"])
        sys.exit(0)
    if args[0] == "--args":
        print(runner_args(args[1], args[2]))
        sys.exit(0)
    p = problems(Path(args[0]), args[1], args[2], args[3], int(args[4]), dev)
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
