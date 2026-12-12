"""OpenAI-compatible chat client (stdlib only).

JSON mode, thinking off (sent explicitly), no environment proxies. Only ``content`` is returned:
reasoning fields are never read, logged or printed (SPEC NTB-7). Service error bodies are not kept.
With ``stream=True`` (the agent; B-2 latency trace) the reply is read as server-sent events to time the first
content token; reasoning deltas, if any, are dropped unread. The content is the same as without streaming.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

# Minimal server-ization (axis C): one setting moves every client (agent, verifier, perception) to another
# OpenAI-compatible server; each reply's served model is counted and logged.
DEFAULT_ENDPOINT = os.environ.get("NAVAGENT_LLM_ENDPOINT", "http://127.0.0.1:8001/v1")
DEFAULT_SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5}


class LLMError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ChatClient:
    def __init__(self, endpoint: str, model: str, sampling: dict | None = None, max_tokens: int = 512,
                 timeout_s: float = 60.0, json_mode: bool = True, stream: bool = False):
        self.endpoint, self.model = endpoint.rstrip("/"), model
        self.stream = stream
        self.json_mode = json_mode  # False: free text (e.g. a JSON list, which json_object mode cannot give)
        self.sampling = dict(DEFAULT_SAMPLING if sampling is None else sampling)
        self.max_tokens, self.timeout_s = max_tokens, timeout_s
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.served: dict[str, int] = {}   # model name reported by the server -> replies

    def served_summary(self) -> dict:
        """Which model actually answered, over all requests of this client (logged in run summaries)."""
        other = {m: n for m, n in self.served.items() if m != self.model}
        return {"requested": self.model, "endpoint": self.endpoint, "served": dict(self.served),
                "mismatch": sum(other.values())}

    def _count(self, served):
        key = str(served) if served is not None else "unknown"
        self.served[key] = self.served.get(key, 0) + 1

    def manifest(self) -> dict:
        return {"endpoint": self.endpoint, "model": self.model, "sampling": self.sampling,
                "max_tokens": self.max_tokens, "thinking": False, "stream": self.stream,
                "response_format": "json_object" if self.json_mode else "text"}

    def body(self, messages: list[dict]) -> dict:
        body = {"model": self.model, "messages": messages, "max_tokens": self.max_tokens,
                "chat_template_kwargs": {"enable_thinking": False}, **self.sampling}
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.stream:
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
        return body

    def chat(self, messages: list[dict]) -> tuple[str, dict]:
        """Returns (content, meta) where meta has latency_s, finish_reason and usage."""
        req = urllib.request.Request(self.endpoint + "/chat/completions", data=json.dumps(self.body(messages)).encode(),
                                     headers={"Content-Type": "application/json"})
        t0, t_send = time.monotonic(), time.time()
        if self.stream:
            return self._chat_stream(req, t0, t_send)
        try:
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                obj = json.load(resp)
        except urllib.error.HTTPError as exc:
            raise LLMError(f"HTTP_{exc.code}") from None  # body deliberately not read (may echo input)
        except (urllib.error.URLError, OSError, ValueError):
            raise LLMError("PROVIDER_ERROR") from None
        try:
            choice = obj["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("BAD_ENVELOPE") from None
        if not isinstance(content, str) or not content.strip():
            raise LLMError("EMPTY_CONTENT")
        meta = {"latency_s": round(time.monotonic() - t0, 3), "finish_reason": choice.get("finish_reason"),
                "usage": obj.get("usage"), "t_send": round(t_send, 3), "t_done": round(time.time(), 3),
                "model_served": obj.get("model")}
        self._count(meta["model_served"])
        return content, meta

    def _chat_stream(self, req, t0: float, t_send: float) -> tuple[str, dict]:
        parts, finish, usage, served, t_first = [], None, None, None, None
        try:
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    obj = json.loads(data)
                    served = obj.get("model", served)
                    if obj.get("usage"):
                        usage = obj["usage"]
                    for ch in obj.get("choices") or []:
                        piece = (ch.get("delta") or {}).get("content")   # only content; reasoning is never read
                        if piece:
                            if t_first is None:
                                t_first = time.monotonic()
                            parts.append(piece)
                        finish = ch.get("finish_reason") or finish
        except urllib.error.HTTPError as exc:
            raise LLMError(f"HTTP_{exc.code}") from None
        except (urllib.error.URLError, OSError, ValueError, AttributeError):
            raise LLMError("PROVIDER_ERROR") from None
        content = "".join(parts)
        if not content.strip():
            raise LLMError("EMPTY_CONTENT")
        t_end = time.monotonic()
        meta = {"latency_s": round(t_end - t0, 3), "finish_reason": finish, "usage": usage,
                "ttft_s": round(t_first - t0, 3), "t_send": round(t_send, 3),
                "t_first_token": round(t_send + (t_first - t0), 3), "t_done": round(t_send + (t_end - t0), 3),
                "model_served": served}
        self._count(served)
        return content, meta
