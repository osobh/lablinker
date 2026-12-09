"""Lab Linker API.

Run: uvicorn app.main:app --reload --port 8000   (from the api/ folder)
Docs: http://localhost:8000/docs
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from . import auth, cohort, db, events, extract, feedback, guard, jobs, openclaw, pipeline, review, tools, verify
from .agents import AGENTS
from .config import ROOT, settings
from .ontology import ontology

app = FastAPI(title="Lab Linker API", version="1.0.0",
              description="Agentic data processing, knowledge graph and tools for a multi-site research lab.",
              dependencies=[Depends(auth.gate)])
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_methods=["*"],
                   allow_headers=["*"])


def require_key() -> None:
    """Kept for route signatures: authentication now happens app-wide in auth.gate."""


class Login(BaseModel):
    name: str
    password: str


@app.post("/api/login")
def login(body: Login) -> dict:
    token = auth.login(body.name, body.password)
    return {"token": token, "name": auth.clean_name(body.name)}


@app.get("/api/auth")
def auth_info(request: Request) -> dict:
    """Public: does the UI need a login, and who am I?"""
    p = auth.principal(request)
    return {"required": auth.enabled(), "name": p.name if p and p.kind == "human" else None,
            "kind": p.kind if p else None}


@app.on_event("startup")
def startup() -> None:
    if auth.enabled():
        auth.password()  # prints a generated password if none is configured
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    settings.derived_dir.mkdir(parents=True, exist_ok=True)
    db.con()
    if not db.query("SELECT id FROM nodes LIMIT 1") and (settings.demo_data_dir / "site_a").exists():
        _load_baseline()


def _load_baseline() -> None:
    pace = settings.demo_pace
    object.__setattr__(settings, "demo_pace", 0)
    try:
        pipeline.ingest_folder("A", settings.demo_data_dir / "site_a", actor="Site A (baseline import)", local=True)
    finally:
        object.__setattr__(settings, "demo_pace", pace)


# --- status and demo controls ----------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "time": time.time()}


@app.get("/api/status")
def status() -> dict:
    count = lambda sql: db.one(sql)["n"]  # noqa: E731
    return {
        "files": count("SELECT count(*) n FROM files"),
        "experiments": count("SELECT count(*) n FROM nodes WHERE type = 'experiment'"),
        "nodes": count("SELECT count(*) n FROM nodes"),
        "edges": count("SELECT count(*) n FROM edges"),
        "open_flags": count("SELECT count(*) n FROM flags WHERE status = 'open'"),
        "datasets": count("SELECT count(*) n FROM datasets WHERE kind = 'derived'"),
        "openclaw": openclaw.status(),
        "demo_pace": settings.demo_pace,
        "profile": settings.profile,
    }


@app.post("/api/demo/reset", dependencies=[Depends(auth.human)])
def demo_reset() -> dict:
    """Wipe everything and reload Site A's baseline, so the demo can be replayed."""
    db.reset_storage()
    events.clear()
    _load_baseline()
    events.publish("demo.reset", "Demo reset: Site A baseline loaded", agent=None)
    verify.forget_all()
    return status()


# Sample sets the upload page can stage: id -> (site letter, folder, plain label, what it is). The first is the
# main demo; the others exist only when the folder does (the tau profile generates them).
SAMPLE_SETS = {
    "site_b": ("B", "site_b", "Site B's files", "Pictures, notes, a chart and its table"),
    "imaging": ("C", "site_c", "An imaging archive export", "Scans and scan settings in research formats"),
    "sources": ("P", "portals", "Three consortium sources", "A clinical export, a biospecimen list and an imaging list"),
    "hits": ("H", "hits", "A screen's hit list", "Genes from a screen, with made-up scores"),
}


def _sample_folder(set_id: str) -> Path:
    if set_id not in SAMPLE_SETS:
        raise HTTPException(404, "Unknown sample set")
    return settings.demo_data_dir / SAMPLE_SETS[set_id][1]


@app.get("/api/demo/sample-sets")
def sample_sets() -> list[dict]:
    return [{"id": k, "site": v[0], "label": v[2], "about": v[3],
             "count": sum(1 for p in _sample_folder(k).iterdir() if p.is_file() and not p.name.startswith("_"))}
            for k, v in SAMPLE_SETS.items() if _sample_folder(k).exists()]


@app.get("/api/demo/sample-files")
def sample_files(set: str = "site_b") -> list[dict]:
    folder = _sample_folder(set)
    return [{"name": p.name, "size": p.stat().st_size, "url": f"/api/demo/sample-files/{p.name}?set={set}"}
            for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith("_")]


@app.get("/api/demo/sample-files/{name}", dependencies=[Depends(auth.human)])
def sample_file(name: str, set: str = "site_b") -> FileResponse:
    folder = _sample_folder(set).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or not path.exists() or name.startswith("_"):
        raise HTTPException(404)
    return FileResponse(path)


