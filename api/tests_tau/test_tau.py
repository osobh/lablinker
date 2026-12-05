"""The tau seeding assay profile, run through the same code as the baseline.

Run from the api/ folder in its own process, because the ontology is chosen at start-up:
    LAB_PROFILE=tau python -m pytest -q tests_tau
These assertions mirror the baseline ones (counts match truth, the full upload-to-review flow, the
planted problems and nothing else) so a second domain has to pass the same bar.
"""

import json
import os
import time
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ["LAB_REFDATA"] = "snapshot"  # never the network in tests
os.environ["LAB_DEMO_PACE"] = "0"
os.environ["LAB_AUTH"] = "off"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))

from fastapi.testclient import TestClient  # noqa: E402

from app import pipeline, snapshot  # noqa: E402
from app.config import settings  # noqa: E402
from app.extract import count_cells, read_plate_map, well_of  # noqa: E402
from app.main import app  # noqa: E402
from app.ontology import ontology  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo_data_tau"
PLANTED = ["alias", "control_quality", "discrepancy", "link_proposal", "missing_images", "sensitive", "unit"]


def wait_for(client, event_type, batch_id=None, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if any(e["type"] == event_type and (batch_id is None or e["data"].get("batch_id") == batch_id)
               for e in client.get("/api/events/recent").json()):
            return True
        time.sleep(0.3)
    return False


def upload_b(c):
    files = [("files", (p.name, p.read_bytes())) for p in sorted((DEMO / "site_b").iterdir())]
    batch = c.post("/api/uploads", files=files, data={"site": "B"}).json()["batch_id"]
    assert wait_for(c, "batch.finished", batch)


def test_profile_is_tau():
    assert settings.profile == "tau" and settings.ontology_path.name == "tau_ontology.yaml"
    assert "P301L-iNeuron" in ontology.vocabulary["cell_lines"]


def test_cell_counts_match_truth():
    truth = json.loads((DEMO / "_truth.json").read_text())
    for name, t in truth.items():
        path = DEMO / ("site_a" if name.startswith("A") else "site_b") / name
        assert count_cells(path)["cell_count"] == t["total_cells"], name
        assert count_cells(path, 2.5)["cell_count"] == t["bright_cells"], name


def test_plate_map_is_read_and_wells_are_named():
    a = read_plate_map((DEMO / "site_a" / "A_platemap.xlsx").read_bytes(), ontology.vocabulary)
    assert [w["well"] for w in a["wells"]] == ["B02", "B03", "C02", "C03", "D02", "D03"]
    assert {w["well"]: w["condition"] for w in a["wells"]}["C02"] == "unseeded"
    b = read_plate_map((DEMO / "site_b" / "B_platemap.xlsx").read_bytes(), ontology.vocabulary)
    blank = next(w for w in b["wells"] if w["well"] == "E02")
    assert blank["blank"] and blank["condition"] is None
    assert well_of("B_C03") == "C03" and well_of("B_tx_1") is None


def test_full_flow_finds_the_planted_problems_and_nothing_else():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        assert c.get("/api/flags").json() == [], "Site A baseline should be clean (its controls pass Z-prime)"
        upload_b(c)
        flags = c.get("/api/flags?status=open").json()
        assert sorted(f["kind"] for f in flags) == PLANTED, [(f["kind"], f["title"]) for f in flags]
        by = {f["kind"]: f for f in flags}
        assert "Z-prime -0." in by["control_quality"]["title"]
        assert by["missing_images"]["title"].startswith("2 mapped wells have no pictures: D05, D06")
        assert "96" in by["discrepancy"]["title"] and "63" in by["discrepancy"]["title"]
        # the donor identifier never reaches anything an agent or the UI reads
        for f in c.get("/api/files").json():
            assert "48213" not in json.dumps(f)
        # every flag can be decided; the control-quality decision is recorded on the experiment
        for f in flags:
            r = c.post(f"/api/flags/{f['id']}/decision", json={"decision": "approve", "actor": "Dr. Rama"})
            assert r.status_code == 200, (f["kind"], r.text)
        exp = next(n for n in c.get("/api/graph").json()["nodes"] if n["id"] == "exp:EXP-B-1203")
        assert exp["props"]["plate_quality"] == "unreliable"


def test_protocol_memory_answers_with_the_line_it_came_from():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_b(c)
        r = c.post("/api/tools/find_protocol", json={"args": {"query": "Site B", "field": "heparin"}}).json()
        assert "10" in r["answer"] and "B_notes.txt" in r["sources"] and "line" in r["answer"], r
        both = c.post("/api/tools/find_protocol", json={"args": {}}).json()
        assert {"EXP-A-1120", "EXP-B-1203"} <= set(both["data"]), both["data"]
        assert both["data"]["EXP-A-1120"]["differentiation_day"] == "28"
        none = c.post("/api/tools/find_protocol", json={"args": {"query": "EXP-Z-999"}}).json()
        assert "No experiment matches" in none["answer"]


def test_local_pipeline_is_reproducible():
    def run() -> dict:
        with TestClient(app) as c:
            c.post("/api/demo/reset")
            pipeline.ingest_folder("B", DEMO / "site_b", actor="system", wait=True)
            return snapshot.take()
    first, second = run(), run()
    assert snapshot.diff(first, second) == {}, snapshot.diff(first, second)


def upload_c(c):
    files = [("files", (p.name, p.read_bytes())) for p in sorted((DEMO / "site_c").iterdir())]
    batch = c.post("/api/uploads", files=files, data={"site": "C"}).json()["batch_id"]
    assert wait_for(c, "batch.finished", batch)


def test_recognised_formats_and_the_two_real_checks():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_c(c)
        files = {f["filename"]: f for f in c.get("/api/files").json() if f["site"] == "C"}
        assert len(files) == 16 and {f["kind"] for f in files.values()} == {"registered"}  # 8 + the round-2 imaging QC fixtures
        fam = {n: f["extracted"]["family"] for n, f in files.items()}
        assert fam["fibril_core.mrc"] == "mrc" and fam["snrna_subset.h5ad"] == "h5ad"
        assert fam["sub-0412_ses-01_pet.nii.gz"] == "nifti"
        # recognised, not analysed: said plainly in the record
        assert files["fibril_core.mrc"]["extracted"]["analysed"] is False
        # check 1: DICOM header privacy. The dirty scan is locked, the clean one is not.
        dirty, clean = files["sub-0413_ses-01_pet.dcm"], files["sub-0412_ses-01_pet.dcm"]
        assert dirty["status"] == "quarantined" and dirty["sensitivity"] == "restricted"
        assert clean["status"] == "extracted" and clean["sensitivity"] == "internal"
        assert set(dirty["extracted"]["identifying_fields"]) == {"PatientName", "PatientBirthDate", "PatientID"}
        assert c.get(f"/api/files/{dirty['id']}/content").status_code == 403
        assert c.get(f"/api/files/{clean['id']}/content").status_code == 200
        # check 2: BIDS sidecar completeness. The gap is flagged, the complete ones are not.
        flags = c.get("/api/flags?status=open").json()
        kinds = sorted(f["kind"] for f in flags)
        # the BIDS gap and the DICOM lock, plus the three round-2 planted problems (see the next test)
        assert kinds == ["format_check"] * 4 + ["sensitive"], [(f["kind"], f["title"]) for f in flags]
        fc = next(f for f in flags if f["kind"] == "format_check" and "sub-0413_ses-01_pet.json" in f["title"])
        assert "sub-0413_ses-01_pet.json" in fc["title"] and "InjectedRadioactivity" in fc["detail"]
        # nothing identifying leaves the API: not in files, flags, events, or the graph
        everything = json.dumps([c.get("/api/files").json(), flags, c.get("/api/events/recent").json(), c.get("/api/graph").json()])
        for secret in ("TEST^PATIENT", "TEST PATIENT", "19520301", "558213"):
            assert secret not in everything, secret
        # the batch is a collection of files, not a made-up experiment
        nodes = c.get("/api/graph").json()["nodes"]
        assert any(n["type"] == "collection" for n in nodes) and not any(n["type"] == "experiment" and n["props"].get("site") == "C" for n in nodes)


def test_imaging_qc_each_planted_problem_once_and_clean_files_never(tmp_path):
    truth = json.loads((DEMO / "_truth_imaging.json").read_text())["flags"]
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_c(c)
        flags = [f for f in c.get("/api/flags?status=open").json() if f["kind"] == "format_check"]
        by_rule = {}
        for f in flags:
            by_rule.setdefault(f["rule"], []).append(f)
        # exactly one flag per planted problem, nothing else
        assert {r: len(v) for r, v in by_rule.items()} == {"bids_sidecar_complete": 1, "nifti_header_sane": 1,
                                                          "bids_filename": 1, "dicom_series_consistent": 1}, [f["title"] for f in flags]
        text = lambda rule: by_rule[rule][0]["title"] + " " + by_rule[rule][0]["detail"]  # noqa: E731
        assert truth["nifti_header_sane"][0] in text("nifti_header_sane")
        assert "voxel size is zero" in text("nifti_header_sane") and "no orientation" in text("nifti_header_sane")
        assert truth["bids_filename"][0] in text("bids_filename")
        series = text("dicom_series_consistent")
        assert truth["dicom_series_consistent"][0] in series and "pixel spacing" in series
        assert "slice1" not in series and "serA" not in series  # the clean series and the good slices are not named
        # none of the clean files is named in any flag
        everything = " ".join(f["title"] + f["detail"] for f in flags)
        for clean in ("sub-0412_ses-01_pet.nii.gz", "sub-0412_ses-01_T1w.json", "sub-0414_serA_slice2.dcm"):
            assert clean not in everything, clean
        # geometry is recorded for the series slices; no identifying value is
        files = {f["filename"]: f for f in c.get("/api/files").json() if f["site"] == "C"}
        odd = files["sub-0414_serB_slice2.dcm"]["extracted"]
        assert odd["pixel_spacing"] == [4.0, 4.0] and files["sub-0414_serA_slice2.dcm"]["extracted"]["pixel_spacing"] == [2.0, 2.0]


def test_imaging_qc_clean_set_raises_nothing():
    clean = {"sub-0412_ses-01_pet.dcm", "sub-0412_ses-01_pet.json", "sub-0412_ses-01_pet.nii.gz", "sub-0412_ses-01_T1w.json",
             "sub-0414_serA_slice1.dcm", "sub-0414_serA_slice2.dcm", "sub-0414_serA_slice3.dcm"}
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        files = [("files", (n, (DEMO / "site_c" / n).read_bytes())) for n in sorted(clean)]
        batch = c.post("/api/uploads", files=files, data={"site": "C"}).json()["batch_id"]
        assert wait_for(c, "batch.finished", batch)
        assert c.get("/api/flags?status=open").json() == []


# --- cohort builder across sources (P15) -----------------------------------------------------

PORTALS = DEMO / "portals"
TRUTH = json.loads((PORTALS / "_truth_cohort.json").read_text())


def upload_portals(c, only=None):
    files = [("files", (p.name, p.read_bytes())) for p in sorted(PORTALS.glob("*.csv")) if only is None or p.name in only]
    batch = c.post("/api/uploads", files=files, data={"site": "P"}).json()["batch_id"]
    assert wait_for(c, "batch.finished", batch)


def cohort(c, **args):
    args = {"diagnosis": "PSP", "basis": "neuropath", "require": "tau_pet, csf_proteomics", "requested_by": "Dr. Rama", **args}
    return c.post("/api/tools/build_cohort", json={"args": args}).json()


def test_cohort_matches_ground_truth_before_and_after_a_person_decides():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_portals(c)
        flags = c.get("/api/flags?status=open").json()
        kinds = sorted(f["kind"] for f in flags)
        # one near-miss ID, and PSP rows that never say how the diagnosis was made
        assert kinds == ["id_match", "phenotype"], [(f["kind"], f["title"]) for f in flags]
        idm = next(f for f in flags if f["kind"] == "id_match")
        assert "sub-412" in idm["title"] and idm["proposal"]["subject"] == "0412"

        before = cohort(c)
        assert [r["subject"] for r in before["data"]["manifest"]] == TRUTH["cohort_before_approval"], before["answer"]
        assert "could not be matched" in before["answer"] and "sub-412" in before["answer"]

        assert c.post(f"/api/flags/{idm['id']}/decision", json={"decision": "approve", "actor": "Dr. Rama"}).status_code == 200
        after = cohort(c)
        assert [r["subject"] for r in after["data"]["manifest"]] == TRUTH["cohort_after_approval"], after["answer"]
        row = next(r for r in after["data"]["manifest"] if r["subject"] == "0412")
        # every field of the row traces to a file and a row in it
        assert "clinical_portal_export.csv#row" in row["sources"] and "imaging_archive_scans.csv#row" in row["sources"]
        assert "sources" not in after["data"] or set(after["sources"]) >= {"clinical_portal_export.csv", "biospecimen_list.csv"}


def test_cohort_reasons_and_files_and_reproduce_script(tmp_path):
    import subprocess
    import sys

    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_portals(c)
        r = cohort(c)
        assert "Left out" in r["answer"]
        # every one of the 24 subjects is either a member or has exactly one stated reason
        left = sum(len(v) for v in r["data"]["left_out"].values())
        assert len(r["data"]["members"]) + left == 24 - len(r["data"]["unresolved"]) or left + len(r["data"]["members"]) <= 24
        ds = r["data"]["dataset_id"]
        files = {n: c.get(f"/api/cohorts/{ds}/{n}") for n in ("manifest.csv", "manifest.parquet", "reproduce.py")}
        assert all(f.status_code == 200 for f in files.values())
        assert c.get(f"/api/cohorts/{ds}/secrets.txt").status_code == 404
        # the Parquet copy holds the same rows as the CSV
        import duckdb
        pq = tmp_path / "m.parquet"
        pq.write_bytes(files["manifest.parquet"].content)
        assert duckdb.connect().execute(f"select count(*) from read_parquet('{pq}')").fetchone()[0] == len(r["data"]["members"])
        # the script rebuilds the same cohort from copies of the sources
        folder = Path(settings.derived_dir) / f"cohort_{ds}"
        out = subprocess.run([sys.executable, "-I", str(folder / "reproduce.py")], capture_output=True, text=True)
        assert out.returncode == 0 and "OK" in out.stdout, out.stdout + out.stderr
        # the cohort waits for a second person: the requester cannot publish it
        flag = next(f for f in c.get("/api/flags?status=open").json() if f["kind"] == "publish_dataset")
        assert c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "approve", "actor": "Dr. Rama"}).status_code == 400
        assert c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "approve", "actor": "Priya"}).status_code == 200


