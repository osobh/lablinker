"""Literature links: which papers mention a gene, with the PubMed ID and the sentence behind every link.

PubMed is asked "SYMBOL in the title or abstract AND tauopathy". Each abstract is then read by a strict matcher:
the gene's symbol must appear as a whole upper-case word, and symbols that are also ordinary abbreviations
(GRN is "gene regulatory network" too) count only when the abstract also uses one of the gene's names. Papers
the matcher rejects are set aside and counted, not hidden. A match is a co-mention. It says the paper talks about
the gene, not what it found.

Papers become `paper` nodes and `mentions` edges in the knowledge graph, each edge carrying the PMID, the URL, the
sentence and where it came from (live PubMed or a dated saved copy). Only gene symbols and the disease word leave
the server. The mode is the same switch as refdata: LAB_REFDATA = live | snapshot | auto.
"""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

import httpx

from . import db, events, refdata
from .config import ROOT
from .ontology import ontology

SNAPSHOT = ROOT / "data" / "literature_snapshot.json"
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PER_GENE = 5
_CACHE: dict[tuple, tuple[float, dict]] = {}
CACHE_SECONDS = 3600


def term() -> str:
    return (ontology.literature or {}).get("disease_term", "tauopathy")


# --- the matcher (pure, no network) -----------------------------------------------------------

_GENE_TALK = re.compile(r"\b(genes?|alleles?|mutations?|variants?|loci|locus|polymorphisms?|haplotypes?|risk|mRNA|knock(?:down|out))\b", re.I)


def _word(form: str) -> re.Pattern:
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(form)}(?![A-Za-z0-9_])")


def find_mentions(text: str, symbols: list[str], cfg: dict | None = None) -> list[dict]:
    """Genes from `symbols` that `text` really talks about: [{gene, evidence, rule}]. Case matters: gene symbols are upper case."""
    cfg = ontology.literature if cfg is None else cfg
    aliases, ambiguous = cfg.get("aliases", {}), cfg.get("ambiguous_symbols", {})
    sentences = re.split(r"(?<=[.!?])\s+", text)
    lowered = text.lower()
    out = []
    for sym in dict.fromkeys(symbols):
        forms = [sym, *aliases.get(sym, [])]
        patterns = [_word(f) for f in forms]
        sentence = next((s for s in sentences if any(p.search(s) for p in patterns)), None)
        if sentence is None:
            continue
        rule = "symbol"
        if sym in ambiguous:
            spec = ambiguous[sym]
            name = next((n for n in spec.get("names", []) if n.lower() in lowered), None)
            if name is not None:
                rule = f"symbol and the name '{name}'"
            elif any(n.lower() in lowered for n in spec.get("not", [])):
                continue  # the text uses another meaning of this abbreviation
            elif not _GENE_TALK.search(sentence):
                continue  # nothing in the sentence says it is the gene
            else:
                rule = "symbol in a sentence about genes or variants"
        out.append({"gene": sym, "evidence": re.sub(r"\s+", " ", sentence).strip()[:300], "rule": rule})
    return out


# --- PubMed -----------------------------------------------------------------------------------

def parse_pubmed_xml(xml: str) -> list[dict]:
    """pmid, title, abstract, year and journal for each article in an efetch answer."""
    papers = []
    for art in ET.fromstring(xml).iter("PubmedArticle"):
        pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
        if not pmid:
            continue
        title = "".join(art.find(".//ArticleTitle").itertext()).strip() if art.find(".//ArticleTitle") is not None else ""
        abstract = " ".join("".join(a.itertext()).strip() for a in art.findall(".//Abstract/AbstractText"))
        year = art.findtext(".//Journal/JournalIssue/PubDate/Year") or (art.findtext(".//Journal/JournalIssue/PubDate/MedlineDate") or "")[:4]
        journal = art.findtext(".//Journal/ISOAbbreviation") or art.findtext(".//Journal/Title") or ""
        papers.append({"pmid": pmid, "title": title, "abstract": abstract, "year": year or None, "journal": journal})
    return papers


_last_call = 0.0