# --- uploads and files ---------------------------------------------------------

@app.post("/api/uploads")
async def upload(request: Request, files: list[UploadFile] = File(...), site: str = Form("B"),
                 actor: str = Form("scientist")) -> dict:
    who = auth.principal(request)
    actor = actor if who is None or who.kind == "open" else who.name  # identity comes from the login, not the form
    payload = [(f.filename or "unnamed", await f.read()) for f in files]
    batch_id = pipeline.start_batch(site.upper()[:1], payload, actor=actor)
    return {"batch_id": batch_id, "files": [p[0] for p in payload]}


@app.get("/api/files")
def list_files() -> list[dict]:
    rows = db.query("SELECT id, batch_id, site, filename, kind, size, sensitivity, status, uploaded_by, uploaded_at, "
                    "extracted FROM files ORDER BY uploaded_at")
    for r in rows:
        if isinstance(r.get("extracted"), dict):
            r["extracted"].pop("centroids", None)
            if "text" in r["extracted"]:
                r["extracted"]["text"] = r["extracted"]["text"][:2000]
    return rows


@app.get("/api/files/{file_id}/content")
def file_content(file_id: str):
    f = db.one("SELECT * FROM files WHERE id = ?", [file_id])
    if not f:
        raise HTTPException(404)
    if f["kind"] in ("note", "table", "unknown"):
        text = extract.decode_text(Path(f["path"]).read_bytes())
        if text is None:
            raise HTTPException(403, "This file could not be scanned, so it stays locked")
        if f["sensitivity"] != "internal":
            text = ontology.redact(text)  # the original stays locked; everyone reads the redacted copy
        return PlainTextResponse(text)
    if f["status"] == "quarantined" or f["sensitivity"] == "restricted":
        raise HTTPException(403, "This file is locked until a person has reviewed it")
    media = mimetypes.guess_type(f["filename"])[0] or "application/octet-stream"
    return FileResponse(f["path"], media_type=media)


@app.get("/api/cohorts/{dataset_id}/{name}")
def cohort_file(dataset_id: str, name: str):
    """The manifest, its Parquet copy and the script that rebuilds it. Only those three names are served."""
    if name not in ("manifest.csv", "manifest.parquet", "reproduce.py") or not re.fullmatch(r"ds_[0-9a-f]{6,}", dataset_id):
        raise HTTPException(404)
    ds = db.one("SELECT kind FROM datasets WHERE id = ?", [dataset_id])
    path = settings.derived_dir / f"cohort_{dataset_id}" / name
    if not ds or ds["kind"] != "cohort" or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, filename=name)


@app.get("/api/files/{file_id}/cells")
def file_cells(file_id: str, factor: float | None = Query(None, ge=0.5, le=5)) -> dict:
    """Detected cell positions. With `factor`, a read-only preview of a stricter count."""
    f = db.one("SELECT extracted, path, kind FROM files WHERE id = ?", [file_id])
    if not f:
        raise HTTPException(404)
    if factor is not None and f["kind"] == "cell_image":
        from .extract import count_cells
        res = count_cells(f["path"], threshold_factor=factor)
        return {"centroids": res["centroids"], "cell_count": res["cell_count"], "factor": factor, "size": 512}
    return {"centroids": (f["extracted"] or {}).get("centroids", []), "size": 512}


# --- graph, experiments, ontology, agents ------------------------------------------

@app.get("/api/graph")
def graph() -> dict:
    return {"nodes": db.query("SELECT id, type, label, props FROM nodes ORDER BY created_at"),
            "edges": db.query("SELECT id, src, dst, rel, status, created_by FROM edges ORDER BY created_at")}


@app.get("/api/experiments")
def experiments() -> list[dict]:
    return [r["props"] for r in db.query("SELECT props FROM nodes WHERE type = 'experiment' ORDER BY created_at")]


@app.get("/api/measurements")
def measurements(experiment: str | None = None) -> list[dict]:
    if experiment:
        return db.query("SELECT * FROM measurements WHERE experiment = ? ORDER BY source_file", [experiment])
    return db.query("SELECT * FROM measurements ORDER BY experiment, source_file")


@app.get("/api/ontology")
def get_ontology() -> dict:
    return ontology.as_dict()


@app.get("/api/agents")
def agents() -> list[dict]:
    return AGENTS


# --- review queue ---------------------------------------------------------------

class Decision(BaseModel):
    decision: str = ""
    actor: str = "scientist"   # only honoured when LAB_AUTH=off
    comment: str = ""
    code: str = ""             # one-time approval code a person minted, relayed by an agent


# --- what agents did over HTTP (OpenClaw skills use urllib), kept for audit views, the answer check and the eval harness ---
AGENT_HTTP = verify.AGENT_HTTP


