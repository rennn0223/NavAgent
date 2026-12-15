"""Resume an interrupted run (user request 2026-12-13): skip finished episodes, rerun the rest. Stdlib."""
from __future__ import annotations

import json
from pathlib import Path

# Fields that must match when a run is resumed (user request 2026-12-13: resume after an interruption).
RESUME_KEYS = ("tasks_sha256", "trials", "success_radius_m", "agent", "memory", "nav2_params_sha256", "scene",
               "stop_thresholds", "environment", "speculation_rules", "reset_mode", "unstick", "contacts",
               "approach")   # approach: --approach-sort/--approach-retry (round 9, absent by default)


def completed_summary(log_path: Path) -> dict | None:
    """The episode's summary if its log ends with one (the episode finished), else None."""
    if not log_path.exists():
        return None
    lines = log_path.read_text().splitlines()
    if not lines:
        return None
    try:
        last = json.loads(lines[-1])
    except ValueError:
        return None
    if last.get("event") != "summary":
        return None
    return {k: v for k, v in last.items() if k not in ("at", "event")}


def resume_mismatch(old: dict, new: dict) -> list[str]:
    """Condition fields that differ between the original manifest and the resumed one."""
    new = json.loads(json.dumps(new, ensure_ascii=False))   # as it would be stored: tuples become lists
    return [k for k in RESUME_KEYS if old.get(k) != new.get(k)]
