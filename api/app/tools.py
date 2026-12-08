"""Query tools: the only way agents read the data.

OpenClaw skills call these over HTTP; the in-app chat calls them directly. Each
returns a short markdown answer, the structured data behind it, and its sources,
so every number an agent says can be traced back to a record.
"""

from __future__ import annotations

import json
import re
import time
from statistics import mean
from typing import Any, Callable

from . import db, events, guard
from .ontology import ontology
from .review import raise_flag


def _experiments() -> list[dict]:
    rows = db.query("SELECT * FROM nodes WHERE type = 'experiment' ORDER BY created_at")
    return [r["props"] for r in rows]


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _pick(query: str | None) -> dict | None:
    """The experiment a query refers to, or None. Never falls back to 'the latest' for a code or a name
    that matches nothing: a wrong record with real sources is worse than no answer."""
    exps = _experiments()
    if not exps:
        return None
    if not query or not query.strip():
        return exps[-1]
    q = query.lower()
    code = re.search(r"exp-[a-z]-\d+", q)
    if code:
        return next((e for e in exps if e["code"].lower() == code.group(0)), None)
    m = re.search(r"site\s*([ab])\b", q)
    if m:
        matches = [e for e in exps if e["site"] == m.group(1).upper()]
        if matches:
            return matches[-1]
    if any(w in q for w in ("today", "latest", "new", "recent", "just")):
        return sorted(exps, key=lambda e: e["date"])[-1]
    qa = _alnum(query)
    hits = [e for e in exps if any(v and _alnum(str(v)) in qa for v in
                                   (e.get("cell_line"), e.get("treatment"), e.get("scientist"), e.get("date")))]
    return hits[-1] if hits else None


def _no_match(query: str) -> dict:
    known = ", ".join(e["code"] for e in _experiments()) or "none yet"
    return {"answer": f"No experiment matches \"{query[:80]}\". Experiments in the system: {known}.",
            "data": {}, "sources": []}


def _files(code: str) -> list[dict]:
    return db.query("SELECT f.id, f.filename, f.kind, f.status, f.sensitivity FROM files f "
                    "JOIN edges e ON e.dst = 'file:' || f.id "
                    "WHERE e.src = ? OR e.src LIKE ? ORDER BY f.filename", [f"exp:{code}", f"cond:{code}:%"])


def _counts(code: str, method: str = "image_count", dataset_id: str | None = None) -> dict[str, list[dict]]:
    sql = "SELECT * FROM measurements WHERE experiment = ? AND method = ? AND status <> 'disputed'"
    params: list[Any] = [code, method]
    if dataset_id:
        sql += " AND dataset_id = ?"
        params.append(dataset_id)
    out: dict[str, list[dict]] = {}
    for m in db.query(sql + " ORDER BY source_file", params):
        out.setdefault(m["condition"] or "unknown", []).append(m)
    return out


def _dose(e: dict) -> str:
    """The dose with its other unit spelled out, so an agent never converts it itself."""
    v, unit = e.get("dose_value"), e.get("dose_unit")
    if v is None:
        return "an unrecorded dose"
    return f"{v:g} {unit}" + (f" (= {v * 1000:g} nM; 1 µM = 1000 nM)" if unit in ("µM", "uM", "μM") else "")


def _share_of_control(means: dict) -> list[str]:
    """Each other condition as a share of the control mean, already worked out."""
    base = means.get("control")
    return [f"{cond} is {m / base * 100:.0f}% of control" for cond, m in means.items() if base and cond != "control" and m is not None]