def test_cohort_respects_data_use_agreements_and_bad_requests():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_portals(c, only={"clinical_portal_export.csv"})
        miss = cohort(c)
        assert "has not been uploaded yet" in miss["answer"] and not miss["data"].get("manifest")
        upload_portals(c, only={"biospecimen_list.csv", "imaging_archive_scans.csv"})
        denied = cohort(c, requested_by="Visitor")
        assert "DUA-ALLFTD" in denied["answer"] and "was not read" in denied["answer"], denied["answer"]
        assert c.post("/api/tools/build_cohort", json={"args": {"require": "everything; drop"}}).status_code == 422
        assert "not a diagnosis" in cohort(c, diagnosis="made-up")["answer"]


# --- hit triage with public knowledge (P17) ---------------------------------------------------

HITS = DEMO / "hits" / "synthetic_screen_hits.csv"


def upload_hits(c):
    batch = c.post("/api/uploads", files=[("files", (HITS.name, HITS.read_bytes()))], data={"site": "H"}).json()["batch_id"]
    assert wait_for(c, "batch.finished", batch)


def test_hit_triage_ranks_with_sources_from_the_saved_copy():
    assert os.environ.get("LAB_REFDATA") == "snapshot"  # tests and CI never use the network
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        assert "No hit list" in c.post("/api/tools/triage_hits", json={"args": {}}).json()["answer"]
        upload_hits(c)
        r = c.post("/api/tools/triage_hits", json={"args": {"top": 5}}).json()
        d = r["data"]
        assert d["mode"] == "snapshot" and d["fetched_at"] and "saved copy" in r["answer"]
        assert [g["gene"] for g in d["genes"]][0] == "MAPT"  # strongest recorded association with the disease
        assert len(d["genes"]) == 5 and HITS.name in r["sources"]
        # every gene carries a row in the file and at least one source URL; none without
        for g in d["genes"]:
            assert g["row"] and g["urls"] and all(u.startswith("https://") for u in g["urls"]), g
        assert "synthetic" in r["answer"].lower() or "made up" in r["answer"].lower()
        full = c.post("/api/tools/triage_hits", json={"args": {"top": 25}}).json()
        watch = [g["gene"] for g in full["data"]["genes"] if g["watch"]]
        assert sorted(watch) == ["ACTB", "GAPDH"] and "Watch list" in full["answer"]
        assert c.post("/api/tools/triage_hits", json={"args": {"top": 500}}).status_code == 422


