"""v2.4 ablation prediction draft support (round 15): for every task (9 v2.3 tasks and the supplementary set), the
first object find would show from the start pose under memory v1 / v2.1 and toolset m1 (no near) / m1n (near as an
agent following the instruction would set it), and whether that object counts for scoring (class rule on memory v2.1
truth within the success radius is approximated by "is a v2.1 object of the class" / answer ids). Offline, read-only;
the LLM's real choice is not modelled beyond "takes the first result". Stdlib.

    python3 experiments/v2.4/ablation_offline.py --io-dir IO --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
from navagent.agent import Agent  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

NEAR_LABEL = {"coffee table": "table"}   # the memory has no "coffee table" label; 35B used "table" (round 14)


def tasks():
    m1 = json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]
    keep = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3", "info-desk"}
    out = [dict(t, set="v2.3") for t in m1 if t["id"] in keep]
    out += [dict(t, set="v2.3") for t in json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"]]
    out += [dict(t, set="supp") for t in json.loads((ROOT / "experiments/tasks/tasks_supp_v24.json").read_text())["tasks"]]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    keep, _ = floor_filter("v2.1")
    p = a.io_dir / "objects.json"
    mems = {"v1": SemanticMemory.from_sim_dump(p, exclude_labels=STRUCTURE),
            "v2.1": SemanticMemory.from_sim_dump(p, exclude_labels=STRUCTURE, include=keep)}
    v21_ids = set(mems["v2.1"].objects)
    rows = []
    for t in tasks():
        xy = (t["start"]["x"], t["start"]["y"])
        step = (t.get("sequence") or [{"target_class": t["target_class"]}])[0]
        label = step["target_class"]
        for mv, mem in mems.items():
            for ts in ("m1", "m1n"):
                args = {"label": label}
                if ts == "m1n" and t.get("relation") and not t.get("sequence"):
                    ref = t["relation"]["reference"]
                    args["near"] = NEAR_LABEL.get(ref, ref)
                res, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset=ts, verified=set()), args, xy)
                first = (ids or [None])[0]
                ok = None
                if first is not None:
                    if t.get("answers") and not t.get("sequence"):
                        ok = first in t["answers"]
                    else:
                        ok = first in v21_ids
                rows.append({"task": t["id"], "set": t["set"], "memory": mv, "toolset": ts, "args": args,
                             "first": first, "first_counts": ok,
                             "shown": [(o["id"], o.get("distance_m")) for o in res.get("objects", [])[:3]]})
    a.out.write_text(json.dumps({"label": "offline, first find result from the start pose (inference)", "rows": rows},
                                ensure_ascii=False, indent=1) + "\n")
    for r in rows:
        print(f"{r['set']:5} {r['task']:18} {r['memory']:5} {r['toolset']:4} {str(r['first']):30} {r['first_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
