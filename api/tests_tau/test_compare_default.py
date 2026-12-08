"""A note uploaded without pictures must not become the default side of a comparison."""

import os
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ["LAB_REFDATA"] = "snapshot"
os.environ["LAB_DEMO_PACE"] = "0"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))

from app import tools  # noqa: E402


def test_default_comparison_skips_an_experiment_with_no_pictures(monkeypatch):
    exps = [{"code": "EXP-A-1", "site": "A", "date": "2026-11-20"}, {"code": "EXP-B-1", "site": "B", "date": "2026-12-03"},
            {"code": "EXP-D-1", "site": "D", "date": "2026-12-05"}]
    counts = {"EXP-A-1": 115.0, "EXP-B-1": 98.0}
    monkeypatch.setattr(tools, "_experiments", lambda: exps)
    monkeypatch.setattr(tools, "_counts", lambda code, method, ds: {"control": [{"value": counts[code], "source_file": code}]} if code in counts else {})
    monkeypatch.setattr(tools.db, "one", lambda *a, **k: None)
    answer = tools.compare_experiments()["answer"]
    assert "EXP-B-1" in answer and "EXP-A-1" in answer and "EXP-D-1" not in answer
    assert "17 cells per field apart" in answer
    # asking for the note-only experiment by name still answers, and does not claim two unwritten protocols match
    monkeypatch.setattr(tools, "_pick", lambda q: next(e for e in exps if e["code"] == q))
    named = tools.compare_experiments("EXP-D-1", "EXP-A-1")["answer"]
    assert "can't be compared" in named and "Both used" not in named
