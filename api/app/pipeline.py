"""The agentic processing pipeline.

Four agents run in order on every upload batch:

  intake      store the original untouched, classify it, tag its sensitivity
  extraction  pick the right tool per format and pull out structured facts
  linking     propose nodes and links in the knowledge graph, match other sites
  quality     check everything against the ontology and raise flags for review

Agents may only *propose* changes the ontology marks as needing approval; those
become flags in the review queue (see review.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from . import auth, db, events
from .config import settings
from .extract import (classify, count_cells, decode_text, parse_note, plate_map_text, plot_table_name,
                      read_plate_map, read_table, well_of)
from . import cohort
from . import formats
from .formats import describe, dicom_identifiers, recognise
from .ontology import SensitiveHit, ontology

AGENTS = {
    "intake": "Intake helper",
    "extraction": "Reading helper",
    "linking": "Connecting helper",
    "quality": "Checking helper",
}


def _pace(factor: float = 1.0) -> None:
    if settings.demo_pace > 0:
        time.sleep(settings.demo_pace * factor)


def _link(src: str, dst: str, rel: str, **kw):
    """Write an edge only if the ontology allows it; otherwise send it to a person instead of crashing."""
    try:
        return db.add_edge(src, dst, rel, **kw)
    except db.OntologyViolation as exc:
        from .review import raise_flag
        events.audit(kw.get("created_by", "system"), "blocked edge", f"{src} {rel} {dst}", reason=str(exc))
        raise_flag(kind="ontology", rule="relationships", severity="warning", agent="linking",
                   title=f"Blocked link: {rel}", detail=f"{src} -> {dst}: {exc}.", target=src,
                   proposal={"action": "none", "summary": "No change made; a person should look at the source data"})
        return None


def _say(agent: str, message: str, **data) -> None:
    events.publish("agent.step", message, agent=agent, **data)


# --- public entry points --------------------------------------------------

STAGES = ["intake", "extraction", "linking", "quality"]
STAGE_AGENT = {"intake": "lab-intake", "extraction": "lab-extraction", "linking": "lab-linking", "quality": "lab-quality"}
STAGE_TIMEOUT = float(os.getenv("LAB_STAGE_TIMEOUT", "45"))
_locks: dict[str, threading.Lock] = {}


class StageError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def agents_available() -> bool:
    """OpenClaw agents run the stages when LAB_PIPELINE_MODE=openclaw and a gateway is configured."""
    from . import openclaw
    return os.getenv("LAB_PIPELINE_MODE", "local").lower() == "openclaw" and openclaw.configured()


def start_batch(site: str, files: list[tuple[str, bytes]], actor: str = "scientist", wait: bool = False,
                local: bool = False) -> str:
    batch_id = db.new_id("batch")
    events.publish("batch.started", f"{len(files)} files received for Site {site}", agent=None,
                   batch_id=batch_id, site=site, count=len(files))
    if agents_available() and not local:  # baseline imports are not uploads: always the local code
        _stage_incoming(batch_id, site, files, actor)
        target, args = _drive, (batch_id,)
    else:
        target, args = _run_batch, (batch_id, site, files, actor)
    t = threading.Thread(target=target, args=args, daemon=True)
    t.start()
    if wait:
        t.join()
    return batch_id


def _stage_incoming(batch_id: str, site: str, files: list[tuple[str, bytes]], actor: str) -> None:
    """Hold the uploaded bytes until the intake agent stores them (the only place originals are written)."""
    inbox = settings.data_dir / "incoming" / batch_id
    inbox.mkdir(parents=True, exist_ok=True)
    names = []
    for i, (name, data) in enumerate(files):
        (inbox / f"{i:03d}").write_bytes(data)
        names.append(name)
    db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?)",
               [batch_id, site, actor, "openclaw", db.dumps({"names": names, "done": {}}), time.time()])


def _lock(batch_id: str) -> threading.Lock:
    return _locks.setdefault(batch_id, threading.Lock())


def run_stage(batch_id: str, stage: str, by: str) -> dict:
    """Run one stage of an agent-driven batch. Order is enforced and a repeat call is harmless."""
    if stage not in STAGES:
        raise StageError(404, f"Unknown stage {stage}")
    with _lock(batch_id):
        b = db.one("SELECT * FROM batches WHERE id = ?", [batch_id])
        if not b:
            raise StageError(404, "Unknown batch")
        st = b["props"]
        if stage in st["done"]:
            return {**st["done"][stage], "already_done": True}
        missing = [x for x in STAGES[: STAGES.index(stage)] if x not in st["done"]]
        if missing:
            raise StageError(409, f"Run {missing[0]} first")
        site, actor = b["site"], b["actor"]
        if stage == "intake":
            inbox = settings.data_dir / "incoming" / batch_id
            files = [(n, (inbox / f"{i:03d}").read_bytes()) for i, n in enumerate(st["names"])]
            st["file_ids"] = intake(batch_id, site, files, actor)
            for f in inbox.glob("*"):
                f.unlink()
            summary = {"files": len(st["file_ids"])}
        elif stage == "extraction":
            extraction(st["file_ids"])
            summary = {"files": len(st["file_ids"])}
        elif stage == "linking":
            st["experiment"] = linking(batch_id, site, st["file_ids"])
            summary = {"experiment": st["experiment"]}
        else:
            quality(st["experiment"], st["file_ids"])
            summary = {"experiment": st["experiment"]}
        st["done"][stage] = {"by": by, "at": time.time(), "stage": stage, **summary}
        db.execute("UPDATE batches SET props = ? WHERE id = ?", [db.dumps(st), batch_id])
        if stage == "quality":
            events.publish("batch.finished", f"Site {site} upload processed", agent=None, batch_id=batch_id,
                           experiment=st["experiment"])
        return st["done"][stage]


def _drive(batch_id: str) -> None:
    """Ask each stage's OpenClaw agent to run its stage. If an agent fails, stalls or skips it, the local
    code finishes that stage, so a batch is never left half-built. Every fallback is audited."""
    from . import openclaw
    try:
        for stage in STAGES:
            agent = STAGE_AGENT[stage]
            token = auth.stage_token(batch_id, stage)
            msg = (f"Run the {stage} stage for batch {batch_id}. Stage token: {token}. "
                   f"Use the lab-pipeline skill: stage {stage} {batch_id} token={token}")
            reason = None
            try:
                openclaw.agent_turn(agent, msg, session=f"pipe-{batch_id}-{stage}", timeout=STAGE_TIMEOUT)
            except Exception as exc:  # network, timeout, gateway error: all handled the same way
                reason = f"agent call failed: {type(exc).__name__}"
            done = db.one("SELECT props FROM batches WHERE id = ?", [batch_id])["props"]["done"]
            if stage not in done:
                reason = reason or "agent finished without running its stage"
                events.audit(AGENTS[stage], "fallback", stage, batch=batch_id, reason=reason)
                events.publish("agent.step", f"{AGENTS[stage]} did not complete ({reason}); the local code ran it",
                               agent=stage, batch_id=batch_id)
                run_stage(batch_id, stage, by="fallback (local code)")
    except Exception as exc:
        events.publish("batch.error", f"Processing failed: {exc}", agent=None, batch_id=batch_id)
        raise


def _run_batch(batch_id: str, site: str, files: list[tuple[str, bytes]], actor: str) -> None:
    try:
        file_ids = intake(batch_id, site, files, actor)
        extraction(file_ids)
        exp = linking(batch_id, site, file_ids)
        quality(exp, file_ids)
        events.publish("batch.finished", f"Site {site} upload processed", agent=None, batch_id=batch_id,
                       experiment=exp)
    except Exception as exc:  # surface errors to the UI instead of dying silently
        events.publish("batch.error", f"Processing failed: {exc}", agent=None, batch_id=batch_id)
        raise


# --- intake ---------------------------------------------------------------

def intake(batch_id: str, site: str, files: list[tuple[str, bytes]], actor: str) -> list[str]:
    agent = "intake"
    _say(agent, f"Receiving {len(files)} files from Site {site}")
    _pace()
    ids = []
    site_dir = settings.raw_dir / f"site_{site.lower()}"
    site_dir.mkdir(parents=True, exist_ok=True)
    for filename, data in files:
        fid = db.new_id("f")
        sha = hashlib.sha256(data).hexdigest()
        kind = classify(filename, data)
        # Scan the name and the content of every file we can read as text; a file we cannot read
        # (unknown binary) cannot be checked, so it is locked until a person looks at it.
        name_hits = ontology.scan(Path(filename).name)
        text = decode_text(data) if kind in ("note", "table", "unknown") else (
            plate_map_text(data) if kind == "plate_map" else None)
        hits = name_hits + (ontology.scan(text) if text else [])
        fmt = recognise(filename, data) if kind == "registered" else None
        if fmt and fmt.family == "dicom":  # identifying header fields lock a scan, like a donor ID in notes
            hits += [SensitiveHit(pattern="dicom_header", match=kw, action="quarantine") for kw in dicom_identifiers(data)]
        unreadable = (kind == "unknown" or kind == "plate_map") and text is None
        if name_hits:
            filename = ontology.redact(Path(filename).name)  # the identifier never reaches the graph or the UI
        path = site_dir / f"{fid}_{Path(filename).name}"
        path.write_bytes(data)
        os.chmod(path, 0o444)  # originals are read-only from here on
        sensitivity, status = "internal", "stored"
        if unreadable or any(h.action == "quarantine" for h in hits):
            sensitivity, status = "restricted", "quarantined"
        elif hits:
            sensitivity = "confidential"  # e.g. an email address: kept, but every read goes through redaction
        db.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   [fid, batch_id, site, Path(filename).name, str(path), kind, len(data), sha, sensitivity,
                    status, actor, time.time(), "{}"])
        db.upsert_node(f"file:{fid}", kind, Path(filename).name, {"file_id": fid, "site": site, "kind": kind,
                                                                   "sensitivity": sensitivity})
        events.audit(AGENTS[agent], "stored original", Path(filename).name, sha256=sha[:12], kind=kind)
        events.publish("file.status", f"{Path(filename).name}: {kind.replace('_', ' ')}", agent=agent,
                       file_id=fid, filename=Path(filename).name, kind=kind, status=status, sensitivity=sensitivity)
        if status == "quarantined":
            _say(agent, f"{Path(filename).name} looks like it contains personal information; "
                        "original locked, agents will only see a redacted copy", file_id=fid)
        ids.append(fid)
        _pace(0.5)
    return ids


# --- extraction -------------------------------------------------------------

def _file(fid: str) -> dict:
    return db.one("SELECT * FROM files WHERE id = ?", [fid])


def extraction(file_ids: list[str]) -> None:
    agent = "extraction"
    files = [_file(f) for f in file_ids]
    _say(agent, "Choosing a tool for each file: cell counter, note reader, table reader, plate-map reader, plot matcher")
    _pace()
    tables = [f["filename"] for f in files if f["kind"] == "table"]
    for f in files:
        extracted: dict = {}
        path = Path(f["path"])
        if f["kind"] == "cell_image":
            res = count_cells(path)
            extracted = {k: v for k, v in res.items() if k != "centroids"}
            extracted["centroids"] = res["centroids"]
            msg = f"{f['filename']}: counted {res['cell_count']} cells"
        elif f["kind"] == "note":
            text = decode_text(path.read_bytes()) or ""
            safe_text = ontology.redact(text) if f["sensitivity"] != "internal" else text
            extracted = parse_note(safe_text, ontology.vocabulary, ontology.protocol_fields)
            extracted["text"] = safe_text
            got = [k for k in ("cell_line", "treatment", "dose", "incubation", "date", "conditions") if k in extracted]
            msg = f"{f['filename']}: read {len(got)} fields ({', '.join(got)})"
        elif f["kind"] == "table":
            raw = path.read_bytes()
            if f["sensitivity"] != "internal":
                raw = ontology.redact(decode_text(raw) or "").encode()
            rows = read_table(raw)
            extracted = {"rows": rows, "columns": list(rows[0].keys()) if rows else []}
            msg = f"{f['filename']}: {len(rows)} rows"
            portal = cohort.read_portal(f["filename"], rows) if cohort.configured() else None
            if portal:  # a source the cohort builder knows: IDs reduced to one subject number, wording normalised
                extracted["portal"] = portal
                msg += f", read as the {portal['label'].lower()} ({len(portal['unmatched'])} IDs to check)"
        elif f["kind"] == "registered":
            raw = path.read_bytes()
            fmt = recognise(f["filename"], raw)
            extracted = describe(fmt, raw, f["filename"]) if fmt else {"family": "unknown", "analysed": False}
            if extracted.get("family") == "dicom":
                msg = (f"{f['filename']}: DICOM scan; header fields that identify a person were found, so it is locked"
                       if extracted["identifying_fields"] else f"{f['filename']}: DICOM scan, header has no identifying fields")
            elif extracted.get("family") == "bids_sidecar" and extracted.get("checked"):
                gap = extracted["missing"]
                msg = f"{f['filename']}: {extracted['modality']} scan settings, " + (f"{len(gap)} missing" if gap else "all present")
            else:
                msg = f"{f['filename']}: {extracted.get('label', 'recognised file')}, recognised but not analysed"
        elif f["kind"] == "plate_map":
            plate = read_plate_map(path.read_bytes(), ontology.vocabulary)
            if f["sensitivity"] != "internal":
                plate = ontology.redact_obj(plate)
            extracted = plate
            msg = f"{f['filename']}: {len(plate['wells'])} wells read"
        elif f["kind"] == "plot":
            match = plot_table_name(f["filename"], tables)
            extracted = {"table": match}
            msg = f"{f['filename']}: drawn from {match}" if match else f"{f['filename']}: no source table found"
        else:
            msg = f"{f['filename']}: unknown format, kept for a person to review"
        db.execute("UPDATE files SET extracted = ?, status = CASE WHEN status = 'quarantined' THEN status "
                   "ELSE 'extracted' END WHERE id = ?", [db.dumps(extracted), f["id"]])
        events.audit(AGENTS[agent], "extracted", f["filename"], kind=f["kind"], summary=msg)
        events.publish("file.status", msg, agent=agent, file_id=f["id"], filename=f["filename"],
                       kind=f["kind"], status="extracted", summary=msg)
        _pace(0.6)


# --- linking ----------------------------------------------------------------

def _condition_for_image(filename: str, table_rows: list[dict],
                         plate: dict[str, dict] | None = None) -> tuple[str | None, int | None, str | None]:
    stem = Path(filename).stem
    for r in table_rows:
        if str(r.get("well")) == stem:
            res = ontology.resolve("conditions", str(r.get("condition", "")))
            return res.canonical, int(r.get("replicate") or 0) or None, str(r.get("condition"))
    pw = (plate or {}).get(well_of(stem) or "")
    if pw and pw.get("condition"):  # the plate map says what was in this well
        rep = re.search(r"(\d+)$", stem)
        return pw["condition"], int(rep.group(1)) if rep else None, pw["text"]
    low = stem.lower()
    cond = "control" if re.search(r"ctrl|control|veh", low) else "treated" if re.search(r"tx|treat", low) else None
    rep = re.search(r"(\d+)$", stem)
    return cond, int(rep.group(1)) if rep else None, None


def _link_collection(batch_id: str, site: str, files: list[dict]) -> str:
    """Files that carry no experiment (portal exports, scans, sidecars) are kept together as a collection
    from one site, so they are findable and traceable without pretending an experiment exists."""
    agent = "linking"
    code = f"COL-{site}-{batch_id[-6:]}"
    _say(agent, f"No notes or cell pictures in this upload, so the {len(files)} files are kept as collection {code}")
    _pace()
    cid = f"collection:{code}"
    db.upsert_node(cid, "collection", f"Files from Site {site} ({code})",
                   {"code": code, "site": site, "batch_id": batch_id, "files": len(files)})
    db.upsert_node(f"site:{site}", "site", f"Site {site}", {"site": site})
    _link(cid, f"site:{site}", "collected_at", created_by=AGENTS[agent])
    for f in files:
        _link(cid, f"file:{f['id']}", "contains_file", created_by=AGENTS[agent])
        for rec in ((f["extracted"] or {}).get("portal") or {}).get("records", []):
            if rec["subject"]:  # one node per person, however many sources name them
                sid = f"subject:{rec['subject']}"
                db.upsert_node(sid, "subject", f"Subject {rec['subject']}", {"subject": rec["subject"]})
                _link(sid, f"file:{f['id']}", "appears_in", created_by=AGENTS[agent])
    events.publish("graph.update", f"Collection {code} is in the knowledge graph", agent=agent, collection=code)
    events.audit(AGENTS[agent], "linked collection", code, files=len(files))
    return code


def linking(batch_id: str, site: str, file_ids: list[str]) -> str:
    agent = "linking"
    files = [_file(f) for f in file_ids]
    note = next((f for f in files if f["kind"] == "note"), None)
    if note is None and not any(f["kind"] == "cell_image" for f in files):
        return _link_collection(batch_id, site, files)
    facts = (note or {}).get("extracted") or {}
    date = facts.get("date") or time.strftime("%Y-%m-%d")
    code = facts.get("experiment_code") or f"EXP-{site}-{date[5:7]}{date[8:10]}"
    clash = db.one("SELECT props FROM nodes WHERE id = ?", [f"exp:{code}"])
    if clash and clash["props"].get("site") != site:
        # A note cannot take over another site's experiment: keep both records and ask a person.
        from .review import raise_flag
        wanted, code = code, f"{code}-{site}"
        raise_flag(kind="ontology", rule="relationships", severity="warning", agent=agent,
                   title=f"Experiment code {wanted} already belongs to another site",
                   detail=f"The notes from Site {site} use {wanted}, which is Site {clash['props'].get('site')}'s record. "
                          f"A separate record {code} was created; nothing of the other site's was changed.",
                   target=f"exp:{wanted}", proposal={"action": "none", "summary": "No change made; confirm the experiment code"})
    exp_id = f"exp:{code}"
    _say(agent, f"Building experiment record {code}")
    _pace()

    cell = ontology.resolve("cell_lines", facts.get("cell_line"))
    tx = ontology.resolve("treatments", facts.get("treatment"))
    dose = ontology.quantity("dose", facts.get("dose"))
    inc = ontology.quantity("incubation", facts.get("incubation"))
    conds = ontology.resolve_conditions(facts.get("conditions"))

    props = {
        "code": code, "site": site, "date": date, "scientist": facts.get("scientist"),
        "cell_line_raw": cell.raw, "cell_line": cell.canonical, "cell_line_status": "pending" if cell.is_alias and cell.raw != cell.canonical else "ok",
        "treatment_raw": tx.raw, "treatment": tx.canonical,
        "dose_raw": dose.raw, "dose_value": dose.canonical_value, "dose_unit": dose.canonical_unit,
        "dose_status": "pending" if dose.converted else "ok",
        "incubation_h": inc.canonical_value,
        "conditions": [c.canonical for c in conds if c.canonical],
        "mentions_pending_images": facts.get("mentions_pending_images", False),
        "batch_id": batch_id,
    }
    if facts.get("protocol"):  # protocol details with the note line each came from ("protocol memory")
        props["protocol"] = {"source_file": note["filename"], "fields": facts["protocol"]}
    plate_file = next((f for f in files if f["kind"] == "plate_map"), None)
    plate = {w["well"]: w for w in ((plate_file or {}).get("extracted") or {}).get("wells", [])}
    if plate_file:
        props["plate_map"] = {"file": plate_file["filename"], "wells": len(plate)}
    db.upsert_node(exp_id, "experiment", code, props)
    db.upsert_node(f"site:{site}", "site", f"Site {site}", {"site": site})
    _link(exp_id, f"site:{site}", "ran_at", created_by=AGENTS[agent])
    if cell.canonical:
        db.upsert_node(f"cell:{cell.canonical}", "cell_line", cell.canonical, {})
        _link(exp_id, f"cell:{cell.canonical}", "uses_cell_line", created_by=AGENTS[agent])
    if tx.canonical:
        db.upsert_node(f"tx:{tx.canonical}", "treatment", tx.canonical, {})
        _link(exp_id, f"tx:{tx.canonical}", "uses_treatment", created_by=AGENTS[agent])
    for c in conds:
        if c.canonical:
            cid = f"cond:{code}:{c.canonical}"
            db.upsert_node(cid, "condition", f"{c.canonical} ({code})", {"condition": c.canonical, "experiment": code})
            _link(exp_id, cid, "has_condition", created_by=AGENTS[agent])
    events.publish("graph.update", f"Linked {code} to Site {site}, {cell.canonical}, {tx.canonical}", agent=agent)
    _pace(0.6)

    table = next((f for f in files if f["kind"] == "table"), None)
    rows = (table or {}).get("extracted", {}).get("rows", []) if table else []
    for f in files:
        fnode = f"file:{f['id']}"
        if f["kind"] == "cell_image":
            cond, rep, raw_cond = _condition_for_image(f["filename"], rows, plate)
            ex = f["extracted"] or {}
            if cond:
                cid = f"cond:{code}:{cond}"
                db.upsert_node(cid, "condition", f"{cond} ({code})", {"condition": cond, "experiment": code})
                _link(exp_id, cid, "has_condition", created_by=AGENTS[agent])
                _link(cid, fnode, "has_image", created_by=AGENTS[agent])
            else:
                _link(exp_id, fnode, "has_file", created_by=AGENTS[agent])
            db.upsert_node(fnode, "cell_image", f["filename"], {"condition": cond, "replicate": rep,
                                                                "cell_count": ex.get("cell_count")})
            db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       [db.new_id("m"), code, cond, rep, f["filename"], "cell_count", ex.get("cell_count"),
                        "cells/field", "image_count", None, "ok", time.time()])
        else:
            _link(exp_id, fnode, "has_file", created_by=AGENTS[agent])
        if f["kind"] == "plot":
            tname = (f["extracted"] or {}).get("table")
            tfile = next((t for t in files if t["filename"] == tname), None)
            if tfile:
                _link(fnode, f"file:{tfile['id']}", "plot_of", created_by=AGENTS[agent])
        if f["kind"] == "table":
            for r in rows:
                cond = ontology.resolve("conditions", str(r.get("condition", ""))).canonical
                db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           [db.new_id("m"), code, cond, int(r.get("replicate") or 0), f"{r.get('well')}.png",
                            "cell_count", float(r.get("cells_per_field") or 0), "cells/field", "reported_table",
                            None, "ok", time.time()])
    events.publish("graph.update", f"Attached {len(files)} files to {code}", agent=agent)
    _pace(0.6)

    # Cross-site match: same protocol elsewhere?
    for other in db.query("SELECT * FROM nodes WHERE type = 'experiment' AND id <> ?", [exp_id]):
        o = other["props"]
        same = (o.get("cell_line") == props["cell_line"] and o.get("treatment") == props["treatment"]
                and o.get("dose_value") == props["dose_value"] and o.get("incubation_h") == props["incubation_h"])
        if same and o.get("site") != site:
            _link(exp_id, other["id"], "same_protocol_as", status="proposed", created_by=AGENTS[agent])
            reason = (f"Same cell line ({props['cell_line']}), treatment ({props['treatment']}), "
                      f"dose ({props['dose_value']} {props['dose_unit']}) and incubation ({props['incubation_h']:g} h)")
            from .review import raise_flag
            raise_flag(kind="link_proposal", rule="same_protocol_as", severity="info", agent=agent,
                       title=f"{code} looks like the same protocol as {o['code']}",
                       detail=reason + ". Linking lets the two sites be compared directly.",
                       target=exp_id, proposal={"action": "link_experiments", "src": exp_id, "dst": other["id"],
                                                "summary": f"Link {code} to {o['code']} as the same protocol"})
            _say(agent, f"Proposed a cross-site link: {code} and {o['code']} (needs approval)")
    events.publish("graph.update", f"{code} is in the knowledge graph", agent=agent, experiment=code)
    events.audit(AGENTS[agent], "linked experiment", code, files=len(files))
    return code


# --- quality ------------------------------------------------------------------

def quality(code: str, file_ids: list[str]) -> None:
    from .review import raise_flag

    agent = "quality"
    exp_id = f"exp:{code}"
    files = [_file(f) for f in file_ids]
    row = db.one("SELECT * FROM nodes WHERE id = ?", [exp_id])
    if row is None:  # a collection of files: only the file-level checks apply
        _say(agent, f"Checking the files in {code}")
        _pace()
        found = _file_flags(agent, files)
        _say(agent, f"Done: {found} item{'s' if found != 1 else ''} need a person's review" if found
             else f"Done: {code} passed every check")
        return
    exp = row["props"]
    _say(agent, f"Checking {code} against the ontology's rules")
    _pace()
    found = 0

    if exp.get("cell_line_status") == "pending":
        found += 1
        raise_flag(kind="alias", rule="names_are_canonical", severity="info", agent=agent,
                   title=f"Cell line written as \"{exp['cell_line_raw']}\"",
                   detail=f"\"{exp['cell_line_raw']}\" is a known alias of {exp['cell_line']}. "
                          "Records use the canonical name so sites can be compared.",
                   target=exp_id, proposal={"action": "apply_correction", "field": "cell_line",
                                            "from": exp["cell_line_raw"], "to": exp["cell_line"],
                                            "summary": f"Record as {exp['cell_line']} (keep the original text)"})
        _pace(0.5)

    if exp.get("dose_status") == "pending":
        found += 1
        raise_flag(kind="unit", rule="units_are_canonical", severity="info", agent=agent,
                   title=f"Dose recorded as {exp['dose_raw']}",
                   detail=f"Other sites record dose in {exp['dose_unit']}. {exp['dose_raw']} is "
                          f"{exp['dose_value']:g} {exp['dose_unit']}" + (" (1 µM = 1000 nM)." if "M" in str(exp['dose_unit']) else "."),
                   target=exp_id, proposal={"action": "apply_correction", "field": "dose",
                                            "from": exp["dose_raw"], "to": f"{exp['dose_value']:g} {exp['dose_unit']}",
                                            "summary": f"Convert to {exp['dose_value']:g} {exp['dose_unit']}"})
        _pace(0.5)

    # Rule: the ontology's required fields are present on the experiment record.
    missing = ontology.missing_required("Experiment", exp)
    if missing:
        found += 1
        raise_flag(kind="missing_field", rule="entities.required", severity="warning", agent=agent,
                   title=f"{code} is missing: {', '.join(missing)}",
                   detail=f"The ontology requires {', '.join(missing)} on every experiment, and the notes did not give "
                          "a usable value. Nothing was guessed.",
                   target=exp_id, proposal={"action": "apply_correction", "field": "required_fields",
                                            "summary": f"Ask Site {exp['site']} for {', '.join(missing)}"})
        _pace(0.5)

    # Rule: every condition named in the notes has at least one image.
    for cond in exp.get("conditions", []):
        cid = f"cond:{code}:{cond}"
        n = db.one("SELECT count(*) AS n FROM edges WHERE src = ? AND rel = 'has_image'", [cid])["n"]
        if n == 0:
            found += 1
            pending = " The notes say they will follow." if exp.get("mentions_pending_images") else ""
            raise_flag(kind="missing_images", rule="every_condition_has_images", severity="warning", agent=agent,
                       title=f"The {cond} condition has no images",
                       detail=f"The notes for {code} name a {cond} condition, but no {cond} images were uploaded."
                              f"{pending} Without them, treated results can't be compared within this site.",
                       target=cid, proposal={"action": "apply_correction", "field": "pending_images",
                                             "summary": f"Mark {cond} images as pending and ask Site {exp['site']} for them"})
            _pace(0.5)

    # Rule: a count reported in a table should match what the image shows.
    tol = ontology.rules.get("reported_matches_measured", {}).get("tolerance_pct", 20)
    measured = {m["source_file"]: m for m in db.query(
        "SELECT * FROM measurements WHERE experiment = ? AND method = 'image_count'", [code])}
    for rep in db.query("SELECT * FROM measurements WHERE experiment = ? AND method = 'reported_table'", [code]):
        img = measured.get(rep["source_file"])
        if not img or not img["value"]:
            continue
        diff = (rep["value"] - img["value"]) / img["value"] * 100
        if abs(diff) > tol:
            found += 1
            raise_flag(kind="discrepancy", rule="reported_matches_measured", severity="warning", agent=agent,
                       title=f"{rep['source_file']}: table says {rep['value']:g}, image shows {img['value']:g}",
                       detail=f"The reported count is {diff:+.0f}% off the count measured from the image "
                              f"(tolerance {tol}%). One of them is wrong.",
                       target=f"file:{next((f['id'] for f in files if f['filename'] == rep['source_file']), '')}",
                       proposal={"action": "apply_correction", "field": "cell_count", "measurement": rep["id"],
                                 "from": rep["value"], "to": img["value"],
                                 "summary": "Use the image count; mark the table value as disputed"})
            _pace(0.5)

    # Rule: every well the plate map names has a picture.
    plate_file = next((f for f in files if f["kind"] == "plate_map"), None)
    if plate_file:
        imaged = {well_of(Path(f["filename"]).stem) for f in files if f["kind"] == "cell_image"}
        absent = [w["well"] for w in (plate_file["extracted"] or {}).get("wells", [])
                  if w.get("condition") and not w.get("blank") and w["well"] not in imaged]
        if absent:
            found += 1
            raise_flag(kind="missing_images", rule="every_plate_well_has_images", severity="warning", agent=agent,
                       title=f"{len(absent)} mapped well{'s' if len(absent) != 1 else ''} have no pictures: "
                             + ", ".join(absent[:6]) + ("..." if len(absent) > 6 else ""),
                       detail=f"The plate map ({plate_file['filename']}) puts samples in {', '.join(absent)}, but no "
                              "pictures of those wells were uploaded. Nothing was assumed about what they would show.",
                       target=exp_id, proposal={"action": "apply_correction", "field": "pending_images",
                                                "summary": f"Mark those wells as pending and ask Site {exp['site']} for the pictures"})
            _pace(0.5)

    # Rule: the control wells must separate signal from background (Z-prime).
    aq = ontology.assay_quality
    if aq:
        pos_c, neg_c = aq.get("positive_condition"), aq.get("negative_condition")
        counts = {c: [m["value"] for m in db.query(
            "SELECT value FROM measurements WHERE experiment = ? AND method = 'image_count' AND condition = ?", [code, c])
            if m["value"] is not None] for c in (pos_c, neg_c)}
        if len(counts[pos_c]) >= 2 and len(counts[neg_c]) >= 2:
            mp, mn = float(np.mean(counts[pos_c])), float(np.mean(counts[neg_c]))
            sp, sn = float(np.std(counts[pos_c], ddof=1)), float(np.std(counts[neg_c], ddof=1))
            z = 1 - 3 * (sp + sn) / abs(mp - mn) if mp != mn else float("-inf")
            if z < aq.get("zprime_min", 0.5):
                found += 1
                zt = f"{z:.2f}" if z != float("-inf") else "far below 0"
                raise_flag(kind="control_quality", rule="control_wells_pass_zprime", severity="warning", agent=agent,
                           title=f"Control wells can't separate signal from background (Z-prime {zt})",
                           detail=f"Seeded controls average {mp:.0f} cells (SD {sp:.1f}, n={len(counts[pos_c])}); unseeded "
                                  f"controls average {mn:.0f} (SD {sn:.1f}, n={len(counts[neg_c])}); the gap between the two averages is {mp - mn:.0f} cells. A plate needs a "
                                  f"Z-prime of at least {aq.get('zprime_min', 0.5):g} before its treated results are trusted.",
                           target=exp_id, proposal={"action": "apply_correction", "field": "plate_quality",
                                                    "summary": f"Mark this plate's results as unreliable and ask Site {exp['site']} to repeat the controls"})
                _pace(0.5)

    found += _file_flags(agent, files)

    _say(agent, f"Done: {found} item{'s' if found != 1 else ''} need a person's review" if found
         else f"Done: {code} passed every check")


def _file_flags(agent: str, files: list[dict]) -> int:
    """Checks that belong to a single file: locked files, and scan settings missing from a BIDS sidecar."""
    from .review import raise_flag

    found = 0
    for f in files:
        ex = f["extracted"] or {}
        if f["status"] == "quarantined":
            found += 1
            if ex.get("identifying_fields"):  # a DICOM header: names of the fields only, never their values
                names = ["DICOM header fields: " + ", ".join(ex["identifying_fields"])]
                tail = "The original is locked and is not served; only its field names are shown."
            else:
                hits = ontology.scan(f["filename"] + "\n" + (decode_text(Path(f["path"]).read_bytes()) or ""))
                names = sorted({h.pattern.replace("_", " ") for h in hits}) or ["content that could not be scanned"]
                tail = "The original is locked; agents only see a redacted copy."
            raise_flag(kind="sensitive", rule="sensitivity", severity="critical", agent=agent,
                       title=f"Possible personal information in {f['filename']}",
                       detail=f"Found: {', '.join(names)}. {tail}",
                       target=f"file:{f['id']}",
                       proposal={"action": "redact_sensitive", "file_id": f["id"],
                                 "summary": "Keep the original locked and use the redacted copy"})
            _pace(0.5)
        portal = ex.get("portal")
        if portal:
            known = {n["props"].get("subject") for n in db.query("SELECT props FROM nodes WHERE type = 'subject'")}
            known |= {r["subject"] for r in portal["records"] if r["subject"]}
            for rec in portal["records"]:
                if rec["subject"]:
                    continue
                found += 1
                cand = cohort.guess_id(rec["raw_id"], known)
                raise_flag(kind="id_match", rule="ids_match_a_subject", severity="warning", agent=agent,
                           title=f"ID '{rec['raw_id']}' in {f['filename']} does not fit its system's style",
                           detail=(f"The {portal['label'].lower()} writes IDs differently from this row (row {rec['row']}). "
                                   + (f"Its digits point to subject {cand}, which exists. " if cand else "No single existing subject matches it. ")
                                   + "Until a person decides, this row is not counted in any cohort."),
                           target=f"file:{f['id']}",
                           proposal=({"action": "match_subject", "filename": f["filename"], "file_id": f["id"],
                                      "raw_id": rec["raw_id"], "subject": cand,
                                      "summary": f"Treat '{rec['raw_id']}' as subject {cand}"} if cand else
                                     {"action": "none", "summary": "Ask the source to correct this ID"}))
                _pace(0.3)
            undeclared = [r["subject"] or r["raw_id"] for r in portal["records"]
                          if r["fields"].get("diagnosis") not in (None, "none") and r["fields"].get("basis") is None]
            if undeclared:
                found += 1
                raise_flag(kind="phenotype", rule="diagnosis_basis_declared", severity="info", agent=agent,
                           title=f"{len(undeclared)} diagnoses in {f['filename']} do not say how they were made",
                           detail=("These rows give a diagnosis but not whether it was clinical or confirmed at autopsy: "
                                   + ", ".join(undeclared[:8]) + (", ..." if len(undeclared) > 8 else "")
                                   + ". They are left out of any cohort that asks for a specific basis."),
                           target=f"file:{f['id']}",
                           proposal={"action": "none", "summary": "Ask the source how these diagnoses were made"})
        if ex.get("family") == "bids_sidecar" and ex.get("missing"):
            found += 1
            raise_flag(kind="format_check", rule="bids_sidecar_complete", severity="warning", agent=agent,
                       title=f"{f['filename']}: {len(ex['missing'])} scan setting{'s' if len(ex['missing']) != 1 else ''} missing",
                       detail=f"A {ex['modality']} scan's sidecar should state {', '.join(ex['required'])}. "
                              f"Missing: {', '.join(ex['missing'])}. Later analysis (for example uptake ratios) depends on them; "
                              "nothing was filled in.",
                       target=f"file:{f['id']}",
                       proposal={"action": "apply_correction", "field": "scan_settings",
                                 "summary": "Ask the imaging site for the missing scan settings"})
            _pace(0.5)
        if ex.get("family") == "nifti" and ex.get("problems"):
            found += 1
            raise_flag(kind="format_check", rule="nifti_header_sane", severity="warning", agent=agent,
                       title=f"{f['filename']}: the image header looks wrong",
                       detail="Header problems: " + "; ".join(ex["problems"]) + ". Measurements taken from this image (volumes, "
                              "uptake ratios) would be wrong or flipped; nothing was changed.",
                       target=f"file:{f['id']}",
                       proposal={"action": "apply_correction", "field": "image_header",
                                 "summary": "Ask the imaging site to re-export the image with a correct header"})
            _pace(0.5)
        if ex.get("name_problem"):
            found += 1
            raise_flag(kind="format_check", rule="bids_filename", severity="info", agent=agent,
                       title=f"{f['filename']} is not named the way BIDS expects",
                       detail=f"For {ex.get('label', 'this file')}: {ex['name_problem']}. Tools that read BIDS folders will skip "
                              "or mis-file it; nothing was renamed.",
                       target=f"file:{f['id']}",
                       proposal={"action": "none", "summary": "Ask the imaging site to rename the file"})
            _pace(0.3)
    for bad in formats.series_problems(files):  # a whole batch at once: slices of one series must agree
        found += 1
        what = {"rows": "image height", "columns": "image width", "pixel_spacing": "pixel spacing", "orientation": "orientation"}
        kinds = ", ".join(what.get(k, k) for k in bad["differing"])
        raise_flag(kind="format_check", rule="dicom_series_consistent", severity="warning", agent=agent,
                   title=f"A scan series does not hang together ({kinds} differ)",
                   detail=f"{bad['count']} slices share one series but disagree on {kinds}. Different from the rest: "
                          + ", ".join(bad["odd"]) + ". Stacking them into a volume would distort it; nothing was changed.",
                   target=f"file:{next(f['id'] for f in files if f['filename'] == bad['odd'][0])}",
                   proposal={"action": "apply_correction", "field": "series",
                             "summary": "Ask the imaging site to re-send the series"})
        _pace(0.5)
    return found


def ingest_folder(site: str, folder: Path, actor: str = "system", wait: bool = True, local: bool = False) -> str:
    files = [(p.name, p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith("_")]
    return start_batch(site, files, actor=actor, wait=wait, local=local)
