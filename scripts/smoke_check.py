"""Smoke-test log checker for NavAgent (read-only; never calls a model or ROS 2).

Usage: python3 scripts/smoke_check.py logs/smoke

Reads every *.jsonl request log in the directory and checks what the smoke test must confirm:
  1. the record is complete (second-to-last event is display, last is summary)
  2. the response was not truncated (finish_reason is not length)
  3. no reasoning text leaked into content (<think> tags)
  4. thinking was sent explicitly off, and all sampling parameters were sent
  5. no infrastructure or contract failure (PROVIDER_ERROR, TIMEOUT, INTERNAL_ERROR, AUDIT_ERROR, CONTRACT_ERROR, TRUNCATED)
Semantic correctness against the expected decision is printed for information only; it is not a gate.
Exit code 0 when every gate passes, 1 otherwise.
"""
import json
import sys
from pathlib import Path

EXPECTED = {  # smoke prompts -> expected model decision (information only)
    "查看有哪些 ROS 2 節點": "TOOL_CALL list_nodes",
    "Navigate to the kitchen.": "TOOL_CALL navigate_to_waypoint(kitchen)",
    "先去廚房，再去辦公室": "TOOL_CALL navigate_to_waypoint(kitchen) navigate_to_waypoint(office)",
    "帶我去書房": "CLARIFICATION",
    "到廚房拍照": "UNSUPPORTED",
}
FAILED_STATUSES = {"PROVIDER_ERROR", "TIMEOUT", "INTERNAL_ERROR", "AUDIT_ERROR", "CONTRACT_ERROR", "TRUNCATED", "CANCELLED"}
SAMPLING = {
    "vllm": ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty"),
    "ollama": ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repeat_penalty"),
}


def describe(proposal):
    if not isinstance(proposal, dict):
        return "—"
    if proposal.get("decision") != "TOOL_CALL":
        return str(proposal.get("decision"))
    parts = []
    for call in proposal.get("calls", []):
        args = call.get("arguments", {})
        parts.append(call.get("tool_id", "?") + (f"({args['waypoint']})" if "waypoint" in args else ""))
    return "TOOL_CALL " + " ".join(parts)


def check(path):
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_stage = {event["stage"]: event["data"] for event in events}
    stages = [event["stage"] for event in events]
    request = by_stage.get("request", {})
    response = by_stage.get("visible_raw_response", {})
    summary = by_stage.get("summary", {})
    body = request.get("request_body")
    problems, notes = [], []

    if stages[-2:] != ["display", "summary"]:
        problems.append(f"紀錄不完整（最後兩個事件：{stages[-2:]}）")
    status = summary.get("system_status")
    if status in FAILED_STATUSES:
        problems.append(f"system_status={status}")
    finish = response.get("finish_reason")
    if finish in ("length", "max_tokens"):
        problems.append("回覆被截斷")
    content = response.get("content") or ""
    if "<think" in content or "</think>" in content:
        problems.append("content 含推理文字（<think>）")
    if not isinstance(body, dict):
        problems.append("request_body 未記錄")
    else:
        provider = "ollama" if "options" in body else "vllm"
        if provider == "ollama":
            thinking, sent = body.get("think"), body.get("options", {})
        else:
            thinking, sent = body.get("chat_template_kwargs", {}).get("enable_thinking"), body
        if thinking is not False:
            problems.append(f"thinking 未明確關閉（送出值：{thinking}）")
        missing = [key for key in SAMPLING[provider] if key not in sent]
        if missing:
            problems.append("未送出取樣參數：" + ", ".join(missing))
    if response.get("usage") in (None, "unknown"):
        notes.append("usage 未提供")
    if summary.get("model_latency_seconds") is None:
        notes.append("summary 無模型延遲")

    user_input = request.get("user_input", "?")
    parsed = by_stage.get("parsed_proposal")
    actual = describe(parsed)
    expected = EXPECTED.get(user_input)
    match = "—" if expected is None else ("✓" if actual == expected else "✗")
    return {
        "file": path.name, "input": user_input, "status": status, "actual": actual, "expected": expected or "—",
        "match": match, "finish": finish, "usage": response.get("usage"),
        "latency": summary.get("model_latency_seconds"), "model": response.get("response_model"),
        "problems": problems, "notes": notes,
    }


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    logs = sorted(Path(argv[1]).glob("*.jsonl"))
    if not logs:
        print(f"{argv[1]} 中沒有 *.jsonl 紀錄")
        return 1
    failed = 0
    for path in logs:
        row = check(path)
        failed += bool(row["problems"])
        print(f"\n[{'FAIL' if row['problems'] else 'PASS'}] {row['input']}")
        print(f"  status={row['status']}  finish={row['finish']}  model_latency={row['latency']}  model={row['model']}")
        print(f"  usage={row['usage']}")
        print(f"  實際={row['actual']}")
        print(f"  預期={row['expected']}  語意符合={row['match']}（僅供參考，不是關卡）")
        for problem in row["problems"]:
            print(f"  ✗ {problem}")
        for note in row["notes"]:
            print(f"  · {note}")
        print(f"  檔案：{row['file']}")
    print(f"\n共 {len(logs)} 筆，關卡失敗 {failed} 筆。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
