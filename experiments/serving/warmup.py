"""Warm-up after a vLLM (re)start (CONDITIONS.md, user decision 2026-12-13): send 5 agent-sized requests and
discard the results. Prints only timings and the served model. Stdlib + navagent.llm.

    python3 experiments/serving/warmup.py --model <served model> [--replay runs/b3a/replay.json] [--n 5]
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.llm import DEFAULT_ENDPOINT, ChatClient, LLMError  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
ap.add_argument("--replay", type=Path, default=ROOT / "experiments" / "nav2_agent" / "runs" / "b3a" / "replay.json")
ap.add_argument("--n", type=int, default=5)
a = ap.parse_args()
reqs = json.loads(a.replay.read_text())["requests"][: a.n]
client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=600)
t0 = time.time()
for i, r in enumerate(reqs):
    t = time.time()
    try:
        _, meta = client.chat(r["messages"])
        print(f"warm-up {i + 1}/{len(reqs)}: {time.time() - t:.2f} s ({meta.get('model_served')})", flush=True)
    except LLMError as exc:
        print(f"warm-up {i + 1}/{len(reqs)}: error {exc.code}", flush=True)
print(f"warm-up done in {time.time() - t0:.1f} s", flush=True)