def _get(client: httpx.Client, url: str, params: dict) -> httpx.Response:
    """One GET at NCBI's pace (about three a second without a key), retried once if it says slow down."""
    global _last_call
    for attempt in (0, 1):
        wait = 0.34 - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
        r = client.get(url, params=params)
        if r.status_code != 429 or attempt:
            r.raise_for_status()
            return r
        time.sleep(1.5)
    raise AssertionError("unreachable")


def _search(client: httpx.Client, query: str, retmax: int) -> tuple[int, list[str]]:
    r = _get(client, refdata.PUBMED_URL, params={"db": "pubmed", "term": query, "retmode": "json", "retmax": retmax, "sort": "relevance"})
    res = r.json()["esearchresult"]
    return int(res["count"]), list(res["idlist"])


def _fetch_papers(client: httpx.Client, pmids: list[str]) -> list[dict]:
    papers = []
    for i in range(0, len(pmids), 100):
        r = _get(client, EFETCH_URL, {"db": "pubmed", "id": ",".join(pmids[i:i + 100]), "retmode": "xml", "rettype": "abstract"})
        papers += parse_pubmed_xml(r.text)
    return papers


def _url(pmid: str) -> str:
    return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"


def _text(p: dict) -> str:
    title = p["title"].strip()
    return f"{title if title.endswith(('.', '?', '!')) else title + '.'} {p['abstract']}".strip()


def fetch_live(genes: list[str], symbols: list[str] | None = None, per_gene: int = PER_GENE, with_gene: str = "") -> dict:
    """Ask PubMed about each gene and read the abstracts. Raises refdata.RefDataError if PubMed cannot be reached.

    Returns the same shape the saved copy has: `genes` (count, pmids that passed the matcher, how many were set aside,
    the search URL) and `papers` (title, year, journal, url, mentions of any gene in `symbols`)."""
    genes = list(dict.fromkeys(g.upper() for g in genes if g))
    symbols = list(dict.fromkeys([*(symbols or []), *genes, *([with_gene.upper()] if with_gene else [])]))
    try:
        with httpx.Client(timeout=10, headers={"User-Agent": "lab-linker-demo"}) as client:
            found: dict[str, tuple[str, int, list[str]]] = {}
            for g in genes:
                key = f"{g}+{with_gene.upper()}" if with_gene else g
                q = f"{g}[Title/Abstract]" + (f" AND {with_gene.upper()}[Title/Abstract]" if with_gene else "") + f" AND {term()}"
                found[key] = (q, *_search(client, q, per_gene))
            pmids = list(dict.fromkeys(p for _, _, ids in found.values() for p in ids))
            raw = _fetch_papers(client, pmids) if pmids else []
    except (httpx.HTTPError, KeyError, ValueError, ET.ParseError) as exc:
        raise refdata.RefDataError(f"{type(exc).__name__}: {exc}") from exc
    papers = {}
    for p in raw:
        papers[p["pmid"]] = {"pmid": p["pmid"], "title": p["title"], "year": p["year"], "journal": p["journal"],
                             "url": _url(p["pmid"]), "mentions": find_mentions(_text(p), symbols)}
    out_genes = {}
    for key, (q, count, ids) in found.items():
        g = key.split("+")[0]
        kept = [i for i in ids if i in papers and any(m["gene"] == g for m in papers[i]["mentions"])]
        out_genes[key] = {"count": count, "pmids": kept, "set_aside": len(ids) - len(kept),
                          "url": "https://pubmed.ncbi.nlm.nih.gov/?term=" + quote(q)}
    return {"fetched_at": refdata._now(), "term": term(), "per_gene": per_gene, "symbols": symbols,
            "genes": out_genes, "papers": papers}


# --- the saved copy and the single entry point ---------------------------------------------------

def _snapshot() -> dict:
    if not SNAPSHOT.exists():
        raise refdata.RefDataError("no saved literature copy; run scripts/refresh_refdata.py")
    return json.loads(SNAPSHOT.read_text())


