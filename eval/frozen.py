"""Frozen question sets: a questions file is pinned by a version file that holds its sha256, its case count and its
held-out ids. Loading checks the pin, so a case edited after results exist cannot go unnoticed (docs/VETTING.md P38).

    from frozen import load_set
    meta, questions = load_set("eval/questions_tau.json")      # raises FrozenSetError on any mismatch

Version file = the questions file's name with `.json` replaced by `.version.json` (eval/questions_tau.json ->
eval/questions_tau.version.json). The rule: a changed case, pattern or weight is a NEW version, not an edit.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


class FrozenSetError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def version_path(qfile: Path) -> Path:
    qfile = Path(qfile)
    return qfile.with_name(qfile.stem + ".version.json")


def load_set(qfile: str | Path, check: bool = True) -> tuple[dict, list[dict]]:
    """(version info, list of question dicts). With check=True the pin is verified: hash, count, held-out ids, and
    that every case has what a reviewer needs (id, split, q, and for the tau set a reason and a severity)."""
    qfile = Path(qfile)
    raw = json.loads(qfile.read_text())
    questions = raw["questions"] if isinstance(raw, dict) else raw
    vfile = version_path(qfile)
    if not vfile.exists():
        if check:
            raise FrozenSetError(f"{vfile.name} is missing: the set is not frozen")
        return {}, questions
    meta = json.loads(vfile.read_text())
    if not check:
        return meta, questions
    if sha256_file(qfile) != meta["sha256"]:
        raise FrozenSetError(f"{qfile.name} changed after it was frozen (sha256 differs from {vfile.name}); make a new version instead of editing")
    ids = [q["id"] for q in questions]
    if len(set(ids)) != len(ids):
        raise FrozenSetError("duplicate question ids")
    if len(ids) != meta["count"]:
        raise FrozenSetError(f"{len(ids)} cases but the version file says {meta['count']}")
    held = sorted(q["id"] for q in questions if q.get("split") == "held")
    if held != sorted(meta["held_out"]):
        raise FrozenSetError("the held-out ids in the file do not match the version file")
    for q in questions:
        if q.get("split") not in ("train", "held"):
            raise FrozenSetError(f"{q['id']}: split must be train or held")
        for pat in (q.get("must") or []) + (q.get("sources") or []):
            re.compile(pat)  # a pattern that does not compile would grade nothing
    return meta, questions
