"""Per-episode outcome and failure class for M1/M2 runs (v2.1 stage 1; rules decided by the user 2026-12-12).

Stdlib only. Reads a run directory (manifest.json + <task>_t<k>.jsonl) and the simulator truth dump, and
reports per episode:
  - semantic: was the object the agent finally chose of the requested class?  (correct / wrong / none)
    The chosen object is the one named in ``done``, else the last ``go_to`` target. A camera-memory object
    counts as the requested class when its centre is within 1 m of a truth object of that class.
  - arrived: truth position within 1 m of a truth target box at the end (whatever the agent said);
  - success: status DONE and arrived (the existing criterion);
  - false_arrival: status DONE but not arrived (counted on its own, overlaps the classes below);
  - cls: one primary class for every unsuccessful episode, by the first rule that applies:
      LLM_ERROR / CONTRACT_ERROR                                -> NEEDS_REVIEW
      no choice, or a wrong choice (checked before STUCK: driving to the wrong object is the primary
      cause even if the robot then got stuck; STUCK is still counted on its own):
        oracle memory                                           -> DECISION
        camera memory, a correct object was in memory           -> DECISION (incl. giving up)
        camera memory, no correct object in memory              -> PERCEPTION (missing or mislabelled)
      correct choice, STUCK status                              -> NAVIGATION
      correct choice, not arrived:
        end-of-episode AMCL error > LOC_ERR_M and the estimate
          was within 1 m of the chosen box                      -> LOCALIZATION
        estimate within 1 m of the chosen box (memory box off
          the real object, detection or tour localisation)      -> NEEDS_REVIEW
        otherwise (Nav2 never got there)                        -> NAVIGATION
      correct choice, arrived, MAX_TURNS                        -> TIMEOUT
Wilson 95% intervals are given for every rate.

    python3 experiments/nav2_agent/classify.py runs/<run_id> --objects runs/<tour>/objects.json [--md out.md]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.memory import MemoryObject  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scoring  # noqa: E402

RADIUS = 1.0
LOC_ERR_M = 0.30


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k successes out of n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fmt_rate(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, CI {100 * lo:.0f}–{100 * hi:.0f}%)" if n else "0/0"


def load_episode(path: Path) -> dict:
    ev = {"turns": [], "goals": [], "arrivals": []}
    for line in path.read_text().splitlines():
        e = json.loads(line)
        k = e["event"]
        if k == "turn":
            ev["turns"].append(e)
        elif k == "goal":
            ev["goals"].append(e)
        elif k == "arrival":
            ev["arrivals"].append(e)
        elif k in ("start", "summary", "samples", "stuck"):
            ev[k] = e
    return ev


STILL_M = 0.05   # condition v1.2: the stillness threshold of the proximity rule


def still_before(samples: list[dict], at: float) -> float | None:
    """Seconds (wall) the robot had actually stood still (truth pose within STILL_M of where it was declared
    arrived) before an ARRIVED_BY_PROXIMITY event logged at wall time ``at``. None without wall-stamped samples."""
    pts = [s for s in samples if s.get("tw") is not None and s.get("x") is not None and s["tw"] <= at]
    if not pts:
        return None
    ex, ey = pts[-1]["x"], pts[-1]["y"]
    onset = pts[-1]["tw"]
    for s in reversed(pts):
        if math.hypot(s["x"] - ex, s["y"] - ey) >= STILL_M:
            break
        onset = s["tw"]
    return round(at - onset, 2)


def chosen_id(ev: dict) -> str | None:
    for t in reversed(ev["turns"]):
        if t["call"]["tool"] == "done":
            return t["call"]["args"].get("id")
    return ev["goals"][-1]["id"] if ev["goals"] else None


def classify_episode(ev: dict, condition: str, memory: dict, truth: list[MemoryObject]) -> dict:
    task = ev["start"]["task"]
    target = task["target_class"]
    s = ev["summary"]
    status = s["status"]
    targets = scoring.targets(task, truth)   # answer ids (v2.3 answer-id rule) or every object of the class
    g = s["final_gt"]
    final_d = min(o.dist(g["x"], g["y"]) for o in targets)
    arrived = final_d <= RADIUS
    success = status == "DONE" and arrived
    answers = set(task.get("answers") or [])
    if answers:                               # scoring.py: the chosen id must be an answer, distance to it
        sc = scoring.score(task, truth, status, chosen_id(ev), g["x"], g["y"], RADIUS)
        success, final_d = sc["success"], sc["final_dist_m"]
        arrived = final_d <= RADIUS

    def is_correct(obj: MemoryObject) -> bool:
        if answers:
            return obj.id in answers
        if condition == "oracle":
            return obj.label == target
        cx, cy = obj.center
        return obj.label == target and any(t.dist(cx, cy) <= RADIUS for t in targets)

    cid = chosen_id(ev)
    chosen = memory.get(cid) if cid else None
    semantic = "none" if chosen is None else ("correct" if is_correct(chosen) else "wrong")
    any_correct = any(is_correct(o) for o in memory.values())
    est = s.get("final_est")
    est_err = s.get("est_err_m")
    est_d = chosen.dist(est["x"], est["y"]) if (chosen is not None and est) else None
    cls = None
    if not success:
        if status in ("LLM_ERROR", "CONTRACT_ERROR"):
            cls = "NEEDS_REVIEW"
        elif semantic != "correct":
            cls = "DECISION" if (condition == "oracle" or any_correct) else "PERCEPTION"
        elif status == "STUCK":
            cls = "NAVIGATION"
        elif not arrived:
            if est_d is not None and est_d <= RADIUS:
                cls = "LOCALIZATION" if (est_err or 0) > LOC_ERR_M else "NEEDS_REVIEW"
            else:
                cls = "NAVIGATION"
        else:
            cls = "TIMEOUT" if status == "MAX_TURNS" else "NEEDS_REVIEW"
    return {"task": task["id"], "trial": ev["start"]["trial"], "status": status, "success": success,
            "arrived": arrived, "semantic": semantic, "chosen": cid,
            "chosen_label": chosen.label if chosen else None, "false_arrival": status == "DONE" and not arrived,
            "cls": cls, "final_dist_m": round(final_d, 2), "est_err_m": est_err,
            "est_dist_to_chosen_m": None if est_d is None else round(est_d, 2),
            "correct_in_memory": any_correct, "wall_s": s.get("wall_s"), "turns": s.get("turns"),
            "stuck": (ev.get("stuck") or {}).get("reason"),
            "arrivals": [a["how"] for a in ev.get("arrivals", [])],   # none before condition v1.2
            "final_arrival": ev["arrivals"][-1]["how"] if ev.get("arrivals") else None,
            "proximity_still_s": [still_before((ev.get("samples") or {}).get("samples", []), a["at"])
                                  for a in ev.get("arrivals", []) if a["how"] == "ARRIVED_BY_PROXIMITY"]}


def classify_run(run: Path, truth_path: Path) -> dict:
    man = json.loads((run / "manifest.json").read_text())
    cond = man["memory"]["condition"]
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
             for o in json.loads(truth_path.read_text())["objects"]]
    if cond == "oracle":
        mem_path = truth_path
    else:
        mem_path = ROOT / man["memory"]["file"] if not Path(man["memory"]["file"]).is_absolute() else Path(man["memory"]["file"])
    dump = json.loads(mem_path.read_text())
    src = dump.get("source", "oracle")
    memory = {o["id"]: MemoryObject(o["id"], o["label"], tuple(o["box"]), src) for o in dump["objects"]}
    mem_sha_ok = cond == "oracle" or __import__("hashlib").sha256(mem_path.read_bytes()).hexdigest() == man["memory"].get("sha256")
    eps = []
    for f in sorted(run.glob("*_t*.jsonl")):
        ev = load_episode(f)
        if "summary" in ev:
            eps.append(classify_episode(ev, cond, memory, truth))
    return {"run": run.name, "condition": cond, "memory_file_matches_manifest": mem_sha_ok,
            "environment": condition_version(man), "episodes": eps}


def condition_version(man: dict) -> str:
    """Condition version of a run: recorded since v1.2; runs with the arrival rule but no record are v1.2."""
    env = man.get("environment") or {}
    if env.get("condition_version"):
        return env["condition_version"]
    return "1.2" if "arrival" in (man.get("agent") or {}) else env.get("version", "1.0")


def summarise(r: dict) -> dict:
    eps = r["episodes"]
    n = len(eps)
    k = lambda f: sum(1 for e in eps if f(e))  # noqa: E731
    classes = {}
    for e in eps:
        if e["cls"]:
            classes[e["cls"]] = classes.get(e["cls"], 0) + 1
    return {"n": n, "success": k(lambda e: e["success"]), "arrived": k(lambda e: e["arrived"]),
            "semantic_correct": k(lambda e: e["semantic"] == "correct"),
            "false_arrival": k(lambda e: e["false_arrival"]), "stuck": k(lambda e: e["status"] == "STUCK"),
            "classes": classes,
            "arrival_events": {h: sum(e["arrivals"].count(h) for e in eps) for h in ("SUCCEEDED", "ARRIVED_BY_PROXIMITY")},
            "final_arrival_done": {h: k(lambda e, h=h: e["status"] == "DONE" and e["final_arrival"] == h)
                                   for h in ("SUCCEEDED", "ARRIVED_BY_PROXIMITY")},
            "proximity_still_s": sorted(x for e in eps for x in e["proximity_still_s"] if x is not None)}


def markdown(r: dict) -> str:
    s = summarise(r)
    n = s["n"]
    lines = [f"### {r['run']} ({r['condition']} memory, condition v{r['environment']})", "",
             f"- Success (DONE and within 1 m): {fmt_rate(s['success'], n)}",
             f"- Semantic choice correct: {fmt_rate(s['semantic_correct'], n)}",
             f"- Arrived (truth within 1 m at the end): {fmt_rate(s['arrived'], n)}",
             f"- False arrival (DONE but > 1 m): {fmt_rate(s['false_arrival'], n)}",
             f"- STUCK: {s['stuck']}/{n}",
             f"- Arrival events: Nav2 SUCCEEDED {s['arrival_events']['SUCCEEDED']}, ARRIVED_BY_PROXIMITY "
             f"{s['arrival_events']['ARRIVED_BY_PROXIMITY']}; DONE episodes whose last drive ended by: SUCCEEDED "
             f"{s['final_arrival_done']['SUCCEEDED']}, ARRIVED_BY_PROXIMITY {s['final_arrival_done']['ARRIVED_BY_PROXIMITY']}",
             f"- Stood still before a proximity arrival (s): {s['proximity_still_s'] or '—'}",
             "- Failure classes: " + (", ".join(f"{c} {v}" for c, v in sorted(s["classes"].items())) or "none"), ""]
    if not r["memory_file_matches_manifest"]:
        lines += ["> Memory file differs from the one recorded in the manifest (rebuilt since); classes use the current file.", ""]
    lines += ["| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in r["episodes"]:
        lines.append(f"| {e['task']} | {e['trial']} | {e['status']} | {'yes' if e['success'] else 'no'} | {e['semantic']} | "
                     f"{e['chosen'] or '—'} | {'yes' if e['arrived'] else 'no'} | {e['final_dist_m']} | "
                     f"{e['est_err_m'] if e['est_err_m'] is not None else '—'} | {e['final_arrival'] or '—'} | {e['cls'] or '—'} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--objects", required=True, type=Path, help="simulator truth dump (objects.json)")
    ap.add_argument("--md", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    results = [classify_run(r, args.objects) for r in args.runs]
    text = "\n".join(markdown(r) for r in results)
    print(text)
    if args.md:
        args.md.write_text(text)
    if args.json:
        args.json.write_text(json.dumps([{**r, "summary": summarise(r)} for r in results], indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
