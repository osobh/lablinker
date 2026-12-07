"""Literature links and brain cell-type expression (P25, P26). Offline: the saved copies only, never the network.

Run from the api/ folder in its own process, like the rest of tests_tau:
    LAB_PROFILE=tau python -m pytest -q tests_tau
"""

import json
import os
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ["LAB_REFDATA"] = "snapshot"  # never the network in tests
os.environ["LAB_DEMO_PACE"] = "0"
os.environ["LAB_AUTH"] = "off"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, literature, refdata  # noqa: E402
from app.main import app  # noqa: E402
from app.ontology import ontology  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo_data_tau"
HITS = DEMO / "hits" / "synthetic_screen_hits.csv"
SYMBOLS = ["GRN", "MAPT", "APOE", "GBA1", "VCP", "TARDBP"]


def genes_in(text, symbols=SYMBOLS):
    return {m["gene"]: m for m in literature.find_mentions(text, symbols)}


# --- the matcher: what counts as a mention, and what must not ------------------------------------

def test_an_abbreviation_with_another_meaning_is_not_the_gene():
    """GRN is also 'gene regulatory network'. An abstract using it that way must not be linked to the gene."""
    text = ("Gene regulatory network (GRN) inference from single-cell data. We build a GRN for each cell type "
            "and compare GRN structure across tissues.")
    assert genes_in(text) == {}


def test_the_real_gene_is_still_found_in_the_same_spellings_papers_use():
    named = genes_in("Progranulin (GRN) haploinsufficiency causes frontotemporal dementia.")
    assert named["GRN"]["rule"].startswith("symbol and the name 'progranulin'")
    listed = genes_in("Risk alleles were found in GRN, TMEM106B and APOE.")
    assert set(listed) == {"GRN", "APOE"} and listed["GRN"]["rule"] == "symbol in a sentence about genes or variants"
    assert "GRN" in genes_in("Carriers of GRN mutations were studied.")


def test_symbols_are_whole_upper_case_words_and_aliases_map_to_the_gene():
    assert genes_in("The GRNs of both tissues were compared and a grn was drawn.") == {}  # plural, lower case
    assert "MAPT" not in genes_in("The MAPTX locus is unrelated.")  # a longer word that starts with the symbol
    assert genes_in("Mouse Grn knockout animals") == {}  # the mouse gene is written differently on purpose
    assert "GBA1" in genes_in("TTT was faster in GBA1-associated Parkinson's disease.")
    assert "GBA1" in genes_in("Glucocerebrosidase variants (GBA) raise risk.")  # alias from the ontology
    # each match carries the sentence it came from
    assert genes_in("First sentence. MAPT variants alter splicing.")["MAPT"]["evidence"] == "MAPT variants alter splicing."