def find_experiment(query: str = "") -> dict:
    e = _pick(query)
    if not e:
        return _no_match(query) if _experiments() else {"answer": "No experiments are in the system yet.", "data": {}, "sources": []}
    files = _files(e["code"])
    counts = _counts(e["code"])
    flags = db.query("SELECT title, severity, status FROM flags WHERE target LIKE ? OR target LIKE ? "
                     "ORDER BY created_at", [f"exp:{e['code']}%", f"cond:{e['code']}%"])
    file_flags = db.query("SELECT f.title, f.severity, f.status FROM flags f JOIN files x ON f.target = 'file:' || x.id "
                          "JOIN edges ed ON ed.dst = f.target WHERE ed.src = ? OR ed.src LIKE ?",
                          [f"exp:{e['code']}", f"cond:{e['code']}:%"])
    flags += file_flags
    lines = [f"**{e['code']}** (Site {e['site']}, {e['date']}, scientist {e.get('scientist') or 'unknown'})",
             f"- {e.get('cell_line')} cells treated with {e.get('treatment')} at "
             f"{_dose(e)} for {e.get('incubation_h'):g} h"
             + (f" (recorded as {e['dose_raw']})" if e.get('dose_status') == 'pending' else "")]
    for cond, ms in counts.items():
        vals = [m["value"] for m in ms]
        detail = ", ".join("%s %g" % (m["source_file"], m["value"]) for m in ms)
        lines.append(f"- {cond}: {len(vals)} images, {mean(vals):.1f} cells per field on average ({detail})")
    shares = _share_of_control({c: mean([m["value"] for m in ms]) for c, ms in counts.items()})
    if shares:
        lines.append("- " + "; ".join(shares))
    for cond in e.get("conditions", []):
        if cond not in counts:
            lines.append(f"- {cond}: named in the notes, but no images uploaded")
    open_flags = [f for f in flags if f["status"] == "open"]
    if open_flags:
        lines.append(f"- {len(open_flags)} open item(s) in the review queue: " + "; ".join(f["title"] for f in open_flags))
    lines.append("Files: " + ", ".join(f["filename"] + (" (locked, redacted copy used)" if f["status"] == "quarantined" else "") for f in files))
    return {"answer": "\n".join(lines), "data": {"experiment": e, "counts": counts, "flags": flags},
            "sources": [f["filename"] for f in files]}


def compare_experiments(a: str = "", b: str = "", dataset_id: str | None = None) -> dict:
    exps = _experiments()
    if len(exps) < 2:
        return {"answer": "There is only one experiment, so there is nothing to compare yet.", "data": {}, "sources": []}
    # an experiment with no pictures (say, a lone note just uploaded) is not a useful default: there is nothing to compare in it
    usable = [x for x in exps if _counts(x["code"], "image_count", None)]
    usable = usable if len(usable) >= 2 else exps
    ea = _pick(a) if a else usable[-1]
    if ea is None:
        return _no_match(a)
    eb = _pick(b) if b else next((x for x in usable if x["code"] != ea["code"] and x["site"] != ea["site"]), usable[0])
    if eb is None:
        return _no_match(b)
    method = "strict_count" if dataset_id else "image_count"
    ca, cb = _counts(ea["code"], method, dataset_id), _counts(eb["code"], method, dataset_id)
    linked = db.one("SELECT status FROM edges WHERE rel = 'same_protocol_as' AND "
                    "((src = ? AND dst = ?) OR (src = ? AND dst = ?))",
                    [f"exp:{ea['code']}", f"exp:{eb['code']}", f"exp:{eb['code']}", f"exp:{ea['code']}"])
    rows, sources = [], []
    for cond in sorted(set(ca) | set(cb)):
        va = [m["value"] for m in ca.get(cond, [])]
        vb = [m["value"] for m in cb.get(cond, [])]
        sources += [m["source_file"] for m in ca.get(cond, []) + cb.get(cond, [])]
        row = {"condition": cond, "a_mean": round(mean(va), 1) if va else None, "a_n": len(va),
               "b_mean": round(mean(vb), 1) if vb else None, "b_n": len(vb)}
        if va and vb:
            # One fixed convention whatever order the experiments are named in: the later experiment
            # is measured against the earlier one, so the same pair always gives the same signed number.
            new, old = (va, vb) if (ea["date"], ea["code"]) >= (eb["date"], eb["code"]) else (vb, va)
            row["diff_pct"] = round((mean(new) - mean(old)) / mean(old) * 100, 1)
            row["diff_of"] = f"{(ea if new is va else eb)['code']} vs {(eb if new is va else ea)['code']}"
        rows.append(row)
    label = "strict recount" if dataset_id else "image counts"
    lines = [f"Comparing **{ea['code']}** (Site {ea['site']}) with **{eb['code']}** (Site {eb['site']}), "
             f"using {label}:"]
    if linked:
        lines.append(f"- Protocol link between them: {linked['status']}")
    lines.append(f"- Both used {ea.get('cell_line')} + {ea.get('treatment')} at {_dose(ea)} for {ea.get('incubation_h'):g} h"
                 if ea.get('dose_value') is not None and ea.get('incubation_h') is not None  # two blanks are not a match
                 and (ea.get('dose_value'), ea.get('cell_line')) == (eb.get('dose_value'), eb.get('cell_line'))
                 else "- The protocols differ or are not fully written down; read the comparison with care")
    for r in rows:
        if r["a_mean"] is not None and r["b_mean"] is not None:
            lines.append(f"- {r['condition']}: {r['a_mean']:g} vs {r['b_mean']:g} cells per field "
                         f"(n={r['a_n']} vs {r['b_n']}); {r['diff_of']}: {r['diff_pct']:+g}%"
                         f" ({abs(round(r['a_mean'] - r['b_mean'], 1)):g} cells per field apart)")  # stated so nobody subtracts
        else:
            missing = ea["code"] if r["a_mean"] is None else eb["code"]
            have = r["b_mean"] if r["a_mean"] is None else r["a_mean"]
            lines.append(f"- {r['condition']}: only one site has images ({have:g} cells per field); "
                         f"{missing} has none, so this condition can't be compared")
    disputed = db.query("SELECT source_file, value FROM measurements WHERE status = 'disputed' AND experiment IN (?, ?)",
                        [ea["code"], eb["code"]])
    if disputed:
        lines.append("- Excluded disputed table values: " + ", ".join(f"{d['source_file']} ({d['value']:g})" for d in disputed))
    return {"answer": "\n".join(lines), "data": {"a": ea, "b": eb, "rows": rows, "method": method},
            "sources": sorted(set(sources))}


