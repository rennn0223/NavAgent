"""Tests for the v2 core (SPEC Part IV). Fake LLM and fake navigation only: no ROS 2, no model service."""
from __future__ import annotations

import json
import math
import re
import struct
import tempfile
import threading
import time
import unittest
import zlib
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from navagent.agent import RESULT_FORMAT, TOOLS_M3, Agent, ContractError, parse_reply
from navagent.goals import BODY_OFFSET, STANDOFF, GoalError, GoalValidator, Pose
from navagent.llm import ChatClient, LLMError
from navagent.mapping import LiveMemory, ObjectMap, score_memory
from navagent.explore import Coverage
from navagent.memory import MemoryObject, SemanticMemory, check_memory_condition
from navagent.occupancy import FREE, OCCUPIED, UNKNOWN, Grid, same_map
from navagent.vlm_detector import parse_boxes, parse_label
from navagent import seq_baseline as sb
from navagent.stuck import ProximityArrival, StuckDetector
from navagent import health

PKG = Path(__file__).resolve().parents[1] / "navagent"


def open_room(w=100, h=100, res=0.1, walls=()):
    """10 m x 10 m free room with a 1-cell wall border and optional occupied boxes (x0, y0, x1, y1)."""
    data = [FREE] * (w * h)
    for r in range(h):
        for c in range(w):
            x, y = (c + 0.5) * res, (r + 0.5) * res
            if r in (0, h - 1) or c in (0, w - 1) or any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in walls):
                data[r * w + c] = OCCUPIED
    return Grid(w, h, res, (0.0, 0.0), data)


SOFA = MemoryObject("sofa_1", "sofa", (6.0, 6.0, 7.0, 6.5))
SOFA_FAR = MemoryObject("sofa_2", "sofa", (1.0, 8.0, 2.0, 8.5))
DESK = MemoryObject("desk_1", "desk", (2.0, 2.0, 3.0, 3.0))


class FakeNav:
    def __init__(self, pose=(5.0, 5.0, 0.0), result="succeeded"):
        self._pose, self.result, self.state, self.goals, self.cancels = pose, result, "idle", [], 0

    def navigate(self, pose):
        self.goals.append(pose)
        self.state = "active"

    def wait_result(self, timeout_s):
        self.state = self.result
        if self.result == "succeeded":
            g = self.goals[-1]
            self._pose = (g.x, g.y, g.yaw)
        return self.state

    def nav_state(self):
        return self.state

    def pose(self):
        return self._pose

    def cancel(self):
        self.cancels += 1


class FakeLLM:
    """Replies from a script; records the navigation state at the moment of each call."""

    def __init__(self, replies, nav=None):
        self.replies, self.nav, self.calls, self.states = list(replies), nav, [], []

    def chat(self, messages):
        self.calls.append(messages)
        self.states.append(self.nav.nav_state() if self.nav else None)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return (r if isinstance(r, str) else json.dumps(r)), {"latency_s": 0.0}

    def manifest(self):
        return {"fake": True}


def call(tool, **args):
    return {"tool": tool, "args": args, "note": "test"}


def make_agent(replies, nav=None, objects=(SOFA, SOFA_FAR, DESK), grid=None, log=None):
    nav = nav or FakeNav()
    llm = FakeLLM(replies, nav)
    events = []
    agent = Agent(llm, SemanticMemory(list(objects), "test"), GoalValidator(grid or open_room()), nav,
                  log=log or (lambda e, **d: events.append((e, d))))
    return agent, nav, llm, events


class ContractTests(unittest.TestCase):
    def test_no_motion_tool_exists(self):
        """NTB-1: the LLM cannot ask for velocities or raw motion."""
        for tool in ("cmd_vel", "move", "set_velocity", "drive", "go_to_point"):
            with self.assertRaises(ContractError):
                parse_reply(json.dumps(call(tool, x=1)))

    def test_required_args_and_note_limit(self):
        with self.assertRaises(ContractError):
            parse_reply(json.dumps(call("go_to")))
        with self.assertRaises(ContractError):
            parse_reply(json.dumps({"tool": "wait", "args": {}, "note": "x" * 501}))
        with self.assertRaises(ContractError):
            parse_reply('{"tool": "wait", "args": {}, "note": NaN}')
        self.assertEqual(parse_reply(json.dumps(call("wait")))["tool"], "wait")

    def test_three_contract_errors_end_episode(self):
        agent, nav, _, _ = make_agent(["nope", "{}", '{"tool": "fly"}'])
        self.assertEqual(agent.run("go to the sofa")["status"], "CONTRACT_ERROR")
        self.assertEqual(nav.goals, [])

    def test_llm_error_ends_episode(self):
        agent, _, _, _ = make_agent([LLMError("PROVIDER_ERROR")])
        self.assertEqual(agent.run("go to the sofa")["status"], "LLM_ERROR")


class GoalTests(unittest.TestCase):
    def test_approach_is_clear_near_and_facing(self):
        """NTB-2: the stopping pose is free with clearance, within STANDOFF, and faces the object."""
        v = GoalValidator(open_room())
        p = v.approach(SOFA, (5.0, 5.0))
        d = SOFA.dist(p.x, p.y)
        self.assertGreaterEqual(d, STANDOFF[0])
        self.assertLessEqual(d, STANDOFF[1])
        self.assertTrue(v.pose_ok(p.x, p.y, p.yaw))
        nx, ny = min(max(p.x, 6.0), 7.0), min(max(p.y, 6.0), 6.5)
        self.assertAlmostEqual(p.yaw, math.atan2(ny - p.y, nx - p.x), places=3)

    def test_approach_respects_body_behind_base_link(self):
        """NTB-2: Carter's body is behind base_link; a pose whose body would overlap a wall is rejected."""
        grid = open_room(walls=[(0, 0, 10, 5.45)])  # wall just below the sofa's approach band
        v = GoalValidator(grid)
        p = v.approach(SOFA, (5.0, 7.0))
        bx, by = p.x - BODY_OFFSET * math.cos(p.yaw), p.y - BODY_OFFSET * math.sin(p.yaw)
        self.assertTrue(grid.is_clear(bx, by, 0.35))

    def test_no_approach_when_boxed_in(self):
        grid = open_room(walls=[(5.0, 5.0, 8.0, 7.5)])
        with self.assertRaises(GoalError) as cm:
            GoalValidator(grid).approach(SOFA, (2.0, 2.0))
        self.assertEqual(cm.exception.code, "NO_APPROACH")

    def test_excluded_pose_gives_a_different_one(self):
        v = GoalValidator(open_room())
        p1 = v.approach(SOFA, (5.0, 5.0))
        p2 = v.approach(SOFA, (5.0, 5.0), exclude=[p1])
        self.assertGreaterEqual(math.hypot(p2.x - p1.x, p2.y - p1.y), 0.5)

    def test_check_point(self):
        v = GoalValidator(open_room(walls=[(4, 4, 6, 6)]))
        for (x, y), code in [((50, 5), "OUTSIDE_MAP"), ((5, 5), "NOT_FREE"), ((float("nan"), 1), "NOT_FINITE")]:
            with self.assertRaises(GoalError) as cm:
                v.check_point(x, y, 0.0)
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(v.check_point(2.0, 2.0, 0.0), Pose(2.0, 2.0, 0.0))


class AgentTests(unittest.TestCase):
    def test_happy_path_drives_to_validated_pose(self):
        agent, nav, _, _ = make_agent([call("find", label="sofa"), call("go_to", id="sofa_1"), call("wait"),
                                       call("done", id="sofa_1")])
        out = agent.run("去沙發")
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(len(nav.goals), 1)
        self.assertTrue(GoalValidator(open_room()).pose_ok(nav.goals[0].x, nav.goals[0].y, nav.goals[0].yaw))

    def test_llm_is_called_while_the_robot_drives(self):
        """NTB-3: go_to returns at once; the next LLM call happens with the drive still active."""
        agent, nav, llm, _ = make_agent([call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")])
        agent.run("go to the sofa")
        self.assertEqual(llm.states[1], "active")

    def test_find_sorts_by_distance_and_rejects_unknown_labels(self):
        agent, _, llm, events = make_agent([call("find", label="sofa"), call("find", label="kitchen"),
                                            call("give_up", reason="x")])
        agent.run("x")
        turns = [d for e, d in events if e == "turn"]   # B-2 adds "decision" events between turns
        first, second = turns[0]["result"], turns[1]["result"]
        self.assertEqual([o["id"] for o in first["objects"]], ["sofa_1", "sofa_2"])
        self.assertEqual(second["error"], "UNKNOWN_LABEL")

    def test_unknown_id_is_not_sent(self):
        """NTB-2, rule 5: an invented id never reaches Nav2."""
        agent, nav, _, events = make_agent([call("go_to", id="sofa_99"), call("give_up", reason="x")])
        agent.run("x")
        self.assertEqual(nav.goals, [])
        self.assertEqual(events[0][1]["result"]["error"], "UNKNOWN_ID")

    def test_done_far_from_object_is_rejected(self):
        agent, _, _, events = make_agent([call("done", id="sofa_2"), call("give_up", reason="x")])
        self.assertEqual(agent.run("x")["status"], "GAVE_UP")
        self.assertEqual(events[0][1]["result"]["error"], "NOT_THERE")

    def test_retry_after_failure_uses_another_pose(self):
        nav = FakeNav(result="failed")
        agent, nav, _, _ = make_agent([call("go_to", id="sofa_1"), call("wait"), call("go_to", id="sofa_1"),
                                       call("give_up", reason="x")], nav=nav)
        agent.run("x")
        a, b = nav.goals
        self.assertGreaterEqual(math.hypot(a.x - b.x, a.y - b.y), 0.5)

    def test_terminal_tools_cancel_navigation(self):
        agent, nav, _, _ = make_agent([call("go_to", id="sofa_1"), call("ask_user", question="哪一張？")])
        self.assertEqual(agent.run("x")["status"], "ASKED")
        self.assertEqual(nav.cancels, 1)

    def test_max_turns(self):
        agent, nav, _, _ = make_agent([call("find", label="sofa")] * 20)
        self.assertEqual(agent.run("x")["status"], "MAX_TURNS")


class MemoryAndGridTests(unittest.TestCase):
    def test_sim_dump_excludes_structure(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "objects.json"
            p.write_text(json.dumps({"objects": [{"id": "a", "label": "sofa", "box": [0, 0, 1, 1]},
                                                 {"id": "w", "label": "wall", "box": [0, 0, 1, 1]}]}))
            m = SemanticMemory.from_sim_dump(p, exclude_labels={"wall"})
        self.assertEqual(m.labels(), ["sofa"])
        self.assertEqual(m.source, "oracle")

    def test_map_yaml_rows_are_flipped(self):
        """Image row 0 is the top of the map: a black top-left pixel is occupied at high y."""
        w, h = 3, 2
        raw = b"".join(b"\x00" + bytes(row) for row in ([0, 254, 254], [254, 254, 254]))
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "m.png").write_bytes(png)
            (Path(d) / "m.yaml").write_text("image: m.png\nresolution: 1.0\norigin: [0.0, 0.0, 0.0]\nnegate: 0\n"
                                            "occupied_thresh: 0.65\nfree_thresh: 0.196\n")
            g = Grid.from_map_yaml(Path(d) / "m.yaml")
        self.assertEqual(g.state(0.5, 1.5), "occupied")
        self.assertEqual(g.state(0.5, 0.5), "free")
        self.assertEqual(g.state(5, 5), "outside")


def obs(t, *dets):
    return {"sim_time": t, "dets": [{"label": l, "score": s, "p_base": [x, y, 0.5], "width_m": w}
                                    for l, s, x, y, w in dets]}


class MappingTests(unittest.TestCase):
    """SPEC M2: camera detections + estimated pose -> object memory."""

    def test_detection_is_placed_with_the_pose(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("sofa", 0.5, 2.0, 0.0, 1.0)), (1.0, 1.0, math.pi / 2))  # 2 m ahead, facing +y
        (o,) = m.objects()
        self.assertAlmostEqual(o.center[0], 1.0, places=3)
        # v1.1 (CONDITIONS.md): the box's near edge, not its centre, is on the seen surface (y = 3)
        self.assertAlmostEqual(o.box[1], 3.0, places=3)
        self.assertEqual(o.source, "camera")

    def test_box_is_a_rectangle_from_measured_size(self):
        """Env v1.1 (user decision 2026-12-12): long side = median width across the view, short side = depth spread
        away from the camera; clamped to 0.4-3.0 m; the snapshot records where each side came from."""
        m = ObjectMap(min_hits=1)
        for t, w in ((1.0, 1.8), (2.0, 2.0), (3.0, 2.2)):
            d = obs(t, ("sofa", 0.5, 2.0, 0.0, w))
            d["dets"][0]["depth_extent_m"] = 0.9
            m.add(d, (0.0, 0.0, 0.0))  # seen along +x
        (o,) = m.objects()
        self.assertEqual(o.box, (2.0, -1.0, 2.9, 1.0))
        info = m.snapshot()["objects"][0]
        self.assertEqual((info["size_source"], info["width_source"], info["depth_source"]),
                         ("measured", "measured", "measured"))

    def test_box_defaults_and_clamps(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("sofa", 0.5, 0.0, 2.0, 9.0)), (0.0, 0.0, 0.0))  # seen along +y, huge width, no spread
        m.add(obs(1.0, ("plant", 0.5, 2.0, 0.0, 0.0)), (0.0, 0.0, 0.0))  # no width measured
        boxes = {o.label: o.box for o in m.objects()}
        self.assertEqual(boxes["sofa"], (-1.5, 2.0, 1.5, 2.6))   # long side clamped to 3.0, depth default 0.6
        self.assertEqual(boxes["plant"], (2.0, -0.2, 2.6, 0.2))  # width default 0.4
        src = {o["label"]: o["size_source"] for o in m.snapshot()["objects"]}
        self.assertEqual(src, {"sofa": "measured", "plant": "default"})

    def test_needs_two_frames_before_it_is_memory(self):
        """One-frame false positives never reach the agent."""
        m = ObjectMap()
        m.add(obs(1.0, ("sofa", 0.5, 2.0, 0.0, 1.0), ("sofa", 0.5, 2.1, 0.0, 1.0)), (0, 0, 0))
        self.assertEqual(m.objects(), [])  # two boxes in the same frame are still one sighting
        m.add(obs(2.0, ("sofa", 0.5, 2.2, 0.1, 1.0)), (0, 0, 0))
        self.assertEqual(len(m.objects()), 1)

    def test_far_or_different_class_makes_new_tracks(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("sofa", 0.5, 2.0, 0.0, 0.5), ("sofa", 0.5, 2.0, 4.0, 0.5),
                  ("water cooler", 0.5, 2.0, 0.0, 0.3)), (0, 0, 0))
        self.assertEqual(sorted(o.label for o in m.objects()), ["sofa", "sofa", "water cooler"])

    def test_structure_classes_are_not_mapped(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("wall", 0.9, 2.0, 0.0, 3.0)), (0, 0, 0))
        self.assertEqual(m.objects(), [])
        self.assertNotIn("wall", m.labels())

    def test_find_by_label_and_distance(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("sofa", 0.5, 5.0, 0.0, 0.5), ("sofa", 0.5, 1.0, 0.0, 0.5)), (0, 0, 0))
        near = m.find("Sofa", (0, 0))
        self.assertLess(near[0].dist(0, 0), near[1].dist(0, 0))
        self.assertEqual(m.get(near[0].id), near[0])

    def test_score_memory_uses_class_and_radius(self):
        truth = [MemoryObject("t1", "sofa", (0, 0, 1, 1), "truth")]
        objs = [MemoryObject("a", "sofa", (1.2, 0.3, 1.6, 0.7), "camera"),     # 0.4 m from the box
                MemoryObject("b", "sofa", (3.0, 3.0, 3.4, 3.4), "camera"),     # far
                MemoryObject("c", "plant", (0.3, 0.3, 0.7, 0.7), "camera")]    # wrong class
        s = score_memory(objs, truth)
        self.assertEqual((s["objects"], s["correct"]), (3, 1))

    def test_snapshot_loads_as_memory_with_vocab(self):
        m = ObjectMap(min_hits=1)
        m.add(obs(1.0, ("sofa", 0.5, 2.0, 0.0, 0.5)), (0, 0, 0))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mem.json"
            p.write_text(json.dumps(m.snapshot()))
            mem = SemanticMemory.from_sim_dump(p, vocab=m.labels())
        self.assertEqual(mem.source, "camera")
        self.assertIn("water cooler", mem.labels())  # askable even though not seen yet
        self.assertEqual(len(mem.find("sofa", (0, 0))), 1)


