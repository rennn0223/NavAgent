"""POST-HOC (user request 2026-12-13): split L1 S1 retargets into
(a) pose-caused: the LLM's target is not among the minimum displayed distance (0.1 m) at the instruction pose;
(b) wrong guess: speculative target != LLM choice, but the choice is among the minimum displayed at the instruction pose.
Instruction pose = the AMCL estimate logged with spec_goal ("start"), taken right after the first observation.
Memory: v1 (as in L1), same find as the agent (label from the LLM's last find before the go_to). Stdlib."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402


def displayed(mem, label, xy):
    c = mem.find(label, xy, limit=10_000)[:5]
    d = [(o.id, round(o.dist(*xy), 1)) for o in c]
    return d, {i for i, v in d if v == d[0][1]} if d else set()


def main(objects: Path, runs: list[Path]) -> int:
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE)
    rows, table = [], defaultdict(lambda: {"a": 0, "b": 0, "n": 0})
    for run in runs:
        man = json.loads((run / "manifest.json").read_text())
        strat, L = man["agent"].get("strategy"), man["agent"]["llm"]["latency_control"]["target_s"]
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines()]
            sp = next((e for e in ev if e["event"] == "spec_goal"), None)
            if sp is None:
                continue
            ixy = (sp["start"]["x"], sp["start"]["y"])
            label = None
            for e in ev:
                if e["event"] == "turn" and e["call"]["tool"] == "find":
                    label = e["call"]["args"]["label"].strip().lower()
                    cur = [(o["id"], o["distance_m"]) for o in e["result"].get("objects", [])]
                if e["event"] == "retarget":
                    d, mins = displayed(mem, label, ixy)
                    cls = "a" if e["to"] not in mins else "b"
                    k = (f.name.rsplit("_t", 1)[0], strat, L)
                    table[k][cls] += 1
                    table[k]["n"] += 1
                    rows.append({"episode": f.name, "strategy": strat, "L": L, "spec": e["id"], "chosen": e["to"],
                                 "class": cls, "instruction_pose": ixy, "at_instruction_pose": d,
                                 "at_find_pose": cur, "find_pose_shown_min": [i for i, v in cur if v == cur[0][1]]})
    print(json.dumps({"POST_HOC": True, "by_task": {f"{t} {s} L={L}": v for (t, s, L), v in sorted(table.items())},
                      "retargets": rows}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]))
