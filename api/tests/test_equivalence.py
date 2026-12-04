"""P5 groundwork: the pipeline's output must be reproducible, so that "same result when OpenClaw
agents drive it" is a meaningful test. Also pins the seeded result the demo depends on."""

import os
from pathlib import Path

os.environ["LAB_DEMO_PACE"] = "0"
os.environ["LAB_AUTH"] = "off"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-eq"))

from fastapi.testclient import TestClient  # noqa: E402

from app import pipeline, snapshot  # noqa: E402
from app.main import app  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo_data"


def run_local() -> dict:
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        pipeline.ingest_folder("A", DEMO / "site_a", actor="system", wait=True)
        pipeline.ingest_folder("B", DEMO / "site_b", actor="system", wait=True)
        return snapshot.take()


def test_local_pipeline_is_reproducible():
    first, second = run_local(), run_local()
    assert snapshot.diff(first, second) == {}, snapshot.diff(first, second)


def test_snapshot_pins_the_seeded_result():
    s = run_local()
    assert len(s["files"]) >= 13 and len(s["flags"]) == 6, [f[:5] for f in s["flags"]]
    kinds = sorted(f[0] for f in s["flags"])
    assert kinds.count("sensitive") == 1 and "link_proposal" in kinds, kinds
    assert not any("48213" in str(v) for v in s.values()), "identifier leaked into the snapshot"
