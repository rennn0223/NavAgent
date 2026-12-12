"""Slow layer of the v2 system (SPEC §23): an LLM picks goals; the navigation backend drives.

One LLM call per turn, one tool per reply. ``go_to`` returns as soon as the goal is sent, so the
robot keeps driving while the next reply is generated (NTB-3); ``wait`` blocks this thread only.
The LLM never sees or emits coordinates or velocities (NTB-1); stopping poses come from
``GoalValidator`` (NTB-2), and ``done`` is accepted only if the robot is next to that object.
"""
from __future__ import annotations

import json
import math
from typing import Callable, Protocol

from .goals import GoalError, GoalValidator, Pose
from .llm import ChatClient, LLMError
from .memory import SemanticMemory

AGENT_VERSION = "0.1.0"
DONE_RADIUS = 1.0      # m; done is rejected if the estimated pose is farther from the object (= success radius)
WAIT_TIMEOUT_S = 20.0  # wall seconds one `wait` may block before reporting progress
MAX_NOTE = 500
MAX_CONTRACT_ERRORS = 3

SYSTEM = """You control a mobile robot at a high level. You never drive it yourself: a navigation stack drives to the goal you choose and avoids obstacles on the way.

Reply to every message with exactly ONE JSON object:
{"tool": "<name>", "args": {...}, "note": "<one short sentence, at most 200 characters>"}

Tools:
- find {"label": "<one of known_labels>"}: the nearest known objects of that class, with ids and distances.
- go_to {"id": "<object id from find>"}: start driving to a stopping point next to that object. It returns at once; the robot keeps moving while you think.
- wait {}: wait until the current drive succeeds or fails (or a timeout), then get the result.
- done {"id": "<object id>"}: finish; the robot is next to the object the user asked for.
- ask_user {"question": "<question in the user's language>"}: finish; the request is ambiguous or names nothing in known_labels.
- give_up {"reason": "<short reason>"}: finish; the task cannot be completed.

Rules:
1. Map the user's words (any language) to one class in known_labels. If none fits, use ask_user.
2. Choose the nearest matching object unless the user says otherwise.
3. Call done only after wait returned "succeeded" for a drive to that object.
4. If a drive failed, go_to the same id once more (a different stopping point is used), then try another object of the same class.
5. Use only ids returned by find."""

TOOLS = {"find", "go_to", "wait", "done", "ask_user", "give_up"}
TERMINAL = {"done": "DONE", "ask_user": "ASKED", "give_up": "GAVE_UP"}


class NavBackend(Protocol):
    def navigate(self, pose: Pose) -> None: ...
    def wait_result(self, timeout_s: float) -> str: ...  # succeeded|failed|canceled|active|idle
    def nav_state(self) -> str: ...
    def pose(self) -> tuple[float, float, float]: ...
    def cancel(self) -> None: ...


class ContractError(Exception):
    pass


def parse_reply(text: str) -> dict:
    try:
        obj = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ContractError(f"constant {c}")))
    except ValueError:
        raise ContractError("not JSON") from None
    if not isinstance(obj, dict):
        raise ContractError("not an object")
    tool, args, note = obj.get("tool"), obj.get("args", {}), obj.get("note", "")
    if tool not in TOOLS:
        raise ContractError(f"unknown tool {str(tool)[:40]!r}")
    if not isinstance(args, dict):
        raise ContractError("args must be an object")
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise ContractError("note must be a string of at most 500 characters")
    need = {"find": "label", "go_to": "id", "done": "id", "ask_user": "question", "give_up": "reason"}.get(tool)
    if need and not (isinstance(args.get(need), str) and args[need].strip()):
        raise ContractError(f"{tool} needs a non-empty string args.{need}")
    return {"tool": tool, "args": args, "note": note}


