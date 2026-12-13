"""Decision latency when VLM detection shares the same vLLM (user item 4, 2026-12-13). Simulator STOPPED. Stdlib.

On the real robot the DGX runs perception (VLM detection) and decisions (LLM) in the same server. The live
perception worker sends detections back to back (navagent_perception.py: newest frame as soon as the previous
detection returned), so the load is: one detection always in flight.

Phases (ABA, so drift or warm-up shows up as A1 != A2):
  A1  decisions alone           : replay requests (B-3a replay.json), sequential, `rounds` passes
  D   detection alone           : `det_n` detections back to back (frames pre-encoded by encode_frames.py)
  C   decisions + detection     : same replay passes while a background thread runs detections back to back
  A2  decisions alone again
Per request: TTFT, completion time, decode tok/s (replay); latency and output tokens (detection).
Reply text is not stored; reasoning is never read (navagent.llm).

    python3 experiments/v2.1_stage3/bench_concurrent.py --replay runs/b3a/replay.json --frames runs/b3c_frames \
        --model Qwen/Qwen4-35B-A3B-FP8 --out runs/b3c
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage2"))
from bench_llm import WARMUP, gpu_apps, run_one  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient, LLMError  # noqa: E402
from navagent.vlm_detector import VlmDetector  # noqa: E402


def detect_once(det: VlmDetector, png: bytes) -> dict:
    t0 = time.time()
    try:
        dets, meta = det.detect(png)
    except (LLMError, ValueError) as exc:
        return {"error": getattr(exc, "code", type(exc).__name__), "wall_s": round(time.time() - t0, 3)}
    u = meta.get("usage") or {}
    return {"total_s": round(time.time() - t0, 3), "prompt_tokens": u.get("prompt_tokens"),
            "completion_tokens": u.get("completion_tokens"), "n_dets": len(dets), "model_served": meta.get("model_served")}


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 4) if xs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", required=True, type=Path)
    ap.add_argument("--frames", required=True, type=Path)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--det-n", type=int, default=40)
    a = ap.parse_args(argv)
    reqs = json.loads(a.replay.read_text())["requests"]
    pngs = [p.read_bytes() for p in sorted(a.frames.glob("*.png"))]
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)   # as the agent / B-3a
    det = VlmDetector(a.endpoint, a.model, timeout_s=300)
    meta = {"model": a.model, "endpoint": a.endpoint, "started": time.time(), "gpu_apps_start": gpu_apps(),
            "client": client.manifest(), "detector": det.manifest(), "replay_requests": len(reqs),
            "rounds": a.rounds, "frames": len(pngs), "det_n": a.det_n}
    rows = []
    for _ in range(2):
        run_one(client, WARMUP)
    detect_once(det, pngs[0])

    def decisions(phase):
        for rnd in range(a.rounds):
            for i, r in enumerate(reqs):
                rows.append({"kind": "decision", "phase": phase, "round": rnd, "i": i, "tool": r["tool"],
                             "t": round(time.time(), 3), **run_one(client, r["messages"])})

    decisions("A1")
    for k in range(a.det_n):
        rows.append({"kind": "detect", "phase": "D", "i": k, **detect_once(det, pngs[k % len(pngs)])})
    stop = threading.Event()
    bg = []

    def loop():
        k = 0
        while not stop.is_set():
            bg.append({"kind": "detect", "phase": "C", "i": k, "t": round(time.time(), 3),
                       **detect_once(det, pngs[k % len(pngs)])})
            k += 1
    th = threading.Thread(target=loop, daemon=True)
    th.start()
    time.sleep(1.0)   # a detection is in flight before the first decision
    decisions("C")
    stop.set()
    th.join()
    rows.extend(bg)
    decisions("A2")
    meta["gpu_apps_end"] = gpu_apps()
    meta["finished"] = time.time()
    meta["served"] = {"decision": client.served_summary(), "detect": det.client.served_summary()}

    summ = {"errors": sum("error" in r for r in rows)}
    for ph in ("A1", "C", "A2"):
        sel = [r for r in rows if r["kind"] == "decision" and r["phase"] == ph and "error" not in r]
        summ[ph] = {k: med([r[k] for r in sel]) for k in ("ttft_s", "total_s", "decode_tok_s", "completion_tokens")}
        summ[ph]["n"] = len(sel)
    for ph in ("D", "C"):
        sel = [r for r in rows if r["kind"] == "detect" and r["phase"] == ph and "error" not in r]
        summ["detect_" + ph] = {k: med([r[k] for r in sel]) for k in ("total_s", "prompt_tokens", "completion_tokens")}
        summ["detect_" + ph]["n"] = len(sel)
    base = {k: st.mean([summ["A1"][k], summ["A2"][k]]) for k in ("ttft_s", "total_s", "decode_tok_s")}
    summ["slowdown_vs_alone"] = {"ttft": round(summ["C"]["ttft_s"] / base["ttft_s"], 2),
                                 "completion": round(summ["C"]["total_s"] / base["total_s"], 2),
                                 "decode_tok_s": round(summ["C"]["decode_tok_s"] / base["decode_tok_s"], 2),
                                 "detect": round(summ["detect_C"]["total_s"] / summ["detect_D"]["total_s"], 2)}
    meta["summary"] = summ
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "bench_concurrent.json").write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
