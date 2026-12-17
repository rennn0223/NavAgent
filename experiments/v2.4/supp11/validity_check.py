"""Round 18 part 1 item 2 (user decision 2026-12-17): validity check of the reworded U1 / M1 instructions
(「服務台」 -> 「資訊服務台」, tasks_supp_v24 1.1.0). The first-turn request of a night-3 A episode (rebuilt by
experiments/v2.1_stage2/build_replay.py: system prompt m1n, first observation) is sent with only the instruction
replaced, N times per task, with the agent's sampling (navagent.llm.ChatClient defaults). Only the parsed call's tool
and args are kept (no reply text, no note, no reasoning). Pass: every first call is find with label
"information desk". Stop rule (user): any other class -> stop and report.

    python3 experiments/v2.4/supp11/validity_check.py --replay R.json --endpoint http://127.0.0.1:8001/v1 \
        --model M --n 3 --out OUT.jsonl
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

NEW = {"U1": "去資訊服務台", "M1": "先去資訊服務台，再去沙發"}
EXPECT = "information desk"


def first_turn(reqs: list[dict], task: str) -> list[dict]:
    """The rebuilt turn-1 messages of the first episode of `task`, with the instruction replaced by NEW[task]."""
    r = next(x for x in reqs if x["task"] == task and x["turn"] == 1)
    msgs = [dict(m) for m in r["messages"]]
    obs = json.loads(msgs[1]["content"])
    obs["instruction"] = NEW[task]
    msgs[1]["content"] = json.dumps(obs, ensure_ascii=False)
    return msgs


def verdict(rec: dict) -> bool:
    c = rec.get("call") or {}
    return c.get("tool") == "find" and (c.get("args") or {}).get("label") == EXPECT


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", type=Path, required=True)
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from navagent.llm import ChatClient, LLMError
    reqs = json.loads(a.replay.read_text())["requests"]
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    ok = True
    with a.out.open("a") as f:
        for task in NEW:
            msgs = first_turn(reqs, task)
            for i in range(1, a.n + 1):
                rec = {"task": task, "instruction": NEW[task], "i": i}
                try:
                    content, meta = client.chat(msgs)
                    try:
                        c = parse_reply(content, TOOLS)
                        rec.update(valid=True, call={"tool": c["tool"], "args": c["args"]})
                    except ContractError:
                        rec.update(valid=False)
                    rec["model_served"] = meta.get("model_served")
                except LLMError as exc:
                    rec.update(valid=False, error=f"llm_error:{exc.code}")
                rec["pass"] = verdict(rec)
                ok &= rec["pass"]
                rec["t"] = round(time.time(), 3)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(json.dumps({k: rec[k] for k in ("task", "i", "pass")} | {"call": rec.get("call")},
                                 ensure_ascii=False), flush=True)
    print("PASS" if ok else "STOP: a first call is not find information desk")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
