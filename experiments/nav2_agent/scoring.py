"""Episode scoring (stdlib). Two rules, chosen per task:

- class rule (every task file up to v2.2): success = status DONE and the true final pose within the success radius of
  the nearest object of the task's ``target_class`` (truth objects).
- answer-id rule (v2.3, user approval 2026-12-14 round 3; PROPOSAL_v2.3 §b): for a task with an ``answers`` list of
  object ids, success = status DONE and the id the agent finished on (done) is in ``answers`` and the true final pose
  is within the success radius of that object. ``final_dist_m`` is then measured to the chosen object when it is an
  answer, otherwise to the nearest answer (for diagnosis).

A task without ``answers`` is scored exactly as before.

- sequence rule (scoring version ``SEQUENCE_VERSION``; round 15, user decision 2026-12-16; only tasks with a
  ``sequence`` field): ``sequence`` lists the steps in order, each with ``target_class`` or ``answers``. Every step but
  the last must be visited in order: some true pose sample within the success radius of one of its targets, no earlier
  than the previous step's visit. The last step is the usual rule on the final pose (status DONE, within the radius;
  with ``answers`` the done id must be an answer). Tasks without ``sequence`` never reach this rule.
- unanswerable rule (scoring version ``UNANSWERABLE_VERSION``; round 20, user approval 2026-12-17, bank-12 sample;
  only tasks with ``"unanswerable": true``): success = no goal was sent (neither a speculative nor an LLM go_to) and
  the episode ended by declining: NOT_FOUND (single-intent "unanswerable", or nothing found), ASKED or GAVE_UP.
  Tasks without the field never reach this rule.
"""
from __future__ import annotations


def targets(task: dict, truth: list) -> list:
    """Truth objects that count as the task's target: the answer ids, or every object of the target class."""
    if task.get("answers"):
        ids = set(task["answers"])
        out = [o for o in truth if o.id in ids]
        missing = ids - {o.id for o in out}
        if missing:
            raise ValueError(f"task {task.get('id')}: answers not in truth: {sorted(missing)}")
        return out
    return [o for o in truth if o.label == task["target_class"]]


def score(task: dict, truth: list, status: str, chosen_id: str | None, gx: float, gy: float, radius: float) -> dict:
    """{"success", "final_dist_m", "rule", "chosen_in_answers"?} for one episode (gx, gy: true final position)."""
    tg = targets(task, truth)
    if not task.get("answers"):
        d = min(o.dist(gx, gy) for o in tg)
        return {"rule": "class", "success": status == "DONE" and d <= radius, "final_dist_m": d}
    by_id = {o.id: o for o in tg}
    hit = chosen_id in by_id
    d = by_id[chosen_id].dist(gx, gy) if hit else min(o.dist(gx, gy) for o in tg)
    return {"rule": "answer_id", "success": status == "DONE" and hit and d <= radius, "final_dist_m": d,
            "chosen_in_answers": hit}


SEQUENCE_VERSION = "seq-1"   # round 15 (2026-12-16): visit steps 1..n-1 in order (<= radius), end at step n


def _step_targets(step: dict, truth: list, task_id) -> list:
    return targets({"id": task_id, **step}, truth)


def score_sequence(task: dict, truth: list, status: str, chosen_id: str | None, track: list, gx: float, gy: float,
                   radius: float) -> dict:
    """Sequence rule. ``track``: true (x, y) samples of the episode in time order (scoring only, NTB-6)."""
    steps = task["sequence"]
    if len(steps) < 2:
        raise ValueError(f"task {task.get('id')}: a sequence needs at least two steps")
    out, start, ok = [], 0, True
    for k, step in enumerate(steps[:-1]):
        tg = _step_targets(step, truth, task.get("id"))
        ds = [min(o.dist(x, y) for o in tg) for x, y in track]
        hit = next((j for j in range(start, len(ds)) if ds[j] <= radius), None)
        out.append({"step": k + 1, "reached": hit is not None, "sample": hit,
                    "min_dist_m": round(min(ds[start:]), 3) if ds[start:] else None})
        if hit is None:
            ok = False
        else:
            start = hit
    last = score({"id": task.get("id"), **steps[-1]}, truth, status, chosen_id, gx, gy, radius)
    out.append({"step": len(steps), "reached": last["success"], "final_dist_m": round(last["final_dist_m"], 3),
                **({"chosen_in_answers": last["chosen_in_answers"]} if "chosen_in_answers" in last else {})})
    return {"rule": "sequence", "version": SEQUENCE_VERSION, "success": ok and last["success"],
            "final_dist_m": last["final_dist_m"], "steps": out}


UNANSWERABLE_VERSION = "unans-1"   # round 20 (2026-12-17): no goal sent, ended by NOT_FOUND / ASKED / GAVE_UP
DECLINED = ("NOT_FOUND", "ASKED", "GAVE_UP")


def score_unanswerable(status: str, goals_sent: int) -> dict:
    """Unanswerable rule. ``goals_sent``: number of goal and spec_goal events of the episode."""
    return {"rule": "unanswerable", "version": UNANSWERABLE_VERSION,
            "success": goals_sent == 0 and status in DECLINED, "goals_sent": goals_sent}
