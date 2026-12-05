"""Generate the Lab Linker demo data set.

Everything here is fictional. Two sites ran the same experiment (compound TX-17 on
HEK293 cells). Site A is the baseline already in the system; Site B is uploaded live
during the demo and carries deliberate problems for the agents to catch:

  * the cell line is written "HEK-293" (an alias)
  * the dose is written in nM instead of µM
  * the notes mention a vehicle control, but no control images were uploaded
  * the notes contain a fake donor ID (a sensitive-data pattern)
  * one count in the CSV disagrees with what the image actually shows

Cell images are drawn by code with a known number of cells, so cell counting can be
scored against the truth. Some cells are dim on purpose, so a stricter threshold
gives a different answer (used in demo step 5).

Usage: python data/generate.py [output_dir]
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SIZE = 512
MIN_DIST = 24
RNG = np.random.default_rng(20261203)


def draw_cells(total: int, dim_share: float, path: Path) -> dict:
    """Draw a fluorescence-style image with `total` cells, some of them dim."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    canvas = RNG.normal(0.06, 0.018, (SIZE, SIZE))
    centers: list[tuple[int, int]] = []
    tries = 0
    while len(centers) < total and tries < 50_000:
        tries += 1
        cx, cy = RNG.integers(16, SIZE - 16, size=2)
        if all((cx - x) ** 2 + (cy - y) ** 2 >= MIN_DIST**2 for x, y in centers):
            centers.append((int(cx), int(cy)))
    n_dim = int(round(total * dim_share))
    dim_idx = set(RNG.choice(len(centers), size=n_dim, replace=False).tolist())
    for i, (cx, cy) in enumerate(centers):
        peak = RNG.uniform(0.30, 0.40) if i in dim_idx else RNG.uniform(0.78, 1.0)
        r = RNG.uniform(5.0, 7.5)
        canvas += peak * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r**2))
    canvas = np.clip(canvas, 0, 1)
    rgb = np.stack([canvas * 0.25, canvas, canvas * 0.45], axis=-1)
    Image.fromarray((rgb * 255).astype(np.uint8)).save(path)
    return {"total_cells": len(centers), "bright_cells": len(centers) - n_dim, "dim_cells": n_dim}


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["well", "condition", "replicate", "cells_per_field"])
        w.writeheader()
        w.writerows(rows)


def write_plot(path: Path, rows: list[dict], title: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 5), dpi=100)
    labels = [r["well"] for r in rows]
    values = [r["cells_per_field"] for r in rows]
    def shade(c: str) -> str:
        if c.startswith("vehicle") or c in ("ctrl", "control"):
            return "#94a3b8"
        return "#cbd5e1" if c.startswith("unseeded") else "#6366f1"
    colors = [shade(r["condition"]) for r in rows]
    ax.bar(labels, values, color=colors)
    ax.set_title(title)
    ax.set_ylabel("Cells per field")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


SITE_A_NOTES = """Lab notebook export - Site A
Experiment: EXP-A-1120
Date: 2026-11-20
Scientist: P. Raman
Cell line: HEK293
Treatment: TX-17
Dose: 0.5 uM
Incubation: 48 h
Conditions: vehicle control; TX-17 treated
Replicates: 2 per condition

Observations:
Treated wells show visibly lower confluence than vehicle control after 48 h.
No contamination observed. Imaging on the widefield scope, 10x, GFP channel.

Images: A_ctrl_1.png, A_ctrl_2.png, A_tx_1.png, A_tx_2.png
Data: A_counts.csv (plot: A_counts.png)
"""

SITE_B_NOTES = """Site B run notes, 3 Dec 2026

Ran TX-17 on HEK-293 cells today, 500 nM, 48hr incubation, same protocol as Site A's November run.
Vehicle ctrl plated alongside - control images to follow.
Treated replicates imaged x3 (B_tx_1.png, B_tx_2.png, B_tx_3.png).
Line provenance: Donor ID DN-48213 per the cell bank sheet.

Viability looked a little lower than last time. Counts exported to B_counts.csv (plot B_counts.png).
Scientist: J. Okafor
"""


