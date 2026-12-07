"""Cohort building across sources that name the same person differently.

Three kinds of source (a clinical and biomarker export, a biospecimen list, an imaging archive) each write a
subject's ID in their own style. This module reads each source's rows, reduces every ID to one canonical
subject number using the patterns in the ontology, and answers "who matches these criteria?" with:

  * the members, each field traced to the source file and row it came from
  * the people left out and the first reason each was left out
  * a manifest (CSV and Parquet) and a small script that rebuilds the cohort from copies of the sources

Nothing is guessed. An ID that does not fit its system's style is proposed to a person; until a person
approves it, that subject is left out and the answer says so. A source that needs a data-use agreement the
requester does not hold is not read, and the answer says that too.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import time
from pathlib import Path

from . import auth, db, events
from .config import settings
from .ontology import ontology

FIELD_LABELS = {"tau_pet": "a tau-PET scan", "mri": "a T1 MRI", "csf_proteomics": "CSF proteomics",
                "ipsc_line": "an iPSC line"}
TRUE = {"y", "yes", "true", "1"}


def _cfg() -> dict:
    return ontology.portals or {}


def configured() -> bool:
    return bool(_cfg().get("sources"))


def source_for(filename: str) -> tuple[str, dict] | None:
    for name, spec in (_cfg().get("sources") or {}).items():
        if re.match(spec["file_pattern"], filename, re.I):
            return name, spec
    return None


def canonical_id(spec: dict, raw: str) -> str | None:
    # re.ASCII: `\d` must not match fullwidth or other-script digits ("sub-０６５１"), which look like a real ID but are a different string
    m = re.match(spec["id_pattern"], (raw or "").strip(), re.ASCII)
    return m.group(1) if m else None


def guess_id(raw: str, known: set[str]) -> str | None:
    """A single plausible subject for an ID that does not fit: its digits, padded to 4. None if not exactly one."""
    digits = re.findall(r"\d+", raw or "", re.ASCII)
    if len(digits) != 1:
        return None
    cand = digits[0].zfill(4)
    return cand if cand in known else None


def _resolve_alias(table: dict, text: str) -> str | None:
    """The canonical name whose longest alias appears in the text (whole words, case-insensitive)."""
    best, best_len = None, 0
    for canon, spec in table.items():
        for name in [canon, *(spec or {}).get("aliases", [])]:
            if len(name) > best_len and re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.I):
                best, best_len = canon, len(name)
    return best


def resolve_diagnosis(label: str, basis_text: str = "") -> tuple[str | None, str | None]:
    """(diagnosis, basis) from messy wording. Basis comes from its own column, or from words in the label."""
    base = re.sub(r"\([^)]*\)", " ", label or "")
    dx = _resolve_alias(_cfg().get("diagnoses", {}), base) or _resolve_alias(_cfg().get("diagnoses", {}), label or "")
    basis = _resolve_alias(_cfg().get("diagnosis_basis", {}), basis_text or "") or \
        _resolve_alias(_cfg().get("diagnosis_basis", {}), re.sub(r"[^\w\s]", " ", label or ""))
    if dx == "none":
        basis = basis or "none"
    return dx, basis


def _truthy(v) -> bool | None:
    s = str(v).strip().lower()
    if s == "":
        return None
    return s in TRUE


def read_portal(filename: str, rows: list[dict]) -> dict | None:
    """Normalise one source's rows. Stored with the file so every later answer can cite file and row."""
    hit = source_for(filename)
    if not hit:
        return None
    name, spec = hit
    records, unmatched = [], []
    for i, r in enumerate(rows, start=1):
        raw = str(r.get(spec["id_column"], "")).strip()
        subject = canonical_id(spec, raw)
        fields: dict = {}
        for field, col in spec["fields"].items():
            v = r.get(col, "")
            if field == "diagnosis":
                dx, basis = resolve_diagnosis(str(v), str(r.get(spec["fields"].get("basis", ""), "")))
                fields["diagnosis"], fields["basis"] = dx, basis
            elif field == "basis":
                continue
            elif field in FIELD_LABELS:
                fields[field] = _truthy(v)
            else:
                fields[field] = v if v != "" else None
        records.append({"row": i, "raw_id": raw, "subject": subject, "fields": fields})
        if subject is None:
            unmatched.append(raw)
    return {"source": name, "label": spec["label"], "access_group": spec.get("access_group"),
            "records": records, "unmatched": unmatched}