def find_protocol(query: str = "", field: str = "") -> dict:
    """Protocol details (seeding agent, heparin, shaking...) as written in the notes, with the line each came from.

    With no query it lists every experiment, so two sites' protocols can be read side by side.
    """
    exps = _experiments()
    if query.strip():
        e = _pick(query)
        if e is None:
            return _no_match(query)
        exps = [e]
    shown = [e for e in exps if (e.get("protocol") or {}).get("fields")]
    if not shown:
        return {"answer": "No protocol details have been read from any notes yet.", "data": {}, "sources": []}
    want = _alnum(field)
    lines, data, sources = [], {}, []
    for e in shown:
        proto = e["protocol"]
        fields = {k: v for k, v in proto["fields"].items()
                  if not want or want in _alnum(k) or want in _alnum(v.get("label", ""))}
        if not fields:
            lines.append(f"**{e['code']}** (Site {e['site']}): the notes do not give '{field}'.")
            continue
        lines.append(f"**{e['code']}** (Site {e['site']}), from {proto['source_file']}:")
        for k, v in fields.items():
            lines.append(f"- {v['label']}: {v['value']} (line {v['line']}: \"{v['text'][:140]}\")")
        data[e["code"]] = {k: v["value"] for k, v in fields.items()}
        sources.append(proto["source_file"])
    return {"answer": "\n".join(lines), "data": data, "sources": sorted(set(sources))}


def build_cohort(diagnosis: str = "PSP", basis: str = "any", require: str = "", requested_by: str = "scientist") -> dict:
    from . import cohort

    return cohort.build_cohort(diagnosis=diagnosis, basis=basis, require=require, requested_by=requested_by)


# Strongest evidence first, per way of targeting a gene. Open Targets lists many weak signals for almost every
# gene, so the dossier shows only the best label for each, in its own words, never a verdict.
_BEST = {
    "small molecule": ["Approved Drug", "Advanced Clinical", "Phase 1 Clinical", "Structure with Ligand", "High-Quality Ligand",
                       "High-Quality Pocket", "Med-Quality Pocket", "Druggable Family"],
    "antibody": ["Approved Drug", "Advanced Clinical", "Phase 1 Clinical", "UniProt loc high conf", "GO CC high conf",
                 "UniProt loc med conf", "GO CC med conf", "Human Protein Atlas loc"],
    "degrader (PROTAC)": ["Approved Drug", "Advanced Clinical", "Phase 1 Clinical", "Small Molecule Binder", "Literature"],
}


