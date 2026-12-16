"""Oracle memory floor versions (experiments/memory_v2/README.md). Runner/scoring side, not agent side (NTB-6). Stdlib.

v1: every object in objects.json (all runs up to and including the stage-4 L1 sweep).
v2: superseded (thin-object defect); kept for the record, never used in a run.
v2.1: navagent/floors_v21.py, frozen 2026-12-13 (user decision).
The rule files must still match their recorded SHA-256, else the run is refused."""
from __future__ import annotations

import hashlib
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent import floors_v21  # noqa: E402
RULE_DIR = ROOT / "experiments" / "memory_v2"
USABLE = {"v2.1": (floors_v21.on_robot_floor, "FLOOR_RULE_v2.1.sha256")}
# Tasks not used from a version on (user decision 2026-12-13: water-cooler-far's v1 target is on the lower floor).
DROPPED_TASKS = {"v2.1": {"water-cooler-far": "target in v1 was on the lower floor; not used from v2.1 on (user 2026-12-13)"}}
SUPERSEDED = {"v2": "thin objects on the robot's floor are dropped; superseded by v2.1 (user decision 2026-12-13)"}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def floor_filter(version: str, root: Path = ROOT):
    """(keep(entry) -> bool or None for v1, manifest record). Raises ValueError on v2, unknown or changed rules."""
    if version == "v1":
        return None, None
    if version in SUPERSEDED:
        raise ValueError(f"memory version {version} is not usable: {SUPERSEDED[version]}")
    if version not in USABLE:
        raise ValueError(f"unknown memory version {version!r}")
    fn, sha_file = USABLE[version]
    d = root / "experiments" / "memory_v2"
    want = dict(reversed(line.split()) for line in (d / sha_file).read_text().splitlines() if line.strip())
    got = {name: _sha(root / name if "/" in name else d / name) for name in want}
    if got != want:
        raise ValueError(f"floor rule {version} changed since it was frozen: {got} != {want}")
    return (lambda o: fn(o["z"])), {"version": version, "files": got}


def memory_and_score_filters(memory_version: str, score_memory: str | None = None, root: Path = ROOT) -> dict:
    """v2.4 ablation prerequisite (user decision 2026-12-16 round 14, item 4a): the agent's oracle memory and the
    scoring truth may use different floor versions. score_memory None (default) = the same as memory_version, i.e.
    exactly the behaviour before the split. Answer ids and dropped tasks belong to the scoring side.
    Returns {"memory": (keep, rule), "score": (keep, rule), "score_version": str, "split": bool}."""
    score_version = score_memory or memory_version
    mem = floor_filter(memory_version, root)
    score = mem if score_version == memory_version else floor_filter(score_version, root)
    return {"memory": mem, "score": score, "score_version": score_version, "split": score_version != memory_version}

