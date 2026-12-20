"""``navagent-chat``: type a sentence, the robot goes there. Stdlib only (the ros backend imports ROS lazily)."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

from . import chat
from .llm import DEFAULT_ENDPOINT


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="navagent-chat", description=(
        "Chat with the robot: each line is an instruction; /help lists the commands. The model endpoint must be an "
        "OpenAI-compatible server; its API key is read only from the environment variable named by --api-key-env."))
    ap.add_argument("--backend", choices=("mock", "ros"), default="mock",
                    help="mock: built-in demo room, timed driving, no ROS (default); ros: the Nav2 backend of the "
                         "experiments (needs a repository checkout, ROS 2 Jazzy, the simulator and Nav2 running)")
    ap.add_argument("--endpoint", default=os.environ.get("NAVAGENT_LLM_ENDPOINT", DEFAULT_ENDPOINT),
                    help="OpenAI-compatible base URL (env NAVAGENT_LLM_ENDPOINT; default %(default)s)")
    ap.add_argument("--model", default=os.environ.get("NAVAGENT_LLM_MODEL", chat.DEFAULT_MODEL),
                    help="model name (env NAVAGENT_LLM_MODEL; default %(default)s). 'rules': no model service at "
                         "all, the keyword rule of the experiments picks the target (single intent only; try this "
                         "first: navagent-chat --backend mock --model rules)")
    ap.add_argument("--api-key-env", default=chat.DEFAULT_KEY_ENV,
                    help="NAME of the environment variable holding the API key (default %(default)s). "
                         "The key itself is never accepted on the command line, written to a file or logged")
    ap.add_argument("--api-style", choices=chat.API_STYLES, default="vllm",
                    help="vllm: the experiments' request body (thinking off, Qwen sampling; default); "
                         "openai: standard fields only, for other OpenAI-compatible services")
    ap.add_argument("--mode", choices=tuple(chat.MODES), default="single",
                    help="single: single intent, falling back to multi-turn (default); multi: multi-turn")
    ap.add_argument("--strategy", choices=("S1g", "S0"), default="S1g",
                    help="S1g: move first when the keyword gate passes (default); S0: wait for the model")
    ap.add_argument("--confirm-each-move", dest="confirm", action="store_true", default=None,
                    help="ask before every navigation goal (default: on for ros, off for mock)")
    ap.add_argument("--no-confirm-each-move", dest="confirm", action="store_false")
    ap.add_argument("--lang", choices=tuple(chat.MSG), default="zh", help="screen language (default zh)")
    ap.add_argument("--verbose", action="store_true", help="also show agent events, object ids and the pose")
    ap.add_argument("--log-dir", type=Path, default=None,
                    help=f"conversation logs (default {chat.default_log_dir()}; keep it outside the repository)")
    ap.add_argument("--speed", type=float, default=1.0, help="mock: driving speed in m/s (default 1.0)")
    ap.add_argument("--io-dir", type=Path, default=None, help="ros: the simulator's --io-dir")
    return ap


def load_chat_ros():
    """experiments/nav2_agent/chat_ros.py of a repository checkout (runner side: it reads the oracle object dump)."""
    root = Path(__file__).resolve().parents[1]
    mod = root / "experiments" / "nav2_agent" / "chat_ros.py"
    if not mod.exists():
        raise SystemExit("--backend ros needs a NavAgent repository checkout (git clone), not the installed package; "
                         "see REPRODUCE.md section 3")
    sys.path.insert(0, str(mod.parent))
    import chat_ros
    return chat_ros


class Prompt:
    """The "> " prompt of a terminal session (user report 2026-12-20 round 5). It is drawn only when the next line
    is expected: when the program is idle, or by the worker after a turn's last line or a question. While the robot
    drives no prompt is shown, but typed lines are still read, so /stop works. Output that arrives while a prompt is
    on screen clears that line first and draws the prompt again below it, so the prompt is always last."""

    CLEAR = "\r\x1b[K"

    def __init__(self, stream=None, text: str = "> "):
        self.stream = stream if stream is not None else sys.stdout
        self.text = text
        self.shown = False
        self.closed = False
        self._lock = threading.Lock()

    def show(self) -> None:
        with self._lock:
            if self.shown or self.closed:
                return
            self.stream.write(self.text)
            self.stream.flush()
            self.shown = True

    def taken(self) -> None:
        """A line was read: the prompt on screen now holds it."""
        with self._lock:
            self.shown = False

    def close(self) -> None:
        with self._lock:
            self.closed = True

    def write(self, text: str) -> None:
        with self._lock:
            if self.shown:
                self.stream.write(self.CLEAR)
            self.stream.write(text + "\n")
            if self.shown and not self.closed:
                self.stream.write(self.text)
            elif self.shown:
                self.shown = False
            self.stream.flush()


def build_session(args, out=print, on_ready=None):
    rules_mode = args.model == "rules"
    if rules_mode:
        from .rules_mode import RulesClient
        if args.mode != "single":
            raise SystemExit(chat.MSG[args.lang]["rules_mode_only"])
        llm = RulesClient()
    else:
        llm = chat.EndpointClient(args.endpoint, args.model, key_env=args.api_key_env, api_style=args.api_style)
    close = None
    if args.backend == "mock":
        from . import mock
        memory, validator, nav, retry = mock.demo_memory(), mock.demo_validator(), mock.MockNav(speed=args.speed), 0
    else:
        if args.io_dir is None:
            raise SystemExit("--backend ros needs --io-dir (the simulator's IO directory)")
        chat_ros = load_chat_ros()
        memory, validator, nav, retry, close = chat_ros.build(args.io_dir)
    confirm = args.confirm if args.confirm is not None else args.backend == "ros"
    session = chat.ChatSession(llm, memory, validator, nav, backend=args.backend, mode=args.mode,
                               strategy=args.strategy, confirm_each_move=confirm, lang=args.lang,
                               verbose=args.verbose, out=out, log_dir=args.log_dir, approach_retry=retry,
                               rules_mode=rules_mode, on_ready=on_ready)
    return session, close


def finish_on_eof(session, poll_s: float = 0.1) -> None:
    """End of input (e.g. piped lines): let the running instruction finish; a question that can no longer be
    answered stops it. Then /exit."""
    while session.busy():
        if session.waiting_for() is not None:
            session.do_stop("eof")
            session.wait_idle(10.0)
            break
        time.sleep(poll_s)
    session.handle_line("/exit")


def chat_main(argv=None) -> int:
    """Interactive loop. With piped input (not a terminal) each instruction line waits until the previous one has
    finished or asks a question (except /stop), and is echoed, so a file of lines plays like a typed conversation."""
    args = parser().parse_args(argv)
    interactive = sys.stdin.isatty()
    prompt = Prompt() if interactive else None
    if prompt is not None:
        session, close = build_session(args, out=prompt.write, on_ready=prompt.show)
    else:
        session, close = build_session(args)
    print(chat.welcome(args.lang, args.backend))
    if session.rules_mode:
        print(chat.MSG[args.lang]["rules_banner"])
    if args.verbose:
        print(f"  · endpoint={args.endpoint} model={args.model} log={session.log_path}")
    try:
        while True:
            if prompt is not None and (not session.busy() or session.waiting_for() is not None):
                prompt.show()
            try:
                line = input()
            except EOFError:
                if prompt is not None:
                    prompt.taken()
                    prompt.close()
                    print()
                finish_on_eof(session)
                break
            except KeyboardInterrupt:
                if prompt is not None:
                    prompt.taken()
                print()
                if session.busy():
                    session.do_stop("user")
                    continue
                if prompt is not None:
                    prompt.close()
                session.handle_line("/exit")
                break
            if prompt is not None:
                prompt.taken()
                if line.strip().lower() in ("/exit", "/quit"):
                    prompt.close()
            if not interactive and line.strip().lower() != "/stop":
                while session.busy() and session.waiting_for() is None:
                    time.sleep(0.1)
                print("> " + line.strip())
            if not session.handle_line(line):
                break
    finally:
        session.nav.cancel()
        if close is not None:
            close()
    return 0


if __name__ == "__main__":
    sys.exit(chat_main())
