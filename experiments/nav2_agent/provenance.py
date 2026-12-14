"""Code provenance for run manifests (2026-12-13): git_head alone misses uncommitted edits in the working tree
(the v1.3 baselines ran with the map check not yet committed). No ROS; stdlib."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path


def git_state(root: Path, run=subprocess.run) -> dict:
    """{"dirty": bool | None, "modified": [paths of tracked files with uncommitted changes], "diff_sha256": ...}.
    Untracked files (run logs, scratch) are ignored. None values when git is unavailable."""
    try:
        st = run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                 capture_output=True, text=True, timeout=10)
        if st.returncode != 0:
            return {"dirty": None, "modified": None, "diff_sha256": None}
        files = sorted(line[3:] for line in st.stdout.splitlines() if line.strip())
        diff = run(["git", "-C", str(root), "diff", "HEAD"], capture_output=True, text=True, timeout=10).stdout if files else ""
        return {"dirty": bool(files), "modified": files,
                "diff_sha256": hashlib.sha256(diff.encode()).hexdigest() if files else None}
    except (OSError, subprocess.TimeoutExpired):
        return {"dirty": None, "modified": None, "diff_sha256": None}


def untracked(root: Path, run=subprocess.run) -> list[str] | None:
    """Untracked, not ignored files (user request 2026-12-14: recorded in the manifest; they do not block a run)."""
    try:
        st = run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
                 capture_output=True, text=True, timeout=10)
        if st.returncode != 0:
            return None
        return sorted(line[3:] for line in st.stdout.splitlines() if line.startswith("?? "))
    except (OSError, subprocess.TimeoutExpired):
        return None


def vllm_image(container: str, run=subprocess.run) -> dict:
    """The model server's container image (user request 2026-12-14), read only via `docker inspect`:
    image id, its repo digests, container start time and restart count. Error fields when docker is unavailable."""
    fmt = "{{.Image}}\t{{.State.StartedAt}}\t{{.RestartCount}}"
    try:
        c = run(["docker", "inspect", "--format", fmt, container], capture_output=True, text=True, timeout=10)
        if c.returncode != 0:
            return {"container": container, "error": "inspect_failed"}
        image_id, started, restarts = c.stdout.strip().split("\t")
        i = run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image_id],
                capture_output=True, text=True, timeout=10)
        digests = json.loads(i.stdout) if i.returncode == 0 else None
        return {"container": container, "image_id": image_id, "repo_digests": digests,
                "started_at": started, "restart_count": int(restarts)}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"container": container, "error": "unavailable"}


SCAN_SECTOR_MIN_DEG = 359.0   # environment v1.4 (round 5, R1): /carter1/scan must cover 360 deg


def scan_sector_deg(scan) -> float | None:
    """Angular coverage of a RosNav.scan tuple (t, ranges, angle_min, angle_increment, range_min, range_max)."""
    if not scan or not scan[1]:
        return None
    return (len(scan[1]) - 1) * scan[3] * 180.0 / 3.141592653589793
