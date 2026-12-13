"""Clean exit on SIGTERM (user request 2026-12-13, infrastructure only). Stdlib.

rclpy installs its own SIGTERM handler, which shuts the ROS context down but does not end the process: on
2026-12-13 a runner kept driving an episode after the sweep watcher's SIGTERM, and its resource monitor outlived it.
install() must therefore be called after rclpy.init (RosNav()). It turns SIGTERM into a Terminated exception in the
main thread, so the runner's finally block runs: cancel the Nav2 goal, stop the resource monitor, exit 143.
No summary.json is written for a terminated run, so resume (resume.py) treats it as unfinished."""
from __future__ import annotations

import signal

EXIT_TERMINATED = 143


class Terminated(BaseException):
    """Raised by the SIGTERM handler. BaseException, so `except Exception` in tool code does not swallow it."""


def _handler(signum, frame):
    raise Terminated()


def install() -> None:
    signal.signal(signal.SIGTERM, _handler)
