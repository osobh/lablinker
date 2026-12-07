"""Regression tests for problems found by running the imaging checks on real public files (VETTING P36).

Each file here is built in the test from a few bytes, so nothing downloaded is committed. Run from api/:
    LAB_PROFILE=tau LAB_DATA_DIR=<absolute path> python -m pytest -q tests_tau
"""

import gzip
import io
import os
import struct
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))

import pydicom  # noqa: E402
from pydicom.dataset import Dataset, FileMetaDataset  # noqa: E402
from pydicom.uid import ExplicitVRLittleEndian, generate_uid  # noqa: E402

from app import formats  # noqa: E402


def nifti1(dim=(4, 5, 6), pix=(1.0, 2.0, 3.0), qf=1, sf=1, big=False):
    e = ">" if big else "<"
    h = bytearray(348)
    h[0:4] = struct.pack(e + "i", 348)
    h[40:56] = struct.pack(e + "8h", len(dim), *dim, *([1] * (7 - len(dim))))
    h[76:108] = struct.pack(e + "8f", 1.0, *pix, *([0.0] * 4))
    h[252:256] = struct.pack(e + "2h", qf, sf)
    return bytes(h)


def nifti2(dim=(4, 5, 6), pix=(1.0, 2.0, 3.0), qf=1, sf=1):
    h = bytearray(540)
    h[0:4] = struct.pack("<i", 540)
    h[16:80] = struct.pack("<8q", len(dim), *dim, *([1] * (7 - len(dim))))
    h[104:168] = struct.pack("<8d", 1.0, *pix, *([0.0] * 4))
    h[344:352] = struct.pack("<2i", qf, sf)
    return bytes(h)


def test_nifti2_is_read_not_flagged():  # real file: nibabel's example_nifti2.nii.gz was reported "header size field is not 348"
    for blob in (nifti2(), gzip.compress(nifti2())):
        assert formats.recognise("scan.nii.gz" if blob[:2] == b"\x1f\x8b" else "scan.nii", blob).family == "nifti"
        h = formats.nifti_header(blob)
        assert h["problems"] == [] and h["nifti_version"] == 2
        assert h["dim"] == [4, 5, 6] and h["voxel_size"] == [1.0, 2.0, 3.0]


def test_nifti2_real_problems_are_still_found():
    h = formats.nifti_header(nifti2(pix=(1.0, 0.0, 3.0), qf=0, sf=0))
    assert any("zero or negative along axis 2" in p for p in h["problems"]) and any("no orientation" in p for p in h["problems"])


def test_nifti1_unchanged_big_endian_and_compressed():
    for blob in (nifti1(), nifti1(big=True), gzip.compress(nifti1())):
        h = formats.nifti_header(blob)
        assert h["problems"] == [] and h["nifti_version"] == 1 and h["dim"] == [4, 5, 6]


def test_empty_or_broken_image_named_nifti_is_reported_not_ignored():  # bids-examples ships 0-byte .nii.gz placeholders
    for name, blob in (("sub-01_T1w.nii.gz", b""), ("sub-01_T1w.nii.gz", gzip.compress(b"")), ("sub-01_T1w.nii", b"hello"),
                       ("sub-01_T1w.nii.gz", gzip.compress(nifti1())[:20]), ("sub-01_T1w.nii.gz", b"\x1f\x8b" + os.urandom(64))):
        fmt = formats.recognise(name, blob)
        assert fmt is not None and fmt.family == "nifti", (name, blob[:6])
        assert formats.nifti_header(blob)["problems"], (name, blob[:6])


def _dicom_bytes(**fields):
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.SOPClassUID = "1.2.840.10008.5.1.4.1.1.4"
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
    ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.Modality = generate_uid(), generate_uid(), "MR"
    for k, v in fields.items():
        setattr(ds, k, v)
    buf = io.BytesIO()
    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def test_dicom_header_that_cannot_be_parsed_is_locked_not_called_clean():
    # real file: pydicom's no_meta.dcm holds a patient name, but the forgiving reader returned an empty data set and
    # the file passed as "clean". Same shape here: a real data set behind a stray first byte, no preamble.
    good = _dicom_bytes(PatientName="Test^Person", PatientID="MRN-1")
    assert set(formats.dicom_identifiers(good)) >= {"PatientName", "PatientID"}
    body = good[132:]  # drop preamble and "DICM"
    garbled = b" " + body[body.index(b"\x08\x00\x16\x00"):]  # data set only, with one stray byte in front
    assert formats.dicom_identifiers(garbled) == ["unreadable header"]
    assert formats.dicom_identifiers(b"not a dicom file at all, just bytes " * 20) == ["unreadable header"]


def test_dicom_clean_files_are_still_clean():
    assert formats.dicom_identifiers(_dicom_bytes(PatientID="sub-0412")) == []
    assert formats.dicom_identifiers(_dicom_bytes()) == []


def test_inherited_bids_sidecars_are_not_misnamed():  # bids-examples: task-rest_bold.json applies to every subject below it
    for ok in ("task-rest_bold.json", "task-rest_acq-fullbrain_bold.json", "T1w.json", "acq-x_T1w.json",
               "sub-0412_ses-01_pet.json", "sub-01_ses-01_task-nback_run-01_bold.json"):
        assert formats.bids_name_problem(ok) is None, ok
    for bad in ("sub-0414_session1_pet.json", "scan notes.json", "sub-01 pet.json", "task-rest_bold.nii.gz", "my_file_final_v2.json"):
        assert formats.bids_name_problem(bad), bad


def test_fullwidth_digits_are_not_a_subject_id():
    """P30 miss: an ID written with fullwidth digits looks like a real one but is a different string."""
    from app import cohort
    spec = {"id_pattern": r"^(?:sub-|ALLFTD-)?(\d{4})$"}
    assert cohort.canonical_id(spec, "sub-0651") == "0651"
    assert cohort.canonical_id(spec, "sub-０６５１") is None
    assert cohort.guess_id("０６５１", {"0651"}) is None
