"""Round 14 (user decision 2026-12-16, item 3): decision-consistency pilot (offline, exploratory, no threshold).

Every decision point of the v2.3 formal round, rebuilt by experiments/v2.1_stage2/build_replay.py --all, is sent once
to a model with the agent's sampling (navagent.llm.ChatClient defaults: thinking off, JSON mode, max_tokens 512). The
reply is parsed with the agent's parser and only the parsed call's tool and args are kept (no reply text, no note, no
reasoning). `compare` then scores agreement with the call the 35B model made in the formal round (from the log).

    python3 consistency.py send --replay R.json --endpoint http://127.0.0.1:8002/v1 --model M --out OUT.jsonl
    python3 consistency.py compare --replay R.json --runs 4B=OUT_4B.jsonl 35B-repeat=OUT_35B.jsonl --out SUM.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from navagent.agent import TOOLS, ContractError, parse_reply  # noqa: E402

MAIN = {"info-desk": "info-desk", "N1": "N", "N3": "N", "N4": "N", "K1": "K"}
STEPS = ("find", "go_to", "wait", "done")


def category(task: str) -> str:
    """主要 (main: the 4 m1-part tasks other than info-desk), N, K, info-desk."""
    return MAIN.get(task, "main")


def target(call: dict | None):
    """What 'same target' compares: find -> (label, near); go_to / done -> id; other tools -> None."""
    if not call:
        return None
    a = call.get("args") or {}
    if call["tool"] == "find":
        return (str(a.get("label", "")).strip().lower(), a.get("near"))
    if call["tool"] in ("go_to", "done"):
        return a.get("id")
    return None


def key(r: dict) -> str:
    return f'{r["run"]}|{r["episode"]}|{r["turn"]}'


def send(a) -> int:
    from navagent.llm import ChatClient, LLMError
    reqs = json.loads(a.replay.read_text())["requests"]
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    done = set()
    if a.out.exists():                      # resume
        done = {json.loads(x)["key"] for x in a.out.read_text().splitlines() if x.strip()}
    with a.out.open("a") as f:
        for r in reqs:
            k = key(r)
            if k in done:
                continue
            rec = {"key": k}
            try:
                content, meta = client.chat(r["messages"])
                try:
                    c = parse_reply(content, TOOLS)
                    rec.update(valid=True, call={"tool": c["tool"], "args": c["args"]})
                except ContractError as exc:
                    rec.update(valid=False, error=str(exc)[:200])
                u = meta.get("usage") or {}
                rec.update(latency_s=meta.get("latency_s"), ttft_s=meta.get("ttft_s"),
                           prompt_tokens=u.get("prompt_tokens"), completion_tokens=u.get("completion_tokens"),
                           model_served=meta.get("model_served"))
            except LLMError as exc:
                rec.update(valid=False, error=f"llm_error:{exc.code}")
            rec["t"] = round(time.time(), 3)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
    print(json.dumps({"model": a.model, "client": client.manifest(), "served": client.served_summary()}))
    return 0


def agreement(reqs: list[dict], got: dict[str, dict]) -> dict:
    """Per step type (the 35B logged tool) x category: n, valid, same tool, same tool and target; plus examples."""
    cells: dict = {}
    examples: dict = {s: [] for s in STEPS}
    for r in reqs:
        if r.get("contract_error"):
            continue
        g = got.get(key(r))
        if g is None:
            continue
        ref = r["call"]
        step = ref["tool"]
        for cat in (category(r["task"]), "all"):
            for st in (step, "all"):
                c = cells.setdefault(st, {}).setdefault(cat, {"n": 0, "valid": 0, "same_tool": 0, "same_target": 0})
                c["n"] += 1
                if g.get("valid"):
                    c["valid"] += 1
                    if g["call"]["tool"] == ref["tool"]:
                        c["same_tool"] += 1
                        if target(g["call"]) == target(ref):
                            c["same_target"] += 1
        same = g.get("valid") and g["call"]["tool"] == ref["tool"] and target(g["call"]) == target(ref)
        if not same and step in examples:
            examples[step].append({"run": r["run"], "task": r["task"], "turn": r["turn"],
                                   "35B": {"tool": ref["tool"], "args": ref.get("args")},
                                   "other": g.get("call") if g.get("valid") else {"invalid": g.get("error")}})
    for st in cells.values():
        for c in st.values():
            n = c["n"] or 1
            c.update(p_valid=round(c["valid"] / n, 3), p_same_tool=round(c["same_tool"] / n, 3),
                     p_same_target=round(c["same_target"] / n, 3))
    return {"cells": cells, "disagreements": {s: len(v) for s, v in examples.items()},
            "examples": {s: v[:: max(1, len(v) // 3)][:3] for s, v in examples.items()}}


def compare(a) -> int:
    reqs = json.loads(a.replay.read_text())["requests"]
    out = {"replay": str(a.replay), "decision_points": len(reqs),
           "contract_error_points_skipped": sum(bool(r.get("contract_error")) for r in reqs), "runs": {}}
    for spec in a.runs:
        name, path = spec.split("=", 1)
        got = {}
        for x in Path(path).read_text().splitlines():
            if x.strip():
                d = json.loads(x)
                got[d["key"]] = d
        res = agreement(reqs, got)
        lat = sorted(d["latency_s"] for d in got.values() if d.get("latency_s") is not None)
        res["answered"] = len(got)
        res["latency_p50_s"] = lat[len(lat) // 2] if lat else None
        out["runs"][name] = res
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for name, res in out["runs"].items():
        print(name, json.dumps(res["cells"]["all"], ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--replay", type=Path, required=True)
    s.add_argument("--endpoint", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("compare")
    c.add_argument("--replay", type=Path, required=True)
    c.add_argument("--runs", nargs="+", required=True)
    c.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    return send(a) if a.cmd == "send" else compare(a)


if __name__ == "__main__":
    raise SystemExit(main())