def main(out_dir: str = "demo_data") -> None:
    out = Path(out_dir)
    a, b = out / "site_a", out / "site_b"
    a.mkdir(parents=True, exist_ok=True)
    b.mkdir(parents=True, exist_ok=True)
    truth: dict[str, dict] = {}

    # Site A baseline: 2 control + 2 treated images
    site_a_plan = [("A_ctrl_1", 118, "vehicle control", 1), ("A_ctrl_2", 112, "vehicle control", 2),
                   ("A_tx_1", 72, "TX-17 treated", 1), ("A_tx_2", 68, "TX-17 treated", 2)]
    rows_a = []
    for name, n, cond, rep in site_a_plan:
        truth[f"{name}.png"] = draw_cells(n, 0.15, a / f"{name}.png")
        rows_a.append({"well": name, "condition": cond, "replicate": rep,
                       "cells_per_field": truth[f"{name}.png"]["total_cells"]})
    write_csv(a / "A_counts.csv", rows_a)
    write_plot(a / "A_counts.png", rows_a, "Site A - cells per field, 48 h")
    (a / "A_notes.txt").write_text(SITE_A_NOTES)

    # Site B upload: 3 treated images, no control images
    site_b_plan = [("B_tx_1", 66, "tx", 1), ("B_tx_2", 71, "tx", 2), ("B_tx_3", 63, "tx", 3)]
    rows_b = []
    for name, n, cond, rep in site_b_plan:
        truth[f"{name}.png"] = draw_cells(n, 0.18, b / f"{name}.png")
        rows_b.append({"well": name, "condition": cond, "replicate": rep,
                       "cells_per_field": truth[f"{name}.png"]["total_cells"]})
    rows_b[2]["cells_per_field"] = 96  # seeded: CSV disagrees with the image
    write_csv(b / "B_counts.csv", rows_b)
    write_plot(b / "B_counts.png", rows_b, "Site B - cells per field, 48hr")
    (b / "B_notes.txt").write_text(SITE_B_NOTES)

    (out / "_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"Wrote demo data to {out.resolve()}")
    for k, v in truth.items():
        print(f"  {k}: {v}")


TAU_A_NOTES = """Lab notebook export - Site A
Experiment: EXP-A-1120
Date: 2026-11-20
Scientist: P. Raman
Cell line: P301L-iNeuron
Treatment: TX-17
Dose: 0.5 uM
Incubation: 48 h
Conditions: vehicle control; unseeded control; TX-17 treated
Assay: tau seeding (FRET biosensor), seeded cells counted per field
Replicates: 2 per condition

Protocol:
Seeding agent: recombinant 4R tau fibrils, 100 nM
Heparin: 10 uM
Shaking: 24 h
Differentiation day: 28

Observations:
Seeded cells are clearly fewer in the treated wells. Unseeded wells show only a faint background.
Imaging on the widefield scope, 10x, GFP channel.

Plate map: A_platemap.xlsx
Images: A_B02.png, A_B03.png, A_C02.png, A_C03.png, A_D02.png, A_D03.png
Data: A_counts.csv (plot: A_counts.png)
"""

TAU_B_NOTES = """Site B run notes, 3 Dec 2026

Ran TX-17 on P301L neurons today, 500 nM, 48hr incubation, same protocol as Site A's November run.
Seeded with recombinant 4R tau fibrils, heparin 10 \u00b5M, shaken for 24 hrs, using day 28 neurons.
Vehicle ctrl and unseeded control wells on the same plate; treated wells in triplicate (plate map: B_platemap.xlsx).
Line provenance: Donor ID DN-48213 per the cell bank sheet.

Seeding looked weaker than last time. Counts exported to B_counts.csv (plot B_counts.png).
Scientist: J. Okafor
"""


def write_plate_map(path: Path, title: str, layout: dict[str, dict[int, str]], columns: int = 6) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plate 1"
    ws["A1"] = title
    for c in range(1, columns + 1):
        ws.cell(row=3, column=c + 1, value=c)
    for r, (letter, cells) in enumerate(sorted(layout.items()), start=4):
        ws.cell(row=r, column=1, value=letter)
        for col, text in cells.items():
            ws.cell(row=r, column=col + 1, value=text)
    wb.save(path)


def write_dicom(path: Path, name: str, patient_id: str, birth: str, modality: str = "PT", series: dict | None = None) -> None:
    """A tiny synthetic DICOM file (8x8 pixels). The 'patient' is made up; the point is the header.

    `series` (study_uid, series_uid, instance, spacing) makes the file one slice of a shared series."""
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.128"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    ds.PatientName, ds.PatientID, ds.PatientBirthDate, ds.Modality = name, patient_id, birth, modality
    ds.Rows = ds.Columns = 8
    if series:
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.InstanceNumber = series["study_uid"], series["series_uid"], series["instance"]
        ds.PixelSpacing = series["spacing"]
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, 2.0 * series["instance"]]
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated = ds.BitsStored = 16
    ds.HighBit, ds.PixelRepresentation = 15, 0
    ds.PixelData = bytes(8 * 8 * 2)
    ds.save_as(path, enforce_file_format=True)