class Agent:
    def __init__(self, llm: ChatClient, memory: SemanticMemory, validator: GoalValidator, nav: NavBackend,
                 log: Callable[..., None] = lambda event, **data: None, max_turns: int = 20):
        self.llm, self.memory, self.validator, self.nav = llm, memory, validator, nav
        self.log, self.max_turns = log, max_turns
        self.thinking = False  # read by the runner's sampler (stop-while-thinking metric)
        self._failed: dict[str, list[Pose]] = {}
        self._target: str | None = None
        self._goal: Pose | None = None
        self._last_result: str | None = None

    def manifest(self) -> dict:
        return {"version": AGENT_VERSION, "done_radius_m": DONE_RADIUS, "wait_timeout_s": WAIT_TIMEOUT_S,
                "max_turns": self.max_turns, "memory": self.memory.source, "llm": self.llm.manifest()}

    def observation(self, instruction: str) -> dict:
        x, y, _ = self.nav.pose()
        return {"instruction": instruction, "known_labels": self.memory.labels(),
                "robot": {"x": round(x, 2), "y": round(y, 2)}}

    def run(self, instruction: str) -> dict:
        messages = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": json.dumps(self.observation(instruction), ensure_ascii=False)}]
        errors = 0
        for turn in range(1, self.max_turns + 1):
            self.thinking = True
            try:
                content, meta = self.llm.chat(messages)
            except LLMError as exc:
                self.log("llm_error", turn=turn, code=exc.code)
                return {"status": "LLM_ERROR", "turns": turn}
            finally:
                self.thinking = False
            try:
                call = parse_reply(content)
            except ContractError as exc:
                errors += 1
                self.log("contract_error", turn=turn, detail=str(exc), raw=content[:2000], **meta)
                if errors >= MAX_CONTRACT_ERRORS:
                    return {"status": "CONTRACT_ERROR", "turns": turn}
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": json.dumps({"error": f"CONTRACT_ERROR: {exc}"})}]
                continue
            errors = 0
            result = self.execute(call)
            self.log("turn", turn=turn, call=call, result=result, **meta)
            if result.get("terminal"):
                return {"status": result["terminal"], "turns": turn, "call": call}
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": json.dumps(result, ensure_ascii=False)}]
        self.nav.cancel()
        return {"status": "MAX_TURNS", "turns": self.max_turns}

    # ---- tools (deterministic) ----------------------------------------------------------------------------
    def execute(self, call: dict) -> dict:
        tool, args = call["tool"], call["args"]
        x, y, _ = self.nav.pose()
        if tool == "find":
            label = args["label"].strip().lower()
            if label not in self.memory.labels():
                return {"error": "UNKNOWN_LABEL", "known_labels": self.memory.labels()}
            return {"objects": [{"id": o.id, "label": o.label, "distance_m": round(o.dist(x, y), 1)}
                                for o in self.memory.find(label, (x, y))]}
        if tool == "go_to":
            obj = self.memory.get(args["id"])
            if obj is None:
                return {"error": "UNKNOWN_ID"}
            if self._target == obj.id and self._last_result == "failed" and self._goal is not None:
                self._failed.setdefault(obj.id, []).append(self._goal)
            try:
                pose = self.validator.approach(obj, (x, y), exclude=self._failed.get(obj.id, ()))
            except GoalError as exc:
                return {"error": exc.code}
            self.nav.navigate(pose)
            self.log("goal", id=obj.id, pose={"x": pose.x, "y": pose.y, "yaw": pose.yaw})  # log only; not sent to the LLM
            self._target, self._goal, self._last_result = obj.id, pose, None
            return {"status": "driving", "to": obj.id, "distance_m": round(math.hypot(pose.x - x, pose.y - y), 1)}
        if tool == "wait":
            state = self.nav_state_after_wait()
            self._last_result = state
            out = {"drive": state}
            if self._target:
                nx, ny, _ = self.nav.pose()
                out["target"] = self._target
                out["distance_to_target_m"] = round(self.memory.get(self._target).dist(nx, ny), 1)
            return out
        if tool == "done":
            obj = self.memory.get(args["id"])
            if obj is None:
                return {"error": "UNKNOWN_ID"}
            d = obj.dist(x, y)
            if d > DONE_RADIUS:
                return {"error": "NOT_THERE", "distance_m": round(d, 1)}
            self.nav.cancel()
            return {"terminal": "DONE", "id": obj.id}
        self.nav.cancel()
        return {"terminal": TERMINAL[tool]}

    def nav_state_after_wait(self) -> str:
        state = self.nav.nav_state()
        return self.nav.wait_result(WAIT_TIMEOUT_S) if state == "active" else state
