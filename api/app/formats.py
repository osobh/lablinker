"""Recognise the research file formats the lab's other systems produce.

Most of these are not analysed here (cryo-EM maps, sequencing, spatial data, whole-slide images need
their own pipelines). They are *recognised*: stored read-only, catalogued, linked to the right
experiment or collection, and labelled "recognised, not analysed" so nobody assumes more was done.

Two formats get a real check, because the problem they carry is cheap to catch at the door:
  * DICOM    identifying fields in the header (patient name, birth date...) lock the file
  * BIDS     a sidecar that lacks the scan settings later analysis depends on is flagged

Rules can be overridden in the ontology under `imaging_checks`; the defaults below apply when the
ontology says nothing, so the privacy check is never silently absent.
"""

from __future__ import annotations

import io
import json
import re
import struct
from dataclasses import dataclass

from .ontology import ontology

# DICOM header fields that identify a person. A non-empty value locks the file.
DICOM_IDENTIFYING = ["PatientName", "PatientBirthDate", "PatientAddress", "OtherPatientIDs",
                     "ReferringPhysicianName", "PatientTelephoneNumbers", "PatientMotherBirthName"]
# PatientID is where a pseudonymous research ID usually lives, so it is allowed only when it looks like one.
DEFAULT_ALLOWED_ID = r"^(?!MRN)(?:sub-\d{3,6}|[A-Z]{3,10}-\d{3,6})$"  # an MRN is a record number, not a research ID

# Scan settings later analysis depends on, per modality, as named in BIDS sidecar files.
BIDS_REQUIRED = {
    "PET": ["TracerName", "InjectedRadioactivity", "InjectedRadioactivityUnits", "FrameTimesStart", "FrameDuration"],
    "MR": ["RepetitionTime", "EchoTime", "MagneticFieldStrength"],
}
_BIDS_KEYS = {"Modality", "RepetitionTime", "EchoTime", "TracerName", "InjectedRadioactivity", "SliceTiming",
              "MagneticFieldStrength", "FrameDuration", "TaskName"}


@dataclass(frozen=True)
class Format:
    family: str
    label: str


def _cfg() -> dict:
    return ontology.raw.get("imaging_checks", {}) or {}


def recognise(filename: str, data: bytes) -> Format | None:
    """The format of a file, or None. Looks at the name and the first bytes; never trusts the name alone
    where the format has a signature."""
    name = filename.lower()
    if name.endswith(".dcm") or data[128:132] == b"DICM":
        return Format("dicom", "DICOM scan")
    if name.endswith(".nii.gz") and data[:2] == b"\x1f\x8b":
        return Format("nifti", "NIfTI brain image")
    if name.endswith(".nii") and len(data) >= 348 and 348 in (struct.unpack("<i", data[:4])[0], struct.unpack(">i", data[:4])[0]):
        return Format("nifti", "NIfTI brain image")
    if name.endswith(".json"):
        try:
            doc = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            return None
        if isinstance(doc, dict) and _BIDS_KEYS & set(doc):
            return Format("bids_sidecar", "BIDS sidecar (scan settings)")
        return None
    if name.endswith((".ome.tif", ".ome.tiff")):
        return Format("ome_tiff", "OME-TIFF microscopy image")
    if name.endswith(".nd2") and data[:4] == b"\xda\xce\xbe\x0a":
        return Format("nd2", "Nikon ND2 microscopy image")
    if name.endswith(".czi") and data[:10] == b"ZISRAWFILE":
        return Format("czi", "Zeiss CZI microscopy image")
    if name.endswith((".mrc", ".map")) and data[208:212] == b"MAP ":
        return Format("mrc", "Cryo-EM density map (MRC)")
    if name.endswith(".star") and b"data_" in data[:4096]:
        return Format("star", "RELION metadata (STAR)")
    if name.endswith((".h5ad", ".h5")) and data[:8] == b"\x89HDF\r\n\x1a\n":
        return Format("h5ad", "Single-cell matrix (AnnData)")
    if name.endswith(".parquet") and data[:4] == b"PAR1":
        return Format("parquet", "Parquet table")
    if name.endswith((".fastq", ".fq", ".fastq.gz", ".fq.gz")):
        return Format("fastq", "Sequencing reads (FASTQ)")
    if name.endswith(".bam") and data[:2] == b"\x1f\x8b":
        return Format("bam", "Sequence alignments (BAM)")
    if name.endswith((".vcf", ".vcf.gz")):
        return Format("vcf", "Genetic variants (VCF)")
    return None


# --- DICOM: header privacy -------------------------------------------------------

def _dicom(data: bytes):
    import pydicom

    return pydicom.dcmread(io.BytesIO(data), stop_before_pixels=True, force=True)


def dicom_identifiers(data: bytes) -> list[str]:
    """Names (never values) of header fields that carry identifying information. Empty means clean.

    A file that cannot be read as DICOM at all is reported as unreadable, which locks it: a header we
    cannot inspect might hold anything.
    """
    try:
        ds = _dicom(data)
    except Exception:
        return ["unreadable header"]
    cfg = _cfg().get("dicom_identifying") or DICOM_IDENTIFYING
    found = [kw for kw in cfg if str(getattr(ds, kw, "") or "").strip()]
    pid = str(getattr(ds, "PatientID", "") or "").strip()
    if pid and not re.match(_cfg().get("allowed_id_regex", DEFAULT_ALLOWED_ID), pid):
        found.append("PatientID")
    return found


# --- BIDS sidecar: completeness ----------------------------------------------------

def bids_check(data: bytes, filename: str = "") -> dict:
    """Modality, the required scan settings present, and the ones missing."""
    doc = json.loads(data.decode("utf-8-sig"))
    modality = str(doc.get("Modality", "")).upper()
    if not modality:  # fall back to the BIDS suffix in the file name
        low = filename.lower()
        modality = "PET" if re.search(r"_pet\.json$", low) else "MR" if re.search(r"_(t1w|t2w|flair|dwi|bold)\.json$", low) else ""
    required = (_cfg().get("bids_required") or BIDS_REQUIRED).get(modality)
    if required is None:
        return {"modality": modality or "unknown", "required": [], "missing": [], "checked": False}
    return {"modality": modality, "required": required, "missing": [k for k in required if doc.get(k) in (None, "", [])],
            "checked": True}


def describe(fmt: Format, data: bytes, filename: str) -> dict:
    """What extraction records about a recognised file. Never includes identifying values."""
    out: dict = {"family": fmt.family, "label": fmt.label, "analysed": False, "size": len(data)}
    if fmt.family == "dicom":
        try:
            ds = _dicom(data)
            out["modality"] = str(getattr(ds, "Modality", "") or "") or None
        except Exception:
            out["modality"] = None
        out["identifying_fields"] = dicom_identifiers(data)
    elif fmt.family == "bids_sidecar":
        out.update(bids_check(data, filename))
        out["analysed"] = out["checked"]
    return out
