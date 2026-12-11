"""Text-only LLM policy for the vision-navigation experiment (stdlib only).

The policy never sees pixels. Each step it gets the task goal, the detector's
structured output for the current camera frame, and its own recent action
history, and must answer with one strict-JSON action. The program validates the
answer; an invalid answer ends the episode (no retries, no repair), mirroring
NavAgent's "model proposes, program validates" contract.
"""
from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

ACTIONS = ("FORWARD", "TURN_LEFT", "TURN_RIGHT", "STOP")
FORWARD_M = 0.5
TURN_DEG = 30.0

SYSTEM = f"""You control a wheeled robot indoors using ONLY what an object detector reports from its front camera.
You have no map, no position, no depth sensor. Each turn you receive:
- goal: the object the robot must reach,
- detections: objects in the current camera image, each with label, confidence (0-1),
  bearing_deg (horizontal angle from image centre; positive = left, negative = right),
  size (fraction of image area), bottom (0 = top edge, 1 = bottom edge of the image; near objects reach the bottom),
- history: your previous actions and what you saw.
Choose exactly one action:
- FORWARD: drive {FORWARD_M} m straight ahead,
- TURN_LEFT / TURN_RIGHT: rotate {TURN_DEG:g} degrees in place,
- STOP: you believe the robot is next to the goal (goal is large in view, roughly centred, and reaching the bottom of the image).
If the goal is not visible, turn to search, or move forward to explore open space. Avoid driving into objects that fill the view.
Reply with strict JSON only: {{"action": "<one of {', '.join(ACTIONS)}>", "reason": "<short reason>"}}"""


class PolicyError(Exception):
    """Contract violation or transport failure; ends the episode."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _reject_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise PolicyError("DUPLICATE_KEY")
    return dict(pairs)


def parse_action(text: str) -> dict:
    """Strict contract: one JSON object, exactly the keys action/reason, known action."""
    try:
        obj = json.loads(text, object_pairs_hook=_reject_duplicates,
                         parse_constant=lambda c: (_ for _ in ()).throw(PolicyError("NON_FINITE")))
    except PolicyError:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise PolicyError("INVALID_JSON", type(exc).__name__) from None
    if not isinstance(obj, dict):
        raise PolicyError("NOT_OBJECT")
    if set(obj) != {"action", "reason"}:
        raise PolicyError("BAD_KEYS")
    if obj["action"] not in ACTIONS:
        raise PolicyError("UNKNOWN_ACTION")
    if not isinstance(obj["reason"], str) or len(obj["reason"]) > 500:
        raise PolicyError("BAD_REASON")
    return obj


def summarize(detections: list[dict], limit: int = 12) -> list[dict]:
    """Round and cap detector output so the prompt stays short and deterministic."""
    rows = sorted(detections, key=lambda d: -d["score"])[:limit]
    return [{"label": d["label"], "confidence": round(d["score"], 2), "bearing_deg": round(d["bearing_deg"], 1),
             "size": round(d["area_frac"], 3), "bottom": round(d["bottom"], 2)} for d in rows]


@dataclass
class LLMPolicy:
    endpoint: str = "http://127.0.0.1:8001/v1"
    model: str = "Qwen/Qwen4-35B-A3B-FP8"
    sampling: dict = field(default_factory=lambda: {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
                                                    "presence_penalty": 1.5, "repetition_penalty": 1.0})
    max_tokens: int = 256
    timeout: float = 60.0
    history_len: int = 6
    history: list = field(default_factory=list)

    def build_messages(self, goal: str, detections: list[dict]) -> list[dict]:
        user = {"goal": goal, "detections": summarize(detections), "history": self.history[-self.history_len:]}
        return [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]

    def request_body(self, messages: list[dict]) -> dict:
        return {"model": self.model, "messages": messages, "max_tokens": self.max_tokens,
                "response_format": {"type": "json_object"},
                "chat_template_kwargs": {"enable_thinking": False}, **self.sampling}

    def _post(self, body: dict) -> dict:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # no env proxies
        req = urllib.request.Request(self.endpoint.rstrip("/") + "/chat/completions",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                return json.load(resp)
        except TimeoutError:
            raise PolicyError("TIMEOUT") from None
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            raise PolicyError("PROVIDER_ERROR", type(exc).__name__) from None

    def decide(self, goal: str, detections: list[dict]) -> dict:
        """Returns a record with the request, raw visible reply, parsed action and usage. Raises PolicyError."""
        messages = self.build_messages(goal, detections)
        body = self.request_body(messages)
        t0 = time.monotonic()
        reply = self._post(body)
        latency = time.monotonic() - t0
        try:
            choice = reply["choices"][0]
            text = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError):
            raise PolicyError("BAD_RESPONSE") from None
        record = {"user": messages[1]["content"], "raw": text, "finish_reason": finish,
                  "usage": reply.get("usage", "unknown"), "latency_s": round(latency, 3)}
        if finish == "length":
            raise PolicyError("TRUNCATED")
        action = parse_action(text)
        record["action"] = action
        seen = [d["label"] for d in summarize(detections, 4)]
        self.history.append({"action": action["action"], "saw": seen})
        return record


def bearing_deg(cx_norm: float, hfov_deg: float) -> float:
    """Pinhole bearing for a normalised x in [0,1]; positive = left of centre."""
    half = math.radians(hfov_deg) / 2
    return -math.degrees(math.atan((cx_norm - 0.5) * 2 * math.tan(half)))
