#!/usr/bin/env python3
"""Make the dated copies of public-database answers that the app falls back on.

    python scripts/refresh_refdata.py

Writes two files, committed so tests and CI never need the network and the demo has a fallback:
  data/refdata_snapshot.json     UniProt, Open Targets, PubMed counts and Human Protein Atlas brain cell types, per gene
  data/literature_snapshot.json  a few PubMed papers per gene, each with the sentences that tie it to genes
Only gene symbols and a disease identifier or word are sent out. Run it with network access whenever the demo
gene list changes or the copies get old.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app import literature, refdata  # noqa: E402

genes = [r["Gene"] for r in csv.DictReader(open(ROOT / "demo_data_tau" / "hits" / "synthetic_screen_hits.csv"))]
snap = refdata.fetch_live(genes)
refdata.SNAPSHOT.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n")
print(f"saved {len(snap['genes'])} genes, fetched {snap['fetched_at']} -> {refdata.SNAPSHOT}")

lit = literature.fetch_live(genes, symbols=genes)
literature.SNAPSHOT.write_text(json.dumps(lit, indent=1, ensure_ascii=False) + "\n")
linked = sum(1 for p in lit["papers"].values() if p["mentions"])
print(f"saved {len(lit['papers'])} papers ({linked} with at least one gene link) for {len(lit['genes'])} genes -> {literature.SNAPSHOT}")
