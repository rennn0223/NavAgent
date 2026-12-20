"""Simplified -> Traditional Chinese (Taiwan phrasing) for model text shown by the chat front end.

Uses the optional OpenCC package (pip extra ``zh``, pinned to OPENCC_PIN, config ``s2twp``): dictionary based,
offline, and deterministic for a given OpenCC version. Without it, text is shown unchanged and navagent-doctor says
how to install it. Only the chat display uses this; logs keep the model's original text, and no prompt or
experiment path calls it. Stdlib only apart from that optional import.
"""
from __future__ import annotations

import importlib.metadata
import re
import threading

OPENCC_PIN = "1.4.2"
CONFIG = "s2twp"
DISTRIBUTIONS = ("OpenCC", "opencc-python-reimplemented")

_CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
_lock = threading.Lock()
_state: dict = {}


def has_cjk(text: str) -> bool:
    """True if the text contains a CJK ideograph (the user wrote Chinese)."""
    return bool(text) and _CJK.search(text) is not None


def _converter():
    with _lock:
        if "conv" not in _state:
            try:
                import opencc
                _state["conv"] = opencc.OpenCC(CONFIG)
            except Exception as exc:
                _state["conv"] = None
                _state["error"] = type(exc).__name__
        return _state["conv"]


def available() -> bool:
    return _converter() is not None


def package() -> tuple[str, str] | None:
    """(distribution, version) of the installed OpenCC package, or None."""
    for dist in DISTRIBUTIONS:
        try:
            return dist, importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            continue
    return None


def to_tw(text: str) -> str:
    """Taiwan-phrased Traditional Chinese, or the text unchanged if OpenCC is not installed."""
    conv = _converter()
    return conv.convert(text) if conv is not None else text