def _best_tractability(trac: dict) -> dict[str, str]:
    out = {}
    for modality, ranked in _BEST.items():
        have = set(trac.get(modality, []))
        label = next((x for x in ranked if x in have), None)
        if label:
            out[modality] = label.lower()
    return out


def triage_hits(query: str = "", top: int = 10) -> dict:
    """Rank a screen's hit list using public knowledge about each gene, with a source for every annotation.

    The screen scores come from the uploaded file (file and row cited). The annotations come from public
    databases (live, or a dated saved copy: the answer says which). Ranking is by association with the disease,
    then by the screen's own FDR; nothing is hidden, and genes on the lab's watch list carry a warning.
    """
    from . import refdata

    cands = []
    for f in db.query("SELECT * FROM files WHERE kind = 'table' AND status <> 'quarantined' ORDER BY uploaded_at DESC"):
        cols = {c.lower(): c for c in (f["extracted"] or {}).get("columns", [])}
        if "gene" in cols and "fdr" in cols and (not query or query.lower() in f["filename"].lower()):
            cands.append((f, cols))
    if not cands:
        return {"answer": "No hit list is in the system" + (f" matching '{query}'" if query else "")
                          + ". A hit list is a table with Gene and FDR columns.", "data": {}, "sources": []}
    f, cols = cands[0]
    rows = []
    for i, r in enumerate(f["extracted"]["rows"], start=1):
        g = str(r.get(cols["gene"], "")).strip().upper()
        if g:
            rows.append({"gene": g, "row": i, "log2fc": r.get(cols.get("log2fc", "")), "fdr": r.get(cols["fdr"])})
    try:
        ref = refdata.lookup([r["gene"] for r in rows], pubmed=False)  # PubMed only for the genes shown, below
    except refdata.RefDataError as exc:
        return {"answer": f"I can't look up outside knowledge right now ({exc}). The hit list itself is in {f['filename']}.",
                "data": {}, "sources": []}
    watch = ontology.hit_triage.get("watch_list", {})
    items = []
    for r in rows:
        g = ref["genes"].get(r["gene"]) or {}
        t, p, pm = g.get("target") or {}, g.get("protein") or {}, g.get("pubmed") or {}
        items.append({**r, "name": p.get("name") or t.get("approved_name"), "function": p.get("function"),
                      "location": p.get("location"), "association": t.get("association"),
                      "tractability": _best_tractability(t.get("tractability", {})), "papers": pm.get("count"),
                      "watch": watch.get(r["gene"]), "missing": g.get("missing"),
                      "urls": [u for u in (p.get("url"), t.get("url"), pm.get("url")) if u]})
    items.sort(key=lambda x: (-(x["association"] if x["association"] is not None else -1), float(x["fdr"] or 1)))
    shown = items[:max(1, min(int(top), 25))]
    counts = refdata.pubmed_for([x["gene"] for x in shown], ref)
    for x in shown:
        pm = counts.get(x["gene"]) or {}
        x["papers"] = pm.get("count")
        if pm.get("url"):
            x["urls"].append(pm["url"])
    expr = refdata.expression_for([x["gene"] for x in shown], ref)
    for x in shown:
        e = expr.get(x["gene"]) or {}
        x["expression"] = {"top": e.get("top"), "cell_types": dict(list((e.get("cell_types") or {}).items())[:3]),
                           "specificity": e.get("specificity")} if e else None
        if e.get("url"):
            x["urls"].append(e["url"])
    dname = ref["disease"]["name"]
    where = (f"live public databases, fetched {ref['fetched_at']}" if ref["mode"] == "live"
             else f"a saved copy of public databases dated {ref['fetched_at']}" + (f" ({ref['note']})" if ref.get("note") else ""))
    lines = [f"Hit triage for **{f['filename']}** ({len(rows)} genes), ranked by association with {dname}, then the screen's FDR.",
             f"Screen scores are from the file (and are made up in this demo). Annotations come from {where}."]
    for n, x in enumerate(shown, start=1):
        bits = [f"{x['name'] or 'no UniProt entry'}"]
        bits.append(f"association with {dname}: " + (f"{x['association']:g}" if x["association"] is not None else "none recorded"))
        if x["tractability"]:
            bits.append("; ".join(f"{m}: {lab}" for m, lab in x["tractability"].items()))
        if x["papers"] is not None:
            bits.append(f"{x['papers']:,} PubMed papers with tauopathy")
        if x["location"]:
            bits.append(f"located in {x['location']}")
        if x.get("expression"):
            cells = ", ".join(f"{k} {v:g}" for k, v in x["expression"]["cell_types"].items())
            bits.append(f"brain cell types the Human Protein Atlas lists as enriched, RNA nCPM: {cells}" if cells
                        else "no brain cell type listed as enriched by the Human Protein Atlas")
        warn = f" **Watch list:** {x['watch']}." if x["watch"] else ""
        lines.append(f"{n}. **{x['gene']}** (screen log2FC {x['log2fc']}, FDR {x['fdr']}, {f['filename']}#row{x['row']}): "
                     + "; ".join(bits) + "." + warn)
    sources = [f["filename"], *sorted({u for x in shown for u in x["urls"]})]
    return {"answer": "\n".join(lines),
            "data": {"mode": ref["mode"], "fetched_at": ref["fetched_at"], "disease": ref["disease"], "genes": shown},
            "sources": sources}