@app.middleware("http")
async def record_agent_requests(request: Request, call_next):
    response = await call_next(request)
    ctype = response.headers.get("content-type", "")
    streaming = "event-stream" in ctype or request.url.path == "/api/events"
    textual = ctype.startswith(("application/json", "text/"))
    if ("urllib" in request.headers.get("user-agent", "").lower() and request.url.path.startswith("/api/")
            and textual and not streaming):
        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        AGENT_HTTP.append({"ts": time.time(), "method": request.method, "path": request.url.path,
                           "query": str(request.url.query), "status": response.status_code,
                           "text": body.decode("utf-8", "replace")[:30000]})
        del AGENT_HTTP[:-300]
        return Response(content=body, status_code=response.status_code, headers={k: v for k, v in response.headers.items() if k.lower() != "content-length"},
                        media_type=response.media_type)
    return response


@app.get("/api/agent-activity", dependencies=[Depends(require_key)])
def agent_activity(since: float = 0) -> list[dict]:
    return [r for r in AGENT_HTTP if r["ts"] >= since]


@app.get("/api/ontology/validate-edge")
def validate_edge(src: str, rel: str, dst: str) -> dict:
    """Dry run: would the ontology allow this link? Nothing is written."""
    why = db.check_edge(src, dst, rel)
    return {"allowed": why is None, "reason": why}


@app.get("/api/lineage/{node_id:path}")
def lineage(node_id: str) -> dict:
    return {"node": node_id, "derived_from": db.lineage(node_id)}


@app.get("/api/flags")
def flags(status: str | None = None) -> list[dict]:
    if status:
        return db.query("SELECT * FROM flags WHERE status = ? ORDER BY created_at", [status])
    return db.query("SELECT * FROM flags ORDER BY created_at")


@app.post("/api/flags/{flag_id}/decision")
def decide(flag_id: str, body: Decision, request: Request) -> dict:
    who = auth.principal(request)
    decision, actor = body.decision, body.actor
    if who is not None and who.kind == "human":
        actor = who.name
    elif who is not None and who.kind == "agent":
        info = auth.redeem_code(body.code, flag_id)  # raises 403 unless a person minted this for this item
        actor, decision = info["name"], info["decision"]
        body.comment = (body.comment + " [approved in chat with a one-time code]").strip()
    elif who is None:
        raise HTTPException(401, "Log in first")
    try:
        return review.decide(flag_id, decision, actor, body.comment)
    except review.DecisionError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/pipeline/{batch_id}/{stage}")
def pipeline_stage(batch_id: str, stage: str, request: Request) -> dict:
    """An OpenClaw pipeline agent runs its one stage. The token is good for this batch and this stage only."""
    if not auth.check_stage_token(batch_id, stage, request.headers.get("x-stage-token", "")):
        raise HTTPException(403, "That token is not valid for this stage of this batch")
    try:
        return pipeline.run_stage(batch_id, stage, by=pipeline.STAGE_AGENT.get(stage, stage))
    except pipeline.StageError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@app.get("/api/pipeline/{batch_id}")
def pipeline_state(batch_id: str) -> dict:
    b = db.one("SELECT * FROM batches WHERE id = ?", [batch_id])
    if not b:
        raise HTTPException(404, "Unknown batch")
    return {"batch_id": batch_id, "mode": b["mode"], "done": {k: {"by": v["by"]} for k, v in b["props"]["done"].items()}}


class CodeRequest(BaseModel):
    decision: str


@app.post("/api/flags/{flag_id}/approval-code")
def approval_code(flag_id: str, body: CodeRequest, who: auth.Principal = Depends(auth.human)) -> dict:
    """A logged-in person mints a one-time code to approve or reject one item in chat."""
    flag = db.one("SELECT status FROM flags WHERE id = ?", [flag_id])
    if not flag or flag["status"] != "open":
        raise HTTPException(400, "That item is not open")
    return auth.mint_code(flag_id, body.decision, who)


# --- tools (the agents' only way into the data) ----------------------------------

class ToolCall(BaseModel):
    args: dict = {}
    caller: str = "OpenClaw agent"


@app.post("/api/grants/code")
def grant_code(who: auth.Principal = Depends(auth.human)) -> dict:
    """A person who holds a data-use agreement lets the shared agent run one restricted request as them."""
    if not cohort._groups(who.name):
        raise HTTPException(403, f"No data-use agreement is on record for {who.name}")
    events.audit(who.name, "minted data-use code", "")
    return auth.mint_grant(who)


@app.get("/api/tools")
def list_tools() -> list[dict]:
    return [{"name": n, "description": t["description"], "params": t["params"]} for n, t in tools.TOOLS.items()]


@app.get("/api/tools/recent", dependencies=[Depends(require_key)])
def recent_tool_calls(since: float = 0) -> list[dict]:
    """What agents just called and got back (used by the eval harness to check answers against tool output)."""
    return tools.calls_since(since)


