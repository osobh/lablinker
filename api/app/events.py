"""Live event stream and audit log.

Every agent action is published as an event (the web app listens over SSE) and,
when it changes something, written to the audit table as a permanent receipt.
"""

from __future__ import annotations

import itertools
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


def audit(actor: str, action: str, target: str = "", **detail: Any) -> None:
    with _lock:  # the sequence continues from the stored log, so a restart never reuses numbers
        seq = (db.one("SELECT COALESCE(max(seq), 0) + 1 AS n FROM audit") or {"n": 1})["n"]
        db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?, ?)",
                   [seq, time.time(), actor, action, target, db.dumps(detail)])
    publish("audit", f"{actor}: {action} {target}".strip(), agent=None, actor=actor, action=action, target=target)
