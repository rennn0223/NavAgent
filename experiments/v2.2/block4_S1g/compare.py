"""Block 4 checks (PREDICTIONS.md): S1g-v2.2 vs S1-v2.2 paired by (task, L, rep). Logs only (no truth).
Per pair: first go_to of both groups, S1g gate result (s1g_gate event: pass / failed), spec_goal present.

    python3 experiments/v2.2/block4_S1g/compare.py SWEEP_DIR --json out.json
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_v22 as av  # noqa: E402


def main(sweep, out):
    data = {}
    for run in sorted(Path(sweep).glob("L*_rep*_*/*/")):
        m = re.match(r"L([\d.]+)_rep(\d+)_(.+)", run.parent.name)
        g = av.group_of(json.loads((run / "manifest.json").read_text())["agent"])
        for f in sorted(run.glob("*_t0.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            if not ev or ev[-1].get("event") != "summary":
                continue
            gate = next((e for e in ev if e["event"] == "s1g_gate"), None)
            data[(f.name.rsplit("_t", 1)[0], float(m.group(1)), int(m.group(2)), g)] = {
                "first_go_to": av.episode(ev)["first_go_to"],
                "gate": None if gate is None else {"pass": gate.get("pass"), "failed": gate.get("failed")},
                "spec_goal": any(e["event"] == "spec_goal" for e in ev)}
    pairs = []
    for (t, L, r, g), v in sorted(data.items()):
        if g == "S1g-v2.2":
            w = data.get((t, L, r, "S1-v2.2"), {})
            pairs.append({"task": t, "L": L, "rep": r, "S1g": v, "S1-v2.2_first_go_to": w.get("first_go_to"),
                          "same_first_go_to": v["first_go_to"] == w.get("first_go_to")})
    sb = [p for p in pairs if p["task"] == "sofa-behind"]
    other = [p for p in pairs if p["task"] != "sofa-behind"]
    res = {"sofa_behind": {"n": len(sb), "no_spec_goal": sum(not p["S1g"]["spec_goal"] for p in sb),
                           "gate_failed": [p["S1g"]["gate"] for p in sb]},
           "other_tasks_same_first_go_to": f"{sum(p['same_first_go_to'] for p in other)}/{len(other)}",
           "other_tasks_S1g_spec_goal": f"{sum(p['S1g']['spec_goal'] for p in other)}/{len(other)}", "pairs": pairs}
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "pairs"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else sys.argv[2])
