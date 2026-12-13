"""Which Isaac Sim is serving the run (user request 2026-12-13): the running navagent_sim.py process, its install
root and that install's versions. Read only (/proc and files in the install). Stdlib.

The install directory name is not evidence of the version: ~/isaacsim-5.1.0 holds Isaac Sim 6.2.0-rc.14 since the
in-place upgrade of 2026-11-17 (backup: gp25/cache/backups/isaacsim-5.1.0-before-6.2.0-20261117). So the record
always holds the VERSION file and the Kit version from the install that the process actually runs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SIM_SCRIPT = "navagent_sim.py"


def find_sim(proc: Path = Path("/proc")) -> list[dict]:
    """Processes whose command line runs navagent_sim.py through a Kit python (…/kit/python/bin/python3)."""
    out = []
    for d in proc.iterdir():
        if not d.name.isdigit():
            continue
        try:
            argv = (d / "cmdline").read_bytes().split(b"\0")
            exe = os.path.realpath(d / "exe")
        except OSError:
            continue
        args = [a.decode("utf-8", "replace") for a in argv if a]
        if any(a.endswith(SIM_SCRIPT) for a in args) and "/kit/python/" in exe:
            out.append({"pid": int(d.name), "exe": exe})
    return sorted(out, key=lambda p: p["pid"])


def install_info(exe: str) -> dict:
    """Install root (…/kit/python/bin/python3 -> root) and its versions."""
    root = Path(exe).parents[3]
    info: dict = {"install_root": str(root)}
    try:
        info["version"] = (root / "VERSION").read_text().strip()
    except OSError:
        info["version"] = None
    try:
        core = json.loads((root / "kit/kernel/config/kit-core.json").read_text())
        info["kit_version"] = core["app"]["tokens"]["kit_version"]
    except (OSError, ValueError, KeyError, TypeError):
        info["kit_version"] = None
    return info


def isaac_sim(proc: Path = Path("/proc")) -> dict:
    """Record for the manifest and every episode. ``ok`` is False unless exactly one sim process with a readable
    VERSION was found."""
    found = find_sim(proc)
    if len(found) != 1:
        return {"ok": False, "processes": found}
    rec = {"ok": True, "pid": found[0]["pid"], "exe": found[0]["exe"], **install_info(found[0]["exe"])}
    rec["ok"] = rec["version"] is not None
    return rec
