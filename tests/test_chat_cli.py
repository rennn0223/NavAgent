"""navagent-chat and navagent-doctor entry points (branch ui-chat, user request 2026-12-20, parts 2 and 3).
Fakes only: the stand-in OpenAI-compatible server in tests/fake_openai_server.py (keyword rule, not a model)."""
from __future__ import annotations

import contextlib
import io
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock as umock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_openai_server  # noqa: E402
from navagent import cli, doctor  # noqa: E402


class _Stdin(io.StringIO):
    def isatty(self):
        return False


class TestCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv, cls.url = fake_openai_server.serve()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def play(self, lines, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        buf = io.StringIO()
        with umock.patch.object(sys, "stdin", _Stdin("".join(x + "\n" for x in lines))), \
                contextlib.redirect_stdout(buf):
            code = cli.chat_main(["--endpoint", self.url, "--model", fake_openai_server.MODEL, "--speed", "20",
                                  "--log-dir", tmp.name, *extra])
        return code, buf.getvalue().splitlines(), Path(tmp.name)

    def test_piped_conversation(self):
        """Piped lines wait for the previous instruction, are echoed, and the session log lands in --log-dir."""
        code, out, logdir = self.play(["去沙發", "/status", "/exit"])
        self.assertEqual(code, 0)
        self.assertEqual(out[1], "> 去沙發")
        self.assertIn("已到達〈沙發〉", out)
        self.assertLess(out.index("完成。"), out.index("> /status"))
        self.assertEqual(out[-1], "再見。")
        self.assertEqual(len(list(logdir.glob("chat_*.jsonl"))), 1)

    def test_ask_round_trip_multi(self):
        code, out, _ = self.play(["帶我去看看", "飲水機"], "--mode", "multi")
        self.assertIn("需要你確認：要去哪一種地方？例如沙發、桌子、飲水機。", out)
        self.assertIn("已到達〈飲水機〉", out)
        self.assertIn("完成。", out)

    def test_eof_while_asking_stops(self):
        """End of input while a question is open: the instruction is stopped, nothing keeps driving."""
        code, out, _ = self.play(["帶我去看看"], "--mode", "multi")
        self.assertIn("已停止：目標已取消，車子停下。", out)
        self.assertEqual(out[-1], "再見。")

    def test_confirm_default_follows_backend(self):
        args = cli.parser().parse_args([])
        self.assertIsNone(args.confirm)
        self.assertEqual(args.backend, "mock")
        self.assertFalse(cli.parser().parse_args(["--no-confirm-each-move"]).confirm)

    def test_ros_backend_needs_io_dir(self):
        with self.assertRaises(SystemExit):
            cli.build_session(cli.parser().parse_args(["--backend", "ros"]))

    def test_ros_backend_needs_object_dump(self):
        """--backend ros loads the runner-side module and stops before ROS when objects.json is missing."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.assertRaises(SystemExit) as cm:
            cli.build_session(cli.parser().parse_args(["--backend", "ros", "--io-dir", tmp.name]))
        self.assertIn("objects.json not found", str(cm.exception))

    def test_no_key_option_on_command_line(self):
        """The key is read from the environment only: there is no option that takes the key itself."""
        opts = [a for act in cli.parser()._actions for a in act.option_strings]
        self.assertNotIn("--api-key", opts)
        self.assertIn("--api-key-env", opts)


class TestDoctor(unittest.TestCase):
    def run_doctor(self, *argv, env=None):
        buf = io.StringIO()
        with umock.patch.dict(os.environ, env or {}, clear=False), contextlib.redirect_stdout(buf):
            code = doctor.main(list(argv))
        return code, buf.getvalue()

    def test_endpoint_ok_and_key_hidden(self):
        srv, url = fake_openai_server.serve()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        code, text = self.run_doctor("--endpoint", url, "--model", fake_openai_server.MODEL, "--log-dir", tmp.name,
                                     env={"NAVAGENT_API_KEY": "sk-doctor-secret"})
        self.assertIn("[通過] 模型端點", text)
        self.assertIn("已設定（內容不顯示）", text)
        self.assertNotIn("sk-doctor-secret", text)

    def test_endpoint_unreachable_is_missing(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        code, text = self.run_doctor("--endpoint", f"http://127.0.0.1:{port}/v1", "--log-dir", tmp.name)
        self.assertNotIn("[通過] 模型端點", text)
        self.assertIn("[注意] 模型端點", text)
        self.assertIn("規則模式（navagent-chat --model rules）不需要模型端點", text)

    def test_rules_model_skips_endpoint(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        code, text = self.run_doctor("--model", "rules", "--log-dir", tmp.name)
        self.assertIn("[略過] 模型端點：規則模式不需要模型端點", text)

    def test_commands_off_path_get_the_line_to_add(self):
        """pipx / install.sh put the commands in a bin directory that may not be on PATH: doctor names it and prints
        the export line (user request round 2, 1.3), instead of only 'missing'."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b = Path(tmp.name) / "pipxbin"
        b.mkdir()
        for c in ("navagent-chat", "navagent-doctor"):
            (b / c).write_text("#!/bin/sh\n")
            (b / c).chmod(0o755)
        with umock.patch.object(sys, "argv", [str(b / "navagent-doctor")]):
            code, text = self.run_doctor("--skip-endpoint", "--log-dir", tmp.name, env={"PATH": "/usr/bin:/bin"})
        self.assertIn(f"[缺少] 命令 navagent-chat：已安裝在 {b}，但這個目錄不在 PATH 上", text)
        self.assertEqual(text.count(f'export PATH="{b}:$PATH"'), 1)
        self.assertEqual(code, 1)

    def test_nav2_version_must_match(self):
        """--ros: Nav2 present but not the experiments' version (1.3.14) counts as missing."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for pkg in doctor.NAV2_PACKAGES:
            d = Path(tmp.name) / "share" / pkg
            d.mkdir(parents=True)
            (d / "package.xml").write_text("<package><version>1.3.10</version></package>")
        code, text = self.run_doctor("--skip-endpoint", "--ros", "--log-dir", tmp.name,
                                     env={"ROS_DISTRO": "jazzy", "AMENT_PREFIX_PATH": tmp.name})
        self.assertIn("[通過] Nav2 套件", text)
        self.assertIn("[缺少] Nav2 版本：1.3.10（實驗用 1.3.14）", text)

    def test_ros_checks_report_missing(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        code, text = self.run_doctor("--skip-endpoint", "--ros", "--log-dir", tmp.name,
                                     env={"ROS_DISTRO": "humble", "AMENT_PREFIX_PATH": tmp.name})
        self.assertEqual(code, 1)
        self.assertIn("[缺少] ROS 2：ROS_DISTRO=humble（需要 jazzy）", text)
        self.assertIn("[缺少] Nav2 套件", text)
        self.assertIn("REPRODUCE.md", text)


if __name__ == "__main__":
    unittest.main()
