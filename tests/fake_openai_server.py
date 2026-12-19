"""Stand-in OpenAI-compatible server for tests and for recording the mock demo without a real model. Stdlib only.

It is NOT a model: replies come from the keyword rule (navagent/rules.py, the experiments' rule baseline), so the
screen flow can be shown and tested end to end. Single-intent prompts get an intent; multi-turn prompts get
find -> go_to (first id) -> wait until succeeded -> done, or ask_user when no class matches and the previous message
was not already an answer. Usage: python3 tests/fake_openai_server.py [--port 0]  (prints the base URL).
"""
from __future__ import annotations

import argparse
import http.server
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from navagent import rules  # noqa: E402
from navagent.agent import SYSTEM_SI  # noqa: E402

MODEL = "fake-keyword-rule"


def _instruction(messages) -> tuple[str, list[str]]:
    obs = json.loads(messages[1]["content"])
    return obs["instruction"], obs["known_labels"]


def ordered_classes(text: str, labels) -> list[str]:
    """Keyword-rule classes in the order they appear in the text (rules.match_classes sorts them by name)."""
    low = text.lower()

    def first(cls):
        return min((a for alias in rules.ALIASES[cls] for a, _ in rules._spans(low, alias)), default=len(low))
    return sorted(rules.match_classes(text, set(labels)), key=first)


def reply(messages) -> str:
    text, labels = _instruction(messages)
    classes = ordered_classes(text, labels)
    if messages[0]["content"] == SYSTEM_SI:
        if not classes:
            return json.dumps({"steps": [], "unanswerable": "No known object matches the instruction."})
        return json.dumps({"steps": [{"class": c, "relation": None} for c in classes[:3]], "unanswerable": None})
    answers = [json.loads(m["content"]).get("user_answer") for m in messages if m["role"] == "user"
               and m["content"].startswith("{") and "user_answer" in m["content"]]
    if answers:
        classes = ordered_classes(answers[-1], labels) or classes
    if not classes:
        if answers:
            return json.dumps({"tool": "give_up", "args": {"reason": "still no known object"}, "note": ""})
        return json.dumps({"tool": "ask_user", "args": {"question": "要去哪一種地方？例如沙發、桌子、飲水機。"},
                           "note": ""}, ensure_ascii=False)
    last = json.loads(messages[-1]["content"]) if messages[-1]["role"] == "user" else {}
    prev = json.loads(messages[-2]["content"]) if len(messages) > 2 and messages[-2]["role"] == "assistant" else {}
    tool = prev.get("tool")
    if tool == "find" and last.get("objects"):
        return json.dumps({"tool": "go_to", "args": {"id": last["objects"][0]["id"]}, "note": ""})
    if tool in ("go_to", "wait") and last.get("drive") != "succeeded" and "error" not in last:
        return json.dumps({"tool": "wait", "args": {}, "note": ""})
    if tool == "wait" and last.get("drive") == "succeeded":
        return json.dumps({"tool": "done", "args": {"id": last["target"]}, "note": ""})
    if tool in ("find", "go_to") and (last.get("error") or not last.get("objects", True)):
        return json.dumps({"tool": "give_up", "args": {"reason": "no reachable object"}, "note": ""})
    return json.dumps({"tool": "find", "args": {"label": classes[0]}, "note": ""})


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._send({"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        else:
            self._send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content = reply(body["messages"])
        self._send({"model": MODEL, "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                                 "finish_reason": "stop"}], "usage": {}})

    def log_message(self, *a):
        pass


def serve(port: int = 0):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/v1"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    srv, url = serve(ap.parse_args().port)
    print(url, flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
