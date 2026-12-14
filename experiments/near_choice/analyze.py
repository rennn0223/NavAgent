"""Near-choice experiment: the pre-registered measures (PREDICTIONS.md), Wilson 95% CI. Stdlib.

    python3 experiments/near_choice/analyze.py RUN_DIR      # writes results.json next to this script
"""
import json
import math
import sys
from pathlib import Path


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]


def rate(k, n):
    return {"k": k, "n": n, "p": None if n == 0 else round(k / n, 3), "ci95": wilson(k, n)}


def main(run):
    recs = [json.loads(line) for line in (Path(run) / "decisions.jsonl").read_text().splitlines()]
    out = {"run": Path(run).name, "n": len(recs), "formats": {}}
    for fmt in ("F1", "F2", "F3"):
        rel = [r for r in recs if r["kind"] == "rel" and r["format"] == fmt]
        non = [r for r in recs if r["kind"] == "non" and r["format"] == fmt]
        main_ = [r for r in rel if r["class"] in ("first", "min_distance", "neither") and not r.get("ref_tie")]
        tie = [r for r in rel if r["class"] in ("first", "min_distance", "neither") and r.get("ref_tie")]
        calls = sum(r["near_calls"] for r in recs if r["format"] == fmt)
        valid = sum(r["near_valid_calls"] for r in recs if r["format"] == fmt)
        out["formats"][fmt] = {
            "main": {c: rate(sum(1 for r in main_ if r["class"] == c), len(main_)) for c in ("first", "min_distance", "neither")},
            "tie_stratum": {c: rate(sum(1 for r in tie if r["class"] == c), len(tie)) for c in ("first", "min_distance", "neither")},
            "relation_other_classes": {c: sum(1 for r in rel if r["class"] == c) for c in ("first=min", "other_listed", "no_near_list", "invalid")},
            "near_used_on_relation": rate(sum(1 for r in rel if r["used_near"]), len(rel)),
            "near_value_valid": rate(valid, calls),
            "near_misused_on_non_relation": rate(sum(1 for r in non if r["used_near"]), len(non)),
            "valid": rate(sum(1 for r in rel + non if r["class"] != "invalid"), len(rel + non)),
        }
    dest = Path(__file__).with_name("results.json")
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
