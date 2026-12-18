"""Spoken-sentence offline test (round 22 【三】, user decision 2026-12-18): preparation only, nothing is sent until the
user's sentence file and the predictions are frozen. No simulator; the 35B service is used only by `send`.

Sentence file (FORMAT.md): the bank item format (si_offline.py) plus an optional "oov" list per item:
  {"word": <the out-of-label word as said>, "class": <the known label it should map to, or null if none>}.

  check    : validate the file; count items per kind/lang; list oov words and whether the keyword aliases cover them.
  send     : 35B single-intent (si 1.1.0, SYSTEM_SI), via si_offline.send. Refused unless the sentence file and the
             predictions file are frozen (their .sha256 match and git has them committed and unmodified), and only once
             per output file (an interrupted run may resume).
  keyword  : the keyword rule (si_offline.keyword).
  score    : si_offline.score_item per item, plus the oov table: mapped / asked / refused / wrong / invalid.

    python3 experiments/v2.5/spoken/spoken_offline.py check --tasks T
    python3 experiments/v2.5/spoken/spoken_offline.py send --tasks T --objects O --endpoint E --model M --out OUT.jsonl
    python3 experiments/v2.5/spoken/spoken_offline.py keyword --tasks T --objects O --out KW.jsonl
    python3 experiments/v2.5/spoken/spoken_offline.py score --tasks T --objects O --runs 35B=OUT.jsonl kw=KW.jsonl --out S.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import si_offline  # noqa: E402
from navagent import rules  # noqa: E402

ROOT = si_offline.ROOT
KINDS = ("class", "rel", "rel_nokw", "kw_norel", "seq", "unanswerable")
LANGS = ("zh", "en")
STARTS = {"c1": {"x": -3.0, "y": -6.0, "yaw_deg": 180}, "c2": {"x": 2.5, "y": 0.0, "yaw_deg": 0},
          "c3": {"x": -2.0, "y": 5.0, "yaw_deg": 180}, "a2": {"x": 3.1, "y": 4.35, "yaw_deg": 0},
          "b1": {"x": -6.0, "y": 8.0, "yaw_deg": 0}, "b2": {"x": 1.5, "y": -4.75, "yaw_deg": 0}}
ASK_MARKS = ("?", "？", "嗎", "是不是", "是否", "did you mean", "do you mean", "would you like", "could you",
             "can you clarify", "which one")
PREDICTIONS = HERE / "PREDICTIONS_v25_spoken.md"


def validate(doc: dict, labels) -> list[str]:
    """Problems in a sentence file (empty list = valid). labels: the known labels (memory v2.1)."""
    errs = []
    if not doc.get("version"):
        errs.append("missing version")
    ids = set()
    for i, t in enumerate(doc.get("tasks", [])):
        w = t.get("id", f"#{i}")
        if w in ids:
            errs.append(f"{w}: duplicate id")
        ids.add(w)
        if t.get("kind") not in KINDS:
            errs.append(f"{w}: kind {t.get('kind')!r}")
        if t.get("lang") not in LANGS:
            errs.append(f"{w}: lang {t.get('lang')!r}")
        if not str(t.get("instruction", "")).strip():
            errs.append(f"{w}: empty instruction")
        if t.get("start_name") not in STARTS:
            errs.append(f"{w}: start_name {t.get('start_name')!r}")
        exp = t.get("expect") or {}
        if t.get("kind") == "unanswerable":
            if exp.get("unanswerable") is not True:
                errs.append(f"{w}: unanswerable item needs expect.unanswerable true")
        else:
            steps = exp.get("steps") or []
            if not steps:
                errs.append(f"{w}: expect.steps empty")
            for s in steps:
                if s.get("class") not in labels:
                    errs.append(f"{w}: expect class {s.get('class')!r} not a known label")
                if s.get("near") is not None and s["near"] not in labels:
                    errs.append(f"{w}: expect near {s['near']!r} not a known label")
            if t.get("kind") in ("rel", "rel_nokw") and not t.get("answers"):
                errs.append(f"{w}: relation item needs answers")
            if t.get("kind") in ("class", "kw_norel") and t.get("target_class") not in labels:
                errs.append(f"{w}: target_class {t.get('target_class')!r}")
        for o in t.get("oov") or []:
            if not str(o.get("word", "")).strip():
                errs.append(f"{w}: oov without word")
            if o.get("class") is not None and o["class"] not in labels:
                errs.append(f"{w}: oov class {o['class']!r} not a known label")
    return errs


def with_starts(doc: dict) -> dict:
    """Fill start coordinates from start_name (the bank's start table)."""
    for t in doc["tasks"]:
        t.setdefault("start", dict(STARTS[t["start_name"]]))
    return doc


def asks(text: str | None) -> bool:
    """A single-intent refusal phrased as a clarification question (the 'asked' class; approximate: the
    single-intent prompt has no ask tool, so a question can only appear inside the unanswerable text)."""
    low = (text or "").lower()
    return any(m in low for m in ASK_MARKS)


def oov_outcome(t: dict, rec: dict | None) -> list[dict]:
    """One row per oov word: mapped (the intent has a step of the word's class), asked, refused, wrong (some other
    class, or any step when the word has no counterpart), or invalid."""
    out = []
    for o in t.get("oov") or []:
        row = {"id": t["id"], "word": o["word"], "class": o.get("class"), "lang": t["lang"]}
        if not rec or not rec.get("valid"):
            row["outcome"] = "invalid"
        else:
            it = rec["intent"]
            classes = [s["class"] for s in it.get("steps") or []]
            if it.get("unanswerable") is not None and not classes:
                row["outcome"] = "asked" if asks(it["unanswerable"]) else "refused"
            elif o.get("class") is not None and o["class"] in classes:
                row["outcome"] = "mapped"
            else:
                row["outcome"] = "wrong"
        row["ok"] = (row["outcome"] == "mapped") if o.get("class") else row["outcome"] in ("asked", "refused")
        out.append(row)
    return out


def alias_covered(word: str, cls: str | None) -> bool:
    low = word.lower()
    return any(low == a.lower() or a.lower() in low for c, al in rules.ALIASES.items() for a in al
               if cls is None or c == cls)


def frozen(path: Path) -> str | None:
    """None if path is frozen: PATH.sha256 (or the .sha256 next to it with the stem) matches, and git has the file
    committed and unmodified; else the reason."""
    sha = path.with_suffix(".sha256")
    if not sha.exists():
        return f"{sha.name} missing"
    want = sha.read_text().split()[0]
    if hashlib.sha256(path.read_bytes()).hexdigest() != want:
        return f"{path.name} does not match {sha.name}"
    for p in (path, sha):
        r = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", str(p)], capture_output=True,
                           text=True)
        tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", str(p)],
                                 capture_output=True, text=True).returncode == 0
        if r.stdout.strip() or not tracked:
            return f"{p.name} not committed"
    return None


