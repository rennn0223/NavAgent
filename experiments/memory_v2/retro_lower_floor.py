"""Look-back over existing logs (user request 2026-12-13; logs only, nothing rerun).

For every oracle-memory episode in the given runs:
  - final_off_floor: the LLM's last go_to target (or done id) is an object off the robot's floor (memory v2.1 rule);
  - spec_off_floor: S1/S1g speculative target (spec_goal) off the floor;
  - affected: some find result in the episode listed an off-floor object.
"LLM picks find's first result": for each go_to, the rank of its id in the latest find result that contains it
(rank 1 = nearest). Reported for every go_to and for the first go_to per episode, over all episodes and over the
episodes that are not affected.

    python3 experiments/memory_v2/retro_lower_floor.py IO/objects.json RUN_DIR ... [--out FILE]
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.floors_v21 import on_robot_floor  # noqa: E402  (v2.1, frozen 2026-12-13)


def episode(path: Path, off: set) -> dict | None:
    ev = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    if not ev or ev[-1].get("event") != "summary":
        return None
    finds, gotos, spec, affected, last_target = [], [], None, False, None
    for e in ev:
        if e["event"] == "spec_goal":
            spec = e.get("id")
        if e["event"] != "turn":
            continue
        call, res = e.get("call") or {}, e.get("result") or {}
        tool, args = call.get("tool"), call.get("args") or {}
        if tool == "find" and isinstance(res, dict):
            ids = [o["id"] for o in res.get("objects", [])]
            finds.append(ids)
            affected |= any(i in off for i in ids)
        elif tool == "go_to" and args.get("id"):
            rank = next((f.index(args["id"]) + 1 for f in reversed(finds) if args["id"] in f), None)
            gotos.append((args["id"], rank))
            last_target = args["id"]
        elif tool == "done" and args.get("id"):
            last_target = last_target or args["id"]
    s = ev[-1]
    return {"task": s.get("task"), "success": s.get("success"), "final": last_target,
            "final_off_floor": last_target in off, "spec": spec, "spec_off_floor": spec in off,
            "affected": affected, "gotos": gotos}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("objects", type=Path)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("retro_lower_floor.json"))
    a = ap.parse_args(argv)
    objs = json.loads(a.objects.read_text())["objects"]
    on = {o["id"] for o in objs if on_robot_floor(o["z"])}
    off = {o["id"] for o in objs} - on               # an id is off-floor only if every entry with it is (duplicate ids)
    runs, eps = {}, []
    for r in a.runs:
        m = json.loads((r / "manifest.json").read_text())
        if (m.get("memory") or {}).get("condition") != "oracle":
            continue
        rows = [e for f in sorted(r.glob("*_t*.jsonl")) if (e := episode(f, off))]
        for e in rows:
            e["run"] = r.name
        runs[r.name] = {"model": m["agent"]["llm"].get("model"), "strategy": m["agent"].get("strategy", "S0"),
                        "n": len(rows), "final_off_floor": sum(e["final_off_floor"] for e in rows),
                        "spec_off_floor": sum(e["spec_off_floor"] for e in rows),
                        "affected": sum(e["affected"] for e in rows),
                        "off_floor_by_task": dict(Counter(e["task"] for e in rows if e["final_off_floor"]))}
        eps += rows

    def rank1(rows, first_only):
        g = [x for e in rows for x in (e["gotos"][:1] if first_only else e["gotos"]) if x[1] is not None]
        return {"rank1": sum(x[1] == 1 for x in g), "n": len(g), "share": round(sum(x[1] == 1 for x in g) / len(g), 3) if g else None,
                "rank_counts": dict(sorted(Counter(x[1] for x in g).items()))}

    clean = [e for e in eps if not e["affected"]]
    by_model = defaultdict(list)
    for e in eps:
        by_model[runs[e["run"]]["model"]].append(e)
    out = {"off_floor_objects": len(off), "episodes": len(eps), "runs": runs,
           "final_off_floor": sum(e["final_off_floor"] for e in eps),
           "final_off_floor_ids": dict(Counter(e["final"] for e in eps if e["final_off_floor"])),
           "spec_off_floor": sum(e["spec_off_floor"] for e in eps),
           "spec_episodes": sum(e["spec"] is not None for e in eps),
           "affected_episodes": len(eps) - len(clean),
           "affected_by_task": dict(Counter(e["task"] for e in eps if e["affected"])),
           "find_rank1": {"all": {"every_go_to": rank1(eps, False), "first_go_to": rank1(eps, True)},
                          "not_affected": {"every_go_to": rank1(clean, False), "first_go_to": rank1(clean, True)},
                          "by_model_all_first_go_to": {k: rank1(v, True) for k, v in by_model.items()},
                          "by_model_not_affected_first_go_to": {k: rank1([e for e in v if not e["affected"]], True)
                                                                for k, v in by_model.items()}}}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in out if k != "runs"}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
