"""Floor rule for oracle memory v2 (experiments/memory_v2/FLOOR_RULE.md; user decision 2026-12-13). Stdlib.

An object is on the robot's floor if its z range overlaps the floor band [FLOOR_Z, CEILING_Z] by more than
MIN_OVERLAP_M. Fixed before it was applied; SHA-256 in experiments/memory_v2/FLOOR_RULE.sha256."""
FLOOR_Z, CEILING_Z = 0.0, 3.0
MIN_OVERLAP_M = 0.02
MEMORY_VERSION = "v2"


def on_robot_floor(z) -> bool:
    """z = [bottom, top] in metres (world frame, as in the simulator dump)."""
    return min(z[1], CEILING_Z) - max(z[0], FLOOR_Z) > MIN_OVERLAP_M
