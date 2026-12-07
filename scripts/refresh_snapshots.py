#!/usr/bin/env python3
"""Refresh the dated copies of public-database answers, safely.

    scripts/refresh_snapshots.sh            fetch live into a scratch folder, check, print what changed. Changes nothing committed.
    scripts/refresh_snapshots.sh --apply    the same, and if every check passes, replace data/refdata_snapshot.json and
                                            data/literature_snapshot.json (a person then reviews `git diff` and commits)

Nothing else writes these two files: the API and the agents only read them. The checks (also used by the offline test):
  - no gene of the old copy is missing, and the gene list in the new literature copy still covers the old one
  - the new literature copy has at least 80% of the old paper count
  - every paper has a PubMed ID equal to its key and a link, and every gene-to-paper edge points at a paper that exists
    and carries the sentence that supports it
Losing a value for a gene (for example brain cell types) is reported as a warning, not a failure: the databases do change.
Only gene symbols and a disease identifier or word are sent out.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "data" / "refdata_snapshot.json"
LIT = ROOT / "data" / "literature_snapshot.json"
MIN_PAPER_SHARE = 0.8
GENE_KEYS = ("symbol", "protein", "target", "pubmed", "expression")


def check_refdata(new: dict, old: dict | None) -> tuple[list[str], list[str]]:
    """Return (failures, warnings) for a reference snapshot, compared with the previous one when given."""
    fails, warns = [], []
    for k in ("fetched_at", "disease", "genes"):
        if k not in new:
            fails.append(f"refdata: missing '{k}'")
    genes = new.get("genes") or {}
    if not genes:
        fails.append("refdata: no genes")
    for s, g in genes.items():
        miss = [k for k in GENE_KEYS if k not in g]
        if miss:
            fails.append(f"refdata: {s} lacks {miss}")
    if old:
        lost = sorted(set(old.get("genes", {})) - set(genes))
        if lost:
            fails.append(f"refdata: genes lost: {lost}")
        for s, og in old.get("genes", {}).items():
            for k in ("protein", "target", "pubmed", "expression"):
                if og.get(k) and s in genes and not genes[s].get(k):
                    warns.append(f"refdata: {s} no longer has '{k}'")
    return fails, warns


def check_literature(new: dict, old: dict | None) -> tuple[list[str], list[str]]:
    fails, warns = [], []
    for k in ("fetched_at", "term", "symbols", "genes", "papers"):
        if k not in new:
            fails.append(f"literature: missing '{k}'")
    papers, genes = new.get("papers") or {}, new.get("genes") or {}
    for key, p in papers.items():
        if not p.get("pmid") or str(p["pmid"]) != str(key):
            fails.append(f"literature: paper {key} has no matching PubMed ID")
        if not p.get("url"):
            fails.append(f"literature: paper {key} has no link")
        for m in p.get("mentions", []):
            if not m.get("gene") or not m.get("evidence"):
                fails.append(f"literature: paper {key} has a gene link without a gene or a supporting sentence")
    for s, g in genes.items():
        for pm in g.get("pmids", []):
            if str(pm) not in papers:
                fails.append(f"literature: {s} points at PMID {pm}, which is not in the paper list")
    if old:
        lost = sorted(set(old.get("symbols", [])) - set(new.get("symbols", [])))
        if lost:
            fails.append(f"literature: genes lost: {lost}")
        n_old, n_new = len(old.get("papers", {})), len(papers)
        if n_old and n_new < MIN_PAPER_SHARE * n_old:
            fails.append(f"literature: papers dropped from {n_old} to {n_new} (more than {round((1 - MIN_PAPER_SHARE) * 100)}% fewer)")
    return fails, warns


def diff_summary(new_ref: dict, old_ref: dict, new_lit: dict, old_lit: dict) -> list[str]:
    out = []
    og, ng = old_ref.get("genes", {}), new_ref.get("genes", {})
    out.append(f"refdata: {len(og)} -> {len(ng)} genes; fetched {old_ref.get('fetched_at')} -> {new_ref.get('fetched_at')}")
    for s in sorted(set(og) & set(ng)):
        a, b = og[s], ng[s]
        ch = []
        ca, cb = (a.get("pubmed") or {}).get("count"), (b.get("pubmed") or {}).get("count")
        if ca != cb:
            ch.append(f"PubMed count {ca} -> {cb}")
        sa, sb = (a.get("target") or {}).get("association"), (b.get("target") or {}).get("association")
        if sa != sb:
            ch.append(f"Open Targets score {sa} -> {sb}")
        if (a.get("expression") or {}).get("top") != (b.get("expression") or {}).get("top"):
            ch.append(f"top brain cell type {(a.get('expression') or {}).get('top')} -> {(b.get('expression') or {}).get('top')}")
        if ch:
            out.append(f"  {s}: " + "; ".join(ch))
    op, np_ = set(old_lit.get("papers", {})), set(new_lit.get("papers", {}))
    out.append(f"literature: {len(op)} -> {len(np_)} papers ({len(np_ - op)} new, {len(op - np_)} gone); "
               f"fetched {old_lit.get('fetched_at')} -> {new_lit.get('fetched_at')}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="replace the committed copies when every check passes")
    ap.add_argument("--out", help="scratch folder for the new copies (default: a temporary folder)")
    a = ap.parse_args()

    sys.path.insert(0, str(ROOT / "api"))
    from app import literature, refdata  # noqa: E402

    scratch = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="lablinker-snapshots-"))
    scratch.mkdir(parents=True, exist_ok=True)
    genes = [r["Gene"] for r in csv.DictReader(open(ROOT / "demo_data_tau" / "hits" / "synthetic_screen_hits.csv"))]
    old_ref, old_lit = json.loads(REF.read_text()), json.loads(LIT.read_text())

    new_ref = refdata.fetch_live(genes)
    new_lit = literature.fetch_live(genes, symbols=genes)
    (scratch / REF.name).write_text(json.dumps(new_ref, indent=1, ensure_ascii=False) + "\n")
    (scratch / LIT.name).write_text(json.dumps(new_lit, indent=1, ensure_ascii=False) + "\n")

    fails, warns = [], []
    for f, w in (check_refdata(new_ref, old_ref), check_literature(new_lit, old_lit)):
        fails += f
        warns += w
    print(f"new copies written to {scratch} (committed files untouched)")
    print("\n".join(diff_summary(new_ref, old_ref, new_lit, old_lit)))
    for w in warns:
        print("WARNING:", w)
    if fails:
        print("\nFAILED, nothing replaced:")
        print("\n".join("  - " + f for f in fails))
        return 1
    if not a.apply:
        print("\nAll checks passed. Re-run with --apply to replace the committed copies, then review `git diff` before committing.")
        return 0
    shutil.copyfile(scratch / REF.name, REF)
    shutil.copyfile(scratch / LIT.name, LIT)
    print("\nAll checks passed. Replaced data/refdata_snapshot.json and data/literature_snapshot.json. Review `git diff`, then commit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
