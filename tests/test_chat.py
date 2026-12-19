"""Chat front end (branch ui-chat, user request 2026-12-20, part 2 item 10): mock backend, fake model only.

Cases asked for: plain, relation, two steps, unanswerable, ask back then answer, /stop mid-way, single intent falling
back to multi-turn. Plus: confirm-each-move, commands, the API key never reaching the log, OpenAI-style body."""
from __future__ import annotations

import http.server
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from navagent import chat, mock
from navagent.agent import SYSTEM_SI


class FakeLLM:
    """Scripted model: ``si`` answers single-intent prompts in order, ``multi`` answers multi-turn prompts in order."""

    def __init__(self, si=(), multi=(), delay_s: float = 0.0):
        self.si, self.multi, self.delay_s = list(si), list(multi), delay_s
        self.calls: list[list[dict]] = []

    def chat(self, messages):
        self.calls.append(list(messages))
        if self.delay_s:
            time.sleep(self.delay_s)
        q = self.si if messages[0]["content"] == SYSTEM_SI else self.multi
        if not q:
            return json.dumps({"tool": "give_up", "args": {"reason": "script ended"}}), {}
        item = q.pop(0)
        return (item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)), {}

    def manifest(self):
        return {"fake": True}


def intent(*steps, unanswerable=None):
    out = []
    for s in steps:
        cls, _, ref = s.partition("@")
        out.append({"class": cls, "relation": {"type": "near", "ref": ref} if ref else None})
    return {"steps": out, "unanswerable": unanswerable}


def tool(name, **args):
    return {"tool": name, "args": args, "note": ""}


class ChatCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lines: list[str] = []

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, llm, speed=40.0, **kw):
        self.nav = mock.MockNav(speed=speed)
        kw.setdefault("progress_s", 0)
        s = chat.ChatSession(llm, mock.demo_memory(), mock.demo_validator(), self.nav, out=self.lines.append,
                             log_dir=Path(self.tmp.name), **kw)
        return s

    def run_one(self, s, text, timeout=20.0):
        s.handle_line(text)
        self.assertTrue(s.wait_idle(timeout), "instruction did not finish")
        return s.outcomes[-1]

    def near(self, oid, limit=1.0):
        x, y, _ = self.nav.pose()
        d = mock.demo_memory().get(oid).dist(x, y)
        self.assertLessEqual(d, limit, f"{oid} is {d:.2f} m away")

    def log(self, s):
        return [json.loads(line) for line in s.log_path.read_text(encoding="utf-8").splitlines()]


