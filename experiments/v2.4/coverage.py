"""v2.4 ablation proposal, section "題目覆蓋" (user decision 2026-12-16 round 14, item 4b): which middle-layer modules
each task actually exercised in logged episodes (v2.3 formal round, E1, E2, E3). 事後分析; truth is not used.

Per task, from the agent logs:
  floor   find calls whose shown ids would differ with memory v1 (all floors) instead of v2.1 (same ref pose, same
          args; recomputed with Agent._find on the simulator object dump);
  near    find calls with a `near` argument (m1n only);
  retry   approach_retry events (Nav2 NO_VALID_PATH -> new approach pose);
  unstick goals where the back-up unstick triggered;
  poll    arrivals (Nav2 success, proximity, speculative) logged while an LLM call was in flight (C3 arrival poll;
          without it they are seen only after the call returns);
  ref     find calls whose shown ids differ between the instruction pose and the current pose (find_shadow);
          they only matter in groups with find_ref instruction (S1, S1g).
P2 (approach sort) is not visible in the logs; see RESULTS_R10.md (offline replay: P2 changes the pose only for
reception).

    python3 experiments/v2.4/coverage.py --io-dir IO --out OUT.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import types
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments" / "nav2_agent")]
from navagent.agent import Agent  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402

SETS = {"v2.3": "experiments/nav2_agent/runs/v23/*/*/*/", "E1": "experiments/nav2_agent/runs/v15_E1/*/*/",
        "E2": "experiments/nav2_agent/runs/v15_E2/*/*/", "E3": "experiments/nav2_agent/runs/v17_E3/*/*/"}


def shown(mem, toolset, args, ref):
    _, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset=toolset, verified=set()), args, ref)
    return ids


def in_llm_call(t: float, calls: list[tuple[float, float]]) -> bool:
    return any(a < t < b for a, b in calls)


def episode(ev: list[dict], toolset: str, mems: dict) -> dict:
    c = defaultdict(int)
    calls = [(e["t_send"], e["t_done"]) for e in ev if e["event"] == "decision" and e.get("t_send") and e.get("t_done")]
    shadows = [e for e in ev if e["event"] == "find_shadow"]
    finds = [e for e in ev if e["event"] == "turn" and e["call"]["tool"] == "find"]
    for i, t in enumerate(finds):
        args = t["call"]["args"]
        if args.get("near"):
            c["near"] += 1
        sh = shadows[i] if i < len(shadows) else None
        if sh is None:
            continue
        use_instr = sh["find_ref"] == "instruction" and sh.get("instruction_pose")
        p = sh["instruction_pose"] if use_instr else sh["current_pose"]
        ref = (p["x"], p["y"])
        if shown(mems["v1"], toolset, args, ref) != shown(mems["v2.1"], toolset, args, ref):
            c["floor"] += 1
        if sh.get("instruction") and sh.get("current") and sh["instruction"].get("ids") != sh["current"].get("ids"):
            c["ref"] += 1
    c["retry"] = sum(e["event"] == "approach_retry" for e in ev)
    c["unstick"] = sum(g.get("triggered") is True for e in ev if e["event"] == "unstick" for g in e["goals"])
    c["poll"] = sum(e["event"] in ("arrival", "spec_arrival") and in_llm_call(e["at"], calls) for e in ev)
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from memory_versions import floor_filter
    keep, _ = floor_filter("v2.1")
    dump = a.io_dir / "objects.json"
    mems = {"v1": SemanticMemory.from_sim_dump(dump, exclude_labels=STRUCTURE),
            "v2.1": SemanticMemory.from_sim_dump(dump, exclude_labels=STRUCTURE, include=keep)}
    out = {}
    for name, pat in SETS.items():
        per = defaultdict(lambda: defaultdict(int))
        for run in sorted(glob.glob(str(ROOT / pat))):
            run = Path(run)
            if not (run / "manifest.json").exists():
                continue
            man = json.loads((run / "manifest.json").read_text())
            toolset = man["agent"].get("toolset", "m1")
            group = man["agent"].get("strategy", "S0")
            for p in sorted(run.glob("*_t*.jsonl")):
                ev = [json.loads(x) for x in p.read_text().splitlines()]
                start = next((e for e in ev if e["event"] == "start"), None)
                if start is None:
                    continue
                task = start["task"]["id"]
                c = episode(ev, toolset, mems)
                d = per[task]
                d["episodes"] += 1
                for k, v in c.items():
                    d[k] += v
                    d[k + "_eps"] += v > 0
                    if k == "ref" and group in ("S1", "S1g"):
                        d["ref_eps_S1"] += v > 0
                if group in ("S1", "S1g"):
                    d["episodes_S1"] += 1
        out[name] = {t: dict(v) for t, v in per.items()}
    a.out.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    keys = ("floor", "near", "retry", "unstick", "poll", "ref")
    for name, per in out.items():
        print("==", name)
        for t, d in sorted(per.items()):
            print(f"  {t:18s} n={d['episodes']:3d} " + " ".join(f"{k}={d.get(k + '_eps', 0)}" for k in keys)
                  + f" refS1={d.get('ref_eps_S1', 0)}/{d.get('episodes_S1', 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
