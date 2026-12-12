"""Artificial LLM latency for latency-sweep experiments (planned stage 5 / axis B). Stdlib only.

``DelayedLLM`` wraps a ChatClient-like object and holds every reply back by an extra delay, so the agent sees a
slower model without changing the model (and without changing GPU contention, unlike swapping models). The
agent's ``thinking`` flag covers the whole call, so the 10 Hz sampler counts the delay as LLM time.

Off unless a runner wraps its client explicitly. The delay is recorded per reply (``injected_delay_s``) and in the
manifest, and the timestamps in ``meta`` are those the agent experiences (``t_done`` after the delay).
"""
from __future__ import annotations

import random
import time


class DelayedLLM:
    def __init__(self, llm, delay_s: float = 0.0, jitter_s: float = 0.0, seed: int | None = None,
                 delay_first_token: bool = True):
        if delay_s < 0 or jitter_s < 0:
            raise ValueError("delays must be >= 0")
        self.llm, self.delay_s, self.jitter_s = llm, float(delay_s), float(jitter_s)
        self.delay_first_token = delay_first_token
        self._rng = random.Random(seed)
        self.seed = seed

    def _draw(self) -> float:
        return self.delay_s + (self._rng.uniform(-self.jitter_s, self.jitter_s) if self.jitter_s else 0.0)

    def chat(self, messages):
        content, meta = self.llm.chat(messages)
        d = max(0.0, self._draw())
        time.sleep(d)
        meta = dict(meta)
        meta["injected_delay_s"] = round(d, 3)
        if "latency_s" in meta:
            meta["latency_s"] = round(meta["latency_s"] + d, 3)
        if meta.get("t_done") is not None:
            meta["t_done"] = round(meta["t_done"] + d, 3)
        if self.delay_first_token:   # the whole reply arrives late: the first token too
            if meta.get("t_first_token") is not None:
                meta["t_first_token"] = round(meta["t_first_token"] + d, 3)
            if meta.get("ttft_s") is not None:
                meta["ttft_s"] = round(meta["ttft_s"] + d, 3)
        return content, meta

    def manifest(self) -> dict:
        inner = self.llm.manifest() if hasattr(self.llm, "manifest") else {}
        return {**inner, "injected_delay": {"delay_s": self.delay_s, "jitter_s": self.jitter_s, "seed": self.seed,
                                            "delay_first_token": self.delay_first_token}}

    def __getattr__(self, name):   # served_summary(), model, endpoint ... of the wrapped client
        return getattr(self.llm, name)
