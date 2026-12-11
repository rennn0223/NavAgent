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

POLICY_VERSION = "0.5.0"
AHEAD_DEG = 20.0  # |bearing| within this counts as "ahead". Must exceed TURN_DEG/2 with margin, or a target near the
# boundary flips side on every turn (v0.3 used 15 and oscillated at +-15.x deg: turns are 29.5 deg and the camera
# sits 0.3 m ahead of the rotation axis, so bearings shift by slightly less than the turn).

SYSTEM = f"""You control a wheeled robot indoors using ONLY what an object detector reports from its front camera.
You have no map, no position, no depth sensor. Each turn you receive:
- goal: the object the robot must reach,
- goal_view: the goal detection to steer by (label exactly the goal; if several, the one ahead or nearest the
  centre; count = how many goal detections), or null if the goal is not detected.
  It has side ("ahead", "left" or "right"), near (true when the goal is right in front of the robot), bearing_deg (positive = left, negative = right), size (fraction of
  image area) and bottom (0 = top edge, 1 = bottom edge; near objects reach the bottom),
- obstacles_ahead: labels of non-goal objects that are close and in the robot's path (they reach the bottom of the
  image near the centre); driving FORWARD into them will be blocked,
- detections: all objects in the current camera image (label, confidence, bearing_deg, size, bottom),
- history: your previous actions, the goal bearing you saw before each (null = goal not seen), and
  "blocked": true when a FORWARD did not move the robot (something is in the way).
Choose exactly one action:
- FORWARD: drive {FORWARD_M} m straight ahead,
- TURN_LEFT / TURN_RIGHT: rotate {TURN_DEG:g} degrees in place,
- STOP: the robot is next to the goal.
Rules:
1. Only goal_view counts as the goal. Objects with a different label are NOT the goal, even if they look similar
   (e.g. a reception desk is not an information desk). Never STOP unless goal_view is not null.
2. If goal_view.side is "ahead", choose FORWARD (or STOP if goal_view.near). Do not turn to fine-tune: a {TURN_DEG:g}-degree
   turn is larger than the "ahead" window and will overshoot.
3. If goal_view.side is "left", TURN_LEFT; if "right", TURN_RIGHT.
4. STOP only when goal_view.side is "ahead" and goal_view.near is true. If near but not ahead, turn toward it.
5. If goal_view is null, explore: keep turning in ONE direction to scan; after a full scan (12 turns) without the goal,
   move FORWARD toward open space (avoid objects that fill the view) and scan again. Do not alternate left/right.
6. If obstacles_ahead is not empty, do not FORWARD: turn toward the goal side (or away from the obstacle if the goal
   is not visible) and go around it.
7. If your last FORWARD was blocked, do not FORWARD again: turn once (toward the goal side if known, else either way),
   then FORWARD to go around the obstacle.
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


NEAR_BOTTOM = 0.95  # v0.4 stopped at 1.08 m with bottom 0.90 / size 0.28 (success radius 1.0 m)
NEAR_SIZE = 0.15


def goal_view(goal: str, detections: list[dict]) -> dict | None:
    """The goal detection to steer by: label equals the goal (case-insensitive).

    Among goal detections inside the AHEAD_DEG window take the largest; otherwise the one nearest the image
    centre. v0.2 always took the largest, and with several sofas in view each turn made a different sofa the
    largest, so the robot alternated left/right forever. Nearest-centre converges: one TURN_DEG turn brings a
    target at AHEAD_DEG < |b| <= 45 inside the window.
    """
    want = goal.strip().lower()
    hits = [d for d in detections if d["label"].strip().lower() == want]
    if not hits:
        return None
    ahead = [d for d in hits if abs(d["bearing_deg"]) <= AHEAD_DEG]
    d = max(ahead, key=lambda d: d["area_frac"]) if ahead else min(hits, key=lambda d: abs(d["bearing_deg"]))
    b = d["bearing_deg"]
    side = "ahead" if abs(b) <= AHEAD_DEG else ("left" if b > 0 else "right")
    near = d["bottom"] >= NEAR_BOTTOM and d["area_frac"] >= NEAR_SIZE
    return {"side": side, "near": near, "bearing_deg": round(b, 1), "size": round(d["area_frac"], 3),
            "bottom": round(d["bottom"], 2), "count": len(hits)}


OBSTACLE_BOTTOM = 0.9   # box reaches the bottom 10 % of the image: the object is at the robot's feet
OBSTACLE_BEARING = 25.0  # roughly the robot's width at that range for a 90 deg camera
OBSTACLE_SIZE = 0.1


def obstacles_ahead(goal: str, detections: list[dict]) -> list[str]:
    """Non-goal objects close in front, from the same detections (vision only; v0.4 drove into a sofa 2x)."""
    want = goal.strip().lower()
    out = [d["label"] for d in detections if d["label"].strip().lower() != want and d["bottom"] >= OBSTACLE_BOTTOM
           and abs(d["bearing_deg"]) <= OBSTACLE_BEARING and d["area_frac"] >= OBSTACLE_SIZE]
    return sorted(set(out))


@dataclass
class LLMPolicy:
    endpoint: str = "http://127.0.0.1:8001/v1"
    model: str = "Qwen/Qwen4-35B-A3B-FP8"
    sampling: dict = field(default_factory=lambda: {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
                                                    "presence_penalty": 1.5, "repetition_penalty": 1.0})
    max_tokens: int = 256
    timeout: float = 60.0
    history_len: int = 8
    history: list = field(default_factory=list)

    def build_messages(self, goal: str, detections: list[dict]) -> list[dict]:
        user = {"goal": goal, "goal_view": goal_view(goal, detections),
                "obstacles_ahead": obstacles_ahead(goal, detections), "detections": summarize(detections),
                "history": self.history[-self.history_len:]}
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

    def note_blocked(self) -> None:
        """Called by the runner when the last FORWARD did not move the robot (motion feedback, not pose)."""
        if self.history and self.history[-1]["action"] == "FORWARD":
            self.history[-1]["blocked"] = True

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
        gv = goal_view(goal, detections)
        self.history.append({"action": action["action"], "goal_bearing": gv["bearing_deg"] if gv else None})
        return record


def bearing_deg(cx_norm: float, hfov_deg: float) -> float:
    """Pinhole bearing for a normalised x in [0,1]; positive = left of centre."""
    half = math.radians(hfov_deg) / 2
    return -math.degrees(math.atan((cx_norm - 0.5) * 2 * math.tan(half)))
