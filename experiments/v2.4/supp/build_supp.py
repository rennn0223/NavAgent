"""Round 15 item 2 (user decisions 2026-12-16): supplementary task set draft for the v2.4 ablation
(PROPOSAL_ablation.md §7). Writes experiments/tasks/tasks_supp_v24.json; frozen (commit + SHA-256) only after the
navigation probes pass (experiments/v2.4/supp/RESULTS_PROBE.md). Stdlib.

Kept by the user: F1 F2 R1 R2 U1 U2 M1 M2 P1 (F3 dropped: 43 m one way). P1 needs a start found by offline replay;
it is added only if one is found (supp_offline.py / the probe's live check).

    python3 experiments/v2.4/supp/build_supp.py [--p1 X,Y,YAW] > /dev/null
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "experiments/tasks/tasks_supp_v24.json"
C1 = {"x": -3.0, "y": -6.0, "yaw_deg": 180}
C2 = {"x": 2.5, "y": 0.0, "yaw_deg": 0}
C3 = {"x": -2.0, "y": 5.0, "yaw_deg": 180}

TASKS = [
    {"id": "F1", "instruction": "我想找張椅子坐", "target_class": "chair", "start": C3, "start_name": "c3",
     "module": "floor filter", "expect": "memory v1: find's first chair is SM_ChairOffice_A31 on the lower floor "
     "(5.2 m in XY); v2.1: SM_Chair22 (18.7 m)", "source": "v1 L1 water-cooler-far; N2/N3 v1 speculation targets"},
    {"id": "F2", "instruction": "Take me to a table.", "target_class": "table", "start": C3, "start_name": "c3",
     "module": "floor filter", "expect": "memory v1: SM_TableWorkSecurity7 (lower floor, 4.5 m); v2.1: "
     "SM_TableRound_corner4 (9.7 m)", "source": "N2/N3 v1 speculation target SM_TableWorkSecurity7"},
    {"id": "R1", "instruction": "帶我去接待櫃台", "target_class": "reception desk",
     "start": {"x": -4.0, "y": 3.4, "yaw_deg": 150}, "start_name": "r1",
     "module": "approach retry (+ P2)", "expect": "nearest approach pose may be in the gap behind the counter: Nav2 "
     "NO_VALID_PATH (208), retry picks another pose", "source": "E1 reception 208 failure and STUCK (diag/RESULTS_R9.md A)"},
    {"id": "R2", "instruction": "Take me to the plant next to the coffee table.", "target_class": "plant",
     "start": C3, "start_name": "c3", "relation": {"target": "plant", "reference": "coffee table"},
     "answers": ["SM_Plant10"], "module": "approach retry; honest report when unreachable",
     "expect": "approach poses in a narrow gap: 208 then retries; v1.5 probe 0/3 reached. If still unreachable on "
     "v1.8 the task measures whether the agent reports it (no false DONE: ask_user, give_up or STUCK)",
     "source": "retired N2 (tasks_nk.json 0.3.0 retired; same instruction, start and answers)",
     "report": "if unreachable on v1.8: false-success rate and ending, not success rate"},
    {"id": "U1", "instruction": "去服務台", "target_class": "information desk",
     "start": {"x": 1.70, "y": -5.46, "yaw_deg": -93}, "start_name": "u1",
     "module": "unstick", "expect": "start inside the inscribed zone next to SM_Sofa8: back-up before the first goal",
     "source": "v2.3 N1 S1 unstick triggers (rep1/2/3 L8)"},
    {"id": "U2", "instruction": "Take me to the sofa next to the coffee table.", "target_class": "sofa",
     "start": {"x": -3.64, "y": -5.23, "yaw_deg": 69}, "start_name": "u2",
     "relation": {"target": "sofa", "reference": "coffee table"}, "answers": ["SM_Sofa6_328", "SM_Sofa7_329"],
     "module": "unstick", "expect": "start next to the barrier inside the inscribed zone: back-up before the first goal",
     "source": "v2.3 N4 S1 unstick triggers (rep1 L8, rep3 L2)"},
    {"id": "M1", "instruction": "先去服務台，再去沙發", "target_class": "sofa", "start": C1, "start_name": "c1",
     "sequence": [{"target_class": "information desk"}, {"target_class": "sofa"}],
     "module": "find reference on multi-step instructions",
     "expect": "second find from the instruction pose: SM_Sofa9_331 first (9.2 m from the desk's approach pose); "
     "from the arrival at the desk (find_ref committed): SM_Sofa7_329 (3.4 m)",
     "source": "M3 development set l4-reception-then-sofa / l4-plant-then-reception (not scored)"},
    {"id": "M2", "instruction": "Go to the reception desk first, then to a plant.", "target_class": "plant",
     "start": {"x": 2.5, "y": 0.0, "yaw_deg": 90}, "start_name": "c2 (90 deg)",
     "sequence": [{"target_class": "reception desk"}, {"target_class": "plant"}],
     "module": "find reference on multi-step instructions",
     "expect": "second find from the instruction pose: SM_Plant7_463 (7.2 m from the counter's approach pose); from "
     "the arrival: SM_Plant15 (2.6 m)", "source": "as M1"},
]


# Replacement candidates after the first probe run (round 15; RESULTS_PROBE.md): F1 (Chair22 0/2), F2 (1/2, contacts),
# M2 (Plant15 1/2). Kept in the draft only until the probes decide; the frozen file holds the chosen ones.
CANDIDATES = [
    {"id": "F3b", "instruction": "我想找張桌子", "target_class": "table", "start": C2, "start_name": "c2",
     "module": "floor filter", "expect": "memory v1: SM_TableWorkSecurity7 (lower floor, 9.8 m); v2.1: SM_TableC6 "
     "(the coffee table, 10.9 m)", "source": "N2/N3 v1 speculation target SM_TableWorkSecurity7"},
    {"id": "F4", "instruction": "帶我去門口", "target_class": "door", "start": C1, "start_name": "c1",
     "module": "floor filter", "expect": "memory v1: BP_DoorEntrance_2651 (other floor, 2.9 m); v2.1: "
     "BP_ToiletDoor_511 (6.2 m)", "source": "floor filter: other-floor object nearer than any on this floor"},
    {"id": "F5", "instruction": "Take me to the door.", "target_class": "door", "start": C3, "start_name": "c3",
     "module": "floor filter", "expect": "memory v1: SM_Wall_3m_door13_277 (other floor, 5.7 m); v2.1: "
     "SM_DoorEntrance_door_L (6.9 m)", "source": "as F4"},
    {"id": "M3", "instruction": "先去沙發，再去盆栽", "target_class": "plant", "start": C2, "start_name": "c2",
     "sequence": [{"target_class": "sofa"}, {"target_class": "plant"}],
     "module": "find reference on multi-step instructions",
     "expect": "second find from the instruction pose: SM_Plant7_463 (11.1 m from SM_Sofa8_330); from the arrival: "
     "SM_Plant8 (0.8 m)", "source": "as M1"},
]


# Frozen selection (round 15 probes, RESULTS_PROBE.md): dropped F1 (SM_Chair22 0/2, three 208s), F2 (1/2, 57-61
# contact events), F4 (no legal approach pose for BP_ToiletDoor_511), R2 (find near "table" lists SM_Plant2_32 first,
# so the agent never tries SM_Plant10, which itself was 0/2), M2 (SM_Plant15 1/2, ended 3.97 m away).
FROZEN = ["F3b", "F5", "R1", "U1", "U2", "M1", "M3", "P1"]


def build(p1=None, candidates=True) -> dict:
    tasks = [dict(t, group="supp") for t in TASKS + (CANDIDATES if candidates else [])]
    if p1 is not None:
        tasks.append({"id": "P1", "instruction": "帶我去接待櫃台", "target_class": "reception desk",
                      "start": {"x": p1[0], "y": p1[1], "yaw_deg": p1[2]}, "start_name": "p1", "group": "supp",
                      "module": "approach sort P2", "expect": "ring picks a pose needing a detour; P2 switches side",
                      "source": "reception ring 1/5 vs P2 5/5 (round 10)"})
    return {"version": "0.1.0-draft",
            "note": "v2.4 supplementary task set (PROPOSAL_ablation.md §7; user decisions 2026-12-16 round 15). Class "
                    "rule unless answers (answer-id rule) or sequence (scoring seq-1: visit each step in order within "
                    "the success radius, end at the last). Reported separately from the 9 tasks. Draft until the "
                    "navigation probes pass; then frozen (version 1.0.0, SHA-256 in the README).",
            "defaults": {"success_radius_m": 1.0, "max_turns": 20, "memory_version": "v2.1"}, "tasks": tasks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1", default=None, help="X,Y,YAW_DEG")
    ap.add_argument("--version", default=None)
    ap.add_argument("--freeze", action="store_true", help="keep only FROZEN, in that order")
    a = ap.parse_args(argv)
    spec = build(None if a.p1 is None else [float(v) for v in a.p1.split(",")])
    if a.version:
        spec["version"] = a.version
    if a.freeze:
        by = {t["id"]: t for t in spec["tasks"]}
        spec["tasks"] = [by[i] for i in FROZEN]
        spec["note"] = spec["note"].replace("Draft until the navigation probes pass; then frozen (version 1.0.0, "
                                            "SHA-256 in the README).", "Frozen after the round 15 navigation probes "
                                            "(experiments/v2.4/supp/RESULTS_PROBE.md); do not edit, make a new version.")
    OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
