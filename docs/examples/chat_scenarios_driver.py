"""Plays the chat scenario list of docs/examples/CHAT_REAL_MODEL_2026-12-20.md through the real navagent-chat session
code. Answers a question only when the session is actually waiting for one; scripted answers are marked."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from navagent import cli, chat
args = cli.parser().parse_args(sys.argv[1:])
session, _ = cli.build_session(args)
print(chat.welcome(args.lang, args.backend))
def idle_or_asking():
    while session.busy() and session.waiting_for() is None:
        time.sleep(0.05)
def type_(line, wait=True):
    if wait:
        idle_or_asking()
    print("> " + line, flush=True)
    session.handle_line(line)
def run(line, answers=("沙發",)):
    """Type an instruction; whenever the session waits for an answer, give the next scripted one (marked)."""
    type_(line)
    for a in answers:
        idle_or_asking()
        if session.waiting_for() is None:
            return
        print("  [腳本回答]", flush=True)
        type_(a, wait=False)
    idle_or_asking()
    if session.waiting_for() is not None:
        print("  [腳本：不再回答，/stop]", flush=True)
        type_("/stop", wait=False)
def section(title):
    idle_or_asking()
    assert session.waiting_for() is None
    print(f"\n# {title}", flush=True)
section("1 一般"); run("去沙發")
section("2 關係"); run("沙發旁邊的盆栽")
section("3 兩步"); run("先去飲水機再去沙發")
section("4 不該答"); run("帶我去二樓")
section("6 中途 /stop"); type_("去飲水機"); time.sleep(5); type_("/stop", wait=False)
section("7 單次意圖退回多輪"); run("櫃子旁邊的沙發", answers=("那就去沙發",))
for i, q in enumerate(["我要喝水", "我要休息", "廁所", "我要看風景", "你們有欄杆嗎"], 1):
    section(f"口語 {i}"); run(q)
section("5 反問後回答（多輪）"); type_("/mode multi"); run("帶我去那邊", answers=("飲水機",))
section("結束"); type_("/status"); type_("/exit")