def lookup(gene: str, symbols: list[str], per_gene: int = PER_GENE, with_gene: str = "") -> dict:
    """Papers for one gene (optionally also naming a second one), plus `mode` (live or snapshot), `fetched_at` and any note."""
    gene, with_gene = gene.upper(), with_gene.upper()
    key = (refdata.mode(), gene, with_gene, per_gene, tuple(sorted(symbols)))
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    result, note = None, None
    if refdata.mode() in ("live", "auto"):
        try:
            result = {**fetch_live([gene], symbols, per_gene, with_gene), "mode": "live"}
        except refdata.RefDataError as exc:
            if refdata.mode() == "live":
                raise
            note = f"live lookup failed ({exc}); using the saved copy"
    if result is None:
        snap = _snapshot()
        entry = snap["genes"].get(gene)
        if entry is None:
            raise refdata.RefDataError(f"{gene} is not in the saved literature copy")
        pmids = entry["pmids"]
        if with_gene:  # the saved copy holds a few papers per gene; keep those that also name the second gene
            pmids = [p for p in pmids if any(m["gene"] == with_gene for m in snap["papers"][p]["mentions"])]
        sample = {"genes": {(f"{gene}+{with_gene}" if with_gene else gene): {**entry, "pmids": pmids}},
                  "papers": {p: snap["papers"][p] for p in pmids}}
        result = {"fetched_at": snap["fetched_at"], "term": snap["term"], "per_gene": snap["per_gene"], "symbols": snap["symbols"],
                  **sample, "mode": "snapshot", "sampled": bool(with_gene)}
    if note:
        result["note"] = note
    _CACHE[key] = (time.time(), result)
    return result


# --- the knowledge graph ---------------------------------------------------------------------

def record_in_graph(result: dict, hit_list: dict | None) -> dict:
    """Write paper nodes, gene nodes and `mentions` edges (each with PMID, URL, sentence, source). Existing ones are left alone."""
    added_p = added_e = 0
    for p in result["papers"].values():
        if not p["mentions"]:
            continue
        if db.upsert_node(f"paper:{p['pmid']}", "paper", (p["title"] or f"PMID {p['pmid']}")[:90],
                          {"pmid": p["pmid"], "title": p["title"], "year": p["year"], "journal": p["journal"], "url": p["url"],
                           "source": result["mode"], "fetched_at": result["fetched_at"]}):
            added_p += 1
        for m in p["mentions"]:
            db.upsert_node(f"gene:{m['gene']}", "gene", m["gene"], {"symbol": m["gene"]})
            try:
                eid = db.add_edge(f"paper:{p['pmid']}", f"gene:{m['gene']}", "mentions",
                                  props={"pmid": p["pmid"], "url": p["url"], "evidence": m["evidence"], "rule": m["rule"],
                                         "source": result["mode"], "fetched_at": result["fetched_at"]},
                                  created_by="literature")
            except db.OntologyViolation:
                eid = None
            added_e += 1 if eid else 0
    if hit_list:
        for sym, row in hit_list["rows"].items():
            if db.one("SELECT 1 FROM nodes WHERE id = ?", [f"gene:{sym}"]):
                try:
                    db.add_edge(f"gene:{sym}", f"file:{hit_list['file']['id']}", "screened_in", props={"row": row}, created_by="literature")
                except db.OntologyViolation:
                    pass
    if added_p or added_e:
        events.publish("graph.update", f"{added_p} paper(s) added to the knowledge graph", agent="research", papers=added_p)
        events.audit("literature", "added papers to graph", "", papers=added_p, edges=added_e, source=result["mode"])
    return {"papers_added": added_p, "edges_added": added_e}


def hit_list() -> dict | None:
    """The newest uploaded table with Gene and FDR columns: {file, rows: {SYMBOL: row number}}."""
    for f in db.query("SELECT * FROM files WHERE kind = 'table' AND status <> 'quarantined' ORDER BY uploaded_at DESC"):
        cols = {c.lower(): c for c in (f["extracted"] or {}).get("columns", [])}
        if "gene" in cols and "fdr" in cols:
            rows = {}
            for i, r in enumerate(f["extracted"]["rows"], start=1):
                g = str(r.get(cols["gene"], "")).strip().upper()
                if g:
                    rows.setdefault(g, i)
            return {"file": f, "rows": rows}
    return None


