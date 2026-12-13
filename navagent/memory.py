"""Semantic memory: what the robot knows is where (SPEC Part IV).

An entry is an object with a class label and an XY box in the map frame. In M1 the memory is the
*oracle* condition, loaded from the simulator's object dump (NTB-6: labelled as oracle in every
manifest); from M2 it is filled by the detector and depth.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MemoryObject:
    id: str
    label: str
    box: tuple[float, float, float, float]  # xmin, ymin, xmax, ymax (map frame, m)
    source: str = "oracle"
    sightings: int = 0  # camera memory: frames the object was detected in (0 = not applicable, e.g. oracle)

    @property
    def center(self) -> tuple[float, float]:
        return (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2

    def dist(self, x: float, y: float) -> float:
        """Distance from (x, y) to the box (0 inside)."""
        dx = max(self.box[0] - x, 0.0, x - self.box[2])
        dy = max(self.box[1] - y, 0.0, y - self.box[3])
        return math.hypot(dx, dy)


class SemanticMemory:
    def __init__(self, objects: list[MemoryObject], source: str, vocab=None):
        self.source = source
        self.objects = {o.id: o for o in objects}
        self.vocab = sorted(vocab) if vocab is not None else None
        self.updated_at = time.time()   # B-2 staleness: a static memory never changes after loading

    @classmethod
    def from_sim_dump(cls, path: Path, exclude_labels=frozenset(), vocab=None, include=None) -> "SemanticMemory":
        """Simulator object dump (oracle) or a saved camera-memory snapshot (its ``source`` is kept).
        ``include``: optional predicate on the dump entry (oracle memory v2 floor rule, navagent/floors.py)."""
        dump = json.loads(Path(path).read_text())
        source = dump.get("source", "oracle")
        objs = [MemoryObject(o["id"], o["label"], tuple(o["box"]), source, int(o.get("sightings", 0)))
                for o in dump["objects"] if o["label"] not in exclude_labels and (include is None or include(o))]
        return cls(objs, source, vocab)

    def labels(self) -> list[str]:
        """Classes the agent may ask for: the detector vocabulary if given, else the classes present."""
        return self.vocab if self.vocab is not None else sorted({o.label for o in self.objects.values()})

    def get(self, obj_id: str) -> MemoryObject | None:
        return self.objects.get(obj_id)

    def find(self, label: str, near: tuple[float, float], limit: int = 5) -> list[MemoryObject]:
        """Objects whose label equals ``label`` (case-insensitive), nearest to ``near`` first."""
        want = label.strip().lower()
        hits = [o for o in self.objects.values() if o.label.lower() == want]
        hits.sort(key=lambda o: (o.dist(*near), o.id))
        return hits[:limit]


TRUTH_SOURCES = ("truth", "oracle")


def check_memory_condition(memory, condition: str) -> None:
    """NTB-6 run-time check: only the oracle condition may hold objects taken from simulator truth."""
    if condition == "oracle":
        return
    objs = memory.objects.values() if isinstance(memory.objects, dict) else memory.objects()
    bad = [o.id for o in objs if o.source in TRUTH_SOURCES]
    if bad or getattr(memory, "source", "") in TRUTH_SOURCES:
        raise ValueError(f"condition {condition!r} holds simulator-truth objects: {bad[:5]}")