@app.post("/api/tools/{name}", dependencies=[Depends(require_key)])
def call_tool(name: str, body: ToolCall, request: Request) -> dict:
    who = auth.principal(request)
    args = dict(body.args)
    grant = str(args.pop("grant", "") or "")  # a data-use code is never a tool argument: it is spent here
    if who is not None and who.kind in ("agent", "human") and name in ("run_recount", "draft_report", "build_cohort"):
        # who asked is decided by the server, so an agent cannot pose as someone else (four-eyes depends on it)
        args["requested_by"] = auth.AGENT_REQUESTER if who.kind == "agent" else who.name
        if who.kind == "agent" and name == "build_cohort" and grant:
            # the agent may act as a person with a data-use agreement for this one request, if that person
            # minted a code for it; the server then records the person, and four-eyes applies to them
            args["requested_by"] = auth.redeem_code(grant, auth.GRANT)["name"]
    try:
        return tools.call(name, args, caller=body.caller)
    except KeyError as exc:
        raise HTTPException(404, f"No tool named {name}") from exc
    except guard.ToolInputError as exc:
        raise HTTPException(422, str(exc)) from exc
    except guard.ToolOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except TypeError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- jobs and datasets -------------------------------------------------------------

class JobRequest(BaseModel):
    threshold_factor: float = 2.5
    min_area: int = 20
    requested_by: str = "scientist"


@app.post("/api/jobs/recount")
def start_job(body: JobRequest, who: auth.Principal = Depends(auth.human)) -> dict:
    requester = body.requested_by if who.kind == "open" else who.name  # identity from the login, not the body
    return jobs.start_recount(body.threshold_factor, body.min_area, requester)


@app.get("/api/jobs")
def list_jobs() -> list[dict]:
    return db.query("SELECT * FROM jobs ORDER BY created_at DESC")


@app.get("/api/compare")
def compare(dataset_id: str | None = None) -> dict:
    """Read-only comparison for the web app (the same tool agents use)."""
    return tools.compare_experiments(dataset_id=dataset_id)


@app.get("/api/datasets")
def datasets() -> list[dict]:
    return db.query("SELECT * FROM datasets ORDER BY created_at DESC")


@app.get("/api/audit")
def audit(limit: int = Query(200, le=1000)) -> list[dict]:
    return db.query("SELECT * FROM audit ORDER BY seq DESC LIMIT ?", [limit])


# --- chat and live events ------------------------------------------------------------

class ChatRequest(BaseModel):
    messages: list[dict]
    session: str = "demo"
    actor: str = "scientist"  # no `agent`: the server decides who answers, never the browser (VETTING P50)


@app.post("/api/chat")
def chat(body: ChatRequest, who: auth.Principal = Depends(auth.human)) -> dict:
    actor = body.actor if who.kind == "open" else who.name
    return openclaw.chat(body.messages, body.session, None, actor)


@app.post("/api/feedback")
def give_feedback(body: feedback.Feedback, who: auth.Principal = Depends(auth.human)) -> dict:
    """A signed-in person says whether an answer was right; the reviewer is the login, never a name in the body."""
    row = feedback.record(body, who.name)
    return {"ok": True, "reviewer": row["reviewer"], "verdict": row["verdict"]}


@app.get("/api/feedback")
def list_feedback(who: auth.Principal = Depends(auth.human)) -> list[dict]:
    # answers can quote a source behind a data-use agreement, so a person sees only their own verdicts here;
    # the file itself is read by the export script on the server
    return [r for r in feedback.all_rows() if r["reviewer"] == who.name]


@app.get("/api/events")
async def stream(request: Request, cursor: int = 0):
    last = int(request.headers.get("last-event-id") or cursor or 0)

    async def gen():
        nonlocal last
        while True:
            if await request.is_disconnected():
                break
            for e in events.since(last):
                last = e["id"]
                yield {"id": str(e["id"]), "event": "message", "data": json.dumps(e)}
            await asyncio.sleep(0.25)

    return EventSourceResponse(gen(), ping=15)


@app.get("/api/events/recent")
def recent_events(cursor: int = 0) -> list[dict]:
    return events.since(cursor)[-300:]


# --- serve the built web app (single-container hosting) ------------------------------

WEB_DIST = ROOT / "web" / "dist"


def web_file(dist: Path, path: str) -> Path:
    """The file to send for a web path: the file itself, a folder's index.html (the slides at /slides), else the app."""
    target = (dist / path).resolve()
    if path and dist.resolve() in target.parents:  # never anything outside the built folder
        if target.is_file():
            return target
        if (target / "index.html").is_file():
            return target / "index.html"
    return dist / "index.html"


if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> Response:
        return FileResponse(web_file(WEB_DIST, path))