class TestChatCases(ChatCase):
    def test_plain(self):
        """Plain instruction, single intent with gated move-first: moves first, confirms, arrives."""
        s = self.session(FakeLLM(si=[intent("sofa")]))
        out = self.run_one(s, "去沙發")
        self.assertEqual(out["status"], "DONE")
        self.near("sofa_lobby")
        self.assertIn("先往〈沙發〉移動，確認中", self.lines)
        self.assertIn("已確認目標：〈沙發〉", self.lines)
        self.assertIn("已到達〈沙發〉", self.lines)
        self.assertEqual(self.lines[-1], "完成。")
        self.assertFalse(any("sofa_lobby" in ln for ln in self.lines), "object ids only with --verbose")

    def test_relation(self):
        """Relation: the plant next to the sofa, not the nearest plant."""
        s = self.session(FakeLLM(si=[intent("plant@sofa")]))
        out = self.run_one(s, "沙發旁邊的盆栽")
        self.assertEqual(out["status"], "DONE")
        self.near("plant_by_sofa")
        self.assertNotIn("先往〈盆栽〉移動，確認中", self.lines)

    def test_relation_retarget_explained(self):
        """Move-first picked the nearest table; the intent says the one next to the chairs: say so and why."""
        s = self.session(FakeLLM(si=[intent("table@chair")]), speed=2.0)
        out = self.run_one(s, "去桌子")
        self.assertEqual(out["status"], "DONE")
        self.near("table_meeting")
        self.assertIn("先往〈桌子〉移動，確認中", self.lines)
        self.assertIn("改去〈桌子〉：你要的是〈椅子〉旁邊的那一個", self.lines)

    def test_two_steps(self):
        s = self.session(FakeLLM(si=[intent("water cooler", "sofa")]))
        out = self.run_one(s, "先去飲水機再去沙發")
        self.assertEqual(out["status"], "DONE")
        self.near("sofa_lobby")
        self.assertIn("已確認目標：依序 〈飲水機〉 → 〈沙發〉", self.lines)
        arrived = [ln for ln in self.lines if ln.startswith("已到達")]
        self.assertEqual(arrived, ["已到達〈飲水機〉", "已到達〈沙發〉"])

    def test_unanswerable(self):
        """Not something to answer: no goal is sent, the reason is shown."""
        s = self.session(FakeLLM(si=[intent(unanswerable="The memory only covers this floor.")]))
        out = self.run_one(s, "帶我去二樓")
        self.assertEqual(out["status"], "NOT_FOUND")
        self.assertEqual(self.nav.goals, [])
        self.assertEqual(self.lines[-1], "做不到：The memory only covers this floor.")

    def test_ask_back_then_answer(self):
        """Multi-turn: ask_user shows the question, waits, the answer goes back to the model, the loop continues."""
        llm = FakeLLM(multi=[tool("ask_user", question="哪一張桌子？"), tool("find", label="table", near="chair"),
                             tool("go_to", id="table_meeting"), tool("wait"), tool("done", id="table_meeting")])
        s = self.session(llm, mode="multi")
        s.handle_line("去桌子")
        for _ in range(200):
            if s.waiting_for():
                break
            time.sleep(0.02)
        self.assertEqual(s.waiting_for(), "需要你確認：哪一張桌子？")
        s.handle_line("會議室那張")
        self.assertTrue(s.wait_idle(20))
        self.assertEqual(s.outcomes[-1]["status"], "DONE")
        self.near("table_meeting")
        answered = json.loads(llm.calls[1][-1]["content"])
        self.assertEqual(answered, {"user_answer": "會議室那張"})
        self.assertIn("在記憶裡找〈椅子〉旁邊的〈桌子〉", self.lines)

    def test_stop_midway(self):
        """/stop while driving: the goal is canceled at once and the robot stays where it stopped."""
        s = self.session(FakeLLM(si=[intent("water cooler")], delay_s=0.3), speed=0.5)
        s.handle_line("去飲水機")
        time.sleep(1.0)
        s.handle_line("/stop")
        self.assertEqual(self.nav.nav_state(), "canceled")
        p1 = self.nav.pose()
        self.assertTrue(s.wait_idle(10))
        time.sleep(0.3)
        self.assertEqual(self.nav.pose(), p1)
        self.assertEqual(s.outcomes[-1]["stopped"], "user")
        self.assertIn("已停止：目標已取消，車子停下。", self.lines)
        self.assertNotIn("完成。", self.lines)

    def test_stop_during_model_call(self):
        """/stop while the model is answering: no goal is sent afterwards (S0: no move-first goal either)."""
        s = self.session(FakeLLM(si=[intent("sofa")], delay_s=0.5), strategy="S0")
        s.handle_line("去沙發")
        time.sleep(0.1)
        s.handle_line("/stop")
        self.assertTrue(s.wait_idle(10))
        self.assertEqual(self.nav.goals, [])

    def test_single_intent_falls_back(self):
        """An invalid intent (F-INVALID) hands over to the multi-turn loop; the screen says so."""
        llm = FakeLLM(si=["not json"], multi=[tool("find", label="sofa"), tool("go_to", id="sofa_lobby"), tool("wait"),
                                              tool("done", id="sofa_lobby")])
        s = self.session(llm)
        out = self.run_one(s, "我要休息")
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["fallback"], "F-INVALID")
        self.assertIn("改成一步一步問模型（看不懂模型的回覆）", self.lines)
        first_multi = json.loads(llm.calls[1][1]["content"])
        self.assertEqual(first_multi["single_intent"]["failure"], "F-INVALID")
        self.near("sofa_lobby")

    def test_fallback_on_stuck_drive(self):
        """A drive that fails (F-STUCK) also falls back to multi-turn."""
        llm = FakeLLM(si=[intent("sofa")], multi=[tool("give_up", reason="cannot get there")])
        s = self.session(llm, speed=1.0, strategy="S0")
        self.nav.fail_after_s = 0.3
        out = self.run_one(s, "去沙發")
        self.assertEqual(out["fallback"], "F-STUCK")
        self.assertIn("改成一步一步問模型（車子卡住了）", self.lines)
        self.assertEqual(self.lines[-1], "做不到：cannot get there")


