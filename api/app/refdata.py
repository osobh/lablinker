"""Outside knowledge about genes, from public databases, with every value carrying where it came from.

Four sources, one question each:
  UniProt        what the protein is and what it does
  Open Targets   how strongly the gene is associated with a disease, and whether it looks druggable
  PubMed         how many papers mention the gene together with the disease area
  Human Protein Atlas   in which brain cell types the gene is read out (single-cell RNA, nCPM)

Only a gene symbol and a disease identifier ever leave this server; no lab file, name or note does.

LAB_REFDATA picks the source of answers:
  live      ask the public databases (fails loudly if they cannot be reached)
  snapshot  read data/refdata_snapshot.json, a dated copy made with scripts/refresh_refdata.py
  auto      try live, and if anything fails use the snapshot and say so (default)
Every answer states which one produced it, and when the values were fetched.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import httpx

from .config import ROOT

SNAPSHOT = ROOT / "data" / "refdata_snapshot.json"
OT_URL = "https://api.platform.opentargets.org/api/v4/graphql"
UNIPROT_URL = "https://rest.uniprot.org/uniprotkb/search"
PUBMED_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
HPA_URL = "https://www.proteinatlas.org/{ensg}.json"
# Cell types kept from the Atlas' single-cell list: the brain ones (its names include "Astrocytes", "Bergmann glia",
# "Brain excitatory neurons", "Oligodendrocytes", "Microglial cells" ...). Kidney, liver and the rest are dropped.
BRAIN_TERMS = ("astrocyte", "bergmann", "oligodendro", "microglia", "brain")
DISEASE = {"id": "MONDO_0019037", "name": "progressive supranuclear palsy", "pubmed_term": "tauopathy"}
MODALITY = {"SM": "small molecule", "AB": "antibody", "PR": "degrader (PROTAC)", "OC": "other modality"}
_CACHE: dict[tuple, tuple[float, dict]] = {}
CACHE_SECONDS = 3600


class RefDataError(RuntimeError):
    pass


def mode() -> str:
    m = os.getenv("LAB_REFDATA", "auto").lower()
    return m if m in ("live", "snapshot", "auto") else "auto"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --- live ------------------------------------------------------------------------------

def _uniprot_batch(client: httpx.Client, symbols: list[str]) -> dict[str, dict | None]:
    """One request for every symbol (UniProt takes an OR query), matched back to symbols by primary gene name."""
    q = "(" + " OR ".join(f"gene_exact:{s}" for s in symbols) + ") AND organism_id:9606 AND reviewed:true"
    r = client.get(UNIPROT_URL, params={"query": q, "format": "json", "size": min(500, len(symbols) * 3),
                                        "fields": "accession,gene_names,protein_name,cc_function,cc_subcellular_location"})
    r.raise_for_status()
    out: dict[str, dict | None] = {s: None for s in symbols}
    for h in r.json().get("results", []):
        genes = h.get("genes") or []
        sym = ((genes[0].get("geneName") or {}).get("value") or "").upper() if genes else ""
        if sym not in out or out[sym] is not None:
            continue
        name = ((h.get("proteinDescription", {}).get("recommendedName") or {}).get("fullName") or {}).get("value")
        function = location = None
        for c in h.get("comments", []):
            if c.get("commentType") == "FUNCTION" and c.get("texts") and not function:
                function = c["texts"][0]["value"].split(". ")[0].rstrip(".") + "."
            if c.get("commentType") == "SUBCELLULAR LOCATION" and not location:
                location = ", ".join(sorted({loc["location"]["value"] for loc in c.get("subcellularLocations", [])
                                             if loc.get("location")})[:3]) or None
        acc = h["primaryAccession"]
        out[sym] = {"accession": acc, "name": name, "function": function, "location": location,
                    "url": f"https://rest.uniprot.org/uniprotkb/{acc}"}
    return out


def _opentargets(client: httpx.Client, symbols: list[str]) -> dict[str, dict]:
    q1 = {"query": "query($t:[String!]!){ mapIds(queryTerms:$t, entityNames:[\"target\"]){ mappings{ term hits{ id name } } } }",
          "variables": {"t": symbols}}
    r = client.post(OT_URL, json=q1)
    r.raise_for_status()
    ids = {}
    for m in r.json()["data"]["mapIds"]["mappings"]:
        exact = [h for h in m["hits"] if h["name"].upper() == m["term"].upper()]
        if exact:
            ids[m["term"]] = exact[0]["id"]
    if not ids:
        return {}
    q2 = {"query": "query($d:String!,$ids:[String!]!){ disease(efoId:$d){ associatedTargets(Bs:$ids, page:{index:0,size:100}){ rows{ target{ id } score } } } "
                   "targets(ensemblIds:$ids){ id approvedName tractability{ label modality value } } }",
          "variables": {"d": DISEASE["id"], "ids": list(ids.values())}}
    r = client.post(OT_URL, json=q2)
    r.raise_for_status()
    data = r.json()["data"]
    score = {row["target"]["id"]: row["score"] for row in data["disease"]["associatedTargets"]["rows"]}
    info = {t["id"]: t for t in data["targets"]}
    out = {}
    for sym, eid in ids.items():
        trac: dict[str, list[str]] = {}
        for x in (info.get(eid) or {}).get("tractability", []):
            if x["value"]:
                trac.setdefault(MODALITY.get(x["modality"], x["modality"]), []).append(x["label"])
        out[sym] = {"ensembl": eid, "approved_name": (info.get(eid) or {}).get("approvedName"),
                    "association": round(score[eid], 3) if eid in score else None, "tractability": trac,
                    "url": f"https://platform.opentargets.org/evidence/{eid}/{DISEASE['id']}"}
    return out


def _pubmed(client: httpx.Client, symbol: str) -> dict:
    term = f"{symbol}[Title/Abstract] AND {DISEASE['pubmed_term']}"
    r = client.get(PUBMED_URL, params={"db": "pubmed", "term": term, "retmode": "json", "rettype": "count"})
    r.raise_for_status()
    return {"term": term, "count": int(r.json()["esearchresult"]["count"]),
            "url": "https://pubmed.ncbi.nlm.nih.gov/?term=" + quote(term)}


def _hpa_expression(client: httpx.Client, ensg: str, symbol: str) -> dict | None:
    """Brain cell-type read-out for one gene from the Human Protein Atlas gene page (JSON). None if the Atlas has no page."""
    r = client.get(HPA_URL.format(ensg=ensg))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    d = r.json()
    cells = {}
    for name, v in (d.get("RNA single cell type specific nCPM") or {}).items():
        if any(t in name.lower() for t in BRAIN_TERMS):
            try:
                cells[name] = float(v)
            except (TypeError, ValueError):
                pass
    return {"ensembl": ensg, "cell_types": dict(sorted(cells.items(), key=lambda kv: -kv[1])),
            "top": max(cells, key=cells.get) if cells else None,
            "specificity": d.get("RNA single cell type specificity"),
            "url": f"https://www.proteinatlas.org/{ensg}-{symbol}/single+cell"}


def _hpa_many(client: httpx.Client, pairs: dict[str, str]) -> dict[str, dict | None]:
    """symbol -> expression, a few at a time (the Atlas answers in about half a second each)."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {s: pool.submit(_hpa_expression, client, e, s) for s, e in pairs.items()}
        return {s: f.result() for s, f in futures.items()}


