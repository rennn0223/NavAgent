"""v2.5 large bank generator (round 18 part 3 item 2, user approval 2026-12-17; PROPOSAL_single_intent.md section 5).

No model call, no simulator. Truth (the simulator object dump) defines the oracle memory v2.1 and the answers, as for
every task file. Answers are computed by rules written apart from find's ranking:
  class / kw_norel : every object of the class on this floor (class rule; no "answers" list);
  rel / rel_nokw   : objects of the target class whose box is within 1.0 m (box to box) of any reference-class box;
  seq              : one class per step (scoring seq-1), the last step's class is the target;
  unanswerable     : no target; expected NOT_FOUND / unanswerable.
Combination filters: reference objects have targets within find's near range (2.5 m), the answer set is non-empty and
not the whole class, box is excluded. Combinations where find's first result (near, from the start) is not an answer
are listed in mismatch.json and kept (user decision round 18). Items that overlap the formal 9 tasks, the
supplementary set or Q1-Q6 (normalised sentence, or (class, reference, start)) are removed and listed.
Split 30 % tune / 70 % test by (class, reference) combination; each file frozen with its SHA-256.

    /usr/bin/python3 experiments/v2.5/bank/gen_bank.py OBJECTS_JSON
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
from navagent.agent import Agent  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402

HERE = Path(__file__).resolve().parent
TPL = HERE / "templates.json"
OUT_TASKS = ROOT / "experiments/tasks"
YAW = {"c1": 180, "c2": 0, "c3": 180, "a2": 0, "b1": 0, "b2": 0}
NEAR_LABEL = {"coffee table": "table"}
VERSION = "1.0.0"


def norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def article(text: str) -> str:
    """English "a" before a vowel-initial class name becomes "an" (templates.json writes "a {Y}")."""
    import re
    return re.sub(r"\b([Aa]) (?=[aeiou])", lambda m: m.group(1) + "n ", text)


def box_dist(a, b) -> float:
    dx = max(b.box[0] - a.box[2], a.box[0] - b.box[2], 0.0)
    dy = max(b.box[1] - a.box[3], a.box[1] - b.box[3], 0.0)
    return math.hypot(dx, dy)


def near_dist(o, refs) -> float:
    """find's near distance (Agent._find): object centre to reference box, or reference centre to object box."""
    return min(min(o.dist(*r.center), r.dist(*o.center)) for r in refs if r.id != o.id)


def find_first(mem, label, near, xy):
    args = {"label": label, **({"near": near} if near else {})}
    _, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), args, xy)
    return (ids or [None])[0]


def combos(mem, labels, rule):
    objs = {lab: mem.find(lab, (0.0, 0.0), limit=10 ** 6) for lab in labels}
    out = []
    for y in labels:
        for x in labels:
            if x == y:
                continue
            ans = sorted(o.id for o in objs[y] if min(box_dist(o, r) for r in objs[x]) <= rule["relation_answer_m"])
            near = [o for o in objs[y] if near_dist(o, objs[x]) <= rule["find_near_m"]]
            if ans and len(ans) < len(objs[y]) and near:
                out.append({"target": y, "reference": x, "answers": ans,
                            "near_not_answer": sorted({o.id for o in near} - set(ans))})
    return out


def protected(objects_dump) -> tuple[set, set]:
    """Sentences and (class, reference, start xy) of the formal 9 tasks, the supplementary set and Q1-Q6."""
    files = [ROOT / "experiments/nav2_agent/tasks_m1.json", ROOT / "experiments/tasks/tasks_nk.json",
             ROOT / "experiments/tasks/tasks_supp_v24.json", ROOT / "experiments/tasks/tasks_rel_v24.json"]
    sents, triples = set(), set()
    for f in files:
        for t in json.loads(f.read_text())["tasks"]:
            if f.name == "tasks_m1.json" and t["id"] == "water-cooler-far":
                continue
            sents.add(norm(t["instruction"]))
            rel = t.get("relation") or {}
            ref = NEAR_LABEL.get(rel.get("reference"), rel.get("reference"))
            triples.add((t["target_class"], ref, (round(t["start"]["x"], 2), round(t["start"]["y"], 2))))
    return sents, triples