def write_nifti_stub(path: Path, voxel: float = 2.0, oriented: bool = True) -> None:
    """Not a real image: just a NIfTI-1 header (348 bytes, 'n+1' magic) plus zeros, gzipped.

    `voxel` 0 and `oriented` False plant the two header problems the check looks for."""
    import gzip
    import struct

    header = bytearray(348)
    struct.pack_into("<i", header, 0, 348)
    struct.pack_into("<8h", header, 40, 3, 4, 4, 4, 1, 1, 1, 1)
    struct.pack_into("<8f", header, 76, 1.0, voxel, voxel, voxel, 0, 0, 0, 0)
    struct.pack_into("<2h", header, 252, 1 if oriented else 0, 1 if oriented else 0)
    header[344:348] = b"n+1\0"
    with gzip.open(path, "wb") as f:
        f.write(bytes(header) + bytes(4) + bytes(64))


def write_imaging(out: Path) -> None:
    """Site C: an imaging archive's export. Synthetic and tiny; every identifier is made up.

    One DICOM with identifying header fields (locked), one without; a PET sidecar missing scan settings and
    a complete one; recognised-but-not-analysed files (a cryo-EM map stub, a single-cell file stub)."""
    c = out / "site_c"
    c.mkdir(parents=True, exist_ok=True)
    write_dicom(c / "sub-0412_ses-01_pet.dcm", "", "sub-0412", "")                       # clean: pseudonymous ID only
    write_dicom(c / "sub-0413_ses-01_pet.dcm", "TEST^PATIENT", "MRN-558213", "19520301")  # identifying header
    write_nifti_stub(c / "sub-0412_ses-01_pet.nii.gz")
    pet_ok = {"Modality": "PET", "TracerName": "FAKE-TRACER-1", "InjectedRadioactivity": 185,
              "InjectedRadioactivityUnits": "MBq", "FrameTimesStart": [0, 300], "FrameDuration": [300, 300]}
    (c / "sub-0412_ses-01_pet.json").write_text(json.dumps(pet_ok, indent=2))
    pet_gap = {k: v for k, v in pet_ok.items() if k not in ("InjectedRadioactivity", "FrameDuration")}
    (c / "sub-0413_ses-01_pet.json").write_text(json.dumps(pet_gap, indent=2))
    mr_ok = {"Modality": "MR", "RepetitionTime": 2.3, "EchoTime": 0.003, "MagneticFieldStrength": 3}
    (c / "sub-0412_ses-01_T1w.json").write_text(json.dumps(mr_ok, indent=2))
    (c / "fibril_core.mrc").write_bytes(bytes(208) + b"MAP " + bytes(44) + bytes(256))
    (c / "snrna_subset.h5ad").write_bytes(b"\x89HDF\r\n\x1a\n" + bytes(120))

    # Imaging QC (round 2). A clean 3-slice series, a 3-slice series where one slice has a different pixel spacing,
    # a NIfTI whose header has zero voxel size and no orientation, and a sidecar whose name breaks the BIDS pattern.
    from pydicom.uid import generate_uid
    study = generate_uid()
    for tag, series_uid, odd in (("A", generate_uid(), None), ("B", generate_uid(), 2)):
        for i in (1, 2, 3):
            spacing = [4.0, 4.0] if i == odd else [2.0, 2.0]
            write_dicom(c / f"sub-0414_ser{tag}_slice{i}.dcm", "", "sub-0414", "",
                        series={"study_uid": study, "series_uid": series_uid, "instance": i, "spacing": spacing})
    write_nifti_stub(c / "sub-0414_ses-01_pet.nii.gz", voxel=0.0, oriented=False)
    (c / "sub-0414_session1_pet.json").write_text(json.dumps(pet_ok, indent=2))
    (out / "_truth_imaging.json").write_text(json.dumps({
        "files": 16,  # 8 original + 6 slices + 1 NIfTI + 1 sidecar
        "flags": {"bids_sidecar_complete": ["sub-0413_ses-01_pet.json"], "sensitive": ["sub-0413_ses-01_pet.dcm"],
                  "nifti_header_sane": ["sub-0414_ses-01_pet.nii.gz"], "bids_filename": ["sub-0414_session1_pet.json"],
                  "dicom_series_consistent": ["sub-0414_serB_slice2.dcm"]}}, indent=2))


