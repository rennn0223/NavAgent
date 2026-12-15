"""Gate 2 extrapolation of the blocking wait share and episode time from one latency L0 to other L (user decision
2026-12-15 round 11, step 3; docs/MODEL_PREDICTION.md §4 formula). 事後分析 tool; logs only, no truth.

§4: stop time = O + K·s·L, episode time T = M + O + K·s·L. The registered blocking wait share counts only the time the
robot stands still while the LLM generates, before the last arrival (phases a + b, CONDITIONS.md), so in that
formula its numerator has no O term. Per episode at L0, from the logs (analyze_s0_s1.episode, sim time):
  B0 = blocking (a + b),  W0 = all still-while-thinking time (a + b + c) = K·s·L0,  T0 = episode time.
Assuming K and s do not change with L (§4 assumption 1):
  B(L) = B0 · L / L0,   T(L) = T0 + W0 · (L − L0) / L0,   share(L) = B(L) / T(L).
The prediction for a (group, L) cell is the median over the L0 episodes of share(L) (and of T(L)).

    python3 gate2_extrapolate.py SWEEP_L0 --l0 4 --to 1 2 8 [--validate SWEEP_L ...] --out OUT.json
SWEEP dirs hold L*_rep*_<group>/<run>/ or rep*_L*_<group>/<part>/<run>/ layouts; --only main4 keeps the 4 main tasks.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage4"))
sys.path.insert(0, str(ROOT / "experiments" / "v2.2"))
MAIN4 = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")


def extrapolate(b0: float, w0: float, t0: float, l0: float, L: float) -> tuple[float, float]:
    """(share, episode time) at L from one episode measured at l0."""
    t = t0 + w0 * (L - l0) / l0
    return (b0 * L / l0) / t if t > 0 else 0.0, t


def episodes(sweep: Path, only: str | None) -> dict[tuple[str, float], list[dict]]:
    import analyze_s0_s1 as an
    import analyze_v22 as av
    out = defaultdict(list)
    for man in sorted(sweep.glob("**/manifest.json")):
        run = man.parent
        m = re.search(r"L([\d.]+)", str(run.relative_to(sweep)))
        if not m:
            continue
        a = json.loads(man.read_text())["agent"]
        g = av.group_of(a)
        L = float(a["llm"]["latency_control"]["target_s"]) if a.get("llm", {}).get("latency_control") else float(m.group(1))
        for f in sorted(run.glob("*_t*.jsonl")):
            task = f.name.rsplit("_t", 1)[0]
            if only == "main4" and task not in MAIN4:
                continue
            e = an.episode(f)
            if not e or e["T"]["sim"] <= 0:
                continue
            ph = e["phases"]
            out[(g, L)].append({"task": task, "B": e["blocking"]["sim"], "W": sum(ph[p]["sim"] for p in "abc"),
                                "T": e["T"]["sim"]})
    return out


def predict(eps: list[dict], l0: float, L: float) -> dict:
    sh, tt = zip(*(extrapolate(e["B"], e["W"], e["T"], l0, L) for e in eps))
    return {"share_median": round(st.median(sh), 3), "time_median_s": round(st.median(tt), 1), "n": len(eps)}


def observed(eps: list[dict]) -> dict:
    return {"share_median": round(st.median(e["B"] / e["T"] for e in eps), 3),
            "time_median_s": round(st.median(e["T"] for e in eps), 1), "n": len(eps)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sweep", type=Path)
    ap.add_argument("--l0", type=float, default=4.0)
    ap.add_argument("--to", type=float, nargs="+", default=[1.0, 2.0, 8.0])
    ap.add_argument("--validate", type=Path, nargs="*", default=[])
    ap.add_argument("--only", choices=("main4", "all"), default="main4")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    base = {k: v for k, v in episodes(a.sweep, a.only).items() if k[1] == a.l0}
    res = {"l0": a.l0, "only": a.only, "cells": []}
    obs = {}
    for d in a.validate:
        for k, v in episodes(d, a.only).items():
            obs.setdefault(k, []).extend(v)
    for (g, _), eps in sorted(base.items()):
        row = {"group": g, "at_l0": observed(eps)}
        for L in a.to:
            row[f"L{L:g}"] = predict(eps, a.l0, L)
            if (g, L) in obs:
                o = observed(obs[(g, L)])
                row[f"L{L:g}"]["observed"] = o
                row[f"L{L:g}"]["error"] = round(row[f"L{L:g}"]["share_median"] - o["share_median"], 3)
        res["cells"].append(row)
    a.out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