def build(objects: Path) -> dict:
    T = json.loads(TPL.read_text())
    rule = T["rules"]
    rng = random.Random(rule["seed"])
    from memory_versions import floor_filter
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    labels = [lab for lab in mem.labels() if lab not in rule["excluded_classes"]]
    starts = T["starts"]
    names, tpl = T["names"], T["templates"]
    C = combos(mem, labels, rule)
    items = []

    def add(kind, lang, text, start, unit, **kw):
        x, y = starts[start]
        items.append({"kind": kind, "lang": lang, "instruction": text, "start_name": start,
                      "start": {"x": x, "y": y, "yaw_deg": YAW[start]}, "unit": unit, **kw})

    fill = lambda t, lang, **k: article(t.format(**{a: names[lang][b] for a, b in k.items()}))
    for y in labels:
        for s in starts:
            for lang in ("zh", "en"):
                for i in rng.sample(range(len(tpl["class"][lang])), 3):
                    add("class", lang, fill(tpl["class"][lang][i], lang, Y=y), s, ["class", y], target_class=y,
                        template=["class", lang, i], expect={"steps": [{"class": y, "near": None}]})
    for c in C:
        y, x = c["target"], c["reference"]
        for s in starts:
            for lang in ("zh", "en"):
                i = rng.randrange(len(tpl["rel"][lang]))
                add("rel", lang, fill(tpl["rel"][lang][i], lang, Y=y, X=x), s, ["rel", y, x], target_class=y,
                    relation={"target": y, "reference": x}, answers=c["answers"], template=["rel", lang, i],
                    expect={"steps": [{"class": y, "near": x}]})
    rel_items = [it for it in items if it["kind"] == "rel"]
    for k, it in enumerate(rng.sample(rel_items, 100)):
        lang, i0 = it["lang"], it["template"][2]
        i = rng.choice([j for j in range(len(tpl["rel"][lang])) if j != i0])
        it["pair_id"] = f"para{k:03d}"
        y, x = it["relation"]["target"], it["relation"]["reference"]
        add("rel", lang, fill(tpl["rel"][lang][i], lang, Y=y, X=x), it["start_name"], it["unit"], target_class=y,
            relation=dict(it["relation"]), answers=it["answers"], template=["rel", lang, i], expect=it["expect"],
            pair_id=it["pair_id"])
    seqs = rng.sample([(a, b) for a in labels for b in labels if a != b], 20)
    for a, b in seqs:
        for s in rng.sample(sorted(starts), 3):
            for lang in ("zh", "en"):
                i = rng.randrange(len(tpl["seq"][lang]))
                add("seq", lang, fill(tpl["seq"][lang][i], lang, A=a, B=b), s, ["seq", a, b], target_class=b,
                    sequence=[{"target_class": a}, {"target_class": b}], template=["seq", lang, i],
                    expect={"steps": [{"class": a, "near": None}, {"class": b, "near": None}]})
    for c, s in rng.sample([(c, s) for c in C for s in starts], 50):
        y, x = c["target"], c["reference"]
        for lang in ("zh", "en"):
            i = rng.randrange(len(tpl["rel_nokw"][lang]))
            add("rel_nokw", lang, fill(tpl["rel_nokw"][lang][i], lang, Y=y, X=x), s, ["rel", y, x], target_class=y,
                relation={"target": y, "reference": x}, answers=c["answers"], template=["rel_nokw", lang, i],
                expect={"steps": [{"class": y, "near": x}]})
    for y, s in rng.sample([(y, s) for y in labels for s in starts], 50):
        for lang in ("zh", "en"):
            i = rng.randrange(len(tpl["kw_norel"][lang]))
            add("kw_norel", lang, fill(tpl["kw_norel"][lang][i], lang, Y=y), s, ["class", y], target_class=y,
                template=["kw_norel", lang, i], expect={"steps": [{"class": y, "near": None}]})
    for lang in ("zh", "en"):
        for i, (text, sub) in enumerate(tpl["unanswerable"][lang]):
            for s in rng.sample(sorted(starts), 3):
                add("unanswerable", lang, text, s, ["unans", lang, i], target_class=None, subtype=sub,
                    template=["unanswerable", lang, i], expect={"unanswerable": True})

    # non-overlap with the formal 9, supplementary and Q1-Q6 tasks
    sents, triples = protected(objects)
    removed, kept = [], []
    for it in items:
        ref = (it.get("relation") or {}).get("reference")
        tri = (it.get("target_class"), ref, (round(it["start"]["x"], 2), round(it["start"]["y"], 2)))
        why = "sentence" if norm(it["instruction"]) in sents else "triple" if tri in triples else None
        (removed if why else kept).append(dict(it, overlap=why) if why else it)
    items = kept

    # find's first result (from the start; near for relation kinds) vs the answer rule
    mismatch = []
    for it in items:
        xy = (it["start"]["x"], it["start"]["y"])
        if it["kind"] in ("rel", "rel_nokw"):
            f = find_first(mem, it["target_class"], it["relation"]["reference"], xy)
            it["find_first"] = f
            if f not in it["answers"]:
                mismatch.append({"target": it["target_class"], "reference": it["relation"]["reference"],
                                 "start": it["start_name"], "find_first": f, "answers": it["answers"]})
        elif it["kind"] in ("class", "kw_norel"):
            it["find_first"] = find_first(mem, it["target_class"], None, xy)
    mm = {json.dumps(m, sort_keys=True): m for m in mismatch}

    # split by unit, per family
    units = sorted({json.dumps(it["unit"]) for it in items})
    tune_units = set()
    for fam in ("class", "rel", "seq", "unans"):
        us = [u for u in units if json.loads(u)[0] == fam]
        rng.shuffle(us)
        tune_units |= set(us[:round(rule["split"]["tune"] * len(us))])
    for n, it in enumerate(items):
        it["id"] = f"B{n:04d}"
    split = {"tune": [it for it in items if json.dumps(it["unit"]) in tune_units],
             "test": [it for it in items if json.dumps(it["unit"]) not in tune_units]}
    return {"items": items, "split": split, "combos": C, "removed": removed, "mismatch": list(mm.values()),
            "labels": labels}