def check(a) -> int:
    doc = json.loads(a.tasks.read_text())
    labels = si_offline.memory(a.objects).labels() if a.objects else list(rules.ALIASES)
    errs = validate(doc, labels)
    n = defaultdict(int)
    for t in doc.get("tasks", []):
        n[f"{t.get('kind')}/{t.get('lang')}"] += 1
    oov = [{"id": t["id"], "word": o["word"], "class": o.get("class"),
            "alias_covered": alias_covered(o["word"], o.get("class"))} for t in doc.get("tasks", [])
           for o in t.get("oov") or []]
    print(json.dumps({"version": doc.get("version"), "n": len(doc.get("tasks", [])), "per_kind_lang": dict(n),
                      "oov": oov, "problems": errs}, ensure_ascii=False, indent=1))
    return 1 if errs else 0


def send(a) -> int:
    for p in (a.tasks, PREDICTIONS):
        why = frozen(p)
        if why:
            raise SystemExit(f"refused: {why} (freeze the sentence file and the predictions first)")
    if a.out.exists():
        done = {json.loads(x)["id"] for x in a.out.read_text().splitlines() if x.strip()}
        if {t["id"] for t in json.loads(a.tasks.read_text())["tasks"]} <= done:
            raise SystemExit(f"refused: {a.out} already holds a complete run (one run only)")
    tmp = a.out.with_suffix(".tasks.json")
    tmp.write_text(json.dumps(with_starts(json.loads(a.tasks.read_text())), ensure_ascii=False))
    a.tasks, a.prompt = tmp, None
    try:
        return si_offline.send(a)
    finally:
        tmp.unlink(missing_ok=True)


def keyword(a) -> int:
    return si_offline.keyword(a)


def score_runs(tasks: list[dict], runs: dict[str, dict], mem) -> dict:
    out = {"n": len(tasks), "runs": {}}
    for name, recs in runs.items():
        rows = [si_offline.score_item(t, recs.get(t["id"]), mem) for t in tasks]
        agg = defaultdict(lambda: defaultdict(int))
        for r in rows:
            for key in ("all", r["kind"], f'{r["kind"]}/{r["lang"]}', f'lang/{r["lang"]}'):
                agg[key]["n"] += 1
                agg[key]["correct"] += bool(r.get("correct"))
                agg[key]["invalid"] += not r["valid"]
        ov = [x for t in tasks for x in oov_outcome(t, recs.get(t["id"]))]
        table = defaultdict(lambda: defaultdict(int))
        for x in ov:
            k = "has_class" if x["class"] else "no_class"
            table[k][x["outcome"]] += 1
            table[k]["n"] += 1
            table[k]["ok"] += x["ok"]
        lat = sorted(r["latency_s"] for r in recs.values() if r.get("latency_s") is not None)
        out["runs"][name] = {"groups": {k: dict(v) for k, v in sorted(agg.items())},
                             "oov": {k: dict(v) for k, v in table.items()}, "oov_rows": ov,
                             "latency_median_s": lat[len(lat) // 2] if lat else None,
                             "wrong": [r for r in rows if not r.get("correct")]}
    return out


def score(a) -> int:
    tasks = with_starts(json.loads(a.tasks.read_text()))["tasks"]
    runs = {}
    for spec in a.runs:
        name, path = spec.split("=", 1)
        runs[name] = {json.loads(x)["id"]: json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()}
    out = score_runs(tasks, runs, si_offline.memory(a.objects))
    out["tasks"] = a.tasks.name
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for name, r in out["runs"].items():
        print(name, {k: f'{v["correct"]}/{v["n"]}' for k, v in r["groups"].items() if "/" not in k},
              "oov", r["oov"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--tasks", type=Path, required=True)
    c.add_argument("--objects", type=Path, default=None)
    s = sub.add_parser("send")
    s.add_argument("--tasks", type=Path, required=True)
    s.add_argument("--objects", type=Path, required=True)
    s.add_argument("--endpoint", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--out", type=Path, required=True)
    k = sub.add_parser("keyword")
    k.add_argument("--tasks", type=Path, required=True)
    k.add_argument("--objects", type=Path, default=None)
    k.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("score")
    r.add_argument("--tasks", type=Path, required=True)
    r.add_argument("--objects", type=Path, required=True)
    r.add_argument("--runs", nargs="+", required=True)
    r.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    return {"check": check, "send": send, "keyword": keyword, "score": score}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
