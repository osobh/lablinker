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

import gzip
import io
import json
import math
import re
import struct
import zlib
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


# BIDS names: sub-<label>[_ses-<label>][_key-<label>...]_<suffix>.<ext>. A file that does not follow it is
# usually found by the next analysis tool, not by the person who named it, so it is raised at the door.
DEFAULT_BIDS_NAME = r"^sub-[A-Za-z0-9]+(?:_ses-[A-Za-z0-9]+)?(?:_[a-z]+-[A-Za-z0-9]+)*_[A-Za-z0-9]+\.(?:json|nii|nii\.gz)$"
# A settings file that applies to many scans: [<key>-<label>_...]<suffix>.json with no sub- entity.
DEFAULT_BIDS_INHERITED = r"^(?!sub-)(?:[a-z]+-[A-Za-z0-9]+_)*[A-Za-z0-9]+\.json$"
# Within one DICOM series every slice must agree on these (names as stored by describe()).
DEFAULT_SERIES_MATCH = ["rows", "columns", "pixel_spacing", "orientation"]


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
    if name.endswith((".nii.gz", ".nii")):
        # Named like a NIfTI image: always read as one, so an empty, truncated or mislabelled file is reported by
        # nifti_header() instead of being stored without a word.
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


# A real DICOM data set always carries at least one of these. pydicom's forgiving reader returns an almost empty
# data set for a file it cannot parse (no preamble, odd leading bytes), which would look "clean": it is not.
_DICOM_CORE = ("SOPClassUID", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID", "Modality", "PatientName",
               "PatientID", "Rows", "Columns", "StudyDate")


def _dicom_plausible(ds) -> bool:
    return any(kw in ds for kw in _DICOM_CORE)


def dicom_identifiers(data: bytes) -> list[str]:
    """Names (never values) of header fields that carry identifying information. Empty means clean.

    A file that cannot be read as DICOM at all is reported as unreadable, which locks it: a header we
    cannot inspect might hold anything.
    """
    try:
        ds = _dicom(data)
    except Exception:
        return ["unreadable header"]
    if not _dicom_plausible(ds):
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


# --- BIDS file names ---------------------------------------------------------------

def bids_name_problem(filename: str) -> str | None:
    """Why a sidecar or NIfTI file name does not follow BIDS, or None."""
    if re.match(_cfg().get("bids_filename_regex", DEFAULT_BIDS_NAME), filename):
        return None
    # BIDS lets a sidecar sit higher up the folder tree and apply to every matching file below it (the inheritance
    # principle), so a settings file without sub-/ses- (task-rest_bold.json, T1w.json) is correct, not misnamed.
    if filename.endswith(".json") and re.match(_cfg().get("bids_inherited_filename_regex", DEFAULT_BIDS_INHERITED), filename):
        return None
    return ("the name should look like sub-<id>_ses-<id>_<suffix> (for example sub-0412_ses-01_pet.json), "
            "with no spaces or other separators")


# --- NIfTI: header sanity -------------------------------------------------------------

