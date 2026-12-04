"""DuckDB storage: the catalog and the knowledge graph live in ordinary tables.

nodes + edges form the graph; files, measurements, flags, datasets, jobs and audit
hold everything else. One connection, guarded by a lock (DuckDB connections are
not thread-safe, and the pipeline runs in background threads).
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from typing import Any

import duckdb

from .config import settings

_lock = threading.RLock()
_con: duckdb.DuckDBPyConnection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
  id VARCHAR PRIMARY KEY, batch_id VARCHAR, site VARCHAR, filename VARCHAR, path VARCHAR,
  kind VARCHAR, size BIGINT, sha256 VARCHAR, sensitivity VARCHAR, status VARCHAR,
  uploaded_by VARCHAR, uploaded_at DOUBLE, extracted VARCHAR
);
CREATE TABLE IF NOT EXISTS nodes (
  id VARCHAR PRIMARY KEY, type VARCHAR, label VARCHAR, props VARCHAR, created_at DOUBLE
);
CREATE TABLE IF NOT EXISTS edges (
  id VARCHAR PRIMARY KEY, src VARCHAR, dst VARCHAR, rel VARCHAR, status VARCHAR,
  props VARCHAR, created_by VARCHAR, created_at DOUBLE
);
CREATE TABLE IF NOT EXISTS measurements (
  id VARCHAR PRIMARY KEY, experiment VARCHAR, condition VARCHAR, replicate INTEGER,
  source_file VARCHAR, metric VARCHAR, value DOUBLE, unit VARCHAR, method VARCHAR,
  dataset_id VARCHAR, status VARCHAR, created_at DOUBLE
);
CREATE TABLE IF NOT EXISTS flags (
  id VARCHAR PRIMARY KEY, kind VARCHAR, rule VARCHAR, severity VARCHAR, title VARCHAR,
  detail VARCHAR, target VARCHAR, proposal VARCHAR, status VARCHAR, agent VARCHAR,
  created_at DOUBLE, decided_by VARCHAR, decided_at DOUBLE, comment VARCHAR
);
CREATE TABLE IF NOT EXISTS datasets (
  id VARCHAR PRIMARY KEY, name VARCHAR, kind VARCHAR, parents VARCHAR, params VARCHAR,
  summary VARCHAR, status VARCHAR, created_by VARCHAR, created_at DOUBLE
);
CREATE TABLE IF NOT EXISTS jobs (
  id VARCHAR PRIMARY KEY, type VARCHAR, params VARCHAR, status VARCHAR, requested_by VARCHAR,
  log VARCHAR, result VARCHAR, dataset_id VARCHAR, created_at DOUBLE, finished_at DOUBLE
);
CREATE TABLE IF NOT EXISTS batches (
  id VARCHAR PRIMARY KEY, site VARCHAR, actor VARCHAR, mode VARCHAR, props VARCHAR, created_at DOUBLE
);
CREATE TABLE IF NOT EXISTS audit (
  seq BIGINT, ts DOUBLE, actor VARCHAR, action VARCHAR, target VARCHAR, detail VARCHAR
);
"""


def con() -> duckdb.DuckDBPyConnection:
    global _con
    if _con is None:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        _con = duckdb.connect(str(settings.db_path))
        _con.execute(SCHEMA)
    return _con


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def execute(sql: str, params: list | tuple = ()) -> None:
    with _lock:
        con().execute(sql, params)


def query(sql: str, params: list | tuple = ()) -> list[dict[str, Any]]:
    with _lock:
        cur = con().execute(sql, params)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall()
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        for k in ("props", "proposal", "params", "parents", "result", "extracted", "detail", "summary"):
            if k in d and isinstance(d[k], str) and d[k][:1] in "[{":
                try:
                    d[k] = json.loads(d[k])
                except json.JSONDecodeError:
                    pass
        out.append(d)
    return out


def one(sql: str, params: list | tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def dumps(obj: Any) -> str:
    return json.dumps(obj, default=str)


# --- graph helpers -------------------------------------------------------

def upsert_node(node_id: str, type_: str, label: str, props: dict | None = None) -> bool:
    """Create a node, or merge props into an existing one. Returns True if new."""
    with _lock:
        existing = one("SELECT props FROM nodes WHERE id = ?", [node_id])
        if existing:
            merged = {**(existing["props"] or {}), **(props or {})}
            execute("UPDATE nodes SET props = ?, label = ? WHERE id = ?", [dumps(merged), label, node_id])
            return False
        execute("INSERT INTO nodes VALUES (?, ?, ?, ?, ?)", [node_id, type_, label, dumps(props or {}), time.time()])
        return True


class OntologyViolation(ValueError):
    """An edge the ontology does not allow. Nothing is written."""


def check_edge(src: str, dst: str, rel: str) -> str | None:
    """Why this edge would break the ontology (domain/range, functional), or None."""
    from .ontology import ontology  # local import: ontology -> config only, but keeps db importable alone

    if src == dst:
        return "a node cannot be linked to itself"
    a, b = one("SELECT type FROM nodes WHERE id = ?", [src]), one("SELECT type FROM nodes WHERE id = ?", [dst])
    why = ontology.validate_edge(a["type"] if a else None, rel, b["type"] if b else None)
    if why:
        return why
    if rel in ontology.flagged("functional"):
        other = one("SELECT dst FROM edges WHERE src = ? AND rel = ? AND dst <> ? AND status <> 'rejected'", [src, rel, dst])
        if other:
            return f"'{rel}' allows one target per source; {src} already points to {other['dst']}"
    return None


def add_edge(src: str, dst: str, rel: str, status: str = "approved", props: dict | None = None,
             created_by: str = "system") -> str | None:
    with _lock:
        if one("SELECT id FROM edges WHERE src = ? AND dst = ? AND rel = ?", [src, dst, rel]):
            return None
        from .ontology import ontology
        if rel in ontology.flagged("symmetric") and one(
                "SELECT id FROM edges WHERE src = ? AND dst = ? AND rel = ?", [dst, src, rel]):
            return None  # A-B and B-A are the same link
        why = check_edge(src, dst, rel)
        if why:
            raise OntologyViolation(why)
        props = {"rule": "ontology.relationships", **(props or {})}
        eid = new_id("e")
        execute("INSERT INTO edges VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [eid, src, dst, rel, status, dumps(props or {}), created_by, time.time()])
        return eid


def lineage(node_id: str) -> list[dict]:
    """Everything a node was derived from, following transitive relationships (e.g. derived_from)."""
    from .ontology import ontology

    rels = list(ontology.flagged("transitive"))
    seen, order, frontier = {node_id}, [], [node_id]
    while frontier:
        marks = ",".join("?" * len(rels))
        nxt = []
        for e in query(f"SELECT dst FROM edges WHERE src IN ({','.join('?' * len(frontier))}) "
                       f"AND rel IN ({marks}) AND status <> 'rejected'", [*frontier, *rels]):
            if e["dst"] not in seen:
                seen.add(e["dst"]); nxt.append(e["dst"])
        order += nxt; frontier = nxt
    if not order:
        return []
    return query(f"SELECT id, type, label FROM nodes WHERE id IN ({','.join('?' * len(order))})", order)


def reset_storage() -> None:
    """Delete all data (used by the demo reset)."""
    global _con
    with _lock:
        if _con is not None:
            _con.close()
            _con = None
        for p in (settings.db_path, settings.raw_dir, settings.derived_dir, settings.data_dir / "jobs", settings.data_dir / "incoming"):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()
        settings.raw_dir.mkdir(parents=True, exist_ok=True)
        settings.derived_dir.mkdir(parents=True, exist_ok=True)
        con()
