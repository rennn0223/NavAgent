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

POLICY_VERSION = "0.9.0"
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
- goal_memory: when goal_view is null but the goal was seen within the last 3 steps, where it should be now
  ({"steps_ago", "side", "expected_bearing_deg"}, already corrected for your turns since), else null,
- turns_in_a_row: how many TURN actions you have taken since your last FORWARD (counted by the program),
- history: your previous actions, the goal bearing and goal_near you saw before each (null = goal not seen),
  "obstacle": true when obstacles_ahead was not empty at that step, and
  "blocked": true when a FORWARD did not move the robot (something is in the way).
Choose exactly one action:
- FORWARD: drive {FORWARD_M} m straight ahead,
- TURN_LEFT / TURN_RIGHT: rotate {TURN_DEG:g} degrees in place,
- STOP: the robot is next to the goal.
Rules:
1. Only goal_view counts as the goal. Objects with a different label are NOT the goal, even if they look similar
   (e.g. a reception desk is not an information desk). Never STOP unless goal_view is not null.
2. If goal_view.side is "ahead", choose FORWARD (or STOP per rule 4). Do not turn to fine-tune: a {TURN_DEG:g}-degree
   turn is larger than the "ahead" window and will overshoot.
3. If goal_view.side is "left", TURN_LEFT; if "right", TURN_RIGHT.
4. Final approach: the camera cannot see the last metre in front of the robot, so "near" first appears about 1 m
   away. When goal_view.near is true and ahead, FORWARD once more. STOP when goal_view.near is true and ahead AND
   your previous action was a FORWARD whose history entry has goal_near true (or was blocked).
   If near but not ahead, turn toward it.
5a. Detector flicker: if goal_view is null but goal_memory is not null, the goal is probably still there:
   FORWARD if goal_memory.side is "ahead", otherwise turn toward goal_memory.side. Do not start a scan.
5. If goal_view is null and goal_memory is null, explore: keep turning in ONE direction to scan. When turns_in_a_row reaches 12 (a full
   circle) without the goal, FORWARD toward open space (obstacles_ahead empty), then scan again. Do not alternate.
6. If obstacles_ahead is not empty, do not FORWARD: turn toward the goal side (or away from the obstacle if the goal
   is not visible) and go around it.
7. If your last FORWARD was blocked, do not FORWARD again: turn once (toward the goal side if known, else either way),
   then FORWARD to go around the obstacle.
8. Detour: if your previous action was a turn made because of an obstacle (that history entry has "obstacle": true,
   or the FORWARD before it was blocked) and obstacles_ahead is now empty, choose FORWARD once even if the goal is to
   the side; only then steer back toward the goal. Turning straight back puts the obstacle in front again.
Reply with strict JSON only: {{"action": "<one of {', '.join(ACTIONS)}>", "reason": "<one sentence, at most 200 characters>"}}"""


class PolicyError(Exception):
    """Contract violation or transport failure; ends the episode."""

    def __init__(self, code: str, detail: str = "", raw: str | None = None):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.raw = raw  # visible reply text when the contract failed (v0.6 lost a BAD_REASON reply from the log)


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

    Priority: the largest near goal; else the largest inside the AHEAD_DEG window; else the one nearest the image
    centre. v0.2 always took the largest, and with several sofas in view each turn made a different sofa the
    largest, so the robot alternated left/right forever. Nearest-centre converges: one TURN_DEG turn brings a
    target at AHEAD_DEG < |b| <= 45 inside the window.
    """
    want = goal.strip().lower()
    hits = [d for d in detections if d["label"].strip().lower() == want]
    if not hits:
        return None
    near = [d for d in hits if d["bottom"] >= NEAR_BOTTOM and d["area_frac"] >= NEAR_SIZE]
    ahead = [d for d in hits if abs(d["bearing_deg"]) <= AHEAD_DEG]
    if near:  # v0.7: a near goal beside the robot beats a far one straight ahead (OWLv2 run drove past a sofa)
        d = max(near, key=lambda d: d["area_frac"])
    elif ahead:
        d = max(ahead, key=lambda d: d["area_frac"])
    else:
        d = min(hits, key=lambda d: abs(d["bearing_deg"]))
    b = d["bearing_deg"]
    side = "ahead" if abs(b) <= AHEAD_DEG else ("left" if b > 0 else "right")
    near = d["bottom"] >= NEAR_BOTTOM and d["area_frac"] >= NEAR_SIZE
    return {"side": side, "near": near, "bearing_deg": round(b, 1), "size": round(d["area_frac"], 3),
            "bottom": round(d["bottom"], 2), "count": len(hits)}


