"""ROS backend for the chat front end (navagent-chat --backend ros): the same Nav2 adapter, goal validator and oracle
memory as run_m1.py. It lives here, on the runner side, because it reads the simulator's object dump: the memory is
the labelled oracle condition of the SIS1g group (NTB-6), and core modules never read truth (tests/test_navagent.py).

Needs a repository checkout (it imports experiments/nav2_agent/run_m1.py for the environment checks), ROS 2 Jazzy
sourced, the simulator running with --io-dir and Nav2 from navagent/config/carter1_nav.launch.xml. Settings are those
of the SIS1g group: oracle memory v2.1, approach order path-binned with 2 retries, unstick on. Nothing here starts or
stops a process. Not verified against a running simulator on this branch (see REPRODUCE.md).
"""
from __future__ import annotations

import sys
from pathlib import Path

APPROACH_SORT = "path-binned"
APPROACH_RETRY = 2
MEMORY_VERSION = "v2.1"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def build(io_dir: Path):
    """(memory, validator, nav, approach_retry, close). Exits with a message if a precondition is missing."""
    root = repo_root()
    objects = Path(io_dir) / "objects.json"
    if not objects.exists():
        raise SystemExit(f"{objects} not found: start the simulator with --io-dir {io_dir} (REPRODUCE.md section 3)")
    sys.path.insert(0, str(root / "experiments" / "nav2_agent"))
    sys.path.insert(0, str(root))
    try:
        import rclpy  # noqa: F401
    except ImportError:
        raise SystemExit("rclpy not found: source /opt/ros/jazzy/setup.bash and use the system python") from None
    import run_m1
    from memory_versions import floor_filter
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from navagent.ros_backend import RosNav

    keep, _ = floor_filter(MEMORY_VERSION)
    memory = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    nav = RosNav("carter1")
    nav.unstick = True
    nav.wait_ready(60)
    validator, _env = run_m1.make_validator(nav, sort=APPROACH_SORT)
    return memory, validator, nav, APPROACH_RETRY, nav.close