def find_literature(gene: str = "", with_gene: str = "", top: int = 5) -> dict:
    """Papers that mention a gene (and optionally a second one) with the disease area, each link kept in the knowledge graph
    with its PubMed ID, URL and the sentence behind it. The work is in literature.py."""
    from . import literature

    return literature.find(gene, with_gene, top)


def _chosen(spec: str, images: list[dict]) -> tuple[list[str], list[str]]:
    """'B_tx_3.png', 'B_tx_3' or a replicate number -> image file names; second list is what matched nothing."""
    found, unknown = [], []
    for item in [x.strip() for x in (spec or "").split(",") if x.strip()]:
        hit = [m["source_file"] for m in images
               if item.lower() in (m["source_file"].lower(), m["source_file"].rsplit(".", 1)[0].lower(), str(m["replicate"]))]
        found += hit
        unknown += [] if hit else [item]
    return found, unknown


def recalculate(experiment: str = "", condition: str = "treated", drop: str = "", use_table: str = "") -> dict:
    """What-if arithmetic on image counts, done in code. It reads only; no record changes."""
    exps = _experiments()
    usable = [x for x in exps if _counts(x["code"])]
    e = _pick(experiment) if experiment else (usable[-1] if usable else None)
    if not e:
        return _no_match(experiment) if experiment else {"answer": "No pictures have been counted yet.", "data": {}, "sources": []}
    counts = _counts(e["code"])
    cond = ontology.resolve("conditions", condition).canonical or condition
    images = counts.get(cond, [])
    if not images:
        return {"answer": f"{e['code']} has no counted pictures for '{condition[:40]}'. It has: {', '.join(counts) or 'none'}.",
                "data": {}, "sources": []}
    dropped, bad_drop = _chosen(drop, images)
    swapped, bad_swap = _chosen(use_table, images)
    table = {m["source_file"]: m for m in db.query(
        "SELECT * FROM measurements WHERE experiment = ? AND method = 'reported_table' AND condition = ?", [e["code"], cond])}
    bad_swap += [f for f in swapped if f not in table]
    if bad_drop or bad_swap:
        return {"answer": f"Nothing was calculated: no match for {', '.join(bad_drop + bad_swap)}. "
                          f"Pictures in {e['code']} {cond}: {', '.join(m['source_file'] for m in images)}.", "data": {}, "sources": []}
    recorded = mean([m["value"] for m in images])
    values = [table[m["source_file"]]["value"] if m["source_file"] in swapped else m["value"]
              for m in images if m["source_file"] not in dropped]
    if not values:
        return {"answer": "Nothing was calculated: that would drop every picture in the condition.", "data": {}, "sources": []}
    new = mean(values)
    changed = bool(dropped or swapped)
    what = "; ".join([f"without {f}" for f in dropped] +
                     [f"using the table's {table[f]['value']:g} for {f}" for f in swapped if f not in dropped])
    lines = [f"Calculation for **{e['code']}** (Site {e['site']}), {cond}. Nothing in the records is changed.",
             "- Pictures: " + ", ".join(f"{m['source_file']} {m['value']:g}" for m in images),
             f"- As recorded (image counts): {recorded:.1f} cells per field, n={len(images)}"]
    differ = [f"{f} table {t['value']:g}, picture {m['value']:g}" for m in images for f, t in table.items()
              if f == m["source_file"] and t["value"] != m["value"]]
    if differ:
        lines.append("- Where the table and the picture disagree: " + "; ".join(differ))
    if changed:
        lines.append(f"- What if ({what}): {new:.1f} cells per field, n={len(values)} ({(new - recorded) / recorded * 100:+.1f}% against as recorded)")
    control = counts.get("control")
    if control and cond != "control":
        base = mean([m["value"] for m in control])
        lines.append(f"- As a share of this experiment's control ({base:.1f}): {recorded / base * 100:.0f}% as recorded"
                     + (f", {new / base * 100:.0f}% in the what-if" if changed else ""))
    for other in [x for x in usable if x["code"] != e["code"] and x["site"] != e["site"]][:1]:
        theirs = _counts(other["code"]).get(cond)
        if theirs:
            ref = mean([m["value"] for m in theirs])
            # the same convention as compare_experiments: the later experiment measured against the earlier one
            mine_later = (e["date"], e["code"]) >= (other["date"], other["code"])
            diff = lambda v: ((v - ref) / ref if mine_later else (ref - v) / v) * 100
            pair = f"{e['code']} vs {other['code']}" if mine_later else f"{other['code']} vs {e['code']}"
            lines.append(f"- {other['code']} {cond} is {ref:.1f} (n={len(theirs)}). {pair}: {diff(recorded):+.1f}% as recorded"
                         + (f", {diff(new):+.1f}% in the what-if" if changed else ""))
    if dropped:
        lines.append("- Dropping a picture needs a reason written down before looking at the result; a cleaner number is not a reason.")
    sources = [m["source_file"] for m in images]
    return {"answer": "\n".join(lines), "data": {"experiment": e["code"], "condition": cond, "recorded": round(recorded, 1),
                                                 "what_if": round(new, 1) if changed else None}, "sources": sources}


