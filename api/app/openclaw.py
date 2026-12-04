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

from . import events, tools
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


def chat(messages: list[dict], session: str, agent: str | None = None, actor: str = "scientist") -> dict:
    agent = agent or settings.openclaw_agent
    question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    events.publish("chat.message", question, agent=None, actor=actor, role="user", session=session)
    if settings.openclaw_url and settings.openclaw_token:
        try:
            started = time.time()
            reply = _gateway(messages, session, agent)
            used = tools.calls_since(started)  # what the agent actually called through the API
            events.publish("chat.message", reply[:280], agent=agent, role="assistant", session=session, mode="openclaw")
            events.audit(agent, "answered", question[:120], mode="openclaw", asked_by=actor,
                         tools=[c["name"] for c in used], sources=len({x for c in used for x in c["sources"]}))
            return {"mode": "openclaw", "agent": agent, "content": reply,
                    "tool_calls": [{"name": c["name"], "args": c["args"]} for c in used],
                    "sources": list(dict.fromkeys(x for c in used for x in c["sources"]))}
        except httpx.HTTPError as exc:
            events.publish("chat.fallback", f"OpenClaw unreachable ({exc}); answering locally", agent=None)
    out = local_agent(question, actor)
    events.publish("chat.message", out["content"][:280], agent=out["agent"], role="assistant", session=session,
                   mode="local")
    events.audit(out["agent"], "answered", question[:120], mode="local", asked_by=actor,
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
