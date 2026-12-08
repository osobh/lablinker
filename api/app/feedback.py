"""A person's verdict on an answer ("Was this right?"), kept so wrong answers can become test cases.

One line of JSON per verdict in <data dir>/feedback.jsonl, appended and never rewritten. The question, answer and note
are kept (they are the point: a reviewer's reason is what turns a miss into a test case), but anything that looks like a
secret (a one-time code, a key, a long token) is replaced first, and long text is cut. The reviewer's name always comes
from the signed-in person, never from the request.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Literal

from pydantic import BaseModel, Field

from . import events
from .config import settings

_lock = threading.Lock()
LIMITS = {"question": 1000, "answer": 6000, "note": 1000}


class Feedback(BaseModel):
    question: str = Field(max_length=4000)
    answer: str = Field(max_length=20000)
    tools: list[str] = Field(default_factory=list, max_length=20)
    sources: list[str] = Field(default_factory=list, max_length=60)
    verdict: Literal["right", "wrong", "unsure"]
    note: str = Field(default="", max_length=4000)


def _path():
    return settings.data_dir / "feedback.jsonl"


def _clean(text: str, limit: int) -> str:
    text = events._SECRET_VALUE.sub("[secret]", text or "")
    return text if len(text) <= limit else text[:limit] + " [cut]"


def record(body: Feedback, reviewer: str) -> dict:
    row = {"ts": time.time(), "reviewer": reviewer, "verdict": body.verdict,
           "question": _clean(body.question, LIMITS["question"]), "answer": _clean(body.answer, LIMITS["answer"]),
           "note": _clean(body.note, LIMITS["note"]),
           "tools": [_clean(t, 80) for t in body.tools], "sources": [_clean(s, 200) for s in body.sources]}
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with _lock, open(_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    events.audit(reviewer, "gave feedback", "", verdict=body.verdict)  # the receipt names who and what, not the text
    return row


def all_rows() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    with _lock:
        lines = p.read_text(encoding="utf-8").splitlines()
    return [json.loads(l) for l in lines if l.strip()]