class VlmParseTests(unittest.TestCase):
    def test_fenced_json_is_converted_from_1000_scale(self):
        (d,) = parse_boxes('```json\n[{"bbox_2d": [500, 250, 1000, 750], "label": "Sofa"}]\n```')
        self.assertEqual(d["label"], "sofa")
        self.assertEqual(d["box"], [0.5, 0.25, 1.0, 0.75])

    def test_unknown_labels_and_bad_boxes_are_dropped(self):
        out = parse_boxes('[{"label": "wall", "bbox_2d": [0,0,10,10]}, {"label": "sofa", "bbox_2d": [9,9,1,1]},'
                          '{"label": "sofa", "bbox_2d": [0,0,"x",1]}, {"label": "plant", "bbox_2d": [0,0,2000,10]}]')
        self.assertEqual([(d["label"], d["box"][2]) for d in out], [("plant", 1.0)])

    def test_verify_answer_is_a_class_or_none(self):
        self.assertEqual(parse_label('```json\n{"label": "Water cooler"}\n```', ["water cooler", "sofa"]), "water cooler")
        self.assertEqual(parse_label('{"label": "kiosk"}', ["water cooler"]), "none")
        with self.assertRaises(ValueError):
            parse_label("a water cooler", ["water cooler"])

    def test_no_list_raises(self):
        with self.assertRaises(ValueError):
            parse_boxes("I see a sofa.")


class SeqBaselineTests(unittest.TestCase):
    """Baseline B2 (SPEC §25): guards, plan timing and the reflex layer are enforced by the program."""

    def test_guard_rejects_unsafe_plans(self):
        ok = sb.guard_segments([{"vx": 0.5, "vyaw": 0.1, "duration": 3}])
        self.assertEqual(ok, [sb.Segment(0.5, 0.1, 3.0)])
        for bad, code in (([], "EMPTY_PLAN"), ([{"vx": 0.9, "duration": 1}], "VX_LIMIT"),
                          ([{"vx": -0.5, "duration": 1}], "VX_LIMIT"), ([{"vyaw": 1.0, "duration": 1}], "VYAW_LIMIT"),
                          ([{"vx": 0.1}], "BAD_SEGMENT"), ([{"vx": float("nan"), "duration": 1}], "NOT_FINITE"),
                          ([{"vx": 0.1, "duration": 9}] * 3, "PLAN_TOO_LONG"),
                          ([{"vx": 0.6, "duration": 9}], "BLIND_DISTANCE"), ("go", "EMPTY_PLAN")):
            with self.assertRaises(sb.SeqError) as cm:
                sb.guard_segments(bad)
            self.assertEqual(cm.exception.code, code)

    def test_plan_timeline(self):
        p = sb.Plan([sb.Segment(0.5, 0, 2), sb.Segment(0, 0.3, 1)], t0=10.0)
        self.assertEqual(p.command_at(11.0), (0.5, 0))
        self.assertEqual(p.command_at(12.5), (0, 0.3))
        self.assertIsNone(p.command_at(13.1))
        self.assertAlmostEqual(p.remaining(12.0), 1.0)

    def test_reflex_clamps_forward_only(self):
        self.assertEqual(sb.reflex_clamp(0.5, 0.3), 0.0)
        self.assertEqual(sb.reflex_clamp(0.5, None), 0.0)  # no lidar -> no forward motion
        self.assertEqual(sb.reflex_clamp(0.5, 5.0), 0.5)
        self.assertAlmostEqual(sb.reflex_clamp(0.6, (sb.STOP_M + sb.SLOW_M) / 2), 0.3)
        self.assertEqual(sb.reflex_clamp(-0.2, 0.1), -0.2)

    def test_front_clearance_uses_body_corridor(self):
        # lidar 0.232 m behind base_link; a point straight ahead at 1.0 m range, one far to the side
        ranges = [100.0] * 181
        ranges[90] = 1.0          # angle 0
        ranges[0] = 0.5           # angle -90 deg: beside the robot, outside the corridor
        c = sb.front_clearance(ranges, -math.pi / 2, math.pi / 180, -0.232)
        self.assertAlmostEqual(c, 1.0 - 0.232 - sb.FRONT_X, places=3)
        self.assertIsNone(sb.front_clearance([float("inf")] * 10, -0.5, 0.1, 0.0))

    def test_executor_replaces_plan_and_stops_at_the_end(self):
        now = [0.0]
        sent = []
        ex = sb.Executor(lambda v, w: sent.append((v, w)), lambda: 5.0, clock=lambda: now[0])
        self.assertEqual(ex.submit([sb.Segment(0.4, 0, 2)]), "fresh")
        ex.tick()
        now[0] = 1.0
        self.assertEqual(ex.submit([sb.Segment(0, 0.2, 1)]), "replace")
        ex.tick()
        now[0] = 2.5
        ex.tick()
        self.assertEqual(sent, [(0.4, 0), (0, 0.2), (0.0, 0.0)])

    def test_executor_counts_reflex_blocks(self):
        ex = sb.Executor(lambda v, w: None, lambda: 0.2, clock=lambda: 0.0)
        ex.submit([sb.Segment(0.4, 0, 2)])
        ex.tick()
        self.assertEqual((ex.blocked_ticks, ex.last_cmd), (1, (0.0, 0)))


def make_m3(replies, looks=(), explores=(), objects=(SOFA, SOFA_FAR, DESK), live=None, nav=None):
    nav = nav or FakeNav()
    llm = FakeLLM(replies, nav)
    looks, explores, events = list(looks), list(explores), []
    memory = LiveMemory(SemanticMemory(list(objects), "camera"), live, vocab=["sofa", "desk", "plant"])
    agent = Agent(llm, memory, GoalValidator(open_room()), nav, log=lambda e, **d: events.append((e, d)),
                  toolset="m3", looker=lambda obj: looks.pop(0), explorer=lambda: explores.pop(0))
    return agent, nav, llm, events, memory


def last_result(llm):
    return json.loads(llm.calls[-1][-1]["content"])


class M3AgentTests(unittest.TestCase):
    """SPEC M3 (L2-L5): verify / explore / find.near; M1 tools unchanged. NTB-1: tools take object ids only."""

    def test_m1_toolset_has_no_verify(self):
        with self.assertRaises(ContractError):
            parse_reply(json.dumps(call("verify", id="sofa_1")))
        self.assertEqual(parse_reply(json.dumps(call("verify", id="sofa_1")), TOOLS_M3)["tool"], "verify")

    def test_done_needs_verification(self):
        agent, nav, llm, _, _ = make_m3([call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1"),
                                         call("verify", id="sofa_1"), call("done", id="sofa_1")], looks=[True])
        out = agent.run("go to the sofa")
        self.assertEqual(out["status"], "DONE")
        msgs = [json.loads(m["content"]) for m in llm.calls[-1] if m["role"] == "user"]
        self.assertIn({"error": "NOT_VERIFIED"}, msgs)

    def test_failed_verification_removes_object(self):
        agent, nav, llm, events, memory = make_m3(
            [call("go_to", id="sofa_1"), call("wait"), call("verify", id="sofa_1"), call("find", label="sofa"),
             call("give_up", reason="x")], looks=[False])
        agent.run("go to the sofa")
        self.assertIsNone(memory.get("sofa_1"))
        found = json.loads(llm.calls[-1][-1]["content"])["objects"]
        self.assertEqual([o["id"] for o in found], ["sofa_2"])
        self.assertIn(("verify", {"id": "sofa_1", "confirmed": False}), events)

    def test_verify_too_far(self):
        agent, nav, llm, _, _ = make_m3([call("verify", id="sofa_2"), call("give_up", reason="x")],
                                        nav=FakeNav(pose=(9.0, 1.0, 0.0)))
        agent.run("x")
        self.assertEqual(last_result(llm)["error"], "TOO_FAR")

    def test_find_near_sorts_by_reference_object(self):
        plant = MemoryObject("plant_1", "plant", (1.0, 7.0, 1.4, 7.4))
        agent, nav, llm, _, _ = make_m3([call("find", label="sofa", near="plant_1"), call("give_up", reason="x")],
                                        objects=(SOFA, SOFA_FAR, DESK, plant))
        agent.run("the sofa near the plant")
        objs = last_result(llm)["objects"]
        self.assertEqual(objs[0]["id"], "sofa_2")  # robot at (5,5) is nearer sofa_1; the plant is next to sofa_2
        self.assertIn("distance_from_plant_1_m", objs[0])
        self.assertIn("sightings", objs[0])

    def test_find_near_a_class(self):
        plant = MemoryObject("plant_1", "plant", (1.0, 7.0, 1.4, 7.4))
        agent, nav, llm, _, _ = make_m3([call("find", label="sofa", near="plant"), call("find", label="sofa", near="lamp"),
                                         call("give_up", reason="x")], objects=(SOFA, SOFA_FAR, DESK, plant))
        agent.run("the sofa near a plant")
        first = json.loads(llm.calls[-1][-3]["content"])["objects"]
        self.assertEqual(first[0]["id"], "sofa_2")
        self.assertIn("distance_from_plant_m", first[0])
        self.assertEqual(last_result(llm)["error"], "UNKNOWN_ID_OR_LABEL")

    def test_find_near_drops_far_objects(self):
        far_plant = MemoryObject("plant_9", "plant", (9.0, 1.0, 9.3, 1.3))
        agent, nav, llm, _, _ = make_m3([call("find", label="sofa", near="plant"), call("give_up", reason="x")],
                                        objects=(SOFA, SOFA_FAR, far_plant))
        agent.run("the sofa near a plant")
        r = last_result(llm)
        self.assertEqual(r["objects"], [])
        self.assertIn("within 2.5 m", r["note"])

    def test_explore_returns_program_result(self):
        agent, nav, llm, events, _ = make_m3([call("explore"), call("give_up", reason="x")],
                                             explores=[{"new_objects": {"plant": 1}, "explored_frac": 0.4}])
        agent.run("find a plant")
        self.assertEqual(last_result(llm)["new_objects"], {"plant": 1})

    def test_close_enough_stops_hunting(self):
        """Condition v1.2 (replaces the m3-only rule): both toolsets stop a drive that stays active while the robot
        stands still near its object, and the LLM sees exactly what a Nav2 success returns (no extra note)."""
        class Hunting(FakeNav):
            def wait_result(self, timeout_s):
                g = self.goals[-1]
                self._pose = (g.x, g.y, g.yaw)
                return self.state
        results = []
        for toolset in ("m1", "m3"):
            nav, t = Hunting(), [0.0]

            def clock():
                t[0] += 2.0
                return t[0]
            llm = FakeLLM([call("go_to", id="sofa_1")] + [call("wait")] * 3 + [call("give_up", reason="x")], nav)
            events = []
            kw = {"looker": lambda o: True, "explorer": lambda: {}} if toolset == "m3" else {}
            mem = SemanticMemory([SOFA, SOFA_FAR, DESK], "test")
            mem.reject = lambda i: None
            agent = Agent(llm, mem, GoalValidator(open_room()), nav, log=lambda e, **d: events.append((e, d)),
                          toolset=toolset, clock=clock, **kw)
            with mock.patch("navagent.agent.WAIT_TIMEOUT_S", 0.05):
                agent.run("sofa")
            waits = [json.loads(m[-1]["content"]) for m in llm.calls[2:]]
            self.assertTrue(any(w.get("drive") == "succeeded" for w in waits), (toolset, waits))
            self.assertTrue(all(set(w) <= {"drive", "target", "distance_to_target_m"} for w in waits))
            self.assertGreaterEqual(nav.cancels, 1)
            arr = [d for e, d in events if e == "arrival"]
            self.assertEqual(arr[0]["how"], "ARRIVED_BY_PROXIMITY")
            results.append(next(w for w in waits if w.get("drive") == "succeeded"))
        self.assertEqual(results[0], results[1])

    def test_nav2_success_is_logged_and_looks_the_same(self):
        """Condition v1.2: a Nav2 SUCCEEDED is logged as such; its wait result has the same keys as a proximity arrival."""
        agent, nav, llm, events = make_agent([call("go_to", id="sofa_1"), call("wait"), call("give_up", reason="x")])
        agent.run("sofa")
        w = json.loads(llm.calls[2][-1]["content"])
        self.assertEqual(set(w), {"drive", "target", "distance_to_target_m"})
        self.assertEqual([d["how"] for e, d in events if e == "arrival"], ["SUCCEEDED"])

    def test_result_formats_are_hashed(self):
        """Condition v1.2: the tool-result formats are part of the manifest (CONDITIONS.md records the hashes)."""
        agent, *_ = make_agent([])
        self.assertEqual(len(agent.manifest()["result_format_sha256"]), 64)
        self.assertNotIn("note", json.dumps(RESULT_FORMAT["m3"]["wait"]))

    def test_m3_needs_backends(self):
        with self.assertRaises(ValueError):
            Agent(FakeLLM([]), SemanticMemory([], "t"), GoalValidator(open_room()), FakeNav(), toolset="m3")


