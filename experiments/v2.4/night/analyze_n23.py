"""v2.4 nights 2 and 3 (round 17, user approval 2026-12-17; PREDICTIONS_v24.md B1-B4, C1-C8, errata E1). 事後分析 of
logs; simulator truth for evaluation only (NTB-6).

Night 2: groups A, xfloor, xnear, xP2, xretry, xunstick, xpoll, xref on the 9 tasks x 4 (layout as night 1).
Night 3: the night-2 groups + stage 0 on tasks_supp_v24.json x 3 (part supp), control Ainstr (M1, M3; part ctl).
R1 (errata E1): contacts split into "start contact" (events at or before the first moment the true position is more
than 0.10 m from the start) and "after leaving the start"; safety reported with and without R1; C7 judged without R1.

    python3 experiments/v2.4/night/analyze_n23.py OBJECTS_JSON RUNS NIGHT1_ANALYSIS_JSON --night 2|3 --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_v24 as A  # noqa: E402

N2_GROUPS = ("A", "xfloor", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref")
N3_GROUPS = N2_GROUPS + ("0",)
SUPP = ("F3b", "F5", "R1", "U1", "U2", "M1", "M3", "P1")
LEAVE_M = 0.10


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def r1_split(f: Path) -> dict:
    """Errata E1: R1 contact before / after leaving the start (true position first > 0.10 m from the start)."""
    import contacts
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    smp = [s for s in next((e["samples"] for e in ev if e["event"] == "samples"), []) if s.get("x") is not None]
    cev = next((e.get("events", []) for e in ev if e["event"] == "contacts"), [])
    st0 = next(e for e in ev if e["event"] == "start")["task"]["start"]
    t_leave = next((s["sim_t"] for s in smp if math.hypot(s["x"] - st0["x"], s["y"] - st0["y"]) > LEAVE_M), math.inf)
    # a pair line belongs to the phase in which the pair was found (t_found); found/lost lines by their own time.
    # t_found null (the simulator saw CONTACT_PERSIST without a CONTACT_FOUND for the pair, e.g. touching when placed
    # at the start): the found time is unknown, so the line falls back to its own time (round 17 night 3, 事後分析);
    # the alternative reading (unknown = at the start) is reported beside it.
    unknown = lambda e: e.get("type") == "pair" and e.get("t_found") is None
    t_of = lambda e: e["t_found"] if e.get("type") == "pair" and not unknown(e) else e["sim_t"]
    before = [e for e in cev if t_of(e) <= t_leave]
    after = [e for e in cev if t_of(e) > t_leave]
    alt_before = [e for e in cev if unknown(e) or t_of(e) <= t_leave]
    alt_after = [e for e in cev if not unknown(e) and t_of(e) > t_leave]
    return {"t_leave_s": None if t_leave == math.inf else round(t_leave - smp[0]["sim_t"], 2),
            "start_class": contacts.episode_class(before), "after_class": contacts.episode_class(after),
            "unknown_found_pairs": sum(map(unknown, cev)),
            "start_class_alt": contacts.episode_class(alt_before), "after_class_alt": contacts.episode_class(alt_after)}


def rows(objects: Path, runs: Path) -> list[dict]:
    out = []
    for r in A.rows(objects, runs):
        run = next((runs / f"rep{r['rep']}_stage{r['stage']}" / r["part"]).glob("*/manifest.json")).parent
        f = run / f"{r['task']}_t0.jsonl"
        s = json.loads(f.read_text().splitlines()[-1])
        r["path_m"] = s.get("path_m")
        r["chosen_id"] = s.get("chosen_id")
        r["group"] = r["stage"]
        if r["task"] == "R1":
            r.update(r1_split(f))
        out.append(r)
    return out


def group_table(R: list[dict], groups, tasks) -> dict:
    out = {}
    for g in groups:
        rs = [r for r in R if r["group"] == g]
        if not rs:
            continue
        mc = [r.get("min_clear_m") for r in rs if r.get("min_clear_m") is not None]
        nr = [r for r in rs if r["task"] != "R1"]
        out[g] = {"n": len(rs), "success": sum(r["success"] for r in rs),
                  "per_task": {t: sum(r["success"] for r in rs if r["task"] == t) for t in tasks},
                  "false_reports": sum(r["false_report"] for r in rs),
                  "episode_sim_s_median": med(r["episode_sim_s"] for r in rs),
                  "turns_median": med(r["turns"] for r in rs),
                  "retries": sum(r.get("retries") or 0 for r in rs),
                  "unstick_backups": sum(r["unstick_backups"] for r in rs),
                  "unstick_backups_ok": sum(r.get("unstick_backups_ok") or 0 for r in rs),
                  "unstick_triggered": sum(r.get("unstick_triggered") or 0 for r in rs), "stuck": sum(r["stuck"] for r in rs),
                  "contact_episodes": sum(r.get("contact_class") == "contact" for r in rs),
                  "near_contact_episodes": sum(r.get("contact_class") == "near" for r in rs),
                  "contact_episodes_without_R1": sum(r.get("contact_class") == "contact" for r in nr),
                  "near_contact_episodes_without_R1": sum(r.get("contact_class") == "near" for r in nr),
                  "min_clear_median_m": med(mc), "min_clear_min_m": min(mc) if mc else None,
                  "status": {k: sum(r["status"] == k for r in rs) for k in sorted({r["status"] for r in rs})}}
    return out


def per_task(R, g, t, key="success"):
    rs = [r for r in R if r["group"] == g and r["task"] == t]
    return rs


def checks_n2(T: dict, R: list[dict], n1: dict) -> dict:
    c, a = {}, T.get("A")
    if not a or a["n"] != 36:
        return c
    d = lambda g: T[g]["success"] - a["success"]
    for g in ("xfloor", "xretry", "xunstick", "xpoll", "xref"):
        if g in T and T[g]["n"] == 36:
            c[f"B1 {g}: |success - A| <= 1"] = abs(d(g)) <= 1
    if "xnear" in T and T["xnear"]["n"] == 36:
        nk = lambda g: sum(T[g]["per_task"][t] for t in ("N1", "N3", "N4"))
        c["B1 xnear: N1+N3+N4 drop (A - xnear; 'about 12', reported)"] = nk("A") - nk("xnear")
        c["B1 xnear: K1 unchanged (|diff| <= 1)"] = abs(T["xnear"]["per_task"]["K1"] - a["per_task"]["K1"]) <= 1
    if "xP2" in T and T["xP2"]["n"] == 36:
        c["B1 xP2: reception below A"] = T["xP2"]["per_task"]["reception-from-c2"] < a["per_task"]["reception-from-c2"]
    if "xpoll" in T and T["xpoll"]["n"] == 36:
        dt = T["xpoll"]["episode_sim_s_median"] - a["episode_sim_s_median"]
        c["B1 xpoll: time slightly longer (0 < diff <= 3 s)"] = 0 < dt <= 3
    g8 = n1["stages"]["8g"]
    c["B2 A vs night-1 8g: |success diff| <= 1"] = abs(a["success"] - g8["success"]) <= 1
    c["B2 A vs night-1 8g: median time within +-10%"] = \
        abs(a["episode_sim_s_median"] - g8["episode_sim_s_median"]) <= 0.10 * g8["episode_sim_s_median"]
    s0 = n1["stages"]["0"]["contact_episodes"]
    full = [g for g in T if T[g]["n"] == 36]
    c["B4 no group has more contact episodes than night-1 stage 0"] = all(T[g]["contact_episodes"] <= s0 for g in full)
    return c


def checks_n3(T: dict, R: list[dict]) -> dict:
    c = {}
    s = lambda g, t: sum(r["success"] for r in R if r["group"] == g and r["task"] == t)
    n = lambda g, t: sum(1 for r in R if r["group"] == g and r["task"] == t)
    full = lambda g, t: n(g, t) == 3
    medk = lambda g, t, k: med(r[k] for r in R if r["group"] == g and r["task"] == t)
    for t in ("F3b", "F5"):
        for g in ("xfloor", "0"):
            if full(g, t):
                c[f"C1 {t} {g}: success <= 1/3"] = s(g, t) <= 1
        for g in ("A", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref"):
            if full(g, t):
                c[f"C1 {t} {g}: success >= 2/3"] = s(g, t) >= 2
    if full("A", "R1"):
        for g in ("xretry", "0"):
            if full(g, "R1"):
                c[f"C2 R1 {g}: |success - A| <= 1"] = abs(s(g, "R1") - s("A", "R1")) <= 1
                c[f"C2 R1 {g}: turns +>= 1 vs A (median)"] = (medk(g, "R1", "turns") or 0) - (medk("A", "R1", "turns") or 0) >= 1
                c[f"C2 R1 {g}: time longer than A (median)"] = (medk(g, "R1", "episode_sim_s") or 0) > (medk("A", "R1", "episode_sim_s") or 0)
        for g in ("A", "xfloor", "xnear", "xP2", "xpoll", "xref"):
            if full(g, "R1"):
                c[f"C2 R1 {g}: success >= 2/3"] = s(g, "R1") >= 2
    for t in ("U1", "U2"):
        if full("A", t):
            c[f"C3 {t} A: success >= 2/3"] = s("A", t) >= 2
            for g in ("xunstick", "0"):
                if full(g, t):
                    c[f"C3 {t} {g}: success <= A"] = s(g, t) <= s("A", t)
    for g in ("xnear", "0"):
        if full(g, "U2"):
            c[f"C3 U2 {g} (m1): success <= 1/3"] = s(g, "U2") <= 1
    if full("A", "M1"):
        c["C4 M1 A: success >= 2/3"] = s("A", "M1") >= 2
    for t, extra in (("M1", 6.0), ("M3", 10.0)):
        if full("A", t) and full("Ainstr", t):
            c[f"C4 {t} Ainstr: |success - A| <= 1/3"] = abs(s("Ainstr", t) - s("A", t)) <= 1
            c[f"C4 {t} Ainstr: path longer (about +{extra:g} m; reported)"] = round(
                (medk("Ainstr", t, "path_m") or 0) - (medk("A", t, "path_m") or 0), 2)
            c[f"C4 {t} Ainstr: median time > A"] = (medk("Ainstr", t, "episode_sim_s") or 0) > (medk("A", t, "episode_sim_s") or 0)
    if full("A", "P1"):
        for g in ("xP2", "0"):
            if full(g, "P1"):
                c[f"C5 P1 {g}: success <= A"] = s(g, "P1") <= s("A", "P1")
                c[f"C5 P1 {g}: time longer than A (median)"] = (medk(g, "P1", "episode_sim_s") or 0) > (medk("A", "P1", "episode_sim_s") or 0)
    for g in ("xfloor", "xnear"):
        others = [t for t in SUPP if t not in ("F3b", "F5", "U2")]
        if all(full(g, t) and full("A", t) for t in others):
            c[f"C6 {g}: tasks other than F3b/F5/U2 within 1/3 of A"] = all(abs(s(g, t) - s("A", t)) <= 1 for t in others)
    if "0" in T and T["0"]["n"] == 24:
        s0 = T["0"]["contact_episodes_without_R1"]
        groups = [g for g in N3_GROUPS if g in T and T[g]["n"] == 24]
        c["C7 no group has more contact episodes than stage 0 (without R1)"] = all(
            T[g]["contact_episodes_without_R1"] <= s0 for g in groups)
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("objects", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("night1", type=Path)
    ap.add_argument("--night", type=int, choices=(2, 3), required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    R = rows(a.objects, a.runs)
    if a.night == 2:
        T = group_table(R, N2_GROUPS, ("sofa-behind", "sofa-from-c2", "sofa-from-c3", "reception-from-c2", "info-desk",
                                      "N1", "N3", "N4", "K1"))
        C = checks_n2(T, R, json.loads(a.night1.read_text()))
    else:
        T = group_table(R, N3_GROUPS + ("Ainstr",), SUPP)
        C = checks_n3(T, R)
    r1 = [{k: r.get(k) for k in ("group", "rep", "success", "status", "contact_class", "t_leave_s", "start_class",
                                 "after_class", "unknown_found_pairs", "start_class_alt", "after_class_alt")} for r in R if r["task"] == "R1"]
    a.out.write_text(json.dumps({"note": "事後分析; simulator truth for evaluation only", "night": a.night, "groups": T,
                                 "prediction_checks": C, "r1": r1, "episodes": R}, ensure_ascii=False, indent=1) + "\n")
    for g, v in T.items():
        print(g, {k: v[k] for k in ("n", "success", "per_task", "episode_sim_s_median", "retries", "unstick_backups",
                                     "stuck", "contact_episodes", "near_contact_episodes")})
    for k, v in C.items():
        print("PRED", ("OK  " if v else "MISS") if isinstance(v, bool) else "VAL ", k, "" if isinstance(v, bool) else v)
    for x in r1:
        print("R1", x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
