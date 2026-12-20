"""Round 3 of branch ui-chat (user request 2026-12-20): what the chat shows of the model's own words.
1. "做不到" shows a fixed Traditional Chinese explanation chosen by the outcome code; the model's reason only with
   --verbose (unconverted).
2. Model text shown to the user (the ask_user question) is converted Simplified -> Traditional (Taiwan) when the user
   typed Chinese, shown as is when the user typed English; the log keeps the original.
Fakes only: tests/fake_openai_server.py with lang_style "mirror" (keyword rule, not a model) and a stand-in converter;
the real OpenCC is exercised only if it happens to be installed."""
from __future__ import annotations

import ast
import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock as umock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_openai_server  # noqa: E402

from navagent import chat, doctor, mock, zh  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def fake_to_tw(text: str) -> str:
    """Stand-in for OpenCC s2twp: marks the text so the test sees whether and where it was applied."""
    return "〔繁〕" + text


class TestHasCjk(unittest.TestCase):
    def test_detect(self):
        self.assertTrue(zh.has_cjk("帶我去那邊"))
        self.assertTrue(zh.has_cjk("go to the 沙發"))
        self.assertFalse(zh.has_cjk("take me over there"))
        self.assertFalse(zh.has_cjk(""))

    def test_without_opencc_text_is_unchanged(self):
        with umock.patch.dict(zh._state, {"conv": None}):
            self.assertFalse(zh.available())
            self.assertEqual(zh.to_tw(fake_openai_server.HANS["ask"]), fake_openai_server.HANS["ask"])

    @unittest.skipIf(zh.package() != ("OpenCC", zh.OPENCC_PIN), "OpenCC 1.4.2 not installed (optional extra 'zh')")
    def test_real_opencc_s2twp(self):
        self.assertEqual(zh.to_tw(fake_openai_server.HANS["ask"]), "請問您想讓我帶您去哪個地方？例如沙發、桌子、飲水機。")
        self.assertEqual(zh.to_tw("软件 打印机 视频"), "軟體 印表機 影片")


class Base(unittest.TestCase):
    lang_style = "mirror"

    @classmethod
    def setUpClass(cls):
        cls.srv, cls.url = fake_openai_server.serve(lang_style=cls.lang_style)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def make(self, mode="multi", verbose=False, convert=fake_to_tw):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lines: list[str] = []
        self.s = chat.ChatSession(chat.EndpointClient(self.url, fake_openai_server.MODEL), mock.demo_memory(),
                                  mock.demo_validator(), mock.MockNav(speed=40), mode=mode, verbose=verbose,
                                  out=self.lines.append, log_dir=Path(self.tmp.name), progress_s=0, convert=convert)
        return self.s

    def run_one(self, text, answers=()):
        self.s.handle_line(text)
        for a in answers:
            t0 = time.time()
            while self.s.waiting_for() is None and self.s.busy() and time.time() - t0 < 20:
                time.sleep(0.02)
            self.assertIsNotNone(self.s.waiting_for(), "expected a question")
            self.s.handle_line(a)
        self.assertTrue(self.s.wait_idle(20))
        return self.s.outcomes[-1]

    def log(self):
        return [json.loads(x) for x in self.s.log_path.read_text().splitlines()]


class TestQuestionDisplay(Base):
    def test_chinese_input_question_converted_log_keeps_original(self):
        self.make()
        out = self.run_one("帶我去那邊", answers=["沙發"])
        self.assertEqual(out["status"], "DONE")
        self.assertIn("需要你確認：〔繁〕" + fake_openai_server.HANS["ask"], self.lines)
        recs = self.log()
        mt = [r for r in recs if r["kind"] == "model_text"]
        self.assertEqual(mt, [{**mt[0], "original": fake_openai_server.HANS["ask"],
                               "shown": "〔繁〕" + fake_openai_server.HANS["ask"]}])
        turn = [r for r in recs if r.get("event") == "turn" and r["call"]["tool"] == "ask_user"][0]
        self.assertEqual(turn["call"]["args"]["question"], fake_openai_server.HANS["ask"])

    def test_english_input_question_shown_as_is(self):
        self.make()
        calls = []
        self.s._to_tw = lambda t: calls.append(t) or t
        out = self.run_one("take me over there", answers=["sofa"])
        self.assertEqual(out["status"], "DONE")
        self.assertIn("需要你確認：" + fake_openai_server.EN["ask"], self.lines)
        self.assertEqual(calls, [])

    def test_without_opencc_simplified_shown_unchanged(self):
        self.make(convert=None)
        with umock.patch.dict(zh._state, {"conv": None}):
            self.run_one("帶我去那邊", answers=["沙發"])
        self.assertIn("需要你確認：" + fake_openai_server.HANS["ask"], self.lines)


