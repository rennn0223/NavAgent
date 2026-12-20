"""Chat front end: type a sentence, the robot goes there, the screen says what it is doing. Stdlib only.

Not an experiment runner. It reuses the thesis agent (``navagent.agent.Agent``) unchanged and only reads its log
events to narrate. Two additions exist here and nowhere else:
- ``ask_user`` is a round trip: the question is shown, the user's answer goes back to the model as the tool result
  and the multi-turn loop continues (in run_m1.py ``ask_user`` still ends the episode).
- every instruction can be stopped (/stop) and, optionally, every navigation goal needs the user's confirmation.
Model output shown on screen is reduced to printable text; reasoning fields are never read (llm.py).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import queue
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable

from .agent import Agent
from .llm import ChatClient, LLMError
from . import zh

CHAT_VERSION = "0.1.2"
MODES = {"single": "single-intent", "multi": "multi"}
API_STYLES = ("vllm", "openai")
DEFAULT_KEY_ENV = "NAVAGENT_API_KEY"
DEFAULT_MODEL = "Qwen/Qwen4-35B-A3B-FP8"
MAX_TURNS = 20
PROGRESS_S = 3.0
PROGRESS_STEP_M = 0.5
MAX_SHOWN = 300

LABELS = {
    "zh": {"sofa": "沙發", "information desk": "服務台", "reception desk": "接待櫃台", "cabinet": "櫃子",
           "water cooler": "飲水機", "desk": "辦公桌", "table": "桌子", "chair": "椅子", "plant": "盆栽",
           "shelf": "架子", "door": "門", "box": "箱子", "barrier": "欄杆"},
    "en": {},
}

MSG = {
    "zh": {
        "thinking": "理解中…",
        "moving_first": "先往〈{label}〉移動，確認中",
        "at_spec": "已在〈{label}〉旁邊，等確認",
        "confirmed": "已確認目標：〈{label}〉",
        "confirmed_seq": "已確認目標：依序 {labels}",
        "confirmed_near": "已確認目標：〈{ref}〉旁邊的〈{label}〉",
        "keep_going": "繼續往〈{label}〉行駛",
        "retarget": "改去〈{label}〉：{why}",
        "why_class": "你要的是〈{new}〉，不是〈{old}〉",
        "why_near": "你要的是〈{ref}〉旁邊的那一個",
        "why_other": "另一個〈{new}〉比較符合",
        "driving": "行駛中：前往〈{label}〉，約 {d:.1f} m",
        "remaining": "行駛中，剩餘約 {d:.1f} m",
        "arrived": "已到達〈{label}〉",
        "searching": "在記憶裡找〈{label}〉",
        "searching_near": "在記憶裡找〈{ref}〉旁邊的〈{label}〉",
        "unreachable": "到不了〈{label}〉旁邊，換一個試試",
        "retry_pose": "換一個停車點再試",
        "fallback": "改成一步一步問模型（{why}）",
        "F-INVALID": "看不懂模型的回覆",
        "F-NOTFOUND": "記憶裡找不到符合的東西",
        "F-NOPATH": "到不了那個位置",
        "F-STUCK": "車子卡住了",
        "F-TIMEOUT": "開太久還沒到",
        "F-NOTTHERE": "停下的地方離目標太遠",
        "format_retry": "模型回覆格式不對，重問一次",
        "ask": "需要你確認：{q}",
        "confirm_move": "要開往〈{label}〉附近嗎？約 {d:.1f} m。回答 y 開始，n 取消這個指令",
        "cant": "做不到：{why}",
        "why_refused": "要去的地方不在機器人的記憶裡，或這句話不是要移動的指令",
        "why_gave_up": "模型判斷這個指令完成不了",
        "why_gave_up_after": "模型判斷這個指令完成不了（先前：{why}）",
        "raw_reason": "（模型原文：{raw}）",
        "done": "完成。",
        "stopped": "已停止：目標已取消，車子停下。",
        "declined": "已取消：你沒有同意這次移動，車子不動。",
        "why_stuck": "車子卡住了",
        "why_llm": "模型服務沒有回應",
        "why_turns": "來回太多次仍沒完成",
        "why_contract": "模型連續回覆格式錯誤",
        "why_asked": "還需要你補充說明",
        "busy": "還在執行上一個指令。要換指令請先 /stop。",
        "status_idle": "狀態：閒置",
        "status_run": "狀態：執行中",
        "status_target": "目前目標：〈{label}〉，剩餘約 {d:.1f} m",
        "status_wait": "等你回答：{q}",
        "status_mode": "模式：{mode}；先動：{strategy}；每次移動前確認：{confirm}",
        "mode_single": "單次意圖（失敗時退回多輪）",
        "mode_multi": "多輪",
        "mode_set": "模式改為：{mode}（下一個指令起生效）",
        "mode_bad": "用法：/mode single 或 /mode multi",
        "on": "開", "off": "關",
        "unknown_cmd": "不認得的指令，打 /help 看用法",
        "help": ("打一句話告訴機器人要去哪裡，例如「去沙發」、「我要喝水」。\n"
                 "/status  目前狀態\n/stop    取消目標並停車（任何時候都有效）\n"
                 "/mode    切換 single（單次意圖）或 multi（多輪）\n/help    這段說明\n/exit    停車並離開"),
        "bye": "再見。",
        "welcome": "NavAgent 對話介面 {v}（後端：{backend}）。打 /help 看用法。",
        "rules_tag": "（規則模式，不是語言模型）",
        "rules_banner": "目前是規則模式：用關鍵字規則找目標，不是語言模型，也不連任何模型服務。",
        "rules_cant": "規則模式聽不懂這句話；接上語言模型後可以處理",
        "rules_no_multi": "規則模式只有單次意圖，無法改成一步一步處理；接上語言模型後可以處理",
        "rules_mode_only": "規則模式只有單次意圖；要用多輪請接上語言模型",
    },
    "en": {
        "thinking": "Understanding…",
        "moving_first": "Moving toward the {label} first, confirming",
        "at_spec": "Next to the {label}, waiting for confirmation",
        "confirmed": "Target confirmed: {label}",
        "confirmed_seq": "Target confirmed: {labels}, in this order",
        "confirmed_near": "Target confirmed: the {label} next to the {ref}",
        "keep_going": "Continuing to the {label}",
        "retarget": "Going to the {label} instead: {why}",
        "why_class": "you asked for the {new}, not the {old}",
        "why_near": "you meant the one next to the {ref}",
        "why_other": "another {new} fits better",
        "driving": "Driving to the {label}, about {d:.1f} m",
        "remaining": "Driving, about {d:.1f} m to go",
        "arrived": "Arrived at the {label}",
        "searching": "Looking up {label} in memory",
        "searching_near": "Looking up the {label} next to the {ref}",
        "unreachable": "Cannot reach the {label}, trying another",
        "retry_pose": "Trying another stopping point",
        "fallback": "Switching to step-by-step mode ({why})",
        "F-INVALID": "the model's reply was not understood",
        "F-NOTFOUND": "nothing in memory matches",
        "F-NOPATH": "that spot cannot be reached",
        "F-STUCK": "the robot got stuck",
        "F-TIMEOUT": "the drive took too long",
        "F-NOTTHERE": "the robot stopped too far from the target",
        "format_retry": "The model's reply had the wrong format, asking again",
        "ask": "Please confirm: {q}",
        "confirm_move": "Drive to the {label}? About {d:.1f} m. Answer y to go, n to cancel this instruction",
        "cant": "Cannot do it: {why}",
        "why_refused": "the place is not in the robot's memory, or the sentence is not a request to move",
        "why_gave_up": "the model judged that this instruction cannot be completed",
        "why_gave_up_after": "the model judged that this instruction cannot be completed (earlier: {why})",
        "raw_reason": " (model's words: {raw})",
        "done": "Done.",
        "stopped": "Stopped: goal canceled, the robot is standing still.",
        "declined": "Canceled: you did not approve this move; the robot stays put.",
        "why_stuck": "the robot got stuck",
        "why_llm": "the model service did not answer",
        "why_turns": "too many turns without finishing",
        "why_contract": "the model kept replying in the wrong format",
        "why_asked": "more details are needed",
        "busy": "Still working on the last instruction. Use /stop first to give a new one.",
        "status_idle": "Status: idle",
        "status_run": "Status: working",
        "status_target": "Current target: {label}, about {d:.1f} m to go",
        "status_wait": "Waiting for your answer: {q}",
        "status_mode": "Mode: {mode}; move first: {strategy}; confirm each move: {confirm}",
        "mode_single": "single intent (falls back to multi-turn)",
        "mode_multi": "multi-turn",
        "mode_set": "Mode set to: {mode} (from the next instruction)",
        "mode_bad": "Usage: /mode single or /mode multi",
        "on": "on", "off": "off",
        "unknown_cmd": "Unknown command, type /help",
        "help": ("Type where the robot should go, e.g. \"go to the sofa\" or \"I want some water\".\n"
                 "/status  current state\n/stop    cancel the goal and stop (works any time)\n"
                 "/mode    switch between single (single intent) and multi (multi-turn)\n/help    this text\n"
                 "/exit    stop and quit"),
        "bye": "Bye.",
        "welcome": "NavAgent chat {v} (backend: {backend}). Type /help for usage.",
        "rules_tag": " (rule mode, not a language model)",
        "rules_banner": "Rule mode: targets come from a keyword rule, not a language model; no model service is used.",
        "rules_cant": "Rule mode does not understand this sentence; a language model can handle it",
        "rules_no_multi": "Rule mode has single intent only and cannot go step by step; a language model can handle it",
        "rules_mode_only": "Rule mode has single intent only; connect a language model for multi-turn",
    },
}
YES = {"y", "yes", "是", "好", "對", "可以", "ok"}
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def shown(text) -> str:
    """Model or user text for the screen: control and escape characters removed, at most MAX_SHOWN characters."""
    return _CTRL.sub("", str(text))[:MAX_SHOWN]


class _AuthHandler(urllib.request.BaseHandler):
    """Adds the Authorization header to every request; the key lives only in this object (never logged)."""

    def __init__(self, key: str):
        self._key = key

    def http_request(self, req):
        req.add_unredirected_header("Authorization", "Bearer " + self._key)
        return req

    https_request = http_request

    def __repr__(self) -> str:
        return "_AuthHandler(<hidden>)"


class EndpointClient(ChatClient):
    """ChatClient for any OpenAI-compatible server. The API key is read from the environment variable named by
    ``key_env`` only; it is not stored in the manifest, the log or any file. ``api_style`` "vllm" sends the same
    body as the experiments (thinking off, Qwen sampling); "openai" sends only standard fields."""

    def __init__(self, endpoint: str, model: str, key_env: str = DEFAULT_KEY_ENV, api_style: str = "vllm",
                 timeout_s: float = 60.0):
        if api_style not in API_STYLES:
            raise ValueError(api_style)
        super().__init__(endpoint, model, timeout_s=timeout_s)
        self.api_style, self.key_env = api_style, key_env
        key = os.environ.get(key_env, "") if key_env else ""
        self.has_key = bool(key)
        handlers = [urllib.request.ProxyHandler({})] + ([_AuthHandler(key)] if key else [])
        self._opener = urllib.request.build_opener(*handlers)

    def body(self, messages: list[dict]) -> dict:
        if self.api_style == "vllm":
            return super().body(messages)
        return {"model": self.model, "messages": messages, "max_tokens": self.max_tokens,
                "temperature": self.sampling.get("temperature", 0.7), "top_p": self.sampling.get("top_p", 0.8),
                "response_format": {"type": "json_object"}}

    def manifest(self) -> dict:
        return dict(super().manifest(), api_style=self.api_style, key_env=self.key_env, key_set=self.has_key)


class StopControl:
    """One per instruction: /stop, a declined move or /exit sets it."""

    def __init__(self):
        self.event = threading.Event()
        self.reason: str | None = None

    def set(self, reason: str) -> None:
        if not self.event.is_set():
            self.reason = reason
            self.event.set()

    def is_set(self) -> bool:
        return self.event.is_set()


class GuardedLLM:
    """No model call starts, and no reply is used, after a stop (the agent then ends with LLM_ERROR)."""

    def __init__(self, llm, stop: StopControl):
        self.llm, self.stop = llm, stop

    def chat(self, messages):
        if self.stop.is_set():
            raise LLMError("STOPPED")
        out = self.llm.chat(messages)
        if self.stop.is_set():
            raise LLMError("STOPPED")
        return out

    def manifest(self) -> dict:
        return self.llm.manifest()


class GuardedNav:
    """Navigation backend wrapper: after a stop no goal is sent and the state reads "canceled"; with ``confirm``
    every goal (speculative, go_to or approach retry) waits for the user's yes first."""

    def __init__(self, nav, stop: StopControl, confirm: Callable | None = None):
        self._nav, self._stop, self._confirm = nav, stop, confirm

    def __getattr__(self, name):
        return getattr(self._nav, name)

    def navigate(self, pose) -> None:
        if self._stop.is_set():
            return
        if self._confirm is not None and not self._confirm(pose):
            self._stop.set("declined")
            self._nav.cancel()
            return
        if self._stop.is_set():
            return
        self._nav.navigate(pose)

    def nav_state(self) -> str:
        return "canceled" if self._stop.is_set() else self._nav.nav_state()

    def wait_result(self, timeout_s: float) -> str:
        if self._stop.is_set():
            return "canceled"
        end = time.monotonic() + timeout_s
        while True:
            left = end - time.monotonic()
            state = self._nav.wait_result(min(0.1, max(0.0, left)))
            if self._stop.is_set():
                return "canceled"
            if state != "active" or left <= 0:
                return state

    def cancel(self) -> None:
        self._nav.cancel()


