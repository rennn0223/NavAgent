"""B-3a: LLM-only replay benchmark (no simulator task). Stdlib + navagent.llm.

Protocol (PREDICTIONS.md):
  - warm-up: 2 requests with an unrelated prompt (not recorded)
  - replay: the rebuilt v1.2 requests (build_replay.py), in order, 3 rounds; round 0 = first, 1-2 = repeats
  - decode probe: one prompt, ignore_eos, 256 tokens, 5 times (pure decode speed)
Per request: TTFT, completion time, completion tokens, decode tok/s = (n-1)/(t_done - t_first), served model.
The reply text is not stored (only its length), reasoning is never read (navagent.llm).

    python3 experiments/v2.1_stage2/bench_llm.py --replay replay.json --model <name> --tag <tag> --out <dir>
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.llm import DEFAULT_ENDPOINT, DEFAULT_SAMPLING, ChatClient, LLMError  # noqa: E402

WARMUP = [{"role": "user", "content": "Reply with the JSON object {\"ok\": true}."}]
PROBE = [{"role": "user", "content": "Write a long, detailed description of an office building, room by room."}]


def run_one(client: ChatClient, messages) -> dict:
    t0 = time.time()
    try:
        _, meta = client.chat(messages)
    except LLMError as exc:
        return {"error": exc.code, "wall_s": round(time.time() - t0, 3)}
    u = meta.get("usage") or {}
    n = u.get("completion_tokens")
    dec = meta["t_done"] - meta["t_first_token"] if meta.get("t_first_token") else None
    return {"ttft_s": meta.get("ttft_s"), "total_s": meta["latency_s"], "prompt_tokens": u.get("prompt_tokens"),
            "completion_tokens": n, "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "decode_tok_s": round((n - 1) / dec, 2) if n and n > 1 and dec and dec > 0 else None,
            "finish_reason": meta.get("finish_reason"), "model_served": meta.get("model_served")}


def gpu_apps() -> list[str]:
    try:
        return subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return []


def metrics(endpoint: str) -> dict:
    """Prefix-cache counters and the cache config (block size = cache-hit alignment) from vLLM /metrics."""
    import re
    import urllib.request
    base = endpoint.rstrip("/").removesuffix("/v1")
    try:
        txt = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + "/metrics", timeout=10).read().decode()
    except OSError:
        return {}
    out = {}
    for key in ("prefix_cache_queries_total", "prefix_cache_hits_total"):
        m = re.search(r"^vllm:" + key + r"\{[^}]*\} ([0-9.e+]+)", txt, re.M)
        out[key] = float(m.group(1)) if m else None
    m = re.search(r"^vllm:cache_config_info\{([^}]*)\}", txt, re.M)
    if m:
        kv = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        out["cache_config"] = {k: kv.get(k) for k in ("enable_prefix_caching", "block_size", "cache_hit_alignment_tokens",
                                                     "mamba_block_size", "cache_dtype", "kv_cache_size_tokens",
                                                     "kv_cache_memory_bytes", "mamba_ssm_cache_dtype")}
    return out


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 4) if xs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", required=True, type=Path)
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--warmup-passes", type=int, default=0,
                    help="full replay passes run first and not recorded (Qwen4 needs ~2 after a restart; see REPORT)")
    ap.add_argument("--probe-n", type=int, default=5)
    ap.add_argument("--probe-tokens", type=int, default=256)
    a = ap.parse_args(argv)
    reqs = json.loads(a.replay.read_text())["requests"]
    a.out.mkdir(parents=True, exist_ok=True)
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    probe = ChatClient(a.endpoint, a.model, sampling=dict(DEFAULT_SAMPLING, ignore_eos=True), stream=True,
                       max_tokens=a.probe_tokens, json_mode=False, timeout_s=300)
    meta = {"tag": a.tag, "model": a.model, "endpoint": a.endpoint, "started": time.time(), "gpu_apps_start": gpu_apps(),
            "client": client.manifest(), "probe_client": probe.manifest(), "requests": len(reqs), "rounds": a.rounds}
    rows = []
    for _ in range(2):
        run_one(client, WARMUP)
    for _ in range(a.warmup_passes):
        for r in reqs:
            run_one(client, r["messages"])
        run_one(probe, PROBE)
    meta["warmup_passes"] = a.warmup_passes
    meta["metrics_start"] = metrics(a.endpoint)   # after warm-up: the counters cover only the recorded requests
    for rnd in range(a.rounds):
        for i, r in enumerate(reqs):
            rows.append({"kind": "replay", "round": rnd, "i": i, "tool": r["tool"], "episode": r["episode"],
                         "turn": r["turn"], "condition": r["condition"], **run_one(client, r["messages"])})
    for k in range(a.probe_n):
        rows.append({"kind": "probe", "round": k, **run_one(probe, PROBE)})
    meta["gpu_apps_end"] = gpu_apps()
    meta["metrics_end"] = metrics(a.endpoint)
    meta["finished"] = time.time()
    meta["served"] = {"replay": client.served_summary(), "probe": probe.served_summary()}
    rep = [r for r in rows if r["kind"] == "replay" and "error" not in r]
    summ = {"errors": sum("error" in r for r in rows)}
    for name, sel in (("first", [r for r in rep if r["round"] == 0]), ("repeat", [r for r in rep if r["round"] > 0])):
        summ[name] = {k: med([r[k] for r in sel]) for k in ("ttft_s", "total_s", "decode_tok_s", "completion_tokens",
                                                            "prompt_tokens", "cached_tokens")}
        summ[name]["n"] = len(sel)
        summ[name]["by_tool"] = {t: {k: med([r[k] for r in sel if r["tool"] == t]) for k in ("ttft_s", "total_s")}
                                 for t in sorted({r["tool"] for r in sel})}
    pr = [r for r in rows if r["kind"] == "probe" and "error" not in r]
    summ["probe"] = {"decode_tok_s": med([r["decode_tok_s"] for r in pr]), "ttft_s": med([r["ttft_s"] for r in pr]),
                     "completion_tokens": med([r["completion_tokens"] for r in pr]), "n": len(pr),
                     "decode_tok_s_all": [r["decode_tok_s"] for r in pr]}
    m0, m1 = meta["metrics_start"], meta["metrics_end"]
    if m0.get("prefix_cache_queries_total") is not None and m1.get("prefix_cache_queries_total") is not None:
        q = m1["prefix_cache_queries_total"] - m0["prefix_cache_queries_total"]
        h = m1["prefix_cache_hits_total"] - m0["prefix_cache_hits_total"]
        summ["prefix_cache"] = {"queried_tokens": q, "hit_tokens": h, "hit_rate": round(h / q, 4) if q else None}
    meta["summary"] = summ
    (a.out / f"bench_{a.tag}.json").write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps({"tag": a.tag, **summ}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
