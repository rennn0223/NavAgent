"""Gate 1 contract screen on the expanded first-turn prompt set (experiments/gate1/prompts_v0.json, frozen by SHA-256
in PROMPTS.sha256 before running). Same procedure and threshold as experiments/v2.1_stage3/screen_contract.py
(MODEL_PREDICTION.md gate 1): each prompt sent `repeats` times with the agent's sampling (thinking off, JSON mode,
max_tokens 512, streaming); every reply checked with the agent's own parser and the prompt's tool set (M1 or M3).
Episode-level contract-error rate = share of prompts whose replies contain >= 3 CONSECUTIVE invalid replies,
reported with a Wilson 95% CI over prompts. Reply text and reasoning are never stored or printed.

    python3 experiments/gate1/screen.py --model <served model> --prompts experiments/gate1/prompts_v0.json --out DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage3"))
from navagent.agent import TOOLS, TOOLS_M3, ContractError, parse_reply  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient, LLMError  # noqa: E402
from screen_contract import RUN, THRESHOLD, has_run  # noqa: E402


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0.0, c - h), 4), round(min(1.0, c + h), 4))


def summarise(rows: list[dict]) -> dict:
    ids = list(dict.fromkeys(r["id"] for r in rows))
    flagged = [i for i in ids if has_run([not r["valid"] for r in rows if r["id"] == i], RUN)]
    errs: dict[str, int] = {}
    for r in rows:
        if r["error"]:
            errs[r["error"]] = errs.get(r["error"], 0) + 1
    n, k = len(ids), len(flagged)
    return {"prompts": n, "replies": len(rows), "invalid_replies": sum(not r["valid"] for r in rows),
            "prompts_with_3_consecutive_invalid": k, "episode_error_rate": round(k / n, 4) if n else None,
            "wilson95": wilson(k, n), "flagged": flagged, "errors": errs,
            "gate1_pass_point": (k / n) <= THRESHOLD if n else None}


def timing(meta: dict) -> dict:
    """Per-reply latency and token counts (round 14: latency distribution and tok/s for the 4B Gate 1). Numbers only;
    no reply text."""
    u = meta.get("usage") or {}
    out = {"latency_s": meta.get("latency_s"), "ttft_s": meta.get("ttft_s"), "finish_reason": meta.get("finish_reason"),
           "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens")}
    lat, ttft, n = out["latency_s"], out["ttft_s"], out["completion_tokens"]
    out["decode_tok_s"] = round((n - 1) / (lat - ttft), 2) if (lat and ttft is not None and n and n > 1 and lat > ttft) else None
    return out


def timing_summary(rows: list[dict]) -> dict:
    def q(xs: list[float]) -> dict | None:
        xs = sorted(x for x in xs if x is not None)
        if not xs:
            return None
        def pct(p):
            return round(xs[min(len(xs) - 1, int(p * (len(xs) - 1) + 0.5))], 3)
        return {"n": len(xs), "min": xs[0], "p10": pct(0.1), "p50": pct(0.5), "p90": pct(0.9), "p99": pct(0.99),
                "max": xs[-1]}
    return {k: q([r.get(k) for r in rows]) for k in ("latency_s", "ttft_s", "completion_tokens", "decode_tok_s")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompts", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--repeats", type=int, default=5)
    a = ap.parse_args(argv)
    raw = a.prompts.read_bytes()
    ps = json.loads(raw)["prompts"]
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    rows = []
    for p in ps:
        tools = TOOLS_M3 if p["toolset"] == "m3" else TOOLS   # m1 and m1n share the M1 tool set
        for k in range(a.repeats):
            try:
                content, meta = client.chat(p["messages"])
                try:
                    parse_reply(content, tools)
                    err = None
                except ContractError as exc:
                    err = str(exc)
            except LLMError as exc:
                err, meta = f"llm_error:{exc.code}", {}
            rows.append({"id": p["id"], "rep": k, "valid": err is None, "error": err, "model_served": meta.get("model_served"),
                         **timing(meta)})
    out = {"model": a.model, "prompts_file": str(a.prompts), "prompts_sha256": hashlib.sha256(raw).hexdigest(),
           "client": client.manifest(), "served": client.served_summary(), "repeats": a.repeats, "threshold": THRESHOLD,
           "finished": time.time(), "summary": summarise(rows), "timing": timing_summary(rows)}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"screen_gate1_{a.prompts.stem.removeprefix('prompts_')}.json").write_text(json.dumps({**out, "rows": rows}, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