class ChatAgent(Agent):
    """The thesis agent with one change: ``ask_user`` asks the person and continues (chat front end only)."""

    def __init__(self, *args, ask_fn: Callable[[str], str | None] | None = None, **kw):
        super().__init__(*args, **kw)
        self.ask_fn = ask_fn

    def execute(self, call: dict) -> dict:
        if call["tool"] != "ask_user" or self.ask_fn is None:
            return super().execute(call)
        self.nav.cancel()
        answer = self.ask_fn(call["args"]["question"])
        if answer is None:
            return {"terminal": "ASKED"}
        self.log("user_answer", answer=answer)
        return {"user_answer": answer}


class Narrator:
    """Agent log events -> one plain-language status line each (or none). Ids only with ``verbose``."""

    QUIET = {"find_shadow", "decision", "nav_goal_times", "nav_feedback", "unstick", "stuck_costmaps"}

    def __init__(self, memory, nav, say: Callable[[str], None], lang: str = "zh", verbose: bool = False):
        self.memory, self.nav, self.say, self.lang, self.verbose = memory, nav, say, lang, verbose
        self.m = MSG[lang]
        self.reset()

    def reset(self) -> None:
        self.target: str | None = None
        self.goal_xy: tuple[float, float] | None = None
        self.spec_id: str | None = None
        self.intent: dict | None = None
        self.last_find: dict | None = None
        self.arrived: set = set()
        self.last_progress: float | None = None

    def label(self, oid_or_class: str | None) -> str:
        obj = self.memory.get(oid_or_class) if oid_or_class else None
        cls = obj.label if obj is not None else (oid_or_class or "?")
        name = LABELS.get(self.lang, {}).get(cls, cls)
        return f"{name}｜{obj.id}" if self.verbose and obj is not None else name

    def remaining(self) -> float | None:
        if self.goal_xy is None:
            return None
        x, y, _ = self.nav.pose()
        return math.hypot(self.goal_xy[0] - x, self.goal_xy[1] - y)

    def _why_retarget(self, old: str, new: str) -> str:
        o, n = self.memory.get(old), self.memory.get(new)
        if o is None or n is None or o.label != n.label:
            return self.m["why_class"].format(new=self.label(new), old=self.label(old))
        near = None
        if self.intent and self.intent.get("steps"):
            rel = self.intent["steps"][0].get("relation")
            near = rel and rel.get("ref")
        if self.last_find and self.last_find.get("near"):
            near = self.last_find["near"]
        if near:
            return self.m["why_near"].format(ref=self.label(near))
        return self.m["why_other"].format(new=self.label(new))

    def __call__(self, event: str, **d) -> None:
        m = self.m
        if self.verbose and event not in self.QUIET:
            self.say("  · " + event + " " + shown(json.dumps(d, ensure_ascii=False, default=str)))
        if event == "spec_goal":
            self.spec_id, self.target = d["id"], d["id"]
            self.goal_xy = (d["pose"]["x"], d["pose"]["y"])
            self.say(m["moving_first"].format(label=self.label(d["id"])))
        elif event == "spec_arrival":
            self.say(m["at_spec"].format(label=self.label(d["id"])))
        elif event == "si_intent" and d.get("valid") and d["intent"]["unanswerable"] is None:
            self.intent = d["intent"]
            steps = d["intent"]["steps"]
            if len(steps) == 1 and steps[0].get("relation"):
                self.say(m["confirmed_near"].format(label=self.label(steps[0]["class"]),
                                                    ref=self.label(steps[0]["relation"]["ref"])))
            elif len(steps) == 1:
                self.say(m["confirmed"].format(label=self.label(steps[0]["class"])))
            else:
                self.say(m["confirmed_seq"].format(labels=" → ".join(f"〈{self.label(s['class'])}〉" for s in steps)))
        elif event == "spec_adopted":
            self.spec_id = None
            if self.intent is None:
                self.say(m["confirmed"].format(label=self.label(d["id"])))
            elif not d.get("arrived"):
                self.say(m["keep_going"].format(label=self.label(d["id"])))
            if d.get("arrived"):
                self._arrived(d["id"])
        elif event == "retarget":
            self.spec_id = None
            self.say(m["retarget"].format(label=self.label(d["to"]), why=self._why_retarget(d["id"], d["to"])))
        elif event == "goal" and not d.get("adopted"):
            self.target = d["id"]
            self.goal_xy = (d["pose"]["x"], d["pose"]["y"])
            self.last_progress = None
            self.say(m["driving"].format(label=self.label(d["id"]), d=self.remaining() or 0.0))
        elif event == "arrival":
            self._arrived(d.get("target"))
        elif event == "approach_retry":
            self.say(m["retry_pose"])
        elif event == "si_fallback":
            self.intent = None
            self.say(m["fallback"].format(why=m.get(d["code"], d["code"])))
        elif event == "contract_error":
            self.say(m["format_retry"])
        elif event == "turn":
            call, res = d["call"], d.get("result") or {}
            if call["tool"] == "find":
                self.last_find = call["args"]
                near = call["args"].get("near")
                if near:
                    self.say(m["searching_near"].format(label=self.label(call["args"]["label"]), ref=self.label(near)))
                else:
                    self.say(m["searching"].format(label=self.label(call["args"]["label"])))
            elif call["tool"] == "go_to" and res.get("error") in ("NO_APPROACH", "NOT_REACHABLE"):
                self.say(m["unreachable"].format(label=self.label(call["args"]["id"])))

    def _arrived(self, oid) -> None:
        self.goal_xy = None
        self.say(self.m["arrived"].format(label=self.label(oid)))

    def progress(self) -> None:
        """Periodic remaining-distance line while a goal is active (called by the session's ticker)."""
        if self.goal_xy is None or self.nav.nav_state() != "active":
            return
        d = self.remaining()
        if d is None:
            return
        if self.last_progress is None or self.last_progress - d >= PROGRESS_STEP_M:
            self.last_progress = d
            self.say(self.m["remaining"].format(d=d))

    def _raw(self, text) -> str:
        """The model's own reason, appended only with --verbose and unconverted (round 3: the plain screen shows
        a fixed explanation chosen by the outcome code, never the model's words)."""
        return self.m["raw_reason"].format(raw=shown(text)) if self.verbose and text else ""

    def outcome(self, out: dict, stop: StopControl) -> str | None:
        """Final line of an instruction; None after /stop or /exit (the stop line was already shown). The reason is
        a fixed text per outcome code (NOT_FOUND, GAVE_UP with its fallback code, STUCK, ...)."""
        m = self.m
        if stop.is_set():
            return m["declined"] if stop.reason == "declined" else None
        st = out.get("status")
        if st == "DONE":
            return m["done"]
        if st == "NOT_FOUND":
            return m["cant"].format(why=m["why_refused"]) + self._raw(out.get("unanswerable"))
        if st == "GAVE_UP":
            fb = out.get("fallback")
            why = m["why_gave_up_after"].format(why=m.get(fb, fb)) if fb else m["why_gave_up"]
            return m["cant"].format(why=why) + self._raw((out.get("call") or {}).get("args", {}).get("reason"))
        why = {"STUCK": "why_stuck", "LLM_ERROR": "why_llm", "MAX_TURNS": "why_turns",
               "CONTRACT_ERROR": "why_contract", "ASKED": "why_asked"}.get(st)
        return m["cant"].format(why=m[why] if why else str(st))