def _pubmed_many(client: httpx.Client, symbols: list[str]) -> dict[str, dict]:
    out = {}
    for s in symbols:
        out[s] = _pubmed(client, s)
        time.sleep(0.34)  # NCBI allows about three requests a second without a key
    return out


def fetch_live(symbols: list[str], pubmed: bool = True, expression: bool = True) -> dict:
    """Ask the public databases about each symbol. Raises RefDataError if they cannot be reached.

    PubMed is asked one symbol at a time (about three requests a second are allowed), so callers that only
    need counts for a few genes pass pubmed=False and ask for those few with pubmed_for().
    Expression works the same way (expression=False, then expression_for())."""
    symbols = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    try:
        with httpx.Client(timeout=10, headers={"User-Agent": "lab-linker-demo"}) as client:
            ot = _opentargets(client, symbols)
            uni = _uniprot_batch(client, symbols)
            pub = _pubmed_many(client, symbols) if pubmed else {}
            exp = _hpa_many(client, {s: ot[s]["ensembl"] for s in symbols if s in ot}) if expression else {}
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise RefDataError(f"{type(exc).__name__}: {exc}") from exc
    return {"fetched_at": _now(), "disease": DISEASE,
            "genes": {s: {"symbol": s, "protein": uni.get(s), "target": ot.get(s), "pubmed": pub.get(s),
                         "expression": exp.get(s)} for s in symbols}}