class TestFixedReasons(Base):
    def test_refusal_fixed_text_not_model_words(self):
        self.make(mode="single")
        out = self.run_one("帶我去二樓")
        self.assertEqual(out["status"], "NOT_FOUND")
        self.assertEqual(self.lines[-1], "做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令")
        self.assertFalse(any(fake_openai_server.HANS["refuse"] in x for x in self.lines))
        self.assertEqual([r for r in self.log() if r["kind"] == "outcome"][0]["unanswerable"],
                         fake_openai_server.HANS["refuse"])

    def test_refusal_english_input_same_fixed_text(self):
        self.make(mode="single")
        self.run_one("take me upstairs")
        self.assertEqual(self.lines[-1], "做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令")

    def test_verbose_appends_original_unconverted(self):
        self.make(mode="single", verbose=True)
        self.run_one("帶我去二樓")
        self.assertEqual(self.lines[-1], "做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令"
                                         f"（模型原文：{fake_openai_server.HANS['refuse']}）")

    def test_gave_up_fixed_text(self):
        self.make()
        out = self.run_one("帶我去那邊", answers=["隨便"])
        self.assertEqual(out["status"], "GAVE_UP")
        self.assertEqual(self.lines[-1], "做不到：模型判斷這個指令完成不了")
        self.assertFalse(any(fake_openai_server.HANS["give_up"] in x for x in self.lines))

    def test_english_ui(self):
        self.make(mode="single")
        self.s.lang, self.s.m = "en", chat.MSG["en"]
        self.run_one("take me upstairs")
        self.assertEqual(self.lines[-1], "Cannot do it: the place is not in the robot's memory, or the sentence is "
                                         "not a request to move")


class TestDefaultFakeUnchanged(Base):
    """The default fake (lang_style hant) still asks in Traditional Chinese: the conversion is a no-op for it."""
    lang_style = "hant"

    def test_hant_question(self):
        self.make(convert=None)
        self.run_one("帶我去那邊", answers=["沙發"])
        self.assertTrue(any(x.startswith("需要你確認：要去哪一種地方？") or x.startswith("需要你確認：要去哪一種地方")
                            for x in self.lines))


class TestScope(unittest.TestCase):
    """Round 3 item 4: the conversion is display only; no prompt, agent or experiment code uses it."""

    def test_only_chat_and_doctor_import_zh(self):
        users = []
        for f in list((ROOT / "navagent").glob("*.py")) + list((ROOT / "experiments").rglob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    hit = node.module in ("zh", "navagent.zh") or any(a.name == "zh" for a in node.names)
                elif isinstance(node, ast.Import):
                    hit = any(a.name == "navagent.zh" for a in node.names)
                else:
                    hit = False
                if hit:
                    users.append(f.relative_to(ROOT).as_posix())
        self.assertEqual(sorted(set(users)), ["navagent/chat.py", "navagent/doctor.py"])


class TestDoctorHint(unittest.TestCase):
    """Round 3 item 2: without OpenCC the text falls back to the original and doctor says how to install it;
    it is optional, so it never counts as missing."""

    def run_doctor(self, pkg, conv):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        buf = io.StringIO()
        with umock.patch.object(zh, "package", return_value=pkg), umock.patch.dict(zh._state, {"conv": conv}), \
                contextlib.redirect_stdout(buf):
            code = doctor.main(["--model", "rules", "--log-dir", tmp.name])
        return code, buf.getvalue()

    def test_missing(self):
        _, text = self.run_doctor(None, None)
        self.assertIn("[注意] 簡轉繁（選用）：未安裝 OpenCC；模型回的簡體字會原樣顯示。要轉成繁體請執行：", text)
        self.assertIn(f"{sys.executable} -m pip install OpenCC==1.4.2", text)
        self.assertNotIn("[缺少] 簡轉繁", text)

    def test_other_package(self):
        _, text = self.run_doctor(("opencc-python-reimplemented", "0.1.7"), object())
        self.assertIn("[注意] 簡轉繁（選用）：裝的是 opencc-python-reimplemented 0.1.7，不是指定的 OpenCC 1.4.2", text)

    def test_pinned(self):
        _, text = self.run_doctor(("OpenCC", "1.4.2"), object())
        self.assertIn("[通過] 簡轉繁（選用）：OpenCC 1.4.2 (s2twp)", text)


if __name__ == "__main__":
    unittest.main()
