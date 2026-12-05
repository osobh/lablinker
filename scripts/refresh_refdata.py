#!/usr/bin/env python3
"""Make the dated copy of public-database answers that the app falls back on (data/refdata_snapshot.json).

Run it with network access whenever the demo gene list changes or the copy gets old:
    python scripts/refresh_refdata.py
Only gene symbols and a disease identifier are sent out. The result is committed, so tests and CI never
need the network and the demo has a fallback.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app import refdata  # noqa: E402

genes = [r["Gene"] for r in csv.DictReader(open(ROOT / "demo_data_tau" / "hits" / "synthetic_screen_hits.csv"))]
snap = refdata.fetch_live(genes)
refdata.SNAPSHOT.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n")
print(f"saved {len(snap['genes'])} genes, fetched {snap['fetched_at']} -> {refdata.SNAPSHOT}")
