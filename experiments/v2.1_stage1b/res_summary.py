"""Summarise resources.jsonl files (B-1): median and P90 of the machine-wide fields and per-category use. Stdlib."""
import json
import sys
from pathlib import Path


def q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def summary(path: Path) -> dict:
    recs = [json.loads(line) for line in path.read_text().splitlines()][1:]   # first sample has no CPU deltas
    out = {"file": str(path), "n": len(recs)}
    for k in ("gpu_util_pct", "mem_used_mb", "cpu_pct", "sim_rate"):
        out[k] = {"p50": q([r.get(k) for r in recs], 0.5), "p90": q([r.get(k) for r in recs], 0.9)}
    cats = sorted({c for r in recs for c in r["procs"]})
    out["procs"] = {c: {f: q([r["procs"].get(c, {}).get(f) for r in recs], 0.5) for f in ("rss_mb", "cpu_pct", "gpu_mb")}
                    for c in cats}
    return out


if __name__ == "__main__":
    print(json.dumps([summary(Path(p)) for p in sys.argv[1:]], indent=1))
