"""Live event stream and audit log.

Every agent action is published as an event (the web app listens over SSE) and,
when it changes something, written to the audit table as a permanent receipt.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
from typing import Any

from . import db

_lock = threading.Lock()
_events: list[dict] = []
_seq = itertools.count(1)
_audit_seq = itertools.count(1)
MAX_EVENTS = 5000


def publish(type_: str, message: str = "", agent: str | None = None, **data: Any) -> dict:
    with _lock:
        evt = {"id": next(_seq), "ts": time.time(), "type": type_, "agent": agent, "message": message, "data": data}
        _events.append(evt)
        if len(_events) > MAX_EVENTS:
            del _events[: len(_events) - MAX_EVENTS]
    return evt


def since(cursor: int) -> list[dict]:
    with _lock:
        return [e for e in _events if e["id"] > cursor]


def latest_id() -> int:
    with _lock:
        return _events[-1]["id"] if _events else 0


def clear() -> None:
    with _lock:
        _events.clear()


# --- what the permanent record and the live stream may hold ------------------------------------------------
# Who asked and what was done stay (that is the point of an audit). Free text people typed, and anything that
# looks like a secret (an approval or data-use code, a key, a long token), do not.
_FREE_TEXT = {"question", "query", "comment", "text", "message", "note", "notes", "body", "prompt", "content", "draft"}
_SECRET_KEY = re.compile(r"token|secret|password|api_?key|grant|^key$", re.I)
_SECRET_VALUE = re.compile(r"\b[A-Z0-9]{3}-[A-Z0-9]{3}\b|\b[A-Za-z0-9_\-]{24,}\b|Bearer\s+\S+")


def redact(value: Any, key: str = "") -> Any:
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, key) for v in value]
    if not isinstance(value, str):
        return "[secret]" if _SECRET_KEY.search(key) and value not in (None, "") else value
    if _SECRET_KEY.search(key):
        return "[secret]"
    if key in _FREE_TEXT and value:
        return f"[{len(value)} characters, not kept]"
    return _SECRET_VALUE.sub("[secret]", value)


def audit(actor: str, action: str, target: str = "", **detail: Any) -> None:
    detail = redact(detail)
    target = _SECRET_VALUE.sub("[secret]", target)
    with _lock:  # the sequence continues from the stored log, so a restart never reuses numbers
        seq = (db.one("SELECT COALESCE(max(seq), 0) + 1 AS n FROM audit") or {"n": 1})["n"]
        db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?, ?)",
                   [seq, time.time(), actor, action, target, db.dumps(detail)])
    publish("audit", f"{actor}: {action} {target}".strip(), agent=None, actor=actor, action=action, target=target)
