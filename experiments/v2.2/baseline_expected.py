"""POST-HOC baseline for PREDICTIONS_v2.2.md (L1 runs, main 4 tasks): deviation of the first go_to and retarget
classes under the expected-choice definition (single object: minimum displayed distance at the instruction pose,
first listed on ties) and the tie-inclusive sensitivity definition. Stdlib."""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402

MAIN = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")


def shown(mem, label, xy):
    c = mem.find(label, xy, limit=10_000)[:5]
    d = [(o.id, round(o.dist(*xy), 1)) for o in c]
    m = min(v for _, v in d)
    ties = [i for i, v in d if v == m]
    return ties[0], set(ties)


def main(objects, runs):
    mem = SemanticMemory.from_sim_dump(Path(objects), exclude_labels=STRUCTURE)
    out = defaultdict(lambda: defaultdict(int))
    for run in map(Path, runs):
        m = json.loads((run / "manifest.json").read_text())
        key = f'{m["agent"].get("strategy")} L={m["agent"]["llm"]["latency_control"]["target_s"]:g}'
        for f in sorted(run.glob("*_t?.jsonl")):
            task = f.name.rsplit("_t", 1)[0]
            if task not in MAIN:
                continue
            ev = [json.loads(x) for x in f.read_text().splitlines()]
            sp = next((e for e in ev if e["event"] == "spec_goal"), None)
            first = None
            exp = ties = None
            for e in ev:
                if e["event"] == "turn" and e["call"]["tool"] == "find" and exp is None:
                    label = e["call"]["args"]["label"].strip().lower()
                    if sp:
                        exp, ties = shown(mem, label, (sp["start"]["x"], sp["start"]["y"]))
                    else:      # S0: find runs at the start pose (0/203 moved > 0.1 m in L1)
                        objs = e["result"]["objects"]
                        mn = min(o["distance_m"] for o in objs)
                        tl = [o["id"] for o in objs if o["distance_m"] == mn]
                        exp, ties = tl[0], set(tl)
                if e["event"] == "turn" and e["call"]["tool"] == "go_to" and first is None:
                    first = e["call"]["args"]["id"]
                if e["event"] == "retarget":
                    c = out[f"{key} {task}"]
                    c["retarget"] += 1
                    c["a"] += e["to"] != exp
                    c["b"] += e["to"] == exp
                    c["a_ties"] += e["to"] not in ties
                    c["b_ties"] += e["to"] in ties
            c = out[f"{key} {task}"]
            c["n"] += 1
            c["dev"] += first != exp
            c["dev_ties"] += first not in ties
    print(json.dumps({"POST_HOC": True, "cells": out}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
