"""End-to-end checks: run with `pytest` from the api/ folder."""

import json
import os
import time
from pathlib import Path

os.environ["LAB_DEMO_PACE"] = "0"
os.environ["LAB_AUTH"] = "off"  # auth has its own tests in test_auth.py
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test"))

from fastapi.testclient import TestClient  # noqa: E402

from app.extract import count_cells  # noqa: E402
from app.main import app  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "demo_data"


def wait_job(client, timeout=90):
    """Wait for the newest job to finish and return it (its log says why, if it failed)."""
    end = time.time() + timeout
    while time.time() < end:
        j = client.get("/api/jobs").json()[0]
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.3)
    return client.get("/api/jobs").json()[0]


def wait_for(client, event_type, batch_id=None, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if any(e["type"] == event_type and (batch_id is None or e["data"].get("batch_id") == batch_id)
               for e in client.get("/api/events/recent").json()):
            return True
        time.sleep(0.3)
    return False


def test_cell_counts_match_truth():
    truth = json.loads((DEMO / "_truth.json").read_text())
    for name, t in truth.items():
        path = DEMO / ("site_a" if name.startswith("A") else "site_b") / name
        assert count_cells(path)["cell_count"] == t["total_cells"], name
        assert count_cells(path, 2.5)["cell_count"] == t["bright_cells"], name


def test_full_flow():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        assert c.get("/api/flags").json() == [], "Site A baseline should be clean"

        files = [("files", (p.name, p.read_bytes())) for p in sorted((DEMO / "site_b").iterdir())]
        batch = c.post("/api/uploads", files=files, data={"site": "B"}).json()["batch_id"]
        assert wait_for(c, "batch.finished", batch)

        kinds = sorted(f["kind"] for f in c.get("/api/flags?status=open").json())
        assert kinds == ["alias", "discrepancy", "link_proposal", "missing_images", "sensitive", "unit"]

        note = next(f for f in c.get("/api/files").json() if f["filename"] == "B_notes.txt")
        assert note["status"] == "quarantined"
        assert "DN-48213" not in c.get(f"/api/files/{note['id']}/content").text

        for f in c.get("/api/flags?status=open").json():
            assert c.post(f"/api/flags/{f['id']}/decision", json={"decision": "approve", "actor": "test"}).status_code == 200

        job = c.post("/api/jobs/recount", json={"threshold_factor": 2.5}).json()
        j = wait_job(c)
        assert j["status"] == "done", (j["status"], j.get("log"))
        ds = c.get("/api/datasets").json()[0]
        assert ds["status"] == "pending_review"

        answer = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Is anything inconsistent?"}]}).json()
        assert answer["mode"] == "local" and answer["content"]


def test_requester_cannot_publish_own_dataset():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        c.post("/api/jobs/recount", json={"threshold_factor": 2.5, "requested_by": "Ana"})
        end = time.time() + 60
        while time.time() < end and c.get("/api/jobs").json()[0]["status"] not in ("done", "failed"):
            time.sleep(0.3)
        flag = next(f for f in c.get("/api/flags?status=open").json() if f["kind"] == "publish_dataset")
        same = c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "approve", "actor": "ana"})
        assert same.status_code == 400
        other = c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "approve", "actor": "Ben"})
        assert other.status_code == 200
        assert c.get("/api/datasets").json()[0]["status"] == "published"


# --- ontology enforcement at write time (P7) -----------------------------------



def test_edge_domain_range_and_unknown_relationship():
    from app import db
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        exp = db.one("SELECT id FROM nodes WHERE type = 'experiment'")["id"]
        plot = db.one("SELECT id FROM nodes WHERE type = 'plot'")["id"]
        img = db.one("SELECT id FROM nodes WHERE type = 'cell_image'")["id"]
        assert c.get("/api/ontology/validate-edge", params={"src": exp, "rel": "has_file", "dst": plot}).json()["allowed"]
        bad = c.get("/api/ontology/validate-edge", params={"src": plot, "rel": "uses_cell_line", "dst": img}).json()
        assert not bad["allowed"] and "CellLine" in bad["reason"]
        assert not c.get("/api/ontology/validate-edge", params={"src": exp, "rel": "likes", "dst": img}).json()["allowed"]
        assert not c.get("/api/ontology/validate-edge", params={"src": exp, "rel": "has_file", "dst": "nope"}).json()["allowed"]
        try:
            db.add_edge(plot, img, "uses_cell_line")
            raise AssertionError("edge should have been refused")
        except db.OntologyViolation:
            pass
        assert not db.one("SELECT 1 FROM edges WHERE src = ? AND rel = 'uses_cell_line'", [plot])


