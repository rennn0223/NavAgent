"""navagent-chat in a terminal (branch ui-chat, user report 2026-12-20 round 5): the "> " prompt must appear only
after a turn's output is complete, and /stop must still work while the robot drives.

The program runs under a pseudo-terminal, so stdin is a tty exactly as when a person types; the terminal echoes the
typed line after the prompt. Rule mode with the mock backend: no model, no network."""
from __future__ import annotations

import os
import re
import select
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANSI_CLEAR = "\r\x1b[K"

try:
    import pty
    import termios
except ImportError:
    pty = None


class Terminal:
    """navagent-chat under a pty; ``expect`` waits for text, ``type`` sends a line as typed keys."""

    def __init__(self, *args, log_dir):
        master, slave = pty.openpty()
        attrs = termios.tcgetattr(slave)
        attrs[1] &= ~termios.ONLCR
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(log_dir), "LANG": "C.UTF-8",
               "PYTHONIOENCODING": "utf-8"}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "navagent.cli", "--backend", "mock", "--model", "rules", "--log-dir",
             str(log_dir), *args], stdin=slave, stdout=slave, stderr=slave, cwd=ROOT, env=env, close_fds=True)
        os.close(slave)
        self.master = master
        self.buf = b""

    def _pump(self, timeout) -> bool:
        """Read what is there within ``timeout``; True if something was read."""
        r, _, _ = select.select([self.master], [], [], timeout)
        if not r:
            return False
        try:
            data = os.read(self.master, 4096)
        except OSError:
            return False
        self.buf += data
        return bool(data)

    @property
    def text(self) -> str:
        return self.buf.decode("utf-8", "replace").replace("\r\n", "\n")

    def expect(self, needle: str, timeout: float = 20.0, start: int = 0) -> int:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            i = self.text.find(needle, start)
            if i >= 0:
                return i
            if not self._pump(0.05) and self.proc.poll() is not None and not self._pump(0.05):
                break
        raise AssertionError(f"did not see {needle!r}; screen so far:\n{self.text}")

    def settle(self, quiet_s: float = 0.6, timeout: float = 20.0) -> None:
        """Wait until nothing has been printed for ``quiet_s`` (the turn's output is complete)."""
        end = time.monotonic() + timeout
        last = len(self.buf)
        quiet_since = time.monotonic()
        while time.monotonic() < end:
            self._pump(0.05)
            if len(self.buf) != last:
                last = len(self.buf)
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= quiet_s:
                return
        raise AssertionError("output never settled:\n" + self.text)

    def type(self, line: str) -> None:
        os.write(self.master, (line + "\n").encode("utf-8"))

    def close(self) -> int:
        end = time.monotonic() + 15
        while self.proc.poll() is None and time.monotonic() < end:
            self._pump(0.05)
        while self._pump(0.05):
            pass
        if self.proc.poll() is None:
            self.proc.kill()
        os.close(self.master)
        return self.proc.wait(5)


def screen_lines(text: str) -> list[str]:
    """What a person sees: a cleared line (carriage return + erase) is overwritten by what follows."""
    lines = []
    for raw in text.split("\n"):
        lines.append(raw.rsplit(ANSI_CLEAR, 1)[-1])
    return lines