def write_portals(out: Path) -> None:
    """Three fictional exports from three kinds of system, with different ID styles and wording.

    Every subject is made up. `_truth_cohort.json` records who really matches 'neuropathology-confirmed
    PSP with a tau-PET scan and CSF proteomics', so the cohort builder can be scored exactly.
    One imaging row is written 'sub-412' instead of 'sub-0412': it must be proposed, not guessed.
    """
    rng = np.random.default_rng(20261204)
    p = out / "portals"
    p.mkdir(parents=True, exist_ok=True)
    n = 24
    ids = [f"{i:04d}" for i in range(401, 401 + n)]
    plan = ["PSP"] * 12 + ["CBS"] * 4 + ["bvFTD"] * 4 + ["none"] * 4
    rng.shuffle(plan)
    plan[ids.index("0412")] = "PSP"
    label_styles = {"PSP": ["PSP-RS", "PSP (Richardson)", "probable PSP", "PSP"], "CBS": ["CBS", "corticobasal syndrome"],
                    "bvFTD": ["bvFTD"], "none": ["control", "healthy control"]}
    basis_for = {}
    psp = [i for i, d in zip(ids, plan) if d == "PSP"]
    for k, sid in enumerate(psp):  # 6 confirmed at autopsy, 4 clinical only, 2 that never say
        basis_for[sid] = ["neuropath", "clinical", "neuropath", "none", "neuropath", "clinical", "neuropath", "none", "neuropath",
                          "clinical", "neuropath", "clinical"][k % 12]
    basis_for["0412"] = "neuropath"
    rows_clin, rows_bio, rows_img, truth_subjects = [], [], [], {}
    for sid, dx in zip(ids, plan):
        basis = basis_for.get(sid, "clinical" if dx != "none" else "none")
        label = str(rng.choice(label_styles[dx]))
        basis_col = {"neuropath": str(rng.choice(["Neuropath confirmed", "autopsy confirmed"])), "clinical": "clinical",
                     "none": ""}[basis]
        pet = bool(rng.random() < 0.6)
        mri = bool(rng.random() < 0.85)
        csf = bool(rng.random() < 0.55)
        ipsc = bool(rng.random() < 0.25)
        if dx == "PSP" and basis == "neuropath":  # make sure there is a real cohort, plus near-misses with one gap each
            rank = [i for i in psp if basis_for[i] == "neuropath"].index(sid)
            pet, csf = [(True, True), (True, True), (True, True), (True, False), (False, True), (True, True)][rank % 6]
        if sid == "0412":
            pet = csf = True
        rows_clin.append({"SubjectID": f"ALLFTD-{sid}", "Visit": "baseline", "Age": int(rng.integers(55, 82)),
                          "Sex": str(rng.choice(["F", "M"])), "Dx_Label": label, "Dx_Basis": basis_col,
                          "ptau217_plasma_pgml": round(float(rng.uniform(0.2, 1.4)), 2),
                          "NfL_plasma_pgml": round(float(rng.uniform(8, 60)), 1),
                          "PSPRS": int(rng.integers(8, 48)) if dx == "PSP" else "",
                          "PMI_h": int(rng.integers(4, 30)) if basis == "neuropath" else ""})
        rows_bio.append({"SampleID": str(rng.choice([f"NCRAD-{sid}", sid])), "Collected": "2025-0%d-1%d" % (rng.integers(1, 9), rng.integers(0, 9)),
                         "CSF_proteomics": "yes" if csf else "no", "iPSC_line": "yes" if ipsc else "no"})
        img_id = "sub-412" if sid == "0412" else f"sub-{sid}"  # the planted near-miss
        rows_img.append({"Subject": img_id, "Session": "ses-01", "Tau_PET": "Y" if pet else "N", "T1_MRI": "Y" if mri else "N",
                         "Scanned": "2025-1%d-0%d" % (rng.integers(0, 3), rng.integers(1, 9))})
        truth_subjects[sid] = {"diagnosis": dx, "basis": basis, "tau_pet": pet, "mri": mri, "csf_proteomics": csf, "ipsc_line": ipsc}
    for name, rows in (("clinical_portal_export.csv", rows_clin), ("biospecimen_list.csv", rows_bio), ("imaging_archive_scans.csv", rows_img)):
        with (p / name).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    def want(t):
        return t["diagnosis"] == "PSP" and t["basis"] == "neuropath" and t["tau_pet"] and t["csf_proteomics"]
    final = sorted(s for s, t in truth_subjects.items() if want(t))
    (p / "_truth_cohort.json").write_text(json.dumps({
        "criteria": {"diagnosis": "PSP", "basis": "neuropath", "require": ["tau_pet", "csf_proteomics"]},
        "subjects": truth_subjects,
        "cohort_after_approval": final,
        "cohort_before_approval": [s for s in final if s != "0412"],
    }, indent=2))