class LiveMemoryTests(unittest.TestCase):
    """SPEC M3, NTB-6: live map from estimated poses joins the prior camera memory."""
    def test_live_objects_merge_and_dedup(self):
        live = ObjectMap(min_hits=1)
        live.add(obs(1.0, ("sofa", 0.5, 1.0, 0.0, 0.5), ("plant", 0.5, 4.0, 0.0, 0.3)), (5.6, 6.2, 0.0))
        mem = LiveMemory(SemanticMemory([SOFA], "camera"), live)
        labels = sorted((o.id, o.label) for o in mem.objects())
        self.assertEqual(labels, [("live_plant_1", "plant"), ("sofa_1", "sofa")])  # live sofa = prior sofa_1
        mem.reject("live_plant_1")
        self.assertIsNone(mem.get("live_plant_1"))
        self.assertEqual(mem.source, "camera+live")


class CoverageTests(unittest.TestCase):
    """SPEC M3 explore: camera coverage on the Nav2 map; regression: thin walls block the view."""
    def test_walls_block_the_view(self):
        g = open_room(walls=[(4.9, 0.0, 5.1, 10.0)])  # wall splits the room at x = 5
        cov = Coverage(g, max_range=4.0)
        new = cov.observe((2.5, 5.0, 0.0))  # looking +x toward the wall
        self.assertGreater(new, 0)
        self.assertFalse(cov.seen[cov.index(6.0, 5.0)])
        self.assertTrue(cov.seen[cov.index(4.0, 5.0)])

    def test_viewpoint_goes_to_unseen_side(self):
        g = open_room(walls=[(4.9, 0.0, 5.1, 7.0)])  # opening at the top
        cov = Coverage(g, max_range=4.0)
        for yaw in (0, 1.57, 3.14, 4.71):
            cov.observe((2.5, 3.0, yaw))
        vps = cov.viewpoints((2.5, 3.0), GoalValidator(g), limit=1)
        self.assertTrue(vps)
        self.assertGreater(vps[0]["pose"].x, 4.0)
        self.assertGreater(cov.explored_frac(), 0.0)


