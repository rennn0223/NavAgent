"""Per-run check and cell list for round 20 (user approval 2026-12-17). Stdlib. Built on check_r19.

Segments:
  checkb  4B + check (b) (experiments/v2.4/checkb/PREDICTIONS_checkb_4b.md): S0, v2.3 agent settings, no latency
          control, 4B on 127.0.0.1:8002.
            B4chk (with --relation-check): tasks_nk (N1 N3 N4 K1) + tasks_rel_v24 1.0.2 (Q1-Q6)
            B4    (without):                tasks_rel_v24 1.0.2 (Q1-Q6)
          3 reps -> (4 + 6 + 6) x 3 = 48
  si4b    4B single intent (PREDICTIONS_v25_si4b.md): SI4B = SIS1g on the 4B, the 9 formal tasks, L = 4 and no
          latency control ('real'), 3 reps -> 9 x 2 x 3 = 54
  bank12  v2.5 simulation part 2 (PREDICTIONS_v25_bank12.md): tasks_bank12_v25.json 1.0.0 (12 items) x
          {SIS1g, SIS0, A, AS0} x L = 4 x 3 reps -> 144, 35B
Dev checks (not counted): one episode per group.

    python3 check_r20.py --cells SEG [--dev]
    python3 check_r20.py --args GROUP L
    python3 check_r20.py RUN_DIR GROUP L PART N [--dev]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_r19 as R  # noqa: E402

MODEL_4B = "Qwen/Qwen3.5-4B"
ENDPOINT_4B = "http://127.0.0.1:8002/v1"
CONTAINER_4B = "navagent-4b"
REL_VERSION = "1.0.2"
TASKS_REL = "experiments/tasks/tasks_rel_v24.json"
REL_TASKS = {"Q1", "Q2", "Q3", "Q4", "Q5", "Q6"}

R.GROUPS["B4chk"] = R.GROUPS["AS0"]
R.GROUPS["B4"] = R.GROUPS["AS0"]
R.GROUPS["SI4B"] = R.GROUPS["SIS1g"]
R.SI_GROUPS.add("SI4B")
R.PARTS["rel"] = (TASKS_REL, "", REL_TASKS)
TASKS_BANK12 = "experiments/tasks/tasks_bank12_v25.json"
BANK12_VERSION = "1.0.0"
_b12 = R.ROOT / TASKS_BANK12
BANK12 = {t["id"]: t for t in json.loads(_b12.read_text())["tasks"]} if _b12.exists() else {}
R.PARTS["bank"] = (TASKS_BANK12, "", set(BANK12))
GROUPS_4B = {"B4chk", "B4", "SI4B"}
CHECK_GROUPS = {"B4chk"}


def segment_cells(seg: str) -> list[tuple[str, str, str]]:
    if seg == "checkb":
        return [("B4chk", "real", "nk"), ("B4chk", "real", "rel"), ("B4", "real", "rel")]
    if seg == "si4b":
        return [("SI4B", L, p) for L in ("4", "real") for p in ("m1", "nk")]
    if seg == "bank12":
        return [(g, "4", "bank") for g in R.SI4]
    return R.segment_cells(seg)


DEV_CELLS = {
    "checkb": [("B4chk", "real", "rel", "Q1"), ("B4", "real", "rel", "Q1")],
    "si4b": [("SI4B", "4", "m1", "sofa-from-c2")],
    "bank12": [(g, "4", "bank", "B1075") for g in R.SI4],
}


def cells(seg: str, dev: bool = False) -> list[dict]:
    if seg not in ("checkb", "si4b", "bank12"):
        return R.cells(seg, dev)
    out = []
    if dev:
        for g, L, p, only in DEV_CELLS[seg]:
            out.append({"name": f"dev_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": R.PARTS[p][0],
                        "only": only, "n": 1})
        return out
    base = segment_cells(seg)
    for rep in range(1, R.REPS + 1):
        k = ((rep - 1) * len(base)) // R.REPS
        for g, L, p in base[k:] + base[:k]:
            f, only, ids = R.PARTS[p]
            out.append({"name": f"rep{rep}_{g}_L{L}/{p}", "group": g, "L": L, "part": p, "tasks": f, "only": only,
                        "n": len(ids)})
    return out


def runner_args(group: str, L: str) -> str:
    a = R.runner_args(group, L)
    if group in CHECK_GROUPS:
        a += " --relation-check"
    if group in GROUPS_4B:
        a += f" --endpoint {ENDPOINT_4B} --model {MODEL_4B} --vllm-container {CONTAINER_4B}"
    return a


def problems(run: Path, group: str, L: str, part: str, n: int, dev: bool = False, env=os.environ) -> list[str]:
    out = []
    for p in R.problems(run, group, L, part, n, dev, env):
        if group in GROUPS_4B and p == "model/endpoint is not the 35B service":
            continue
        out.append(p)
    m = json.loads((run / "manifest.json").read_text())
    a = m["agent"]
    if group in GROUPS_4B and (a["llm"].get("model") != MODEL_4B or ":8002" not in str(a["llm"].get("endpoint"))):
        out.append("model/endpoint is not the 4B service")
    if bool(a.get("relation_check")) != (group in CHECK_GROUPS):
        out.append(f"relation check {'on' if a.get('relation_check') else 'off'} != {group}")
    if part == "rel":
        if m.get("tasks_version") != REL_VERSION:
            out.append(f"task file version {m.get('tasks_version')} != {REL_VERSION}")
        for f in sorted(run.glob("*_t0.jsonl")):
            last = json.loads(f.read_text().splitlines()[-1])
            if last.get("scoring") != "answer_id":
                out.append(f"{f.name}: not scored by answer id")
    if part == "bank":
        if m.get("tasks_version") != BANK12_VERSION:
            out.append(f"task file version {m.get('tasks_version')} != {BANK12_VERSION}")
        for f in sorted(run.glob("*_t0.jsonl")):
            last = json.loads(f.read_text().splitlines()[-1])
            t = BANK12.get(last.get("task"), {})
            want = "unans-1" if t.get("unanswerable") else "answer_id" if t.get("answers") else None
            if last.get("scoring") != want:
                out.append(f"{f.name}: scoring {last.get('scoring')} != {want}")
    return out


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if x != "--dev"]
    dev = "--dev" in sys.argv
    if args[0] == "--cells":
        for c in cells(args[1], dev):
            print(c["name"], c["group"], c["L"], c["part"], c["tasks"], c["only"] or "-", c["n"])
        sys.exit(0)
    if args[0] == "--args":
        print(runner_args(args[1], args[2]))
        sys.exit(0)
    p = problems(Path(args[0]), args[1], args[2], args[3], int(args[4]), dev)
    for x in p:
        print("CHECK:", x)
    sys.exit(1 if p else 0)
