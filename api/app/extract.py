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
PLATE_EXT = {".xlsx"}  # a spreadsheet of what was in every well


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
    if ext in PLATE_EXT:
        return "plate_map" if data[:2] == b"PK" else "unknown"  # an .xlsx file is a zip
    from .formats import recognise  # a recognised research format: stored and labelled, not analysed
    if recognise(filename, data):
        return "registered"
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


def parse_note(text: str, vocabulary: dict, protocol_fields: dict | None = None) -> dict:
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
        # Look for each known condition name anywhere in the text, longest names first, and blank out
        # what matched so "unseeded control" does not also count as a plain "control".
        names = sorted(((n, canon) for canon, spec in vocabulary.get("conditions", {}).items()
                        for n in [canon, *(spec or {}).get("aliases", [])]), key=lambda x: -len(x[0]))
        work, found = text, []
        for name, canon in names:
            pat = re.compile(rf"(?<![A-Za-z0-9_.-]){re.escape(name)}(?![A-Za-z0-9_])", re.I)
            if pat.search(work):
                if canon not in found:
                    found.append(canon)
                work = pat.sub(" " * len(name), work)
        order = list(vocabulary.get("conditions", {}))
        found.sort(key=order.index)
        if found:
            out["conditions"] = "; ".join(found)

    if protocol_fields:
        protocol = parse_protocol(text, protocol_fields)
        if protocol:
            out["protocol"] = protocol

    out["mentioned_files"] = sorted(set(re.findall(r"[A-Za-z0-9_-]+\.(?:png|jpg|jpeg|tif|tiff|csv|txt)", text)))
    out["mentions_pending_images"] = bool(re.search(r"(?i)images? to follow|to be uploaded|pending", text))
    return out


def parse_protocol(text: str, fields: dict) -> dict:
    """Protocol details (seeding agent, heparin, shaking...) with the line each one came from.

    `fields` comes from the ontology: each field has patterns whose first group is the value.
    Nothing is guessed: a field with no match is simply absent.
    """
    lines = text.splitlines()
    out: dict = {}
    for name, spec in fields.items():
        for pat in spec.get("patterns", []):
            m = re.search(pat, text)
            if m and m.group(1).strip():
                line = text.count("\n", 0, m.start(1)) + 1
                out[name] = {"label": spec.get("label", name), "value": m.group(1).strip(), "line": line,
                             "text": lines[line - 1].strip() if line <= len(lines) else ""}
                break
    return out


_WELL = re.compile(r"(?:^|_)([A-P])0?(\d{1,2})$")


def well_of(filename_stem: str) -> str | None:
    """The plate well an image belongs to, from its name: 'B_B02' or 'B02' -> 'B02'. None if it has no well."""
    m = _WELL.search(filename_stem)
    return f"{m.group(1)}{int(m.group(2)):02d}" if m else None


def plate_map_text(data: bytes) -> str | None:
    """Every piece of text in a spreadsheet, for the sensitive-data scan. None if it cannot be opened."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        parts = [wb.properties.title or "", wb.properties.creator or ""]
        for ws in wb.worksheets:
            parts.append(ws.title)
            parts += [str(c) for r in ws.iter_rows(values_only=True) for c in r if c not in (None, "")]
        return "\n".join(parts)
    except Exception:
        return None


def read_plate_map(data: bytes, vocabulary: dict) -> dict:
    """Read a plate-map spreadsheet: a grid with column numbers across the top and row letters down the side.

    Each filled cell becomes a well with its role (a known condition, or a blank), the compound and the
    concentration as written. Names are matched against the vocabulary, never guessed.
    """
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    names = sorted(((n, canon) for canon, spec in vocabulary.get("conditions", {}).items()
                    for n in [canon, *(spec or {}).get("aliases", [])]), key=lambda x: -len(x[0]))
    compounds = sorted(((n, canon) for canon, spec in vocabulary.get("treatments", {}).items()
                        for n in [canon, *(spec or {}).get("aliases", [])]), key=lambda x: -len(x[0]))

    def find(options, text):
        for name, canon in options:
            if re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(name)}(?![A-Za-z0-9_])", text, re.I):
                return canon
        return None

    wells: list[dict] = []
    title = None
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        header_at = next((i for i, r in enumerate(rows)
                          if sum(1 for c in r if isinstance(c, (int, float)) and not isinstance(c, bool)) >= 3), None)
        if header_at is None:
            continue
        cols = {j: int(c) for j, c in enumerate(rows[header_at]) if isinstance(c, (int, float)) and not isinstance(c, bool)}
        title = title or next((str(c).strip() for r in rows[:header_at] for c in r if c not in (None, "")), None)
        for r in rows[header_at + 1:]:
            letter = next((str(c).strip().upper() for c in r if c not in (None, "") and re.fullmatch(r"[A-Pa-p]", str(c).strip())), None)
            if not letter:
                continue
            for j, col in cols.items():
                cell = r[j] if j < len(r) else None
                if cell in (None, ""):
                    continue
                text = str(cell).strip()
                conc = re.search(r"(?i)(\d+(?:\.\d+)?)\s*(pM|nM|uM|µM|mM)\b", text)
                blank = bool(re.search(r"(?i)\b(blank|empty|media only)\b", text))
                wells.append({"well": f"{letter}{col:02d}", "text": text,
                              "condition": None if blank else find(names, text),
                              "compound": find(compounds, text),
                              "concentration": f"{conc.group(1)} {conc.group(2)}" if conc else None,
                              "blank": blank})
        if wells:
            break
    return {"title": title, "wells": sorted(wells, key=lambda w: w["well"])}


def read_table(data: bytes) -> list[dict]:
    text = data.decode("utf-8", errors="replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    number = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?")  # "0412" is an ID, not the number 412: leading zeros stay text
    for r in rows:
        for k, v in list(r.items()):
            if isinstance(v, str) and number.fullmatch(v.strip()):
                r[k] = float(v) if "." in v else int(v)
    return rows


def plot_table_name(plot_filename: str, available: list[str]) -> str | None:
    """Match a plot image to the table it was drawn from (same stem, or named in notes)."""
    stem = Path(plot_filename).stem
    for name in available:
        if Path(name).stem == stem:
            return name
    return None