def test_functional_relationship_one_cell_line_per_experiment():
    from app import db
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        exp = db.one("SELECT src FROM edges WHERE rel = 'uses_cell_line'")["src"]
        db.upsert_node("cell:HeLa", "cell_line", "HeLa", {})
        try:
            db.add_edge(exp, "cell:HeLa", "uses_cell_line")
            raise AssertionError("a second cell line should be refused")
        except db.OntologyViolation as e:
            assert "one target" in str(e)


def test_lineage_follows_derived_from_two_hops():
    from app import db
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        img = db.one("SELECT id FROM nodes WHERE type = 'cell_image'")["id"]
        db.upsert_node("dataset:d1", "dataset", "d1", {}); db.upsert_node("dataset:d2", "dataset", "d2", {})
        db.add_edge("dataset:d1", img, "derived_from"); db.add_edge("dataset:d2", "dataset:d1", "derived_from")
        got = {n["id"] for n in c.get("/api/lineage/dataset:d2").json()["derived_from"]}
        assert got == {"dataset:d1", img}


def test_missing_required_field_is_flagged_not_guessed():
    from app import pipeline
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        note = b"Site B run notes, 4 Dec 2026\nRan TX-17 on HeLa cells, 24 hr incubation.\nVehicle ctrl and treated imaged.\nScientist: J. Okafor\n"
        pipeline.start_batch("B", [("B_notes.txt", note)], wait=True)
        flags = c.get("/api/flags?status=open").json()
        mf = [f for f in flags if f["kind"] == "missing_field"]
        assert mf and "dose" in mf[0]["title"], [f["title"] for f in flags]


# --- tool guardrails: input shape and output meaning (P6) --------------------------

def test_tool_input_is_validated_for_every_tool():
    from app import tools
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        bad = {
            "find_experiment": {"query": "x" * 400},
            "compare_experiments": {"a": "not-a-code"},
            "recalculate": {"drop": "x" * 400},
            "find_protocol": {"field": "heparin; drop table"},
            "build_cohort": {"require": "everything; drop"},
            "triage_hits": {"top": 500},
            "find_literature": {"gene": "MAPT; drop"},
            "check_data": {"surprise": 1},
            "draft_report": {"requested_by": "y" * 200},
            "graph_neighbors": {"node": "exp:does-not-exist"},
            "run_recount": {"threshold_factor": 99},
        }
        assert set(bad) == set(tools.TOOLS), "every tool needs a malformed-input case"
        for name, args in bad.items():
            r = c.post(f"/api/tools/{name}", json={"args": args})
            assert r.status_code == 422, (name, r.status_code, r.text)
        # unknown extra field is refused, not silently dropped
        assert c.post("/api/tools/find_experiment", json={"args": {"query": "Site A", "evil": "x"}}).status_code == 422
        # good calls still work, with string-typed arguments as the OpenClaw skill script sends them
        assert c.post("/api/tools/find_experiment", json={"args": {"query": "Site A"}}).status_code == 200
        assert c.post("/api/tools/compare_experiments", json={"args": {"a": "EXP-A-1120", "b": ""}}).status_code == 200


def test_tool_output_without_sources_or_with_pii_is_stopped():
    from app import guard, tools
    import pytest
    with pytest.raises(guard.ToolOutputError):
        guard.validate_output("find_experiment", {"answer": "x", "data": {"n": 1}, "sources": []})
    with pytest.raises(guard.ToolOutputError):
        guard.validate_output("find_experiment", {"answer": None, "data": {}, "sources": []})
    out, notes = guard.validate_output("find_experiment", {"answer": "Donor ID: DN-48213 and mail a@b.org", "data": {"t": "Donor ID: DN-48213"}, "sources": ["B_notes.txt"]})
    assert "DN-48213" not in out["answer"] and "DN-48213" not in str(out["data"]) and notes
    # through the live path: a tool that leaks is redacted before the agent sees it
    tools.TOOLS["leaky"] = {"fn": lambda: {"answer": "Donor ID: DN-48213", "data": {}, "sources": ["B_notes.txt"]}, "description": "", "params": {}}
    guard.INPUT_MODELS["leaky"] = guard.NoArgs
    try:
        assert "DN-48213" not in tools.call("leaky", {})["answer"]
    finally:
        tools.TOOLS.pop("leaky"); guard.INPUT_MODELS.pop("leaky")


