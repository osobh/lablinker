"""Bridge between the web app and an OpenClaw gateway.

When OPENCLAW_GATEWAY_URL and OPENCLAW_GATEWAY_TOKEN are set, chat messages go to
the gateway's OpenAI-compatible endpoint (POST /v1/chat/completions), which runs
them as a normal OpenClaw agent turn. That endpoint is off by default and must be
enabled in the gateway config (see openclaw/README.md). Its token is an operator
credential, so it lives here on the server and never reaches the browser.

Without a gateway, a small local agent answers using the same tools, so the demo
still runs end to end. Replies say which mode produced them.
"""

from __future__ import annotations

import re
import time

import httpx

from . import db, events, tools, verify
from .ontology import ontology
from .config import settings


def status() -> dict:
    info = {"configured": bool(settings.openclaw_url and settings.openclaw_token), "reachable": False,
            "agent": settings.openclaw_agent, "public_url": settings.openclaw_public_url or None, "models": []}
    if not info["configured"]:
        return info
    try:
        r = httpx.get(f"{settings.openclaw_url}/v1/models", timeout=4,
                      headers={"Authorization": f"Bearer {settings.openclaw_token}"})
        info["reachable"] = r.status_code == 200
        if r.status_code == 200:
            info["models"] = [m.get("id") for m in r.json().get("data", [])]
    except httpx.HTTPError as exc:
        info["error"] = str(exc)
    return info


WAITING = "Not shared. A report is waiting for a person's approval in Review."


def _still_waiting(question: str) -> list[str]:
    """Taken from the review queue itself: someone asks about sharing while a report is still unapproved."""
    if not re.search(r"\b(share[ds]?|sharing|send|sent|publish\w*|post(ed)?|report|weekly update)\b", question, re.I):
        return []
    return [WAITING] if db.query("SELECT 1 FROM flags WHERE kind = 'share_report' AND status = 'open' LIMIT 1") else []


RETRY = ("Your last answer contained figures or record names that no command returned: {bad}. "
         "Answer this question again, using only what a command prints, and do no arithmetic: {question}")


def _checked_answer(messages: list[dict], session: str, agent: str, conversation: str, started: float) -> tuple[str, list[str], bool]:
    """Ask, check the answer against what the agent read, and ask once more if something is unaccounted for."""
    asked = [m.get("content", "") for m in messages if m.get("role") == "user"]  # only what the person typed
    reply = _gateway(messages, session, agent)
    bad = verify.unsupported(reply, verify.remember(conversation, verify.read_by_agents(started)), asked)
    if not bad:
        return reply, [], False
    events.publish("chat.check", "An answer contained something no record accounts for; asking again", agent=agent)
    again = RETRY.format(bad=", ".join(bad[:8]), question=asked[-1] if asked else "")
    try:
        reply = _gateway([*messages, {"role": "assistant", "content": reply}, {"role": "user", "content": again}], session, agent)
    except httpx.HTTPError:
        return reply, bad, True  # the first answer, still marked
    # the retry message names the bad figures, so it is deliberately not part of what counts as typed by the person
    return reply, verify.unsupported(reply, verify.remember(conversation, verify.read_by_agents(started)), asked), True


def chat(messages: list[dict], session: str, agent: str | None = None, actor: str = "scientist") -> dict:
    agent = agent or settings.openclaw_agent
    question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    events.publish("chat.message", question, agent=None, actor=actor, role="user", session=session)
    if settings.openclaw_url and settings.openclaw_token:
        try:
            with verify.TURN:  # one agent answer at a time, so an answer is only ever checked against its own reading
                started = time.time()
                reply, unverified, retried = _checked_answer(messages, session, agent, f"{actor}\n{session}", started)
                used = tools.calls_since(started)  # what the agent actually called through the API
                notices = verify.notices(started)
                notices += [] if any("report" in n for n in notices) else _still_waiting(question)
            clean = ontology.redact_obj({"t": reply})["t"]  # an identifier never leaves in an answer either
            if clean != reply:
                reply, notices = clean, notices + ["An identifier was removed from this answer."]
            events.publish("chat.message", reply[:280], agent=agent, role="assistant", session=session, mode="openclaw")
            events.audit(agent, "answered", f"a question of {len(question)} characters", mode="openclaw", asked_by=actor,
                         tools=[c["name"] for c in used], sources=len({x for c in used for x in c["sources"]}),
                         checked="not verified" if unverified else "verified", retried=retried)
            return {"mode": "openclaw", "agent": agent, "content": reply,
                    "tool_calls": [{"name": c["name"], "args": c["args"]} for c in used],
                    "sources": list(dict.fromkeys(x for c in used for x in c["sources"])),
                    "verified": not unverified, "unverified": unverified[:12], "retried": retried, "notices": notices}
        except httpx.HTTPError as exc:
            events.publish("chat.fallback", f"OpenClaw unreachable ({exc}); answering locally", agent=None)
    out = local_agent(question, actor)
    events.publish("chat.message", out["content"][:280], agent=out["agent"], role="assistant", session=session,
                   mode="local")
    events.audit(out["agent"], "answered", f"a question of {len(question)} characters", mode="local", asked_by=actor,
                 tools=[c["name"] for c in out["tool_calls"]], sources=len(out["sources"]))
    return out


def configured() -> bool:
    return bool(settings.openclaw_url and settings.openclaw_token)