@unittest.skipIf(pty is None or not sys.platform.startswith(("linux", "darwin")), "needs a POSIX pseudo-terminal")
class TestPromptAfterOutput(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def prompt_lines(self, text, typed):
        """Every line that starts with the prompt must hold exactly what the person typed there (the echo), or
        be the last, still empty prompt. Anything else is program output printed after a prompt (the bug)."""
        bad = []
        lines = screen_lines(text)
        for n, line in enumerate(lines):
            if line.startswith("> "):
                rest = line[2:]
                if rest in typed or (rest == "" and n == len(lines) - 1):
                    continue
                bad.append(line)
        return bad

    def test_prompt_waits_for_the_whole_turn(self):
        """The user's report: after typing an instruction, "> " showed up before the replies, the replies were
        printed behind it, and the next typed line had no prompt in front of it."""
        t = Terminal("--speed", "8", log_dir=Path(self.tmp.name))
        typed = ["去裝水", "去沙發", "先去飲水機再去沙發", "/exit"]
        try:
            t.expect("> ")
            t.settle()
            for line in typed[:-1]:
                t.type(line)
                echoed = t.expect(line + "\n", start=len(t.text)) + len(line) + 1
                t.expect("\n> ", start=echoed - 1, timeout=30.0)
                t.settle()
                self.assertTrue(t.text.endswith("\n> "), "the next prompt must be the last thing on screen:\n" + t.text)
            t.type("/exit")
            t.expect("再見。")
        finally:
            code = t.close()
        self.assertEqual(code, 0, t.text)
        self.assertEqual(self.prompt_lines(t.text, typed), [], t.text)
        lines = screen_lines(t.text)
        for line in typed:
            self.assertIn("> " + line, lines, t.text)
        self.assertIn("規則模式聽不懂這句話；接上語言模型後可以處理", lines)
        self.assertEqual(lines.count("已到達〈沙發〉"), 2, t.text)

    def test_stop_while_driving_still_works(self):
        """/stop typed while the robot drives (no prompt shown then) cancels the goal; the prompt returns after
        the turn's last line."""
        t = Terminal("--speed", "0.5", log_dir=Path(self.tmp.name))
        typed = ["去飲水機", "/stop", "/exit"]
        try:
            t.expect("> ")
            t.settle()
            started = time.monotonic()
            t.type("去飲水機")
            t.expect("飲水機〉")
            time.sleep(0.5)
            self.assertFalse(t.text.endswith("> "), "no prompt while the robot drives:\n" + t.text)
            t.type("/stop")
            t.expect("已停止：目標已取消，車子停下。")
            t.settle()
            self.assertLess(time.monotonic() - started, 15.0)
            self.assertTrue(t.text.endswith("\n> "), t.text)
            t.type("/exit")
            t.expect("再見。")
        finally:
            code = t.close()
        self.assertEqual(code, 0, t.text)
        self.assertEqual(self.prompt_lines(t.text, typed), [], t.text)
        self.assertNotIn("已到達〈飲水機〉", t.text)
        self.assertIn("/stop", screen_lines(t.text))

    def test_question_then_prompt_then_answer(self):
        """A question from the worker (here: confirm each move) is a point where a typed line is expected: the
        prompt comes right after the question, the answer is read there, and the prompt returns after the turn."""
        t = Terminal("--speed", "8", "--confirm-each-move", log_dir=Path(self.tmp.name))
        typed = ["去沙發", "y", "/exit"]
        try:
            t.expect("> ")
            t.settle()
            t.type("去沙發")
            q = t.expect("要開往", start=len("去沙發"))
            t.expect("\n> ", start=q)
            t.settle()
            self.assertTrue(t.text.endswith("\n> "), t.text)
            t.type("y")
            t.expect("已到達〈沙發〉", timeout=30.0)
            t.expect("\n> ", start=t.text.find("已到達〈沙發〉"))
            t.settle()
            self.assertTrue(t.text.endswith("\n> "), t.text)
            t.type("/exit")
            t.expect("再見。")
        finally:
            code = t.close()
        self.assertEqual(code, 0, t.text)
        self.assertEqual(self.prompt_lines(t.text, typed), [], t.text)


class TestPromptObject(unittest.TestCase):
    """navagent.cli.Prompt without a terminal (user report 2026-12-20 round 5)."""

    def make(self):
        import io
        from navagent.cli import Prompt
        buf = io.StringIO()
        return Prompt(stream=buf), buf

    def test_show_once(self):
        p, buf = self.make()
        p.show()
        p.show()
        self.assertEqual(buf.getvalue(), "> ")

    def test_output_while_prompt_shown_goes_above_it(self):
        p, buf = self.make()
        p.show()
        p.write("已停止")
        self.assertEqual(buf.getvalue(), "> " + ANSI_CLEAR + "已停止\n> ")
        self.assertEqual(screen_lines(buf.getvalue()), ["已停止", "> "])

    def test_output_while_no_prompt_is_plain(self):
        p, buf = self.make()
        p.write("理解中…")
        self.assertEqual(buf.getvalue(), "理解中…\n")

    def test_after_close_no_prompt_is_drawn(self):
        p, buf = self.make()
        p.show()
        p.taken()
        p.close()
        p.show()
        p.write("再見。")
        self.assertEqual(buf.getvalue(), "> 再見。\n")


if __name__ == "__main__":
    unittest.main()