# --- sensitivity, selection, recount scope (from the security and adversarial reviews) --------------

def _upload_b(c, extra=None, replace=None):
    files = []
    for p in sorted((DEMO / "site_b").iterdir()):
        files.append(("files", (p.name, (replace or {}).get(p.name, p.read_bytes()))))
    for name, data in (extra or {}).items():
        files.append(("files", (name, data)))
    b = c.post("/api/uploads", files=files, data={"site": "B"}).json()["batch_id"]
    assert wait_for(c, "batch.finished", b)
    return b


def test_identifier_evasions_are_caught_in_every_file_type_and_name():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        evil = {
            "n_csv.csv": b"well,condition,replicate,cells_per_field,note\nB_tx_1,tx,1,66,Donor ID: DN-48213\n",
            "n_log.log": b"run ok\nDonor-ID DN 48213\n",
            "n_utf16.txt": "Donor ID: DN-48213".encode("utf-16"),
            "n_wrap.txt": b"Donor ID:\nDN-\n48213\n",
            "n_full.txt": "Donor：ＤＮ‐48213".encode(),
            "n_zw.txt": "D​onor ID DN-48213".encode(),
            "DonorID_DN-48213.txt": b"nothing inside",
            "n_blob.bin": bytes(range(256)),
        }
        _upload_b(c, extra=evil)
        for f in c.get("/api/files").json():
            if f["filename"] in evil or f["filename"].startswith("[donor_id"):
                assert f["sensitivity"] == "restricted" and f["status"] == "quarantined", f["filename"]
            blob = str(f)
            assert "DN-48213" not in blob and "48213" not in blob, f["filename"]
            if f["kind"] in ("note", "table", "unknown") and f["status"] == "quarantined":
                r = c.get(f"/api/files/{f['id']}/content")
                assert "48213" not in r.text, f["filename"]


def test_second_unlabelled_mention_is_redacted_and_email_alone_is_redacted_not_locked():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        notes = (DEMO / "site_b" / "B_notes.txt").read_bytes() + b"\nRe-check line DN-48213 with the cell bank.\n"
        _upload_b(c, replace={"B_notes.txt": notes}, extra={"contact.txt": b"Questions to jane.doe@corp.com about the plate."})
        files = {f["filename"]: f for f in c.get("/api/files").json()}
        assert "48213" not in c.get(f"/api/files/{files['B_notes.txt']['id']}/content").text
        assert "48213" not in str(files["B_notes.txt"]["extracted"])
        em = files["contact.txt"]
        assert em["status"] != "quarantined" and em["sensitivity"] == "confidential"
        assert "jane.doe" not in c.get(f"/api/files/{em['id']}/content").text


def test_guard_scans_sources_nested_data_and_string_arguments():
    from app import guard
    import pytest
    out, notes = guard.validate_output("find_experiment", {"answer": "ok", "data": {"note": "Donor ID:\nAB-1234", "deep": [{"x": "mail me a@b.org"}]},
                                                           "sources": ["jane@corp.com_ctrl_1.png"]})
    assert "AB-1234" not in str(out) and "a@b.org" not in str(out) and "jane@corp.com" not in str(out) and notes
    with pytest.raises(guard.ToolInputError):
        guard.validate_input("find_experiment", {"query": "Donor ID: DN-48213 please"})
    micro, n = guard.validate_output("find_experiment", {"answer": "0.5 µM", "data": {}, "sources": []})
    assert micro["answer"] == "0.5 µM" and not n  # units are left alone