PUBMED_XML = """<?xml version="1.0"?><PubmedArticleSet><PubmedArticle><MedlineCitation><PMID Version="1">111</PMID>
<Article><Journal><JournalIssue><PubDate><Year>2026</Year></PubDate></JournalIssue><ISOAbbreviation>J Test</ISOAbbreviation></Journal>
<ArticleTitle>Tau and <i>MAPT</i> splicing.</ArticleTitle>
<Abstract><AbstractText Label="A">First part.</AbstractText><AbstractText>MAPT exon 10 is skipped.</AbstractText></Abstract>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""


def test_pubmed_xml_is_read_with_inline_markup_and_split_abstracts():
    [p] = literature.parse_pubmed_xml(PUBMED_XML)
    assert (p["pmid"], p["year"], p["journal"]) == ("111", "2026", "J Test")
    assert p["title"] == "Tau and MAPT splicing." and p["abstract"] == "First part. MAPT exon 10 is skipped."


# --- the saved copies ------------------------------------------------------------------------------

def test_the_saved_literature_copy_is_complete_and_every_link_has_its_receipt():
    snap = json.loads(literature.SNAPSHOT.read_text())
    assert snap["fetched_at"] and snap["term"] == "tauopathy" and len(snap["genes"]) == 20
    for g, e in snap["genes"].items():
        assert set(e) >= {"count", "pmids", "set_aside", "url"} and e["url"].startswith("https://pubmed.ncbi.nlm.nih.gov/"), g
        for pmid in e["pmids"]:  # a paper listed for a gene really names that gene, by our own matcher's record
            assert any(m["gene"] == g for m in snap["papers"][pmid]["mentions"]), (g, pmid)
    for pmid, p in snap["papers"].items():
        assert p["url"] == f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" and p["title"]
        for m in p["mentions"]:
            assert m["gene"] in snap["symbols"] and m["evidence"] and m["rule"], (pmid, m)
    assert "abstract" not in next(iter(snap["papers"].values()))  # only the sentences behind links are kept


def test_the_saved_expression_is_brain_cell_types_only_with_a_link():
    genes = json.loads(refdata.SNAPSHOT.read_text())["genes"]
    assert all("expression" in g for g in genes.values())
    mapt = genes["MAPT"]["expression"]
    assert mapt["url"].startswith("https://www.proteinatlas.org/") and mapt["cell_types"]
    assert not {"Podocytes", "Proximal tubule cells"} & set(mapt["cell_types"])  # kidney cells are dropped
    assert all(v >= 0 for v in mapt["cell_types"].values()) and mapt["top"] == next(iter(mapt["cell_types"]))
    assert genes["MOBP"]["expression"]["top"] == "Oligodendrocytes"


# --- the tools --------------------------------------------------------------------------------------

def wait_batch(c, batch):
    import time
    end = time.time() + 60
    while time.time() < end:
        if any(e["type"] == "batch.finished" and e["data"].get("batch_id") == batch for e in c.get("/api/events/recent").json()):
            return
        time.sleep(0.3)
    raise AssertionError("batch did not finish")


def upload_hits(c):
    wait_batch(c, c.post("/api/uploads", files=[("files", (HITS.name, HITS.read_bytes()))], data={"site": "H"}).json()["batch_id"])


def lit(c, **args):
    return c.post("/api/tools/find_literature", json={"args": args}).json()


def test_find_literature_gives_papers_with_receipts_and_writes_the_graph():
    assert "paper" in ontology.node_types
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_hits(c)
        r = lit(c, gene="MAPT", top=3)
        d = r["data"]
        assert d["mode"] == "snapshot" and "saved copy" in r["answer"] and d["fetched_at"]
        assert d["count"] > 1000 and 1 <= len(d["papers"]) <= 3
        assert "co-mentions" in r["answer"] and "not findings" in r["answer"]
        for p in d["papers"]:
            assert f"PMID {p['pmid']}" in r["answer"] and p["url"] in r["sources"]
        # the links are in the knowledge graph, each edge with PMID, URL, sentence and where it came from
        edges = db.query("SELECT * FROM edges WHERE rel = 'mentions'")
        assert edges and d["graph"]["edges_added"] == len(edges)
        for e in edges:
            assert e["src"].startswith("paper:") and e["dst"].startswith("gene:")
            assert e["props"]["pmid"] and e["props"]["url"].startswith("https://") and e["props"]["evidence"] and e["props"]["source"] == "snapshot"
        # a gene on the uploaded hit list is tied to its file and row
        screened = db.query("SELECT * FROM edges WHERE rel = 'screened_in' AND src = 'gene:MAPT'")
        assert screened and screened[0]["props"]["row"] == 1
        # asking again adds nothing twice
        assert lit(c, gene="MAPT", top=3)["data"]["graph"] == {"papers_added": 0, "edges_added": 0}


def test_two_genes_together_and_the_things_that_must_be_refused():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_hits(c)
        both = lit(c, gene="MAPT", with_gene="APOE")
        assert all({"MAPT", "APOE"} <= {m["gene"] for m in p["mentions"]} for p in both["data"]["papers"])
        assert "no search for this pair" in both["answer"] and "papers match the search" not in both["answer"]
        assert "Name a gene" in lit(c)["answer"] and "MAPT" in lit(c)["answer"]
        assert "not in the saved literature copy" in lit(c, gene="ZZZ9")["answer"]
        for bad in ({"gene": "MAPT; drop"}, {"gene": "A" * 40}, {"top": 99}, {"gene": "MAPT", "extra": 1}):
            assert c.post("/api/tools/find_literature", json={"args": bad}).status_code == 422, bad


def test_triage_shows_brain_cell_types_with_their_source():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_hits(c)
        r = c.post("/api/tools/triage_hits", json={"args": {"top": 25}}).json()
        by = {g["gene"]: g for g in r["data"]["genes"]}
        assert by["MOBP"]["expression"]["top"] == "Oligodendrocytes" and "Human Protein Atlas" in r["answer"]
        gap = by["GAPDH"]["expression"]  # none listed as enriched: said so, not invented
        assert gap["cell_types"] == {} and "no brain cell type listed as enriched" in r["answer"]
        assert any("proteinatlas.org" in u for u in r["sources"])


def test_when_pubmed_is_down_auto_mode_uses_the_saved_copy_and_live_mode_fails_loudly(monkeypatch):
    def down(*a, **k):
        raise refdata.RefDataError("ConnectError: no network")

    monkeypatch.setattr(literature, "fetch_live", down)
    literature._CACHE.clear()
    monkeypatch.setattr(refdata, "mode", lambda: "auto")
    res = literature.lookup("MAPT", SYMBOLS)
    assert res["mode"] == "snapshot" and "using the saved copy" in res["note"]
    monkeypatch.setattr(refdata, "mode", lambda: "live")
    literature._CACHE.clear()
    with pytest.raises(refdata.RefDataError):
        literature.lookup("MAPT", SYMBOLS)


def test_the_built_in_helper_routes_literature_questions():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        upload_hits(c)
        out = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Which papers mention MAPT and BIN1 together?"}]}).json()
        call = out["tool_calls"][0]
        assert out["mode"] == "local" and call["name"] == "find_literature"
        assert call["args"] == {"gene": "MAPT", "with_gene": "BIN1"}
        assert "PMID" in out["content"] or "also names BIN1" in out["content"]


# --- snapshot refresh checks (P35): offline, on the committed copies and on deliberately broken ones -------------------

def _refresh_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("refresh_snapshots", Path(__file__).resolve().parents[2] / "scripts" / "refresh_snapshots.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_committed_snapshots_pass_their_own_checks():
    r = _refresh_module()
    ref, lit = json.loads(r.REF.read_text()), json.loads(r.LIT.read_text())
    assert r.check_refdata(ref, ref)[0] == []
    assert r.check_literature(lit, lit)[0] == []


def test_broken_snapshots_are_rejected():
    import copy
    r = _refresh_module()
    ref, lit = json.loads(r.REF.read_text()), json.loads(r.LIT.read_text())
    # a gene lost
    bad = copy.deepcopy(ref)
    bad["genes"].pop(next(iter(bad["genes"])))
    assert any("genes lost" in f for f in r.check_refdata(bad, ref)[0])
    # a paper without a PubMed ID, and a link to a paper that is not there
    bad = copy.deepcopy(lit)
    k = next(iter(bad["papers"]))
    bad["papers"][k]["pmid"] = ""
    assert any("PubMed ID" in f for f in r.check_literature(bad, lit)[0])
    bad = copy.deepcopy(lit)
    bad["genes"][next(iter(bad["genes"]))]["pmids"].append("99999999")
    assert any("not in the paper list" in f for f in r.check_literature(bad, lit)[0])
    # a gene link without its supporting sentence
    bad = copy.deepcopy(lit)
    p = next(p for p in bad["papers"].values() if p["mentions"])
    p["mentions"][0]["evidence"] = ""
    assert any("supporting sentence" in f for f in r.check_literature(bad, lit)[0])
    # more than 20% of the papers gone
    bad = copy.deepcopy(lit)
    for key in list(bad["papers"])[: len(bad["papers"]) // 4 + 1]:
        bad["papers"].pop(key)
    for g in bad["genes"].values():
        g["pmids"] = [p for p in g["pmids"] if p in bad["papers"]]
    assert any("dropped" in f for f in r.check_literature(bad, lit)[0])
