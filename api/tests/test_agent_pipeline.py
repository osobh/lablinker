"""P5: OpenClaw agents run the pipeline stages (gateway faked here); results equal the local pipeline."""

import os
import re
from pathlib import Path

os.environ["LAB_DEMO_PACE"] = "0"
os.environ["LAB_AUTH"] = "off"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-agents"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, openclaw, pipeline, snapshot  # noqa: E402
from app.main import app  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo_data"


def ingest_all():
    pipeline.ingest_folder("A", DEMO / "site_a", actor="system", wait=True)
    pipeline.ingest_folder("B", DEMO / "site_b", actor="system", wait=True)
    return snapshot.take()


@pytest.fixture()
def local_snapshot():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        return ingest_all()


def fake_gateway(monkeypatch, client, behave):
    """Replace the gateway: `behave(agent, stage, batch, token, run)` plays the agent."""
    calls = []

    def turn(agent, message, session, timeout=60):
        batch = re.search(r"batch (batch_\w+)", message).group(1)
        stage = re.search(r"Run the (\w+) stage", message).group(1)
        token = re.search(r"token: (\w+)", message).group(1)
        calls.append((agent, stage))

        def run(tok=token, st=stage):
            return client.post(f"/api/pipeline/{batch}/{st}", headers={"X-Stage-Token": tok})
        return behave(agent, stage, batch, token, run) or "ok"

    monkeypatch.setattr(openclaw, "agent_turn", turn)
    monkeypatch.setattr(pipeline, "agents_available", lambda: True)
    return calls


def test_agents_run_every_stage_and_the_result_equals_the_local_pipeline(monkeypatch, local_snapshot):
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        calls = fake_gateway(monkeypatch, c, lambda agent, stage, b, t, run: run())
        agent_snapshot = ingest_all()
        assert snapshot.diff(local_snapshot, agent_snapshot) == {}, snapshot.diff(local_snapshot, agent_snapshot)
        assert [a for a, _ in calls] == ["lab-intake", "lab-extraction", "lab-linking", "lab-quality"] * 2
        done = [b["props"]["done"] for b in db.query("SELECT props FROM batches")]
        assert all(d[s]["by"] == f"lab-{s}" for d in done for s in d), done  # the agents ran them, not the fallback
        assert not any(a["action"] == "fallback" for a in c.get("/api/audit").json())
        # originals are written only by the intake stage, and the inbox is emptied
        assert not any((Path(os.environ["LAB_DATA_DIR"]) / "incoming").rglob("0*"))


def test_a_skipped_stage_is_finished_by_the_local_code_and_audited(monkeypatch, local_snapshot):
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        fake_gateway(monkeypatch, c, lambda agent, stage, b, t, run: None if stage == "quality" else run())
        got = ingest_all()
        assert snapshot.diff(local_snapshot, got) == {}
        fb = [a for a in c.get("/api/audit").json() if a["action"] == "fallback"]
        assert len(fb) == 2 and all(f["target"] == "quality" for f in fb)
        assert {b["props"]["done"]["quality"]["by"] for b in db.query("SELECT props FROM batches")} == {"fallback (local code)"}


def test_an_agent_that_crashes_does_not_leave_a_half_built_batch(monkeypatch, local_snapshot):
    def behave(agent, stage, b, t, run):
        if stage == "extraction":
            raise TimeoutError("gateway timed out")
        return run()
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        fake_gateway(monkeypatch, c, behave)
        assert snapshot.diff(local_snapshot, ingest_all()) == {}
        assert any(a["action"] == "fallback" and a["target"] == "extraction" for a in c.get("/api/audit").json())


def test_a_token_only_works_for_its_own_stage_and_batch_and_order_is_enforced(monkeypatch):
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        seen = {}

        def behave(agent, stage, batch, token, run):
            seen[stage] = (batch, token)
            if stage == "intake":
                return None  # hold: nothing runs yet, so we can probe
            return run()
        fake_gateway(monkeypatch, c, behave)
        # park the driver at intake by making the agent do nothing, then probe before fallback happens: use the API directly
        batch = db.new_id("batch")
        pipeline._stage_incoming(batch, "B", [("a.txt", b"Experiment: EXP-B-9\n")], "t")
        tok = lambda s: auth.stage_token(batch, s)
        post = lambda s, t: c.post(f"/api/pipeline/{batch}/{s}", headers={"X-Stage-Token": t})
        assert post("intake", "").status_code == 403
        assert post("intake", tok("extraction")).status_code == 403  # another stage's token
        assert c.post(f"/api/pipeline/{db.new_id('batch')}/intake", headers={"X-Stage-Token": tok("intake")}).status_code == 403
        assert post("extraction", tok("extraction")).status_code == 409  # intake has not run
        assert post("nonsense", auth.stage_token(batch, "nonsense")).status_code == 404
        ok = post("intake", tok("intake"))
        assert ok.status_code == 200 and ok.json()["files"] == 1
        again = post("intake", tok("intake")).json()
        assert again["already_done"] is True and db.one("SELECT count(*) AS n FROM files WHERE batch_id = ?", [batch])["n"] == 1  # replay is harmless


def test_stage_endpoint_is_open_to_a_token_only_when_login_is_on(monkeypatch):
    monkeypatch.setenv("LAB_AUTH", "on")
    with TestClient(app) as c:
        assert c.post("/api/pipeline/batch_x/intake", headers={"X-Stage-Token": "x"}).status_code == 403  # token check, not 401
        assert c.get("/api/pipeline/batch_x").status_code == 401  # reading state still needs a login


def test_local_mode_is_unchanged_and_leaves_no_batch_record(local_snapshot):
    assert db.one("SELECT count(*) AS n FROM batches")["n"] == 0
