"""Slow layer of the v2 system (SPEC §23): an LLM picks goals; the navigation backend drives.

One LLM call per turn, one tool per reply. ``go_to`` returns as soon as the goal is sent, so the
robot keeps driving while the next reply is generated (NTB-3); ``wait`` blocks this thread only.
The LLM never sees or emits coordinates or velocities (NTB-1); stopping poses come from
``GoalValidator`` (NTB-2), and ``done`` is accepted only if the robot is next to that object.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from typing import Callable, Protocol

from .stuck import ProximityArrival, StuckDetector
from .goals import NO_VALID_PATH, GoalError, GoalValidator, Pose
from .llm import ChatClient, LLMError
from .memory import SemanticMemory
from . import rules

AGENT_VERSION = "0.1.0"
DONE_RADIUS = 1.0      # m; done is rejected if the estimated pose is farther from the object (= success radius)
ARRIVAL_POLL_S = 0.1   # C3: arrival poll period (wall s) during an LLM call, same rate as the runner's sampler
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

SYSTEM_M3 = """You control a mobile robot at a high level. You never drive it yourself: a navigation stack drives to the goal you choose and avoids obstacles on the way.

The robot's memory was built from its camera: objects can be missing (not seen yet) or wrong (misdetections). Each object has "sightings": how many camera frames saw it. Few sightings means less certain.

Reply to every message with exactly ONE JSON object:
{"tool": "<name>", "args": {...}, "note": "<one short sentence, at most 200 characters>"}

Tools:
- find {"label": "<one of known_labels>", "near": "<optional object id or class>"}: known objects of that class, nearest to the robot; with "near", only objects within 2.5 m of that object or of any object of that class (for requests like "the plant next to the sofa").
- go_to {"id": "<object id>"}: start driving to a stopping point next to that object. Returns at once; the robot keeps moving while you think.
- wait {}: wait until the current drive succeeds or fails (or a timeout), then get the result.
- verify {"id": "<object id>"}: the robot must be within 3 m of the object. It turns to the object and looks with the camera. If the object is not confirmed it is removed from memory.
- explore {}: drive to the nearest area the camera has not seen yet and look around (takes a while). Returns the objects newly added to memory.
- done {"id": "<object id>"}: finish; the robot is next to the object the user asked for. The object must have been verified.
- ask_user {"question": "<question in the user's language>"}: finish; the request is ambiguous or names nothing in known_labels.
- give_up {"reason": "<short reason>"}: finish; the task cannot be completed.

Rules:
1. Map the user's request (any language) to one class in known_labels; for an implicit need ("I am thirsty") pick the class that serves it. If none fits, use ask_user.
2. For several steps ("first A, then B"), go to A, wait until it succeeded, then go to B. Call done only at the final object.
3. Call verify after arriving next to the final object, and before done. If verification fails, try the next object of that class.
4. If find returns no suitable object, call explore, then find again. Give up after 3 explores without success.
5. If a drive failed, go_to the same id once more (a different stopping point is used), then try another object.
6. Use only ids returned by find."""

TOOLS = {"find", "go_to", "wait", "done", "ask_user", "give_up"}
# Check (b) (round 16): the fixed reply to a find without near when the instruction names a relation.
RELATION_CHECK_RESULT = {"error": "NEAR_MISSING", "note": "The instruction places the target next to another object. "
                         "Call find again with near set to that object."}
# m1n (v2.3, user decision 2026-12-14 round 3; PROPOSAL_v2.3 §a): m1 with find.near (oracle memory; no verify/explore).
# Only the find line of SYSTEM differs. Result format F2 (user decision 2026-12-14 round 4, near_choice/RESULTS.md):
# with "near" the objects carry distance_from_<ref>_m only, no distance_m; without "near" as m1.
SYSTEM_M1N = SYSTEM.replace(
    '- find {"label": "<one of known_labels>"}: the nearest known objects of that class, with ids and distances.',
    '- find {"label": "<one of known_labels>", "near": "<optional object id or class>"}: the nearest known objects of '
    'that class, with ids and distances; with "near", only objects within 2.5 m of that object or of any object of '
    'that class, closest to it first (for requests like "the plant next to the sofa"). '
    'Example reply: {"tool": "find", "args": {"label": "cabinet", "near": "water cooler"}, '
    '"note": "Looking for a cabinet next to the water cooler."}')
# 0.3.0 (user decision 2026-12-14 round 5, Gate 1 item 1): the find line gained a standard-format example with "near",
# after Gate 1 m1n v1 flagged replies that used the tool name as the key ({"find": {...}}). The parser is unchanged.
assert SYSTEM_M1N != SYSTEM
TOOLSET_VERSION = {"m1": AGENT_VERSION, "m1n": "0.3.0", "m3": "0.2.0", "si": "1.1.0"}
# Single-intent mode (v2.5, round 18, user approval 2026-12-17; PROPOSAL_single_intent.md section 2): one LLM call
# returns the intent (classes, near reference, order); the program runs find -> go_to first result -> wait -> done per
# step. Any of SI_FALLBACKS hands the episode to the multi-turn m1n loop, which gets the executed steps, the failure
# code and the excluded ids in its first prompt. "unanswerable" ends the episode as NOT_FOUND without driving.
SYSTEM_SI = """You control a mobile robot at a high level. You never drive it yourself: a program looks up the object you name in the robot's memory and a navigation stack drives there.

Read the user's instruction and reply with exactly ONE JSON object that says where the robot should go:
{"steps": [{"class": "<one of known_labels>", "relation": null}], "unanswerable": null}

- steps: 1 to 3 places in the order the user wants to visit them ("first A, then B" gives two steps). The robot stops at the last one.
- class: the class in known_labels that the user's words (any language) refer to.
- relation: null, or {"type": "near", "ref": "<one of known_labels>"} when the user places the target next to another kind of object ("the plant next to the sofa": class "plant", ref "sofa").
- unanswerable: null, or a short reason when the instruction does not ask to go to an object or names nothing in known_labels; then steps is []. The memory covers only the floor the robot is on: a place on another floor ("upstairs", "the second floor") is unanswerable.

