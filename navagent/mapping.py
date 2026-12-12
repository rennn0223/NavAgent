"""Camera semantic mapping (SPEC M2): robot-relative detections + estimated pose -> object memory.

Stdlib only (NTB-8). Each observation line from the perception worker carries detections with a 3D
point in base_link; the caller supplies the robot's *estimated* map pose at the frame's time (AMCL via
TF, never simulator truth: NTB-6). Detections of the same class within a gate of an existing track are
fused into it (score-weighted mean); a track becomes a memory object after ``min_hits`` sightings in
different frames, which suppresses one-frame false positives.

The lifted point is on the object's near surface (25th-percentile depth). Environment v1.1 (user decision
2026-12-12): a memory object's box is a rectangle whose near edge passes through that point. Its long side is
the median measured width, perpendicular to the main viewing direction; its short side, away from the
camera, is the median measured depth spread, or DEFAULT_DEPTH when none was measured. Sides are clamped to
[MIN_SIDE, MAX_SIDE]; with no width at all the box falls back to DEFAULT_SIDE. Memory boxes are axis-aligned,
so the viewing direction is snapped to the nearest map axis (the office furniture is axis-aligned).
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

from .labels import CLASSES, STRUCTURE
from .memory import MemoryObject

GATE_M = 1.0        # m: base association gate
MIN_HITS = 2        # sightings (distinct frames) before a track is trusted
HALF_BOX = 0.2      # m: v1.0 box (0.4 m square around the fused point); kept for reference
MIN_SIDE, MAX_SIDE = 0.4, 3.0   # m: clamp of each side (v1.1)
DEFAULT_SIDE = 0.4  # m: width when none was measured
DEFAULT_DEPTH = 0.6  # m: side along the view when no depth spread was measured
LABELS = sorted({label for _, label in CLASSES} - STRUCTURE)


@dataclass
class Track:
    id: str
    label: str
    sx: float = 0.0
    sy: float = 0.0
    w: float = 0.0
    frames: set = field(default_factory=set)
    score_max: float = 0.0
    widths: list = field(default_factory=list)
    extents: list = field(default_factory=list)   # measured depth spreads (None-free)
    vc: float = 0.0   # score-weighted sum of unit view vectors (robot -> object)
    vs: float = 0.0

    @property
    def xy(self) -> tuple[float, float]:
        return self.sx / self.w, self.sy / self.w

    @property
    def width(self) -> float:
        ws = sorted(self.widths)
        return ws[len(ws) // 2] if ws else 0.0

    def box(self) -> tuple[tuple[float, float, float, float], dict]:
        """Axis-aligned rectangle (v1.1) and where each side came from."""
        x, y = self.xy
        ws = sorted(w for w in self.widths if w > 0)
        es = sorted(self.extents)
        long_ = min(max(ws[len(ws) // 2], MIN_SIDE), MAX_SIDE) if ws else DEFAULT_SIDE
        short = min(max(es[len(es) // 2], MIN_SIDE), MAX_SIDE) if es else DEFAULT_DEPTH
        info = {"size_source": "measured" if ws else "default",
                "width_source": "measured" if ws else "default", "depth_source": "measured" if es else "default",
                "view_deg": round(math.degrees(math.atan2(self.vs, self.vc)), 1)}
        if abs(self.vc) >= abs(self.vs):   # seen mostly along x: long side along y, box extends away in x
            x0, x1 = (x, x + short) if self.vc >= 0 else (x - short, x)
            y0, y1 = y - long_ / 2, y + long_ / 2
        else:
            y0, y1 = (y, y + short) if self.vs >= 0 else (y - short, y)
            x0, x1 = x - long_ / 2, x + long_ / 2
        return (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)), info


class ObjectMap:
    """Thread-safe; also serves the agent as its memory (labels/get/find, like SemanticMemory)."""

    source = "camera"

    def __init__(self, gate_m: float = GATE_M, min_hits: int = MIN_HITS, labels=LABELS):
        self.gate_m, self.min_hits, self._labels = gate_m, min_hits, list(labels)
        self.tracks: list[Track] = []
        self._n: dict[str, int] = {}
        self._lock = threading.Lock()
        self.frames_used = 0

    def manifest(self) -> dict:
        return {"gate_m": self.gate_m, "min_hits": self.min_hits, "labels": self._labels,
                "box": {"version": "1.1", "min_side_m": MIN_SIDE, "max_side_m": MAX_SIDE,
                        "default_side_m": DEFAULT_SIDE, "default_depth_m": DEFAULT_DEPTH}}

    # ---- fusion -------------------------------------------------------------------------------------------
    def add(self, obs: dict, pose: tuple[float, float, float]) -> int:
        """Fuse one observation taken at robot map pose ``pose`` (x, y, yaw). Returns detections used."""
        rx, ry, yaw = pose
        c, s = math.cos(yaw), math.sin(yaw)
        frame = obs["sim_time"]
        used = 0
        with self._lock:
            for d in obs.get("dets", []):
                label = d["label"]
                if label not in self._labels or "p_base" not in d:
                    continue
                bx, by = d["p_base"][0], d["p_base"][1]
                mx, my = rx + c * bx - s * by, ry + s * bx + c * by
                score, width = float(d["score"]), float(d.get("width_m", 0.0))
                best, best_d = None, None
                for t in self.tracks:
                    if t.label != label:
                        continue
                    tx, ty = t.xy
                    dist = math.hypot(mx - tx, my - ty)
                    gate = max(self.gate_m, 0.5 * min(max(width, t.width), 4.0))
                    if dist <= gate and (best_d is None or dist < best_d):
                        best, best_d = t, dist
                if best is None:
                    n = self._n.get(label, 0) + 1
                    self._n[label] = n
                    best = Track(f"{label.replace(' ', '_')}_{n}", label)
                    self.tracks.append(best)
                best.sx += score * mx
                best.sy += score * my
                best.w += score
                best.frames.add(frame)
                best.score_max = max(best.score_max, score)
                best.widths.append(width)
                if d.get("depth_extent_m") is not None:
                    best.extents.append(float(d["depth_extent_m"]))
                vx, vy = mx - rx, my - ry
                n_ = math.hypot(vx, vy)
                if n_ > 1e-6:
                    best.vc += score * vx / n_
                    best.vs += score * vy / n_
                used += 1
            self.frames_used += 1
        return used

    # ---- memory interface ---------------------------------------------------------------------------------
    def objects(self) -> list[MemoryObject]:
        with self._lock:
            out = []
            for t in self.tracks:
                if len(t.frames) >= self.min_hits:
                    out.append(MemoryObject(t.id, t.label, t.box()[0], "camera", len(t.frames)))
            return out

    def labels(self) -> list[str]:
        return list(self._labels)  # everything the detector can name, seen or not

    def get(self, obj_id: str) -> MemoryObject | None:
        return next((o for o in self.objects() if o.id == obj_id), None)

    def find(self, label: str, near: tuple[float, float], limit: int = 5) -> list[MemoryObject]:
        want = label.strip().lower()
        hits = [o for o in self.objects() if o.label.lower() == want]
        hits.sort(key=lambda o: (o.dist(*near), o.id))
        return hits[:limit]

    def snapshot(self) -> dict:
        with self._lock:
            tracks = [{"id": t.id, "label": t.label, "xy": [round(v, 3) for v in t.xy], "hits": len(t.frames),
                       "score_max": round(t.score_max, 3), "width_m": round(t.width, 2)} for t in self.tracks]
            info = {t.id: t.box()[1] for t in self.tracks}
        return {"source": "camera", "frames_used": self.frames_used, "params": self.manifest(), "tracks": tracks,
                "objects": [{"id": o.id, "label": o.label, "box": list(o.box), "sightings": o.sightings, **info[o.id]}
                            for o in self.objects()]}


def score_memory(objects: list[MemoryObject], truth: list[MemoryObject], radius: float = 1.0) -> dict:
    """Per-class precision of memory objects against ground-truth boxes (NTB-6: evaluation only):
    an object is correct if a truth box of the same class lies within ``radius``."""
    per = {}
    for o in objects:
        cx, cy = o.center
        ok = any(t.label == o.label and t.dist(cx, cy) <= radius for t in truth)
        p = per.setdefault(o.label, {"objects": 0, "correct": 0})
        p["objects"] += 1
        p["correct"] += int(ok)
    n = sum(p["objects"] for p in per.values())
    c = sum(p["correct"] for p in per.values())
    return {"objects": n, "correct": c, "precision": round(c / n, 3) if n else None, "per_class": per}


class LiveMemory:
    """M3 memory: a prior map (e.g. a tour's camera memory) plus objects mapped during the task.
    A live object within ``DEDUP_M`` of a prior object of the same class is the same object. Objects that
    failed verification are removed for the rest of the episode."""

    DEDUP_M = 1.0

    def __init__(self, prior, live: ObjectMap | None, vocab=LABELS):
        self.prior, self.live, self.vocab = prior, live, sorted(vocab)
        self.rejected: set[str] = set()
        self.verified: set[str] = set()
        self.source = f"{prior.source}+live" if live is not None else prior.source

    def objects(self) -> list[MemoryObject]:
        base = [o for o in self.prior.objects.values() if o.id not in self.rejected]
        out = list(base)
        if self.live is not None:
            for o in self.live.objects():
                if "live_" + o.id in self.rejected:
                    continue
                cx, cy = o.center
                if any(b.label == o.label and b.dist(cx, cy) <= self.DEDUP_M for b in base):
                    continue
                out.append(MemoryObject("live_" + o.id, o.label, o.box, o.source, o.sightings))
        return out

    def labels(self) -> list[str]:
        return list(self.vocab)

    def get(self, obj_id: str) -> MemoryObject | None:
        return next((o for o in self.objects() if o.id == obj_id), None)

    def find(self, label: str, near: tuple[float, float], limit: int = 5) -> list[MemoryObject]:
        want = label.strip().lower()
        hits = [o for o in self.objects() if o.label.lower() == want]
        hits.sort(key=lambda o: (o.dist(*near), o.id))
        return hits[:limit]

    def reject(self, obj_id: str) -> None:
        self.rejected.add(obj_id)
        self.verified.discard(obj_id)

    def label_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for o in self.objects():
            out[o.label] = out.get(o.label, 0) + 1
        return out
