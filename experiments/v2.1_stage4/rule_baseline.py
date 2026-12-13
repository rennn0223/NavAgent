"""Rule baseline: instruction keywords -> candidate classes (RULE_BASELINE.md, user decision 2026-12-13). Stdlib."""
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