def check_data() -> dict:
    flags = db.query("SELECT * FROM flags ORDER BY created_at")
    open_flags = [f for f in flags if f["status"] == "open"]
    decided = [f for f in flags if f["status"] != "open"]
    if not flags:
        return {"answer": "Every check passed. Nothing needs review.", "data": {"open": []}, "sources": []}
    lines = [f"{len(open_flags)} item(s) need review, {len(decided)} already decided."]
    order = {"critical": 0, "warning": 1, "info": 2}
    for f in sorted(open_flags, key=lambda x: order.get(x["severity"], 3)):
        lines.append(f"- **{f['severity']}**: {f['title']}. {f['detail']} Proposed: {f['proposal'].get('summary')}.")
    for f in decided:
        lines.append(f"- {f['status']} by {f['decided_by']}: {f['title']}")
    return {"answer": "\n".join(lines), "data": {"open": open_flags, "decided": decided},
            "sources": [f["id"] for f in flags]}


def draft_report(requested_by: str = "Research assistant") -> dict:
    exps = _experiments()
    if not exps:
        return {"answer": "Nothing to report yet.", "data": {}, "sources": []}
    # One draft at a time: while a weekly update is still waiting for a person, hand back that one. This is
    # enforced here, not left to whoever calls the tool (a scheduled agent, a chat, a person).
    waiting = db.query("SELECT target FROM flags WHERE kind = 'share_report' AND status = 'open' ORDER BY created_at LIMIT 1")
    if waiting:
        rid = waiting[0]["target"].removeprefix("report:")
        earlier = db.query("SELECT * FROM datasets WHERE id = ? AND kind = 'report'", [rid])
        if earlier:
            summary = earlier[0].get("summary")
            text = summary.get("markdown", "") if isinstance(summary, dict) else ""
            return {"answer": f"A weekly update is already waiting for approval ({rid}), so no second draft was made.\n\n{text}",
                    "data": {"report_id": rid, "existing": True}, "sources": [e["code"] for e in exps]}
    parts = ["# Weekly lab update (draft)", "", f"Generated {time.strftime('%A %d %B %Y')}, for approval before sharing.", ""]
    parts.append("## What ran")
    for e in exps:
        parts.append(f"- {e['code']} at Site {e['site']} on {e['date']}: {e.get('cell_line')} + {e.get('treatment')} "
                     f"{e.get('dose_value'):g} {e.get('dose_unit')}, {e.get('incubation_h'):g} h")
    if len(exps) >= 2:
        parts += ["", "## Cross-site comparison", compare_experiments()["answer"]]
    ds = db.query("SELECT * FROM datasets WHERE kind = 'derived' ORDER BY created_at")
    if ds:
        parts += ["", "## New analyses"]
        for d in ds:
            parts.append(f"- {d['name']} ({d['status'].replace('_', ' ')})")
    open_flags = db.query("SELECT title FROM flags WHERE status = 'open' AND kind <> 'share_report'")
    # the count is stated here so a reader (or an agent) never has to count the lines: counted by eye it came out as 15 in one run and 16 in the next
    parts += ["", f"## Open items ({len(open_flags)})" if open_flags else "## Open items"] + ([f"- {f['title']}" for f in open_flags] or ["- None"])
    text = "\n".join(parts)
    rid = db.new_id("rep")
    db.execute("INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?)",
               [rid, "Weekly lab update", "report", "[]", "{}", db.dumps({"markdown": text}), "draft",
                requested_by, time.time()])
    raise_flag(kind="share_report", rule="approvals", severity="info", agent="research",
               title="Approve the weekly lab update before it's shared",
               detail="Drafted from the knowledge graph. Every figure links to a source record.",
               target=f"report:{rid}", proposal={"action": "share_report", "report_id": rid,
                                                  "summary": "Share with the lab channel"})
    events.publish("report.draft", "Weekly update drafted, waiting for approval", agent="research", report_id=rid)
    return {"answer": text + "\n\nNOT SHARED: a person has to approve this in Review first. Say so in your answer.",
            "data": {"report_id": rid}, "sources": [e["code"] for e in exps]}