# --- building a cohort -------------------------------------------------------------------

def _groups(person: str) -> list[str]:
    """Agreements on record for a person. Fail closed: a name not listed holds none (matched the way four-eyes
    matches names, so case, titles and lookalike letters do not matter)."""
    key = auth.identity_key(person)
    for name, groups in (_cfg().get("people", {}) or {}).items():
        if key and auth.identity_key(name) == key:
            return list(groups or [])
    return []


def _sources() -> dict[str, dict]:
    """The newest stored file for each source system, with its normalised records."""
    out: dict[str, dict] = {}
    for f in db.query("SELECT * FROM files WHERE kind = 'table' AND status <> 'quarantined' ORDER BY uploaded_at"):
        portal = (f["extracted"] or {}).get("portal")
        if portal:
            out[portal["source"]] = {"file": f, "portal": portal}
    return out


def _approved_ids() -> dict[tuple[str, str], str]:
    """(source file, raw ID) -> subject, for matches a person approved."""
    out = {}
    for fl in db.query("SELECT proposal FROM flags WHERE kind = 'id_match' AND status = 'approved'"):
        p = fl["proposal"] or {}
        if p.get("subject") and p.get("raw_id"):
            out[(p["filename"], p["raw_id"])] = p["subject"]
    return out


def build_cohort(diagnosis: str = "PSP", basis: str = "any", require: str = "", requested_by: str = "scientist") -> dict:
    if not configured():
        return {"answer": "This lab has no cohort sources set up.", "data": {}, "sources": []}
    dx_names = _cfg().get("diagnoses", {})
    dx = _resolve_alias(dx_names, diagnosis)
    if not dx:
        return {"answer": f"'{diagnosis}' is not a diagnosis the lab's rulebook knows. Known: {', '.join(dx_names)}.",
                "data": {}, "sources": []}
    if basis not in ("any", *(_cfg().get("diagnosis_basis", {}))):
        return {"answer": f"Basis must be one of: any, {', '.join(_cfg().get('diagnosis_basis', {}))}.", "data": {}, "sources": []}
    needs = [x.strip() for x in re.split(r"[,\s]+", require) if x.strip()]
    bad = [x for x in needs if x not in FIELD_LABELS]
    if bad:
        return {"answer": f"I can require: {', '.join(FIELD_LABELS)}. Not {', '.join(bad)}.", "data": {}, "sources": []}

    have, groups = _sources(), _groups(requested_by)
    approved = _approved_ids()
    by_field = {}  # which source supplies which field
    for sname, spec in _cfg()["sources"].items():
        for field in spec["fields"]:
            by_field[field] = sname
    wanted = {by_field["diagnosis"], *(by_field[n] for n in needs)}
    denied = [s for s in wanted if s in have and have[s]["portal"].get("access_group") and have[s]["portal"]["access_group"] not in groups]
    missing = [s for s in wanted if s not in have]
    if denied or missing:
        parts = []
        for s in denied:
            parts.append(f"{have[s]['portal']['label']} needs the {have[s]['portal']['access_group']} data-use agreement, "
                         f"which is not on record for {requested_by}; it was not read")
        for s in missing:
            parts.append(f"{_cfg()['sources'][s]['label']} has not been uploaded yet")
        return {"answer": "I can't build this cohort: " + "; ".join(parts) + ".",
                "data": {}, "sources": []}  # no data without sources: nothing was read, so nothing is cited

    merged: dict[str, dict] = {}  # subject -> field -> (value, source file, row)
    unresolved: list[dict] = []
    for sname in sorted(wanted):
        src = have[sname]
        fname = src["file"]["filename"]
        for rec in src["portal"]["records"]:
            sub = rec["subject"] or approved.get((fname, rec["raw_id"]))
            if sub is None:
                unresolved.append({"file": fname, "row": rec["row"], "raw_id": rec["raw_id"]})
                continue
            m = merged.setdefault(sub, {"_in": set()})
            m["_in"].add(sname)
            for k, v in rec["fields"].items():
                m[k] = (v, fname, rec["row"])

    members, left_out = [], {}
    for sub in sorted(merged):
        m = merged[sub]
        reason = None
        d = m.get("diagnosis", (None,))[0]
        b = m.get("basis", (None,))[0]
        if d != dx:
            reason = "different diagnosis" if d else "no diagnosis on record"
        elif basis != "any" and b is None:
            reason = "diagnosis basis not stated"
        elif basis != "any" and b != basis:
            reason = f"diagnosis was {b}, not {basis}" if b else "diagnosis basis not stated"
        else:
            for n in needs:
                if by_field[n] not in m["_in"]:
                    reason = f"not in the {_cfg()['sources'][by_field[n]]['label'].lower()}"
                    break
                if not m.get(n, (None,))[0]:
                    reason = f"no {FIELD_LABELS[n]} on record"
                    break
        if reason:
            left_out.setdefault(reason, []).append(sub)
        else:
            members.append(sub)
    # a subject whose only gap is an unmatched ID in a required source is left out with that reason
    pending = [u for u in unresolved]
    result = {"criteria": {"diagnosis": dx, "basis": basis, "require": needs}, "members": members,
              "left_out": {k: sorted(v) for k, v in left_out.items()}, "unresolved": pending}
    cols = ["subject", "diagnosis", "dx_basis", "age", "sex", "ptau217", "nfl", "psprs", "pmi_h",
            "tau_pet", "mri", "csf_proteomics", "ipsc_line", "sources"]
    manifest = []
    for sub in members:
        m = merged[sub]
        def val(k, _m=m):
            v = _m.get(k, (None,))[0]
            return "" if v is None else ("yes" if v is True else "no" if v is False else v)
        cites = sorted({f"{v[1]}#row{v[2]}" for k, v in m.items() if k != "_in"})
        manifest.append({"subject": sub, "diagnosis": val("diagnosis"), "dx_basis": val("basis"), "age": val("age"),
                         "sex": val("sex"), "ptau217": val("ptau217"), "nfl": val("nfl"), "psprs": val("psprs"),
                         "pmi_h": val("pmi_h"), "tau_pet": val("tau_pet"), "mri": val("mri"),
                         "csf_proteomics": val("csf_proteomics"), "ipsc_line": val("ipsc_line"), "sources": "; ".join(cites)})
    used_files = sorted(have[s]["file"]["filename"] for s in wanted)
    ds = _publish(result, manifest, cols, have, used_files, approved, requested_by)
    return _answer(result, manifest, ds, used_files, requested_by)


