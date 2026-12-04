"""Runs inside a job sandbox.

Started as `python -I sandbox_worker.py <job_dir>` with an empty environment, its
own working folder, CPU and memory limits, and copies of only the files the job
was approved to read. It cannot import the API, reach the database, or see other
files. It writes results.json and exits.

In production this boundary would be a microVM (for example Firecracker) or an
OpenClaw sandbox worker; the contract stays the same: inputs in, results out.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from skimage import feature, filters, measure

BASE_THRESHOLD = 0.18


def count(path: Path, factor: float, min_area: int) -> dict:
    img = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255.0
    smooth = filters.gaussian(img[..., 1], sigma=1.2)
    thr = BASE_THRESHOLD * factor
    peaks = feature.peak_local_max(smooth, min_distance=8, threshold_abs=thr, exclude_border=False)
    labels = measure.label(smooth > thr)
    areas = {r.label: r.area for r in measure.regionprops(labels)}
    kept = [p for p in peaks if areas.get(labels[p[0], p[1]], 0) >= min_area]
    return {"cell_count": len(kept), "threshold": round(thr, 3)}


def main(job_dir: str) -> None:
    root = Path(job_dir)
    spec = json.loads((root / "job.json").read_text())
    factor = float(spec["params"].get("threshold_factor", 2.5))
    min_area = int(spec["params"].get("min_area", 20))
    results = []
    for item in spec["inputs"]:
        res = count(root / "input" / item["local_name"], factor, min_area)
        results.append({**item, **res})
        print(json.dumps({"progress": item["filename"], "cell_count": res["cell_count"]}), flush=True)
    (root / "results.json").write_text(json.dumps({"results": results, "threshold_factor": factor}))


if __name__ == "__main__":
    main(sys.argv[1])
