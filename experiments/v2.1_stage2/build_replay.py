"""B-3a: rebuild the real LLM requests of v1.2 episodes for an LLM-only replay. Stdlib only.

The agent logs each turn's parsed call and the tool result, not the raw reply text, so each request is rebuilt
the way Agent._run builds it: system prompt (m1), the first observation (instruction, known labels, start
pose), then per earlier turn the assistant reply re-serialised from the logged call and the tool result.
The server's prompt-token count for the rebuilt request is checked against the logged usage.prompt_tokens
(see bench_llm.py --check); small differences come from re-serialising the reply.

    python3 experiments/v2.1_stage2/build_replay.py --io-dir <io> --out replay.json <run dir>...
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.agent import SYSTEM  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402


def tokenizer(endpoint: str, model: str):
    """Prompt-token count from the server's /tokenize (no generation)."""
    import urllib.request
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = endpoint.rstrip("/").removesuffix("/v1")

    def count(msgs):
        body = {"model": model, "messages": msgs, "add_generation_prompt": True,
                "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(base + "/tokenize", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.load(op.open(req, timeout=30))["count"]
    return count


def episode_requests(path: Path, labels: list[str], count=None) -> list[dict]:
    ev = [json.loads(line) for line in path.read_text().splitlines()]
    start = next(e for e in ev if e["event"] == "start")
    turns = [e for e in ev if e["event"] == "turn"]
    if any(e["event"] == "contract_error" for e in ev):
        return []   # retries are not in the turn log; skip such episodes
    st = start["task"]["start"]
    obs = {"instruction": start["task"]["instruction"], "known_labels": labels,
           "robot": {"x": round(st["x"], 2), "y": round(st["y"], 2)}}
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}]
    out = []
    for i, t in enumerate(turns):
        out.append({"episode": path.stem, "turn": t["turn"], "tool": t["call"]["tool"], "messages": [dict(m) for m in msgs],
                    "logged_prompt_tokens": (t.get("usage") or {}).get("prompt_tokens"),
                    "logged_completion_tokens": (t.get("usage") or {}).get("completion_tokens")})
        # The model sometimes wrote non-ASCII (Chinese notes) as \\u escapes, sometimes not: with a tokenizer, keep the
        # variant whose next prompt has the logged token count.
        tail = {"role": "user", "content": json.dumps(t["result"], ensure_ascii=False)}
        variants = [json.dumps(t["call"], ensure_ascii=False), json.dumps(t["call"], ensure_ascii=True)]
        pick = variants[0]
        if count is not None and i + 1 < len(turns):
            want = (turns[i + 1].get("usage") or {}).get("prompt_tokens")
            for v in variants:
                if count(msgs + [{"role": "assistant", "content": v}, tail]) == want:
                    pick = v
                    break
        msgs += [{"role": "assistant", "content": pick}, tail]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--tokenize", default=None, help="endpoint whose /tokenize picks the reply serialisation")
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--per-tool", type=int, default=6, help="requests kept per decision type (tool), per run")
    a = ap.parse_args(argv)
    reqs = []
    count = tokenizer(a.tokenize, a.model) if a.tokenize else None
    for run in a.runs:
        man = json.loads((run / "manifest.json").read_text())
        if man["memory"]["condition"] == "oracle":
            labels = SemanticMemory.from_sim_dump(a.io_dir / "objects.json", exclude_labels=STRUCTURE).labels()
        else:
            snap = ROOT / man["memory"]["file"]
            labels = SemanticMemory.from_sim_dump(snap, vocab=json.loads(snap.read_text())["params"]["labels"]).labels()
        rows = [r for p in sorted(run.glob("*_t0.jsonl")) for r in episode_requests(p, labels, count)]
        kept = {}
        for r in rows:   # trial 0 of every task, then at most per-tool requests of each type, spread over tasks
            kept.setdefault(r["tool"], [])
        for tool in kept:
            cand = [r for r in rows if r["tool"] == tool]
            step = max(1, len(cand) // a.per_tool)
            kept[tool] = cand[::step][:a.per_tool]
        for tool, rs in kept.items():
            for r in rs:
                reqs.append({"run": run.name, "condition": man["memory"]["condition"], **r})
    if count is not None:
        for r in reqs:
            r["rebuilt_prompt_tokens"] = count(r["messages"])
        print("rebuilt == logged prompt tokens:", sum(r["rebuilt_prompt_tokens"] == r["logged_prompt_tokens"] for r in reqs),
              "of", len(reqs))
    a.out.write_text(json.dumps({"source_runs": [r.name for r in a.runs], "requests": reqs}, ensure_ascii=False))
    from collections import Counter
    print(len(reqs), Counter(r["tool"] for r in reqs), "prompt tokens (logged) min/max",
          min(r["logged_prompt_tokens"] for r in reqs), max(r["logged_prompt_tokens"] for r in reqs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
