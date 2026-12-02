"""User-visible text for one request. The Harness renders it and logs it before anything is printed (HAR-1, LOG-6)."""

AUDIT_ERROR_TEXT = "[AUDIT_ERROR] 紀錄不完整，結果不予顯示"


def render(result):
    lines = ["Agent › 本 POC 未執行任何指令 / No commands executed"]
    status = result["system_status"]
    validation = result.get("validation")
    if status == "ACCEPTED":
        lines.append("指令預覽 — 尚未執行 / PREVIEW ONLY — NOT EXECUTED")
        lines.append("  順序僅代表提案順序；未等待導航完成。")
        for i, preview in enumerate(validation["previews"], 1):
            lines.append(f"  {i}. {preview['command']}")
    elif status == "NO_ACTION":
        labels = {"CLARIFICATION": "需要澄清", "UNSUPPORTED": "不支援", "NO_TOOL": "無需工具"}
        decision = result["model_decision"]
        lines.append(f"[{labels[decision]} / {decision}]")
        lines.append(result["proposal"]["message"])
    elif status == "REJECTED":
        # Reason codes only; error records never contain model-provided keys (VAL-8).
        lines.append("提案未通過驗證 / Proposal rejected")
        for error in validation["errors"]:
            where = "" if error["call_index"] is None else f"calls[{error['call_index']}] "
            field = "" if error["field"] is None else f" ({error['field']})"
            lines.append(f"  {where}{error['code']}{field}")
    else:
        lines.append(f"[{status}] {result.get('error') or 'Request failed'}")
        for code in result.get("reason_codes", []):
            lines.append(f"  {code}")
    return "\n".join(lines)
