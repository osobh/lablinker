"""A comparable picture of what the pipeline produced, with every random id removed.

Two runs (local code, or OpenClaw agents driving the same stages) are equivalent when their
snapshots are equal. Used by the equivalence test and by the live OpenClaw comparison.
"""

from __future__ import annotations

import json
import re

from . import db


_RANDOM = re.compile(r"\b(batch|m|flag|ds|job)_[0-9a-f]{10}\b")


def take() -> dict:
    files = db.query("SELECT id, filename, kind, site, sensitivity, status, sha256, extracted FROM files")
    name = {f["id"]: f["filename"] for f in files}

    def node(nid: str) -> str:
        return f"file:{name[nid[5:]]}" if nid.startswith("file:") and nid[5:] in name else nid

    def scrub(v):  # replace file ids that appear inside text with the file name
        s = json.dumps(v, sort_keys=True, default=str)
        for fid, fn in name.items():
            s = s.replace(fid, fn)
        return _RANDOM.sub(r"\1_*", s)  # batch, measurement, flag, dataset ids differ on every run

    return {
        "files": sorted((f["filename"], f["kind"], f["site"], f["sensitivity"], f["status"], f["sha256"],
                         scrub(f["extracted"])) for f in files),
        "nodes": sorted((node(n["id"]), n["type"], n["label"], scrub(n["props"]))
                        for n in db.query("SELECT id, type, label, props FROM nodes")),
        "edges": sorted((node(e["src"]), node(e["dst"]), e["rel"], e["status"], e["created_by"])
                        for e in db.query("SELECT src, dst, rel, status, created_by FROM edges")),
        "measurements": sorted((m["experiment"], m["condition"], m["replicate"], m["source_file"], m["metric"],
                                m["value"], m["unit"], m["method"], m["status"])
                               for m in db.query("SELECT * FROM measurements")),
        "flags": sorted((f["kind"], f["rule"], f["severity"], f["agent"], f["title"], node(f["target"] or ""),
                         scrub(f["proposal"]), f["status"]) for f in db.query("SELECT * FROM flags")),
    }


def diff(a: dict, b: dict) -> dict:
    """What differs, per section: items only in a, items only in b."""
    out = {}
    for k in a:
        only_a = [x for x in a[k] if x not in b[k]]
        only_b = [x for x in b[k] if x not in a[k]]
        if only_a or only_b:
            out[k] = {"only_first": only_a, "only_second": only_b}
    return out
