"""Gate 1 expansion (user decision 2026-12-13; overnight item 6, 2026-12-14): first-turn contract-screen prompts.
Status: v0 待審 (drafted by Claude, awaiting user review). No simulator, no LLM.

Prompt = the agent's own first-turn messages: system prompt (navagent.agent.SYSTEM for L1 tasks, SYSTEM_M3 for the
M3 development set) + observation {instruction, known_labels, robot}. Grid:
  tasks  : L1 (tasks_m1.json) minus water-cooler-far (retired from v2.1, user 2026-12-13) + M3 dev set (L2-L5)
  starts : c1 (-3, -6), c2 (2.5, 0), c3 (-2, 5), plus a1 (1.75, -7.15) and a2 (3.1, 4.35): legal approach poses
           of SM_Sofa8_330 and SM_Plant7_463 (experiments/tasks/DRAFT.md section 4), i.e. places the robot can stand
  memory : oracle v2.1 (labels = classes present after the v2.1 floor rule) and camera (detector vocabulary of
           memory_vlm_t0_h5_est_v1.1.json). The two label lists are identical, so the memory condition does not change
           the first-turn prompt; duplicates are merged and both conditions are listed on the prompt.
Formal-set items (experiments/tasks/DRAFT.md N/K) are excluded by construction and checked.

    python3 experiments/gate1/build_prompts.py OBJECTS_JSON CAMERA_MEMORY_JSON --out experiments/gate1/prompts_v0.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from navagent.agent import SYSTEM, SYSTEM_M1N, SYSTEM_M3, TOOLSET_VERSION  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402

STARTS = {"c1": (-3.0, -6.0), "c2": (2.5, 0.0), "c3": (-2.0, 5.0), "a1": (1.75, -7.15), "a2": (3.1, 4.35)}
RETIRED = {"water-cooler-far"}
FORMAL = {"去茶几旁邊的沙發", "Take me to the plant next to the coffee table.", "Take me to the sofa by the coffee table.",
          "去圍欄旁邊的盆栽"}   # DRAFT.md N1-N4 / K1 instructions: never part of the screening set


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def formal_instructions() -> set[str]:
    """v2.3 formal set (run_v23.sh): the 5 m1 tasks + tasks_nk.json (user decision 2026-12-14 round 5: none may be in
    a Gate 1 set)."""
    import re
    sh = (ROOT / "experiments/v2.3/run_v23.sh").read_text()
    only = set(re.search(r"M1_ONLY=\"?([\w,-]+)", sh).group(1).split(","))
    m1 = json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]
    nk = json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"]
    return {t["instruction"] for t in m1 if t["id"] in only} | {t["instruction"] for t in nk} | FORMAL


def formal_overlap(prompts: list[dict]) -> list[str]:
    """Prompt ids whose instruction equals a formal instruction (exact, or ignoring case, spaces and punctuation)."""
    f = {_norm(s) for s in formal_instructions()}
    return [p["id"] for p in prompts if _norm(json.loads(p["messages"][1]["content"])["instruction"]) in f]


def build_v2(oracle_labels: list[str], camera_labels: list[str], toolset: str = "m1n") -> list[dict]:
    """Gate 1 v2 (user decision 2026-12-14 round 5): m1n (prompt 0.3.0) for every task; the M3 development set plus
    relations_v2.json; the L1 tasks are dropped because they are v2.3 formal instructions.
    toolset "m1" (round 6): the same instructions, starts and memories with the m1 system prompt, side by side."""
    system = {"m1": SYSTEM, "m1n": SYSTEM_M1N}[toolset]
    m3 = json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())["tasks"]
    rel = json.loads((ROOT / "experiments/gate1/relations_v2.json").read_text())["tasks"]
    out: dict[str, dict] = {}
    for t in m3 + rel:
        for mem, labels in (("oracle_v2.1", oracle_labels), ("camera", camera_labels)):
            for s, (x, y) in STARTS.items():
                obs = {"instruction": t["instruction"], "known_labels": labels, "robot": {"x": x, "y": y}}
                msgs = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}]
                key = json.dumps(msgs, ensure_ascii=False)
                if key in out:
                    out[key]["memory"].append(mem)
                else:
                    out[key] = {"id": f"{t['id']}|{s}", "task": t["id"], "toolset": toolset, "memory": [mem], "start": s,
                                "messages": msgs}
    ps = list(out.values())
    bad = formal_overlap(ps)
    if bad:
        raise SystemExit(f"formal-set instruction in Gate 1 v2: {bad}")
    return ps


def build(oracle_labels: list[str], camera_labels: list[str], toolset_all: str | None = None) -> list[dict]:
    """toolset_all "m1n" (v2.3 Gate 1 rerun, user decision 2026-12-14 round 4): every task with the m1n system prompt
    (the v2.3 formal toolset for all tasks); None: v0 (L1 tasks m1, development set m3)."""
    m1 = json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]
    m3 = json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())["tasks"]
    tasks = [(t, "m1") for t in m1 if t["id"] not in RETIRED] + [(t, "m3") for t in m3]
    out: dict[str, dict] = {}
    if toolset_all is not None:
        tasks = [(t, toolset_all) for t, _ in tasks]
    for t, toolset in tasks:
        if t["instruction"] in FORMAL:
            raise SystemExit(f"formal-set instruction in screening set: {t['id']}")
        for mem, labels in (("oracle_v2.1", oracle_labels), ("camera", camera_labels)):
            for s, (x, y) in STARTS.items():
                obs = {"instruction": t["instruction"], "known_labels": labels, "robot": {"x": x, "y": y}}
                msgs = [{"role": "system", "content": {"m1": SYSTEM, "m1n": SYSTEM_M1N, "m3": SYSTEM_M3}[toolset]},
                        {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}]
                key = json.dumps(msgs, ensure_ascii=False)
                if key in out:
                    out[key]["memory"].append(mem)
                else:
                    out[key] = {"id": f"{t['id']}|{s}", "task": t["id"], "toolset": toolset, "memory": [mem], "start": s,
                                "messages": msgs}
    return list(out.values())


def oracle_labels_v21(objects: Path) -> list[str]:
    from memory_versions import floor_filter
    keep, _ = floor_filter("v2.1")
    dump = json.loads(objects.read_text())
    return sorted({o["label"] for o in dump["objects"] if o["label"] not in STRUCTURE and keep(o)})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("objects", type=Path)
    ap.add_argument("camera_memory", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--toolset", choices=("m1", "m1n"), default=None,
                    help="v0 grid: every task with this toolset (v1 m1n set); --set v2: system prompt (default m1n)")
    ap.add_argument("--set", choices=("v2",), default=None, help="Gate 1 v2 (round 5): M3 dev set + relations_v2, m1n")
    a = ap.parse_args(argv)
    cam = json.loads(a.camera_memory.read_text())["params"]["labels"]
    if a.set == "v2":
        ts = a.toolset or "m1n"
        ps = build_v2(oracle_labels_v21(a.objects), cam, ts)
        status = (f"v2 {ts} {TOOLSET_VERSION[ts]} (M3 dev set + relations_v2; no v2.3 formal instruction)")
    else:
        ps = build(oracle_labels_v21(a.objects), cam, a.toolset)
        status = "v0 待審" if a.toolset is None else f"v1 {a.toolset} (v0 grid, {a.toolset} system prompt)"
    a.out.write_text(json.dumps({"status": status, "n_prompts": len(ps), "camera_memory": a.camera_memory.name,
                                 "prompts": ps}, ensure_ascii=False, indent=1) + "\n")
    print(len(ps), "prompts ->", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
