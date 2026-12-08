"""'Was this right?': who may give a verdict, whose name is recorded, what is kept (P41, review loop)."""

import os
import uuid
from pathlib import Path

os.environ["LAB_DEMO_PACE"] = "0"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-auth"))
os.environ["LAB_API_KEY"] = "agent-key-for-tests"
os.environ["LAB_PASSWORD"] = "lab-pass"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402

AGENT = {"X-Lab-Key": "agent-key-for-tests"}


@pytest.fixture()
def secured(monkeypatch):
    monkeypatch.setenv("LAB_AUTH", "on")
    auth._PASSWORD = "lab-pass"
    with TestClient(app) as c:
        yield c


def person(c, name):
    t = c.post("/api/login", json={"name": name, "password": "lab-pass"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def body(**kw):
    return {"question": "What heparin did Site B use?", "answer": "10 µM (B_notes.txt line 4)", "tools": ["find_protocol"],
            "sources": ["B_notes.txt"], "verdict": "wrong", "note": "", **kw}


def test_needs_a_signed_in_person_and_the_agent_key_is_refused(secured):
    c = secured
    assert c.post("/api/feedback", json=body()).status_code == 401
    assert c.post("/api/feedback", headers=AGENT, json=body()).status_code == 403
    assert c.get("/api/feedback").status_code == 401
    assert c.get("/api/feedback", headers=AGENT).status_code == 403


def test_the_reviewer_is_the_login_not_the_request(secured):
    c = secured
    mark = uuid.uuid4().hex[:8]
    r = c.post("/api/feedback", headers=person(c, "Dr. Rama"), json=body(note=f"should be 12 µM {mark}", reviewer="Somebody Else"))
    assert r.status_code == 200 and r.json()["reviewer"] == "Dr. Rama"
    rows = [x for x in c.get("/api/feedback", headers=person(c, "Dr. Rama")).json() if mark in x["note"]]
    assert len(rows) == 1 and rows[0]["reviewer"] == "Dr. Rama" and rows[0]["verdict"] == "wrong"
    assert rows[0]["sources"] == ["B_notes.txt"] and rows[0]["tools"] == ["find_protocol"]


def test_verdict_must_be_one_of_three(secured):
    c = secured
    h = person(c, "Dr. Rama")
    for v in ("right", "wrong", "unsure"):
        assert c.post("/api/feedback", headers=h, json=body(verdict=v)).status_code == 200
    assert c.post("/api/feedback", headers=h, json=body(verdict="great")).status_code == 422
    assert c.post("/api/feedback", headers=h, json={"question": "q", "answer": "a"}).status_code == 422


def test_secrets_are_replaced_and_text_is_kept_otherwise(secured):
    c = secured
    h = person(c, "Dr. Rama")
    mark = uuid.uuid4().hex[:8]
    c.post("/api/feedback", headers=h, json=body(
        question=f"Build the cohort. My data-use code is Z64-PGG {mark}",
        answer="Bearer abcdefghijklmnopqrstuvwxyz0123456789 and the token abcdefghijklmnopqrstuvwxyz012345",
        note=f"the count looks low {mark}"))
    row = next(x for x in c.get("/api/feedback", headers=h).json() if mark in x["question"])
    assert "Z64-PGG" not in row["question"] and "[secret]" in row["question"]
    assert "abcdefghijklmnopqrstuvwxyz" not in row["answer"]
    assert row["note"] == f"the count looks low {mark}"  # a reviewer's reason is kept


def test_long_text_is_cut_and_the_file_only_grows(secured):
    c = secured
    h = person(c, "Dr. Rama")
    before = len(c.get("/api/feedback", headers=h).json())
    c.post("/api/feedback", headers=h, json=body(note="the count looks low " * 150))
    rows = c.get("/api/feedback", headers=h).json()
    assert len(rows) == before + 1
    assert rows[-1]["note"].endswith("[cut]") and len(rows[-1]["note"]) < 1100
    c.post("/api/feedback", headers=h, json=body())
    assert len(c.get("/api/feedback", headers=h).json()) == before + 2


def test_the_audit_names_who_and_what_not_the_text(secured):
    c = secured
    h = person(c, "Dr. Rama")
    mark = uuid.uuid4().hex[:8]
    c.post("/api/feedback", headers=h, json=body(note=f"private reason {mark}"))
    audit = c.get("/api/audit", headers=h).json()
    mine = [a for a in audit if a["action"] == "gave feedback"]
    assert mine and mine[-1]["actor"] == "Dr. Rama"
    assert mark not in str(audit)


def test_a_reviewers_note_becomes_a_candidate_case_and_never_a_frozen_question(secured, tmp_path):
    """P41, review loop: verdict in the app -> feedback file -> candidate eval case, once, in its own file."""
    import importlib.util
    import json

    from app import feedback

    spec = importlib.util.spec_from_file_location("export_candidates", Path(__file__).resolve().parents[2] / "eval" / "export_candidates.py")
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)

    c = secured
    mark = uuid.uuid4().hex[:8]
    h = person(c, "Dr. Rama")
    c.post("/api/feedback", headers=h, json=body(verdict="wrong", note=f"shaking time should be 24 hrs {mark}"))
    c.post("/api/feedback", headers=h, json=body(verdict="right", note=f"fine {mark}"))
    out = tmp_path / "candidates.jsonl"
    new = ex.export(str(feedback._path()), str(out))
    mine = [x for x in new if mark in x["reason"]]
    assert len(mine) == 1 and mine[0]["verdict"] == "wrong"                 # a "right" is not a failure to learn from
    assert mine[0]["reason"].startswith("shaking time should be 24 hrs")    # the reviewer's reason is kept
    assert mine[0]["severity"] is None and mine[0]["must"] == [] and mine[0]["reviewer"] == "Dr. Rama"
    assert ex.export(str(feedback._path()), str(out)) == []                 # running again adds nothing
    assert len(out.read_text().splitlines()) == len(new)
    with pytest.raises(SystemExit):
        ex.export(str(feedback._path()), str(tmp_path / "questions_tau.json"))  # never into a question file
    assert all(json.loads(l)["status"] == "candidate" for l in out.read_text().splitlines())


def test_a_person_lists_only_their_own_verdicts(secured):
    """An answer can quote data behind an agreement, so one person must not read another's feedback."""
    c = secured
    mark = uuid.uuid4().hex[:8]
    assert c.post("/api/feedback", headers=person(c, "Dr. Rama"), json=body(note=f"mine {mark}")).status_code == 200
    assert any(mark in x["note"] for x in c.get("/api/feedback", headers=person(c, "Dr. Rama")).json())
    assert not any(mark in x["note"] for x in c.get("/api/feedback", headers=person(c, "Visitor")).json())
