"""Check (b) offline validation (round 16, user decision 2026-12-16). Applies the check (navagent.rules.relation_words
+ "find without near") to recorded calls of the round-14 consistency test: the v2.3 formal round's decision points
(replay) answered by 4B and by 35B again, plus the 35B calls of the formal round itself. No model call, no robot.

Counts, per model, on the FIRST-turn calls: relation tasks (N/K) where the call is a find without near (the 4B
"relation omitted" errors) and how many the check blocks; finds with near that are blocked (must be 0); and blocks on
non-relation instructions (main tasks, info-desk). The same for every decision point is listed as extra.
The replay and the raw outputs are outside the repo (not pushed); only the counts are written.

    python3 experiments/v2.4/checkb/offline_checkb.py --replay R.json --runs 4B=OUT_4B.jsonl 35B-repeat=OUT.jsonl --out SUM.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from navagent import rules  # noqa: E402

REL_TASKS = {"N1", "N3", "N4", "K1"}


def blocked(call: dict | None, instruction: str) -> bool:
    return bool(call and call.get("tool") == "find" and not (call.get("args") or {}).get("near")
                and rules.relation_words(instruction))


def tally(points: list[dict], calls: dict) -> dict:
    out = {}
    for scope in ("first_turn", "all"):
        c = Counter()
        for p in points:
            if scope == "first_turn" and p["turn"] != 1:
                continue
            call = calls.get(p["key"])
            if call is None:
                c["invalid_or_missing"] += 1
                continue
            rel = p["task"] in REL_TASKS
            b = blocked(call, p["instruction"])
            c["n"] += 1
            if rel:
                c["rel_n"] += 1
                if call.get("tool") == "find" and not (call.get("args") or {}).get("near"):
                    c["rel_find_without_near"] += 1
                    c["rel_find_without_near_blocked"] += b
                elif call.get("tool") == "find":
                    c["rel_find_with_near"] += 1
                    c["rel_find_with_near_blocked"] += b
                else:
                    c["rel_other_tool"] += 1
            else:
                c["nonrel_n"] += 1
                c["nonrel_find"] += call.get("tool") == "find"
                c["nonrel_blocked"] += b
        out[scope] = dict(c)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", type=Path, required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    points = []
    for r in json.loads(a.replay.read_text())["requests"]:
        instr = json.loads(r["messages"][1]["content"])["instruction"]
        points.append({"key": f"{r['run']}|{r['episode']}|{r['turn']}", "task": r["task"], "turn": r["turn"],
                       "instruction": instr, "formal_call": r["call"]})
    res = {"words": rules.RELATION_WORDS_ZH + rules.RELATION_WORDS_EN,
           "instructions": {t: (rules.relation_words(i)) for t, i in sorted({(p["task"], p["instruction"]) for p in points})},
           "models": {"35B-formal": tally(points, {p["key"]: p["formal_call"] for p in points})}}
    for spec in a.runs:
        name, path = spec.split("=", 1)
        calls = {}
        for line in Path(path).read_text().splitlines():
            x = json.loads(line)
            calls[x["key"]] = x["call"] if x.get("valid") else None
        res["models"][name] = tally(points, calls)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
