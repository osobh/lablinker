"""The calculator does the sums an agent used to do in its head, and changes nothing."""

import os
from pathlib import Path

os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test"))

from app import tools  # noqa: E402

IMG = {"EXP-A-1": {"control": [115.0, 115.0], "treated": [68.0, 72.0]}, "EXP-B-1": {"control": [98.0, 108.0, 89.0], "treated": [66.0, 71.0, 63.0]}}


def _fake(monkeypatch):
    exps = [{"code": "EXP-A-1", "site": "A", "date": "2026-11-20"}, {"code": "EXP-B-1", "site": "B", "date": "2026-12-03"}]
    monkeypatch.setattr(tools, "_experiments", lambda: exps)
    monkeypatch.setattr(tools, "_counts", lambda code, *a: {c: [{"value": v, "replicate": i + 1, "source_file": f"{code[4]}_{c}_{i + 1}.png"}
                                                            for i, v in enumerate(vs)] for c, vs in IMG[code].items()})
    monkeypatch.setattr(tools.db, "query", lambda *a, **k: [{"source_file": "B_treated_3.png", "value": 96.0, "replicate": 3}])


def test_leaving_a_picture_out(monkeypatch):
    _fake(monkeypatch)
    answer = tools.recalculate(drop="3")["answer"]
    assert "As recorded (image counts): 66.7" in answer and "68.5 cells per field, n=2" in answer
    assert "EXP-B-1 vs EXP-A-1: -4.8% as recorded, -2.1% in the what-if" in answer
    assert "EXP-B-1 vs EXP-A-1: -4.8% as recorded" in tools.recalculate(experiment="")["answer"]
    monkeypatch.setattr(tools, "_pick", lambda q: tools._experiments()[0])
    assert "EXP-B-1 vs EXP-A-1: -4.8%" in tools.recalculate(experiment="Site A")["answer"]  # same sign from either side


def test_using_the_table_value_and_share_of_control(monkeypatch):
    _fake(monkeypatch)
    answer = tools.recalculate(use_table="B_treated_3")["answer"]
    assert "77.7 cells per field, n=3" in answer and "table 96, picture 63" in answer
    assert "68% as recorded" in answer


def test_an_unknown_picture_calculates_nothing(monkeypatch):
    _fake(monkeypatch)
    answer = tools.recalculate(drop="B_treated_9.png")["answer"]
    assert answer.startswith("Nothing was calculated") and "cells per field" not in answer
