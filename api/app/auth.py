"""Who is calling, and what they may do.

Two kinds of caller, and the server (not the caller) decides which:

  human   logged in with the lab password; the name comes from the signed session, never from typed text
  agent   holds LAB_API_KEY (the OpenClaw skills); may read and propose, can never decide on its own

An agent can only record a decision by relaying a one-time approval code that a logged-in human
minted for that exact flag and decision; the server then records the *human's* name. So an LLM
cannot approve anything, even if it is talked into trying.

LAB_AUTH=off switches all of this off for tests and quick local hacking (callers are trusted).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import unicodedata
from dataclasses import dataclass

from fastapi import HTTPException, Request

_SECRET = (os.getenv("LAB_SECRET") or secrets.token_hex(32)).encode()
_PASSWORD = os.getenv("LAB_PASSWORD") or ""
SESSION_HOURS = 12
CODE_MINUTES = 10
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_codes: dict[str, dict] = {}

# Lookalike letters that would make "Οmar" (Greek capital omicron) pass for "Omar".
_CONFUSABLE = str.maketrans({
    "Ο": "O", "ο": "o", "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M",
    "Ν": "N", "Ρ": "P", "Τ": "T", "Χ": "X", "Υ": "Y", "α": "a", "ν": "v", "ρ": "p", "τ": "t", "υ": "u",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T",
    "Х": "X", "У": "Y", "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i",
})
_TITLES = {"dr", "prof", "mr", "ms", "mrs", "mx"}


def enabled() -> bool:
    return os.getenv("LAB_AUTH", "on").lower() != "off"


def api_key() -> str:
    return os.getenv("LAB_API_KEY", "")


def password() -> str:
    global _PASSWORD
    if not _PASSWORD:
        _PASSWORD = os.getenv("LAB_PASSWORD") or secrets.token_urlsafe(9)
        print(f"[lablinker] no LAB_PASSWORD set; this run's login password is: {_PASSWORD}", file=sys.stderr, flush=True)
    return _PASSWORD


def clean_name(raw: str) -> str:
    """A display name a person may log in with: NFKC, no invisible characters, 2 to 60 chars."""
    s = unicodedata.normalize("NFKC", raw or "")
    s = "".join(" " if unicodedata.category(c) in ("Zs", "Zl", "Zp") else c
                for c in s if unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cs", "Cn") or c == " ")
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 60 or len(re.findall(r"[^\W_]", s)) < 2:
        raise ValueError("Enter your name (2 to 60 letters or digits)")
    return s


def identity_key(name: str) -> str:
    """Two names with the same key are the same person for the four-eyes rule."""
    s = unicodedata.normalize("NFKC", name or "").translate(_CONFUSABLE).casefold()
    words = [w for w in re.findall(r"[^\W_]+", s) if w not in _TITLES]
    return " ".join(words)


@dataclass(frozen=True)
class Principal:
    name: str
    kind: str  # human | agent | open


def _sign(payload: str) -> str:
    return hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()


def login(name: str, pw: str) -> str:
    if not hmac.compare_digest(pw.encode(), password().encode()):
        raise HTTPException(401, "Wrong password")
    try:
        who = clean_name(name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    body = base64.urlsafe_b64encode(json.dumps({"n": who, "e": int(time.time() + SESSION_HOURS * 3600)}).encode()).decode()
    return f"{body}.{_sign(body)}"


def _session(token: str) -> Principal | None:
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
        return Principal(data["n"], "human") if data["e"] > time.time() else None
    except (ValueError, KeyError, TypeError):
        return None


def principal(request: Request) -> Principal | None:
    if not enabled():
        return Principal("scientist", "open")
    bearer = request.headers.get("authorization", "")
    token = bearer[7:] if bearer.lower().startswith("bearer ") else request.query_params.get("token", "")
    if token:
        p = _session(token)
        if p:
            return p
    key = request.headers.get("x-lab-key", "")
    if key and api_key() and hmac.compare_digest(key.encode(), api_key().encode()):
        return Principal("agent", "agent")
    return None


def stage_token(batch_id: str, stage: str) -> str:
    """A token that lets exactly one agent run exactly one stage of exactly one batch."""
    return _sign(f"stage|{batch_id}|{stage}")[:32]


def check_stage_token(batch_id: str, stage: str, token: str) -> bool:
    return hmac.compare_digest((token or "").encode(), stage_token(batch_id, stage).encode())


PUBLIC = {"/api/health", "/api/login", "/api/auth"}


def gate(request: Request) -> None:
    """App-wide: every /api route needs a human session or the agent key, except login and health."""
    path = request.url.path
    if path.startswith("/api/pipeline/") and request.method == "POST":
        return  # a stage call proves itself with its own one-stage token (checked in the endpoint)
    if path.startswith("/api/") and path not in PUBLIC and principal(request) is None:
        raise HTTPException(401, "Log in, or send the agent key")


def human(request: Request) -> Principal:
    p = principal(request)
    if p is None:
        raise HTTPException(401, "Log in first")
    if p.kind == "agent":
        raise HTTPException(403, "Agents cannot do this: it needs a logged-in person")
    return p


# --- one-time approval codes: how a person approves in chat without the model being able to -----------

def mint_code(flag_id: str, decision: str, who: Principal) -> dict:
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "Decision must be approve or reject")
    code = "".join(secrets.choice(_ALPHABET) for _ in range(6))
    code = f"{code[:3]}-{code[3:]}"
    now = time.time()
    for k in [k for k, v in _codes.items() if v["exp"] < now]:
        del _codes[k]
    _codes[code] = {"flag": flag_id, "decision": decision, "name": who.name, "exp": now + CODE_MINUTES * 60}
    return {"code": code, "decision": decision, "flag_id": flag_id, "expires_in_minutes": CODE_MINUTES}


def redeem_code(code: str, flag_id: str) -> dict:
    info = _codes.pop((code or "").strip().upper(), None)  # single use, even if it fails below
    if not info or info["exp"] < time.time() or info["flag"] != flag_id:
        raise HTTPException(403, "That approval code is wrong, expired, already used, or for a different item")
    return info
