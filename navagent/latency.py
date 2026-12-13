"""Artificial LLM latency for latency-sweep experiments (axis B) and simulated-time latency control. Stdlib only.

``DelayedLLM`` wraps a ChatClient-like object and holds every reply back by an extra delay, so the agent sees a
slower model without changing the model (and without changing GPU contention, unlike swapping models). The
agent's ``thinking`` flag covers the whole call, so the 10 Hz sampler counts the delay as LLM time.

Off unless a runner wraps its client explicitly. The delay is recorded per reply (``injected_delay_s``) and in the
manifest, and the timestamps in ``meta`` are those the agent experiences (``t_done`` after the delay).
"""
from __future__ import annotations

import random
import statistics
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


class TargetLatencyLLM:
    """Latency control in SIMULATED time (user decision 2026-12-13; single-machine runs with a varying sim rate).

    Each call draws a target latency L (fixed, or sampled with a recorded seed from a measured distribution, e.g.
    one model's B-3a completion times). The clock starts when the request is sent. When the real reply arrives
    it is held back until the simulator clock has advanced L since the send, then handed to the agent. If the
    simulator clock already passed L when the reply arrived, the call is an OVERRUN (released at once; the excess is
    recorded). Every reply's ``meta["latency_control"]`` records target, sim and wall latency and the overrun.

    ``sim_now`` returns simulated seconds (RosNav.now). Waiting polls it every ``poll_s`` wall seconds; if the sim
    clock does not reach the target within ``stall_wall_s`` wall seconds, LLMError("sim_clock_stalled") is raised.
    """

    def __init__(self, llm, sim_now, target_s: float | None = None, samples: list[float] | None = None,
                 seed: int | None = None, source: str | None = None, poll_s: float = 0.01, stall_wall_s: float = 120.0,
                 wall_now=time.time, sleep=time.sleep):
        if (target_s is None) == (not samples):
            raise ValueError("give exactly one of target_s or samples")
        if (target_s is not None and target_s < 0) or (samples and min(samples) < 0):
            raise ValueError("target latencies must be >= 0")
        self.llm, self.sim_now = llm, sim_now
        self.target_s = None if target_s is None else float(target_s)
        self.samples = [float(s) for s in samples] if samples else None
        self.seed, self.source = seed, source
        self.poll_s, self.stall_wall_s = poll_s, stall_wall_s
        self._wall, self._sleep = wall_now, sleep
        self._rng = random.Random(seed)
        self.records: list[dict] = []

    def _draw(self) -> float:
        return self.target_s if self.samples is None else self._rng.choice(self.samples)

    def chat(self, messages):
        from .llm import LLMError
        target = self._draw()
        s0, w0 = self.sim_now(), self._wall()
        content, meta = self.llm.chat(messages)
        s_reply, w_reply = self.sim_now(), self._wall()
        llm_sim = s_reply - s0
        overrun = llm_sim > target
        if not overrun:
            while self.sim_now() - s0 < target:
                if self._wall() - w_reply > self.stall_wall_s:
                    raise LLMError("sim_clock_stalled")
                self._sleep(self.poll_s)
        s1, w1 = self.sim_now(), self._wall()
        hold_wall = w1 - w_reply
        rec = {"mode": "target_sim", "target_s": round(target, 3), "sim_s": round(s1 - s0, 3), "wall_s": round(w1 - w0, 3),
               "llm_sim_s": round(llm_sim, 3), "llm_wall_s": round(w_reply - w0, 3), "hold_wall_s": round(hold_wall, 3),
               "overrun": overrun, "overrun_s": round(llm_sim - target, 3) if overrun else 0.0}
        self.records.append(rec)
        meta = dict(meta)
        meta["latency_control"] = rec
        for k in ("latency_s", "t_done", "t_first_token", "ttft_s"):   # what the agent experiences
            if meta.get(k) is not None:
                meta[k] = round(meta[k] + hold_wall, 3)
        return content, meta

    def manifest(self) -> dict:
        inner = self.llm.manifest() if hasattr(self.llm, "manifest") else {}
        return {**inner, "latency_control": {"mode": "target_sim", "target_s": self.target_s, "source": self.source,
                                             "samples_n": None if self.samples is None else len(self.samples),
                                             "seed": self.seed, "poll_s": self.poll_s}}

    def __getattr__(self, name):
        return getattr(self.llm, name)


def latency_control_summary(records: list[dict]) -> dict | None:
    """Per-episode / per-run summary of TargetLatencyLLM records (overrun count and excess, sim vs wall latency)."""
    if not records:
        return None
    ov = [r["overrun_s"] for r in records if r["overrun"]]

    def med(xs):
        return round(statistics.median(xs), 3)
    return {"calls": len(records), "overruns": len(ov), "overrun_s_total": round(sum(ov), 3),
            "overrun_s_max": round(max(ov), 3) if ov else 0.0,
            "target_s_median": med([r["target_s"] for r in records]),
            "sim_s_median": med([r["sim_s"] for r in records]), "wall_s_median": med([r["wall_s"] for r in records]),
            "llm_wall_s_median": med([r["llm_wall_s"] for r in records])}
