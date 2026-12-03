"""User-visible text for one request. The Harness renders it and logs it before anything is printed (HAR-1, LOG-6).

Model text is untrusted (TB-1): it is filtered and prefixed (OUT-1), and the last line is always a
program-generated status line (OUT-4), so model output cannot clear the screen or pose as system text.
"""
import os
import re
import sys
import threading
import time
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


# ---- Terminal presentation (CLI-6) ----------------------------------------------------------------
# Decoration only: the text inside a card is exactly the text committed to the audit log (LOG-6), so the
# status line is still the last content line and every model line still carries its prefix (OUT-1, OUT-4).
# Cards, colour and the spinner are drawn only on an interactive terminal; piped output stays plain.
ANSI = {"reset": "\x1b[0m", "bold": "\x1b[1m", "dim": "\x1b[2m", "cyan": "\x1b[38;2;50;197;210m",
        "green": "\x1b[38;2;95;184;106m", "red": "\x1b[38;2;224;108;117m", "yellow": "\x1b[38;2;229;192;123m",
        "blue": "\x1b[38;2;122;162;247m", "grey": "\x1b[38;2;128;128;128m", "muted": "\x1b[38;2;138;138;138m"}
STATUS_COLORS = {"ACCEPTED": "green", "NO_ACTION": "grey", "REJECTED": "red", "CONTRACT_ERROR": "red",
                 "INTERNAL_ERROR": "red", "AUDIT_ERROR": "red", "TRUNCATED": "yellow", "TIMEOUT": "yellow",
                 "PROVIDER_ERROR": "yellow", "CANCELLED": "grey"}
STATUS_TEXT_COLORS = dict(STATUS_COLORS, NO_ACTION="blue", CANCELLED="muted")
MAX_CARD_WIDTH = 100


def cell_width(text):
    """Terminal cells: East Asian wide/fullwidth characters take two, combining marks none."""
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


BREAK_AFTER = " ,，、。；"
BREAK_LOOKBACK = 24  # cells: prefer a break after a space or comma this close to the edge


def wrap_cells(line, width):
    """Split one line into pieces of at most `width` cells, preferring to break after a space or comma;
    continuation pieces keep the line's indent. Joining the pieces without the added indents gives the line."""
    indent = line[:len(line) - len(line.lstrip(" "))]
    marker = re.match(r" *\d+\. ", line)  # hang a numbered preview under its text, not its number
    if marker:
        indent = " " * len(marker.group(0))
    if cell_width(indent) > width // 2:
        indent = ""
    pieces, rest, first = [], line, True
    while cell_width(rest) + (0 if first else cell_width(indent)) > width:
        room = width - (0 if first else cell_width(indent))
        cut, used = 0, 0
        for i, ch in enumerate(rest):
            if used + cell_width(ch) > room:
                break
            used += cell_width(ch)
            cut = i + 1
        soft = max((i + 1 for i in range(cut) if rest[i] in BREAK_AFTER), default=0)
        if soft and cell_width(rest[soft:cut]) <= BREAK_LOOKBACK:
            cut = soft
        pieces.append(("" if first else indent) + rest[:cut])
        rest, first = rest[cut:], False
    pieces.append(("" if first else indent) + rest)
    return pieces


class Terminal:
    """Where and how the interactive CLI draws. `fancy` only on a TTY; colour also off for NO_COLOR or TERM=dumb."""

    def __init__(self, stream=None, environ=None):
        self.stream = stream or sys.stdout
        environ = os.environ if environ is None else environ
        self.fancy = bool(getattr(self.stream, "isatty", lambda: False)())
        self.color = self.fancy and not environ.get("NO_COLOR") and environ.get("TERM") != "dumb"

    def paint(self, text, *styles):
        if not self.color or not styles:
            return text
        return "".join(ANSI[s] for s in styles) + text + ANSI["reset"]

    def columns(self):
        try:
            return max(1, os.get_terminal_size(self.stream.fileno()).columns)
        except (OSError, ValueError, AttributeError):
            return 80

    def width(self):
        return max(40, min(self.columns(), MAX_CARD_WIDTH))

    def card(self, lines, title=None, color="grey", title_color=None, width=None, fit=False):
        """A rounded card. `lines` are (text, styles) pairs; text is already filtered by the caller."""
        outer = width or self.width()
        inner = outer - 4
        rows = []
        for text, styles in lines:
            for piece in wrap_cells(text, inner):
                rows.append((piece, styles))
        if fit:
            inner = max([cell_width(t) for t, _ in rows] + [cell_width(title or "") + 2])
            outer = inner + 4
        border = lambda s: self.paint(s, color)
        if title:
            label = " " + self.paint(title, "bold", title_color or color) + " "
            top = border("╭─") + label + border("─" * max(0, outer - 5 - cell_width(title)) + "╮")
        else:
            top = border("╭" + "─" * (outer - 2) + "╮")
        out = [top]
        for piece, styles in rows:
            pad = " " * (inner - cell_width(piece))
            out.append(border("│") + " " + self.paint(piece, *styles) + pad + " " + border("│"))
        out.append(border("╰" + "─" * (outer - 2) + "╯"))
        return "\n".join(out)

    def result_card(self, status, display_text):
        """The committed display text inside a card coloured by status; its last line stays the status line."""
        lines = display_text.split("\n")
        styled = []
        for i, line in enumerate(lines):
            if i == len(lines) - 1:
                styled.append((line, ("bold", STATUS_TEXT_COLORS.get(status, "grey"))))
            elif line.startswith(PREFIX):
                styled.append((line, ()))
            elif line.startswith("  "):
                styled.append((line, ("muted",)))
            else:
                styled.append((line, ("bold",)))
        return self.card(styled, title="NavAgent", color=STATUS_COLORS.get(status, "grey"), title_color="green")

    def user_card(self, text):
        return self.card([(replace_unsafe(text), ())], title="你", color="cyan")  # TB-1: user text is untrusted too

    def note_card(self, lines, color="grey"):
        return self.card([(replace_unsafe(t), s) for t, s in lines], title="NavAgent", color=color, title_color="green")


class Spinner:
    """`⠋ • 等待模型提案… 3.2s` on one line while the model is called; cleared before anything is printed."""
    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, terminal, label="等待模型提案…"):
        self.terminal, self.label = terminal, label
        self._stop = threading.Event()
        self._thread = None

    def __enter__(self):
        if self.terminal.fancy:
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def _spin(self):
        start, i = time.monotonic(), 0
        while not self._stop.wait(0.08):
            frame = self.terminal.paint(self.FRAMES[i % len(self.FRAMES)] + " •", "cyan")
            text = self.terminal.paint(f"{self.label} {time.monotonic() - start:.1f}s", "muted")
            self.terminal.stream.write(f"\r\x1b[2K{frame} {text}")
            self.terminal.stream.flush()
            i += 1

    def __exit__(self, *exc):
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
            self.terminal.stream.write("\r\x1b[2K")
            self.terminal.stream.flush()
        return False