def nifti_header(data: bytes) -> dict:
    """Dimensions, voxel sizes and orientation codes from the header (NIfTI-1: 348 bytes, NIfTI-2: 540), plus
    anything that is wrong.

    Reads the header only; the image is never decompressed beyond it. A header we cannot read is a problem."""
    try:
        head = gzip.GzipFile(fileobj=io.BytesIO(data)).read(540) if data[:2] == b"\x1f\x8b" else data[:540]
    except (OSError, EOFError, zlib.error):
        return {"problems": ["the header could not be read"]}
    if len(head) < 4:
        return {"problems": ["the file is empty or too short to hold a header"]}
    size = {struct.unpack(e + "i", head[:4])[0]: e for e in "<>"}
    version = 1 if 348 in size else 2 if 540 in size else None
    if version is None:
        return {"problems": ["the header size field is neither 348 (NIfTI-1) nor 540 (NIfTI-2)"]}
    end = size[348 if version == 1 else 540]
    if len(head) < (348 if version == 1 else 540):
        return {"problems": [f"the header is shorter than {348 if version == 1 else 540} bytes"]}
    if version == 1:
        dim = struct.unpack(end + "8h", head[40:56])
        pixdim = struct.unpack(end + "8f", head[76:108])
        qform, sform = struct.unpack(end + "2h", head[252:256])
    else:  # NIfTI-2: 64-bit dimensions, double voxel sizes, 32-bit orientation codes
        dim = struct.unpack(end + "8q", head[16:80])
        pixdim = struct.unpack(end + "8d", head[104:168])
        qform, sform = struct.unpack(end + "2i", head[344:352])
    ndim = dim[0]
    problems = []
    if not 1 <= ndim <= 7 or any(d < 1 for d in dim[1:ndim + 1]):
        problems.append(f"dimensions {list(dim[:ndim + 1])} are not valid")
    else:
        bad = [i + 1 for i in range(min(ndim, 3)) if not (math.isfinite(pixdim[i + 1]) and pixdim[i + 1] > 0)]
        if bad:
            problems.append("voxel size is zero or negative along axis " + ", ".join(str(i) for i in bad))
    if qform == 0 and sform == 0:
        problems.append("no orientation is stored (qform and sform codes are both 0), so left and right cannot be told apart")
    return {"nifti_version": version, "dim": list(dim[1:ndim + 1]) if 1 <= ndim <= 7 else [],
            "voxel_size": [round(float(x), 4) for x in pixdim[1:4]],
            "qform_code": qform, "sform_code": sform, "problems": problems}


# --- DICOM: series consistency ---------------------------------------------------------

def series_problems(files: list[dict]) -> list[dict]:
    """Slices that share a series but disagree on size, spacing or orientation. One entry per bad series.

    `files` are file records with `filename`, `status` and `extracted` (as written by describe()). A series of one
    file has nothing to be consistent with; locked files are left out so nothing from them is compared."""
    keys = _cfg().get("series_must_match") or DEFAULT_SERIES_MATCH
    groups: dict[tuple, list[dict]] = {}
    for f in files:
        ex = f.get("extracted") or {}
        if ex.get("family") == "dicom" and ex.get("series_uid") and f.get("status") != "quarantined":
            groups.setdefault((ex.get("study_uid"), ex["series_uid"]), []).append(f)
    out = []
    for (_, series), members in groups.items():
        if len(members) < 2:
            continue
        differing = {}
        for k in keys:
            by_value: dict[str, list[str]] = {}
            for m in members:
                by_value.setdefault(json.dumps(m["extracted"].get(k)), []).append(m["filename"])
            if len(by_value) > 1:
                majority = max(by_value.values(), key=len)
                differing[k] = {"values": {v: names for v, names in by_value.items()},
                                "odd": sorted(n for names in by_value.values() if names is not majority for n in names)}
        if differing:
            out.append({"series": series, "count": len(members), "differing": differing,
                        "odd": sorted({n for d in differing.values() for n in d["odd"]})})
    return out


def describe(fmt: Format, data: bytes, filename: str) -> dict:
    """What extraction records about a recognised file. Never includes identifying values."""
    out: dict = {"family": fmt.family, "label": fmt.label, "analysed": False, "size": len(data)}
    if fmt.family == "dicom":
        try:
            ds = _dicom(data)
            out["modality"] = str(getattr(ds, "Modality", "") or "") or None
            # Technical geometry only (never a name or date): used to check that a series hangs together.
            num = lambda v: [round(float(x), 4) for x in v] if v is not None else None  # noqa: E731
            out.update({"study_uid": str(getattr(ds, "StudyInstanceUID", "") or "") or None,
                        "series_uid": str(getattr(ds, "SeriesInstanceUID", "") or "") or None,
                        "rows": getattr(ds, "Rows", None), "columns": getattr(ds, "Columns", None),
                        "pixel_spacing": num(getattr(ds, "PixelSpacing", None)),
                        "orientation": num(getattr(ds, "ImageOrientationPatient", None)),
                        "instance": getattr(ds, "InstanceNumber", None)})
        except Exception:
            out["modality"] = None
        out["identifying_fields"] = dicom_identifiers(data)
    elif fmt.family == "bids_sidecar":
        out.update(bids_check(data, filename))
        out["analysed"] = out["checked"]
        out["name_problem"] = bids_name_problem(filename)
    elif fmt.family == "nifti":
        out.update(nifti_header(data))
        out["analysed"] = True
        out["name_problem"] = bids_name_problem(filename)
    return out