def agent_turn(agent: str, message: str, session: str, timeout: float = 60) -> str:
    """One turn with one named agent (used to run pipeline stages). Raises on any failure."""
    return _gateway([{"role": "user", "content": message}], session, agent, timeout)


def _gateway(messages: list[dict], session: str, agent: str, timeout: float = 180) -> str:
    r = httpx.post(
        f"{settings.openclaw_url}/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.openclaw_token}", "x-openclaw-agent-id": agent},
        # A stable `user` value lets the gateway keep one agent session per conversation.
        json={"model": f"openclaw:{agent}", "messages": messages, "user": f"lablinker-{session}"},
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def local_agent(question: str, actor: str = "scientist") -> dict:
    """A small rule-based agent: picks a tool from the question and answers with sources."""
    q = question.lower()
    calls: list[tuple[str, dict]] = []
    agent = "research"
    wants_compare = re.search(r"compar|versus|\bvs\b|differ", q)
    from .ontology import ontology
    if ontology.portals and re.search(r"cohort|which subjects|who (has|have|matches|is)", q):
        dx = next((d for d, spec in ontology.portals.get("diagnoses", {}).items()
                   if re.search(rf"\b{re.escape(d.lower())}\b", q)), "PSP")
        basis = "neuropath" if re.search(r"neuropath|autopsy|confirmed|pathology", q) else "clinical" if "clinical" in q else "any"
        need = [k for k, pat in (("tau_pet", r"\bpet\b"), ("mri", r"\bmri\b"), ("csf_proteomics", r"csf|proteomic"),
                                 ("ipsc_line", r"ipsc")) if re.search(pat, q)]
        return _run_calls([("build_cohort", {"diagnosis": dx, "basis": basis, "require": ", ".join(need), "requested_by": actor})], agent, actor)
    if ontology.literature and re.search(r"literature|papers?\b|pubmed|publications?", q):
        genes = [g for g in re.findall(r"\b[A-Z][A-Z0-9]{2,7}\b", question) if g not in ("PSP", "PET", "CSF", "MRI", "DNA", "RNA", "AI", "PMID")]
        args = {"gene": genes[0] if genes else ""}
        if len(genes) > 1:
            args["with_gene"] = genes[1]
        return _run_calls([("find_literature", args)], agent, actor)
    if ontology.hit_triage and re.search(r"hit list|triage|screen hits|candidate genes|rank (the )?(hits|genes)", q):
        return _run_calls([("triage_hits", {})], agent, actor)
    if ontology.protocol_fields and re.search(r"heparin|shak|seeding agent|differentiation|protocol detail|what protocol", q):
        field = next((w for w in ("heparin", "shaking", "seeding", "differentiation") if w in q), "")
        m = re.search(r"site\s*([ab])\b", q)
        return _run_calls([("find_protocol", {"query": f"Site {m.group(1).upper()}" if m else "", "field": field})], agent, actor)
    wants_new_run = re.search(r"^\s*(please\s+)?(re-?count|re-?run|run)|stricter threshold|new threshold", q)
    if wants_new_run:
        m = re.search(r"(\d+(?:\.\d+)?)\s*x|x\s*(\d+(?:\.\d+)?)|factor\s*(\d+(?:\.\d+)?)", q)
        factor = float(next(g for g in m.groups() if g)) if m else 2.5
        agent = "analysis"
        if wants_compare:
            # Run the job to completion, then compare on the new dataset.
            calls.append(("run_recount", {"threshold_factor": factor, "requested_by": actor, "wait": True}))
            calls.append(("compare_experiments", {"dataset_id": "__latest__"}))
        else:
            calls.append(("run_recount", {"threshold_factor": factor, "requested_by": actor}))
    elif wants_compare:
        from . import db
        ds = db.one("SELECT id FROM datasets WHERE kind = 'derived' ORDER BY created_at DESC")
        args = {"dataset_id": ds["id"]} if ds and re.search(r"strict|recount|new dataset", q) else {}
        calls.append(("compare_experiments", args))
    elif re.search(r"inconsisten|missing|problem|issue|wrong|check|error|anomal", q):
        calls.append(("check_data", {}))
    elif re.search(r"draft|report|update|summar", q):
        calls.append(("draft_report", {"requested_by": f"Research assistant for {actor}"}))
    elif re.search(r"graph|linked|connect|related", q):
        e = tools._pick(question)
        calls.append(("graph_neighbors", {"node": f"exp:{e['code']}" if e else ""}))
    else:
        calls.append(("find_experiment", {"query": question}))

    return _run_calls(calls, agent, actor)


def _run_calls(calls: list[tuple[str, dict]], agent: str, actor: str) -> dict:
    parts, sources = [], []
    for name, args in calls:
        if args.get("dataset_id") == "__latest__":
            from . import db
            ds = db.one("SELECT id FROM datasets WHERE kind = 'derived' ORDER BY created_at DESC")
            args = {**args, "dataset_id": ds["id"] if ds else None}
        res = tools.call(name, args, caller=f"{agent} agent (local)")
        parts.append(res["answer"])
        sources += res.get("sources", [])
    content = "\n\n".join(parts)
    if sources:
        content += "\n\nSources: " + ", ".join(dict.fromkeys(str(s) for s in sources))
    return {"mode": "local", "agent": agent, "content": content,
            "tool_calls": [{"name": n, "args": a} for n, a in calls], "sources": list(dict.fromkeys(sources))}
