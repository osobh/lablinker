"""Feedback on a tau answer carries the cohort question and the tool, and a data-use code in it is never kept."""

import os
import uuid
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ["LAB_REFDATA"] = "snapshot"
os.environ["LAB_DEMO_PACE"] = "0"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))
os.environ["LAB_API_KEY"] = "agent-key-for-tests"
os.environ["LAB_PASSWORD"] = "lab-pass"

from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402


def test_a_cohort_answer_marked_wrong_is_kept_without_the_code(monkeypatch):
    monkeypatch.setenv("LAB_AUTH", "on")
    auth._PASSWORD = "lab-pass"
    with TestClient(app) as c:
        t = c.post("/api/login", json={"name": "Dr. Rama", "password": "lab-pass"}).json()["token"]
        h = {"Authorization": f"Bearer {t}"}
        mark = uuid.uuid4().hex[:8]
        r = c.post("/api/feedback", headers=h, json={
            "question": f"Build a cohort of neuropathology-confirmed PSP cases. My data-use code is Q7K-2MD {mark}",
            "answer": "4 cases: 0401, 0403, 0418, 0420", "tools": ["build_cohort"], "sources": ["clinical_portal_export.csv"],
            "verdict": "wrong", "note": f"one near-miss ID was not counted {mark}"})
        assert r.status_code == 200
        row = next(x for x in c.get("/api/feedback", headers=h).json() if mark in x["note"])
        assert row["tools"] == ["build_cohort"] and "Q7K-2MD" not in row["question"]
        assert row["reviewer"] == "Dr. Rama"