For each step the program picks the nearest object of that class (with a relation: the one closest to an object of the ref class). Example reply: {"steps": [{"class": "cabinet", "relation": {"type": "near", "ref": "water cooler"}}], "unanswerable": null}"""
# si 1.0.1 (round 18, tuning part of the v2.5 bank only): the "another floor" sentence added after 1.0.0 read
# 「去樓上的沙發」 as a sofa on this floor (3/3); experiments/v2.5/RESULTS_SI_TUNE.md.
# si 1.1.0 (round 21, user approval 2026-12-18): validation only, prompt unchanged (same SHA-256 as 1.0.1). A reply whose
# only key is "unanswerable" with a non-empty string (no "steps" key) is a refusal, not F-INVALID. Round 20 bank12 B1431:
# 35B wrote {"unanswerable": "..."} 6/6 in the SI groups and the F-INVALID fallback drove the robot to a desk.
SI_MAX_STEPS = 3
SI_STEP_TIMEOUT_S = 6 * 20.0   # wall s per step = 6 x WAIT_TIMEOUT_S (proposal: "a multiple of WAIT_TIMEOUT", chosen here)
SI_FALLBACKS = ("F-INVALID", "F-NOTFOUND", "F-NOPATH", "F-STUCK", "F-TIMEOUT", "F-NOTTHERE")
MODES = ("multi", "single-intent")
TOOLS_M3 = TOOLS | {"verify", "explore"}
VERIFY_RANGE = 3.0  # m
NEAR_M = 2.5        # m (m3): find with "near" returns only objects this close to the reference
# Arrival by proximity (condition v1.2, both toolsets): see stuck.ProximityArrival. It replaces the m3-only
# CLOSE_ENOUGH rule (active and <= 0.6 m at a wait, no stillness, with a "note" the LLM could see).
TERMINAL = {"done": "DONE", "ask_user": "ASKED", "give_up": "GAVE_UP"}

# What the tools return to the LLM (condition v1.2). Hashed into the manifest so a change shows up in CONDITIONS.md.
# A Nav2 success and an arrival by proximity return the same wait result: the LLM cannot tell them apart.
RESULT_FORMAT = {
    "m1": {"find": ['{"objects": [{"id", "label", "distance_m"}]}', '{"error": "UNKNOWN_LABEL", "known_labels"}'],
           "go_to": ['{"status": "driving", "to", "distance_m"}', '{"error": "UNKNOWN_ID|NO_APPROACH|NOT_REACHABLE"}'],
           "wait": ['{"drive": "succeeded|failed|canceled|active|idle", "target", "distance_to_target_m"}'],
           "done": ['terminal', '{"error": "UNKNOWN_ID"}', '{"error": "NOT_THERE", "distance_m"}'],
           "ask_user": ['terminal'], "give_up": ['terminal']},
}
RESULT_FORMAT["m1n"] = dict(RESULT_FORMAT["m1"],   # format F2: with near, no distance_m (round 4 decision)
    find=['{"objects": [{"id", "label", "distance_m"}]}', '{"objects": [{"id", "label", "distance_from_<ref>_m"}]}',
          '{"error": "UNKNOWN_LABEL", "known_labels"}', '{"objects": [], "error": "NO_REFERENCE_OBJECTS", "near"}',
          '{"error": "UNKNOWN_ID_OR_LABEL", "near"}', '{"objects": [], "note": "no known <label> within 2.5 m of <ref>"}'])
RESULT_FORMAT["m3"] = dict(RESULT_FORMAT["m1"],
    find=['{"objects": [{"id", "label", "distance_m", "distance_from_<ref>_m"?, "sightings", "verified"}]}',
          '{"error": "UNKNOWN_LABEL", "known_labels"}', '{"objects": [], "error": "NO_REFERENCE_OBJECTS", "near"}',
          '{"error": "UNKNOWN_ID_OR_LABEL", "near"}', '{"objects": [], "note": "no known <label> within 2.5 m of <ref>"}'],
    verify=['{"id", "verified": true}', '{"id", "verified": false, "removed_from_memory": true}',
            '{"error": "UNKNOWN_ID"}', '{"error": "TOO_FAR", "distance_m"}'],
    explore=['<explorer result>'],
    done=['terminal', '{"error": "UNKNOWN_ID"}', '{"error": "NOT_THERE", "distance_m"}', '{"error": "NOT_VERIFIED"}'])


def result_format_sha256(toolset: str) -> str:
    return hashlib.sha256(json.dumps(RESULT_FORMAT[toolset], sort_keys=True).encode()).hexdigest()


def _displayed_distance(o: dict) -> float | None:
    """The distance the LLM sees for one find object: ``distance_m``, or with ``near`` (m1n format F2) the
    ``distance_from_<ref>_m`` field."""
    if "distance_m" in o:
        return o["distance_m"]
    return next((v for k, v in o.items() if k.startswith("distance_from_") and k.endswith("_m")), None)


def _shadow(res: dict) -> dict:
    """Shadow-log form of one find output: order, displayed distances, the minimum-displayed ids.
    Round 12 fix (2026-12-15): with ``near`` the objects carry ``distance_from_<ref>_m`` and no ``distance_m``; the
    shadow log used to raise KeyError there (first N/K find of the v2.3 formal round). Logging only."""
    objs = res.get("objects") or []
    d = [_displayed_distance(o) for o in objs]
    shown = [x for x in d if x is not None]
    return {"ids": [o["id"] for o in objs], "distance_m": d,
            "min_displayed": [o["id"] for o, x in zip(objs, d) if shown and x == min(shown)]}


class NavBackend(Protocol):
    def navigate(self, pose: Pose) -> None: ...
    def wait_result(self, timeout_s: float) -> str: ...  # succeeded|failed|canceled|active|idle
    def nav_state(self) -> str: ...
    def pose(self) -> tuple[float, float, float]: ...
    def cancel(self) -> None: ...


class ContractError(Exception):
    pass


def parse_reply(text: str, tools=TOOLS) -> dict:
    try:
        obj = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ContractError(f"constant {c}")))
    except ValueError:
        raise ContractError("not JSON") from None
    if not isinstance(obj, dict):
        raise ContractError("not an object")
    tool, args, note = obj.get("tool"), obj.get("args", {}), obj.get("note", "")
    if tool not in tools:
        raise ContractError(f"unknown tool {str(tool)[:40]!r}")
    if not isinstance(args, dict):
        raise ContractError("args must be an object")
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise ContractError("note must be a string of at most 500 characters")
    need = {"find": "label", "go_to": "id", "done": "id", "verify": "id", "ask_user": "question",
            "give_up": "reason"}.get(tool)
    if need and not (isinstance(args.get(need), str) and args[need].strip()):
        raise ContractError(f"{tool} needs a non-empty string args.{need}")
    return {"tool": tool, "args": args, "note": note}


def parse_intent(text: str, labels) -> dict:
    """Single-intent reply -> {"steps": [{"class", "relation": None | {"type": "near", "ref"}}], "unanswerable"}.
    ContractError (fallback F-INVALID) for anything else: not JSON, unknown keys, a class or ref that is not a memory
    label, 0 or more than SI_MAX_STEPS steps on an answerable instruction, or steps together with unanswerable.
    si 1.1.0: an object whose only key is "unanswerable" (non-empty string) is a refusal like {"steps": [], ...}."""
    try:
        obj = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ContractError(f"constant {c}")))
    except ValueError:
        raise ContractError("not JSON") from None
    if isinstance(obj, dict) and set(obj) == {"unanswerable"} and isinstance(obj["unanswerable"], str) \
            and obj["unanswerable"].strip():
        return {"steps": [], "unanswerable": obj["unanswerable"].strip()[:MAX_NOTE]}
    if not isinstance(obj, dict) or "steps" not in obj or set(obj) - {"steps", "unanswerable"}:
        raise ContractError("expected an object with keys steps, unanswerable")
    steps, why = obj["steps"], obj.get("unanswerable")
    if not isinstance(steps, list) or not (why is None or (isinstance(why, str) and why.strip())):
        raise ContractError("steps must be a list, unanswerable null or a non-empty string")
    labels = set(labels)
    if why is not None:
        if steps:
            raise ContractError("unanswerable with steps")
        return {"steps": [], "unanswerable": why.strip()[:MAX_NOTE]}
    if not 1 <= len(steps) <= SI_MAX_STEPS:
        raise ContractError(f"1 to {SI_MAX_STEPS} steps")
    out = []
    for st in steps:
        if not isinstance(st, dict) or "class" not in st or set(st) - {"class", "relation"}:
            raise ContractError("a step is an object with keys class, relation")
        cls, rel = st["class"], st.get("relation")
        if not isinstance(cls, str) or cls.strip().lower() not in labels:
            raise ContractError(f"class not in known_labels: {str(cls)[:40]!r}")
        if rel is not None:
            if not isinstance(rel, dict) or set(rel) != {"type", "ref"} or rel["type"] != "near":
                raise ContractError('relation must be null or {"type": "near", "ref"}')
            if not isinstance(rel["ref"], str) or rel["ref"].strip().lower() not in labels:
                raise ContractError(f"ref not in known_labels: {str(rel['ref'])[:40]!r}")
            rel = {"type": "near", "ref": rel["ref"].strip().lower()}
        out.append({"class": cls.strip().lower(), "relation": rel})
    return {"steps": out, "unanswerable": None}


class Agent:
    def __init__(self, llm: ChatClient, memory: SemanticMemory, validator: GoalValidator, nav: NavBackend,
                 log: Callable[..., None] = lambda event, **data: None, max_turns: int = 20,
                 toolset: str = "m1", looker: Callable | None = None, explorer: Callable | None = None,
                 clock: Callable[[], float] | None = None, strategy: str = "S0", find_ref: str = "current",
                 arrival_poll: bool = False, approach_retry: int = 0, relation_check: bool = False,
                 mode: str = "multi"):
        """toolset "m1": the M1/M2 tools (version 0.1.0). "m1n" (v2.3): m1 plus find.near, same output as m3's near
        but without sightings/verified (version 0.2.0). "m3": adds find.near, verify and explore
        (version 0.2.0); ``looker(obj) -> bool`` confirms an object with the camera, ``explorer() -> dict``
        drives to an unexplored viewpoint and looks around; the memory must support ``reject``.
        ``clock``: simulated seconds for STUCK detection (default: the backend's ``now`` or monotonic time).
        ``strategy``: "S0" wait (default), "S1" always speculate, "S1g" speculate only if the high-confidence gate
        passes (experiments/v2.1_stage4/S1_RULES.md, fixed by the user 2026-12-13). The speculation never shows in
        the LLM's context (R10): only the pose, which really changes, differs from S0.
        ``find_ref`` (v2.2 C4, user approval 2026-12-13): "current" (default, all runs up to L1) ranks find and computes
        its distance_m from the estimated pose when find executes; "instruction" uses the estimated pose captured once
        when the instruction arrives, before any speculative motion, for every find of the episode. Defined for one
        instruction per episode only; multi-turn dialogue is not covered (to be decided later).
        "committed" (round 15, user decision 2026-12-16, multi-step instructions; option (a) of PROPOSAL_ablation §7):
        like "instruction" until the first confirmed arrival (SUCCEEDED or ARRIVED_BY_PROXIMITY of a go_to goal or of an
        adopted speculation); after each confirmed arrival the reference becomes the estimated pose at that moment.
        Until an arrival it is the same pose reading as "instruction", so a single-instruction episode without a find
        after its arrival behaves identically (tests/test_find_ref_committed.py).
        Every find logs both versions (``find_shadow``); the LLM sees only the one selected by ``find_ref``.
        ``arrival_poll`` (v2.2 C3, user decisions 2026-12-13/14): check arrival (Nav2 success and proximity, incl. the
        speculative goal) every ARRIVAL_POLL_S while an LLM call is in flight and inside `wait`, instead of only on
        agent ticks (once per LLM call / once per second in `wait`). STUCK detection keeps its old rate.
        With find_ref="instruction" the speculation uses the same pose reading as the find reference (same distance
        function and order: box distance, then id).
        ``approach_retry`` (round 9, user decision 2026-12-15; default 0 = off, behaviour unchanged): when a go_to goal
        fails with Nav2 NO_VALID_PATH (208), pick a new approach pose for the same object from the current costmap and
        estimated pose, excluding every pose of this episode that failed for it, and resend - up to N times per
        go_to (an adopted speculative goal is not retried). Only the final failure is reported (to the LLM and the STUCK rule). Each retry logs ``approach_retry``.
        ``relation_check`` (check (b), round 16, user decision 2026-12-16; default False = off, behaviour unchanged;
        toolsets with near only): if the instruction holds a word of ``rules.relation_words`` and a find has no
        ``near``, that find is not executed and the LLM gets the fixed RELATION_CHECK_RESULT instead; at most once per
        episode (later finds run normally). Each block logs ``relation_check``."""
        if toolset not in ("m1", "m1n", "m3"):
            raise ValueError(toolset)
        if mode not in MODES:
            raise ValueError(mode)
        if mode == "single-intent" and (toolset != "m1n" or find_ref != "committed"):
            raise ValueError("single-intent needs toolset m1n (fallback) and find_ref committed")
        self.mode = mode   # "multi" (default): behaviour unchanged; "single-intent": see SYSTEM_SI
        if strategy not in ("S0", "S1", "S1g"):
            raise ValueError(strategy)
        if find_ref not in ("current", "instruction", "committed"):
            raise ValueError(find_ref)
        self.find_ref, self.arrival_poll = find_ref, arrival_poll
        if relation_check and toolset == "m1":
            raise ValueError("relation_check needs a toolset with find.near (m1n or m3)")
        self.relation_check = relation_check
        self._instruction = ""
        self._rel_blocked = False
        if approach_retry < 0:
            raise ValueError(approach_retry)
        self.approach_retry = approach_retry
        self._retries_left = 0    # retries left for the current go_to goal
        self._err_at_send = None  # backend last_error() when the current goal was sent
        self._ref_pose: tuple[float, float] | None = None   # estimated pose at the instruction (C4)
        self._commit_pose: tuple[float, float] | None = None   # find_ref "committed": pose at the last confirmed arrival
        self.strategy = strategy
        self._spec: dict | None = None      # speculative goal while not yet adopted or replaced by the LLM
        self._last_find_ids: list[str] = []
        if toolset == "m3" and (looker is None or explorer is None):
            raise ValueError("m3 needs looker and explorer")
        self.llm, self.memory, self.validator, self.nav = llm, memory, validator, nav
        self.log, self.max_turns = log, max_turns
        self.toolset, self.looker, self.explorer = toolset, looker, explorer
        self.tools = TOOLS_M3 if toolset == "m3" else TOOLS
        self.system = {"m1": SYSTEM, "m1n": SYSTEM_M1N, "m3": SYSTEM_M3}[toolset]
        self.verified: set[str] = set()
        self.thinking = False  # read by the runner's sampler (stop-while-thinking metric)
        self._failed: dict[str, list[Pose]] = {}
        self._target: str | None = None
        self._goal: Pose | None = None
        self._last_result: str | None = None
        self.clock = clock or getattr(nav, "now", None) or time.monotonic
        self.stuck = StuckDetector()
        self.arrival = ProximityArrival()
        self._goal_n = 0          # goals sent
        self._goal_reported = 0   # goals whose end was fed to the STUCK detector
        self._arrived_goal = 0    # goal number that ended by proximity (its Nav2 goal was canceled)
        self._stamps: dict = {}   # per-turn timestamps of the deterministic part (B-2 latency trace)
        self.arrivals: list[dict] = []   # how each goal ended in arrival (SUCCEEDED / ARRIVED_BY_PROXIMITY)

    def _nav_state(self) -> str:
        """Navigation state as the agent reports it: a goal ended by proximity reads "succeeded"."""
        if self._goal_n and self._arrived_goal == self._goal_n:
            return "succeeded"
        return self.nav.nav_state()

    def _tick(self) -> str | None:
        """Sample pose and navigation state: arrival by proximity (v1.2), then STUCK (v1.1)."""
        x, y, _ = self.nav.pose()
        state = self._nav_state()
        t = self.clock()
        if self._spec is not None:
            self._spec_tick(t, x, y, state)
            self.stuck.update(t, x, y, self.nav.nav_state() == "active")
            return self.stuck.reason
        state = self._arrival_check(t, x, y, state)
        self.stuck.update(t, x, y, state == "active")
        return self.stuck.reason

    def _arrival_poll(self) -> None:
        """C3: the arrival part of a tick (no STUCK update), run while an LLM call is in flight."""
        x, y, _ = self.nav.pose()
        state = self._nav_state()
        t = self.clock()
        if self._spec is not None:
            self._spec_tick(t, x, y, state)
        else:
            self._arrival_check(t, x, y, state)

    def _chat(self, messages: list[dict]):
        """The LLM call; with C3 it runs in a worker thread while this thread polls arrival."""
        if not self.arrival_poll:
            return self.llm.chat(messages)
        box: dict = {}

        def work():
            try:
                box["r"] = self.llm.chat(messages)
            except BaseException as exc:     # re-raised in the agent thread
                box["e"] = exc
        th = threading.Thread(target=work, daemon=True)
        th.start()
        while True:
            th.join(ARRIVAL_POLL_S)
            if not th.is_alive():
                break
            self._arrival_poll()
        if "e" in box:
            raise box["e"]
        return box["r"]

    def _arrival_check(self, t: float, x: float, y: float, state: str) -> str:
        """Nav2 success and proximity arrival of the current goal; returns the state the agent reports."""
        target = self.memory.get(self._target) if self._target else None
        d = target.dist(x, y) if target is not None else None
        if state == "failed" and self._goal_reported < self._goal_n and self._retry(target, x, y, t):
            return "active"
        if state in ("failed", "succeeded") and self._goal_reported < self._goal_n:
            self._goal_reported = self._goal_n
            self.stuck.goal_ended(state, x, y)
            if state == "succeeded":
                self.log("arrival", how="SUCCEEDED", goal_n=self._goal_n, target=self._target, sim_t=round(t, 2),
                         dist_m=None if d is None else round(d, 3))
                self.arrivals.append({"how": "SUCCEEDED", "goal_n": self._goal_n, "target": self._target})
                self._commit_ref(x, y)
        if self.arrival.update(t, x, y, state == "active", d):
            self.nav.cancel()
            self._arrived_goal = self._goal_reported = self._goal_n
            self.arrival.reset()
            self.stuck.goal_ended("succeeded", x, y)
            self.log("arrival", how="ARRIVED_BY_PROXIMITY", goal_n=self._goal_n, target=self._target,
                     sim_t=round(t, 2), dist_m=round(d, 3), pose={"x": round(x, 3), "y": round(y, 3)})
            self.arrivals.append({"how": "ARRIVED_BY_PROXIMITY", "goal_n": self._goal_n, "target": self._target})
            self._commit_ref(x, y)
            state = "succeeded"
        return state

    def _commit_ref(self, x: float, y: float) -> None:
        """find_ref "committed": a confirmed arrival moves the find reference to the estimated pose (round 15 (a))."""
        if self.find_ref == "committed":
            self._commit_pose = (x, y)

    def _find_ref(self, x: float, y: float) -> tuple[float, float]:
        """The pose find ranks and measures from (C4 / round 15)."""
        if self.find_ref == "instruction" and self._ref_pose is not None:
            return self._ref_pose
        if self.find_ref == "committed":
            return self._commit_pose or self._ref_pose or (x, y)
        return (x, y)

    def _retry(self, target, x: float, y: float, t: float) -> bool:
        """approach_retry: resend the failed go_to goal with a new approach pose if Nav2 reported NO_VALID_PATH."""
        if self._retries_left <= 0 or target is None or self._goal is None:
            return False
        err = self.nav.last_error() if hasattr(self.nav, "last_error") else None
        code = None if not err else err.get("code")
        if err is self._err_at_send or code != NO_VALID_PATH:   # the error must belong to this goal
            return False
        old = self._goal
        self._failed.setdefault(target.id, []).append(old)
        try:
            pose = self.validator.approach(target, (x, y), exclude=self._failed[target.id])
        except GoalError as exc:
            self.log("approach_retry", target=target.id, reason=code, attempt=self.approach_retry - self._retries_left + 1,
                     old={"x": old.x, "y": old.y, "yaw": old.yaw}, new=None, error=exc.code, sim_t=round(t, 2))
            self._retries_left = 0
            return False
        self._retries_left -= 1
        self.log("approach_retry", target=target.id, reason=code, attempt=self.approach_retry - self._retries_left,
                 old={"x": old.x, "y": old.y, "yaw": old.yaw}, new={"x": pose.x, "y": pose.y, "yaw": pose.yaw},
                 robot={"x": round(x, 3), "y": round(y, 3)}, sim_t=round(t, 2))
        self._err_at_send = err
        self.nav.navigate(pose)
        self.arrival.reset()
        self._goal_n += 1
        self._goal_reported = self._goal_n - 1
        self._goal, self._last_result = pose, None
        return True

    # ---- speculation (S1 / S1g) ------------------------------------------------------------------------------
    def _speculate(self, instruction: str) -> None:
        """R1-R3: before the first LLM request, drive to the nearest rule-baseline candidate with a legal approach
        pose. S1g first applies the gate G1/G2; G3 = some candidate has an approach pose."""
        if self.strategy == "S0":
            return
        # before any arrival "committed" is the instruction pose (no extra pose reading: same calls as "instruction")
        x, y = (self._ref_pose if self.find_ref in ("instruction", "committed") and self._ref_pose is not None
                else self.nav.pose()[:2])
        g = rules.gate(instruction, self.memory.labels()) if self.strategy == "S1g" else None
        if g is not None and not g["pass"]:
            self.log("s1g_gate", **g)
            return
        pose = obj = None
        for o in rules.candidates(instruction, self.memory, (x, y)):
            try:
                pose, obj = self.validator.approach(o, (x, y)), o
                break
            except GoalError:
                continue
        if obj is None:
            if g is not None:
                self.log("s1g_gate", **{**g, "pass": False, "failed": "G3"})
            else:
                self.log("spec_none", classes=rules.match_classes(instruction, set(self.memory.labels())))
            return
        if g is not None:
            self.log("s1g_gate", **g)
        before = self._nav_state()          # what S0 would report to a `wait` now (R10)
        self.nav.navigate(pose)
        self.arrival.reset()
        self._spec = {"id": obj.id, "pose": pose, "arrived": None, "failed": False, "visible_state": before}
        self.log("spec_goal", id=obj.id, strategy=self.strategy, pose={"x": pose.x, "y": pose.y, "yaw": pose.yaw},
                 start={"x": round(x, 3), "y": round(y, 3)})

    def _spec_tick(self, t: float, x: float, y: float, state: str) -> None:
        """R7: arrival (Nav2 success or proximity) or failure of the pending speculative goal; never shown to the LLM."""
        sp = self._spec
        if sp["arrived"] or sp["failed"]:
            return
        obj = self.memory.get(sp["id"])
        if state == "succeeded":
            sp["arrived"] = "SUCCEEDED"
        elif state in ("failed", "canceled"):
            sp["failed"] = True
            self.log("spec_failed", id=sp["id"], state=state)
            return
        elif self.arrival.update(t, x, y, state == "active", obj.dist(x, y)):
            self.nav.cancel()
            self.arrival.reset()
            sp["arrived"] = "ARRIVED_BY_PROXIMITY"
        if sp["arrived"]:
            self.log("spec_arrival", how=sp["arrived"], id=sp["id"], sim_t=round(t, 2), dist_m=round(obj.dist(x, y), 3))

    def _end_spec(self, why: str, **data) -> None:
        if self._spec is not None:
            self.log(why, id=self._spec["id"], arrived=self._spec["arrived"], failed=self._spec["failed"], **data)
            self._spec = None

    def _stuck_outcome(self, turn: int) -> dict:
        x, y, yaw = self.nav.pose()
        err = self.nav.last_error() if hasattr(self.nav, "last_error") else None
        info = {"reason": self.stuck.reason, "pose": {"x": round(x, 3), "y": round(y, 3), "yaw": round(yaw, 3)},
                "target": self._target,
                "goal": None if self._goal is None else {"x": self._goal.x, "y": self._goal.y, "yaw": self._goal.yaw},
                "nav_error": err}
        snap = self.nav.costmap_snapshot() if hasattr(self.nav, "costmap_snapshot") else None   # before cancel
        self.nav.cancel()
        self.log("stuck", turn=turn, **info)
        if snap is not None:                 # log extension (2026-12-14): costmaps at the moment of STUCK
            self.log("stuck_costmaps", **snap)
        return {"status": "STUCK", "turns": turn, "stuck": info}

    def manifest(self) -> dict:
        return {"version": TOOLSET_VERSION[self.toolset], "toolset": self.toolset,
                "toolset_name": self.toolset, "prompt_sha256": hashlib.sha256(self.system.encode()).hexdigest(),
                "strategy": self.strategy,
                **({"relation_check": {"words": rules.RELATION_WORDS_ZH + rules.RELATION_WORDS_EN,
                                       "result": RELATION_CHECK_RESULT, "max_per_episode": 1}}
                   if self.relation_check else {}),
                **({} if self.find_ref == "current" and not self.arrival_poll else
                   {"find_ref": self.find_ref, "arrival_poll": self.arrival_poll,
                    "arrival_poll_s": ARRIVAL_POLL_S}),
                "system_sha256": hashlib.sha256(self.system.encode()).hexdigest(), "done_radius_m": DONE_RADIUS, "wait_timeout_s": WAIT_TIMEOUT_S,
                "max_turns": self.max_turns, "memory": self.memory.source, "llm": self.llm.manifest(),
                "stuck": self.stuck.params(), "arrival": self.arrival.params(),
                "result_format_sha256": result_format_sha256(self.toolset),
                **({} if self.mode == "multi" else
                   {"mode": self.mode,
                    "single_intent": {"toolset": "si", "version": TOOLSET_VERSION["si"],
                                      "prompt_sha256": hashlib.sha256(SYSTEM_SI.encode()).hexdigest(),
                                      "max_steps": SI_MAX_STEPS, "step_timeout_s": SI_STEP_TIMEOUT_S,
                                      "fallbacks": list(SI_FALLBACKS), "fallback_toolset": self.toolset}})}

    def observation(self, instruction: str) -> dict:
        x, y, _ = self.nav.pose()
        return {"instruction": instruction, "known_labels": self.memory.labels(),
                "robot": {"x": round(x, 2), "y": round(y, 2)}}

    def run(self, instruction: str) -> dict:
        t_instruction = time.time()
        goals0 = len(self.nav.goal_times()) if hasattr(self.nav, "goal_times") else 0
        try:
            return self._run(instruction, t_instruction)
        finally:
            self._end_spec("spec_unused")   # the episode ended before the LLM adopted or replaced the speculation
            if hasattr(self.nav, "goal_times"):   # Nav2 accept times arrive asynchronously; logged once at the end
                self.log("nav_goal_times", goals=self.nav.goal_times()[goals0:])
            if hasattr(self.nav, "goal_feedback"):   # log extension (2026-12-14): Nav2 feedback summary per goal
                self.log("nav_feedback", goals=self.nav.goal_feedback()[goals0:])
            if getattr(self.nav, "unstick", False):   # navagent/unstick.py (run_m1 --unstick): every goal, triggered
                recs = [r for r in self.nav.unstick_log() if r["goal_index"] >= goals0]   # or not (round 4 item 2)
                if recs:
                    self.log("unstick", goals=recs)

    def _decision(self, turn: int, t_instruction: float, t_prompt: float, pose_req, meta: dict, t_parsed,
                  tool: str | None) -> None:
        """B-2: one latency/staleness record per LLM decision (epoch seconds; ttft from the streaming client)."""
        st = self._stamps
        upd = getattr(self.memory, "updated_at", None)
        rec = {"turn": turn, "tool": tool, "t_instruction": round(t_instruction, 3), "t_prompt": round(t_prompt, 3),
               **{k: meta.get(k) for k in ("t_send", "t_first_token", "t_done", "ttft_s", "latency_s", "model_served")},
               "t_parsed": t_parsed, "t_validated": st.get("t_validated"), "t_nav_sent": st.get("t_nav_sent"),
               "nav_goal_index": st.get("goal_index"),
               "memory_age_s": None if upd is None else round(meta.get("t_send", t_prompt) - upd, 3)}
        if meta.get("latency_control") is not None:   # TargetLatencyLLM (sim-time latency control) only
            rec["latency_control"] = meta["latency_control"]
        if "pose_sent" in st and pose_req is not None:
            rec["pose_shift_m"] = round(math.hypot(st["pose_sent"][0] - pose_req[0], st["pose_sent"][1] - pose_req[1]), 3)
        self.log("decision", **rec)

    def _run(self, instruction: str, t_instruction: float) -> dict:
        messages = [{"role": "system", "content": self.system},
                    {"role": "user", "content": json.dumps(self.observation(instruction), ensure_ascii=False)}]
        rx, ry, _ = self.nav.pose()         # C4 reference: estimated pose at the instruction, before speculation
        self._ref_pose = (rx, ry)
        self._commit_pose = None
        self._instruction, self._rel_blocked = instruction, False
        self._speculate(instruction)        # after the observation: the first prompt holds the start pose, as in S0
        if self.mode == "single-intent":
            return self._single_intent(instruction, t_instruction)
        return self._loop(messages, t_instruction, 1)

    def _loop(self, messages: list[dict], t_instruction: float, first_turn: int) -> dict:
        """The multi-turn loop (unchanged; single-intent mode enters it on a fallback with first_turn 2)."""
        errors = 0
        for turn in range(first_turn, self.max_turns + 1):
            t_prompt = time.time()
            pose_req = self.nav.pose()
            self._stamps = {}
            self.thinking = True
            try:
                content, meta = self._chat(messages)
            except LLMError as exc:
                self.log("llm_error", turn=turn, code=exc.code)
                return {"status": "LLM_ERROR", "turns": turn}
            finally:
                self.thinking = False
            if self._tick():
                self._decision(turn, t_instruction, t_prompt, pose_req, meta, None, None)
                return self._stuck_outcome(turn)
            try:
                call = parse_reply(content, self.tools)
            except ContractError as exc:
                self._decision(turn, t_instruction, t_prompt, pose_req, meta, round(time.time(), 3), None)
                errors += 1
                self.log("contract_error", turn=turn, detail=str(exc), raw=content[:2000], **meta)
                if errors >= MAX_CONTRACT_ERRORS:
                    return {"status": "CONTRACT_ERROR", "turns": turn}
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": json.dumps({"error": f"CONTRACT_ERROR: {exc}"})}]
                continue
            errors = 0
            t_parsed = round(time.time(), 3)
            result = self.execute(call)
            self.log("turn", turn=turn, call=call, result=result,
                     **{k: meta[k] for k in ("latency_s", "finish_reason", "usage") if k in meta})
            self._decision(turn, t_instruction, t_prompt, pose_req, meta, t_parsed, call["tool"])
            if result.get("terminal"):
                return {"status": result["terminal"], "turns": turn, "call": call}
            if self._tick():
                return self._stuck_outcome(turn)
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": json.dumps(result, ensure_ascii=False)}]
        self.nav.cancel()
        return {"status": "MAX_TURNS", "turns": self.max_turns}

    # ---- single-intent mode (v2.5) ---------------------------------------------------------------------------
    def _single_intent(self, instruction: str, t_instruction: float) -> dict:
        """One LLM call for the intent, then the program; a fallback continues in the multi-turn loop."""
        messages = [{"role": "system", "content": SYSTEM_SI},
                    {"role": "user", "content": json.dumps(self.observation(instruction), ensure_ascii=False)}]
        t_prompt = time.time()
        pose_req = self.nav.pose()
        self._stamps = {}
        self.thinking = True
        try:
            content, meta = self._chat(messages)
        except LLMError as exc:
            self.log("llm_error", turn=1, code=exc.code)
            return {"status": "LLM_ERROR", "turns": 1}
        finally:
            self.thinking = False
        if self._tick():
            self._decision(1, t_instruction, t_prompt, pose_req, meta, None, None)
            return self._stuck_outcome(1)
        try:
            intent = parse_intent(content, self.memory.labels())
        except ContractError as exc:
            self._decision(1, t_instruction, t_prompt, pose_req, meta, round(time.time(), 3), None)
            self.log("si_intent", valid=False, detail=str(exc), raw=content[:2000],
                     **{k: meta[k] for k in ("latency_s", "finish_reason", "usage") if k in meta})
            return self._si_fallback("F-INVALID", instruction, t_instruction, None, [], [])
        self._decision(1, t_instruction, t_prompt, pose_req, meta, round(time.time(), 3), "intent")
        self.log("si_intent", valid=True, intent=intent,
                 **{k: meta[k] for k in ("latency_s", "finish_reason", "usage") if k in meta})
        if intent["unanswerable"] is not None:
            self._end_spec("spec_unused")
            self.nav.cancel()
            return {"status": "NOT_FOUND", "turns": 1, "unanswerable": intent["unanswerable"]}
        done_steps, excluded, oid = [], [], None
        for k, st in enumerate(intent["steps"], 1):
            args = {"label": st["class"]}
            if st["relation"]:
                args["near"] = st["relation"]["ref"]
            rec = {"step": k, "class": st["class"], "near": args.get("near")}
            res = self._si_exec(k, "find", args)
            if res.get("error") or not res.get("objects"):
                return self._si_fallback("F-NOTFOUND", instruction, t_instruction, intent, done_steps + [rec], excluded)
            oid = rec["id"] = res["objects"][0]["id"]
            res = self._si_exec(k, "go_to", {"id": oid})
            if res.get("error"):
                excluded.append(oid)
                return self._si_fallback("F-NOPATH", instruction, t_instruction, intent, done_steps + [rec], excluded)
            t0 = time.monotonic()
            while True:
                res = self._si_exec(k, "wait", {})
                if self.stuck.reason:
                    excluded.append(oid)
                    return self._si_fallback("F-STUCK", instruction, t_instruction, intent, done_steps + [rec], excluded)
                if res.get("drive") == "succeeded":
                    break
                if res.get("drive") != "active":
                    err = self.nav.last_error() if hasattr(self.nav, "last_error") else None
                    code = "F-NOPATH" if err and err.get("code") == NO_VALID_PATH else "F-STUCK"
                    excluded.append(oid)
                    return self._si_fallback(code, instruction, t_instruction, intent, done_steps + [rec], excluded)
                if time.monotonic() - t0 > SI_STEP_TIMEOUT_S:
                    excluded.append(oid)
                    return self._si_fallback("F-TIMEOUT", instruction, t_instruction, intent, done_steps + [rec], excluded)
            done_steps.append(dict(rec, reached=True))
        res = self._si_exec(len(intent["steps"]), "done", {"id": oid})
        if res.get("terminal"):
            return {"status": "DONE", "turns": 1, "call": {"tool": "done", "args": {"id": oid}}}
        return self._si_fallback("F-NOTTHERE", instruction, t_instruction, intent, done_steps, excluded)

    def _si_exec(self, step: int, tool: str, args: dict) -> dict:
        """One program action through the same tool code the LLM uses (speculation adoption, retries, arrival)."""
        call = {"tool": tool, "args": args}
        result = self.execute(call)
        self.log("si_step", step=step, call=call, result=result)
        if tool != "wait":
            self._tick()
        return result

    def _si_fallback(self, code: str, instruction: str, t_instruction: float, intent, steps: list, excluded: list) -> dict:
        """Hand over to the multi-turn m1n loop from the current pose (proposal section 2)."""
        self._end_spec("spec_dropped", fallback=code)
        self.nav.cancel()
        self.stuck, self.arrival = StuckDetector(), ProximityArrival()
        self._target = self._goal = self._last_result = None
        self.log("si_fallback", code=code, steps=steps, excluded=excluded)
        obs = self.observation(instruction)
        obs["single_intent"] = {"intent": intent, "executed": steps, "failure": code, "excluded_ids": excluded}
        messages = [{"role": "system", "content": self.system},
                    {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}]
        out = self._loop(messages, t_instruction, 2)
        out["fallback"] = code
        return out

    # ---- tools (deterministic) ----------------------------------------------------------------------------
    def execute(self, call: dict) -> dict:
        tool, args = call["tool"], call["args"]
        x, y, _ = self.nav.pose()
        if tool == "find":
            if self.relation_check and not self._rel_blocked and not args.get("near"):
                words = rules.relation_words(self._instruction)
                if words:
                    self._rel_blocked = True
                    self.log("relation_check", label=args.get("label"), words=words)
                    return dict(RELATION_CHECK_RESULT)
            ref = self._find_ref(x, y)
            res, ids = self._find(args, ref)
            if "objects" in res and not res.get("error"):
                both = {"instruction": self._find(args, self._ref_pose or (x, y)), "current": self._find(args, (x, y))}
                extra = {}
                if self.find_ref == "committed":   # absent for current / instruction: their logs are unchanged
                    both["committed"] = self._find(args, ref)
                    extra["committed_pose"] = {"x": round(ref[0], 3), "y": round(ref[1], 3)}
                self.log("find_shadow", find_ref=self.find_ref, label=args.get("label"), near=args.get("near"),
                         instruction_pose=None if self._ref_pose is None else
                         {"x": round(self._ref_pose[0], 3), "y": round(self._ref_pose[1], 3)},
                         current_pose={"x": round(x, 3), "y": round(y, 3)}, **extra,
                         **{k: _shadow(r) for k, (r, _) in both.items()})
            if ids is not None:
                self._last_find_ids = ids
            return res
        if tool == "go_to":
            obj = self.memory.get(args["id"])
            if obj is None:
                return {"error": "UNKNOWN_ID"}
            rank = self._last_find_ids.index(obj.id) + 1 if obj.id in self._last_find_ids else None
            if self._spec is not None:
                sp = self._spec
                self._spec_tick(self.clock(), x, y, self.nav.nav_state())
                if sp["id"] == obj.id and not sp["failed"]:
                    return self._adopt(obj, x, y, rank)        # R4
                self._end_spec("retarget" if sp["id"] != obj.id else "spec_dropped", to=obj.id,
                               pose={"x": round(x, 3), "y": round(y, 3)})   # R5; R8: no new speculation
            if self._target == obj.id and self._last_result == "failed" and self._goal is not None:
                self._failed.setdefault(obj.id, []).append(self._goal)
            try:
                pose = self.validator.approach(obj, (x, y), exclude=self._failed.get(obj.id, ()))
            except GoalError as exc:
                return {"error": exc.code}
            self._stamps["t_validated"] = round(time.time(), 3)
            self._stamps["pose_sent"] = (x, y)
            if hasattr(self.nav, "goal_times"):
                self._stamps["goal_index"] = len(self.nav.goal_times())
            self.nav.navigate(pose)
            self._stamps["t_nav_sent"] = round(time.time(), 3)
            self.arrival.reset()
            self._goal_n += 1
            self.log("goal", id=obj.id, pose={"x": pose.x, "y": pose.y, "yaw": pose.yaw}, find_rank=rank)  # log only
            self._target, self._goal, self._last_result = obj.id, pose, None
            self._retries_left = self.approach_retry
            if self.approach_retry:
                self._err_at_send = self.nav.last_error() if hasattr(self.nav, "last_error") else None
            return {"status": "driving", "to": obj.id, "distance_m": round(math.hypot(pose.x - x, pose.y - y), 1)}
        if tool == "wait":
            if self._spec is not None:     # R10: a pending speculation looks exactly like S0 with no goal
                self._last_result = self._spec["visible_state"]
                return {"drive": self._spec["visible_state"]}
            state = self.nav_state_after_wait()
            self._last_result = state
            out = {"drive": state}
            target = self.memory.get(self._target) if self._target else None
            if target is not None:
                nx, ny, _ = self.nav.pose()
                d = target.dist(nx, ny)
                out["target"] = self._target
                out["distance_to_target_m"] = round(d, 1)
            return out
        if tool == "verify":
            obj = self.memory.get(args["id"])
            if obj is None:
                return {"error": "UNKNOWN_ID"}
            d = obj.dist(x, y)
            if d > VERIFY_RANGE:
                return {"error": "TOO_FAR", "distance_m": round(d, 1)}
            self.nav.cancel()
            ok = bool(self.looker(obj))
            self.log("verify", id=obj.id, confirmed=ok)
            if ok:
                self.verified.add(obj.id)
                return {"id": obj.id, "verified": True}
            self.memory.reject(obj.id)
            return {"id": obj.id, "verified": False, "removed_from_memory": True}
        if tool == "explore":
            self.nav.cancel()
            out = self.explorer()
            self.log("explore", **out)
            return out
        if tool == "done":
            obj = self.memory.get(args["id"])
            if obj is None:
                return {"error": "UNKNOWN_ID"}
            d = obj.dist(x, y)
            if d > DONE_RADIUS:
                return {"error": "NOT_THERE", "distance_m": round(d, 1)}
            if self.toolset == "m3" and obj.id not in self.verified:
                return {"error": "NOT_VERIFIED"}
            self.nav.cancel()
            return {"terminal": "DONE", "id": obj.id}
        self.nav.cancel()
        return {"terminal": TERMINAL[tool]}

    def _find(self, args: dict, ref: tuple[float, float]) -> tuple[dict, list[str] | None]:
        """find ranked and measured from ``ref`` (same result format as before v2.2); also the shown ids."""
        x, y = ref
        label = args["label"].strip().lower()
        if label not in self.memory.labels():
            return {"error": "UNKNOWN_LABEL", "known_labels": self.memory.labels()}, None
        near = args.get("near") if self.toolset in ("m1n", "m3") else None
        refs, ref_name = [], None
        if isinstance(near, str) and near.strip():
            ref_name = near.strip()
            one = self.memory.get(ref_name)
            if one is not None:
                refs = [one]
            elif ref_name.lower() in self.memory.labels():
                refs = self.memory.find(ref_name.lower(), (x, y), limit=10_000)
                if not refs:
                    return {"objects": [], "error": "NO_REFERENCE_OBJECTS", "near": ref_name}, None
            else:
                return {"error": "UNKNOWN_ID_OR_LABEL", "near": ref_name}, None
        cands = self.memory.find(label, (x, y), limit=10_000)
        if refs:
            rd = {o.id: min(min(o.dist(*r.center), r.dist(*o.center)) for r in refs if r.id != o.id)
                  for o in cands if any(r.id != o.id for r in refs)}
            cands = sorted((o for o in cands if o.id in rd and rd[o.id] <= NEAR_M), key=lambda o: (rd[o.id], o.id))
            if not cands:
                return {"objects": [], "note": f"no known {label} within {NEAR_M} m of {ref_name}"}, None
        out = []
        for o in cands[:5]:
            item = {"id": o.id, "label": o.label, "distance_m": round(o.dist(x, y), 1)}
            if refs and self.toolset == "m1n":   # format F2 (user decision 2026-12-14 round 4; near_choice/RESULTS.md)
                del item["distance_m"]
            if refs:
                item["distance_from_" + ref_name.replace(" ", "_") + "_m"] = round(rd[o.id], 1)
            if self.toolset == "m3":
                item["sightings"] = o.sightings
                item["verified"] = o.id in self.verified
            out.append(item)
        return {"objects": out}, [o.id for o in cands[:5]]

    def _adopt(self, obj, x: float, y: float, rank) -> dict:
        """R4: the LLM chose the speculative target: keep that Nav2 goal (no new approach pose, no resend)."""
        sp, self._spec = self._spec, None
        pose = sp["pose"]
        self._stamps["t_validated"] = round(time.time(), 3)
        self._stamps["pose_sent"] = (x, y)
        self._goal_n += 1
        if sp["arrived"]:
            self._arrived_goal = self._goal_reported = self._goal_n
            self.arrivals.append({"how": sp["arrived"], "goal_n": self._goal_n, "target": obj.id, "speculative": True})
            self._commit_ref(x, y)
        self.log("goal", id=obj.id, pose={"x": pose.x, "y": pose.y, "yaw": pose.yaw}, find_rank=rank, adopted=True)
        self.log("spec_adopted", id=obj.id, arrived=sp["arrived"], pose={"x": round(x, 3), "y": round(y, 3)})
        self._target, self._goal, self._last_result = obj.id, pose, None
        self._retries_left = 0    # approach_retry covers goals sent by go_to only, not an adopted speculation
        return {"status": "driving", "to": obj.id, "distance_m": round(math.hypot(pose.x - x, pose.y - y), 1)}

    def nav_state_after_wait(self) -> str:
        """Block up to WAIT_TIMEOUT_S while the drive is active, sampling for arrival and STUCK once per second
        (with arrival_poll: arrival every ARRIVAL_POLL_S)."""
        state = self._nav_state()
        t0 = time.monotonic()
        while state == "active" and time.monotonic() - t0 < WAIT_TIMEOUT_S:
            step = min(1.0, WAIT_TIMEOUT_S - (time.monotonic() - t0))
            if self.arrival_poll:              # C3: arrival every ARRIVAL_POLL_S inside the 1 s tick
                t1 = time.monotonic()
                while self._nav_state() == "active":
                    left = step - (time.monotonic() - t1)
                    if left <= 0:
                        break
                    self.nav.wait_result(min(ARRIVAL_POLL_S, left))
                    if self._nav_state() == "active":
                        self._arrival_poll()
            else:
                self.nav.wait_result(step)
            if self._tick():
                break
            state = self._nav_state()
        return self._nav_state()
