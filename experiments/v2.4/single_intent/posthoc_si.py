"""Single-intent mode, post-hoc analysis without any model (round 17 C.1, C.3, C.4; user request 2026-12-17).
事後分析 of existing logs (v2.3 formal round, 324 episodes; v2.4 night 1, 360 episodes). Simulator truth only through
the logged success flags (NTB-6). No model requests, no simulator.

C.1 For every episode the "single-intent choice" is what a program would drive to after one structured intent:
    the intent is read from the episode's first LLM turn (find: class = label, relation = near); the program takes
    the first result of that find, exactly as logged (same memory, toolset and pose as the episode). It is compared with
    the episode's final target (summary chosen_id). Every later turn is matched against simple rules:
      go_to  = go to the first result of the latest find         wait = the robot has not arrived when the turn starts
      done   = the robot has arrived when the turn starts         find (not first) / ask_user = no simple rule
    ("arrived" = an arrival at the current go_to target logged before the turn's request was sent; an arrival at a
    speculative target the LLM had not chosen does not count.)
C.3 Offline scoring of every distinct logged intent (task, label, near): rerun the existing find (Agent._find) on
    memory v2.1 (floor filter v2.1, the formal memory) from the task's start; correct = first result in the answer set
    (N/K tasks: answers; other tasks: an object of the target class on the robot's floor). An intent whose class is not
    a memory label is correct only if find reports it unknown and the task has no answer (none of these tasks).
C.4 Validity: for night-1 stages 3-8g (memory v2.1, toolset m1n, P2: the settings the intent would run with), compare
    the offline judgement of the episode's own intent with the driven result.

    /usr/bin/python3 experiments/v2.4/single_intent/posthoc_si.py OBJECTS_JSON RUNS_DIR --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import types
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
TASK_FILES = [ROOT / "experiments/nav2_agent/tasks_m1.json", ROOT / "experiments/tasks/tasks_nk.json"]


def tasks() -> dict:
    out = {}
    for f in TASK_FILES:
        d = json.loads(f.read_text())
        for t in (d["tasks"] if isinstance(d, dict) else d):
            out[t["id"]] = t
    return out


def episodes(runs: Path):
    pats = [("v23", "v23/rep*_L*_*/*/*/manifest.json", r"rep(\d+)_L([\d.]+)_(.+)"),
            ("night1", "v24_night1/rep*_stage*/*/*/manifest.json", r"rep(\d+)_stage(\w+)")]
    for src, pat, rx in pats:
        for man in sorted(runs.glob(pat)):
            run = man.parent
            if "_interrupted_" in str(run):
                continue
            m = re.match(rx, run.parent.parent.name)
            M = json.loads(man.read_text())
            cond = m.group(3) + " L" + m.group(2) if src == "v23" else "stage " + m.group(2)
            for f in sorted(run.glob("*_t*.jsonl")):
                ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
                if not ev or ev[-1].get("event") != "summary":
                    continue
                yield {"src": src, "cond": cond, "rep": int(m.group(1)), "toolset": M["agent"].get("toolset"),
                       "memory": (M.get("memory") or {}).get("version", "v1"), "task": f.name.rsplit("_t", 1)[0],
                       "ev": ev}


def analyse_episode(e: dict) -> dict:
    ev = e["ev"]
    s = ev[-1]
    dec = {x["turn"]: x for x in ev if x["event"] == "decision" and "turn" in x}
    arr = sorted((x["at"], x.get("target") or x.get("id")) for x in ev if x["event"] in ("arrival", "spec_arrival"))
    goals = sorted((x["at"], x["id"]) for x in ev if x["event"] == "goal")
    turns = [x for x in ev if x["event"] == "turn"]
    first = turns[0]["call"] if turns else None
    intent, si = None, None
    if first and first.get("tool") == "find":
        a = first.get("args") or {}
        intent = {"class": a.get("label"), "near": a.get("near")}
        objs = (turns[0].get("result") or {}).get("objects") or []
        si = objs[0]["id"] if objs else None
    rules = []
    last_find_first = None
    for k, t in enumerate(turns):
        c = t.get("call") or {}
        tool = c.get("tool")
        d = dec.get(t.get("turn"), {})
        ts = d.get("t_send", t["at"])
        cur = next((g for at, g in reversed(goals) if at <= ts), None)
        arrived = cur is not None and any(at <= ts and g == cur for at, g in arr)
        if tool == "find":
            ok = None if k > 0 else "intent"
            objs = (t.get("result") or {}).get("objects") or []
            last_find_first = objs[0]["id"] if objs else None
        elif tool == "go_to":
            ok = (c.get("args") or {}).get("id") == last_find_first
        elif tool == "wait":
            ok = not arrived
        elif tool == "done":
            ok = arrived
        else:
            ok = None
        rules.append({"tool": tool, "k": k, "reproduced": ok})
    return {"src": e["src"], "cond": e["cond"], "rep": e["rep"], "task": e["task"], "toolset": e["toolset"],
            "memory": e["memory"], "status": s["status"], "success": bool(s["success"]), "turns": len(turns),
            "first_tool": first and first.get("tool"), "intent": intent, "si_choice": si,
            "final": s.get("chosen_id"), "agree": si is not None and si == s.get("chosen_id"), "rules": rules}


def offline_judge(mem, T: dict, task: str, intent: dict, keep_floor) -> dict:
    from navagent.agent import Agent
    t = T[task]
    args = {"label": intent["class"]}
    if intent.get("near"):
        args["near"] = intent["near"]
    st = t["start"]
    res, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), args, (st["x"], st["y"]))
    if ids is None or not ids:
        return {"first": None, "correct": False, "find": res.get("error") or res.get("note") or "empty"}
    o = mem.get(ids[0])
    if t.get("answers"):
        ok = ids[0] in t["answers"]
    else:
        ok = o.label == t["target_class"]
    return {"first": ids[0], "correct": ok, "find": "ok"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("objects", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT / "experiments/v2.3/diag"))
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from memory_versions import floor_filter
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(a.objects, exclude_labels=STRUCTURE, include=keep)
    T = tasks()
    E = [analyse_episode(e) for e in episodes(a.runs)]
    out = {"note": "事後分析; no model requests; simulator truth only via logged success", "n": len(E)}
    # C.1 agreement
    for src in ("v23", "night1", "all"):
        R = [r for r in E if src == "all" or r["src"] == src]
        fin = [r for r in R if r["final"]]
        out[f"agree_{src}"] = {"n": len(R), "first_turn_find": sum(r["first_tool"] == "find" for r in R),
                               "with_final_target": len(fin), "agree": sum(r["agree"] for r in fin),
                               "rate": round(sum(r["agree"] for r in fin) / len(fin), 3) if fin else None}
    dis = Counter()
    for r in E:
        if r["final"] and not r["agree"]:
            dis[(r["src"], r["task"], r["cond"].split()[0] if r["src"] == "v23" else r["cond"], str(r["si_choice"]),
                 str(r["final"]), r["success"])] += 1
    out["disagreements"] = [{"src": k[0], "task": k[1], "cond": k[2], "si_choice": k[3], "final": k[4],
                             "success": k[5], "n": n} for k, n in sorted(dis.items(), key=lambda x: (-x[1], x[0]))]
    out["first_tool"] = dict(Counter(str(r["first_tool"]) for r in E))
    out["no_final_target"] = {f"{k[0]}|{k[1]}": n for k, n in Counter((r["task"], r["status"]) for r in E if not r["final"]).most_common()}
    # agreement by task and source
    bt = defaultdict(lambda: [0, 0])
    for r in E:
        if r["final"]:
            bt[f"{r['src']}|{r['task']}"][0] += r["agree"]
            bt[f"{r['src']}|{r['task']}"][1] += 1
    out["agree_by_task"] = {k: f"{a}/{n}" for k, (a, n) in sorted(bt.items())}
    # turn rules
    rr = defaultdict(lambda: [0, 0, 0])
    for r in E:
        for x in r["rules"]:
            key = "find (first: the intent)" if x["tool"] == "find" and x["k"] == 0 else (
                "find (later)" if x["tool"] == "find" else str(x["tool"]))
            rr[key][0] += 1
            if x["reproduced"] is True:
                rr[key][1] += 1
            elif x["reproduced"] is False:
                rr[key][2] += 1
    out["turn_rules"] = {k: {"turns": n, "reproduced": y, "not": no,
                             "rate": round(y / (y + no), 3) if y + no else None} for k, (n, y, no) in rr.items()}
    # C.3 offline scoring of distinct intents (memory v2.1, m1n find, from the task start)
    intents = Counter((r["task"], r["intent"]["class"], r["intent"].get("near")) for r in E if r["intent"])
    judged = {}
    for (task, cls, near), n in sorted(intents.items(), key=lambda x: (x[0][0], -x[1])):
        j = offline_judge(mem, T, task, {"class": cls, "near": near}, keep)
        judged[(task, cls, near)] = j
    out["offline_intents"] = [{"task": k[0], "class": k[1], "near": k[2], "episodes": intents[k], **v}
                              for k, v in judged.items()]
    # C.4 validity on night-1 stages 3-8g
    conf = Counter()
    for r in E:
        if r["src"] == "night1" and r["cond"].split()[1] in ("3", "4", "5", "6", "7", "8", "8g") and r["intent"]:
            j = judged[(r["task"], r["intent"]["class"], r["intent"].get("near"))]
            conf[(j["correct"], r["success"])] += 1
    out["validity_night1_stages3_8g"] = {f"offline={k[0]} driven={k[1]}": n for k, n in sorted(conf.items())}
    conf2 = Counter()
    for r in E:
        if r["intent"]:
            j = judged[(r["task"], r["intent"]["class"], r["intent"].get("near"))]
            conf2[(r["src"], j["correct"], r["success"])] += 1
    out["validity_all"] = {f"{k[0]} offline={k[1]} driven={k[2]}": n for k, n in sorted(conf2.items())}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k not in ("disagreements", "offline_intents")}, ensure_ascii=False,
                     indent=1))
    print("disagreements:")
    for d in out["disagreements"][:40]:
        print(" ", d)
    print("offline intents:")
    for d in out["offline_intents"]:
        print(" ", d)


if __name__ == "__main__":
    main()
