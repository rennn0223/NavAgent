"""OpenAI-compatible chat client (stdlib only).

JSON mode, thinking off (sent explicitly), no environment proxies. Only ``content`` is returned:
reasoning fields are never read, logged or printed (SPEC NTB-7). Service error bodies are not kept.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

DEFAULT_SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5}


class LLMError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ChatClient:
    def __init__(self, endpoint: str, model: str, sampling: dict | None = None, max_tokens: int = 512,
                 timeout_s: float = 60.0, json_mode: bool = True):
        self.endpoint, self.model = endpoint.rstrip("/"), model
        self.json_mode = json_mode  # False: free text (e.g. a JSON list, which json_object mode cannot give)
        self.sampling = dict(DEFAULT_SAMPLING if sampling is None else sampling)
        self.max_tokens, self.timeout_s = max_tokens, timeout_s
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def manifest(self) -> dict:
        return {"endpoint": self.endpoint, "model": self.model, "sampling": self.sampling,
                "max_tokens": self.max_tokens, "thinking": False,
                "response_format": "json_object" if self.json_mode else "text"}

    def body(self, messages: list[dict]) -> dict:
        body = {"model": self.model, "messages": messages, "max_tokens": self.max_tokens,
                "chat_template_kwargs": {"enable_thinking": False}, **self.sampling}
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def chat(self, messages: list[dict]) -> tuple[str, dict]:
        """Returns (content, meta) where meta has latency_s, finish_reason and usage."""
        req = urllib.request.Request(self.endpoint + "/chat/completions", data=json.dumps(self.body(messages)).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.monotonic()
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
                "usage": obj.get("usage")}
        return content, meta
