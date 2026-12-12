"""Tests for the v2 core (SPEC Part IV). Fake LLM and fake navigation only: no ROS 2, no model service."""
from __future__ import annotations

import json
import math
import re
import struct
import tempfile
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from navagent.agent import Agent, ContractError, parse_reply
from navagent.goals import BODY_OFFSET, STANDOFF, GoalError, GoalValidator, Pose
from navagent.llm import ChatClient, LLMError
from navagent.memory import MemoryObject, SemanticMemory
from navagent.occupancy import FREE, OCCUPIED, Grid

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
        first, second = events[0][1]["result"], events[1][1]["result"]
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


class StaticTests(unittest.TestCase):
    def test_only_the_adapter_imports_ros(self):
        """NTB-8: core modules are stdlib-only; rclpy and ROS messages live in ros_backend.py."""
        ros = re.compile(r"^\s*(import|from)\s+(rclpy|tf2_ros|nav2_msgs|nav_msgs|geometry_msgs)\b", re.M)
        for f in PKG.glob("*.py"):
            if f.name != "ros_backend.py":
                self.assertIsNone(ros.search(f.read_text()), f.name)

    def test_no_shell_execution_in_package(self):
        for f in PKG.glob("*.py"):
            text = f.read_text()
            for forbidden in ("import subprocess", "os.system", "os.exec", "os.spawn", "import pty"):
                self.assertNotIn(forbidden, text, f.name)


if __name__ == "__main__":
    unittest.main()
