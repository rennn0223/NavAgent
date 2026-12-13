"""Find-order experiment (experiments/v2.1_stage4/PROPOSAL_find_order.md, approved by the user 2026-12-13).

Offline: no simulator, no Nav2. The agent (S0, toolset m1, oracle memory v2.1) runs against a fake backend whose
pose stays at the task's start pose; the first go_to ends the episode and its target is recorded.
Only this script changes what find shows: the order of the listed objects (O / R / S1-S5) and, in the "hidden"
arm, the distance_m fields. The agent's own tool behaviour is not changed.

Stdlib only. Writes per-decision records (tool calls only, never raw model text or reasoning) to --out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from memory_versions import DROPPED_TASKS, floor_filter  # noqa: E402
from navagent.agent import Agent  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402

ORDERS = ("O", "R", "S1", "S2", "S3", "S4", "S5")
DISTANCE = ("shown", "hidden")
MAX_TURNS = 8          # a decision that has not reached go_to after 8 turns is recorded as invalid


def seed_base(task_id: str) -> int:
    return int(hashlib.sha256(task_id.encode()).hexdigest()[:8], 16)


def shuffles(task_id: str, n: int, count: int = 5) -> tuple[list[list[int]], list[dict]]:
    """S1..S5: seed = first 8 hex of SHA-256(task id) + k, k = 1, 2, ...; a permutation equal to O is skipped and
    the next seed used (recorded)."""
    ident = list(range(n))
    out, record, k = [], [], 0
    while len(out) < count:
        k += 1
        perm = ident[:]
        random.Random(seed_base(task_id) + k).shuffle(perm)
        record.append({"k": k, "seed": seed_base(task_id) + k, "perm": perm, "used": perm != ident})
        if perm != ident:
            out.append(perm)
    return out, record


def permutation(order: str, task_id: str, n: int) -> list[int]:
    if order == "O":
        return list(range(n))
    if order == "R":
        return list(range(n))[::-1]
    return shuffles(task_id, n)[0][int(order[1:]) - 1]


class FixedNav:
    """Pose fixed at the start pose; nothing ever drives."""

    def __init__(self, x: float, y: float, yaw: float):
        self._pose = (x, y, yaw)

    def navigate(self, pose) -> None:
        raise AssertionError("go_to ends the episode before any navigation")

    def wait_result(self, timeout_s: float) -> str:
        return "idle"

    def nav_state(self) -> str:
        return "idle"

    def pose(self):
        return self._pose

    def cancel(self) -> None:
        pass


class RecordingAgent(Agent):
    """find: reorder the shown list by the condition's permutation, optionally drop distance_m.
    go_to: record the choice and end the episode (no navigation)."""

    def __init__(self, *a, order: str, distance: str, task_id: str, **kw):
        super().__init__(*a, **kw)
        self.order, self.distance, self.task_id = order, distance, task_id
        self.finds: list[dict] = []
        self.choice: dict | None = None

    def execute(self, call: dict) -> dict:
        if call["tool"] == "find":
            res = super().execute(call)
            objs = res.get("objects")
            if not objs:
                self.finds.append({"label": call["args"].get("label"), "shown": [], "nearest": None})
                return res
            perm = permutation(self.order, self.task_id, len(objs))
            shown = [dict(objs[i]) for i in perm]
            if self.distance == "hidden":
                for o in shown:
                    o.pop("distance_m", None)
            self.finds.append({"label": call["args"].get("label"), "nearest": objs[0]["id"],
                               "nearest_displayed": [o["id"] for o in objs if o["distance_m"] == objs[0]["distance_m"]],
                               "shown": [o["id"] for o in shown], "perm": perm})
            return {**res, "objects": shown}
        if call["tool"] == "go_to":
            last = self.finds[-1] if self.finds else None
            self.choice = {"id": call["args"].get("id"), "after_find": last}
            return {"terminal": "GOTO_RECORDED"}
        return super().execute(call)


def classify(choice: dict | None) -> dict:
    """first / nearest / neither (+ ambiguous when the first shown is the nearest, + invalid)."""
    if choice is None or choice["after_find"] is None or not choice["after_find"]["shown"]:
        return {"class": "invalid"}
    f, cid = choice["after_find"], choice["id"]
    first, nearest = f["shown"][0], f["nearest"]
    out = {"position": f["shown"].index(cid) + 1 if cid in f["shown"] else None,
           "is_first": cid == first, "is_nearest": cid == nearest,
           "is_nearest_displayed": cid in f["nearest_displayed"], "first_is_nearest": first == nearest}
    if first == nearest:
        out["class"] = "first=nearest" if cid == first else "neither"
    else:
        out["class"] = "first" if cid == first else "nearest" if cid == nearest else "neither"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--dry", action="store_true", help="print tasks, candidates and permutations; no LLM calls")
    args = ap.parse_args(argv)

    keep, rule = floor_filter("v2.1")
    memory = SemanticMemory.from_sim_dump(args.io_dir / "objects.json", exclude_labels=STRUCTURE, include=keep)
    spec = json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())
    tasks = [t for t in spec["tasks"] if t["id"] not in DROPPED_TASKS["v2.1"]]
    plan = []
    for t in tasks:
        st = t["start"]
        cands = memory.find(t["target_class"], (st["x"], st["y"]), limit=10_000)
        n = min(5, len(cands))
        if n < 2:
            print(f"drop {t['id']}: {n} candidate(s)")
            continue
        perms, record = shuffles(t["id"], n)
        plan.append({"task": t["id"], "instruction": t["instruction"], "n_shown": n,
                     "candidates": [{"id": o.id, "distance_m": round(o.dist(st["x"], st["y"]), 1)} for o in cands[:n]],
                     "orders": {o: permutation(o, t["id"], n) for o in ORDERS}, "seed_record": record})
    if args.dry:
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0

    out = args.out / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out.mkdir(parents=True)
    llm = ChatClient(args.endpoint, args.model)
    probe = Agent(llm, memory, None, FixedNav(0, 0, 0))
    (out / "manifest.json").write_text(json.dumps({
        "experiment": "find_order", "proposal": "experiments/v2.1_stage4/PROPOSAL_find_order.md",
        "agent": {k: v for k, v in probe.manifest().items() if k != "llm"}, "llm": {**llm.manifest(), "endpoint": "local"},
        "memory": {"condition": "oracle", "version": "v2.1", "floor_rule": rule, "objects": len(memory.objects)},
        "max_turns": MAX_TURNS, "repeats": args.repeats, "orders": ORDERS, "distance": DISTANCE, "plan": plan,
        "started": time.time()}, ensure_ascii=False, indent=1) + "\n")
    starts = {t["id"]: t for t in tasks}
    jobs = [(r, p["task"], o, d) for r in range(args.repeats) for p in plan for d in DISTANCE for o in ORDERS]
    random.Random(20261213).shuffle(jobs)          # interleave conditions over the run (fixed order, recorded)
    with (out / "decisions.jsonl").open("w") as f:
        for i, (rep, tid, order, dist) in enumerate(jobs):
            t = starts[tid]
            st = t["start"]
            turns: list[dict] = []
            agent = RecordingAgent(llm, memory, None, FixedNav(st["x"], st["y"], 0.0), max_turns=MAX_TURNS,
                                   order=order, distance=dist, task_id=tid,
                                   log=lambda ev, **d: turns.append({"tool": d["call"]["tool"], "args": d["call"]["args"]})
                                   if ev == "turn" else None)
            res = agent.run(t["instruction"])
            rec = {"i": i, "repeat": rep, "task": tid, "order": order, "distance": dist, "status": res["status"],
                   "turns": res.get("turns"), "calls": turns, "choice": agent.choice, **classify(agent.choice)}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i + 1}/{len(jobs)} {tid} {order} {dist}: {rec['class']}", flush=True)
    (out / "served.json").write_text(json.dumps({**llm.served_summary(), "endpoint": "local"}) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
