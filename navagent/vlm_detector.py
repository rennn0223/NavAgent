"""VLM object detector (SPEC M2): ask the local multimodal model to ground a fixed vocabulary.

Stdlib only. The caller passes an encoded image (PNG/JPEG bytes); the model answers with JSON boxes in
Qwen's 0-1000 normalised coordinates, converted here to the 0-1 boxes the OWLv2 detector uses, so the
same ``lift`` / mapping code serves both. Labels outside the vocabulary are dropped. The model gives no
confidence, so every detection has score 1.0; mapping's multi-sighting rule filters one-off mistakes.
Thinking is off and no reasoning text is stored or printed (shared rule).
"""
from __future__ import annotations

import base64
import json
import re

from .labels import CLASSES, STRUCTURE
from .llm import ChatClient, LLMError

VOCAB = sorted({label for _, label in CLASSES} - STRUCTURE)
PROMPT = ("Detect every instance of these object classes in the image: {labels}. Answer only with JSON: a "
          "list of {{\"label\": <one of the classes>, \"bbox_2d\": [x1, y1, x2, y2]}}. Use an empty list if "
          "none is visible.")
GREEDY = {"temperature": 0.0}


def parse_boxes(text: str, vocab=VOCAB) -> list[dict]:
    """Model text -> [{"label", "score", "box" (0-1)}]. Tolerates code fences and surrounding prose;
    raises ValueError if no JSON list can be found."""
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise ValueError("no JSON list")
    items = json.loads(m.group(0))
    if not isinstance(items, list):
        raise ValueError("not a list")
    allowed = {v.lower(): v for v in vocab}
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        label = allowed.get(str(it.get("label", "")).strip().lower())
        box = it.get("bbox_2d")
        if label is None or not isinstance(box, list) or len(box) != 4:
            continue
        try:
            x0, y0, x1, y1 = (min(max(float(v), 0.0), 1000.0) / 1000.0 for v in box)
        except (TypeError, ValueError):
            continue
        if x1 <= x0 or y1 <= y0:
            continue
        out.append({"label": label, "score": 1.0, "box": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]})
    return out


class VlmDetector:
    kind = "vlm"

    def __init__(self, endpoint: str, model: str, vocab=VOCAB, timeout_s: float = 60.0):
        self.client = ChatClient(endpoint, model, sampling=GREEDY, max_tokens=1024, timeout_s=timeout_s,
                                 json_mode=False)
        self.vocab = list(vocab)
        self.prompt = PROMPT.format(labels=", ".join(self.vocab))

    def manifest(self) -> dict:
        return {"kind": self.kind, "model": self.client.model, "prompt": self.prompt, "vocab": self.vocab,
                "sampling": GREEDY, "coords": "qwen 0-1000"}

    def detect(self, image_bytes: bytes, mime: str = "image/png") -> tuple[list[dict], dict]:
        """Returns (detections, meta). Unparseable output gives no detections and meta["error"]."""
        url = f"data:{mime};base64," + base64.b64encode(image_bytes).decode()
        messages = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                                 {"type": "text", "text": self.prompt}]}]
        try:
            text, meta = self.client.chat(messages)
        except LLMError as e:
            return [], {"error": e.code}
        try:
            return parse_boxes(text, self.vocab), meta
        except ValueError as e:
            return [], {**meta, "error": "PARSE:" + str(e)}


VERIFY_PROMPT = ("The robot faces the object in the middle of this image. Which of these classes is that object? "
                 "Classes: {labels}. If it is none of them, answer \"none\". Answer only with JSON: "
                 "{{\"label\": \"<class or none>\"}}")


def parse_label(text: str, vocab) -> str:
    """Model text -> a vocabulary class or "none". Raises ValueError if unreadable."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object")
    got = str(json.loads(m.group(0)).get("label", "")).strip().lower()
    allowed = {v.lower(): v for v in vocab}
    return allowed.get(got, "none")


class VlmVerifier:
    """``verify`` for M3. The question is not leading: the model names the class of the object in front of
    the robot from the whole vocabulary (a yes/no question about one class was answered "yes" to a
    kiosk taken for a water cooler, run m3_20261212T..., l3-thirsty)."""

    def __init__(self, endpoint: str, model: str, vocab=VOCAB, timeout_s: float = 60.0):
        self.client = ChatClient(endpoint, model, sampling=GREEDY, max_tokens=100, timeout_s=timeout_s,
                                 json_mode=False)
        self.vocab = list(vocab)
        self.prompt = VERIFY_PROMPT.format(labels=", ".join(self.vocab))

    def manifest(self) -> dict:
        return {"kind": "vlm-classify-centre", "model": self.client.model, "prompt": self.prompt}

    def verify(self, image_bytes: bytes, label: str, mime: str = "image/jpeg") -> tuple[bool, dict]:
        url = f"data:{mime};base64," + base64.b64encode(image_bytes).decode()
        messages = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                                 {"type": "text", "text": self.prompt}]}]
        try:
            text, meta = self.client.chat(messages)
        except LLMError as e:
            return False, {"error": e.code}
        try:
            said = parse_label(text, self.vocab)
        except ValueError as e:
            return False, {**meta, "error": "PARSE:" + str(e)}
        return said == label, {**meta, "answer": said}