HIT_GENES = ["MAPT", "MOBP", "STX6", "EIF2AK3", "LRRK2", "BIN1", "APOE", "TREM2", "GRN", "GBA1", "CLU", "PICALM",
             "SNCA", "VCP", "TARDBP", "SQSTM1", "OPTN", "TBK1", "ACTB", "GAPDH"]


def write_hits(out: Path) -> None:
    """A hit list in the shape a screen produces. The gene symbols are real public names; the scores are made up
    (and the file says so), so nothing here is a result about any gene."""
    rng = np.random.default_rng(20261205)
    h = out / "hits"
    h.mkdir(parents=True, exist_ok=True)
    rows = []
    for g in HIT_GENES:
        rows.append({"Gene": g, "log2FC": round(float(rng.uniform(-2.4, -0.6)), 2),
                     "FDR": f"{float(10 ** rng.uniform(-6, -2)):.1e}", "Screen": "synthetic CRISPRi tau-seeding screen (made-up scores)"})
    with (h / "synthetic_screen_hits.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main_tau(out_dir: str = "demo_data_tau") -> None:
    """The tau seeding assay profile: same two-site idea, different science, plus a plate map and a failed control."""
    out = Path(out_dir)
    a, b = out / "site_a", out / "site_b"
    a.mkdir(parents=True, exist_ok=True)
    b.mkdir(parents=True, exist_ok=True)
    truth: dict[str, dict] = {}

    # Site A baseline: seeded control, unseeded control, treated; 2 wells each. Controls separate cleanly.
    plan_a = [("A_B02", 118, "vehicle control", 1), ("A_B03", 112, "vehicle control", 2),
              ("A_C02", 14, "unseeded control", 1), ("A_C03", 11, "unseeded control", 2),
              ("A_D02", 72, "TX-17 treated", 1), ("A_D03", 68, "TX-17 treated", 2)]
    rows_a = []
    for name, n, cond, rep in plan_a:
        truth[f"{name}.png"] = draw_cells(n, 0.15, a / f"{name}.png")
        rows_a.append({"well": name, "condition": cond, "replicate": rep,
                       "cells_per_field": truth[f"{name}.png"]["total_cells"]})
    write_csv(a / "A_counts.csv", rows_a)
    write_plot(a / "A_counts.png", rows_a, "Site A - seeded cells per field, 48 h")
    (a / "A_notes.txt").write_text(TAU_A_NOTES)
    write_plate_map(a / "A_platemap.xlsx", "Plate map - Site A - 20 Nov 2026",
                    {"B": {2: "Vehicle control", 3: "Vehicle control"},
                     "C": {2: "Unseeded control", 3: "Unseeded control"},
                     "D": {2: "TX-17 treated 0.5 uM", 3: "TX-17 treated 0.5 uM"}})

    # Site B upload, with planted problems: alias, nM, two mapped wells never imaged, table 96 vs image 63,
    # a donor ID in the notes, and unseeded controls with so much background that the plate fails Z-prime.
    plan_b = [("B_B02", 98, "ctrl", 1), ("B_B03", 108, "ctrl", 2), ("B_B04", 89, "ctrl", 3),
              ("B_C02", 52, "unseeded", 1), ("B_C03", 61, "unseeded", 2), ("B_C04", 44, "unseeded", 3),
              ("B_D02", 66, "tx", 1), ("B_D03", 71, "tx", 2), ("B_D04", 63, "tx", 3)]
    rows_b = []
    for name, n, cond, rep in plan_b:
        truth[f"{name}.png"] = draw_cells(n, 0.18, b / f"{name}.png")
        rows_b.append({"well": name, "condition": cond, "replicate": rep,
                       "cells_per_field": truth[f"{name}.png"]["total_cells"]})
    rows_b[-1]["cells_per_field"] = 96  # seeded: the table disagrees with the image of D04
    write_csv(b / "B_counts.csv", rows_b)
    write_plot(b / "B_counts.png", rows_b, "Site B - seeded cells per field, 48hr")
    (b / "B_notes.txt").write_text(TAU_B_NOTES)
    write_plate_map(b / "B_platemap.xlsx", "plate 1 (B) - dec 3",
                    {"B": {2: "Veh ctrl", 3: "Veh ctrl", 4: "Veh ctrl"},
                     "C": {2: "unseeded", 3: "unseeded", 4: "unseeded"},
                     "D": {2: "tx 500nM", 3: "tx 500nM", 4: "tx 500nM", 5: "tx 500nM", 6: "tx 500nM"},
                     "E": {2: "blank (media only)"}})

    write_imaging(out)
    write_portals(out)
    write_hits(out)
    (out / "_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"Wrote tau demo data to {out.resolve()}")


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--profile" in sys.argv and sys.argv[sys.argv.index("--profile") + 1] == "tau":
        args = [x for x in args if x != "tau"]
        main_tau(args[0] if args else "demo_data_tau")
    else:
        main(args[0] if args else "demo_data")
