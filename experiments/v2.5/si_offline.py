"""v2.5 single-intent offline evaluation (round 18 part 3 item 4, user approval 2026-12-17; PROPOSAL_single_intent.md
sections 3 and 6). Tuning part of the bank only (tasks_bank_v25_tune.json); the final test part is not run this round.

  send     : one request per item to a model with the single-intent prompt (navagent.agent.SYSTEM_SI, or --prompt FILE
             for a draft), the agent's sampling; only the parsed intent is kept (no reply text, no reasoning).
  keyword  : the pure keyword baseline (no model): classes from navagent.rules.ALIASES, relation from the check-(b)
             word list or a "X 的 Y" / "the Y ... the X" pattern, order from 先/再/然後/first/then.
  score    : offline scoring: the intent is given to find (Agent._find, memory v2.1, toolset m1n) from the item's start;
             class items: first result of the class; relation items: first result in answers; sequence: every step's
             class in order; unanswerable: intent unanswerable, or find finds nothing.

    python3 experiments/v2.5/si_offline.py send --tasks T --objects O --endpoint E --model M --out OUT.jsonl
    python3 experiments/v2.5/si_offline.py keyword --tasks T --out OUT.jsonl
    python3 experiments/v2.5/si_offline.py score --tasks T --objects O --runs 35B=OUT.jsonl kw=KW.jsonl --out SUM.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import types
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
from navagent import rules  # noqa: E402
from navagent.agent import SYSTEM_SI, Agent, ContractError, parse_intent  # noqa: E402

SEQ_ZH = ("先", "再", "然後", "之後")
SEQ_EN = ("first", "then", "and then")


def memory(objects: Path):
    from memory_versions import floor_filter
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    keep, _ = floor_filter("v2.1")
    return SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)


def observation(task: dict, labels: list[str]) -> dict:
    """The agent's first observation (Agent.observation) at the item's start."""
    return {"instruction": task["instruction"], "known_labels": labels,
            "robot": {"x": round(task["start"]["x"], 2), "y": round(task["start"]["y"], 2)}}


def final_test_guard(doc: dict, final_test: bool, out: Path) -> None:
    """The final test part is sent only with --final-test (round 20: the user's 75-item sample check is done, approval
    2026-12-17) and only once per output file: an interrupted run may resume (ids already written are skipped), a
    complete one is refused."""
    if doc.get("part") != "test":
        return
    if not final_test:
        raise SystemExit("refused: the final test part needs --final-test (one run only, round 20)")
    if out.exists():
        done = {json.loads(x)["id"] for x in out.read_text().splitlines() if x.strip()}
        if {t["id"] for t in doc["tasks"]} <= done:
            raise SystemExit(f"refused: {out} already holds a complete final-test run (one run only)")


def send(a) -> int:
    from navagent.llm import ChatClient, LLMError
    doc = json.loads(a.tasks.read_text())
    final_test_guard(doc, getattr(a, "final_test", False), a.out)
    tasks = doc["tasks"]
    labels = memory(a.objects).labels()
    system = a.prompt.read_text() if a.prompt else SYSTEM_SI
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    done = set()
    if a.out.exists():
        done = {json.loads(x)["id"] for x in a.out.read_text().splitlines() if x.strip()}
    with a.out.open("a") as f:
        for t in tasks:
            if t["id"] in done:
                continue
            rec = {"id": t["id"], "prompt_sha256": hashlib.sha256(system.encode()).hexdigest()}
            msgs = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(observation(t, labels), ensure_ascii=False)}]
            try:
                content, meta = client.chat(msgs)
                try:
                    rec.update(valid=True, intent=parse_intent(content, labels))
                except ContractError as exc:
                    rec.update(valid=False, error=str(exc)[:120])
                rec.update(latency_s=meta.get("latency_s"), model_served=meta.get("model_served"))
            except LLMError as exc:
                rec.update(valid=False, error=f"llm_error:{exc.code}")
            rec["t"] = round(time.time(), 3)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
    print(json.dumps({"model": a.model, "client": client.manifest(), "served": client.served_summary()}))
    return 0


def _positions(text: str, labels) -> list[tuple[int, str]]:
    """(first position, class) of every class alias in the text (longest alias wins on overlaps)."""
    low = rules._PUNCT.sub(" ", text.lower())
    hits = [(a, b, cls) for cls, al in rules.ALIASES.items() if cls in labels for w in al for a, b in rules._spans(low, w)]
    keep = [h for h in hits if not any(o[0] <= h[0] and h[1] <= o[1] and (o[1] - o[0]) > (h[1] - h[0]) for o in hits)]
    first: dict = {}
    for a, _, cls in sorted(keep):
        first.setdefault(cls, a)
    return sorted((p, c) for c, p in first.items())


def keyword_intent(text: str, labels) -> dict:
    pos = _positions(text, set(labels))
    if not pos:
        return {"steps": [], "unanswerable": "no class"}
    zh = not text.isascii()
    low = text.lower()
    seq = any(w in text for w in SEQ_ZH) if zh else any(re.search(r"\b" + w + r"\b", low) for w in SEQ_EN)
    if len(pos) >= 2 and seq:
        return {"steps": [{"class": c, "relation": None} for _, c in pos[:3]], "unanswerable": None}
    if len(pos) >= 2:
        rel = bool(rules.relation_words(text)) or (zh and "的" in text) or (not zh and " the " in low)
        if rel:
            if zh:
                ref, target = pos[0][1], pos[-1][1]
            else:
                target, ref = pos[0][1], pos[-1][1]
            return {"steps": [{"class": target, "relation": {"type": "near", "ref": ref}}], "unanswerable": None}
    return {"steps": [{"class": pos[0][1], "relation": None}], "unanswerable": None}


def keyword(a) -> int:
    tasks = json.loads(a.tasks.read_text())["tasks"]
    labels = memory(a.objects).labels() if a.objects else list(rules.ALIASES)
    with a.out.open("w") as f:
        for t in tasks:
            f.write(json.dumps({"id": t["id"], "valid": True, "intent": keyword_intent(t["instruction"], labels)},
                               ensure_ascii=False) + "\n")
    return 0


def score_item(t: dict, rec: dict | None, mem) -> dict:
    """Per-item judgement (proposal section 3 and the indicators of section 6)."""
    out = {"id": t["id"], "kind": t["kind"], "lang": t["lang"], "valid": bool(rec and rec.get("valid"))}
    if not out["valid"]:
        out.update(correct=False)
        return out
    it = rec["intent"]
    exp = t["expect"]
    if t["kind"] == "unanswerable":
        out["refused"] = it["unanswerable"] is not None
        out["correct"] = out["refused"]
        return out
    out["refused"] = it["unanswerable"] is not None
    steps = it["steps"]
    want = exp["steps"]
    out["n_steps_ok"] = len(steps) == len(want)
    out["class_ok"] = out["n_steps_ok"] and all(s["class"] == w["class"] for s, w in zip(steps, want))
    got_near = [(s["relation"] or {}).get("ref") for s in steps]
    out["relation_ok"] = out["n_steps_ok"] and got_near == [w["near"] for w in want]
    if not steps:
        out["correct"] = False
        return out
    xy = (t["start"]["x"], t["start"]["y"])
    last = steps[-1]
    args = {"label": last["class"], **({"near": last["relation"]["ref"]} if last["relation"] else {})}
    if t["kind"] == "seq":
        out["correct"] = out["class_ok"]
        return out
    res, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), args, xy)
    first = (ids or [None])[0]
    out["find_first"] = first
    if t.get("answers"):
        out["correct"] = len(steps) == 1 and first in t["answers"]
    else:
        o = mem.get(first) if first else None
        out["correct"] = len(steps) == 1 and o is not None and o.label == t["target_class"]
    return out


def score(a) -> int:
    tasks = json.loads(a.tasks.read_text())["tasks"]
    mem = memory(a.objects)
    out = {"tasks": str(a.tasks.name), "n": len(tasks), "runs": {}}
    for spec in a.runs:
        name, path = spec.split("=", 1)
        recs = {json.loads(x)["id"]: json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()}
        rows = [score_item(t, recs.get(t["id"]), mem) for t in tasks]
        agg = defaultdict(lambda: defaultdict(int))
        for r in rows:
            for key in ("all", r["kind"], f'{r["kind"]}/{r["lang"]}', f'lang/{r["lang"]}'):
                g = agg[key]
                g["n"] += 1
                g["correct"] += bool(r.get("correct"))
                g["invalid"] += not r["valid"]
                for k in ("class_ok", "relation_ok", "n_steps_ok", "refused"):
                    g[k] += bool(r.get(k))
        pairs = defaultdict(list)
        for t in tasks:
            if t.get("pair_id"):
                pairs[t["pair_id"]].append(recs.get(t["id"]))
        same = [p[0]["intent"] == p[1]["intent"] for p in pairs.values()
                if len(p) == 2 and all(x and x.get("valid") for x in p)]
        out["runs"][name] = {"groups": {k: dict(v) for k, v in sorted(agg.items())},
                             "paraphrase_same_intent": [sum(same), len(same)],
                             "wrong": [r for r in rows if not r.get("correct")]}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for name, r in out["runs"].items():
        g = r["groups"]
        print(name, {k: f'{v["correct"]}/{v["n"]}' for k, v in g.items() if "/" not in k or k.startswith("lang")},
              "paraphrase", r["paraphrase_same_intent"], "invalid", g["all"]["invalid"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--tasks", type=Path, required=True)
    s.add_argument("--objects", type=Path, required=True)
    s.add_argument("--endpoint", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--prompt", type=Path, default=None, help="draft system prompt (tuning); default SYSTEM_SI")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--final-test", action="store_true", help="allow the final test part (once; round 20)")
    k = sub.add_parser("keyword")
    k.add_argument("--tasks", type=Path, required=True)
    k.add_argument("--objects", type=Path, default=None)
    k.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("score")
    c.add_argument("--tasks", type=Path, required=True)
    c.add_argument("--objects", type=Path, required=True)
    c.add_argument("--runs", nargs="+", required=True)
    c.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    return {"send": send, "keyword": keyword, "score": score}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
