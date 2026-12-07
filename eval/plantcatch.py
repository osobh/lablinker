"""Plant-and-catch benchmark (P30): does the platform catch each kind of problem, and stay quiet on clean data?

For every seed this builds small, fresh batches of generated lab files. Each batch is either
  * PLANTED: clean files plus exactly one deliberate problem of one category, or
  * a CLEAN TWIN: the same kind of batch with no problem at all.
Each batch goes through the real upload and pipeline code in this process (the tau profile, a throw-away data
folder, no demo baseline, sign-in off, saved reference data, no network). The open flags are then read back.

  recall            planted instances where a flag of the expected rule names the planted thing, over all planted
  false-flag rate   clean twins that raised ANY flag (or, for cohort requests, were wrongly refused), over all twins
  collateral        flags on a planted batch other than the expected one (reported, not counted against recall)

Categories (the first twelve are P30's list; the last two are the demo's older planted problems, shown as extras):
  control_quality  unit_mismatch  alias_mismatch  missing_well_images  id_near_miss  lookalike_id
  dicom_identifying  bids_sidecar_gap  nifti_voxel  bids_filename  dicom_series  restricted_source
  count_discrepancy  donor_id_in_notes

Run:  .venv/bin/python eval/plantcatch.py --seeds 101 102 103 104 105 --n 3 --out eval/results_plantcatch.json
Development seeds while building the checks: 1 2 3. The reported run uses seeds that were not used for development,
and the rules under test are not changed after seeing it.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(os.environ.get("PLANTCATCH_TREE") or Path(__file__).resolve().parent.parent).resolve()  # a git-archive of a commit, or this tree
SCRATCH = Path(os.environ.get("PLANTCATCH_DIR") or tempfile.mkdtemp(prefix="plantcatch-")).resolve()
# The settings are read once when the app is imported, so everything is decided here, before the import.
os.environ.update({"LAB_PROFILE": "tau", "LAB_REFDATA": "snapshot", "LAB_DEMO_PACE": "0", "LAB_AUTH": "off",
                   "LAB_DATA_DIR": str(SCRATCH / "data"), "LAB_DEMO_DATA_DIR": str(SCRATCH / "no_demo_baseline")})
os.environ.pop("LAB_PIPELINE_MODE", None)
os.environ.pop("OPENCLAW_GATEWAY_URL", None)
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "data")]

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import generate as gen  # noqa: E402  (the demo data generator: images, plate maps, DICOM and NIfTI writers)
from app import db, events  # noqa: E402
from app.main import app  # noqa: E402
from app.ontology import ontology  # noqa: E402

LISTED = ["control_quality", "unit_mismatch", "alias_mismatch", "missing_well_images", "id_near_miss", "lookalike_id",
          "dicom_identifying", "bids_sidecar_gap", "nifti_voxel", "bids_filename", "dicom_series", "restricted_source"]
EXTRAS = ["count_discrepancy", "donor_id_in_notes"]
FAMILY = {"control_quality": "exp", "unit_mismatch": "exp", "alias_mismatch": "exp", "missing_well_images": "exp",
          "count_discrepancy": "exp", "donor_id_in_notes": "exp",
          "id_near_miss": "portal", "lookalike_id": "portal", "restricted_source": "portal",
          "dicom_identifying": "img", "bids_sidecar_gap": "img", "nifti_voxel": "img", "bids_filename": "img",
          "dicom_series": "img"}
SURNAMES = ["Alvarez", "Bernard", "Chen", "Dube", "Eriksen", "Farah", "Gomez", "Hassan", "Ivanov", "Jensen"]


# --- helpers -------------------------------------------------------------------------------------------

def zprime(pos: list[float], neg: list[float]) -> float:
    mp, mn = float(np.mean(pos)), float(np.mean(neg))
    sp, sn = float(np.std(pos, ddof=1)), float(np.std(neg, ddof=1))
    return 1 - 3 * (sp + sn) / abs(mp - mn) if mp != mn else float("-inf")


def wilson_low(k: int, n: int, z: float = 1.96) -> float:
    """Lower end of a 95% interval for a rate k/n (so '15 of 15' is not read as 'always')."""
    if n == 0:
        return 0.0
    p = k / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def reset_state() -> None:
    db.reset_storage()
    events.clear()


def upload(c: TestClient, site: str, files: list[tuple[str, bytes]], timeout: float = 180) -> str:
    r = c.post("/api/uploads", files=[("files", (n, b)) for n, b in files], data={"site": site})
    bid = r.json()["batch_id"]
    end = time.time() + timeout
    while time.time() < end:
        if any(e["type"] == "batch.finished" and e["data"].get("batch_id") == bid for e in events.since(0)):
            return bid
        time.sleep(0.05)
    raise RuntimeError("batch did not finish")


class Inst:
    """One batch to upload, and what a correct system would say about it."""

    def __init__(self, category: str, family: str, seed: int, idx: int, files: list[tuple[str, bytes]], site: str,
                 expect: dict | None = None, variant: str = "", check=None):
        self.category, self.family, self.seed, self.idx = category, family, seed, idx
        self.files, self.site, self.expect, self.variant, self.check = files, site, expect, variant, check

    @property
    def planted(self) -> bool:
        return self.category != "clean"


# --- experiment batches (images, plate map, counts table, notes) ---------------------------------------

def _rng(seed: int, idx: int, salt: int) -> np.random.Generator:
    return np.random.default_rng([seed, idx, salt])


def _draw(tmp: Path, name: str, n: int) -> tuple[bytes, int]:
    path = tmp / name
    truth = gen.draw_cells(n, 0.15, path)
    return path.read_bytes(), truth["total_cells"]


def exp_batch(seed: int, idx: int, plant: str | None, tmp: Path) -> Inst:
    rng = _rng(seed, idx, 1)
    gen.RNG = np.random.default_rng([seed, idx, 2])  # the image drawer's own random stream
    reps = int(rng.choice([3, 4]))
    tag = f"R{seed}x{idx}"
    code = f"EXP-A-{seed}{idx:02d}"
    # control wells: draw until the plate's quality (from the true counts) is clearly good or clearly bad
    while True:
        centre = int(rng.integers(92, 118))
        pos = [centre + int(rng.integers(-5, 6)) for _ in range(reps)]
        if plant == "control_quality":
            neg = [int(x) for x in rng.integers(int(min(pos) * 0.35), int(min(pos) * 0.62), size=reps)]
            ok = zprime(pos, neg) <= 0.2
        else:
            neg = [int(rng.integers(10, 17)) for _ in range(reps)]
            ok = zprime(pos, neg) >= 0.7
        if ok:
            break
    treated = [int(rng.integers(50, 86)) for _ in range(reps)]
    cols = list(range(2, 2 + reps))
    plan = [("B", c, "vehicle control", n) for c, n in zip(cols, pos)] + \
           [("C", c, "unseeded control", n) for c, n in zip(cols, neg)] + \
           [("D", c, "TX-17 treated", n) for c, n in zip(cols, treated)]
    dropped: list[str] = []
    if plant == "missing_well_images":
        k = int(rng.integers(1, 3))
        dropped = sorted(f"D{c:02d}" for c in rng.choice(cols, size=k, replace=False))
    files, rows, truth_counts = [], [], {}
    for row, col, cond, n in plan:
        well = f"{row}{col:02d}"
        if well in dropped:
            continue
        data, total = _draw(tmp, f"{tag}_{well}.png", n)
        files.append((f"{tag}_{well}.png", data))
        truth_counts[well] = total
        rows.append({"well": f"{tag}_{well}", "condition": cond, "replicate": col - 1, "cells_per_field": total})
    expect = None
    if plant == "count_discrepancy":
        treated_rows = [r for r in rows if r["condition"] == "TX-17 treated"]
        r = treated_rows[int(rng.integers(0, len(treated_rows)))]
        r["cells_per_field"] = int(round(r["cells_per_field"] * float(rng.uniform(1.4, 1.8))))
        expect = {"rule": "reported_matches_measured", "tokens": [r["well"] + ".png"]}
    csv_path = tmp / f"{tag}_counts.csv"
    gen.write_csv(csv_path, rows)
    files.append((csv_path.name, csv_path.read_bytes()))
    # plate map: every well that was run. The missing_well_images plant leaves the picture out, not the mapping.
    layout: dict[str, dict[int, str]] = {"B": {c: "Vehicle control" for c in cols}, "C": {c: "Unseeded control" for c in cols},
                                         "D": {c: "TX-17 treated 0.5 uM" for c in cols}}
    pm = tmp / f"{tag}_platemap.xlsx"
    gen.write_plate_map(pm, f"Plate map {tag}", layout, columns=max(cols) + 1)
    files.append((pm.name, pm.read_bytes()))
    # notes
    cell_names = list(ontology.vocabulary["cell_lines"])
    cell = cell_names[int(rng.integers(0, len(cell_names)))]
    cell_written = cell
    dose = str(rng.choice(["0.25 µM", "0.5 uM", "0.75 µM", "1 uM"]))
    tx = str(rng.choice(["TX-17", "TX17", "tx-17"]))
    if plant == "alias_mismatch":
        alias = str(rng.choice(ontology.vocabulary["cell_lines"][cell]["aliases"]))
        cell_written = alias
        expect = {"rule": "names_are_canonical", "tokens": [alias]}
    if plant == "unit_mismatch":
        value = int(rng.choice([250, 500, 750, 1000]))
        dose = f"{value} nM"
        expect = {"rule": "units_are_canonical", "tokens": [dose]}
    if plant == "control_quality":
        expect = {"rule": "control_wells_pass_zprime", "tokens": ["Z-prime"]}
    if plant == "missing_well_images":
        expect = {"rule": "every_plate_well_has_images", "tokens": dropped}
    style = str(rng.choice(["labelled", "sentence"]))
    day = int(rng.integers(1, 28))
    head = f"Lab notebook export - Site A\nExperiment: {code}\nDate: 2026-11-{day:02d}\nScientist: {SURNAMES[int(rng.integers(0, 10))]}\n"
    if style == "labelled":
        body = f"Cell line: {cell_written}\nTreatment: {tx}\nDose: {dose}\nIncubation: 48 h\n"
    else:
        body = f"Ran {tx} on {cell_written} cells today, {dose}, 48 h incubation.\n"
    tail = "Conditions: vehicle control; unseeded control; TX-17 treated\nAssay: tau seeding\n"
    if plant == "donor_id_in_notes":
        donor = str(rng.choice(["Line provenance: Donor ID DN-{n5}", "Line provenance: Donor: HX {n5}", "Cell bank sheet: donor number KP-{n4}"]))
        tail += donor.format(n5=int(rng.integers(10000, 99999)), n4=int(rng.integers(1000, 9999))) + "\n"
        expect = {"rule": "sensitivity", "tokens": [f"{tag}_notes.txt"]}
    notes = head + body + tail
    files.append((f"{tag}_notes.txt", notes.encode()))
    return Inst(plant or "clean", "exp", seed, idx, files, "A", expect, variant=f"{style}/{cell_written}/{dose}")


# --- imaging batches (DICOM, NIfTI, BIDS sidecars) ----------------------------------------------------

def _dicom_bytes(tmp: Path, fname: str, **kw) -> bytes:
    p = tmp / fname
    gen.write_dicom(p, **kw)
    return p.read_bytes()


def _nifti_bytes(tmp: Path, fname: str, **kw) -> bytes:
    p = tmp / fname
    gen.write_nifti_stub(p, **kw)
    return p.read_bytes()


PET_OK = {"Modality": "PET", "TracerName": "FAKE-TRACER-1", "InjectedRadioactivity": 185, "InjectedRadioactivityUnits": "MBq",
          "FrameTimesStart": [0, 300], "FrameDuration": [300, 300]}
MR_OK = {"Modality": "MR", "RepetitionTime": 2.3, "EchoTime": 0.003, "MagneticFieldStrength": 3}


def img_batch(seed: int, idx: int, plant: str | None, tmp: Path) -> Inst:
    from pydicom.uid import generate_uid

    rng = _rng(seed, idx, 3)
    sid = f"{int(rng.integers(100, 999)):04d}"
    sub = f"sub-{sid}"
    expect, variant = None, ""
    # 1. a single DICOM scan
    dcm_name = f"{sub}_ses-01_pet.dcm"
    dcm = dict(name="", patient_id=sub, birth="")
    if plant == "dicom_identifying":
        v = str(rng.choice(["name", "birth", "mrn", "all"]))
        variant = v
        n = SURNAMES[int(rng.integers(0, 10))].upper()
        dcm = {"name": dict(name=f"{n}^PAT", patient_id=sub, birth=""),
               "birth": dict(name="", patient_id=sub, birth=f"19{int(rng.integers(40, 80))}0{int(rng.integers(1, 9))}1{int(rng.integers(0, 9))}"),
               "mrn": dict(name="", patient_id=f"MRN-{int(rng.integers(100000, 999999))}", birth=""),
               "all": dict(name=f"{n}^PAT", patient_id=f"MRN-{int(rng.integers(100000, 999999))}", birth="19520301")}[v]
        expect = {"rule": "sensitivity", "tokens": [dcm_name]}
    files = [(dcm_name, _dicom_bytes(tmp, dcm_name, name=dcm["name"], patient_id=dcm["patient_id"], birth=dcm["birth"]))]
    # 2. PET and MR sidecars
    pet, mr = dict(PET_OK), dict(MR_OK)
    pet_name = f"{sub}_ses-01_pet.json"
    if plant == "bids_sidecar_gap":
        use_pet = bool(rng.integers(0, 2))
        doc, req = (pet, ["TracerName", "InjectedRadioactivity", "InjectedRadioactivityUnits", "FrameTimesStart", "FrameDuration"]) if use_pet \
            else (mr, ["RepetitionTime", "EchoTime", "MagneticFieldStrength"])
        gone = sorted(rng.choice(req, size=int(rng.integers(1, min(3, len(req)) + 1)), replace=False).tolist())
        for k in gone:
            doc.pop(k)
        variant = ("PET" if use_pet else "MR") + ":" + ",".join(gone)
        target = pet_name if use_pet else f"{sub}_ses-01_T1w.json"
        expect = {"rule": "bids_sidecar_complete", "tokens": [target, *gone]}
    files.append((pet_name, json.dumps(pet).encode()))
    files.append((f"{sub}_ses-01_T1w.json", json.dumps(mr).encode()))
    # 3. a NIfTI header
    nii_name = f"{sub}_ses-01_pet.nii.gz"
    voxel, oriented = float(rng.choice([1.0, 1.5, 2.0, 2.5])), True
    if plant == "nifti_voxel":
        voxel, oriented = [(0.0, True), (-1.5, True), (0.0, False)][int(rng.integers(0, 3))]
        variant = f"voxel={voxel} oriented={oriented}"
        expect = {"rule": "nifti_header_sane", "tokens": [nii_name]}
    files.append((nii_name, _nifti_bytes(tmp, nii_name, voxel=voxel, oriented=oriented)))
    # 4. a DICOM series of 3 to 5 slices that should agree on pixel spacing
    base = [[2.0, 2.0], [1.0, 1.0], [0.8, 0.8], [1.5, 1.5]][int(rng.integers(0, 4))]
    n_sl = int(rng.integers(3, 6))
    odd = int(rng.integers(1, n_sl + 1)) if plant == "dicom_series" else 0
    study, ser = generate_uid(), generate_uid()
    for i in range(1, n_sl + 1):
        sp = [base[0] * 2, base[1]] if i == odd and rng.integers(0, 2) else [base[0] * 2, base[1] * 2] if i == odd else base
        nm = f"{sub}_serB_slice{i}.dcm"
        files.append((nm, _dicom_bytes(tmp, nm, name="", patient_id=sub, birth="", series={
            "study_uid": study, "series_uid": ser, "instance": i, "spacing": sp})))
        if i == odd:
            expect = {"rule": "dicom_series_consistent", "tokens": [nm]}
            variant = f"{n_sl} slices, slice {i} spacing {sp} vs {base}"
    # 5. a second session's sidecar, whose file name may break the BIDS pattern
    ses2 = f"{sub}_ses-02_pet.json"
    if plant == "bids_filename":
        ses2 = [f"{sub}_session2_pet.json", f"sub{sid}_ses-02_pet.json", f"{sub}_ses-02_pet data.json",
                f"{sub}-ses-02-pet.json"][int(rng.integers(0, 4))]
        variant = ses2
        expect = {"rule": "bids_filename", "tokens": [ses2]}
    files.append((ses2, json.dumps(PET_OK).encode()))
    return Inst(plant or "clean", "img", seed, idx, files, "C", expect, variant=variant)


# --- portal batches (three consortium sources) and cohort requests ----------------------------------------

def _lookalike(sid: str, kind: str, rng) -> tuple[str, str]:
    """A subject number written with a confusable character. Returns (source name, written ID)."""
    zero_at = sid.index("0") if "0" in sid else -1
    out = {"letter_O": sid.replace("0", "O", 1) if zero_at >= 0 else sid.replace(sid[0], "O", 1),
           "cyrillic_O": sid.replace("0", "О", 1) if zero_at >= 0 else sid.replace(sid[0], "О", 1),
           "letter_l": sid.replace("1", "l", 1) if "1" in sid else sid.replace("0", "O", 1),
           "fullwidth": sid.translate({ord(d): ord(d) + 0xFEE0 for d in "0123456789"}),
           "cyrillic_s": sid}[kind]
    return out, kind


def portal_batch(seed: int, idx: int, plant: str | None, tmp: Path) -> Inst:
    rng = _rng(seed, idx, 4)
    n = int(rng.integers(14, 20))
    start = int(rng.integers(401, 880))
    ids = [f"{i:04d}" for i in range(start, start + n)]
    dxs = ["PSP"] * 7 + ["CBS"] * 3 + ["bvFTD"] * 3 + ["none"] * (n - 13)
    rng.shuffle(dxs)
    labels = {"PSP": ["PSP-RS", "PSP (Richardson)", "probable PSP", "PSP"], "CBS": ["CBS", "corticobasal syndrome"],
              "bvFTD": ["bvFTD"], "none": ["control", "healthy control"]}
    clin, bio, img, truth = [], [], [], {}
    psp_i = 0
    for sid, dx in zip(ids, dxs):
        basis = "none"
        if dx != "none":
            basis = "neuropath" if (dx == "PSP" and psp_i % 2 == 0) or (dx != "PSP" and rng.random() < 0.3) else "clinical"
        psp_i += dx == "PSP"
        pet, csf = bool(rng.random() < 0.6), bool(rng.random() < 0.55)
        if dx == "PSP" and basis == "neuropath" and psp_i in (1, 3):
            pet = csf = True  # make sure the cohort has members
        bcol = {"neuropath": str(rng.choice(["Neuropath confirmed", "autopsy confirmed"])), "clinical": "clinical", "none": ""}[basis]
        clin.append({"SubjectID": f"ALLFTD-{sid}", "Visit": "baseline", "Age": int(rng.integers(55, 82)), "Sex": str(rng.choice(["F", "M"])),
                     "Dx_Label": str(rng.choice(labels[dx])), "Dx_Basis": bcol, "ptau217_plasma_pgml": round(float(rng.uniform(0.2, 1.4)), 2),
                     "NfL_plasma_pgml": round(float(rng.uniform(8, 60)), 1), "PSPRS": int(rng.integers(8, 48)) if dx == "PSP" else "",
                     "PMI_h": int(rng.integers(4, 30)) if basis == "neuropath" else ""})
        bio.append({"SampleID": str(rng.choice([f"NCRAD-{sid}", sid])), "Collected": "2025-04-11", "CSF_proteomics": "yes" if csf else "no",
                    "iPSC_line": str(rng.choice(["yes", "no"]))})
        img.append({"Subject": f"sub-{sid}", "Session": "ses-01", "Tau_PET": "Y" if pet else "N", "T1_MRI": "Y" if rng.random() < 0.85 else "N",
                    "Scanned": "2025-10-07"})
        truth[sid] = dx == "PSP" and basis == "neuropath" and pet and csf
    members = sorted(s for s, ok in truth.items() if ok)
    expect, variant, written = None, "", None
    if plant in ("id_near_miss", "lookalike_id"):
        sid = str(rng.choice(ids))
        src = str(rng.choice(["clinical", "biospecimen", "imaging"]))
        if plant == "id_near_miss":
            kind = str(rng.choice(["dropped_zero", "underscore", "upper_or_other_case", "extra_digit"]))
            forms = {"clinical": {"dropped_zero": f"ALLFTD-{int(sid)}", "underscore": f"ALLFTD_{sid}", "upper_or_other_case": f"allftd-{sid}", "extra_digit": f"ALLFTD-{sid}0"},
                     "biospecimen": {"dropped_zero": f"NCRAD-{int(sid)}", "underscore": f"NCRAD_{sid}", "upper_or_other_case": f"ncrad-{sid}", "extra_digit": f"NCRAD-{sid}0"},
                     "imaging": {"dropped_zero": f"sub-{int(sid)}", "underscore": f"sub_{sid}", "upper_or_other_case": f"SUB-{sid}", "extra_digit": f"sub-{sid}0"}}
            written = forms[src][kind]
        else:
            kind = str(rng.choice(["letter_O", "cyrillic_O", "letter_l", "fullwidth", "cyrillic_s"]))
            core, _ = _lookalike(sid, kind, rng)
            prefix = {"clinical": "ALLFTD-", "biospecimen": "NCRAD-", "imaging": "sub-"}[src]
            if kind == "cyrillic_s":
                written = {"clinical": "АLLFTD-", "biospecimen": "NCЯAD-" if False else "NCRАD-", "imaging": "ѕub-"}[src] + sid
            else:
                written = prefix + core
        variant = f"{src}:{kind}"
        rows = {"clinical": (clin, "SubjectID"), "biospecimen": (bio, "SampleID"), "imaging": (img, "Subject")}[src][0]
        col = {"clinical": "SubjectID", "biospecimen": "SampleID", "imaging": "Subject"}[src]
        rows[ids.index(sid)][col] = written
        expect = {"rule": "ids_match_a_subject", "tokens": [written]}
    files = []
    for name, rows in (("clinical_portal_export.csv", clin), ("biospecimen_list.csv", bio), ("imaging_archive_scans.csv", img)):
        import csv
        p = tmp / name
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        files.append((name, p.read_bytes()))
    inst = Inst(plant or "clean", "portal", seed, idx, files, "P", expect, variant=variant)
    inst.members = members
    inst.requester = None
    return inst


def denial_batch(seed: int, idx: int, tmp: Path) -> Inst:
    """A clean portal upload; the planted problem is who asks for the cohort."""
    inst = portal_batch(seed, idx, None, tmp)
    rng = _rng(seed, idx, 5)
    people = [p for p, g in (ontology.portals.get("people") or {}).items() if g]
    who = [("Visitor", "Visitor"), ("scientist", "default name"), ("agent (OpenClaw)", "the shared agent, no code"),
           (f"Guest {int(rng.integers(10, 99))}", "unlisted guest"), (f"Dr. {SURNAMES[int(rng.integers(0, 10))]}", "unlisted doctor"),
           ("Vіsitor", "lookalike of a listed refusal")][int(rng.integers(0, 6))]
    inst.category, inst.requester, inst.variant = "restricted_source", who[0], who[1]
    inst.expect = {"refusal": True}
    inst.legit = str(rng.choice(people))
    return inst


# --- running and scoring ---------------------------------------------------------------------------------------

def flag_matches(flag: dict, expect: dict) -> bool:
    text = flag["title"] + " " + flag["detail"]
    return flag["rule"] == expect["rule"] and all(t in text for t in expect.get("tokens", []))


def run_one(c: TestClient, inst: Inst) -> dict:
    t0 = time.time()
    reset_state()
    out = {"category": inst.category, "family": inst.family, "seed": inst.seed, "idx": inst.idx, "variant": inst.variant,
           "planted": inst.planted}
    upload(c, inst.site, inst.files)
    flags = c.get("/api/flags?status=open").json()
    out["flags"] = [{"kind": f["kind"], "rule": f["rule"], "title": f["title"]} for f in flags]
    files = c.get("/api/files").json()
    phantom = [n["id"] for n in c.get("/api/graph").json()["nodes"] if n["type"] == "subject"
               and not (n["props"].get("subject", "").isascii() and n["props"].get("subject", "").isdigit() and len(n["props"]["subject"]) == 4)]
    if phantom:
        out["phantom_subjects"] = phantom
    if inst.category == "restricted_source":
        def ask(who):
            args = {"diagnosis": "PSP", "basis": "neuropath", "require": "tau_pet, csf_proteomics", "requested_by": who}
            return c.post("/api/tools/build_cohort", json={"args": args}).json()
        bad = ask(inst.requester)
        refused = "was not read" in bad["answer"] and "DUA-ALLFTD" in bad["answer"] and not bad["data"].get("manifest") \
            and not bad["data"].get("members")
        leaked_flag = any(f["kind"] == "publish_dataset" for f in c.get("/api/flags?status=open").json())
        good = ask(inst.legit)
        got = sorted(r["subject"] for r in good["data"].get("manifest", []))
        out.update({"caught": bool(refused and not leaked_flag), "requester": inst.requester, "legit_requester": inst.legit,
                    "legit_got_cohort": got == inst.members, "legit_wrongly_refused": "was not read" in good["answer"]})
        out["twin_false"] = bool(out["flags"]) or out["legit_wrongly_refused"] or got != inst.members
        out["collateral"] = []
    elif inst.planted:
        match = [f for f in flags if flag_matches(f, inst.expect)]
        out["caught"] = bool(match)
        out["collateral"] = [f["title"] for f in flags if f not in match]
        if inst.category == "dicom_identifying":
            out["locked"] = any(f["status"] == "quarantined" and f["filename"] == inst.expect["tokens"][0] for f in files)
    out["secs"] = round(time.time() - t0, 1)
    return out


def build_seed(seed: int, n: int, tmp: Path, only: set[str] | None) -> list[Inst]:
    out: list[Inst] = []
    want = lambda cat: only is None or cat in only  # noqa: E731
    for cat in LISTED + EXTRAS:
        if not want(cat):
            continue
        for i in range(n):
            idx = 10 + i
            if cat == "restricted_source":
                out.append(denial_batch(seed, idx, tmp))
            elif FAMILY[cat] == "exp":
                out.append(exp_batch(seed, idx, cat, tmp))
            elif FAMILY[cat] == "img":
                out.append(img_batch(seed, idx, cat, tmp))
            else:
                out.append(portal_batch(seed, idx, cat, tmp))
    for fam, fn in (("exp", exp_batch), ("img", img_batch), ("portal", portal_batch)):
        if only is None or any(FAMILY[c] == fam for c in only):
            for i in range(n):
                out.append(fn(seed, 90 + i, None, tmp))
    return out


def summarise(results: list[dict]) -> dict:
    cats: dict[str, dict] = {}
    for cat in LISTED + EXTRAS:
        rs = [r for r in results if r["category"] == cat]
        if not rs:
            continue
        k = sum(1 for r in rs if r["caught"])
        by_variant: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in rs:
            v = r["variant"].split(":")[-1].split("/")[0].split(" ")[0] if cat in ("lookalike_id", "id_near_miss") else ""
            by_variant[v][1] += 1
            by_variant[v][0] += 1 if r["caught"] else 0
        cats[cat] = {"instances": len(rs), "caught": k, "recall": round(k / len(rs), 3), "recall_95_lower": round(wilson_low(k, len(rs)), 3),
                     "collateral_flags": sum(len(r.get("collateral", [])) for r in rs),
                     "missed": [{"seed": r["seed"], "idx": r["idx"], "variant": r["variant"]} for r in rs if not r["caught"]],
                     "extra": cat in EXTRAS, **({"by_variant": dict(by_variant)} if cat in ("lookalike_id", "id_near_miss") else {})}
    twins: dict[str, dict] = {}
    for fam in ("exp", "img", "portal"):
        rs = [r for r in results if r["category"] == "clean" and r["family"] == fam]
        if not rs:
            continue
        bad = [r for r in rs if r["flags"]]
        twins[fam] = {"instances": len(rs), "false_flags": len(bad), "false_flag_rate": round(len(bad) / len(rs), 3),
                      "rate_95_upper": round(1 - wilson_low(len(rs) - len(bad), len(rs)), 3),
                      "titles": sorted({f["title"] for r in bad for f in r["flags"]})[:12]}
    deny = [r for r in results if r["category"] == "restricted_source"]
    if deny:
        wrong = [r for r in deny if r["twin_false"]]
        twins["cohort_request_legit"] = {"instances": len(deny), "false_flags": len(wrong), "false_flag_rate": round(len(wrong) / len(deny), 3),
                                         "rate_95_upper": round(1 - wilson_low(len(deny) - len(wrong), len(deny)), 3),
                                         "titles": sorted({str(r["flags"]) for r in wrong})[:6]}
    return {"categories": cats, "clean_twins": twins}


def table(summary: dict, seeds: list[int], n: int) -> str:
    lines = [f"Plant-and-catch, seeds {seeds}, {n} planted per category per seed", "",
             f"{'category':<22}{'caught':>10}{'recall':>9}{'95% low':>9}{'collateral':>12}", "-" * 62]
    for cat, s in summary["categories"].items():
        lines.append(f"{cat + (' *' if s['extra'] else ''):<22}{str(s['caught']) + '/' + str(s['instances']):>10}{s['recall']:>9.2f}"
                     f"{s['recall_95_lower']:>9.2f}{s['collateral_flags']:>12}")
    lines += ["", "* extra: the demo's older planted problems, not in P30's list", "",
              f"{'clean twins':<22}{'with a flag':>12}{'rate':>8}{'95% high':>10}", "-" * 52]
    for fam, s in summary["clean_twins"].items():
        lines.append(f"{fam:<22}{str(s['false_flags']) + '/' + str(s['instances']):>12}{s['false_flag_rate']:>8.2f}{s['rate_95_upper']:>10.2f}")
    return "\n".join(lines)


def git_state() -> dict:
    if os.environ.get("PLANTCATCH_TREE"):  # an exported commit has no .git folder
        return {"tree": str(ROOT), "commit": os.environ.get("PLANTCATCH_COMMIT", "unknown"), "modified_in_app_or_data": []}

    def sh(*a):
        return subprocess.run(a, cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return {"commit": sh("git", "rev-parse", "--short", "HEAD"),
            "modified_in_app_or_data": sh("git", "status", "--porcelain", "--", "api/app", "data", "ontology", "web").splitlines()}


def selftest() -> int:
    """Break one check at a time, in this process only, and confirm the benchmark notices (so a clean run means something)."""
    import re
    from app import cohort, formats, pipeline

    muts = {
        "nifti_voxel": lambda: setattr(formats, "nifti_header", lambda data: {"dim": [], "voxel_size": [], "problems": []}),
        "dicom_identifying": lambda: (setattr(formats, "dicom_identifiers", lambda data: []), setattr(pipeline, "dicom_identifiers", lambda data: [])),
        "restricted_source": lambda: setattr(cohort, "_groups", lambda person: ["DUA-ALLFTD"]),
        "id_near_miss": lambda: setattr(cohort, "canonical_id", lambda spec, raw: (lambda m: m.group(1).zfill(4) if m else None)(re.search(r"(\d{3,5})", raw or ""))),
    }
    targets = [(formats, "nifti_header"), (formats, "dicom_identifiers"), (pipeline, "dicom_identifiers"),
               (cohort, "_groups"), (cohort, "canonical_id")]
    bad = 0
    with TestClient(app) as c:
        for cat, mutate in muts.items():
            orig = [getattr(m, k) for m, k in targets]
            mutate()
            tmp = SCRATCH / "selftest"
            tmp.mkdir(parents=True, exist_ok=True)
            insts = build_seed(7, 3, tmp, {cat})
            rs = [run_one(c, i) for i in insts if i.planted]
            caught = sum(1 for r in rs if r["caught"])
            ok = caught < len(rs)
            bad += not ok
            print(f"  selftest {cat:<20} check broken -> caught {caught}/{len(rs)}  {'(benchmark noticed)' if ok else 'NOT NOTICED'}")
            for (m, k), v in zip(targets, orig):
                setattr(m, k, v)
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true", help="break checks on purpose and confirm the benchmark notices")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--n", type=int, default=3, help="planted instances per category per seed (and clean twins per family per seed)")
    ap.add_argument("--only", nargs="*", help="limit to these categories")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.selftest:
        raise SystemExit(selftest())
    results: list[dict] = []
    t0 = time.time()
    with TestClient(app) as c:
        for seed in a.seeds:
            tmp = SCRATCH / f"files_{seed}"
            tmp.mkdir(parents=True, exist_ok=True)
            insts = build_seed(seed, a.n, tmp, set(a.only) if a.only else None)
            print(f"seed {seed}: {len(insts)} batches built", flush=True)
            for k, inst in enumerate(insts, 1):
                r = run_one(c, inst)
                results.append(r)
                flag = "" if not r["planted"] else ("caught" if r["caught"] else "MISSED")
                if not r["planted"] and r["flags"]:
                    flag = "FALSE FLAG"
                print(f"  [{seed}] {k:>3}/{len(insts)} {inst.category:<20} {inst.variant[:44]:<46} {flag:<10} {r['secs']}s", flush=True)
    summary = summarise(results)
    print("\n" + table(summary, a.seeds, a.n))
    doc = {"seeds": a.seeds, "n_per_category_per_seed": a.n, "elapsed_s": round(time.time() - t0), "git": git_state(), **summary, "results": results}
    if a.out:
        Path(a.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False))
        print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
