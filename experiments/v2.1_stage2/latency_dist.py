"""Per-model LLM call latency distributions from B-3a, for sim-time latency control (run_m1 --target-latency-dist).

completion_s = total time of each replay request (send -> last token), simulator stopped, 47 real prompts x 3
rounds. Configs are the ones latency_impact.py projects (prefix caching on = the qwen4-vllm serving setting;
caching gives 0 hits, so on/off are the same).

    python3 experiments/v2.1_stage2/latency_dist.py
"""
import json
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "nav2_agent" / "runs" / "b3a"
CONFIGS = {"q35_4b": "q35_4b_pc_on", "qwen4": "qwen4_pc_on", "q35_27b": "q35_27b_pc_on"}

out = {"source": "B-3a replay, simulator stopped, completion time per request (s)", "models": {}}
for key, tag in CONFIGS.items():
    d = json.loads((RUNS / f"bench_{tag}.json").read_text())
    rows = [r for r in d["rows"] if r["kind"] == "replay"]
    xs = [r["total_s"] for r in rows]
    out["models"][key] = {"config": tag, "model": d["meta"]["model"], "n": len(xs),
                          "median_s": round(st.median(xs), 3), "min_s": min(xs), "max_s": max(xs),
                          "by_tool_median_s": {t: round(st.median(r["total_s"] for r in rows if r["tool"] == t), 3)
                                               for t in sorted({r["tool"] for r in rows})},
                          "completion_s": xs}
(HERE / "b3a_latency_dist.json").write_text(json.dumps(out, indent=1) + "\n")
for k, m in out["models"].items():
    print(k, m["n"], m["median_s"], m["min_s"], m["max_s"])