def _say_mode(res: dict) -> str:
    if res["mode"] == "live":
        return f"live from PubMed, fetched {res['fetched_at']}"
    return f"a saved copy of PubMed dated {res['fetched_at']}" + (f" ({res['note']})" if res.get("note") else "")


def find(gene: str = "", with_gene: str = "", top: int = 5) -> dict:
    """The tool: papers that mention a gene (and optionally a second one) with tauopathy, and the links written to the graph."""
    if "paper" not in ontology.node_types:
        return {"answer": "Literature links are not part of this lab's setup.", "data": {}, "sources": []}
    hl = hit_list()
    try:
        known = list(dict.fromkeys([*(hl["rows"] if hl else {}), *_snapshot()["symbols"]]))
    except refdata.RefDataError:
        known = list(hl["rows"]) if hl else []
    gene, with_gene = gene.strip().upper(), with_gene.strip().upper()
    if not gene:
        names = ", ".join((hl["rows"] if hl else dict.fromkeys(known)))
        return {"answer": "Name a gene to look up papers for." + (f" Genes in the current hit list: {names}." if names else ""),
                "data": {}, "sources": []}
    top = max(1, min(int(top), 10))
    try:
        res = lookup(gene, known, per_gene=top, with_gene=with_gene)
    except refdata.RefDataError as exc:
        return {"answer": f"I can't look up papers for {gene} right now ({exc}).", "data": {}, "sources": []}
    key = f"{gene}+{with_gene}" if with_gene else gene
    entry = res["genes"][key]
    papers = [res["papers"][p] for p in entry["pmids"]
              if not with_gene or any(m["gene"] == with_gene for m in res["papers"][p]["mentions"])][:top]
    graph = record_in_graph({**res, "papers": {p["pmid"]: p for p in papers}}, hl)
    pair = f"{gene} and {with_gene}" if with_gene else gene
    sampled = bool(res.get("sampled"))
    if sampled:  # the saved copy has no search for the pair, only a few papers saved for the first gene
        lines = [f"**{pair}** with {res['term']}: the saved copy has no search for this pair. It has a few papers saved for {gene} "
                 f"({entry['count']:,} match {gene} with {res['term']} in all). Information is {_say_mode(res)}."]
    else:
        lines = [f"**{pair}** with {res['term']} in PubMed: {entry['count']:,} papers match the search. Information is {_say_mode(res)}."]
    if papers:
        lines.append(f"The first {len(papers)} by PubMed's relevance order that really name {'both genes' if with_gene else 'the gene'}:")
    for n, p in enumerate(papers, start=1):
        mine = next(m for m in p["mentions"] if m["gene"] == gene)
        others = sorted({m["gene"] for m in p["mentions"] if m["gene"] not in (gene,)})
        lines.append(f"{n}. [PMID {p['pmid']}]({p['url']}): {p['title']} ({p['journal']}, {p['year']}). "
                     f"Sentence: \"{mine['evidence']}\"" + (f" Also names: {', '.join(others)}." if others else ""))
    if not papers:
        lines.append(f"None of the few papers saved for {gene} also names {with_gene}. A live lookup can search for the pair." if sampled
                     else "None of the papers returned could be tied to the gene by the matcher." if entry["set_aside"] else "No papers found.")
    if entry["set_aside"] and not sampled:
        lines.append(f"{entry['set_aside']} result(s) were set aside because the exact symbol was not found as this gene "
                     f"(for example a synonym such as TDP-43 for TARDBP, a mouse gene written in lower case, or another abbreviation).")
    lines.append("These are co-mentions found by matching names in titles and abstracts. They are not findings or proven relationships.")
    sources = [p["url"] for p in papers] + [entry["url"]]  # with a pair from the saved copy this is the search for the first gene
    return {"answer": "\n".join(lines),
            "data": {"mode": res["mode"], "fetched_at": res["fetched_at"], "gene": gene, "with_gene": with_gene or None,
                     "count": entry["count"], "set_aside": entry["set_aside"], "papers": papers, "graph": graph},
            "sources": sources}