def default_log_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "navagent" / "chat"


class ChatSession:
    """Owns one conversation: runs each instruction in a worker thread, takes answers and commands from
    ``handle_line`` (called by the input loop, or by tests), writes every status and agent event to a JSONL log."""

    def __init__(self, llm, memory, validator, nav, *, backend: str = "mock", mode: str = "single",
                 strategy: str = "S1g", confirm_each_move: bool = False, lang: str = "zh", verbose: bool = False,
                 out: Callable[[str], None] = print, log_dir: Path | None = None, approach_retry: int = 0,
                 progress_s: float = PROGRESS_S, rules_mode: bool = False,
                 convert: Callable[[str], str] | None = None, on_ready: Callable[[], None] | None = None):
        """``rules_mode``: the client is navagent.rules_mode.RulesClient (no language model); single intent only,
        and every instruction's first and last line say so. ``on_ready`` is called from the worker after a turn's
        last line and after a question, i.e. when the next typed line is expected (the terminal draws its prompt
        then)."""
        if mode not in MODES:
            raise ValueError(mode)
        if rules_mode and mode != "single":
            raise ValueError("rule mode supports single intent only")
        self.rules_mode = rules_mode
        self._to_tw = convert or zh.to_tw
        self._instruction = ""
        self.llm, self.memory, self.validator, self.nav = llm, memory, validator, nav
        self.backend, self.mode, self.strategy = backend, mode, strategy
        self.confirm_each_move, self.lang, self.verbose = confirm_each_move, lang, verbose
        self.approach_retry, self.progress_s = approach_retry, progress_s
        self.m = MSG[lang]
        self._out = out
        self._out_lock = threading.Lock()
        self.on_ready = on_ready
        self._answers: queue.Queue = queue.Queue()
        self._pending: str | None = None
        self._worker: threading.Thread | None = None
        self.stop = StopControl()
        self.narrator: Narrator | None = None
        self.outcomes: list[dict] = []
        log_dir = Path(log_dir) if log_dir is not None else default_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.log_path = log_dir / f"chat_{stamp}.jsonl"
        self._log_lock = threading.Lock()
        self._record("session", chat_version=CHAT_VERSION, backend=backend, mode=mode, strategy=strategy,
                     rules_mode=rules_mode,
                     confirm_each_move=confirm_each_move, llm=llm.manifest(), memory=memory.source,
                     objects=len(memory.objects))

    # ---- output and log ------------------------------------------------------------------------------------
    def _record(self, kind: str, **data) -> None:
        rec = {"t": round(time.time(), 3), "kind": kind, **data}
        with self._log_lock, open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def say(self, text: str) -> None:
        self._record("status", text=text)
        with self._out_lock:
            self._out(text)

    # ---- state ---------------------------------------------------------------------------------------------
    def busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def wait_idle(self, timeout_s: float = 30.0) -> bool:
        w = self._worker
        if w is not None:
            w.join(timeout_s)
        return not self.busy()

    def waiting_for(self) -> str | None:
        return self._pending

    # ---- input ---------------------------------------------------------------------------------------------
    def handle_line(self, line: str) -> bool:
        """One line from the user. Returns False after /exit."""
        line = line.strip()
        if not line:
            return True
        self._record("user", text=line)
        if line.startswith("/"):
            return self._command(line)
        if self._pending is not None:
            self._pending = None
            self._answers.put(line)
            return True
        if self.busy():
            self.say(self.m["busy"])
            return True
        self._start(line)
        return True

    def _command(self, line: str) -> bool:
        cmd, _, arg = line.partition(" ")
        cmd = cmd.lower()
        if cmd == "/stop":
            self.do_stop("user")
        elif cmd == "/status":
            self._status()
        elif cmd == "/mode":
            arg = arg.strip().lower()
            if arg not in MODES:
                self.say(self.m["mode_bad"])
            elif self.rules_mode and arg != "single":
                self.say(self.m["rules_mode_only"])
            else:
                self.mode = arg
                self.say(self.m["mode_set"].format(mode=self.m["mode_" + arg]))
        elif cmd == "/help":
            self.say(self.m["help"])
        elif cmd in ("/exit", "/quit"):
            if self.busy():
                self.do_stop("exit")
                self.wait_idle(10.0)
            self.say(self.m["bye"])
            return False
        else:
            self.say(self.m["unknown_cmd"])
        return True

    def do_stop(self, reason: str) -> None:
        """Cancel the goal and stop at once; the worker ends at its next model call or wait."""
        self.stop.set(reason)
        self.nav.cancel()
        self._answers.put(None)
        self._record("stop", reason=reason)
        self.say(self.m["stopped"])

    def _status(self) -> None:
        m = self.m
        self.say(m["status_run"] if self.busy() else m["status_idle"])
        n = self.narrator
        if self.busy() and n is not None and n.goal_xy is not None:
            self.say(m["status_target"].format(label=n.label(n.target), d=n.remaining() or 0.0))
        if self._pending is not None:
            self.say(m["status_wait"].format(q=self._pending))
        self.say(m["status_mode"].format(mode=m["mode_" + self.mode], strategy=self.strategy,
                                         confirm=m["on"] if self.confirm_each_move else m["off"]))
        if self.rules_mode:
            self.say(m["rules_banner"])
        if self.verbose:
            x, y, yaw = self.nav.pose()
            self.say(f"  · pose x={x:.2f} y={y:.2f} yaw={yaw:.2f}; backend={self.backend}; log={self.log_path}")

    # ---- prompts from the worker ---------------------------------------------------------------------------
    def _prompt(self, text: str) -> str | None:
        """Show a question and block the worker until the user answers (None after a stop)."""
        while not self._answers.empty():
            self._answers.get_nowait()
        if self.stop.is_set():
            return None
        self._pending = text
        self.say(text)
        self._ready()
        try:
            while True:
                try:
                    ans = self._answers.get(timeout=0.1)
                except queue.Empty:
                    if self.stop.is_set():
                        return None
                    continue
                return None if ans is None or self.stop.is_set() else ans
        finally:
            self._pending = None

    def _ready(self) -> None:
        if self.on_ready is not None:
            self.on_ready()

    def model_text(self, text: str) -> str:
        """Model text for the screen: Simplified -> Traditional (Taiwan) when the user wrote Chinese, unchanged when
        not. The log keeps the original (kind "model_text")."""
        out = self._to_tw(text) if zh.has_cjk(self._instruction) else text
        self._record("model_text", original=text, shown=out)
        return out

    def _ask(self, question: str) -> str | None:
        return self._prompt(self.m["ask"].format(q=shown(self.model_text(question))))

    def _confirm(self, pose) -> bool:
        objs = list(self.memory.objects.values())
        near = min(objs, key=lambda o: o.dist(pose.x, pose.y)) if objs else None
        x, y, _ = self.nav.pose()
        ans = self._prompt(self.m["confirm_move"].format(
            label=self.narrator.label(near.id) if near else "?", d=math.hypot(pose.x - x, pose.y - y)))
        ok = ans is not None and ans.strip().lower() in YES
        self._record("confirm_move", pose={"x": pose.x, "y": pose.y}, approved=ok)
        return ok

    # ---- one instruction -----------------------------------------------------------------------------------
    def _start(self, instruction: str) -> None:
        self.stop = StopControl()
        stop = self.stop
        nav = GuardedNav(self.nav, stop, self._confirm if self.confirm_each_move else None)
        self.narrator = Narrator(self.memory, nav, self.say, self.lang, self.verbose)
        narrator = self.narrator

        def log(event: str, **data) -> None:
            self._record("event", event=event, **data)
            if not stop.is_set():
                narrator(event, **data)

        agent = ChatAgent(GuardedLLM(self.llm, stop), self.memory, self.validator, nav, log=log,
                          max_turns=MAX_TURNS, toolset="m1n", strategy=self.strategy, find_ref="committed",
                          arrival_poll=True, approach_retry=self.approach_retry, mode=MODES[self.mode],
                          ask_fn=self._ask)
        self._instruction = instruction
        self._record("instruction", text=instruction, mode=MODES[self.mode], agent=agent.manifest())
        self.say(self.m["thinking"] + (self.m["rules_tag"] if self.rules_mode else ""))

        def work() -> None:
            ticker_stop = threading.Event()

            def tick() -> None:
                while not ticker_stop.wait(self.progress_s):
                    if not stop.is_set() and self._pending is None:
                        narrator.progress()
            th = threading.Thread(target=tick, daemon=True)
            if self.progress_s > 0:
                th.start()
            try:
                out = agent.run(instruction)
            except Exception as exc:
                self.nav.cancel()
                out = {"status": "ERROR", "error": type(exc).__name__}
            finally:
                ticker_stop.set()
                if th.is_alive():
                    th.join(1.0)
            if stop.is_set():
                self.nav.cancel()
            self.outcomes.append({"instruction": instruction, "stopped": stop.reason, **out})
            self._record("outcome", stopped=stop.reason, **out)
            text = narrator.outcome(out, stop)
            if self.rules_mode and not stop.is_set():
                if out.get("status") == "NOT_FOUND":
                    text = self.m["rules_cant"]
                elif out.get("status") == "GAVE_UP":
                    text = self.m["rules_no_multi"]
            if text is not None:
                tag = self.rules_mode and text not in (self.m["rules_cant"], self.m["rules_no_multi"])
                self.say(text + (self.m["rules_tag"] if tag else ""))
            self._ready()

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()


def welcome(lang: str, backend: str) -> str:
    return MSG[lang]["welcome"].format(v=CHAT_VERSION, backend=backend)
