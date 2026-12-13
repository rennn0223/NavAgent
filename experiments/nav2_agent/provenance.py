"""Code provenance for run manifests (2026-12-13): git_head alone misses uncommitted edits in the working tree
(the v1.3 baselines ran with the map check not yet committed). No ROS; stdlib."""
from __future__ import annotations

import hashlib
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
