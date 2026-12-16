"""B-3a: rebuild the real LLM requests of v1.2 episodes for an LLM-only replay. Stdlib only.

The agent logs each turn's parsed call and the tool result, not the raw reply text, so each request is rebuilt
the way Agent._run builds it: system prompt (m1), the first observation (instruction, known labels, start
pose), then per earlier turn the assistant reply re-serialised from the logged call and the tool result.
The server's prompt-token count for the rebuilt request is checked against the logged usage.prompt_tokens
(see bench_llm.py --check); small differences come from re-serialising the reply.

    python3 experiments/v2.1_stage2/build_replay.py --io-dir <io> --out replay.json <run dir>...

Round 14 (user decision 2026-12-16, item 3): runs with toolset m1n (0.3.0) and oracle memory v2.1 (floor rule) are
rebuilt with the m1n system prompt, the v2.1 known_labels and the instruction-time estimated pose the agent actually
put in its first observation; their contract-error turns are kept (the logged raw reply and the error message the
agent sent back). `--all` keeps every decision point (for the decision-consistency pilot). Runs without these
(v1.2, m1, v1 memory) are rebuilt exactly as before.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.agent import SYSTEM, SYSTEM_M1N  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402

SYSTEMS = {"m1": SYSTEM, "m1n": SYSTEM_M1N}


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


def instruction_pose(ev: list[dict]) -> tuple[float, float] | None:
    """The estimated pose the agent put in its first observation (Agent.observation: nav.pose() rounded to 0.01 m):
    S1's spec_goal start, else find_shadow's instruction pose, else the first runner sample's estimate."""
    for e in ev:
        if e["event"] == "spec_goal" and e.get("start"):
            return e["start"]["x"], e["start"]["y"]
    for e in ev:
        if e["event"] == "find_shadow" and e.get("instruction_pose"):
            return e["instruction_pose"]["x"], e["instruction_pose"]["y"]
    for e in ev:
        if e["event"] == "samples" and e.get("samples"):
            return e["samples"][0]["ex"], e["samples"][0]["ey"]
    return None


def episode_requests_v23(path: Path, labels: list[str], system: str, count=None) -> list[dict]:
    """m1n / memory v2.1 episodes (v2.3 on): every LLM request of the episode, in order, as Agent._run sent it.
    Contract-error turns are rebuilt from the logged raw reply and the agent's error message; they are decision points
    too (tool None). The reply of a valid turn is re-serialised from the logged call (raw text is not logged)."""
    ev = [json.loads(line) for line in path.read_text().splitlines()]
    start = next(e for e in ev if e["event"] == "start")
    pose = instruction_pose(ev)
    if pose is None:
        st = start["task"]["start"]
        pose = (st["x"], st["y"])
    obs = {"instruction": start["task"]["instruction"], "known_labels": labels,
           "robot": {"x": round(pose[0], 2), "y": round(pose[1], 2)}}
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}]
    steps = [e for e in ev if e["event"] in ("turn", "contract_error")]
    out = []
    for i, t in enumerate(steps):
        ce = t["event"] == "contract_error"
        out.append({"episode": path.stem, "task": start["task"]["id"], "turn": t["turn"],
                    "tool": None if ce else t["call"]["tool"], "call": None if ce else t["call"],
                    "contract_error": ce, "messages": [dict(m) for m in msgs],
                    "logged_prompt_tokens": (t.get("usage") or {}).get("prompt_tokens"),
                    "logged_completion_tokens": (t.get("usage") or {}).get("completion_tokens")})
        if ce:
            msgs += [{"role": "assistant", "content": t.get("raw", "")},
                     {"role": "user", "content": json.dumps({"error": f"CONTRACT_ERROR: {t['detail']}"})}]
            continue
        tail = {"role": "user", "content": json.dumps(t["result"], ensure_ascii=False)}
        variants = [json.dumps(t["call"], ensure_ascii=False), json.dumps(t["call"], ensure_ascii=True)]
        pick = variants[0]
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        if count is not None and nxt is not None:
            want = (nxt.get("usage") or {}).get("prompt_tokens")
            for v in variants:
                if count(msgs + [{"role": "assistant", "content": v}, tail]) == want:
                    pick = v
                    break
        msgs += [{"role": "assistant", "content": pick}, tail]
    return out


def run_setup(run: Path, io_dir: Path) -> tuple[list[str], str, bool]:
    """(known_labels, system prompt, v2.3-style log) for a run, from its manifest."""
    man = json.loads((run / "manifest.json").read_text())
    toolset = (man.get("agent") or {}).get("toolset", "m1")
    version = (man.get("memory") or {}).get("version")
    if man["memory"]["condition"] == "oracle":
        keep = None
        if version is not None:
            sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
            from memory_versions import floor_filter
            keep, _ = floor_filter(version)
        labels = SemanticMemory.from_sim_dump(io_dir / "objects.json", exclude_labels=STRUCTURE, include=keep).labels()
    else:
        snap = ROOT / man["memory"]["file"]
        labels = SemanticMemory.from_sim_dump(snap, vocab=json.loads(snap.read_text())["params"]["labels"]).labels()
    if toolset not in SYSTEMS:
        raise SystemExit(f"{run}: toolset {toolset} not supported")
    return labels, SYSTEMS[toolset], (toolset == "m1n" or version is not None)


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
    ap.add_argument("--all", action="store_true", help="keep every decision point of every episode (round 14)")
    a = ap.parse_args(argv)
    reqs = []
    count = tokenizer(a.tokenize, a.model) if a.tokenize else None
    for run in a.runs:
        man = json.loads((run / "manifest.json").read_text())
        labels, system, v23 = run_setup(run, a.io_dir)
        if v23:
            rows = [r for p in sorted(run.glob("*_t*.jsonl")) for r in episode_requests_v23(p, labels, system, count)]
        else:
            rows = [r for p in sorted(run.glob("*_t0.jsonl")) for r in episode_requests(p, labels, count)]
        if a.all:
            reqs += [{"run": run.name, "condition": man["memory"]["condition"], **r} for r in rows]
            continue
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
          min(r["logged_prompt_tokens"] or 0 for r in reqs), max(r["logged_prompt_tokens"] or 0 for r in reqs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
