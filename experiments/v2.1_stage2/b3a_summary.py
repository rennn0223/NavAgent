"""B-3a: predictions next to measurements, per model and prefix-caching setting. Stdlib only.

Reads bench_<tag>.json (bench_llm.py), vllm_<tag>.log (docker logs of the test server: weight memory, KV cache)
and resources_<tag>.jsonl (resmon during the bench), plus the two prediction files.

    python3 experiments/v2.1_stage2/b3a_summary.py --dir <runs/b3a> --json out.json --md out.md
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAGS = [("q35_4b", "Qwen3.5-4B (FP8 at load)"), ("q35_27b", "Qwen3.5-27B-FP8"), ("qwen4", "Qwen4-35B-A3B-FP8")]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def from_log(path: Path) -> dict:
    if not path.exists():
        return {}
    txt = ANSI.sub("", path.read_text(errors="replace"))
    out = {}
    m = re.search(r"Model loading took ([0-9.]+) GiB memory", txt)
    out["weights_GiB"] = float(m.group(1)) if m else None
    m = re.search(r"GPU KV cache size: ([0-9,]+) tokens", txt)
    out["kv_tokens"] = int(m.group(1).replace(",", "")) if m else None
    m = re.search(r"reserved ([0-9.]+) GiB memory for KV Cache", txt)
    out["kv_GiB"] = float(m.group(1)) if m else None
    m = re.search(r"Setting attention block size to ([0-9]+) tokens", txt)
    out["block_tokens"] = int(m.group(1)) if m else None
    m = re.search(r"Initializing a V1 LLM engine \(v([^)]+)\)", txt)
    out["vllm"] = m.group(1) if m else None
    m = re.search(r"snapshots/([0-9a-f]{40})", txt)
    out["revision"] = m.group(1) if m else None
    return out


def from_res(path: Path) -> dict:
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    gpu = [r["gpu_util_pct"] for r in rows if r.get("gpu_util_pct") is not None]
    vmem = [r["procs"].get("vllm", {}).get("gpu_mb") for r in rows if r.get("procs")]
    vrss = [r["procs"].get("vllm", {}).get("rss_mb") for r in rows if r.get("procs")]
    others = sorted({k for r in rows for k, v in (r.get("procs") or {}).items() if v.get("pids")})
    return {"gpu_util_median": st.median(gpu) if gpu else None, "vllm_gpu_mb_max": max((v for v in vmem if v), default=None),
            "vllm_rss_mb_max": max((v for v in vrss if v), default=None), "mem_used_mb_max": max(r["mem_used_mb"] for r in rows),
            "process_groups": others}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--json", required=True, type=Path)
    ap.add_argument("--md", required=True, type=Path)
    a = ap.parse_args(argv)
    p1 = json.loads((HERE / "predictions_v1_nominal.json").read_text())["models"]
    p2 = json.loads((HERE / "predictions_v2_calibrated_4b.json").read_text())["models"]
    out = {}
    for tag, name in TAGS:
        for f in sorted(a.dir.glob(f"bench_{tag}_pc_*.json")):
            t = f.stem.removeprefix("bench_")
            pc = "pc_on" if "_pc_on" in t else "pc_off"
            b = json.loads(f.read_text())
            s = b["meta"]["summary"]
            out[t] = {"model": name, "prefix_caching": pc == "pc_on", "warmup_passes": b["meta"].get("warmup_passes", 0),
                      "summary": s, "log": from_log(a.dir / f"vllm_{t}.log"),
                      "resources": from_res(a.dir / f"resources_{t}.jsonl"), "served": b["meta"]["served"],
                      "gpu_apps_start": b["meta"]["gpu_apps_start"],
                      "cache_config": (b["meta"].get("metrics_start") or {}).get("cache_config"),
                      "pred_nominal": {k: p1[name][k] for k in ("nominal_decode_tok_s", "pred_weights_GiB", "bytes_per_token_GB")},
                      "pred_calibrated": {k: p2[name].get(k) for k in ("calibrated_decode_tok_s", "calibrated_ttft_s")}}
    a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    md = ["| config | weights GiB (pred / meas) | decode tok/s: nominal / 4B-calibrated / measured | TTFT s: calibrated / first / repeat | "
          "completion s (median) | out tokens | prefix hit | served |", "|---|---|---|---|---|---|---|---|"]
    for t, r in out.items():
        s, lg = r["summary"], r["log"]
        pc = s.get("prefix_cache") or {}
        served = ", ".join(f"{k}×{v}" for k, v in r["served"]["replay"]["served"].items())
        md.append(f"| {t} (warm-up {r['warmup_passes']}) | {r['pred_nominal']['pred_weights_GiB']} / {lg.get('weights_GiB')} | "
                  f"{r['pred_nominal']['nominal_decode_tok_s']} / {r['pred_calibrated']['calibrated_decode_tok_s']} / "
                  f"**{s['probe']['decode_tok_s']}** | {r['pred_calibrated']['calibrated_ttft_s']} / {s['first']['ttft_s']} / "
                  f"{s['repeat']['ttft_s']} | {s['first']['total_s']} | {s['first']['completion_tokens']} | "
                  f"{pc.get('hit_rate')} | {served} |")
    md.append("")
    md.append("| config | TTFT by decision type (first round): find / go_to / wait / done | completion s: find / go_to / wait / done |")
    md.append("|---|---|---|")
    for t, r in out.items():
        bt = r["summary"]["first"]["by_tool"]
        md.append(f"| {t} | " + " / ".join(str(bt.get(k, {}).get("ttft_s")) for k in ("find", "go_to", "wait", "done")) + " | "
                  + " / ".join(str(bt.get(k, {}).get("total_s")) for k in ("find", "go_to", "wait", "done")) + " |")
    md.append("")
    md.append("| config | KV GiB | KV tokens | block tokens | vLLM GPU MiB (max) | vLLM RSS MiB (max) | system mem used MiB (max) | GPU util median % | other process groups |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    for t, r in out.items():
        lg, rs = r["log"], r["resources"]
        md.append(f"| {t} | {lg.get('kv_GiB')} | {lg.get('kv_tokens')} | {lg.get('block_tokens')} | {rs.get('vllm_gpu_mb_max')} | "
                  f"{rs.get('vllm_rss_mb_max')} | {rs.get('mem_used_mb_max')} | {rs.get('gpu_util_median')} | "
                  f"{', '.join(x for x in rs.get('process_groups', []) if x != 'vllm')} |")
    a.md.write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
