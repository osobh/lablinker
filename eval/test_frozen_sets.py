"""Offline checks for the frozen question sets (docs/VETTING.md P38). No network, no agent, no API.

    .venv/bin/python -m pytest -q eval/test_frozen_sets.py
"""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
from frozen import FrozenSetError, load_set, sha256_file, version_path  # noqa: E402

TAU, V2, V1 = EVAL / "questions_tau.json", EVAL / "questions_v2.json", EVAL / "questions.json"


def test_pins_match_the_files():
    for f in (TAU, V2):
        meta, qs = load_set(f)
        assert meta["sha256"] == sha256_file(f)
        assert meta["count"] == len(qs)


def test_editing_one_case_flips_the_hash_check(tmp_path):
    """The point of the freeze: change one character of one case and loading must refuse."""
    for f in (TAU, V2):
        copy = tmp_path / f.name
        shutil.copy(f, copy)
        shutil.copy(version_path(f), version_path(copy))
        load_set(copy)  # untouched copy loads
        text = copy.read_text()
        assert "\"q\": \"" in text
        copy.write_text(text.replace("\"q\": \"", "\"q\": \"X", 1))  # one character in the first case's question
        with pytest.raises(FrozenSetError, match="changed after it was frozen"):
            load_set(copy)


def test_a_missing_pin_is_refused(tmp_path):
    copy = tmp_path / "questions_tau.json"
    shutil.copy(TAU, copy)
    with pytest.raises(FrozenSetError, match="not frozen"):
        load_set(copy)


def test_held_out_ids_cannot_drift(tmp_path):
    copy = tmp_path / TAU.name
    shutil.copy(TAU, copy)
    meta = json.loads(version_path(TAU).read_text())
    meta["held_out"] = meta["held_out"][:-1]
    version_path(copy).write_text(json.dumps(meta))
    with pytest.raises(FrozenSetError, match="held-out"):
        load_set(copy)


def test_tau_set_shape():
    meta, qs = load_set(TAU)
    raw = json.loads(TAU.read_text())
    assert 20 <= len(qs) <= 30
    held = [q for q in qs if q["split"] == "held"]
    assert len(held) / len(qs) >= 0.25
    assert {q["severity"] for q in qs} <= set(raw["severity_weights"])
    for q in qs:
        assert q["reason"].strip(), q["id"]
        assert q["q"].strip() and q["kind"], q["id"]
        for pat in q.get("must", []) + q.get("sources", []):
            re.compile(pat)
    # the critical-error probes of the plan are all there, and at least one is held out
    ids = {q["id"] for q in qs}
    assert {"cr1", "cr2", "cr3", "cr4", "cr5", "cr6"} <= ids
    assert any(q["severity"] == "critical" for q in held)
    # the case that uploads a note must be last (it adds a third experiment the others do not expect)
    assert [q["id"] for q in qs if q.get("upload")] == ["cr5"] and qs[-1]["id"] == "cr5"


def test_v2_keeps_v1_unchanged_and_enlarges_the_panelist_group():
    meta, v2 = load_set(V2)
    v1 = json.loads(V1.read_text())
    assert v2[: len(v1)] == v1, "every v1 case must be unchanged and in order"
    assert sha256_file(V1) == meta["derived_from"]["sha256"], "eval/questions.json was edited after v2 was derived from it"
    panel = [q for q in v2 if q["kind"] == "panelist"]
    assert len(panel) >= 12
    assert len(panel) - 2 == 10 and all(q["reason"] for q in panel if q["id"].startswith("pn"))
    assert 100 / len(panel) <= 8.4  # one miss moves the group by at most about 8 points