OBSTACLE_BOTTOM = 0.9   # box reaches the bottom 10 % of the image: the object is at the robot's feet
OBSTACLE_BEARING = 25.0  # roughly the robot's width at that range for a 90 deg camera
OBSTACLE_SIZE = 0.1


def _iou(a: list[float], b: list[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def obstacles_ahead(goal: str, detections: list[dict]) -> list[str]:
    """Non-goal objects close in front, from the same detections (vision only; v0.4 drove into a sofa 2x).

    A box that overlaps a goal box (IoU >= 0.5) is the goal seen under another label, not an obstacle: with
    multi-label decoding the reception counter is both "reception desk" and "barrier".
    """
    want = goal.strip().lower()
    goal_boxes = [d["box"] for d in detections if d["label"].strip().lower() == want and "box" in d]
    out = [d["label"] for d in detections if d["label"].strip().lower() != want and d["bottom"] >= OBSTACLE_BOTTOM
           and abs(d["bearing_deg"]) <= OBSTACLE_BEARING and d["area_frac"] >= OBSTACLE_SIZE
           and not any(_iou(d["box"], g) >= 0.5 for g in goal_boxes if "box" in d)]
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
        gv = goal_view(goal, detections)
        user = {"goal": goal, "goal_view": gv, "goal_memory": self.goal_memory(gv),
                "obstacles_ahead": obstacles_ahead(goal, detections), "turns_in_a_row": self.turns_in_a_row(),
                "detections": summarize(detections),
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

    def goal_memory(self, current: dict | None, window: int = 3) -> dict | None:
        """Last sighting within ``window`` steps when the goal is not in view now (v0.7 OWLv2: the reception counter
        flickered around threshold 0.25 and every miss restarted a full 360 deg scan).

        The bearing is corrected for the turns commanded since the sighting (v0.8 reported the side as observed,
        so after turning toward a goal at +36 deg it still said "left" and the robot overshot back and forth).
        Uses only the policy's own action history; no pose.
        """
        if current is not None:
            return None
        recent = self.history[-window:]
        for k in range(len(recent) - 1, -1, -1):
            b = recent[k].get("goal_bearing")
            if b is None:
                continue
            turned = sum(TURN_DEG if h["action"] == "TURN_LEFT" else -TURN_DEG if h["action"] == "TURN_RIGHT" else 0.0
                         for h in recent[k:])
            est = b - turned
            side = "ahead" if abs(est) <= AHEAD_DEG else ("left" if est > 0 else "right")
            return {"steps_ago": len(recent) - k, "side": side, "expected_bearing_deg": round(est, 1)}
        return None

    def turns_in_a_row(self) -> int:
        """Counted over the full history; v0.6 showed only 8 entries, so the 12-turn scan rule could never fire
        (30 consecutive TURN_LEFTs with OWLv2)."""
        n = 0
        for h in reversed(self.history):
            if not h["action"].startswith("TURN"):
                break
            n += 1
        return n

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
            raise PolicyError("TRUNCATED", raw=text)
        try:
            action = parse_action(text)
        except PolicyError as exc:
            exc.raw = text
            raise
        record["action"] = action
        gv = goal_view(goal, detections)
        self.history.append({"action": action["action"], "goal_bearing": gv["bearing_deg"] if gv else None,
                             "goal_near": bool(gv and gv["near"]), "obstacle": bool(obstacles_ahead(goal, detections))})
        return record


def bearing_deg(cx_norm: float, hfov_deg: float) -> float:
    """Pinhole bearing for a normalised x in [0,1]; positive = left of centre."""
    half = math.radians(hfov_deg) / 2
    return -math.degrees(math.atan((cx_norm - 0.5) * 2 * math.tan(half)))
