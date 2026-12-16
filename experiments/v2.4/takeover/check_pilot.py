"""Per-run check for the 4B simulation pilot (round 15, user approval 2026-12-16; run_pilot4b.sh). Stdlib.

Same checks as experiments/v2.3/check_run.py (v2.3 agent settings, environment v1.8 fingerprint, contacts, P2 +
retry 2, unstick, converge-sim reset, memory v2.1) with three pilot differences:
  - no latency control: the manifest must not hold latency_control (each reply arrives when the 4B model answers);
  - the served model must be Qwen/Qwen3.5-4B at the 4B endpoint (no served-model mismatch);
  - CONTRACT_ERROR endings are outcomes of the pilot (4B invalid replies), not check failures. LLM_ERROR still fails.

    python3 experiments/v2.4/takeover/check_pilot.py RUN_DIR GROUP PART
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments" / "v2.3")]
import check_run  # noqa: E402

MODEL = "Qwen/Qwen3.5-4B"
ENDPOINT_PORT = ":8002"


def problems(run: Path, group: str, part: str, env=None) -> list[str]:
    import os
    env = os.environ if env is None else env
    m = json.loads((run / "manifest.json").read_text())
    llm = m["agent"]["llm"]
    L = (llm.get("latency_control") or {}).get("target_s")
    out = [p for p in check_run.problems(run, group, L if L is not None else -1.0, part, env)
           if p != "target latency" and not p.endswith(": CONTRACT_ERROR")]
    if llm.get("latency_control") is not None or llm.get("injected_delay") is not None:
        out.append("latency control on (the pilot uses 4B's own latency)")
    if llm.get("model") != MODEL:
        out.append(f"model {llm.get('model')} != {MODEL}")
    if ENDPOINT_PORT not in str(llm.get("endpoint", "")):
        out.append(f"endpoint {llm.get('endpoint')} is not the 4B service")
    return out


if __name__ == "__main__":
    p = problems(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
