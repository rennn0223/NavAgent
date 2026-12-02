"""User-visible text for one request. The Harness renders it and logs it before anything is printed (HAR-1, LOG-6).

Model text is untrusted (TB-1): it is filtered and prefixed (OUT-1), and the last line is always a
program-generated status line (OUT-4), so model output cannot clear the screen or pose as system text.
"""
import unicodedata

PREFIX = "  │ "
REPLACEMENT = "�"
AUDIT_ERROR_TEXT = "[AUDIT_ERROR] 紀錄不完整，結果不予顯示"

# OUT-4, OUT-5: status lines come only from these constants.
STATUS_LINES = {
    "ACCEPTED": "[ACCEPTED] 僅預覽，未執行",
    "NO_ACTION": "[NO_ACTION] 未執行任何操作",
    "REJECTED": "[REJECTED] 提案未通過驗證 — 未執行",
    "CONTRACT_ERROR": "[CONTRACT_ERROR] 模型輸出不符合契約 — 未執行",
    "TRUNCATED": "[TRUNCATED] 模型輸出被截斷 — 未執行",
    "TIMEOUT": "[TIMEOUT] 模型服務逾時 — 未執行",
    "PROVIDER_ERROR": "[PROVIDER_ERROR] 模型服務錯誤 — 未執行",
    "INTERNAL_ERROR": "[INTERNAL_ERROR] 程式內部錯誤 — 未執行",
    "CANCELLED": "[CANCELLED] 已中斷 — 未執行",
    "AUDIT_ERROR": AUDIT_ERROR_TEXT,
}
DECISION_LABELS = {"CLARIFICATION": "模型回覆（需要澄清）：", "UNSUPPORTED": "模型回覆（不支援）：", "NO_TOOL": "模型回覆（無需工具）："}


def replace_unsafe(text):
    """OUT-1: every Unicode C* character (ESC, CR, backspace, C1, bidi, private use, unassigned) and
    line/paragraph separators become U+FFFD; only "\\n" is kept."""
    return "".join(ch if ch == "\n" or not (unicodedata.category(ch).startswith("C") or unicodedata.category(ch) in ("Zl", "Zp"))
                   else REPLACEMENT for ch in text)


def sanitize(text, max_len=500):
    """OUT-1: filter, truncate to max_len characters (ending in "…"), and prefix every line."""
    text = replace_unsafe(text)
    if len(text) > max_len:
        text = text[:max_len - 1] + "…"
    return "\n".join(PREFIX + line for line in text.split("\n"))


def render(result):
    status = result["system_status"]
    if status == "AUDIT_ERROR":
        return AUDIT_ERROR_TEXT
    lines = []
    validation = result.get("validation")
    if status == "ACCEPTED":
        # OUT-2: never the model message; only the fixed title and the previews.
        lines.append("指令預覽（僅預覽，未執行）")
        lines.append("  順序僅代表提案順序；未等待導航完成。")
        for i, preview in enumerate(validation["previews"], 1):
            lines.append(f"  {i}. {replace_unsafe(preview['command'])}")
    elif status == "NO_ACTION":
        # OUT-3: program label first, then the filtered, prefixed model message.
        lines.append(DECISION_LABELS[result["model_decision"]])
        lines.append(sanitize(result["proposal"]["message"]))
    elif status in ("REJECTED", "CONTRACT_ERROR"):
        # Reason codes only (VAL-8): never model-provided keys or values.
        lines.append("原因：")
        if status == "REJECTED":
            for error in validation["errors"]:
                where = "" if error["call_index"] is None else f"calls[{error['call_index']}] "
                field = "" if error["field"] is None else f" ({error['field']})"
                lines.append(f"  {where}{error['code']}{field}")
        else:
            lines.extend(f"  {code}" for code in result.get("reason_codes", []))
    elif status == "PROVIDER_ERROR" and result.get("error"):
        lines.append("  " + replace_unsafe(result["error"]))  # fixed provider messages (e.g. HTTP status)
    lines.append(STATUS_LINES[status])  # OUT-4: always the last line
    return "\n".join(lines)