def graph_neighbors(node: str) -> dict:
    edges = db.query("SELECT * FROM edges WHERE src = ? OR dst = ?", [node, node])
    ids = {e["src"] for e in edges} | {e["dst"] for e in edges}
    nodes = db.query(f"SELECT id, type, label FROM nodes WHERE id IN ({','.join('?' * len(ids))})", list(ids)) if ids else []
    kinds = {}
    for e in edges:
        kinds[e["rel"]] = kinds.get(e["rel"], 0) + 1
    split = ", ".join(f"{n} {rel}" for rel, n in sorted(kinds.items(), key=lambda kv: -kv[1]))  # stated so nobody counts the lines below
    lines = [f"{node} has {len(edges)} link(s)" + (f" ({split}):" if edges else ":")] + \
            [f"- {e['src']} --{e['rel']} ({e['status']})--> {e['dst']}" for e in edges]
    return {"answer": "\n".join(lines), "data": {"nodes": nodes, "edges": edges}, "sources": [node]}


def run_recount(threshold_factor: float = 2.5, requested_by: str = "scientist", wait: bool = False) -> dict:
    from .jobs import start_recount

    factor = float(threshold_factor)
    job = start_recount(threshold_factor=factor, requested_by=requested_by,
                       wait=str(wait).lower() in ("true", "1", "yes"))
    if job["status"] == "done":
        groups = (job.get("result") or {}).get("groups", [])
        lines = [f"Re-count finished in a separate safe workspace (stricter count x{factor:g}). New results {job['dataset_id']}, "
                 "waiting for review; originals unchanged."]
        for g in groups:
            lines.append(f"- {g['experiment']} {g['condition']}: {g['original_mean']:g} → {g['strict_mean']:g} "
                         f"cells per field ({g['change_pct']:+g}%)")
        return {"answer": "\n".join(lines), "data": {"job": job}, "sources": [job["dataset_id"]]}
    return {"answer": f"Started a recount in an isolated sandbox (job {job['id']}, threshold x{factor:g}). "
                      "The result will arrive as a new dataset for review; the originals stay unchanged.",
            "data": {"job": job}, "sources": []}


