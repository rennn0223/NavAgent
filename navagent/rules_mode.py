"""Rule mode for the chat front end (navagent-chat --model rules): no model service at all. Stdlib only.

The intent comes from the keyword baseline of the round-23 colloquial test: ``keyword_intent`` and ``_positions``
below are copied unchanged from experiments/v2.5/si_offline.py (git blob 38ac493f, the version pinned in
colloquial.py KW_BLOBS) and use navagent/rules.py (blob a69536e0) as is. The copy exists because the installed
package has no experiments/ directory; tests/test_rules_mode.py checks that both give identical intents on every
bank item and colloquial sentence. This is NOT a language model: a sentence without a class keyword is not guessed.
"""
from __future__ import annotations

import json
import re

from . import rules
from .agent import SYSTEM_SI

MODEL_NAME = "rules"
SOURCE = {"keyword_intent": "experiments/v2.5/si_offline.py@38ac493f", "rules": "navagent/rules.py@a69536e0"}
CANT = "RULES_CANNOT_PARSE"
NO_MULTI = "RULES_NO_MULTI_TURN"

SEQ_ZH = ("先", "再", "然後", "之後")
SEQ_EN = ("first", "then", "and then")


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


class RulesClient:
    """Stands where the chat client would: answers the single-intent prompt with the keyword rule. A sentence the
    rule cannot parse becomes a refusal (CANT); a multi-turn prompt (after a fallback) is given up (NO_MULTI)."""

    def chat(self, messages: list[dict]) -> tuple[str, dict]:
        obs = json.loads(messages[1]["content"])
        if messages[0]["content"] != SYSTEM_SI:
            return json.dumps({"tool": "give_up", "args": {"reason": NO_MULTI}, "note": ""}), {"model_served": "rules"}
        intent = keyword_intent(obs["instruction"], obs["known_labels"])
        if intent["unanswerable"] is not None:
            intent = {"steps": [], "unanswerable": CANT}
        return json.dumps(intent, ensure_ascii=False), {"model_served": "rules"}

    def manifest(self) -> dict:
        return {"model": MODEL_NAME, "kind": "keyword rule, not a language model", "source": SOURCE}
