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

    (out / "_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"Wrote tau demo data to {out.resolve()}")


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--profile" in sys.argv and sys.argv[sys.argv.index("--profile") + 1] == "tau":
        args = [x for x in args if x != "tau"]
        main_tau(args[0] if args else "demo_data_tau")
    else:
        main(args[0] if args else "demo_data")