TOOLS: dict[str, dict] = {
    "find_experiment": {"fn": find_experiment, "description": "Look up an experiment, its files, counts and open issues.",
                        "params": {"query": "Experiment code, a site ('Site B'), or 'today'"}},
    "compare_experiments": {"fn": compare_experiments, "description": "Compare two experiments condition by condition, with sources.",
                            "params": {"a": "First experiment (default: latest)", "b": "Second experiment (default: other site)",
                                       "dataset_id": "Optional derived dataset to compare instead"}},
    "recalculate": {"fn": recalculate,
                    "description": "Do the arithmetic on image counts: a mean without some pictures or with the table's value, shares of control, differences. Reads only.",
                    "params": {"experiment": "Experiment code or a site ('Site B'); default: latest with pictures",
                               "condition": "control, treated (default) or unseeded",
                               "drop": "Pictures to leave out: file names or replicate numbers, comma-separated",
                               "use_table": "Pictures whose table value to use instead, same form"}},
    "find_protocol": {"fn": find_protocol,
                      "description": "Protocol details (seeding agent, heparin, shaking, differentiation day) from the notes, with the line each came from.",
                      "params": {"query": "Experiment code, a site ('Site B'), or empty for all experiments",
                                 "field": "Optional detail to look for, for example 'heparin'"}},
    "build_cohort": {"fn": build_cohort,
                     "description": "Build a cohort across the lab's sources (clinical export, biospecimen list, imaging archive): members with the file and row behind every field, who was left out and why, plus a manifest and a script that rebuilds it. Needs a second person's approval before it is shared.",
                     "params": {"diagnosis": "For example PSP", "basis": "any, neuropath (confirmed at autopsy) or clinical",
                                "require": "Comma-separated: tau_pet, mri, csf_proteomics, ipsc_line",
                                "requested_by": "The person asking"}},
    "triage_hits": {"fn": triage_hits,
                    "description": "Rank an uploaded screen hit list using public knowledge (UniProt, Open Targets, PubMed). Every annotation carries its source and says whether it is live or a dated saved copy.",
                    "params": {"query": "Optional part of the hit list's file name", "top": "How many genes to show (default 10)"}},
    "find_literature": {"fn": find_literature,
                        "description": "Papers in PubMed that mention a gene (optionally together with a second gene) and the disease area, with PubMed ID, link and the sentence behind each; the links are kept in the knowledge graph. Says whether the answer is live or a dated saved copy. A co-mention is not a finding.",
                        "params": {"gene": "Gene symbol, for example MAPT", "with_gene": "Optional second gene symbol", "top": "How many papers to show (default 5)"}},
    "check_data": {"fn": check_data, "description": "List problems found by the quality checks and their status.", "params": {}},
    "draft_report": {"fn": draft_report, "description": "Draft the weekly lab update. It needs approval before sharing.", "params": {}},
    "graph_neighbors": {"fn": graph_neighbors, "description": "Show everything linked to a node in the knowledge graph.",
                        "params": {"node": "Node id, for example exp:EXP-A-1120"}},
    "run_recount": {"fn": run_recount, "description": "Recount cells with a stricter threshold in a sandbox; returns a new dataset for review.",
                    "params": {"threshold_factor": "1.0 counts every cell; 2.5 ignores dim cells",
                               "wait": "true to wait for the result before answering"}},
}


# Recent calls, so the chat bridge can show what an OpenClaw agent used behind an answer.
RECENT: list[dict] = []


def calls_since(ts: float) -> list[dict]:
    return [c for c in RECENT if c["ts"] >= ts]


def call(name: str, args: dict | None = None, caller: str = "agent") -> dict:
    if name not in TOOLS:
        raise KeyError(name)
    fn: Callable = TOOLS[name]["fn"]
    clean = guard.validate_input(name, args)          # shape: refuse before anything runs
    result, notes = guard.validate_output(name, fn(**clean))  # meaning: check before an agent sees it
    if notes:
        events.audit(caller, f"guard on {name}", "; ".join(notes))
    shown = events.redact(clean)  # what the stream, the recent-calls list and the audit may show
    RECENT.append({"ts": time.time(), "name": name, "args": shown, "sources": list(result.get("sources", [])),
                   "answer": result.get("answer", ""), "data": json.dumps(result.get("data", {}), default=str)})
    del RECENT[:-200]
    events.publish("tool.call", f"{caller} used {name}", agent=None, tool=name, caller=caller, args=shown)
    events.audit(caller, f"used tool {name}", "", args=shown)
    return result
