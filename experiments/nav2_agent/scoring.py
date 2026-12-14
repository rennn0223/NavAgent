"""Episode scoring (stdlib). Two rules, chosen per task:

- class rule (every task file up to v2.2): success = status DONE and the true final pose within the success radius of
  the nearest object of the task's ``target_class`` (truth objects).
- answer-id rule (v2.3, user approval 2026-12-14 round 3; PROPOSAL_v2.3 §b): for a task with an ``answers`` list of
  object ids, success = status DONE and the id the agent finished on (done) is in ``answers`` and the true final pose
  is within the success radius of that object. ``final_dist_m`` is then measured to the chosen object when it is an
  answer, otherwise to the nearest answer (for diagnosis).

A task without ``answers`` is scored exactly as before.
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