class TestConfirmAndCommands(ChatCase):
    def answer_when_asked(self, s, text):
        for _ in range(300):
            if s.waiting_for():
                s.handle_line(text)
                return
            time.sleep(0.02)
        self.fail("no prompt")

    def test_confirm_yes(self):
        s = self.session(FakeLLM(si=[intent("sofa")]), confirm_each_move=True, strategy="S0")
        s.handle_line("去沙發")
        self.answer_when_asked(s, "y")
        self.assertTrue(s.wait_idle(20))
        self.assertEqual(s.outcomes[-1]["status"], "DONE")
        self.assertTrue(any(ln.startswith("要開往〈沙發〉附近嗎？") for ln in self.lines))

    def test_confirm_no_sends_nothing(self):
        s = self.session(FakeLLM(si=[intent("sofa")]), confirm_each_move=True)
        s.handle_line("去沙發")
        self.answer_when_asked(s, "n")
        self.assertTrue(s.wait_idle(20))
        self.assertEqual(self.nav.goals, [])
        self.assertEqual(s.outcomes[-1]["stopped"], "declined")
        self.assertEqual(self.lines[-1], "已取消：你沒有同意這次移動，車子不動。")

    def test_commands(self):
        s = self.session(FakeLLM(si=[intent("sofa")], delay_s=0.4), speed=1.0)
        s.handle_line("/help")
        self.assertTrue(any("/stop" in ln for ln in self.lines))
        s.handle_line("/mode multi")
        self.assertEqual(s.mode, "multi")
        s.handle_line("/mode single")
        s.handle_line("/mode x")
        self.assertIn("用法：/mode single 或 /mode multi", self.lines)
        s.handle_line("去沙發")
        s.handle_line("去桌子")
        self.assertIn("還在執行上一個指令。要換指令請先 /stop。", self.lines)
        s.handle_line("/status")
        self.assertIn("狀態：執行中", self.lines)
        s.handle_line("/nope")
        self.assertIn("不認得的指令，打 /help 看用法", self.lines)
        self.assertFalse(s.handle_line("/exit"))
        self.assertFalse(s.busy())
        self.assertEqual(self.lines[-1], "再見。")

    def test_verbose_shows_ids(self):
        s = self.session(FakeLLM(si=[intent("sofa")]), verbose=True)
        self.run_one(s, "去沙發")
        self.assertTrue(any("sofa_lobby" in ln for ln in self.lines))

    def test_log_has_events_and_no_key(self):
        """The session log holds every status and agent event; the API key never reaches it (CLAUDE.md)."""
        os.environ["NAVAGENT_TEST_KEY"] = "sk-test-secret-value-123"
        try:
            ep = chat.EndpointClient("http://127.0.0.1:9/v1", "m", key_env="NAVAGENT_TEST_KEY")
            self.assertTrue(ep.has_key)
            self.assertNotIn("sk-test", json.dumps(ep.manifest()))
            self.assertNotIn("sk-test", repr(ep._opener.handlers))
            s = chat.ChatSession(FakeLLM(si=[intent("sofa")]), mock.demo_memory(), mock.demo_validator(),
                                 mock.MockNav(speed=40), out=self.lines.append, log_dir=Path(self.tmp.name),
                                 progress_s=0)
            s._record("session_llm", llm=ep.manifest())
            self.run_one(s, "去沙發")
        finally:
            del os.environ["NAVAGENT_TEST_KEY"]
        text = s.log_path.read_text(encoding="utf-8")
        self.assertNotIn("sk-test", text)
        kinds = {r["kind"] for r in self.log(s)}
        self.assertTrue({"session", "user", "instruction", "event", "status", "outcome"} <= kinds)

    def test_progress_line(self):
        s = self.session(FakeLLM(si=[intent("water cooler")]), speed=2.0, progress_s=0.5)
        self.run_one(s, "去飲水機")
        self.assertTrue(any(ln.startswith("行駛中，剩餘約") for ln in self.lines))

    def test_shown_strips_control_characters(self):
        self.assertEqual(chat.shown("a\x1b[31mb\x07c"), "a[31mbc")


class _Handler(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append({"auth": self.headers.get("Authorization"), "body": body})
        out = json.dumps({"model": body["model"], "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


class TestEndpointClient(unittest.TestCase):
    def setUp(self):
        _Handler.seen = []
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/v1"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_key_from_env_and_openai_body(self):
        os.environ["NAVAGENT_TEST_KEY"] = "k-123"
        try:
            ep = chat.EndpointClient(self.url, "m", key_env="NAVAGENT_TEST_KEY", api_style="openai")
        finally:
            del os.environ["NAVAGENT_TEST_KEY"]
        ep.chat([{"role": "user", "content": "hi"}])
        got = _Handler.seen[-1]
        self.assertEqual(got["auth"], "Bearer k-123")
        self.assertEqual(set(got["body"]), {"model", "messages", "max_tokens", "temperature", "top_p",
                                            "response_format"})

    def test_no_key_no_header_and_vllm_body(self):
        ep = chat.EndpointClient(self.url, "m", key_env="NAVAGENT_TEST_KEY_UNSET")
        ep.chat([{"role": "user", "content": "hi"}])
        got = _Handler.seen[-1]
        self.assertIsNone(got["auth"])
        self.assertEqual(got["body"]["chat_template_kwargs"], {"enable_thinking": False})


if __name__ == "__main__":
    unittest.main()
