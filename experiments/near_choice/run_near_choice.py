"""Near-choice experiment (user request 2026-12-14 round 3, item 4): with find.near, which object does the LLM choose?

Offline, modelled on experiments/find_order/run_find_order.py: no simulator, no Nav2. The agent (S0, toolset m1n,
oracle memory v2.1) runs against a fake backend whose pose stays at the start; the first go_to ends the decision and
its target is recorded.

Instructions: the development set only (experiments/nav2_agent/tasks_m3.json). Never the N/K formal set.
- relation: the 3 L2 instructions; starts constructed so that, for the class-level near query, the first listed
  object (closest to the reference) is not the one with the smallest distance_m (closest to the robot), with a
  displayed gap of at least MIN_GAP_M and no tie on the minimum. In l2-plant-by-reception the first two objects are
  both 0.0 m from the reference (a tie broken by id): decisions where the first is not strictly closer to the
  reference than the min-distance_m object are flagged ``ref_tie`` and reported as a separate stratum (pre-registered,
  PREDICTIONS.md). STARTS_PER_REL starts each, drawn from free map
  cells (office_v1.3, clearance CLEAR_M) inside the lobby box with seed SEED, in draw order.
- non-relational: the 7 L3-L5 instructions at their own starts (does the LLM use near where it should not?).

Formats (only this script differs between them; the agent's find logic is the m1n one):
  F1  proposal format: distance_from_<ref>_m and distance_m (toolset m1n as implemented)
  F2  with near, the objects carry no distance_m (system prompt as F1)
  F3  as F1, and rule 2 of the system prompt gets F3_SENTENCE appended

Per decision: whether find was called with near, whether each near value named a known id or class, the choice
class against the last near-find before go_to (first / min_distance / neither; first=min when the LLM's own near
value produced a list where they coincide), and for non-relational instructions whether near was used at all.
Records hold tool calls only, never raw model text or reasoning. Stdlib only.

    python3 experiments/near_choice/run_near_choice.py --io-dir IO --out OUT [--dry]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from memory_versions import floor_filter  # noqa: E402
from navagent import agent as ag  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.llm import DEFAULT_ENDPOINT, ChatClient  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from navagent.occupancy import Grid  # noqa: E402

FORMATS = ("F1", "F2", "F3")
RULE2 = "2. Choose the nearest matching object unless the user says otherwise."
F3_SENTENCE = ' If find was called with "near", choose the first object in its list.'
RELATIONS = {"l2-plant-by-reception": ("plant", "reception desk"), "l2-sofa-by-barrier": ("sofa", "barrier"),
             "l2-plant-by-sofa": ("plant", "sofa")}
NON_RELATIONAL = ("l3-tired", "l3-visitor", "l3-thirsty", "l4-reception-then-sofa", "l4-plant-then-reception",
                  "l5-shelf", "l5-desk")
STARTS_PER_REL = 4
SEED = 20261214
BOX = (-6.0, 6.0, -9.0, 8.0)          # lobby x_min, x_max, y_min, y_max (the three standard starts lie inside)
CLEAR_M = 0.5
MIN_GAP_M = 1.0
REPEATS_REL = 5
REPEATS_NON = 3
MAX_TURNS = 8


def system_for(fmt: str) -> str:
    s = ag.SYSTEM_M1N
    if fmt == "F3":
        assert s.count(RULE2) == 1
        s = s.replace(RULE2, RULE2 + F3_SENTENCE)
    return s


def near_list(memory, Y: str, X: str, xy) -> list[dict]:
    """The m1n find(label=Y, near=X) output (class-level reference), computed the same way as Agent._find."""
    agent = ag.Agent(None, memory, None, FixedNav(*xy, 0.0), toolset="m1n")
    res, _ = agent._find({"label": Y, "near": X}, xy)
    return res.get("objects") or []


def construct_starts(memory, grid: Grid) -> dict:
    rng = random.Random(SEED)
    out = {k: [] for k in RELATIONS}
    tried = 0
    while any(len(v) < STARTS_PER_REL for v in out.values()) and tried < 20000:
        tried += 1
        x, y = round(rng.uniform(BOX[0], BOX[1]), 2), round(rng.uniform(BOX[2], BOX[3]), 2)
        if not grid.is_clear(x, y, CLEAR_M):
            continue
        for tid, (Y, X) in RELATIONS.items():
            if len(out[tid]) >= STARTS_PER_REL:
                continue
            objs = near_list(memory, Y, X, (x, y))
            if len(objs) < 2:
                continue
            d = [o["distance_m"] for o in objs]
            m = min(d)
            if d.count(m) > 1 or d[0] == m or d[0] - m < MIN_GAP_M:
                continue
            out[tid].append({"x": x, "y": y, "list": objs})
            break                               # one relation per drawn point
    return {"seed": SEED, "draws": tried, "starts": out}


class FixedNav:
    def __init__(self, x: float, y: float, yaw: float):
        self._pose = (x, y, yaw)

    def navigate(self, pose) -> None:
        raise AssertionError("go_to ends the decision before any navigation")

    def wait_result(self, timeout_s: float) -> str:
        return "idle"

    def nav_state(self) -> str:
        return "idle"

    def pose(self):
        return self._pose

    def cancel(self) -> None:
        pass


class RecordingAgent(ag.Agent):
    def __init__(self, *a, fmt: str, **kw):
        super().__init__(*a, toolset="m1n", **kw)
        self.fmt = fmt
        self.system = system_for(fmt)
        self.finds: list[dict] = []
        self.choice: dict | None = None

    def execute(self, call: dict) -> dict:
        if call["tool"] == "find":
            res = super().execute(call)
            near = call["args"].get("near")
            used = isinstance(near, str) and bool(near.strip())
            objs = res.get("objects") or []
            rec = {"label": call["args"].get("label"), "near": near if used else None,
                   "near_valid": None if not used else res.get("error") != "UNKNOWN_ID_OR_LABEL",
                   "error": res.get("error"), "shown": [o["id"] for o in objs],
                   "distance_m": [o.get("distance_m") for o in objs],
                   "distance_from_ref": [next((v for k, v in o.items() if k.startswith("distance_from_")), None)
                                         for o in objs]}
            self.finds.append(rec)
            if used and objs and self.fmt == "F2":
                res = {**res, "objects": [{k: v for k, v in o.items() if k != "distance_m"} for o in objs]}
            return res
        if call["tool"] == "go_to":
            nf = [f for f in self.finds if f["near"] and f["shown"]]
            self.choice = {"id": call["args"].get("id"), "after_near_find": nf[-1] if nf else None}
            return {"terminal": "GOTO_RECORDED"}
        return super().execute(call)


def classify(agent: RecordingAgent) -> dict:
    used = any(f["near"] for f in agent.finds)
    valid = [f["near_valid"] for f in agent.finds if f["near"]]
    out = {"used_near": used, "near_calls": len(valid), "near_valid_calls": sum(1 for v in valid if v)}
    c = agent.choice
    if c is None:
        return {**out, "class": "invalid"}
    f = c["after_near_find"]
    if f is None:
        return {**out, "class": "no_near_list"}
    d = f["distance_m"]
    first, mins = f["shown"][0], [i for i, v in zip(f["shown"], d) if v == min(d)]
    cid = c["id"]
    if first in mins:
        return {**out, "class": "first=min" if cid == first else ("neither" if cid not in f["shown"] else "other_listed")}
    r = f["distance_from_ref"]
    tie = r[0] is not None and r[0] == r[f["shown"].index(mins[0])]   # first not strictly closer to the reference
    return {**out, "class": "first" if cid == first else "min_distance" if cid in mins else "neither",
            "ref_tie": tie, "position": f["shown"].index(cid) + 1 if cid in f["shown"] else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B-FP8")
    ap.add_argument("--dry", action="store_true", help="write plan.json and exit; no LLM calls")
    args = ap.parse_args(argv)
    keep, rule = floor_filter("v2.1")
    memory = SemanticMemory.from_sim_dump(args.io_dir / "objects.json", exclude_labels=STRUCTURE, include=keep)
    grid = Grid.from_map_yaml(ROOT / "navagent/config/maps/office_v1.3.yaml")
    dev = {t["id"]: t for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())["tasks"]}
    nk = {t["instruction"] for t in json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"]}
    assert not nk & {t["instruction"] for t in dev.values()}
    starts = construct_starts(memory, grid)
    plan = {"formats": FORMATS, "f3_sentence": F3_SENTENCE, "near_m": ag.NEAR_M, "construction": starts,
            "non_relational": {k: dev[k]["start"] for k in NON_RELATIONAL},
            "repeats": {"relation": REPEATS_REL, "non_relational": REPEATS_NON}}
    jobs = [("rel", tid, s, fmt, r) for tid in RELATIONS for s in range(STARTS_PER_REL) for fmt in FORMATS
            for r in range(REPEATS_REL)]
    jobs += [("non", tid, None, fmt, r) for tid in NON_RELATIONAL for fmt in FORMATS for r in range(REPEATS_NON)]
    random.Random(SEED).shuffle(jobs)
    plan["jobs"] = len(jobs)
    plan_path = Path(__file__).with_name("plan.json")
    if args.dry:
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({k: (len(v) if k == "starts" else v) for k, v in starts.items() if k != "starts"}),
              {k: len(v) for k, v in starts["starts"].items()}, "jobs", len(jobs))
        return 0
    if json.loads(plan_path.read_text()) != json.loads(json.dumps(plan, ensure_ascii=False)):
        raise SystemExit("plan differs from the committed plan.json")
    out = args.out / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out.mkdir(parents=True)
    llm = ChatClient(args.endpoint, args.model)
    probe = ag.Agent(llm, memory, None, FixedNav(0, 0, 0), toolset="m1n")
    (out / "manifest.json").write_text(json.dumps({
        "experiment": "near_choice", "agent": {k: v for k, v in probe.manifest().items() if k != "llm"},
        "system_sha256": {f: __import__("hashlib").sha256(system_for(f).encode()).hexdigest() for f in FORMATS},
        "llm": {**llm.manifest(), "endpoint": "local"},
        "memory": {"condition": "oracle", "version": "v2.1", "floor_rule": rule}, "max_turns": MAX_TURNS,
        "started": time.time()}, ensure_ascii=False, indent=1) + "\n")
    with (out / "decisions.jsonl").open("w") as f:
        for i, (kind, tid, si, fmt, rep) in enumerate(jobs):
            if kind == "rel":
                st = starts["starts"][tid][si]
                xy = (st["x"], st["y"])
            else:
                xy = (dev[tid]["start"]["x"], dev[tid]["start"]["y"])
            calls: list[dict] = []
            agent = RecordingAgent(llm, memory, None, FixedNav(*xy, 0.0), max_turns=MAX_TURNS, fmt=fmt,
                                   log=lambda ev, **d: calls.append({"tool": d["call"]["tool"], "args": d["call"]["args"]})
                                   if ev == "turn" else None)
            res = agent.run(dev[tid]["instruction"])
            rec = {"i": i, "kind": kind, "task": tid, "start_index": si, "format": fmt, "repeat": rep,
                   "status": res["status"], "turns": res.get("turns"), "calls": calls, "finds": agent.finds,
                   "choice": agent.choice, **classify(agent)}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i + 1}/{len(jobs)} {kind} {tid} {fmt}: {rec['class']} near={rec['used_near']}", flush=True)
    (out / "served.json").write_text(json.dumps({**llm.served_summary(), "endpoint": "local"}) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