def write(res: dict, objects: Path) -> dict:
    out = {}
    tpl_sha = hashlib.sha256(TPL.read_bytes()).hexdigest()
    for part, items in res["split"].items():
        doc = {"version": VERSION, "part": part,
               "note": "v2.5 large bank (round 18; PROPOSAL_single_intent.md section 5). Generated by "
                       "experiments/v2.5/bank/gen_bank.py from templates.json; frozen, do not edit (new version).",
               "templates_sha256": tpl_sha,
               "defaults": {"success_radius_m": 1.0, "max_turns": 20, "memory_version": "v2.1"},
               "tasks": [{k: v for k, v in it.items() if k != "unit"} for it in items]}
        f = OUT_TASKS / f"tasks_bank_v25_{part}.json"
        f.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        (OUT_TASKS / f"tasks_bank_v25_{part}.sha256").write_text(f"{sha}  {f.name}\n")
        out[part] = {"n": len(items), "sha256": sha}
    res_dir = HERE / "results"
    res_dir.mkdir(exist_ok=True)
    from collections import Counter
    summary = {"version": VERSION, "templates_sha256": tpl_sha, "parts": out,
               "counts": {p: dict(Counter(f'{it["kind"]}/{it["lang"]}' for it in its)) for p, its in res["split"].items()},
               "combos": len(res["combos"]), "removed_overlap": len(res["removed"]),
               "mismatch_combo_starts": len(res["mismatch"])}
    (res_dir / "bank_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    (res_dir / "overlap_removed.json").write_text(json.dumps(
        [{k: it[k] for k in ("kind", "lang", "instruction", "start_name", "target_class", "overlap")} | {
            "reference": (it.get("relation") or {}).get("reference")} for it in res["removed"]],
        ensure_ascii=False, indent=1) + "\n")
    (res_dir / "mismatch.json").write_text(json.dumps(
        {"note": "find first result (near, 2.5 m ranking, from the start) not in the 1.0 m answer set; kept in the bank",
         "combos": res["combos"], "combo_starts": res["mismatch"]}, ensure_ascii=False, indent=1) + "\n")
    return summary


