"""Load the lab ontology and enforce it.

Every value an agent proposes passes through these functions before it can be
written. They never change data silently: they return the canonical value plus
whether a person needs to approve the change.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import settings


_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212\ufe63\uff0d"), "-")


def normalize(text: str) -> str:
    """NFKC, no invisible/format characters, one kind of hyphen: what the sensitivity scan reads."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(c for c in t if unicodedata.category(c) != "Cf").translate(_DASHES)
    return t.replace("\u03bc", "\u00b5")  # NFKC turns the micro sign into Greek mu; keep units such as µM intact


@dataclass
class Resolution:
    raw: str
    canonical: str | None
    is_alias: bool = False
    known: bool = True


@dataclass
class Quantity:
    raw: str
    value: float | None
    unit: str | None
    canonical_value: float | None
    canonical_unit: str
    converted: bool = False
    ok: bool = True


@dataclass
class SensitiveHit:
    pattern: str
    match: str
    action: str
    span: tuple[int, int] = field(default=(0, 0))


class Ontology:
    def __init__(self, path: Path):
        self.path = path
        self.raw = yaml.safe_load(path.read_text())
        self.vocabulary: dict = self.raw.get("vocabulary", {})
        self.units: dict = self.raw.get("units", {})
        self.rules: dict = self.raw.get("rules", {})
        self.approvals: list[str] = self.raw.get("approvals", [])
        self.node_types: dict = self.raw.get("node_types", {})
        self.relationships: dict[str, dict] = {r["name"]: r for r in self.raw.get("relationships", [])}
        self.entities: dict = self.raw.get("entities", {})
        self.protocol_fields: dict = self.raw.get("protocol_fields", {})  # optional, per profile
        self.assay_quality: dict = self.raw.get("assay_quality", {})
        self.portals: dict = self.raw.get("portals", {})  # cohort sources, optional per profile
        self.hit_triage: dict = self.raw.get("hit_triage", {})
        self.literature: dict = self.raw.get("literature", {})
        self.sensitivity = [
            {**p, "compiled": re.compile(p["regex"])} for p in self.raw.get("sensitivity", {}).get("patterns", [])
        ]

    # --- relationships (domain/range, functional, transitive, symmetric) -------
    def rel(self, name: str) -> dict | None:
        return self.relationships.get(name)

    def flagged(self, flag: str) -> set[str]:
        return {n for n, r in self.relationships.items() if r.get(flag)}

    def validate_edge(self, src_type: str | None, rel: str, dst_type: str | None) -> str | None:
        """Return why an edge is not allowed, or None if the ontology permits it."""
        r = self.rel(rel)
        if r is None:
            return f"'{rel}' is not a relationship the ontology defines"
        if src_type is None or dst_type is None:
            return f"'{rel}' needs both ends to exist in the graph"
        src_cls, dst_cls = self.node_types.get(src_type), self.node_types.get(dst_type)
        if src_cls is None or dst_cls is None:
            return f"unknown node type ({src_type if src_cls is None else dst_type})"
        allowed = r["to"] if isinstance(r["to"], list) else [r["to"]]
        if src_cls != r["from"] or dst_cls not in allowed:
            return (f"'{rel}' links {r['from']} to {'/'.join(allowed)}, "
                    f"not {src_cls} to {dst_cls}")
        return None

    def missing_required(self, entity: str, props: dict) -> list[str]:
        """Required fields (from the ontology) that an entity record lacks."""
        keys = {"dose": "dose_value"}  # ontology field name -> property name used in the graph
        miss = []
        for f in self.entities.get(entity, {}).get("required", []):
            v = props.get(keys.get(f, f))
            if v in (None, "", []):
                miss.append(f)
        return miss

    # --- vocabulary -------------------------------------------------------
    def resolve(self, kind: str, value: str | None) -> Resolution:
        if not value:
            return Resolution(raw=value or "", canonical=None, known=False)
        v = value.strip()
        for canonical, spec in self.vocabulary.get(kind, {}).items():
            if v.lower() == canonical.lower():
                return Resolution(raw=v, canonical=canonical, is_alias=v != canonical)
            for alias in (spec or {}).get("aliases", []):
                if v.lower() == alias.lower():
                    return Resolution(raw=v, canonical=canonical, is_alias=True)
        return Resolution(raw=v, canonical=None, known=False)

    def resolve_conditions(self, text: str | None) -> list[Resolution]:
        if not text:
            return []
        parts = [p.strip() for p in re.split(r"[;,]| and ", text) if p.strip()]
        return [self.resolve("conditions", p) for p in parts]

    # --- units ------------------------------------------------------------
    def quantity(self, kind: str, raw: str | None) -> Quantity:
        spec = self.units.get(kind, {})
        canonical = spec.get("canonical", "")
        if not raw:
            return Quantity(raw="", value=None, unit=None, canonical_value=None, canonical_unit=canonical, ok=False)
        m = re.match(r"\s*(\d+(?:\.\d+)?)\s*([A-Za-zµ]+)", raw)
        if not m:
            return Quantity(raw=raw, value=None, unit=None, canonical_value=None, canonical_unit=canonical, ok=False)
        value, unit = float(m.group(1)), m.group(2)
        conversions = spec.get("conversions", {})
        key = next((k for k in conversions if k.lower() == unit.lower()), None)
        if key is None:
            return Quantity(raw=raw, value=value, unit=unit, canonical_value=None, canonical_unit=canonical, ok=False)
        factor = conversions[key]
        same = key in (canonical, "uM") if canonical == "µM" else key == canonical
        return Quantity(raw=raw, value=value, unit=key, canonical_value=round(value * factor, 6),
                        canonical_unit=canonical, converted=not same)

    # --- sensitivity ------------------------------------------------------
    def scan(self, text: str) -> list[SensitiveHit]:
        text = normalize(text)
        hits = []
        for p in self.sensitivity:
            for m in p["compiled"].finditer(text):
                hits.append(SensitiveHit(pattern=p["name"], match=m.group(0), action=p["action"], span=m.span()))
        return hits

    def redact(self, text: str) -> str:
        text = normalize(text)
        if not any(p["compiled"].search(text) for p in self.sensitivity):
            return text
        values = {re.sub(r"[\s-]+", "", m.group(1)).upper()
                  for p in self.sensitivity if p["compiled"].groups for m in p["compiled"].finditer(text)}
        for p in self.sensitivity:
            text = p["compiled"].sub(f"[{p['name']} redacted]", text)
        for v in values:  # the same identifier written without its label elsewhere in the text
            letters, digits = re.match(r"([A-Z]*)(\d*)", v).groups()
            if letters and digits:
                text = re.sub(rf"(?i)\b{letters}[\s-]*{digits}\b", "[id redacted]", text)
        return text

    def redact_obj(self, obj):
        """Redact every string inside nested data."""
        if isinstance(obj, str):
            return self.redact(obj)
        if isinstance(obj, dict):
            return {k: self.redact_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.redact_obj(v) for v in obj]
        return obj

    def as_dict(self) -> dict:
        return {k: v for k, v in self.raw.items()}


ontology = Ontology(Path(settings.ontology_path))
