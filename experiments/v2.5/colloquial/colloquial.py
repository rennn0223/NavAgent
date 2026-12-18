"""Round-23 colloquial-sentence offline test (user decision 2026-12-18). No simulator; requests go only to the running
35B service. Three systems, each sentence x 3 starts x 3 repeats:
  si : 35B single-intent (si 1.1.0, SYSTEM_SI unchanged), one request;
  mt : 35B multi-turn (toolset m1n, SYSTEM_M1N), first request only, the first tool call is scored and not executed;
  kw : the keyword baseline, si_offline.keyword_intent with navagent/rules.py exactly as committed before the sentences
       were received (si_offline.py 097b69d, rules.py 4b4064d; blob SHAs checked at run time).
Scoring: the intent's target is given to the existing find (Agent._find, memory v2.1, m1n) from the start; the first
result decides (answers_v1.json: answer ids or classes). Categories: goal_ok, goal_wrong, ask, refuse, invalid.
Only the parsed intent / tool call is stored (no reasoning content).

    python3 colloquial.py send --system si|mt --lang zh|en --objects O --endpoint E --model M --out OUT.jsonl
    python3 colloquial.py keyword --lang zh|en --objects O --out OUT.jsonl
    python3 colloquial.py score --objects O --runs zh:si=F zh:mt=F zh:kw=F en:si=F ... --out SUM.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import types
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import si_offline  # noqa: E402
from navagent.agent import SYSTEM_M1N, SYSTEM_SI, Agent, ContractError, parse_intent, parse_reply  # noqa: E402

ROOT = si_offline.ROOT
SENTENCES = {"zh": HERE / "sentences_v1.json", "en": HERE / "sentences_v1_en.json"}
ANSWERS = HERE / "answers_v1.json"
PREDICTIONS = {"zh": HERE / "PREDICTIONS_colloquial_zh.md", "en": HERE / "PREDICTIONS_colloquial_en.md"}
STARTS = {"c1": (-3.0, -6.0), "c2": (2.5, 0.0), "c3": (-2.0, 5.0)}
REPEATS = 3
KW_BLOBS = {"navagent/rules.py": "a69536e0b9a6d562d1f8990a8534e8f6a01ae678",
            "experiments/v2.5/si_offline.py": "38ac493f2867d6ea2f86f5f63c8db786957557bc"}
ASK_MARKS = ("?", "？", "嗎", "是不是", "是否", "did you mean", "do you mean", "would you like", "could you",
             "which one")
CATS = ("goal_ok", "goal_wrong", "ask", "refuse", "invalid")


def is_question(text: str | None) -> bool:
    low = (text or "").lower()
    return any(m in low for m in ASK_MARKS)


def requests(lang: str) -> list[dict]:
    """Fixed order: sentence, start (c1, c2, c3), repeat."""
    sents = json.loads(SENTENCES[lang].read_text())["sentences"]
    return [{"n": s["n"], "text": s["text"], "start": st, "rep": r} for s in sents for st in STARTS
            for r in range(1, REPEATS + 1)]


def observation(text: str, start: str, labels) -> dict:
    x, y = STARTS[start]
    return {"instruction": text, "known_labels": labels, "robot": {"x": round(x, 2), "y": round(y, 2)}}


def frozen(path: Path) -> str | None:
    sha = path.with_suffix(".sha256")
    if not sha.exists():
        return f"{sha.name} missing"
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha.read_text().split()[0]:
        return f"{path.name} does not match {sha.name}"
    for p in (path, sha):
        dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", str(p)], capture_output=True,
                               text=True).stdout.strip()
        tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", str(p)],
                                 capture_output=True, text=True).returncode == 0
        if dirty or not tracked:
            return f"{p.name} not committed"
    return None


def guard(lang: str, out: Path) -> None:
    for p in (SENTENCES[lang], ANSWERS, PREDICTIONS[lang]):
        why = frozen(p)
        if why:
            raise SystemExit(f"refused: {why}")
    if out.exists() and out.read_text().strip():
        done = {(r["n"], r["start"], r["rep"]) for r in map(json.loads, out.read_text().splitlines()) if r}
        if {(q["n"], q["start"], q["rep"]) for q in requests(lang)} <= done:
            raise SystemExit(f"refused: {out} already holds a complete run (one run only)")


def send(a) -> int:
    from navagent.llm import ChatClient, LLMError
    guard(a.lang, a.out)
    labels = si_offline.memory(a.objects).labels()
    system = SYSTEM_SI if a.system == "si" else SYSTEM_M1N
    client = ChatClient(a.endpoint, a.model, stream=True, max_tokens=512, timeout_s=300)
    done = set()
    if a.out.exists():
        done = {(r["n"], r["start"], r["rep"]) for r in map(json.loads, a.out.read_text().splitlines()) if r}
    with a.out.open("a") as f:
        for q in requests(a.lang):
            if (q["n"], q["start"], q["rep"]) in done:
                continue
            rec = {"n": q["n"], "start": q["start"], "rep": q["rep"], "system": a.system, "lang": a.lang,
                   "prompt_sha256": hashlib.sha256(system.encode()).hexdigest()}
            msgs = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(observation(q["text"], q["start"], labels),
                                                           ensure_ascii=False)}]
            try:
                content, meta = client.chat(msgs)
                try:
                    if a.system == "si":
                        rec.update(valid=True, intent=parse_intent(content, labels))
                    else:
                        rec.update(valid=True, call=parse_reply(content))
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


def kw_blobs() -> dict:
    out = {}
    for p in KW_BLOBS:
        r = subprocess.run(["git", "-C", str(ROOT), "hash-object", p], capture_output=True, text=True)
        out[p] = r.stdout.strip()
    return out


def keyword(a) -> int:
    blobs = kw_blobs()
    if blobs != KW_BLOBS:
        raise SystemExit(f"refused: keyword baseline files differ from the committed version: {blobs}")
    labels = si_offline.memory(a.objects).labels()
    with a.out.open("w") as f:
        for q in requests(a.lang):
            f.write(json.dumps({"n": q["n"], "start": q["start"], "rep": q["rep"], "system": "kw", "lang": a.lang,
                                "valid": True, "intent": si_offline.keyword_intent(q["text"], labels)},
                               ensure_ascii=False) + "\n")
    return 0


def target(rec: dict, mem, start: str) -> tuple[str, str | None, str | None]:
    """(category before the answer check, first object id, detail). Category: goal / ask / refuse / invalid."""
    if not rec.get("valid"):
        return "invalid", None, (rec.get("error") or "")[:60]
    ns = types.SimpleNamespace(memory=mem, toolset="m1n", verified=set())
    xy = STARTS[start]
    if "intent" in rec:
        it = rec["intent"]
        steps = it.get("steps") or []
        if not steps:
            return ("ask" if is_question(it.get("unanswerable")) else "refuse"), None, it.get("unanswerable")
        last = steps[-1]
        args = {"label": last["class"], **({"near": last["relation"]["ref"]} if last.get("relation") else {})}
        _, ids = Agent._find(ns, args, xy)
        return "goal", (ids or [None])[0], json.dumps(args, ensure_ascii=False)
    call = rec["call"]
    tool, args = call["tool"], call["args"]
    if tool == "find":
        fargs = {"label": args.get("label"), **({"near": args["near"]} if args.get("near") else {})}
        _, ids = Agent._find(ns, fargs, xy)
        return "goal", (ids or [None])[0], json.dumps(fargs, ensure_ascii=False)
    if tool == "go_to":
        oid = args.get("id")
        return "goal", (oid if mem.get(oid) else None), f"go_to {oid}"
    if tool == "ask_user":
        return "ask", None, args.get("question")
    return "refuse", None, f"{tool}: {args.get('reason') or args.get('id') or ''}"[:200]


def judge(cat: str, oid: str | None, ans: dict, mem, wc_only: bool = False) -> str:
    if cat != "goal":
        return cat
    if oid is None:
        return "goal_wrong"
    if ans["rule"] == "answer_id":
        ids = ans["ids_wc_only"] if wc_only and "ids_wc_only" in ans else ans["ids"]
        return "goal_ok" if oid in ids else "goal_wrong"
    o = mem.get(oid)
    return "goal_ok" if o is not None and o.label in ans["classes"] else "goal_wrong"


def score_rows(recs: list[dict], answers: dict, mem) -> list[dict]:
    ans = {a["n"]: a for a in answers["items"]}
    rows = []
    for r in recs:
        cat, oid, detail = target(r, mem, r["start"])
        a = ans[r["n"]]
        rows.append({"n": r["n"], "start": r["start"], "rep": r["rep"], "system": r["system"], "lang": r["lang"],
                     "cat": judge(cat, oid, a, mem), "cat_wc_only": judge(cat, oid, a, mem, wc_only=True),
                     "target": oid, "detail": detail, "question_form": a["question_form"],
                     "latency_s": r.get("latency_s")})
    return rows


def outcome_key(row: dict) -> tuple:
    return (row["cat"], row["target"])


def summarise(rows: list[dict]) -> dict:
    by = defaultdict(list)
    for r in rows:
        by[(r["lang"], r["system"])].append(r)
    out = {}
    for (lang, system), rs in sorted(by.items()):
        per = {}
        for n in sorted({r["n"] for r in rs}):
            x = [r for r in rs if r["n"] == n]
            cells = defaultdict(list)
            for r in x:
                cells[r["start"]].append(outcome_key(r))
            per[n] = {"counts": {c: sum(r["cat"] == c for r in x) for c in CATS},
                      "counts_wc_only": {c: sum(r["cat_wc_only"] == c for r in x) for c in CATS},
                      "repeat_consistent_starts": sum(len(set(v)) == 1 for v in cells.values()),
                      "distinct_outcomes": len({outcome_key(r) for r in x}),
                      "mode": Counter(outcome_key(r) for r in x).most_common(1)[0][0]}
        tot = {c: sum(r["cat"] == c for r in rs) for c in CATS}
        q = [r for r in rs if r["question_form"]]
        lat = sorted(r["latency_s"] for r in rs if r["latency_s"] is not None)
        out[f"{lang}:{system}"] = {
            "n": len(rs), "totals": tot, "totals_wc_only": {c: sum(r["cat_wc_only"] == c for r in rs) for c in CATS},
            "question_form": {c: sum(r["cat"] == c for r in q) for c in CATS},
            "repeat_consistent_cells": [sum(p["repeat_consistent_starts"] for p in per.values()), 3 * len(per)],
            "latency_median_s": lat[len(lat) // 2] if lat else None,
            "latency_p95_s": lat[min(len(lat) - 1, int(0.95 * (len(lat) - 1) + 0.5))] if lat else None,
            "per_sentence": per}
    return out


def paired(rows: list[dict], key_a: tuple, key_b: tuple) -> dict:
    """Per sentence: how many (start, rep) pairs have the same outcome (category and first object id)."""
    A = {(r["n"], r["start"], r["rep"]): outcome_key(r) for r in rows if (r["lang"], r["system"]) == key_a}
    B = {(r["n"], r["start"], r["rep"]): outcome_key(r) for r in rows if (r["lang"], r["system"]) == key_b}
    per = defaultdict(lambda: [0, 0])
    for k in A.keys() & B.keys():
        per[k[0]][0] += A[k] == B[k]
        per[k[0]][1] += 1
    return {n: v for n, v in sorted(per.items())}


def score(a) -> int:
    mem = si_offline.memory(a.objects)
    answers = json.loads(ANSWERS.read_text())
    recs = []
    for spec in a.runs:
        _, path = spec.split("=", 1)
        recs += [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]
    rows = score_rows(recs, answers, mem)
    out = {"summary": summarise(rows), "si_vs_mt": {}, "zh_vs_en": {}}
    for lang in ("zh", "en"):
        out["si_vs_mt"][lang] = paired(rows, (lang, "si"), (lang, "mt"))
    for system in ("si", "mt", "kw"):
        out["zh_vs_en"][system] = paired(rows, ("zh", system), ("en", system))
    out["rows"] = rows
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for k, v in out["summary"].items():
        print(k, v["totals"], "consistent", v["repeat_consistent_cells"], "lat", v["latency_median_s"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--system", choices=("si", "mt"), required=True)
    s.add_argument("--lang", choices=("zh", "en"), required=True)
    s.add_argument("--objects", type=Path, required=True)
    s.add_argument("--endpoint", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--out", type=Path, required=True)
    k = sub.add_parser("keyword")
    k.add_argument("--lang", choices=("zh", "en"), required=True)
    k.add_argument("--objects", type=Path, required=True)
    k.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("score")
    c.add_argument("--objects", type=Path, required=True)
    c.add_argument("--runs", nargs="+", required=True)
    c.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    return {"send": send, "keyword": keyword, "score": score}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
