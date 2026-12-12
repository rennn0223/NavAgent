"""Every time metric twice: wall time and simulation time (2026-12-13 decision 2). Stdlib only.

The episode samples (run_m1.Sampler, 10 Hz wall) carry ``tw`` (wall epoch) and ``sim_t`` (simulator clock).
Fractions and durations are computed by weighting each sample interval with its wall length and with its
simulated length. Wall-stamped events (LLM latency, goal accept) are mapped to sim time by interpolating
``sim_t`` over ``tw``. Each episode also gets its mean sim rate (sim s per wall s).

FLAG rules ("兩者差很多時要標出來"):
  fraction  |sim - wall| > FRAC_TOL
  duration  local rate over the interval differs from the episode mean rate by more than RATE_TOL (relative);
            only for spans >= MIN_FLAG_S wall seconds
"""
from __future__ import annotations

import bisect

STOP_V, STOP_W = 0.05, 0.05
FRAC_TOL = 0.05
RATE_TOL = 0.20
MIN_FLAG_S = 1.0   # shorter spans: the sim clock in gt_pose.json is too coarse to judge their rate


def _intervals(samples: list[dict]):
    """(sample, wall_dt, sim_dt) for each interval [i, i+1) with both clocks present; the state of sample i holds."""
    out = []
    for a, b in zip(samples, samples[1:]):
        if None in (a.get("tw"), b.get("tw"), a.get("sim_t"), b.get("sim_t")):
            continue
        out.append((a, max(0.0, b["tw"] - a["tw"]), max(0.0, b["sim_t"] - a["sim_t"])))
    return out


def mean_rate(samples: list[dict]) -> float | None:
    iv = _intervals(samples)
    w = sum(x[1] for x in iv)
    return round(sum(x[2] for x in iv) / w, 3) if w > 0 else None


def _frac(iv, pred, within=None) -> dict:
    sel = [x for x in iv if within is None or within(x[0])]
    out = {}
    for k, j in (("wall", 1), ("sim", 2)):
        tot = sum(x[j] for x in sel)
        out[k] = round(sum(x[j] for x in sel if pred(x[0])) / tot, 3) if tot > 0 else None
    out["flag"] = None not in (out["wall"], out["sim"]) and abs(out["wall"] - out["sim"]) > FRAC_TOL
    return out


def _dur(iv, pred, rate) -> dict:
    w = sum(x[1] for x in iv if pred(x[0]))
    s = sum(x[2] for x in iv if pred(x[0]))
    return {"wall": round(w, 2), "sim": round(s, 2), "flag": bool(rate and w >= MIN_FLAG_S and abs(s / w - rate) / rate > RATE_TOL)}


def still(s: dict) -> bool:
    return s["v"] < STOP_V and s["w"] < STOP_W


def dual_metrics(samples: list[dict]) -> dict:
    """Wall and sim versions of the episode time metrics, plus the mean sim rate."""
    iv = _intervals(samples)
    rate = mean_rate(samples)
    active_idx = [i for i, s in enumerate(samples) if s.get("nav") == "active"]
    lo, hi = (samples[active_idx[0]]["tw"], samples[active_idx[-1]]["tw"]) if active_idx else (None, None)
    in_window = (lambda s: lo <= s["tw"] <= hi) if active_idx else (lambda s: False)
    return {
        "sim_rate_mean": rate,
        "episode_s": _dur(iv, lambda s: True, rate),
        "thinking_s": _dur(iv, lambda s: bool(s.get("thinking")), rate),
        "nav_active_s": _dur(iv, lambda s: s.get("nav") == "active", rate),
        "stopped_while_active_frac": _frac(iv, still, lambda s: s.get("nav") == "active"),
        "stopped_in_drive_window_frac": _frac(iv, still, in_window),
        "thinking_while_moving_s": _dur(iv, lambda s: bool(s.get("thinking")) and not still(s), rate),
    }


class Clock:
    """Wall epoch -> sim time by linear interpolation over the episode samples."""

    def __init__(self, samples: list[dict]):
        pts = sorted((s["tw"], s["sim_t"]) for s in samples if s.get("tw") is not None and s.get("sim_t") is not None)
        self.tw = [p[0] for p in pts]
        self.st = [p[1] for p in pts]
        self.rate = mean_rate(samples)

    def sim(self, tw: float) -> float | None:
        if len(self.tw) < 2 or tw is None:
            return None
        i = bisect.bisect_left(self.tw, tw)
        i = min(max(i, 1), len(self.tw) - 1)
        a, b = i - 1, i
        if self.tw[b] == self.tw[a]:
            return self.st[a]
        f = (tw - self.tw[a]) / (self.tw[b] - self.tw[a])
        return self.st[a] + f * (self.st[b] - self.st[a])   # extrapolates linearly outside the sampled span

    def span(self, t0: float, t1: float) -> dict | None:
        """Both lengths of a wall interval; flag when its local rate is far from the episode mean."""
        s0, s1 = self.sim(t0), self.sim(t1)
        if None in (s0, s1):
            return None
        w, s = t1 - t0, s1 - s0
        flag = bool(self.rate and w >= MIN_FLAG_S and abs(s / w - self.rate) / self.rate > RATE_TOL)
        return {"wall": round(w, 3), "sim": round(s, 3), "flag": flag}
