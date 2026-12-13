"""Gate 1 of the two-gate configuration process (docs/MODEL_PREDICTION.md; user decision 2026-12-13): contract
screening. No simulator. Stdlib + navagent.

Prompts: the B-3a replay set (rebuilt v1.2 requests). FIRST-TURN prompts decide the gate; later-turn prompts are
only reported for reference, because they contain Qwen4's own earlier actions (its replies and the tool results
that followed) and so are not representative for another model.
Each prompt is sent `repeats` times (default 5) with the model's official agent sampling (navagent.llm defaults,
thinking off, JSON mode, max_tokens 512, streaming), and every reply is checked with the agent's own contract
parser (navagent.agent.parse_reply, M1 tools).
Episode-level contract-error estimate = share of prompts whose 5 replies contain >= 3 CONSECUTIVE invalid
replies. Measured directly, not derived from the single-reply error rate, because errors on the same prompt are
not independent. Approximation: in the agent, the retries also carry the error message; here they do not.
Reply text is not stored (only the contract error detail); reasoning is never read.

    python3 experiments/v2.1_stage3/screen_contract.py --model <served model> --tag <tag> --out <dir>
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.agent import TOOLS, ContractError, parse_reply  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient, LLMError  # noqa: E402

THRESHOLD = 0.05      # episode-level contract-error share (MODEL_PREDICTION.md, gate 1)
RUN = 3               # MAX_CONTRACT_ERRORS in navagent/agent.py


def has_run(flags: list[bool], k: int = RUN) -> bool:
    n = 0
    for bad in flags:
        n = n + 1 if bad else 0
        if n >= k:
            return True
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--replay", type=Path, default=ROOT / "experiments" / "nav2_agent" / "runs" / "b3a" / "replay.json")
    ap.add_argument("--repeats", type=int, default=5)
    a = ap.parse_args(argv)
    reqs = json.loads(a.replay.read_text())["requests"]
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    rows = []
    for i, r in enumerate(reqs):
        flags = []
        for k in range(a.repeats):
            try:
                content, meta = client.chat(r["messages"])
                try:
                    parse_reply(content, TOOLS)
                    err = None
                except ContractError as exc:
                    err = str(exc)
            except LLMError as exc:
                err, meta = f"llm_error:{exc.code}", {}
            flags.append(err is not None)
            rows.append({"i": i, "episode": r["episode"], "turn": r["turn"], "first_turn": r["turn"] == 1, "rep": k,
                         "valid": err is None, "error": err, "model_served": meta.get("model_served")})
    out = {"model": a.model, "tag": a.tag, "client": client.manifest(), "repeats": a.repeats, "threshold": THRESHOLD,
           "finished": time.time(), "served": client.served_summary(), "groups": {}}
    for name, sel in (("first_turn", True), ("later_turns", False)):
        ps = sorted({x["i"] for x in rows if x["first_turn"] == sel})
        per = [[x["valid"] for x in rows if x["i"] == p] for p in ps]
        flagged = [p for p, v in zip(ps, per) if has_run([not b for b in v])]
        n_rep = sum(len(v) for v in per)
        errs: dict[str, int] = {}
        for x in rows:
            if x["first_turn"] == sel and x["error"]:
                errs[x["error"]] = errs.get(x["error"], 0) + 1
        out["groups"][name] = {"prompts": len(ps), "replies": n_rep,
                               "invalid_reply_share": round(sum(not b for v in per for b in v) / n_rep, 3) if n_rep else None,
                               "prompts_with_3_consecutive_invalid": len(flagged),
                               "episode_error_estimate": round(len(flagged) / len(ps), 3) if ps else None,
                               "errors": errs}
    g = out["groups"]["first_turn"]
    out["gate1_pass"] = g["episode_error_estimate"] is not None and g["episode_error_estimate"] <= THRESHOLD
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"screen_{a.tag}.json").write_text(json.dumps({**out, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
