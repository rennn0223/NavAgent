"""Per-run infrastructure check for run_v22.sh (stdlib). Exit 1 with a reason on any failure."""
import json
import sys
from pathlib import Path

WANT = {"S0": ("S0", "current"), "S1-old": ("S1", "current"), "S1-v2.2": ("S1", "instruction"),
        "S1g-v2.2": ("S1g", "instruction")}


def problems(run: Path, group: str, L: float) -> list[str]:
    out = []
    m = json.loads((run / "manifest.json").read_text())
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
