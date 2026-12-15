"""Robot-body contact events from the simulator (user decision 2026-12-14 round 4, item 7; PROPOSAL_v2.3 §g).
Prepared, NOT enabled: the simulator writes events only with navagent_sim.py --contacts, which needs a simulator
restart (to be approved together with the sensing fix, item A). Simulator truth: evaluation only, never shown to the
agent (NTB-6). Stdlib.

io/contacts.jsonl, one line per event written by the simulator:
  {"sim_t", "type": "found"|"lost", "body": <robot prim>, "other": <prim path>, "impulse": <N s, sum over points>,
   "points": n, "min_separation": <m>}
  and, from round 10 (2026-12-15, logging only), when a pair is lost, one line aggregated over its CONTACT_PERSIST
  steps: {"sim_t", "type": "pair", "body", "other", "t_found", "t_lost", "max_impulse": <N s, largest per-step sum>,
  "min_separation": <m>, "persist_steps": n}. summary() counts only found / lost for its older keys; from round 11
  it adds "episode_class" (episode_class() below).
io/contacts_census.json, written once at start: which objects.json prims carry a collider (a body without collider
cannot be touched: the robot drives through it).
"""
from __future__ import annotations

import json
from pathlib import Path

IGNORE_SUBSTR = ("/World/Nova_Carter_ROS_",)   # the robot's own links (self-contacts are disabled anyway)


def read_events(path: Path, t0: float, t1: float) -> list[dict]:
    """Events with t0 <= sim_t <= t1 (an episode's sim-time window). Missing file: []."""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue                           # a line being written
        if t0 <= e.get("sim_t", -1) <= t1 and not any(s in e.get("other", "") for s in IGNORE_SUBSTR):
            out.append(e)
    return out


def episode_class(events: list[dict]) -> str:
    """Contact-episode definition (user decision 2026-12-15 round 11, item 3; CONDITIONS.md "Contact logging"):
    "contact" if any pair line has max_impulse > 0 or min_separation <= 0; else "near" if there is any contact event;
    else "none". A pair still open at the end of the window has no pair line yet: it counts as "near" here, and
    summary()["open_at_end"] lists it."""
    pairs = [e for e in events if e.get("type") == "pair"]
    if any(e.get("max_impulse", 0.0) > 0 or e.get("min_separation", 1.0) <= 0 for e in pairs):
        return "contact"
    return "near" if events else "none"


def summary(events: list[dict]) -> dict:
    """Per episode: contact events (found), distinct objects touched, total and max impulse, contact time."""
    found = [e for e in events if e["type"] == "found"]
    open_t: dict[str, float] = {}
    dur = 0.0
    for e in sorted(events, key=lambda e: e["sim_t"]):
        if e["type"] == "found":
            open_t.setdefault(e["other"], e["sim_t"])
        elif e["type"] == "lost" and e["other"] in open_t:
            dur += e["sim_t"] - open_t.pop(e["other"])
    if open_t and events:
        end = max(e["sim_t"] for e in events)
        dur += sum(end - t for t in open_t.values())
    return {"contact_events": len(found), "objects": sorted({e["other"] for e in found}),
            "impulse_sum": round(sum(e.get("impulse", 0.0) for e in events), 4),
            "impulse_max": round(max((e.get("impulse", 0.0) for e in events), default=0.0), 4),
            "contact_s": round(dur, 2), "open_at_end": sorted(open_t), "episode_class": episode_class(events)}
