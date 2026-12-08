"""Guardrails between an agent's tool request and the data it gets back.

An agent loop is: model asks for a tool -> code runs it -> result goes back to the model.
The two seams are where a symbolic check belongs, because the model on either side is
probabilistic and these checks are not:

  validate_input   the *shape* of the request (types, ranges, patterns, no unknown fields)
  validate_output  the *meaning* of the result (well-formed, traceable to sources, nothing sensitive)

Failures are refused with a reason the agent can read and correct, never silently repaired.
"""

from __future__ import annotations

import json
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import db
from .ontology import ontology


class ToolInputError(ValueError):
    pass


class ToolOutputError(ValueError):
    pass


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FindExperiment(_Args):
    query: str = Field("", max_length=300)


class CompareExperiments(_Args):
    a: Optional[str] = Field(None, pattern=r"^EXP-[A-Z]-\d{3,}$")
    b: Optional[str] = Field(None, pattern=r"^EXP-[A-Z]-\d{3,}$")
    dataset_id: Optional[str] = Field(None, pattern=r"^ds_[0-9a-f]{6,}$")


class Recalculate(_Args):
    experiment: str = Field("", max_length=80)
    condition: str = Field("treated", max_length=40)
    drop: str = Field("", max_length=200)
    use_table: str = Field("", max_length=200)


class FindProtocol(_Args):
    query: str = Field("", max_length=300)
    field: str = Field("", max_length=60, pattern=r"^[A-Za-z _-]*$")


class BuildCohort(_Args):
    diagnosis: str = Field("PSP", max_length=40, pattern=r"^[A-Za-z0-9 ()-]*$")
    basis: str = Field("any", max_length=20, pattern=r"^[a-z]*$")
    require: str = Field("", max_length=80, pattern=r"^[a-z_, ]*$")
    requested_by: str = Field("scientist", max_length=80)


class TriageHits(_Args):
    query: str = Field("", max_length=120, pattern=r"^[\w .-]*$")
    top: int = Field(10, ge=1, le=25)


class FindLiterature(_Args):
    gene: str = Field("", max_length=15, pattern=r"^[A-Za-z0-9-]*$")
    with_gene: str = Field("", max_length=15, pattern=r"^[A-Za-z0-9-]*$")
    top: int = Field(5, ge=1, le=10)


class NoArgs(_Args):
    pass


class DraftReport(_Args):
    requested_by: str = Field("Research assistant", max_length=80)


class GraphNeighbors(_Args):
    node: str = Field(..., pattern=r"^[a-z_]+:[\w .:+-]{1,100}$")


class RunRecount(_Args):
    threshold_factor: float = Field(2.5, ge=1.0, le=10.0)
    wait: bool = False
    requested_by: str = Field("scientist", max_length=80)


INPUT_MODELS: dict[str, type[_Args]] = {
    "find_experiment": FindExperiment,
    "compare_experiments": CompareExperiments,
    "recalculate": Recalculate,
    "find_protocol": FindProtocol,
    "build_cohort": BuildCohort,
    "triage_hits": TriageHits,
    "find_literature": FindLiterature,
    "check_data": NoArgs,
    "draft_report": DraftReport,
    "graph_neighbors": GraphNeighbors,
    "run_recount": RunRecount,
}


def validate_input(name: str, args: dict | None) -> dict:
    """Return clean, typed arguments or raise ToolInputError saying what to fix."""
    given = {k: v for k, v in (args or {}).items() if v not in (None, "")}
    try:
        clean = INPUT_MODELS[name](**given).model_dump(exclude_none=True)
    except ValidationError as exc:
        why = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors())
        raise ToolInputError(f"{name} refused the request ({why})") from exc
    for k, v in clean.items():
        if isinstance(v, str) and ontology.scan(v):
            raise ToolInputError(f"{name} refused '{k}': it looks like personal information, which tools never take")
    if name == "graph_neighbors" and not db.one("SELECT 1 FROM nodes WHERE id = ?", [clean["node"]]):
        raise ToolInputError(f"graph_neighbors: no node '{clean['node']}' in the graph")
    # Only send fields the caller actually supplied (defaults stay the tool's own).
    return {k: v for k, v in clean.items() if k in given}


def validate_output(name: str, result: dict) -> tuple[dict, list[str]]:
    """Check a tool result before an agent sees it. Returns (result, notes); raises if unusable."""
    notes: list[str] = []
    if not isinstance(result, dict) or not isinstance(result.get("answer"), str):
        raise ToolOutputError(f"{name} returned no answer text")
    sources = result.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        raise ToolOutputError(f"{name} returned malformed sources")
    # Traceability: a result that carries data must say where it came from.
    if result.get("data") and not sources and name != "run_recount":
        raise ToolOutputError(f"{name} returned data with no sources, so it cannot be cited")
    # Sensitivity: nothing that looks like a personal identifier leaves the API.
    leaves = json.dumps({"a": result["answer"], "d": result.get("data", {}), "s": sources}, default=str, ensure_ascii=False)
    hits = ontology.scan(leaves) + ontology.scan(result["answer"] + " " + " ".join(sources))
    redacted = ontology.redact_obj({"answer": result["answer"], "data": json.loads(json.dumps(result.get("data", {}), default=str)),
                                    "sources": sources})
    if redacted != {"answer": result["answer"], "data": json.loads(json.dumps(result.get("data", {}), default=str)),
                    "sources": sources}:
        result = {**result, **redacted}
        notes.append("redacted " + (", ".join(sorted({h.pattern for h in hits})) or "identifier values"))
    return result, notes
