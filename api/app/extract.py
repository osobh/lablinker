"""Extraction tools: one deterministic tool per format.

The agents decide *which* tool to call; the tools themselves never guess, so their
results can be checked and repeated.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import numpy as np
from PIL import Image
from skimage import feature, filters, measure

BASE_THRESHOLD = 0.18
MIN_AREA = 20

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
TEXT_EXT = {".txt", ".md"}
TABLE_EXT = {".csv", ".tsv"}


def decode_text(data: bytes) -> str | None:
    """Read bytes as text (UTF-8, or UTF-16 with a byte-order mark or NUL bytes); None if it is not text."""
    for enc in (("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in data[:400] else ()) + ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def classify(filename: str, data: bytes) -> str:
    """Work out what kind of research file this is."""
    ext = Path(filename).suffix.lower()
    if ext in TABLE_EXT:
        return "table"
    if ext in TEXT_EXT:
        return "note"
    if ext in IMAGE_EXT:
        try:
            img = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception:
            return "unknown"
        arr = np.asarray(img, dtype=np.float32) / 255.0
        # Charts are mostly white; fluorescence images are mostly dark.
        return "plot" if arr.mean() > 0.6 else "cell_image"
    return "unknown"


def count_cells(path: str | Path, threshold_factor: float = 1.0, min_area: int = MIN_AREA) -> dict:
    """Count cells in a fluorescence image.

    threshold_factor scales the intensity threshold: 1.0 counts every cell,
    higher values ignore dim cells (a stricter count).
    """
    img = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255.0
    signal = img[..., 1]  # green channel carries the fluorescence
    smooth = filters.gaussian(signal, sigma=1.2)
    threshold = BASE_THRESHOLD * threshold_factor
    # One peak per cell: separates neighbours that touch, unlike plain blob labelling.
    peaks = feature.peak_local_max(smooth, min_distance=8, threshold_abs=threshold, exclude_border=False)
    mask = smooth > threshold
    labels = measure.label(mask)
    areas = {r.label: r.area for r in measure.regionprops(labels)}
    kept = [p for p in peaks if areas.get(labels[p[0], p[1]], 0) >= min_area]
    intensities = [float(smooth[p[0], p[1]]) for p in kept]
    return {
        "cell_count": len(kept),
        "threshold": round(threshold, 3),
        "threshold_factor": threshold_factor,
        "min_area": min_area,
        "mean_peak_intensity": round(float(np.mean(intensities)), 3) if intensities else 0.0,
        "centroids": [[int(p[1]), int(p[0])] for p in kept],
        "method": "gaussian smoothing + local-peak detection",
    }


FIELD_PATTERNS = {
    "experiment_code": r"(?im)^\s*experiment\s*:\s*([A-Z0-9-]+)",
    "date": r"(?im)^\s*date\s*:\s*(\d{4}-\d{2}-\d{2})",
    "scientist": r"(?im)^\s*scientist\s*:\s*(.+)$",
    "cell_line": r"(?im)^\s*cell line\s*:\s*(.+)$",
    "treatment": r"(?im)^\s*treatment\s*:\s*(.+)$",
    "dose": r"(?im)^\s*dose\s*:\s*(.+)$",
    "incubation": r"(?im)^\s*incubation\s*:\s*(.+)$",
    "conditions": r"(?im)^\s*conditions\s*:\s*(.+)$",
}

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def parse_note(text: str, vocabulary: dict) -> dict:
    """Pull structured fields out of a notebook entry.

    Tries labelled fields first ("Dose: 0.5 uM"), then falls back to free-text
    patterns ("Ran TX-17 on HEK-293 cells today, 500 nM, 48hr incubation").
    Every value is validated against the ontology afterwards, so a miss here is
    caught, not silently stored.
    """
    out: dict = {}
    for field, pat in FIELD_PATTERNS.items():
        m = re.search(pat, text)
        if m:
            out[field] = m.group(1).strip()

    if "date" not in out:
        m = re.search(r"(?i)\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})", text)
        if m:
            out["date"] = f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    if "dose" not in out:
        m = re.search(r"(?i)\b(\d+(?:\.\d+)?)\s*(pM|nM|uM|µM|mM)\b", text)
        if m:
            out["dose"] = f"{m.group(1)} {m.group(2)}"
    if "incubation" not in out:
        m = re.search(r"(?i)\b(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours)\b", text)
        if m:
            out["incubation"] = f"{m.group(1)} {m.group(2)}"

    # Free-text names: look for any known name or alias anywhere in the note.
    def find_term(kind: str) -> str | None:
        for canonical, spec in vocabulary.get(kind, {}).items():
            for name in sorted([canonical, *spec.get("aliases", [])], key=len, reverse=True):
                if re.search(rf"(?<![A-Za-z0-9-]){re.escape(name)}(?![A-Za-z0-9])", text, re.I):
                    m = re.search(rf"(?<![A-Za-z0-9-]){re.escape(name)}(?![A-Za-z0-9])", text, re.I)
                    return m.group(0)
        return None

    if "cell_line" not in out:
        hit = find_term("cell_lines")
        if hit:
            out["cell_line"] = hit
    if "treatment" not in out:
        hit = find_term("treatments")
        if hit:
            out["treatment"] = hit
    if "conditions" not in out:
        found = []
        low = text.lower()
        if re.search(r"vehicle|ctrl|control", low):
            found.append("vehicle control")
        if re.search(r"treated|replicates imaged", low):
            found.append("treated")
        if found:
            out["conditions"] = "; ".join(found)

    out["mentioned_files"] = sorted(set(re.findall(r"[A-Za-z0-9_-]+\.(?:png|jpg|jpeg|tif|tiff|csv|txt)", text)))
    out["mentions_pending_images"] = bool(re.search(r"(?i)images? to follow|to be uploaded|pending", text))
    return out


def read_table(data: bytes) -> list[dict]:
    text = data.decode("utf-8", errors="replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        for k, v in list(r.items()):
            try:
                r[k] = float(v) if "." in v else int(v)
            except (TypeError, ValueError):
                pass
    return rows


def plot_table_name(plot_filename: str, available: list[str]) -> str | None:
    """Match a plot image to the table it was drawn from (same stem, or named in notes)."""
    stem = Path(plot_filename).stem
    for name in available:
        if Path(name).stem == stem:
            return name
    return None
