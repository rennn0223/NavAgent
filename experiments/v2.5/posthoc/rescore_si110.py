"""Post-hoc analysis (round 21, user request 2026-12-18; no model request): what the stored final-test outputs would
score under the si 1.1.0 validation rule (a reply whose only key is "unanswerable" with text is a refusal).

The stored outputs (si_offline.py send) keep only the validation error for an invalid reply, not the reply text. The
1.1.0 rule can only change replies that failed the first 1.0.1 check, whose message is MISSING_KEYS; every other
record keeps its 1.0.1 verdict exactly. A MISSING_KEYS record is "possibly a refusal": the text could also have
been e.g. {"tool": ...}. The report gives both bounds.

    /usr/bin/python3 experiments/v2.5/posthoc/rescore_si110.py SCORE_JSON OUT_JSON NAME=OUTPUT_JSONL...
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

MISSING_KEYS = "expected an object with keys steps, unanswerable"


def affected(records: list[dict]) -> list[str]:
    return [r["id"] for r in records if not r.get("valid") and r.get("error") == MISSING_KEYS]


def rescore(score_run: dict, records: list[dict], kinds: dict) -> dict:
    """score_run: one run of si_offline.py score's output (1.0.1). Returns the 1.0.1 count, the ids that 1.1.0 could
    change, and the upper bound (each such id correct if it is an unanswerable task, since a refusal is right only
    there)."""
    n = score_run["groups"]["all"]["n"]
    ok = score_run["groups"]["all"]["correct"]
    ids = affected(records)
    gain = [i for i in ids if kinds.get(i) == "unanswerable"]
    una = score_run["groups"]["unanswerable"]
    return {"n": n, "correct_1.0.1": ok, "possibly_changed_ids": ids,
            "correct_1.1.0_lower": ok, "correct_1.1.0_upper": ok + len(gain),
            "unanswerable_1.0.1": f"{una['correct']}/{una['n']}",
            "unanswerable_1.1.0_upper": f"{una['correct'] + len(gain)}/{una['n']}",
            "invalid_1.0.1": score_run["groups"]["all"]["invalid"],
            "invalid_1.1.0_lower": score_run["groups"]["all"]["invalid"] - len(ids)}


def main(argv=None) -> int:
    a = argv or sys.argv[1:]
    score = json.loads(Path(a[0]).read_text())
    tasks = json.loads(Path(score.get("tasks_path", "experiments/tasks/tasks_bank_v25_test.json")).read_text())
    kinds = {t["id"]: t.get("kind") for t in tasks["tasks"]}
    out = {"note": "post-hoc (round 21); 1.0.1 results and prediction verdicts unchanged", "runs": {}}
    for spec in a[2:]:
        name, path = spec.split("=", 1)
        recs = [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]
        out["runs"][name] = rescore(score["runs"][name], recs, kinds)
    Path(a[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
