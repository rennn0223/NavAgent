"""Rule baseline: instruction keywords -> candidate classes, and the S1g high-confidence gate. Stdlib.

Rules: experiments/v2.1_stage4/RULE_BASELINE.md (candidates) and S1_RULES.md section 3 (gate G1-G3), both fixed
by the user on 2026-12-13 before any speculation run. Shared by S1/S1g and the Stage-6 no-LLM baseline."""
from __future__ import annotations

import re

ALIASES = {
    "sofa": ["sofa", "couch", "沙發"],
    "information desk": ["information desk", "info desk", "help desk", "服務台", "服務臺", "詢問處", "服務中心"],
    "reception desk": ["reception desk", "reception", "front desk", "接待櫃台", "接待櫃檯", "接待處", "櫃台", "櫃檯"],
    "cabinet": ["cabinet", "file cabinet", "櫃子", "檔案櫃", "文件櫃"],
    "water cooler": ["water cooler", "water dispenser", "飲水機"],
    "desk": ["desk", "辦公桌", "書桌"],
    "table": ["table", "桌子", "茶几", "會議桌"],
    "chair": ["chair", "椅子"],
    "plant": ["plant", "plants", "植物", "盆栽"],
    "shelf": ["shelf", "rack", "shelves", "架子", "書架", "置物架"],
    "door": ["door", "門"],
    "box": ["box", "boxes", "箱子", "紙箱"],
    "barrier": ["barrier", "圍欄", "欄杆"],
}
_PUNCT = re.compile(r"[（）()，。、！？,.!?「」:：;；]")


def _spans(text: str, alias: str) -> list[tuple[int, int]]:
    if alias.isascii():
        pat = r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])"
    else:
        pat = re.escape(alias)
    return [(m.start(), m.end()) for m in re.finditer(pat, text)]


def match_classes(instruction: str, labels=None) -> list[str]:
    """Candidate classes for an instruction; ``labels`` limits to classes the memory can hold."""
    text = _PUNCT.sub(" ", instruction.lower())
    hits = [(a, b, cls) for cls, aliases in ALIASES.items() if labels is None or cls in labels
            for alias in aliases for a, b in _spans(text, alias)]
    keep = [h for h in hits if not any((o[0] <= h[0] and h[1] <= o[1]) and (o[1] - o[0]) > (h[1] - h[0]) for o in hits)]
    return sorted({cls for _, _, cls in keep})


def candidates(instruction: str, memory, near) -> list:
    """Memory objects of the matched classes, nearest (straight line) first. Empty -> fall back to S0."""
    out = []
    for cls in match_classes(instruction, set(memory.labels())):
        out += memory.find(cls, near, limit=10**6)
    return sorted(out, key=lambda o: (o.dist(*near), o.id))


# S1_RULES.md G2: position/relation, other/exclusion, attribute, ordinal and demonstrative words.
QUALIFIERS_ZH = [
    "旁邊", "旁的", "附近", "隔壁", "對面", "前面", "後面", "裡面", "外面", "左邊", "右邊", "左側", "右側", "靠近", "靠窗",
    "角落", "中間", "之間", "樓上", "樓下", "區",
    "另一", "另外", "別的", "其他", "不是", "不要", "除了", "換一",
    "大的", "小的", "最大", "最小", "最遠", "紅色", "藍色", "綠色", "白色", "黑色", "黃色", "灰色", "長的", "圓的", "高的",
    "矮的", "新的", "舊的",
    "第一", "第二", "第三", "第四", "第五",
    "那邊", "那裡", "那兒", "那個", "那張", "那台", "那臺", "那盆", "那組", "那間", "那些",
    "這邊", "這裡", "這兒", "這個", "這張", "這台", "這臺", "這盆", "這組", "這間", "這些",
]
QUALIFIERS_EN = [
    "next to", "near", "nearby", "beside", "by the", "behind", "in front", "opposite", "inside", "outside", "left",
    "right", "corner", "between", "area", "room", "upstairs", "downstairs",
    "another", "other", "not", "except", "different", "instead",
    "big", "bigger", "biggest", "large", "largest", "small", "smallest", "farthest", "red", "blue", "green", "white",
    "black", "yellow", "grey", "gray", "long", "round", "tall", "short", "new", "old",
    "first", "second", "third", "fourth", "fifth",
    "there", "that", "this", "those", "these", "that one", "this one",
]


def qualifiers(instruction: str) -> list[str]:
    """G2: qualifier words found in the instruction (English whole words, Chinese substrings)."""
    text = _PUNCT.sub(" ", instruction.lower())
    return [w for w in QUALIFIERS_ZH + QUALIFIERS_EN if _spans(text, w)]


def gate(instruction: str, labels) -> dict:
    """G1 (exactly one class) and G2 (no qualifier). G3 (a legal approach pose) is checked by the caller."""
    classes = match_classes(instruction, set(labels))
    q = qualifiers(instruction)
    if len(classes) != 1:
        return {"pass": False, "failed": "G1", "classes": classes, "qualifiers": q}
    if q:
        return {"pass": False, "failed": "G2", "classes": classes, "qualifiers": q}
    return {"pass": True, "failed": None, "classes": classes, "qualifiers": q}


# Check (b) (round 16, user decision 2026-12-16): relation words taken ONLY from the relation instructions of the
# development set (experiments/nav2_agent/tasks_m3.json, l2-*) and the Gate 1 set (experiments/gate1/relations_v2.json);
# not from N/K or the held-out set tasks_rel_v24.json. Source of each word in experiments/v2.4/checkb/WORDS.md.
RELATION_WORDS_ZH = ["旁邊", "旁的", "附近"]
RELATION_WORDS_EN = ["next to", "near", "beside", "by the"]


def relation_words(instruction: str) -> list[str]:
    """Relation words of the check-(b) list found in the instruction (English whole words, Chinese substrings)."""
    text = _PUNCT.sub(" ", instruction.lower())
    return [w for w in RELATION_WORDS_ZH + RELATION_WORDS_EN if _spans(text, w)]