class LLMClientTests(unittest.TestCase):
    def test_only_content_is_returned_and_thinking_is_off(self):
        """NTB-7: reasoning fields are never returned; thinking is explicitly disabled."""
        seen = {}

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                out = json.dumps({"choices": [{"message": {"content": '{"tool":"wait","args":{}}',
                                                           "reasoning_content": "SECRET-THOUGHTS"},
                                               "finish_reason": "stop"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            client = ChatClient(f"http://127.0.0.1:{srv.server_port}/v1", "m")
            content, meta = client.chat([{"role": "user", "content": "x"}])
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertNotIn("SECRET", content + json.dumps(meta))
        self.assertFalse(seen["body"]["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(seen["body"]["response_format"], {"type": "json_object"})

    def test_served_model_is_counted_per_request(self):
        """Axis C (minimal server-ization): every reply's served model is counted; a different model is a mismatch."""
        names = iter(["m", "other-m", "m"])

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                body = json.dumps({"model": next(names), "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            c = ChatClient(f"http://127.0.0.1:{srv.server_port}/v1", "m")
            served = [c.chat([{"role": "user", "content": "x"}])[1]["model_served"] for _ in range(3)]
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(served, ["m", "other-m", "m"])
        self.assertEqual(c.served_summary()["served"], {"m": 2, "other-m": 1})
        self.assertEqual(c.served_summary()["mismatch"], 1)

    def test_endpoint_default_comes_from_one_setting(self):
        """Axis C: NAVAGENT_LLM_ENDPOINT moves every client; default stays the local server."""
        import os
        import subprocess
        import sys
        code = "from navagent.llm import DEFAULT_ENDPOINT as e; print(e)"
        root = str(Path(__file__).resolve().parents[1])
        env = {k: v for k, v in os.environ.items() if k != "NAVAGENT_LLM_ENDPOINT"}
        run = lambda e: subprocess.run([sys.executable, "-c", code], cwd=root, env=e, capture_output=True,  # noqa: E731
                                       text=True, check=True).stdout.strip()
        self.assertEqual(run(env), "http://127.0.0.1:8001/v1")
        self.assertEqual(run({**env, "NAVAGENT_LLM_ENDPOINT": "http://llm-host.example:8001/v1"}), "http://llm-host.example:8001/v1")

    def test_streaming_times_first_token_and_drops_reasoning(self):
        """B-2 / NTB-7: the streaming client returns the content and time to first token; reasoning deltas are dropped."""
        seen = {}

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunks = [{"model": "served-m", "choices": [{"delta": {"reasoning_content": "SECRET-THOUGHTS"}}]},
                          {"model": "served-m", "choices": [{"delta": {"content": '{"tool":"wait",'}}]},
                          {"model": "served-m", "choices": [{"delta": {"content": '"args":{}}'}, "finish_reason": "stop"}]},
                          {"model": "served-m", "choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 7}}]
                for c in chunks:
                    self.wfile.write(b"data: " + json.dumps(c).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            content, meta = ChatClient(f"http://127.0.0.1:{srv.server_port}/v1", "m", stream=True).chat(
                [{"role": "user", "content": "x"}])
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(content, '{"tool":"wait","args":{}}')
        self.assertNotIn("SECRET", content + json.dumps(meta))
        self.assertTrue(seen["body"]["stream"])
        self.assertEqual((meta["finish_reason"], meta["model_served"]), ("stop", "served-m"))
        self.assertEqual(meta["usage"]["completion_tokens"], 7)
        self.assertLessEqual(meta["t_send"], meta["t_first_token"])
        self.assertLessEqual(meta["t_first_token"], meta["t_done"])
        self.assertGreaterEqual(meta["ttft_s"], 0.0)

    def test_text_mode_omits_response_format(self):
        """The VLM detector needs a JSON list, which json_object mode cannot express."""
        body = ChatClient("http://x/v1", "m", json_mode=False).body([{"role": "user", "content": "x"}])
        self.assertNotIn("response_format", body)
        self.assertFalse(body["chat_template_kwargs"]["enable_thinking"])


class HealthCheckTests(unittest.TestCase):
    """Nav2 pre-episode health check (2026-12-13 decision 3, after the 2 h Nav2 hang in stage 1b)."""

    @staticmethod
    def probe(**over):
        p = {"managers": {m: True for m in health.MANAGERS}, "nodes": {n: "active" for n in health.NODES},
             "goal": {"accepted": True, "accept_s": 0.02, "ended": True, "end_s": 0.02}}
        p.update(over)
        return p

    class Nav:
        def __init__(self, probe):
            self.p, self.calls = probe, 0

        def health_probe(self, accept_s, cancel_s):
            self.calls += 1
            return self.p

    def test_all_active_and_goal_round_trip_passes(self):
        self.assertTrue(health.evaluate(self.probe())["ok"])

    def test_inactive_node_or_silent_manager_fails(self):
        nodes = {n: "active" for n in health.NODES}
        nodes["bt_navigator"] = "inactive"
        r = health.evaluate(self.probe(nodes=nodes))
        self.assertFalse(r["ok"])
        self.assertIn("node bt_navigator: inactive", r["failures"])
        mgr = {m: True for m in health.MANAGERS}
        mgr["lifecycle_manager_navigation"] = None       # no answer in time (the hang in stage 1b)
        self.assertFalse(health.evaluate(self.probe(managers=mgr))["ok"])

    def test_goal_not_accepted_or_cancel_unacknowledged_fails(self):
        self.assertFalse(health.evaluate(self.probe(goal={"accepted": None}))["ok"])
        self.assertFalse(health.evaluate(self.probe(goal={"accepted": True, "ended": False}))["ok"])

    def test_gate_logs_and_stops_the_run(self):
        """A failed check writes HEALTH_FAILED.json and raises, so no further episode runs."""
        events = []
        with tempfile.TemporaryDirectory() as d:
            ok = health.health_gate(self.Nav(self.probe()), lambda e, **k: events.append((e, k)), Path(d), "a_t0")
            self.assertTrue(ok["ok"])
            self.assertFalse((Path(d) / "HEALTH_FAILED.json").exists())
            bad = self.Nav(self.probe(goal={"accepted": False}))
            ran = []
            with self.assertRaises(health.HealthFailed):
                for ep in ("b_t0", "b_t1"):
                    health.health_gate(bad, lambda e, **k: events.append((e, k)), Path(d), ep)
                    ran.append(ep)
            self.assertEqual((ran, bad.calls), ([], 1))
            rec = json.loads((Path(d) / "HEALTH_FAILED.json").read_text())
            self.assertEqual((rec["episode"], rec["ok"]), ("b_t0", False))
        self.assertEqual([e for e, _ in events], ["health", "health"])


class StaticTests(unittest.TestCase):
    def test_only_the_adapter_imports_ros(self):
        """NTB-8: core modules are stdlib-only; rclpy and ROS messages live in ros_backend.py."""
        ros = re.compile(r"^\s*(import|from)\s+(rclpy|tf2_ros|nav2_msgs|nav_msgs|geometry_msgs|sensor_msgs)\b", re.M)
        for f in PKG.glob("*.py"):
            if f.name != "ros_backend.py":
                self.assertIsNone(ros.search(f.read_text()), f.name)

    def test_heavy_dependencies_stay_in_the_detector(self):
        """NTB-8: numpy/torch/transformers only in owl_detector.py (runs in Isaac Sim's python)."""
        heavy = re.compile(r"^\s*(import|from)\s+(numpy|torch|transformers|PIL|cv2)\b", re.M)
        for f in PKG.glob("*.py"):
            if f.name != "owl_detector.py":
                self.assertIsNone(heavy.search(f.read_text()), f.name)

    def test_no_shell_execution_in_package(self):
        for f in PKG.glob("*.py"):
            text = f.read_text()
            for forbidden in ("import subprocess", "os.system", "os.exec", "os.spawn", "import pty"):
                self.assertNotIn(forbidden, text, f.name)


if __name__ == "__main__":
    unittest.main()


class StuckTests(unittest.TestCase):
    """Env v1.1 STUCK (user decision 2026-12-12): no progress for 30 sim-s while navigating, or 3 failed goals in a
    row without moving, ends the episode as STUCK; later drives are not counted as separate failures."""

    def test_no_progress_while_navigating(self):
        d = StuckDetector()
        for t in range(0, 30, 5):
            self.assertIsNone(d.update(float(t), 1.0, 1.0 + t * 0.001, True))
        self.assertEqual(d.update(30.0, 1.0, 1.03, True), "NO_PROGRESS")

    def test_moving_or_idle_is_not_stuck(self):
        d = StuckDetector()
        for t in range(0, 60, 5):
            self.assertIsNone(d.update(float(t), t * 0.1, 0.0, True))  # 0.5 m every 5 s
        d2 = StuckDetector()
        for t in range(0, 60, 5):
            self.assertIsNone(d2.update(float(t), 0.0, 0.0, t % 20 != 0))  # never 30 s of continuous navigation

    def test_proximity_boundary(self):
        """Condition v1.2: still for 5 s with a goal active: 0.59 m from the box arrives, 0.61 m does not."""
        for dist, want in ((0.59, True), (0.61, False)):
            a = ProximityArrival()
            got = [a.update(t, 1.0, 1.0, True, dist) for t in (0.0, 2.0, 4.0, 5.0)]
            self.assertEqual(got, [False, False, False, want], dist)

    def test_proximity_needs_five_still_seconds(self):
        """Condition v1.2: under 5 s, moving >= 0.05 m, or no active goal does not count as arrival."""
        a = ProximityArrival()
        self.assertFalse(any(a.update(t, 1.0, 1.0, True, 0.3) for t in (0.0, 2.0, 4.9)))
        b = ProximityArrival()
        self.assertFalse(any(b.update(float(t), 1.0 + 0.03 * t, 1.0, True, 0.3) for t in range(0, 12)))
        c = ProximityArrival()
        self.assertFalse(any(c.update(float(t), 1.0, 1.0, False, 0.3) for t in range(0, 12)))

    def test_far_stall_is_still_stuck_after_30s(self):
        """Condition v1.2: a stall farther than 0.6 m is not an arrival; it ends as STUCK after 30 s."""
        a, d = ProximityArrival(), StuckDetector()
        for t in range(0, 31, 1):
            self.assertFalse(a.update(float(t), 1.0, 1.0, True, 0.61))
            r = d.update(float(t), 1.0, 1.0, True)
        self.assertEqual(r, "NO_PROGRESS")

    def test_three_failed_goals_without_moving(self):
        d = StuckDetector()
        self.assertIsNone(d.goal_ended("failed", 0.0, 0.0))
        self.assertIsNone(d.goal_ended("failed", 0.05, 0.0))
        self.assertEqual(d.goal_ended("failed", 0.0, 0.05), "GOALS_FAILED")
        d2 = StuckDetector()
        d2.goal_ended("failed", 0.0, 0.0)
        d2.goal_ended("failed", 0.0, 0.0)
        self.assertIsNone(d2.goal_ended("failed", 1.0, 0.0))   # moved: the count starts again
        self.assertIsNone(d2.goal_ended("succeeded", 1.0, 0.0))

    def test_agent_ends_pinned_episode_as_stuck(self):
        class Pinned(FakeNav):
            def wait_result(self, timeout_s):
                return "active"   # Nav2 keeps trying; the robot does not move
        t = [0.0]

        def clock():
            t[0] += 2.0
            return t[0]
        nav = Pinned()
        llm = FakeLLM([call("go_to", id="sofa_1")] + [call("wait")] * 10 + [call("give_up", reason="x")], nav)
        events = []
        agent = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                      log=lambda e, **d: events.append((e, d)), clock=clock)
        with mock.patch("navagent.agent.WAIT_TIMEOUT_S", 0.05):
            out = agent.run("sofa")
        self.assertEqual(out["status"], "STUCK")
        self.assertEqual(out["stuck"]["reason"], "NO_PROGRESS")
        self.assertEqual(out["stuck"]["target"], "sofa_1")
        self.assertIn("goal", out["stuck"])
        self.assertTrue(any(e == "stuck" for e, _ in events))
        self.assertGreaterEqual(nav.cancels, 1)

    def test_agent_stops_after_three_failed_goals(self):
        nav = FakeNav(result="failed")
        replies = [call("go_to", id="sofa_1"), call("wait"), call("go_to", id="sofa_2"), call("wait"),
                   call("go_to", id="desk_1"), call("wait"), call("give_up", reason="x")]
        agent, nav, llm, events = make_agent(replies, nav=nav)
        out = agent.run("sofa")
        self.assertEqual((out["status"], out["stuck"]["reason"]), ("STUCK", "GOALS_FAILED"))


def costmap_of(grid: Grid, costs=()):
    """Costmap with the static grid's obstacles as lethal (100) and extra (x0, y0, x1, y1, value) boxes."""
    data = [100 if v >= 50 else 0 for v in grid.data]
    for r in range(grid.h):
        for c in range(grid.w):
            x, y = grid.center(c, r)
            for x0, y0, x1, y1, v in costs:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    data[r * grid.w + c] = v
    return Grid(grid.w, grid.h, grid.res, (grid.ox, grid.oy), data)


class ApproachV11Tests(unittest.TestCase):
    """Env v1.1 approach (user decisions 2026-12-12): STANDOFF 0.3-0.5 m from the box, costmap cost < 253
    (OccupancyGrid value <= 98) at base and body, reachable from the robot; nearest ring, then shortest path from
    the robot, then lowest cost."""

    def test_robot_side_wins_over_lower_cost(self):
        """Regression, smoke run 20261212T145853Z_cc1b4184: lowest-cost-first chose the far side of the object
        (turn in place, rear overhang hit it, STUCK). A cheaper far side no longer wins."""
        g = open_room()
        cm = costmap_of(g, [(0, 0, 10, 10, 90), (6.0, 6.8, 7.0, 7.2, 10)])  # cheap strip north of the sofa
        p = GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (6.5, 2.0))
        self.assertLess(p.y, 6.0)   # south side, where the robot comes from

    def test_cost_breaks_ties(self):
        g = open_room()
        cm = costmap_of(g, [(0, 0, 10, 10, 90), (5.0, 5.6, 6.6, 5.75, 10)])  # cheap cells in the 0.3 ring, south-west
        p = GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (6.5, 2.0))
        self.assertLess(p.y, 6.0)

    def test_ties_go_to_the_nearest_ring(self):
        g = open_room()
        cm = costmap_of(g)
        p = GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (5.0, 2.0))
        self.assertLessEqual(SOFA.dist(p.x, p.y), STANDOFF[0] + 0.1)

    def test_inscribed_cells_are_rejected(self):
        g = open_room()
        cm = costmap_of(g, [(4.0, 4.0, 9.0, 9.0, 99)])   # everything around the sofa inscribed
        with self.assertRaises(GoalError) as e:
            GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (2.0, 2.0))
        self.assertEqual(e.exception.code, "NO_APPROACH")

    def test_unreachable_is_reported_not_sent(self):
        g = open_room()
        cm = costmap_of(g, [(4.5, 4.5, 8.5, 4.7, 100), (4.5, 8.3, 8.5, 8.5, 100),
                            (4.5, 4.5, 4.7, 8.5, 100), (8.3, 4.5, 8.5, 8.5, 100)])  # closed ring around the sofa
        with self.assertRaises(GoalError) as e:
            GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (2.0, 2.0))
        self.assertEqual(e.exception.code, "NOT_REACHABLE")

    def test_robot_in_inscribed_zone_can_still_leave(self):
        g = open_room()
        cm = costmap_of(g, [(1.5, 1.5, 2.5, 2.5, 99)])   # robot stands in an inscribed patch
        p = GoalValidator(g, costmap_fn=lambda: cm).approach(SOFA, (2.0, 2.0))
        self.assertLessEqual(SOFA.dist(p.x, p.y), STANDOFF[1] + 1e-6)

    def test_keepout_merges_into_static_checks(self):
        g = open_room()
        mask = Grid(g.w, g.h, g.res, (0.0, 0.0), [OCCUPIED if 4.0 <= (i % g.w) * g.res <= 4.4 else FREE
                                                    for i in range(g.w * g.h)])
        v = GoalValidator(g.with_keepout(mask))
        with self.assertRaises(GoalError):
            v.check_point(4.2, 5.0, 0.0)
        self.assertEqual(GoalValidator(g).check_point(4.2, 5.0, 0.0).x, 4.2)
        with self.assertRaises(ValueError):
            g.with_keepout(Grid(10, 10, 0.1, (0.0, 0.0), [FREE] * 100))
        # the live /map has float32 resolution (0.1 -> 0.10000000149): must still match (smoke run 2026-12-12)
        live = Grid(g.w, g.h, 0.10000000149011612, (0.0, 0.0), list(g.data))
        self.assertEqual(len(live.with_keepout(mask).data), g.w * g.h)


class TruthAccessTests(unittest.TestCase):
    """NTB-6 (user requirement for v2.1): simulator truth only for scoring and the labelled oracle condition."""

    def test_core_modules_never_read_truth(self):
        """Static: no agent-side module names the simulator's truth files or truth pose."""
        root = Path(__file__).resolve().parents[1] / "navagent"
        allowed = {"memory.py"}   # the generic snapshot loader; the runner decides which file it gets
        for f in sorted(root.glob("*.py")):
            if f.name in allowed:
                continue
            text = f.read_text()
            for needle in ("objects.json", "gt_pose", ".gt(", "\"gt\""):
                self.assertNotIn(needle, text, f"{f.name} mentions {needle}")

    def test_camera_condition_rejects_truth_objects(self):
        """Run-time: run_m1 calls this before every run."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "objects.json"
            p.write_text(json.dumps({"objects": [{"id": "s", "label": "sofa", "box": [0, 0, 1, 1]}]}))
            oracle = SemanticMemory.from_sim_dump(p)
            check_memory_condition(oracle, "oracle")
            with self.assertRaises(ValueError):
                check_memory_condition(oracle, "camera")
        camera = SemanticMemory([MemoryObject("s", "sofa", (0, 0, 1, 1), "camera")], "camera")
        check_memory_condition(camera, "camera")


import sys as _sys  # noqa: E402
_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "nav2_agent"))
import classify as clf  # noqa: E402


def episode(status, final_xy, chosen=None, est=None, est_err=0.0, target="sofa"):
    ev = {"start": {"task": {"id": "t", "target_class": target}, "trial": 0}, "goals": [], "turns": [],
          "summary": {"status": status, "final_gt": {"x": final_xy[0], "y": final_xy[1]},
                      "final_est": {"x": (est or final_xy)[0], "y": (est or final_xy)[1]}, "est_err_m": est_err}}
    if chosen:
        ev["goals"].append({"id": chosen})
    return ev


class ClassifyTests(unittest.TestCase):
    """v2.1 failure classes (user decision 2026-12-12) and Wilson intervals."""
    TRUTH = [MemoryObject("S", "sofa", (0, 0, 2, 1), "truth"), MemoryObject("D", "desk", (5, 5, 6, 6), "truth")]

    def test_wilson(self):
        lo, hi = clf.wilson(12, 12)
        self.assertAlmostEqual(lo, 0.757, places=2)
        self.assertEqual(hi, 1.0)
        lo, hi = clf.wilson(0, 12)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.243, places=2)

    def test_oracle_wrong_choice_is_decision(self):
        mem = {o.id: o for o in self.TRUTH}
        e = clf.classify_episode(episode("DONE", (5.5, 4.5), "D"), "oracle", mem, self.TRUTH)
        self.assertEqual((e["semantic"], e["cls"], e["false_arrival"]), ("wrong", "DECISION", True))

    def test_camera_without_correct_object_is_perception(self):
        mem = {"sofa_1": MemoryObject("sofa_1", "sofa", (8, 8, 8.4, 8.4), "camera")}   # false sofa only
        e = clf.classify_episode(episode("DONE", (8.2, 7.5), "sofa_1"), "camera", mem, self.TRUTH)
        self.assertEqual(e["cls"], "PERCEPTION")
        e = clf.classify_episode(episode("GAVE_UP", (3, 3)), "camera", mem, self.TRUTH)
        self.assertEqual((e["semantic"], e["cls"]), ("none", "PERCEPTION"))

    def test_giving_up_with_correct_object_in_memory_is_decision(self):
        mem = {"sofa_1": MemoryObject("sofa_1", "sofa", (0.8, 1.0, 1.2, 1.4), "camera")}
        e = clf.classify_episode(episode("GAVE_UP", (3, 3)), "camera", mem, self.TRUTH)
        self.assertEqual(e["cls"], "DECISION")

    def test_stuck_is_navigation(self):
        mem = {o.id: o for o in self.TRUTH}
        e = clf.classify_episode(episode("STUCK", (4, 4), "S"), "oracle", mem, self.TRUTH)
        self.assertEqual(e["cls"], "NAVIGATION")

    def test_still_time_before_proximity_arrival(self):
        """Condition v1.2: the delay cost of the tick-based rule = how long the robot really stood still before
        ARRIVED_BY_PROXIMITY was logged (truth pose within 0.05 m)."""
        samples = [{"tw": 100.0 + i, "x": 1.0 + (0.1 * i if i < 4 else 0.3), "y": 0.0} for i in range(12)]
        self.assertEqual(clf.still_before(samples, 110.5), 7.5)   # still from tw=103 (x=0.3+1.0) to 110.5
        self.assertIsNone(clf.still_before([{"t": 1.0, "x": 0.0, "y": 0.0}], 5.0))

    def test_wrong_choice_then_stuck_is_not_navigation(self):
        """Regression (baseline 20261212T152945Z_07f9e6c3, info-desk): a mislabelled memory object was chosen and
        the robot then got stuck; the primary cause is the choice."""
        mem = {"sofa_1": MemoryObject("sofa_1", "sofa", (8, 8, 8.4, 8.4), "camera")}
        e = clf.classify_episode(episode("STUCK", (8.2, 7.5), "sofa_1"), "camera", mem, self.TRUTH)
        self.assertEqual((e["cls"], e["status"]), ("PERCEPTION", "STUCK"))

    def test_correct_choice_localisation_vs_navigation(self):
        mem = {o.id: o for o in self.TRUTH}
        # AMCL thought it was next to the sofa (est 0.5 m away) but truth is 1.6 m away, error 1.2 m
        e = clf.classify_episode(episode("DONE", (1.0, 2.6), "S", est=(1.0, 1.5), est_err=1.1), "oracle", mem, self.TRUTH)
        self.assertEqual((e["semantic"], e["cls"], e["false_arrival"]), ("correct", "LOCALIZATION", True))
        e = clf.classify_episode(episode("MAX_TURNS", (1.0, 4.0), "S", est=(1.0, 4.0)), "oracle", mem, self.TRUTH)
        self.assertEqual(e["cls"], "NAVIGATION")



import timing as tmg  # noqa: E402


class DualTimeTests(unittest.TestCase):
    """2026-12-13 decision 2: every time metric in wall and sim time, with the episode's mean sim rate."""

    @staticmethod
    def samples():
        # 20 s wall at 1 Hz; sim runs at 0.8x while driving, 0.2x while the LLM thinks (t 5..9), robot still then
        out, sim = [], 0.0
        for i in range(21):
            thinking = 5 <= i < 10
            out.append({"t": float(i), "tw": 1000.0 + i, "sim_t": sim, "v": 0.0 if thinking else 0.5, "w": 0.0,
                        "nav": "active", "thinking": thinking})
            sim += 0.2 if thinking else 0.8
        return out

    def test_fractions_and_durations_in_both_clocks(self):
        m = tmg.dual_metrics(self.samples())
        self.assertAlmostEqual(m["sim_rate_mean"], (15 * 0.8 + 5 * 0.2) / 20, places=3)
        self.assertEqual((m["thinking_s"]["wall"], m["thinking_s"]["sim"]), (5.0, 1.0))
        self.assertAlmostEqual(m["stopped_while_active_frac"]["wall"], 0.25)
        self.assertAlmostEqual(m["stopped_while_active_frac"]["sim"], round(1.0 / 13.0, 3))

    def test_large_differences_are_flagged(self):
        m = tmg.dual_metrics(self.samples())
        self.assertTrue(m["stopped_while_active_frac"]["flag"])   # 0.25 vs 0.077
        self.assertTrue(m["thinking_s"]["flag"])                  # local rate 0.2 vs mean 0.65
        flat = [dict(s, sim_t=0.7 * i) for i, s in enumerate(self.samples())]
        m = tmg.dual_metrics(flat)
        self.assertFalse(m["stopped_while_active_frac"]["flag"] or m["thinking_s"]["flag"])

    def test_wall_events_map_to_sim_time(self):
        c = tmg.Clock(self.samples())
        self.assertAlmostEqual(c.sim(1005.5), 4.0 + 0.1)
        sp = c.span(1005.0, 1009.0)
        self.assertEqual((sp["wall"], sp["sim"], sp["flag"]), (4.0, 0.8, True))
        self.assertFalse(c.span(1005.0, 1005.5)["flag"])          # too short to judge (MIN_FLAG_S)


from navagent.latency import DelayedLLM, TargetLatencyLLM, latency_control_summary  # noqa: E402


class InjectedLatencyTests(unittest.TestCase):
    """Latency sweep tool (planned stage 5 / axis B): an artificial delay the agent experiences as LLM time."""

    class Inner:
        model = "m"

        def chat(self, messages):
            return "{}", {"latency_s": 0.1, "ttft_s": 0.05, "t_send": 10.0, "t_first_token": 10.05, "t_done": 10.1}

        def manifest(self):
            return {"model": "m"}

    def test_reply_is_held_back_and_recorded(self):
        llm = DelayedLLM(self.Inner(), delay_s=0.05)
        t0 = time.monotonic()
        content, meta = llm.chat([])
        self.assertGreaterEqual(time.monotonic() - t0, 0.05)
        self.assertEqual((content, meta["injected_delay_s"], meta["latency_s"], meta["t_done"], meta["ttft_s"]),
                         ("{}", 0.05, 0.15, 10.15, 0.1))
        self.assertEqual(llm.manifest()["injected_delay"]["delay_s"], 0.05)
        self.assertEqual(llm.model, "m")

    def test_jitter_is_seeded_and_never_negative(self):
        a = DelayedLLM(self.Inner(), delay_s=0.0, jitter_s=0.01, seed=3)
        b = DelayedLLM(self.Inner(), delay_s=0.0, jitter_s=0.01, seed=3)
        da = [a.chat([])[1]["injected_delay_s"] for _ in range(5)]
        self.assertEqual(da, [b.chat([])[1]["injected_delay_s"] for _ in range(5)])
        self.assertTrue(all(d >= 0 for d in da))
        with self.assertRaises(ValueError):
            DelayedLLM(self.Inner(), delay_s=-1)

    def test_agent_counts_the_delay_as_thinking(self):
        """The 10 Hz sampler sees thinking=True for the whole delayed call."""
        seen = []

        class Probe(self.Inner):
            pass
        llm = DelayedLLM(Probe(), delay_s=0.2)
        agent = type("A", (), {"thinking": False})()

        def call():
            agent.thinking = True
            try:
                llm.chat([])
            finally:
                agent.thinking = False
        th = threading.Thread(target=call)
        th.start()
        time.sleep(0.1)
        seen.append(agent.thinking)
        th.join()
        self.assertEqual(seen, [True])


class FakeClock:
    """Sim and wall clocks for TargetLatencyLLM: sleeping advances wall time, and sim time at ``rate`` x."""

    def __init__(self, rate=0.5, sim=100.0, wall=1000.0):
        self.rate, self.s, self.w, self.sleeps = rate, sim, wall, 0

    def sim_now(self):
        return self.s

    def wall_now(self):
        return self.w

    def sleep(self, dt):
        self.sleeps += 1
        self.w += dt
        self.s += dt * self.rate

    def advance(self, sim_dt, wall_dt):
        self.s += sim_dt
        self.w += wall_dt


class TimedLLM:
    """Fake model whose reply takes (sim_dt, wall_dt) on the fake clock."""
    model = "m"

    def __init__(self, clock, sim_dt, wall_dt, replies=None):
        self.clock, self.sim_dt, self.wall_dt, self.replies = clock, sim_dt, wall_dt, list(replies or [])

    def chat(self, messages):
        t = self.clock.wall_now()
        self.clock.advance(self.sim_dt, self.wall_dt)
        r = self.replies.pop(0) if self.replies else {}
        return json.dumps(r), {"latency_s": self.wall_dt, "t_send": t, "t_done": t + self.wall_dt}

    def manifest(self):
        return {"model": "m"}


class SimTimeLatencyControlTests(unittest.TestCase):
    """Sim-clock target latency (user decision 2026-12-13; SPEC §25 metric: stop share while a goal is active).
    The agent gets the reply only when SIM time since send >= target; late replies are overruns."""

    def make(self, sim_dt, wall_dt, rate=0.5, **kw):
        c = FakeClock(rate=rate)
        llm = TargetLatencyLLM(TimedLLM(c, sim_dt, wall_dt, kw.pop("replies", None)), c.sim_now, poll_s=0.01,
                               wall_now=c.wall_now, sleep=c.sleep, **kw)
        return c, llm

    def test_reply_is_held_until_sim_target(self):
        c, llm = self.make(sim_dt=0.3, wall_dt=1.5, target_s=1.0)
        _, meta = llm.chat([])
        r = meta["latency_control"]
        self.assertFalse(r["overrun"])
        self.assertGreaterEqual(r["sim_s"], 1.0)
        self.assertLess(r["sim_s"], 1.0 + 0.01)
        self.assertAlmostEqual(r["llm_sim_s"], 0.3, places=3)
        self.assertAlmostEqual(r["llm_wall_s"], 1.5, places=3)
        self.assertAlmostEqual(r["hold_wall_s"], 1.4, delta=0.03)      # 0.7 sim s at 0.5x
        self.assertAlmostEqual(r["wall_s"], 2.9, delta=0.03)
        self.assertAlmostEqual(meta["t_done"], 1000.0 + r["wall_s"], delta=0.01)   # what the agent experienced
        self.assertAlmostEqual(meta["latency_s"], r["wall_s"], delta=0.01)

    def test_late_reply_is_an_overrun_released_at_once(self):
        c, llm = self.make(sim_dt=2.5, wall_dt=5.0, target_s=1.0)
        _, meta = llm.chat([])
        r = meta["latency_control"]
        self.assertEqual((r["overrun"], r["overrun_s"], r["hold_wall_s"], c.sleeps), (True, 1.5, 0.0, 0))
        self.assertEqual(r["sim_s"], 2.5)

    def test_sampled_targets_are_seeded_and_recorded(self):
        samples = [0.5, 1.0, 2.0, 4.0]
        a = self.make(0.1, 0.1, samples=samples, seed=7, source="dist.json:qwen4")[1]
        b = self.make(0.1, 0.1, samples=samples, seed=7, source="dist.json:qwen4")[1]
        ta = [a.chat([])[1]["latency_control"]["target_s"] for _ in range(6)]
        self.assertEqual(ta, [b.chat([])[1]["latency_control"]["target_s"] for _ in range(6)])
        self.assertTrue(set(ta) <= set(samples))
        m = a.manifest()["latency_control"]
        self.assertEqual((m["seed"], m["source"], m["samples_n"], m["mode"]), (7, "dist.json:qwen4", 4, "target_sim"))
        self.assertEqual(a.manifest()["model"], "m")

    def test_bad_arguments_are_refused(self):
        c = FakeClock()
        for kw in ({}, {"target_s": 1.0, "samples": [1.0]}, {"target_s": -1.0}, {"samples": [1.0, -0.5]}):
            with self.assertRaises(ValueError):
                TargetLatencyLLM(TimedLLM(c, 0, 0), c.sim_now, **kw)

    def test_stalled_sim_clock_raises_llm_error(self):
        c, llm = self.make(sim_dt=0.0, wall_dt=0.1, rate=0.0, target_s=1.0)
        llm.stall_wall_s = 0.5
        with self.assertRaises(LLMError) as cm:
            llm.chat([])
        self.assertEqual(cm.exception.code, "sim_clock_stalled")

    def test_summary_counts_overruns(self):
        recs = [{"target_s": 1.0, "sim_s": 1.0, "wall_s": 2.0, "llm_wall_s": 1.0, "overrun": False, "overrun_s": 0.0},
                {"target_s": 1.0, "sim_s": 1.6, "wall_s": 3.0, "llm_wall_s": 3.0, "overrun": True, "overrun_s": 0.6},
                {"target_s": 2.0, "sim_s": 2.2, "wall_s": 4.0, "llm_wall_s": 4.0, "overrun": True, "overrun_s": 0.2}]
        s = latency_control_summary(recs)
        self.assertEqual((s["calls"], s["overruns"], s["overrun_s_total"], s["overrun_s_max"], s["sim_s_median"]),
                         (3, 2, 0.8, 0.6, 1.6))
        self.assertIsNone(latency_control_summary([]))

    def test_agent_logs_latency_control_per_decision(self):
        """B-2 decision records carry target, sim and wall latency and the overrun flag."""
        c = FakeClock()
        nav = FakeNav()
        llm = TargetLatencyLLM(TimedLLM(c, 0.2, 0.4, [call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")]),
                               c.sim_now, target_s=0.5, wall_now=c.wall_now, sleep=c.sleep)
        events = []
        agent = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                      log=lambda e, **d: events.append((e, d)))
        self.assertEqual(agent.run("go to the sofa")["status"], "DONE")
        recs = [d["latency_control"] for e, d in events if e == "decision"]
        self.assertEqual(len(recs), 3)
        self.assertTrue(all(r["target_s"] == 0.5 and not r["overrun"] and r["sim_s"] >= 0.5 for r in recs))

    def test_decisions_without_latency_control_are_unchanged(self):
        agent, _, _, events = make_agent([call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")])
        agent.run("x")
        self.assertTrue(all("latency_control" not in d for e, d in events if e == "decision"))


class MapVersionTests(unittest.TestCase):
    """Environment v1.3 (CONDITIONS.md, user decision 2026-12-13): runs refuse to start unless Nav2's map is the
    versioned map file cell for cell."""

    def grid(self, data, origin=(0.0, 0.0)):
        return Grid(2, 2, 0.05, origin, list(data))

    def test_identical_map_matches(self):
        self.assertTrue(same_map(self.grid([FREE, OCCUPIED, UNKNOWN, FREE]), self.grid([FREE, OCCUPIED, UNKNOWN, FREE])))

    def test_one_cell_or_origin_difference_is_refused(self):
        ref = self.grid([FREE, OCCUPIED, UNKNOWN, FREE])
        self.assertFalse(same_map(self.grid([FREE, FREE, UNKNOWN, FREE]), ref))
        self.assertFalse(same_map(self.grid([FREE, OCCUPIED, UNKNOWN, FREE], origin=(0.05, 0.0)), ref))
        self.assertFalse(same_map(Grid(4, 1, 0.05, (0.0, 0.0), [FREE, OCCUPIED, UNKNOWN, FREE]), ref))

    def test_v13_map_file_differs_from_stock_only_in_the_two_lobby_boxes(self):
        """The committed v1.3 map: elevator doors closed (box A), recess opened (box B), nothing else changed."""
        root = Path(__file__).resolve().parents[1]
        v13 = Grid.from_map_yaml(root / "navagent" / "config" / "maps" / "office_v1.3.yaml")
        self.assertEqual(v13.state(-15.1, -4.5), "occupied")     # closed elevator door
        self.assertEqual(v13.state(-15.1, -7.5), "free")         # recess drawn solid in the stock map
        self.assertEqual(v13.state(-16.5, -7.5), "occupied")     # behind the recess: unchanged
        changes = json.loads((root / "experiments" / "v1.3_map" / "map_changes.json").read_text())
        self.assertTrue(changes["outside_boxes_unchanged"] and changes["reread_equals_written"])


import provenance as prov  # noqa: E402  (experiments/nav2_agent is on sys.path above)


class ProvenanceTests(unittest.TestCase):
    """Run manifests record uncommitted edits (2026-12-13: git_head alone missed the v1.3 map check)."""

    def test_clean_and_dirty_trees(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, check=True)  # noqa: E731
            git("init", "-q")
            git("config", "user.email", "t@example.invalid")
            git("config", "user.name", "t")
            (root / "a.py").write_text("x = 1\n")
            git("add", "a.py")
            git("commit", "-q", "-m", "init")
            (root / "run.log").write_text("untracked\n")          # untracked files are ignored
            self.assertEqual(prov.git_state(root), {"dirty": False, "modified": [], "diff_sha256": None})
            (root / "a.py").write_text("x = 2\n")
            s = prov.git_state(root)
            self.assertEqual((s["dirty"], s["modified"]), (True, ["a.py"]))
            self.assertEqual(len(s["diff_sha256"]), 64)

    def test_git_unavailable(self):
        def boom(*a, **k):
            raise OSError("no git")
        self.assertEqual(prov.git_state(Path("."), run=boom), {"dirty": None, "modified": None, "diff_sha256": None})


from navagent import rules as rb  # noqa: E402


class RuleBaselineTests(unittest.TestCase):
    """Rule baseline candidate classes (experiments/v2.1_stage4/RULE_BASELINE.md; user decision 2026-12-13,
    reply on docs/PROPOSAL_latency_axis.md item 3)."""

    def test_l1_instructions(self):
        self.assertEqual(rb.match_classes("去沙發那邊"), ["sofa"])
        self.assertEqual(rb.match_classes("帶我去接待櫃台"), ["reception desk"])
        self.assertEqual(rb.match_classes("Go to the sofa."), ["sofa"])

    def test_longest_match_wins(self):
        # rule 4: "desk" inside "information desk" does not count; "櫃台" inside "接待櫃台" counts once
        self.assertEqual(rb.match_classes("去服務台（information desk）"), ["information desk"])
        self.assertEqual(rb.match_classes("go to the reception desk"), ["reception desk"])

    def test_english_whole_word_and_union(self):
        self.assertEqual(rb.match_classes("the boxer"), [])          # rule 3: whole words only
        self.assertEqual(rb.match_classes("找椅子或桌子"), ["chair", "table"])  # rule 5: union

    def test_no_match_and_label_filter(self):
        self.assertEqual(rb.match_classes("我口渴了"), [])           # rule 6: empty -> S0
        self.assertEqual(rb.match_classes("去沙發", labels={"chair"}), [])

    def test_candidates_nearest_first(self):
        mem = SemanticMemory([MemoryObject("far", "sofa", (9, 9, 10, 10), "oracle"),
                              MemoryObject("near", "sofa", (1, 1, 2, 2), "oracle"),
                              MemoryObject("c", "chair", (0, 0, 1, 1), "oracle")], "oracle")
        self.assertEqual([o.id for o in rb.candidates("去沙發", mem, (0, 0))], ["near", "far"])


class InstantNav(FakeNav):
    """A drive that arrives at once (pose jumps to the goal)."""

    def navigate(self, pose):
        self.goals.append(pose)
        self.state = "succeeded"
        self._pose = (pose.x, pose.y, pose.yaw)


class SpeculationTests(unittest.TestCase):
    """S1/S1g speculation (experiments/v2.1_stage4/S1_RULES.md, fixed by the user 2026-12-13)."""

    def run_both(self, replies, instruction="去沙發", nav_cls=FakeNav):
        out = {}
        for strat in ("S0", "S1"):
            nav = nav_cls()
            llm = FakeLLM(list(replies), nav)
            ev = []
            agent = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                          log=lambda e, **d: ev.append((e, d)), strategy=strat)
            res = agent.run(instruction)
            out[strat] = (res, nav, llm, ev)
        return out

    def test_prompts_identical_to_s0_at_same_pose(self):
        """R10: with the pose unchanged, every prompt S1 sends equals S0's word for word (adopt path)."""
        o = self.run_both([call("find", label="sofa"), call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")])
        self.assertEqual(o["S0"][2].calls, o["S1"][2].calls)
        self.assertEqual(o["S1"][0]["status"], "DONE")
        self.assertEqual(len(o["S1"][1].goals), 1)              # R4: adopted, not resent
        self.assertEqual(o["S1"][2].states[0], "active")       # S1 drives during the first LLM call
        self.assertEqual(o["S0"][2].states[0], "idle")

    def test_wait_before_go_to_hides_speculation(self):
        """R10: a `wait` while the speculation is pending answers as S0 with no goal and does not block."""
        o = self.run_both([call("wait"), call("go_to", id="sofa_2"), call("wait"), call("done", id="sofa_2")])
        self.assertEqual(o["S0"][2].calls, o["S1"][2].calls)
        first_wait = [d for e, d in o["S1"][3] if e == "turn"][0]["result"]
        self.assertEqual(first_wait, {"drive": "idle"})

    def test_retarget(self):
        """R5: the LLM picks another object: a normal go_to, one retarget event, prompts still identical."""
        o = self.run_both([call("go_to", id="sofa_2"), call("wait"), call("done", id="sofa_2")])
        self.assertEqual(o["S0"][2].calls, o["S1"][2].calls)
        ev = [e for e, _ in o["S1"][3]]
        self.assertIn("retarget", ev)
        self.assertEqual(len(o["S1"][1].goals), 2)

    def test_arrived_speculation_is_hidden_then_adopted(self):
        """R7 + R10: an early arrival is not reported; after adoption `wait` reads succeeded."""
        nav = InstantNav()
        llm = FakeLLM([call("wait"), call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")], nav)
        ev = []
        agent = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                      log=lambda e, **d: ev.append((e, d)), strategy="S1")
        self.assertEqual(agent.run("去沙發")["status"], "DONE")
        turns = [d["result"] for e, d in ev if e == "turn"]
        self.assertEqual(turns[0], {"drive": "idle"})
        self.assertEqual(turns[2]["drive"], "succeeded")
        self.assertEqual(len(nav.goals), 1)
        self.assertTrue(any(e == "spec_arrival" for e, _ in ev))

    def test_s1g_gate_blocks_qualified_instruction(self):
        """G2: a demonstrative ("那邊") keeps S1g from speculating; S1 still speculates."""
        for strat, n_goals in (("S1g", 0), ("S1", 1)):
            nav = FakeNav()
            ev = []
            agent = Agent(FakeLLM([call("give_up", reason="x")], nav), SemanticMemory([SOFA, SOFA_FAR], "test"),
                          GoalValidator(open_room()), nav, log=lambda e, **d: ev.append((e, d)), strategy=strat)
            agent.run("去沙發那邊")
            self.assertEqual(len(nav.goals), n_goals, strat)
        gate = [d for e, d in ev if e == "s1g_gate"]
        self.assertEqual(gate, [])   # S1 never logs the gate
        nav = FakeNav()
        ev = []
        Agent(FakeLLM([call("give_up", reason="x")], nav), SemanticMemory([SOFA], "test"), GoalValidator(open_room()),
              nav, log=lambda e, **d: ev.append((e, d)), strategy="S1g").run("去沙發那邊")
        self.assertEqual([d["failed"] for e, d in ev if e == "s1g_gate"], ["G2"])

    def test_s1g_matches_s1_when_gate_passes_and_no_class_means_s0(self):
        nav1, nav2, nav3 = FakeNav(), FakeNav(), FakeNav()
        for nav, strat, ins in ((nav1, "S1", "去沙發"), (nav2, "S1g", "去沙發"), (nav3, "S1", "我口渴了")):
            Agent(FakeLLM([call("give_up", reason="x")], nav), SemanticMemory([SOFA, SOFA_FAR], "test"),
                  GoalValidator(open_room()), nav, strategy=strat).run(ins)
        self.assertEqual(nav1.goals, nav2.goals)
        self.assertEqual(len(nav1.goals), 1)
        self.assertEqual(nav3.goals, [])             # R1: no candidate -> no speculation

    def test_find_rank_logged(self):
        """S1_RULES.md section 4: the rank of each go_to target in the last find result (anchoring)."""
        agent, nav, llm, ev = make_agent([call("find", label="sofa"), call("go_to", id="sofa_2"), call("give_up", reason="x")])
        agent.run("x")
        self.assertEqual([d["find_rank"] for e, d in ev if e == "goal"], [2])

    def test_bad_strategy(self):
        with self.assertRaises(ValueError):
            make_agent([], log=None)[0].__class__(FakeLLM([]), SemanticMemory([], "t"), GoalValidator(open_room()),
                                                  FakeNav(), strategy="S2")


import resume as rsm  # noqa: E402  (experiments/nav2_agent is on sys.path above)


class ResumeTests(unittest.TestCase):
    """Runner resume after an interruption (user request 2026-12-13): finished episodes are kept, others rerun,
    and a resume with different conditions is refused."""

    def test_completed_summary(self):
        with tempfile.TemporaryDirectory() as d:
            done, partial, empty = Path(d, "a_t0.jsonl"), Path(d, "a_t1.jsonl"), Path(d, "a_t2.jsonl")
            done.write_text(json.dumps({"at": 1, "event": "start"}) + "\n"
                            + json.dumps({"at": 2, "event": "summary", "task": "a", "success": True}) + "\n")
            partial.write_text(json.dumps({"at": 1, "event": "start"}) + "\n" + '{"at": 2, "event": "tu')
            empty.write_text("")
            self.assertEqual(rsm.completed_summary(done), {"task": "a", "success": True})
            self.assertIsNone(rsm.completed_summary(partial))
            self.assertIsNone(rsm.completed_summary(empty))
            self.assertIsNone(rsm.completed_summary(Path(d, "missing.jsonl")))

    def test_resume_mismatch(self):
        old = {"tasks_sha256": "x", "trials": 3, "agent": {"strategy": "S1", "llm": {"target_s": 2.0}}, "git_head": "a"}
        same = {**old, "git_head": "b"}            # code provenance may differ; conditions may not
        other = {**old, "agent": {"strategy": "S0", "llm": {"target_s": 2.0}}}
        self.assertEqual(rsm.resume_mismatch(old, same), [])
        self.assertEqual(rsm.resume_mismatch(old, other), ["agent"])

    def test_resume_mismatch_ignores_tuple_vs_list(self):
        """Regression (2026-12-13): the stored manifest has lists where the live one has tuples
        (environment.costmap_probe.xy); that is not a condition change."""
        live = {"environment": {"costmap_probe": {"xy": (-6.05, -10.5), "value": 100}}}
        stored = json.loads(json.dumps(live))
        self.assertEqual(rsm.resume_mismatch(stored, live), [])
        live2 = {"environment": {"costmap_probe": {"xy": (-6.05, -10.5), "value": 0}}}
        self.assertEqual(rsm.resume_mismatch(stored, live2), ["environment"])


from navagent import reset as rst  # noqa: E402


class _Clk:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, d):
        self.t += d


class _ResetNav:
    """Fake backend: stops after stop_at s, AMCL converges loc_after s after an initial pose, the global costmap
    publishes every period s (sim time = wall time here)."""

    def __init__(self, clk, stop_at=0.2, loc_after=0.4, period=1.0, loc_err=0.0, std=0.05):
        self.c, self.stop_at, self.loc_after, self.period, self.loc_err, self.std = clk, stop_at, loc_after, period, loc_err, std
        self.sends, self.calls, self.sent_at = 0, [], None

    @property
    def speed(self):
        return (0.0, 0.0) if self.c.t >= self.stop_at else (0.3, 0.0)

    def cancel(self): self.calls.append("cancel")
    def reset_state(self): self.calls.append("reset_state")
    def sim_now(self): return self.c.t
    def clear_costmaps(self): self.calls.append("clear"); return True

    def set_initial_pose(self, x, y, yaw):
        self.sends += 1
        self.sent_at, self.goal = self.c.t, (x + self.loc_err, y, yaw)

    def amcl_pose(self):
        if self.sent_at is None or self.c.t < self.sent_at + self.loc_after:
            return None
        return (*self.goal, self.std, self.sent_at + self.loc_after)

    def _try_pose(self):
        a = self.amcl_pose()
        return None if a is None else a[:3]

    def global_costmap_stamp(self):
        return (self.c.t // self.period) * self.period


class _Sim:
    def reset(self, x, y, yaw_deg): return True


class ConvergeResetTests(unittest.TestCase):
    """Reset that waits for conditions (user approval 2026-12-13; navagent/reset.py C1-C3)."""

    def test_converges_faster_than_fixed(self):
        c = _Clk()
        nav = _ResetNav(c)
        r = rst.converge_reset(nav, _Sim(), 1.0, 2.0, 90, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertTrue(r["stop_ok"] and r["localise_ok"] and r["costmap_ok"])
        self.assertEqual(r["initial_pose_sends"], 1)
        self.assertLess(r["total_s"], 6.0)                  # fixed reset waits 6 s
        self.assertEqual(nav.calls, ["cancel", "reset_state", "clear"])

    def test_not_localised_hits_cap_and_resends(self):
        c = _Clk()
        nav = _ResetNav(c, loc_err=0.2)                     # AMCL settles 0.2 m off: C2 never holds
        r = rst.converge_reset(nav, _Sim(), 1.0, 2.0, 90, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertFalse(r["localise_ok"])
        self.assertGreaterEqual(r["localise_s"], rst.CAP["localise"])
        self.assertEqual(r["initial_pose_sends"], 3)        # every RESEND_S within the 3 s cap, as the fixed reset

    def test_wide_covariance_is_not_converged(self):
        c = _Clk()
        r = rst.converge_reset(_ResetNav(c, std=0.3), _Sim(), 0, 0, 0, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertFalse(r["localise_ok"])

    def test_costmap_needs_a_full_update_after_clear(self):
        c = _Clk()
        nav = _ResetNav(c, period=1.0)
        r = rst.converge_reset(nav, _Sim(), 0, 0, 0, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertTrue(r["costmap_ok"])
        self.assertGreaterEqual(r["costmap_s"], rst.GLOBAL_PERIOD_S - 0.5)   # not satisfied by a stale map

    def test_still_moving_hits_stop_cap(self):
        c = _Clk()
        r = rst.converge_reset(_ResetNav(c, stop_at=99), _Sim(), 0, 0, 0, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertFalse(r["stop_ok"])
        self.assertAlmostEqual(r["stop_s"], rst.CAP["stop"], delta=0.06)


import hashlib  # noqa: E402
from navagent import floors as flr  # noqa: E402


class FloorRuleTests(unittest.TestCase):
    """Oracle memory v2 floor rule (user decision 2026-12-13; experiments/memory_v2/FLOOR_RULE.md)."""

    def test_rule_edges(self):
        self.assertFalse(flr.on_robot_floor([-3.3, -0.3]))     # lower-level wall
        self.assertFalse(flr.on_robot_floor([-3.3, 0.0]))      # lower-level shaft wall, top at the floor
        self.assertTrue(flr.on_robot_floor([0.002, 0.047]))    # box cap lying on the robot's floor
        self.assertTrue(flr.on_robot_floor([-2.3, 2.3]))       # elevator door spanning both floors
        self.assertTrue(flr.on_robot_floor([2.023, 2.331]))    # box on a high shelf
        self.assertFalse(flr.on_robot_floor([3.3, 6.3]))       # upper level

    def test_memory_include(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "objects.json")
            p.write_text(json.dumps({"objects": [
                {"id": "a", "label": "water cooler", "box": [0, 0, 1, 1], "z": [-3.3, -2.2]},
                {"id": "b", "label": "water cooler", "box": [5, 0, 6, 1], "z": [0.0, 1.1]}]}))
            v1 = SemanticMemory.from_sim_dump(p)
            v2 = SemanticMemory.from_sim_dump(p, include=lambda o: flr.on_robot_floor(o["z"]))
            self.assertEqual(sorted(v1.objects), ["a", "b"])
            self.assertEqual(sorted(v2.objects), ["b"])

    def test_recorded_sha_matches(self):
        d = Path(__file__).resolve().parents[1]
        want = dict(reversed(l.split()) for l in (d / "experiments/memory_v2/FLOOR_RULE.sha256").read_text().splitlines())
        for name, h in want.items():
            p = d / name if "/" in name else d / "experiments/memory_v2" / name
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), h, name)


from navagent import floors_v21 as flr21  # noqa: E402
import memory_versions as mv  # noqa: E402  (experiments/nav2_agent)


class FloorRuleV21Tests(unittest.TestCase):
    """Oracle memory floor rule v2.1 (user decision 2026-12-13; experiments/memory_v2/FLOOR_RULE_v2.1.md)."""

    def test_confirmed_boundary_objects(self):
        self.assertFalse(flr21.on_robot_floor([-3.3, 0.0]))      # SM_WallsElevator4 / SM_WallStairs4: excluded
        self.assertTrue(flr21.on_robot_floor([0.002, 0.047]))    # SM_BoxPortableCapC2_467: kept
        self.assertFalse(flr21.on_robot_floor([-3.3, -0.3]))     # lower level
        self.assertFalse(flr21.on_robot_floor([3.3, 6.3]))       # upper level
        self.assertTrue(flr21.on_robot_floor([0.75, 0.752]))     # thin overlay on a table: kept (v2 dropped it)
        self.assertTrue(flr21.on_robot_floor([-2.3, 2.3]))       # spans both floors

    def test_versions(self):
        self.assertEqual(mv.floor_filter("v1"), (None, None))
        with self.assertRaises(ValueError):
            mv.floor_filter("v2")                                # superseded
        with self.assertRaises(ValueError):
            mv.floor_filter("v3")
        keep, rec = mv.floor_filter("v2.1")
        self.assertEqual(rec["version"], "v2.1")
        self.assertTrue(keep({"z": [0.0, 1.1]}) and not keep({"z": [-3.3, -2.2]}))
        self.assertIn("water-cooler-far", mv.DROPPED_TASKS["v2.1"])

    def test_changed_rule_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "experiments" / "memory_v2").mkdir(parents=True)
            (root / "navagent").mkdir()
            src = Path(__file__).resolve().parents[1]
            for rel in ("experiments/memory_v2/FLOOR_RULE_v2.1.md", "experiments/memory_v2/FLOOR_RULE_v2.1.sha256",
                        "navagent/floors_v21.py"):
                (root / rel).write_bytes((src / rel).read_bytes())
            mv.floor_filter("v2.1", root)                        # unchanged copy passes
            (root / "navagent/floors_v21.py").write_text("# edited\n")
            with self.assertRaises(ValueError):
                mv.floor_filter("v2.1", root)

    def test_m3_task_file_uses_v21(self):
        spec = json.loads((Path(__file__).resolve().parents[1] / "experiments/nav2_agent/tasks_m3.json").read_text())
        self.assertEqual((spec["version"], spec["defaults"]["memory_version"]), ("0.2.0", "v2.1"))


import shutdown as sd  # noqa: E402  (experiments/nav2_agent)
import signal as _signal  # noqa: E402
import subprocess as _subprocess  # noqa: E402
import os as _os  # noqa: E402


class ShutdownTests(unittest.TestCase):
    """Runner exits on SIGTERM and stops the processes it started (user request 2026-12-13, infrastructure).
    Regression: rclpy's SIGTERM handler shut ROS down but left the runner and its resource monitor running."""

    SCRIPT = r'''
import signal, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import shutdown
signal.signal(signal.SIGTERM, lambda *a: None)       # like rclpy: swallows SIGTERM, process keeps going
shutdown.install()                                   # installed after it, as in run_m1
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])   # stands in for resmon
print(child.pid, flush=True)
rc = 0
try:
    try:
        time.sleep(600)                              # stands in for an episode
    except shutdown.Terminated:
        rc = shutdown.EXIT_TERMINATED
finally:
    child.terminate(); child.wait(10)
sys.exit(rc)
'''

    def test_sigterm_ends_run_and_child(self):
        d = str(Path(__file__).resolve().parents[1] / "experiments" / "nav2_agent")
        p = _subprocess.Popen([_sys.executable, "-c", self.SCRIPT, d], stdout=_subprocess.PIPE, text=True)
        child = int(p.stdout.readline())
        p.send_signal(_signal.SIGTERM)
        self.assertEqual(p.wait(timeout=15), sd.EXIT_TERMINATED)
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            _os.kill(child, 0)                            # the child is gone (reaped by the runner)

    def test_runner_installs_handler_after_rosnav_and_cleans_up(self):
        src = (Path(__file__).resolve().parents[1] / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertLess(src.index('nav = RosNav("carter1")'), src.index("shutdown.install()"))
        self.assertIn("except shutdown.Terminated:", src)
        self.assertIn("atexit.register(stop_resmon, resmon)", src)


_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "find_order"))
import run_find_order as fo  # noqa: E402


class FindOrderTests(unittest.TestCase):
    """Find-order experiment harness (PROPOSAL_find_order.md, approved 2026-12-13): only the shown order and the
    distance field change; the choice and its class are recorded."""

    def test_shuffles_reproducible_and_never_identity(self):
        a, rec = fo.shuffles("info-desk", 2)
        self.assertEqual(a, fo.shuffles("info-desk", 2)[0])
        self.assertTrue(all(p == [1, 0] for p in a))
        self.assertTrue(any(not r["used"] for r in rec))      # skipped seeds are recorded

    def _run(self, order, distance, choose):
        mem = SemanticMemory([SOFA, SOFA_FAR, DESK], "test")
        llm = FakeLLM([call("find", label="sofa"), choose])
        ag = fo.RecordingAgent(llm, mem, None, fo.FixedNav(5.0, 5.0, 0.0), order=order, distance=distance,
                               task_id="t")
        res = ag.run("go to the sofa")
        shown = json.loads(llm.calls[1][-1]["content"])["objects"]
        return res, ag, shown

    def test_reverse_hidden_and_classes(self):
        res, ag, shown = self._run("R", "hidden", call("go_to", id="sofa_2"))
        self.assertEqual(res["status"], "GOTO_RECORDED")
        self.assertEqual([o["id"] for o in shown], ["sofa_2", "sofa_1"])
        self.assertTrue(all("distance_m" not in o for o in shown))
        self.assertEqual(fo.classify(ag.choice)["class"], "first")
        _, ag, shown = self._run("R", "shown", call("go_to", id="sofa_1"))
        self.assertIn("distance_m", shown[0])
        self.assertEqual(fo.classify(ag.choice)["class"], "nearest")
        _, ag, _ = self._run("O", "shown", call("go_to", id="sofa_1"))
        self.assertEqual(fo.classify(ag.choice)["class"], "first=nearest")

    def test_no_go_to_is_invalid(self):
        self.assertEqual(fo.classify(None)["class"], "invalid")


import sim_version  # noqa: E402  (experiments/nav2_agent)
import tempfile as _tempfile  # noqa: E402


class SimVersionTests(unittest.TestCase):
    """Runs record the Isaac Sim actually serving them (user request 2026-12-13): the install directory name
    (isaacsim-5.1.0) is not the version (it holds 6.2.0-rc.14)."""

    def _fake(self, root, procs):
        inst = Path(root) / "isaacsim-5.1.0"
        (inst / "kit/python/bin").mkdir(parents=True)
        (inst / "kit/python/bin/python3").write_text("")
        (inst / "VERSION").write_text("6.2.0-rc.14+release\n")
        (inst / "kit/kernel/config").mkdir(parents=True)
        (inst / "kit/kernel/config/kit-core.json").write_text(json.dumps({"app": {"tokens": {"kit_version": "110.4.0"}}}))
        proc = Path(root) / "proc"
        for pid, script in procs:
            d = proc / str(pid)
            d.mkdir(parents=True)
            (d / "cmdline").write_bytes(b"\0".join([str(inst / "kit/python/bin/python3").encode(), script.encode()]) + b"\0")
            _os.symlink(inst / "kit/python/bin/python3", d / "exe")
        (proc / "self").mkdir()
        return proc

    def test_reads_version_from_install_not_directory_name(self):
        with _tempfile.TemporaryDirectory() as t:
            r = sim_version.isaac_sim(self._fake(t, [(42, "scripts/navagent_sim.py")]))
            self.assertTrue(r["ok"])
            self.assertEqual((r["pid"], r["version"], r["kit_version"]), (42, "6.2.0-rc.14+release", "110.4.0"))
            self.assertTrue(r["install_root"].endswith("isaacsim-5.1.0"))

    def test_none_or_two_sims_is_not_ok(self):
        with _tempfile.TemporaryDirectory() as t:
            self.assertFalse(sim_version.isaac_sim(self._fake(t, [(7, "other.py")]))["ok"])
        with _tempfile.TemporaryDirectory() as t:
            self.assertFalse(sim_version.isaac_sim(self._fake(t, [(1, "navagent_sim.py"), (2, "navagent_sim.py")]))["ok"])

    def test_runner_refuses_unknown_sim_and_logs_per_episode(self):
        src = (Path(__file__).resolve().parents[1] / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertLess(src.index("isaac = sim_version.isaac_sim()"), src.index('nav = RosNav("carter1")'))
        self.assertIn('"isaac_sim": isaac', src)
        self.assertIn("isaac_sim=sim_version.isaac_sim()", src)


class StallNav(FakeNav):
    """Goal stays active and the robot never moves (stalled next to its target); sim clock advanced by the test."""

    def __init__(self, pose):
        super().__init__(pose, result="active")
        self.t = 0.0

    def now(self):
        return self.t


class SlowLLM(FakeLLM):
    """Each call takes ``steps`` x 0.05 wall s while the fake sim clock advances 1 s per step."""

    def __init__(self, replies, nav, steps=8):
        super().__init__(replies, nav)
        self.steps, self.returned = steps, []

    def chat(self, messages):
        for _ in range(self.steps):
            self.nav.t += 1.0
            time.sleep(0.05)
        out = super().chat(messages)
        self.returned.append(self.nav.t)
        return out


class V22Tests(unittest.TestCase):
    """agent v2.2 (experiments/v2.2/PROPOSAL, user approval 2026-12-13): C3 arrival during LLM generation,
    C4 instruction-pose find reference, find shadow log."""

    SCRIPT = [call("find", label="sofa"), call("go_to", id="sofa_1"), call("wait"), call("done", id="sofa_1")]

    def _agent(self, replies, nav=None, llm=None, **kw):
        nav = nav or FakeNav()
        llm = llm or FakeLLM(replies, nav)
        events = []
        ag = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                   log=lambda e, **d: events.append((e, d)), **kw)
        return ag, nav, llm, events

    def test_c4_s0_prompts_verbatim_identical(self):
        """C4 does not change S0: the robot has not moved when find runs, so every prompt is identical."""
        calls = {}
        for ref in ("current", "instruction"):
            ag, _, llm, _ = self._agent(list(self.SCRIPT), find_ref=ref)
            self.assertEqual(ag.run("go to the sofa")["status"], "DONE")
            calls[ref] = llm.calls
        self.assertEqual(calls["current"], calls["instruction"])

    def test_c4_instruction_ref_ignores_motion_before_find(self):
        """Counter-example: the robot moves next to sofa_2 before find; only find_ref=instruction keeps the
        ranking and distances of the instruction pose."""
        out = {}
        for ref in ("current", "instruction"):
            nav = FakeNav(pose=(6.5, 5.0, 0.0))            # 1.0 m from sofa_1, ~3.6 m from sofa_2
            llm = FakeLLM([call("find", label="sofa"), call("ask_user", question="x")], nav)
            orig = llm.chat

            def moving(messages, orig=orig, nav=nav):
                nav._pose = (1.5, 7.5, 0.0)                 # moved while the LLM was thinking
                return orig(messages)
            llm.chat = moving
            ag, _, _, events = self._agent(None, nav=nav, llm=llm, find_ref=ref)
            ag.run("go to the sofa")
            out[ref] = json.loads(llm.calls[1][3]["content"])["objects"]
            shadow = [d for e, d in events if e == "find_shadow"][0]
            self.assertEqual(shadow["instruction"]["ids"], ["sofa_1", "sofa_2"])
            self.assertEqual(shadow["current"]["ids"], ["sofa_2", "sofa_1"])
            self.assertEqual(shadow["find_ref"], ref)
        self.assertEqual([o["id"] for o in out["instruction"]], ["sofa_1", "sofa_2"])
        self.assertEqual(out["instruction"][0]["distance_m"], 1.0)
        self.assertEqual([o["id"] for o in out["current"]], ["sofa_2", "sofa_1"])

    def test_shadow_logged_in_s0_and_both_outputs_agree(self):
        """Shadow log in every group; in S0 the robot has not moved, so the two outputs are identical."""
        ag, _, llm, events = self._agent(list(self.SCRIPT))
        ag.run("go to the sofa")
        sh = [d for e, d in events if e == "find_shadow"]
        self.assertEqual(len(sh), 1)
        self.assertEqual(sh[0]["instruction"], sh[0]["current"])
        self.assertEqual(sh[0]["instruction"]["min_displayed"], ["sofa_1"])
        shown = json.loads(llm.calls[1][3]["content"])["objects"]
        self.assertEqual([o["id"] for o in shown], sh[0]["current"]["ids"])

    def test_shadow_min_displayed_includes_ties(self):
        from navagent.agent import _shadow
        r = {"objects": [{"id": "a", "distance_m": 4.3}, {"id": "b", "distance_m": 4.3}, {"id": "c", "distance_m": 4.7}]}
        self.assertEqual(_shadow(r)["min_displayed"], ["a", "b"])

    def test_c3_arrival_detected_during_llm_call(self):
        """C3: stalled within PROX_M of the target with the goal active: arrival is logged while the LLM is still
        generating (sim time < the call's return), not at the next agent tick."""
        res = {}
        for on in (False, True):
            nav = StallNav((6.5, 5.6, 0.0))                 # 0.4 m from sofa_1's box; never moves
            llm = SlowLLM([call("go_to", id="sofa_1"), call("ask_user", question="x")], nav)
            ag, _, _, events = self._agent(None, nav=nav, llm=llm, clock=nav.now, arrival_poll=on)
            ag.run("go to the sofa")
            arr = [d for e, d in events if e == "arrival"]
            res[on] = (arr, llm.returned)
        arr, returned = res[True]
        self.assertEqual(arr[0]["how"], "ARRIVED_BY_PROXIMITY")
        self.assertLess(arr[0]["sim_t"], returned[1])     # during the 2nd call
        arr_off, returned_off = res[False]
        self.assertEqual(arr_off[0]["sim_t"], returned_off[1])   # tick-based: only when the call returns

    def test_c3_without_arrival_prompts_identical(self):
        """C3 changes nothing when no arrival happens during a call (here Nav2 succeeds inside wait)."""
        calls = {}
        for on in (False, True):
            ag, _, llm, _ = self._agent(list(self.SCRIPT), arrival_poll=on)
            self.assertEqual(ag.run("go to the sofa")["status"], "DONE")
            calls[on] = llm.calls
        self.assertEqual(calls[False], calls[True])

    def test_c3_llm_error_propagates(self):
        ag, _, _, events = self._agent([LLMError("PROVIDER_ERROR")], arrival_poll=True)
        self.assertEqual(ag.run("go to the sofa")["status"], "LLM_ERROR")

    def test_manifest_records_v22_only_when_used(self):
        ag, *_ = self._agent([])
        self.assertNotIn("find_ref", ag.manifest())          # default runs: manifest unchanged
        ag, *_ = self._agent([], find_ref="instruction", arrival_poll=True)
        self.assertEqual((ag.manifest()["find_ref"], ag.manifest()["arrival_poll"]), ("instruction", True))

    def test_runner_refuses_dirty_tree_and_passes_flags(self):
        src = (Path(__file__).resolve().parents[1] / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertLess(src.index('if gs["dirty"] is not False:'), src.index('nav = RosNav("carter1")'))
        self.assertEqual(src.count("find_ref=args.find_ref"), 3)
        self.assertIn('if gs["dirty"] is not False:', (Path(__file__).resolve().parents[1] /
                                                         "experiments/nav2_agent/run_m3.py").read_text())


class DriftNav(FakeNav):
    """Every pose reading differs slightly (AMCL updates between reads)."""

    def pose(self):
        x, y, yaw = self._pose
        self._pose = (x + 0.01, y, yaw)
        return (x, y, yaw)


class V22bTests(unittest.TestCase):
    """agent v2.2 revisions (user decisions 2026-12-14): S1-v2.2 speculation and C4 share one pose reading and the
    same ordering; C3 arrival also polled inside wait; manifest provenance (vLLM image, untracked files)."""

    TIED = [MemoryObject("sofa_b", "sofa", (6.0, 4.5, 7.0, 5.5)), MemoryObject("sofa_a", "sofa", (3.0, 4.5, 4.0, 5.5)),
            MemoryObject("sofa_c", "sofa", (4.5, 6.0, 5.5, 7.0))]       # all exactly 1.0 m from (5, 5)

    def _run(self, objects, nav, **kw):
        llm = FakeLLM([call("find", label="sofa"), call("ask_user", question="x")], nav)
        events = []
        ag = Agent(llm, SemanticMemory(list(objects), "test"), GoalValidator(open_room()), nav,
                   log=lambda e, **d: events.append((e, d)), **kw)
        ag.run("go to the sofa")
        return events, json.loads(llm.calls[1][3]["content"])["objects"]

    def test_three_tied_candidates_spec_is_first_of_find(self):
        events, shown = self._run(self.TIED, FakeNav(pose=(5.0, 5.0, 0.0)), strategy="S1", find_ref="instruction")
        spec = [d for e, d in events if e == "spec_goal"][0]
        self.assertEqual([o["distance_m"] for o in shown], [1.0, 1.0, 1.0])
        self.assertEqual(spec["id"], shown[0]["id"])
        self.assertEqual(spec["id"], "sofa_a")

    def test_spec_and_find_reference_share_one_pose_reading(self):
        events, _ = self._run(self.TIED, DriftNav(pose=(5.0, 5.0, 0.0)), strategy="S1", find_ref="instruction")
        spec = [d for e, d in events if e == "spec_goal"][0]
        sh = [d for e, d in events if e == "find_shadow"][0]
        self.assertEqual(spec["start"], sh["instruction_pose"])
        events, _ = self._run(self.TIED, DriftNav(pose=(5.0, 5.0, 0.0)), strategy="S1")      # S1-old: own reading
        spec = [d for e, d in events if e == "spec_goal"][0]
        sh = [d for e, d in events if e == "find_shadow"][0]
        self.assertNotEqual(spec["start"], sh["instruction_pose"])

    def test_c3_arrival_polled_inside_wait(self):
        """C3 also inside wait: stalled within PROX_M, arrival within one poll of the rule holding (sim time runs 10x
        wall here), versus up to a 1 s tick without it."""
        lags = {}
        for on in (False, True):
            nav = StallNav((6.5, 5.6, 0.0))

            def wr(timeout_s, nav=nav):
                time.sleep(timeout_s)
                nav.t += 10 * timeout_s
                return nav.state
            nav.wait_result = wr
            llm = FakeLLM([call("go_to", id="sofa_1"), call("wait"), call("ask_user", question="x")], nav)
            events = []
            ag = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                       log=lambda e, **d: events.append((e, d)), clock=nav.now, arrival_poll=on)
            ag.run("go to the sofa")
            arr = [d for e, d in events if e == "arrival"]
            self.assertEqual(arr[0]["how"], "ARRIVED_BY_PROXIMITY")
            lags[on] = arr[0]["sim_t"] - 5.0          # first sample at t = 0 (go_to), still since then
        self.assertLessEqual(lags[True], 1.0 + 1e-6)  # one 0.1 s wall poll = 1 sim s here
        self.assertGreater(lags[False], lags[True])

    def test_provenance_untracked_and_vllm_image(self):
        class R:
            def __init__(self, out, rc=0):
                self.stdout, self.returncode = out, rc
        runs = iter([R("sha256:img\t2026-12-13T08:04:03Z\t0\n"), R('["vllm/vllm-openai@sha256:abc"]')])
        v = prov.vllm_image("c", run=lambda *a, **k: next(runs))
        self.assertEqual((v["image_id"], v["repo_digests"], v["restart_count"]), ("sha256:img", ["vllm/vllm-openai@sha256:abc"], 0))
        self.assertEqual(prov.vllm_image("c", run=lambda *a, **k: R("", 1))["error"], "inspect_failed")
        self.assertEqual(prov.untracked(Path("."), run=lambda *a, **k: R(" M a.py\n?? new.md\n?? d/x.json\n")),
                         ["d/x.json", "new.md"])

    def test_runners_record_provenance(self):
        root = Path(__file__).resolve().parents[1] / "experiments/nav2_agent"
        for name in ("run_m1.py", "run_m3.py"):
            self.assertIn('"git_untracked": untracked(ROOT), "vllm_image": vllm_image(args.vllm_container)',
                          (root / name).read_text())


import ast as _ast  # noqa: E402


class StartEventFieldsTests(unittest.TestCase):
    """Regression (dev run 2026-12-14): a trailing comment added with isaac_sim (ca76dda) swallowed
    est_pose_err_m, the start localisation error that v2.2 must record (PREDICTIONS_v2.2.md, C2)."""

    def test_start_event_keywords(self):
        root = Path(__file__).resolve().parents[1] / "experiments/nav2_agent"
        need = {"run_m1.py": {"est_pose_err_m", "isaac_sim", "reset", "costmaps_cleared", "start_dist_m"},
                "run_m3.py": {"isaac_sim", "reset"}}
        for name, want in need.items():
            tree = _ast.parse((root / name).read_text())
            calls = [n for n in _ast.walk(tree) if isinstance(n, _ast.Call) and getattr(n.func, "id", None) == "emit"
                     and n.args and isinstance(n.args[0], _ast.Constant) and n.args[0].value == "start"]
            self.assertEqual(len(calls), 1, name)
            self.assertLessEqual(want, {k.arg for k in calls[0].keywords}, name)


_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "v2.2"))
import analyze_v22 as av  # noqa: E402


def _sh(ids, dists, cur_ids=None, cur_d=None, ref="current"):
    def out(i, d):
        return {"ids": i, "distance_m": d, "min_displayed": [x for x, v in zip(i, d) if v == min(d)]}
    return {"event": "find_shadow", "find_ref": ref, "instruction": out(ids, dists),
            "current": out(cur_ids or ids, cur_d or dists)}


def _go(i):
    return {"event": "turn", "call": {"tool": "go_to", "args": {"id": i}}}


class AnalyzeV22Tests(unittest.TestCase):
    """v2.2 analysis on fake logs (PREDICTIONS_v2.2.md definitions; user request 2026-12-14)."""

    def test_tie_expected_is_first_listed(self):
        e = av.episode([_sh(["a", "b", "c"], [4.3, 4.3, 4.7]), _go("b")])
        self.assertEqual((e["first_expected"], e["first_ties"]), ("a", ["a", "b"]))
        c = av.cell([e])
        self.assertEqual((c["deviation"], c["deviation_ties"]), (1, 0))     # deviates; not in the tie version

    def test_go_to_without_find_is_counted_separately(self):
        c = av.cell([av.episode([_go("a")])])
        self.assertEqual((c["no_find"], c["deviation"], c["deviation_ties"]), (1, 0, 0))
        self.assertEqual(c["go_to_eq_expected"], "0/0")

    def test_multiple_finds_use_last_before_go_to(self):
        e = av.episode([_sh(["a", "b"], [1.0, 2.0]), _sh(["b", "a"], [0.5, 0.9]), _go("b")])
        self.assertEqual(e["first_expected"], "b")
        self.assertEqual(av.cell([e])["deviation"], 0)

    def test_retarget_classes_and_spec_not_first(self):
        spec = {"event": "spec_goal", "id": "s"}
        rt = {"event": "retarget", "id": "s", "to": "x"}
        e = av.episode([spec, _sh(["s", "x"], [1.0, 2.0]), rt, _go("x")])           # to != expected -> (a)
        self.assertEqual(av.cell([e])["a"], 1)
        e = av.episode([spec, _sh(["x", "s"], [1.0, 1.2]), rt, _go("x")])           # to == expected, spec 2nd -> (b)
        c = av.cell([e])
        self.assertEqual((c["b"], c["b_spec_not_first"]), (1, 1))

    def test_seen_output_and_shadow_agreement(self):
        e = av.episode([_sh(["a", "b"], [1.0, 2.0], ["b", "a"], [0.5, 1.5], ref="current"), _go("b")])
        c = av.cell([e])
        self.assertEqual((c["go_to_eq_seen_expected"], c["go_to_eq_expected"], c["shadow_agree"]), ("1/1", "0/1", "0/1"))

    def test_groups_from_manifest(self):
        self.assertEqual(av.group_of({"strategy": "S0"}), "S0")
        self.assertEqual(av.group_of({"strategy": "S1"}), "S1-old")
        self.assertEqual(av.group_of({"strategy": "S1", "find_ref": "instruction"}), "S1-v2.2")

    def test_s0_majority_over_both_L_and_tie_fallback(self):
        def run(root, name, agent, L, eps):
            d = Path(root) / name
            d.mkdir()
            (d / "manifest.json").write_text(json.dumps({"agent": {**agent, "llm": {"latency_control": {"target_s": L}}}}))
            for i, (task, choice) in enumerate(eps):
                ev = [_sh([choice, "z"], [1.0, 2.0]), _go(choice), {"event": "summary"}]
                (d / f"{task}_t{i}.jsonl").write_text("\n".join(json.dumps(x) for x in ev) + "\n")
            return d
        with _tempfile.TemporaryDirectory() as t:
            runs = [run(t, "s0a", {"strategy": "S0"}, 4, [("sofa-behind", "p"), ("sofa-behind", "p"), ("info-desk", "u")]),
                    run(t, "s0b", {"strategy": "S0"}, 8, [("sofa-behind", "q"), ("info-desk", "v")]),
                    run(t, "v22", {"strategy": "S1", "find_ref": "instruction"}, 4, [("sofa-behind", "p")])]
            out = av.analyse(runs)
        self.assertEqual(out["s0_majority"]["sofa-behind"]["id"], "p")                 # 2 of 3 over both L
        self.assertEqual(out["s0_majority"]["info-desk"]["source"], "L1 (no majority)")
        self.assertEqual(out["v22_vs_s0_majority"]["S1-v2.2"]["main_total"], "1/1")


_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "v2.1_stage4"))
import arrival_lag as _al  # noqa: E402


class ArrivalLagSummaryTests(unittest.TestCase):
    """Regression (v2.2 dev run 2026-12-14): a cell without any logged arrival crashed the summary."""

    def test_empty_cell(self):
        s = _al.summarise([])
        self.assertEqual((s["n"], s["blocking_median_rule_at_10hz"], s["lag_over_1s"], s["lag_measured"]), (0, None, 0, 0))

    def test_unmeasurable_lag_is_not_counted(self):
        s = _al.summarise([{"lag_sim_s": None, "blocking": 0.1, "blocking_rule": 0.1},
                           {"lag_sim_s": 1.5, "blocking": 0.3, "blocking_rule": 0.2}])
        self.assertEqual((s["lag_measured"], s["lag_over_1s"], s["blocking_median_rule_at_10hz"]), (1, 1, 0.15))

    def test_skipped_episodes_listed(self):
        with _tempfile.TemporaryDirectory() as t:
            d = Path(t) / "r"
            d.mkdir()
            (d / "manifest.json").write_text(json.dumps({"agent": {"strategy": "S0", "llm": {"latency_control": {"target_s": 4}}}}))
            (d / "sofa-behind_t0.jsonl").write_text(json.dumps(_go("a")) + "\n")          # no summary: unfinished
            out = av.analyse([d])
        self.assertEqual(out["skipped_no_summary"], {"n": 1, "files": ["r/sofa-behind_t0.jsonl"]})


class ArrivalLagMergeTests(unittest.TestCase):
    """v2.2 runs one dir per (group, L, rep): arrival_lag merges runs with the same group and L (2026-12-14)."""

    def test_run_key(self):
        m = lambda **a: {"agent": {**a, "llm": {"latency_control": {"target_s": 4.0}}}}
        self.assertEqual(_al.run_key(m(strategy="S0", find_ref="current")), "S0 L=4.0")
        self.assertEqual(_al.run_key(m(strategy="S1", find_ref="current")), "S1-old L=4.0")
        self.assertEqual(_al.run_key(m(strategy="S1", find_ref="instruction")), "S1-v2.2 L=4.0")
        self.assertEqual(_al.run_key(m(strategy="S1")), "S1 L=4.0")              # stage-4 runs: key unchanged
