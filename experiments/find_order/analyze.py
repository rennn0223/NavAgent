"""Find-order experiment: counts with Wilson 95% CI (registered classification of PREDICTIONS.md). Stdlib.

usage: analyze.py <run dir> [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def table(recs: list[dict], classes: tuple[str, ...]) -> dict:
    n = len(recs)
    c = Counter(r["class"] for r in recs)
    return {"n": n, **{k: {"k": c.get(k, 0), "p": round(c.get(k, 0) / n, 3) if n else None,
                           "ci95": wilson(c.get(k, 0), n)} for k in classes}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    recs = [json.loads(line) for line in (a.run / "decisions.jsonl").read_text().splitlines()]
    out: dict = {"run": a.run.name, "n": len(recs), "classes_all": dict(Counter(r["class"] for r in recs))}
    main_cls = ("first", "nearest", "neither")
    for dist in ("shown", "hidden"):
        sel = [r for r in recs if r["distance"] == dist]
        sep = [r for r in sel if r.get("first_is_nearest") is False]            # first != nearest: main comparison
        same = [r for r in sel if r.get("first_is_nearest") is True]            # cannot separate the hypotheses
        out[dist] = {
            "all": dict(Counter(r["class"] for r in sel)),
            "first_ne_nearest": table(sep, main_cls),
            "first_eq_nearest": {"n": len(same), "picked_it": sum(r["class"] == "first=nearest" for r in same),
                                 "other": sum(r["class"] == "neither" for r in same),
                                 "by_order": dict(Counter(r["order"] for r in same))},
            "invalid": sum(r["class"] == "invalid" for r in sel),
            "valid_rate_by_order": {o: f"{sum(r['class'] != 'invalid' for r in sel if r['order'] == o)}/"
                                       f"{sum(1 for r in sel if r['order'] == o)}"
                                    for o in ("O", "R", "S1", "S2", "S3", "S4", "S5")},
            "by_task_first_ne_nearest": {t: dict(Counter(r["class"] for r in sep if r["task"] == t))
                                         for t in sorted({r["task"] for r in sep})},
            "by_task_position": {t: dict(Counter(r.get("position") for r in sep if r["task"] == t))
                                 for t in sorted({r["task"] for r in sep})},
            "nearest_displayed_first_ne_nearest": sum(bool(r.get("is_nearest_displayed")) for r in sep),
        }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.json:
        a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