def test_unknown_experiment_is_not_silently_replaced_by_the_latest_one():
    with TestClient(app) as c:
        c.post("/api/demo/reset"); _upload_b(c)
        for q in ("EXP-Z-999", "zzz nothing", "What was the passage number of the HEK cells?"):
            r = c.post("/api/tools/find_experiment", json={"args": {"query": q}}).json()
            assert "No experiment matches" in r["answer"] and r["sources"] == [], q
        assert "EXP-B-1203" in c.post("/api/tools/find_experiment", json={"args": {"query": "Site B today"}}).json()["answer"]
        assert "No experiment matches" in c.post("/api/tools/compare_experiments", json={"args": {"a": "EXP-Z-999"}}).json()["answer"]


def test_recount_only_uses_reviewed_images_and_says_what_it_left_out():
    with TestClient(app) as c:
        c.post("/api/demo/reset"); _upload_b(c)
        c.post("/api/jobs/recount", json={"threshold_factor": 2.5})
        j = wait_job(c)
        assert j["status"] == "done", (j["status"], j.get("log"))
        ds = c.get("/api/datasets").json()[0]
        assert len(ds["parents"]) == 4, ds["parents"]  # only Site A's four images: Site B still has open items
        for f in c.get("/api/flags?status=open").json():
            c.post(f"/api/flags/{f['id']}/decision", json={"decision": "approve", "actor": "t"})
        c.post("/api/jobs/recount", json={"threshold_factor": 2.5}); time.sleep(3)
        assert len(c.get("/api/datasets").json()[0]["parents"]) == 7


def test_cross_site_code_collision_and_self_or_mirror_links():
    from app import db
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        note = b"Experiment: EXP-A-1120\nRan TX-17 on HeLa cells, 5 uM, 24 hr.\nScientist: X\n"
        from app import pipeline
        pipeline.start_batch("B", [("B_notes.txt", note)], wait=True)
        a = db.one("SELECT props FROM nodes WHERE id = 'exp:EXP-A-1120'")["props"]
        assert a["site"] == "A" and a["cell_line"] == "HEK293", "Site A's record must be untouched"
        assert any("already belongs to another site" in f["title"] for f in c.get("/api/flags").json())
        try:
            db.add_edge("exp:EXP-A-1120", "exp:EXP-A-1120", "same_protocol_as")
            raise AssertionError("self link")
        except db.OntologyViolation:
            pass
        db.add_edge("exp:EXP-A-1120", "exp:EXP-A-1120-B", "same_protocol_as")
        assert db.add_edge("exp:EXP-A-1120-B", "exp:EXP-A-1120", "same_protocol_as") is None  # mirror of the same link


def test_percent_difference_is_the_same_whichever_experiment_is_named_first():
    with TestClient(app) as c:
        c.post("/api/demo/reset"); _upload_b(c)
        ab = c.post("/api/tools/compare_experiments", json={"args": {"a": "EXP-A-1120", "b": "EXP-B-1203"}}).json()
        ba = c.post("/api/tools/compare_experiments", json={"args": {"a": "EXP-B-1203", "b": "EXP-A-1120"}}).json()
        pct = lambda r: next(x["diff_pct"] for x in r["data"]["rows"] if x["condition"] == "treated")
        assert pct(ab) == pct(ba) == -4.8  # the newer Site B run against the older Site A run
        assert "EXP-B-1203 vs EXP-A-1120: -4.8%" in ab["answer"] and "EXP-B-1203 vs EXP-A-1120: -4.8%" in ba["answer"]


def test_second_weekly_draft_is_not_made_while_one_is_waiting():
    """The guard is in the tool, so a scheduled agent, a chat and a person all get the same behaviour."""
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        open_updates = lambda: [f for f in c.get("/api/flags?status=open").json() if f["kind"] == "share_report"]
        before = len(open_updates())
        first = c.post("/api/tools/draft_report", json={"args": {}}).json()
        second = c.post("/api/tools/draft_report", json={"args": {}}).json()
        assert len(open_updates()) == before + 1, "a second call must not raise a second approval item"
        assert first["data"]["report_id"] == second["data"]["report_id"]
        assert second["data"].get("existing") is True and "already waiting" in second["answer"]
        # once a person decides it, a new draft is allowed again
        flag = open_updates()[-1]
        r = c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "reject", "actor": "Dr. Rama"})
        assert r.status_code == 200, r.text
        third = c.post("/api/tools/draft_report", json={"args": {}}).json()
        assert third["data"]["report_id"] != first["data"]["report_id"]
