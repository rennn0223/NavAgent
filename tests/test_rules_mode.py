"""Rule mode of the chat front end (branch ui-chat, user request 2026-12-20 round 2 part 2): navagent-chat --model rules.
The rule must be the colloquial-test keyword baseline unchanged; it is not a language model and must not guess."""
from __future__ import annotations

import contextlib
import importlib.util
import inspect
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock as umock

from navagent import chat, cli, mock, rules, rules_mode
from navagent.agent import SYSTEM_SI, SYSTEM_M1N

ROOT = Path(__file__).resolve().parents[1]


def _si_offline():
    spec = importlib.util.spec_from_file_location("si_offline_for_test", ROOT / "experiments" / "v2.5" / "si_offline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _texts() -> list[str]:
    out = []
    for f in ("tasks_bank_v25_test.json", "tasks_bank_v25_tune.json"):
        out += [t["instruction"] for t in json.loads((ROOT / "experiments" / "tasks" / f).read_text())["tasks"]]
    for f in ("sentences_v1.json", "sentences_v1_en.json"):
        out += [q["text"] for q in json.loads((ROOT / "experiments" / "v2.5" / "colloquial" / f).read_text())["sentences"]]
    return out


class TestSameRuleAsTheExperiments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.si = _si_offline()

    def test_source_is_identical(self):
        for name in ("keyword_intent", "_positions"):
            self.assertEqual(inspect.getsource(getattr(rules_mode, name)), inspect.getsource(getattr(self.si, name)),
                             name)
        self.assertEqual(rules_mode.SEQ_ZH, self.si.SEQ_ZH)
        self.assertEqual(rules_mode.SEQ_EN, self.si.SEQ_EN)

    def test_identical_intents_on_every_item(self):
        texts = _texts()
        self.assertGreater(len(texts), 1000)
        for labels in (list(rules.ALIASES), mock.demo_memory().labels()):
            for t in texts:
                self.assertEqual(rules_mode.keyword_intent(t, labels), self.si.keyword_intent(t, labels), t)

    @unittest.skipIf(shutil.which("git") is None or not (ROOT / ".git").exists(), "needs a git checkout")
    def test_rule_files_unchanged_since_colloquial_test(self):
        """The blobs colloquial.py pinned (KW_BLOBS) still hold: rule mode uses the rule as tested."""
        want = {"navagent/rules.py": "a69536e0b9a6d562d1f8990a8534e8f6a01ae678",
                "experiments/v2.5/si_offline.py": "38ac493f2867d6ea2f86f5f63c8db786957557bc"}
        for p, sha in want.items():
            got = subprocess.run(["git", "-C", str(ROOT), "hash-object", p], capture_output=True, text=True).stdout
            self.assertEqual(got.strip(), sha, p)


class TestRulesClient(unittest.TestCase):
    def ask(self, system, text):
        obs = {"instruction": text, "known_labels": mock.demo_memory().labels(), "robot": {"x": 0, "y": 0}}
        content, _ = rules_mode.RulesClient().chat([{"role": "system", "content": system},
                                                    {"role": "user", "content": json.dumps(obs, ensure_ascii=False)}])
        return json.loads(content)

    def test_intent(self):
        self.assertEqual(self.ask(SYSTEM_SI, "去沙發"), {"steps": [{"class": "sofa", "relation": None}],
                                                       "unanswerable": None})

    def test_no_guess(self):
        """A sentence without a class keyword is refused, never guessed (user request: 不要亂猜)."""
        for text in ("我要喝水", "我要休息", "廁所", "I want to rest"):
            self.assertEqual(self.ask(SYSTEM_SI, text), {"steps": [], "unanswerable": rules_mode.CANT}, text)

    def test_multi_turn_prompt_gives_up(self):
        self.assertEqual(self.ask(SYSTEM_M1N, "去沙發")["tool"], "give_up")

    def test_manifest_says_not_a_model(self):
        self.assertIn("not a language model", rules_mode.RulesClient().manifest()["kind"])


class TestRulesSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lines: list[str] = []
        self.nav = mock.MockNav(speed=40)
        self.s = chat.ChatSession(rules_mode.RulesClient(), mock.demo_memory(), mock.demo_validator(), self.nav,
                                  out=self.lines.append, log_dir=Path(self.tmp.name), progress_s=0, rules_mode=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_one(self, text):
        self.lines.clear()
        self.s.handle_line(text)
        self.assertTrue(self.s.wait_idle(20))
        return self.s.outcomes[-1]

    def test_every_answer_is_labelled(self):
        out = self.run_one("去沙發")
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(self.lines[0], "理解中…（規則模式，不是語言模型）")
        self.assertEqual(self.lines[-1], "完成。（規則模式，不是語言模型）")

    def test_relation_and_sequence(self):
        self.assertEqual(self.run_one("沙發旁邊的盆栽")["status"], "DONE")
        self.assertIn("已確認目標：〈沙發〉旁邊的〈盆栽〉", self.lines)
        self.assertEqual(self.run_one("先去飲水機再去椅子")["status"], "DONE")
        self.assertIn("已確認目標：依序 〈飲水機〉 → 〈椅子〉", self.lines)

    def test_cannot_parse_message(self):
        out = self.run_one("我要喝水")
        self.assertEqual(out["status"], "NOT_FOUND")
        self.assertEqual(self.lines[-1], "規則模式聽不懂這句話；接上語言模型後可以處理")
        self.assertEqual(self.nav.goals, [])

    def test_fallback_is_not_handled(self):
        """A single-intent fallback (here F-NOTFOUND: no sofa within 2.5 m of a cabinet) cannot go multi-turn."""
        out = self.run_one("櫃子旁邊的沙發")
        self.assertEqual(out["fallback"], "F-NOTFOUND")
        self.assertEqual(self.lines[-1], "規則模式只有單次意圖，無法改成一步一步處理；接上語言模型後可以處理")

    def test_multi_mode_refused(self):
        self.s.handle_line("/mode multi")
        self.assertEqual(self.s.mode, "single")
        self.assertIn("規則模式只有單次意圖；要用多輪請接上語言模型", self.lines)
        with self.assertRaises(ValueError):
            chat.ChatSession(rules_mode.RulesClient(), mock.demo_memory(), mock.demo_validator(), self.nav,
                             mode="multi", out=self.lines.append, log_dir=Path(self.tmp.name), rules_mode=True)


class _Stdin(io.StringIO):
    def isatty(self):
        return False


class TestRulesCli(unittest.TestCase):
    def test_banner_and_no_endpoint(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        buf = io.StringIO()
        with umock.patch.object(sys, "stdin", _Stdin("去椅子\n/exit\n")), contextlib.redirect_stdout(buf), \
                umock.patch.object(chat, "EndpointClient", side_effect=AssertionError("no model client in rule mode")):
            code = cli.chat_main(["--backend", "mock", "--model", "rules", "--speed", "40", "--log-dir", tmp.name])
        out = buf.getvalue().splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(out[1], "目前是規則模式：用關鍵字規則找目標，不是語言模型，也不連任何模型服務。")
        self.assertIn("完成。（規則模式，不是語言模型）", out)

    def test_rules_with_multi_exits(self):
        with self.assertRaises(SystemExit):
            cli.build_session(cli.parser().parse_args(["--model", "rules", "--mode", "multi"]))


if __name__ == "__main__":
    unittest.main()