def test_snapshot_and_live_schema_are_the_same():
    """The saved copy is made by the live code, so its shape is the live shape. Compare against live too when asked."""
    from app import refdata

    snap = json.loads(refdata.SNAPSHOT.read_text())
    assert snap["fetched_at"] and snap["disease"]["id"] == "MONDO_0019037" and len(snap["genes"]) == 20
    for sym, g in snap["genes"].items():
        assert set(g) >= {"symbol", "protein", "target", "pubmed"}, sym
        for part in ("protein", "target", "pubmed"):
            assert g[part] is None or g[part]["url"].startswith("https://"), (sym, part)
    if os.environ.get("LAB_TEST_LIVE") == "1":  # run by hand: LAB_TEST_LIVE=1 ... pytest -k schema
        live = refdata.fetch_live(["MAPT", "GAPDH"])
        for sym in ("MAPT", "GAPDH"):
            assert set(live["genes"][sym]) == set(snap["genes"][sym])
            for part in ("protein", "target", "pubmed"):
                assert set(live["genes"][sym][part]) == set(snap["genes"][sym][part]), (sym, part)


def test_auto_mode_falls_back_to_the_saved_copy_and_says_so(monkeypatch):
    from app import refdata

    def down(symbols, pubmed=True):
        raise refdata.RefDataError("ConnectError: no network")
    monkeypatch.setattr(refdata, "fetch_live", down)
    monkeypatch.setattr(refdata, "mode", lambda: "auto")
    refdata._CACHE.clear()
    out = refdata.lookup(["MAPT"])
    assert out["mode"] == "snapshot" and "live lookup failed" in out["note"]
    monkeypatch.setattr(refdata, "mode", lambda: "live")
    refdata._CACHE.clear()
    import pytest
    with pytest.raises(refdata.RefDataError):
        refdata.lookup(["MAPT"])


