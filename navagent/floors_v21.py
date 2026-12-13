"""Floor rule v2.1 for oracle memory (experiments/memory_v2/FLOOR_RULE_v2.1.md; user decision 2026-12-13). Stdlib.

Keep an object if its z range intersects the open band (BAND_LO, BAND_HI). Replaces v2 (navagent/floors.py), which
dropped objects thinner than 2 cm on the robot's floor. Fixed after the user confirmed the boundary objects;
SHA-256 in experiments/memory_v2/FLOOR_RULE_v2.1.sha256."""
BAND_LO, BAND_HI = 0.02, 2.98
MEMORY_VERSION = "v2.1"


def on_robot_floor(z) -> bool:
    """z = [bottom, top] in metres (world frame, as in the simulator dump)."""
    return z[1] > BAND_LO and z[0] < BAND_HI