# --- snapshot and the single entry point ------------------------------------------------

def _snapshot() -> dict:
    if not SNAPSHOT.exists():
        raise RefDataError("no snapshot file; run scripts/refresh_refdata.py")
    return json.loads(SNAPSHOT.read_text())


def pubmed_for(symbols: list[str], ref: dict) -> dict[str, dict | None]:
    """PubMed counts for just these symbols, from the same source `ref` came from (live, else the saved copy)."""
    symbols = list(dict.fromkeys(symbols))
    if ref["mode"] == "live":
        try:
            with httpx.Client(timeout=10, headers={"User-Agent": "lab-linker-demo"}) as client:
                return _pubmed_many(client, symbols)
        except (httpx.HTTPError, KeyError, ValueError):
            pass  # fall through to the saved copy; the caller's answer already says live was used for the rest
    snap = _snapshot()["genes"]
    return {s: (snap.get(s) or {}).get("pubmed") for s in symbols}


def expression_for(symbols: list[str], ref: dict) -> dict[str, dict | None]:
    """Brain cell-type expression for just these symbols, from the same source `ref` came from (live, else the saved copy)."""
    symbols = list(dict.fromkeys(symbols))
    if ref["mode"] == "live":
        pairs = {s: ((ref["genes"].get(s) or {}).get("target") or {}).get("ensembl") for s in symbols}
        pairs = {s: e for s, e in pairs.items() if e}
        try:
            with httpx.Client(timeout=10, headers={"User-Agent": "lab-linker-demo"}) as client:
                return {s: None for s in symbols} | _hpa_many(client, pairs)
        except (httpx.HTTPError, KeyError, ValueError):
            pass
    snap = _snapshot()["genes"]
    return {s: (snap.get(s) or {}).get("expression") for s in symbols}


def lookup(symbols: list[str], pubmed: bool = True) -> dict:
    """Annotations for each symbol, plus `mode` (live or snapshot), `fetched_at` and a note when a fallback happened."""
    symbols = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    key = (mode(), tuple(sorted(symbols)), pubmed)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    note = None
    result = None
    if mode() in ("live", "auto"):
        try:
            result = {**fetch_live(symbols, pubmed=pubmed), "mode": "live"}
        except RefDataError as exc:
            if mode() == "live":
                raise
            note = f"live lookup failed ({exc}); using the saved copy"
    if result is None:
        snap = _snapshot()
        genes = {s: snap["genes"].get(s) or {"symbol": s, "protein": None, "target": None, "pubmed": None,
                                             "missing": "not in the saved copy"} for s in symbols}
        result = {"fetched_at": snap["fetched_at"], "disease": snap["disease"], "genes": genes, "mode": "snapshot"}
    if note:
        result["note"] = note
    _CACHE[key] = (time.time(), result)
    return result