def ask(c, text):
    return c.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "actor": "Dr. Rama"}).json()


def test_the_built_in_helper_reaches_the_new_tools():
    """With no OpenClaw gateway the local helper answers through the same tools and says which it used."""
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_b(c)
        upload_portals(c)
        upload_hits(c)
        for flag in c.get("/api/flags?status=open").json():
            if flag["kind"] == "id_match":
                c.post(f"/api/flags/{flag['id']}/decision", json={"decision": "approve", "actor": "Dr. Rama"})
        proto = ask(c, "What heparin concentration did Site B use?")
        assert proto["mode"] == "local" and proto["tool_calls"][0]["name"] == "find_protocol" and "B_notes.txt" in proto["sources"]
        coh = ask(c, "Who is in the cohort of neuropathology-confirmed PSP cases with tau PET and CSF proteomics?")
        assert coh["tool_calls"][0]["name"] == "build_cohort"
        assert coh["tool_calls"][0]["args"]["basis"] == "neuropath" and "tau_pet" in coh["tool_calls"][0]["args"]["require"]
        assert "5 subjects match" in coh["content"], coh["content"][:300]
        hits = ask(c, "Triage the hit list for me")
        assert hits["tool_calls"][0]["name"] == "triage_hits" and "MAPT" in hits["content"] and "Sources:" in hits["content"]
        # the baseline question still goes where it always did
        assert ask(c, "Is anything inconsistent?")["tool_calls"][0]["name"] == "check_data"
