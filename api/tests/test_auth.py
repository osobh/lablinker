"""Who may do what: agents cannot approve; people's names come from the server; codes are one-time."""

import os
import time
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


def human(c, name):
    t = c.post("/api/login", json={"name": name, "password": "lab-pass"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_everything_needs_a_login_or_the_agent_key(secured):
    c = secured
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/files").status_code == 401
    assert c.get("/api/demo/sample-files/B_notes.txt").status_code == 401
    assert c.post("/api/demo/reset").status_code == 401
    assert c.post("/api/login", json={"name": "Omar", "password": "nope"}).status_code == 401
    assert c.get("/api/files", headers=AGENT).status_code == 200


def test_agent_key_cannot_reset_chat_recount_or_decide(secured):
    c = secured
    assert c.post("/api/demo/reset", headers=AGENT).status_code == 403
    assert c.post("/api/chat", headers=AGENT, json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 403
    assert c.post("/api/jobs/recount", headers=AGENT, json={}).status_code == 403
    flag = c.get("/api/flags", headers=AGENT).json()
    assert c.post("/api/flags/flag_x/decision", headers=AGENT, json={"decision": "approve", "actor": "Omar"}).status_code == 403


def _open_flag(c, h):
    c.post("/api/demo/reset", headers=h)
    r = c.post("/api/tools/draft_report", headers=AGENT, json={"args": {}})
    assert r.status_code == 200
    return next(f for f in c.get("/api/flags?status=open", headers=AGENT).json() if f["kind"] == "share_report")


def test_agent_can_relay_a_persons_one_time_code_and_nothing_else(secured):
    c = secured
    h = human(c, "Dr. Rama")
    flag = _open_flag(c, h)
    # an agent claiming to be anyone, with no code, is refused
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"decision": "approve", "actor": "Dr. Rama"}).status_code == 403
    code = c.post(f"/api/flags/{flag['id']}/approval-code", headers=h, json={"decision": "approve"}).json()["code"]
    # a code for another item does not work, and burns the code
    assert c.post("/api/flags/flag_other/decision", headers=AGENT, json={"code": code}).status_code == 403
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"code": code}).status_code == 403
    code = c.post(f"/api/flags/{flag['id']}/approval-code", headers=h, json={"decision": "approve"}).json()["code"]
    ok = c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"code": code, "actor": "Someone Else"})
    assert ok.status_code == 200 and ok.json()["decided_by"] == "Dr. Rama"  # the person's name, not the typed one
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"code": code}).status_code in (400, 403)


def test_a_person_cannot_pose_as_someone_else_in_the_body(secured):
    c = secured
    h = human(c, "Ben")
    flag = _open_flag(c, h)
    r = c.post(f"/api/flags/{flag['id']}/decision", headers=h, json={"decision": "approve", "actor": "Omar"})
    assert r.status_code == 200 and r.json()["decided_by"] == "Ben"


@pytest.mark.parametrize("impostor", ["Omar​", "Οmar", "Dr. Omar", " OMAR ", "Ｏmar"])
def test_four_eyes_survives_lookalike_names(secured, impostor):
    c = secured
    h = human(c, "Omar")
    c.post("/api/demo/reset", headers=h)
    c.post("/api/jobs/recount", headers=h, json={"threshold_factor": 2.5, "requested_by": "ignored"})
    end = time.time() + 30
    while time.time() < end and not [f for f in c.get("/api/flags?status=open", headers=h).json() if f["kind"] == "publish_dataset"]:
        time.sleep(0.3)
    jobs = c.get("/api/jobs", headers=h).json()
    assert jobs and jobs[0]["status"] == "done", (jobs[0]["status"], jobs[0].get("log")) if jobs else "no job"
    flag = next(f for f in c.get("/api/flags?status=open", headers=h).json() if f["kind"] == "publish_dataset")
    assert flag["proposal"]["requested_by"] == "Omar"  # taken from the login, not the body
    h2 = human(c, impostor)
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=h2, json={"decision": "approve"}).status_code == 400
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=human(c, "Priya"), json={"decision": "approve"}).status_code == 200


def test_agent_run_recount_cannot_claim_a_requester(secured):
    c = secured
    h = human(c, "Omar")
    c.post("/api/demo/reset", headers=h)
    c.post("/api/tools/run_recount", headers=AGENT, json={"args": {"threshold_factor": 2.5, "wait": True, "requested_by": "Priya"}})
    flag = next(f for f in c.get("/api/flags?status=open", headers=h).json() if f["kind"] == "publish_dataset")
    assert flag["proposal"]["requested_by"].startswith("agent")