def _publish(result: dict, manifest: list[dict], cols: list[str], have: dict, used_files: list[str],
             approved: dict, requested_by: str) -> dict:
    from .review import raise_flag

    ds_id = db.new_id("ds")
    folder = settings.derived_dir / f"cohort_{ds_id}"
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    with (folder / "manifest.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(manifest)
    import duckdb  # Parquet through the database we already ship: no extra dependency

    con = duckdb.connect()
    q = lambda p: str(p).replace("'", "''")  # our own paths, quoted for SQL
    con.execute(f"COPY (SELECT * FROM read_csv_auto('{q(folder / 'manifest.csv')}', all_varchar=true)) "
                f"TO '{q(folder / 'manifest.parquet')}' (FORMAT PARQUET)")
    con.close()
    config = {"criteria": result["criteria"], "sources": {}, "approved_ids": {}}
    for sname, src in have.items():
        fname = src["file"]["filename"]
        if fname in used_files:
            shutil.copyfile(src["file"]["path"], folder / "sources" / fname)
            spec = _cfg()["sources"][sname]
            config["sources"][fname] = {k: spec[k] for k in ("id_column", "id_pattern", "fields")}
    for (fname, raw), sub in approved.items():
        config["approved_ids"].setdefault(fname, {})[raw] = sub
    config["diagnoses"] = {k: (v or {}).get("aliases", []) for k, v in _cfg().get("diagnoses", {}).items()}
    config["diagnosis_basis"] = {k: (v or {}).get("aliases", []) for k, v in _cfg().get("diagnosis_basis", {}).items()}
    (folder / "reproduce.py").write_text(_SCRIPT.replace("__CONFIG__", json.dumps(config, indent=2, ensure_ascii=False)))
    summary = {**result, "rows": len(manifest), "files": ["manifest.csv", "manifest.parquet", "reproduce.py"],
               "sources_used": used_files}
    name = (f"Cohort: {result['criteria']['diagnosis']}"
            + (f", {result['criteria']['basis']}" if result["criteria"]["basis"] != "any" else "")
            + (f", with {', '.join(FIELD_LABELS[n] for n in result['criteria']['require'])}" if result["criteria"]["require"] else ""))
    db.execute("INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?)",
               [ds_id, name, "cohort", db.dumps(used_files), db.dumps(result["criteria"]), db.dumps(summary),
                "pending_review", f"Research assistant for {requested_by}", time.time()])
    node = f"dataset:{ds_id}"
    db.upsert_node(node, "dataset", name, {"dataset_id": ds_id, "status": "pending_review", "rows": len(manifest)})
    for fname in used_files:
        f = next(s["file"] for s in have.values() if s["file"]["filename"] == fname)
        db.add_edge(node, f"file:{f['id']}", "derived_from", created_by="Research assistant")
    events.publish("dataset.new", f"New cohort: {name}, {len(manifest)} subjects, linked to its sources", agent="research",
                   dataset_id=ds_id)
    events.publish("graph.update", "Cohort added to the map", agent="research")
    raise_flag(kind="publish_dataset", rule="approvals", severity="info", agent="research",
               title=f"Please review the cohort: {name}",
               detail=f"{len(manifest)} subjects, every field traced to its source row. Approve to share the manifest with the lab.",
               target=node, proposal={"action": "publish_derived_dataset", "dataset_id": ds_id,
                                      "requested_by": requested_by, "summary": "Publish this cohort manifest to the lab"})
    return {"id": ds_id, "name": name, "folder": str(folder)}


def _answer(result: dict, manifest: list[dict], ds: dict, used_files: list[str], requested_by: str) -> dict:
    crit = result["criteria"]
    lines = [f"**{ds['name']}**: {len(manifest)} subject{'s' if len(manifest) != 1 else ''} match "
             f"(criteria: {crit['diagnosis']}, basis {crit['basis']}"
             + (f", must have {', '.join(FIELD_LABELS[n] for n in crit['require'])}" if crit["require"] else "") + ")."]
    for r in manifest:
        extra = f", PMI {r['pmi_h']} h" if r["pmi_h"] != "" else ""
        lines.append(f"- Subject {r['subject']}: {r['diagnosis']} ({r['dx_basis'] or 'basis not stated'}), age {r['age']}{extra}"
                     f" [{r['sources']}]")
    if result["left_out"]:
        total = sum(len(v) for v in result["left_out"].values())
        lines.append(f"Left out: {total} in all (first reason each; copy this total, do not add the counts yourself):")
        for reason, subs in sorted(result["left_out"].items(), key=lambda kv: -len(kv[1])):
            lines.append(f"- {len(subs)}: {reason}")
    if result["unresolved"]:
        ids = ", ".join(f"'{u['raw_id']}' ({u['file']} row {u['row']})" for u in result["unresolved"][:5])
        lines.append(f"- {len(result['unresolved'])} ID{'s' if len(result['unresolved']) != 1 else ''} could not be matched to a subject "
                     f"and are not counted until a person decides: {ids}. They are in the review queue.")
    base = f"/api/cohorts/{ds['id']}"
    lines.append(f"Files: {base}/manifest.csv, {base}/manifest.parquet and {base}/reproduce.py (rebuilds this cohort from "
                 f"copies of the sources). The manifest waits for a second person's approval before it is shared. Dataset {ds['id']}.")
    return {"answer": "\n".join(lines), "data": {**result, "dataset_id": ds["id"], "manifest": manifest},
            "sources": sorted(set(used_files) | {ds["id"]})}


# A short, readable script. It uses only the standard library and the ID and wording rules recorded when the
# cohort was built, so a reviewer can run it and compare its output with manifest.csv.
_SCRIPT = '''#!/usr/bin/env python3
"""Rebuild this cohort from the copies of the source files in ./sources and compare it with manifest.csv.

Run:  python reproduce.py
The rules (ID patterns, diagnosis wording, IDs a person approved) are the data in CONFIG below.
"""
import csv, json, re, sys
from pathlib import Path

CONFIG = json.loads(r"""__CONFIG__""")
HERE = Path(__file__).parent
TRUE = {"y", "yes", "true", "1"}


def alias(table, text):
    best, best_len = None, 0
    for canon, names in table.items():
        for n in [canon, *names]:
            if len(n) > best_len and re.search(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", text, re.I):
                best, best_len = canon, len(n)
    return best


def diagnosis(label, basis_text):
    base = re.sub(r"\\([^)]*\\)", " ", label)
    dx = alias(CONFIG["diagnoses"], base) or alias(CONFIG["diagnoses"], label)
    basis = alias(CONFIG["diagnosis_basis"], basis_text) or alias(CONFIG["diagnosis_basis"], re.sub(r"[^\\w\\s]", " ", label))
    return dx, (basis or "none") if dx == "none" else basis


merged = {}
for fname, spec in CONFIG["sources"].items():
    for i, row in enumerate(csv.DictReader(open(HERE / "sources" / fname, newline="")), start=1):
        raw = row[spec["id_column"]].strip()
        m = re.match(spec["id_pattern"], raw)
        sub = m.group(1) if m else CONFIG["approved_ids"].get(fname, {}).get(raw)
        if sub is None:
            continue
        rec = merged.setdefault(sub, {"_in": set()})
        rec["_in"].add(fname)
        for field, col in spec["fields"].items():
            v = row.get(col, "")
            if field == "diagnosis":
                rec["diagnosis"], rec["basis"] = diagnosis(v, row.get(spec["fields"].get("basis", ""), ""))
            elif field != "basis":
                rec[field] = (v.strip().lower() in TRUE if v.strip() else None) if field in ("tau_pet", "mri", "csf_proteomics", "ipsc_line") else v

c = CONFIG["criteria"]
members = []
for sub in sorted(merged):
    r = merged[sub]
    if r.get("diagnosis") != c["diagnosis"]:
        continue
    if c["basis"] != "any" and r.get("basis") != c["basis"]:
        continue
    if all(r.get(n) for n in c["require"]):
        members.append(sub)

expected = [row["subject"] for row in csv.DictReader(open(HERE / "manifest.csv", newline=""))]
print(f"rebuilt {len(members)} subjects; manifest.csv has {len(expected)}")
if members != expected:
    sys.exit("MISMATCH: " + str(sorted(set(members) ^ set(expected))))
print("OK: the rebuilt cohort matches the manifest")
'''