def sample_review(items: list[dict], n: int = 75, seed: int = 25) -> list[dict]:
    """Stratified (kind x lang) sample, proportional with at least one per stratum, for the user's manual check."""
    rng = random.Random(seed)
    strata: dict = {}
    for it in items:
        strata.setdefault((it["kind"], it["lang"]), []).append(it)
    keys = sorted(strata)
    quota = {k: max(1, round(n * len(strata[k]) / len(items))) for k in keys}
    while sum(quota.values()) > n:
        k = max(keys, key=lambda k: (quota[k], k))
        quota[k] -= 1
    while sum(quota.values()) < n:
        k = max(keys, key=lambda k: (len(strata[k]) - quota[k], k))
        quota[k] += 1
    out = []
    for k in keys:
        out += sorted(rng.sample(strata[k], quota[k]), key=lambda it: it["id"])
    return out


def review_md(sample: list[dict], labels_n: dict) -> str:
    kinds = {"class": "類別", "rel": "關係（有關鍵字）", "rel_nokw": "關係（沒有關鍵字）", "kw_norel": "有關鍵字、沒有關係",
             "seq": "兩步", "unanswerable": "不該答"}
    lines = ["# v2.5 大題庫人工抽查（75 題）", "",
             "分層隨機抽樣（題型 × 語言，依比例，每層至少 1 題，種子 25），抽自調整用與最終測試兩部分。",
             "請確認句子自然、答案正確。可以直接在「意見」欄寫，或回覆題號。", "",
             "- 「答案」：類別題是本層所有該類物件；關係題是離參照類任一物件 1.0 m 內（box 對 box）的目標物件；"
             "兩步題依序各一類；不該答 = 應回報找不到、不開車。",
             "- 「find 第一名」：程式從起點照 find 排序的第一個結果（關係題帶 near）。不在答案內的標 ✗。", "",
             "| 題號 | 題型 | 句子 | 類別 | 參照 | 起點 | 答案 | find 第一名 | 意見 |", "|---|---|---|---|---|---|---|---|---|"]
    for it in sample:
        rel = it.get("relation") or {}
        if it["kind"] == "unanswerable":
            ans = f'不該答（{it["subtype"]}）'
        elif it["kind"] == "seq":
            ans = " → ".join(s["target_class"] for s in it["sequence"])
        elif it.get("answers"):
            ans = "、".join(it["answers"])
        else:
            ans = f'本層所有 {it["target_class"]}（{labels_n[it["target_class"]]} 個）'
        ff = it.get("find_first")
        mark = "" if not ff or not it.get("answers") or ff in it["answers"] else " ✗"
        lines.append(f'| {it["id"]} | {kinds[it["kind"]]} | {it["instruction"]} | {it.get("target_class") or "—"} | '
                     f'{rel.get("reference") or "—"} | {it["start_name"]} | {ans} | {(ff or "—") + mark} | |')
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    objects = Path((argv or sys.argv[1:])[0])
    res = build(objects)
    summary = write(res, objects)
    from memory_versions import floor_filter
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    labels_n = {lab: len(mem.find(lab, (0.0, 0.0), limit=10 ** 6)) for lab in res["labels"]}
    sample = sample_review(res["items"])
    (HERE / "REVIEW_SAMPLE_75.md").write_text(review_md(sample, labels_n))
    (HERE / "results" / "review_sample_ids.json").write_text(json.dumps([it["id"] for it in sample]) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
