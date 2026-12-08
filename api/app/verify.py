"""Check an agent's answer against what it actually read, before a person sees it (docs/VETTING.md P46).

What this catches: a figure, experiment code, PubMed ID or file name in the answer that appears in nothing the
agent read (in this conversation) and in nothing the person typed.

What it does NOT catch, and must be said wherever the check is described:
- whole numbers from 0 to 12 and years are not checked (they are counting words and dates),
- a figure that matches a record after rounding is accepted,
- a real figure attached to the wrong thing is accepted.

Standard library only, so the eval harness can import it too.
"""

from __future__ import annotations

import json
import math
import re
import threading

# Everything agents read over HTTP, newest last. main.py fills it.
AGENT_HTTP: list[dict] = []
# One agent answer at a time: tool calls carry no request id, so overlapping answers could borrow each other's evidence.
TURN = threading.Lock()
_SEEN: dict[str, list[str]] = {}  # conversation -> what the agent has read in it

_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_STAMP = re.compile(r"\d{4}-\d\d-\d\d(?:(?:[T ]| at | \()\d\d:\d\d(?::\d\d)?(?:\.\d+)?Z?(?: UTC)?\)?)?|\b\d{1,2}:\d\d(?::\d\d)?(?: ?UTC)?")
_NAMES = re.compile(r"\bEXP-[A-Z]-\d+\b|\b[\w-]+\.(?:png|csv|txt|json|dcm|nii\.gz|xlsx)\b|\bPMID:? ?\d+\b", re.I)
_WORD_WITH_DIGITS = re.compile(r"\b[A-Za-z_µμ][A-Za-z_µμ-]*\d[\w.-]*")  # TX-17, HEK293, P301L, sub-0413: names, not figures
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_WRITTEN_DATE = re.compile(rf"\b\d{{1,2}} {_MONTH}(?: \d{{4}})?\b|\b{_MONTH} \d{{1,2}}(?:, \d{{4}})?\b")
_URL = re.compile(r"https?://[^\s)\]>\"'`]+")
_ROWS = re.compile(r"(?:#row|\brows? )(\d+(?:\s*(?:,|and|to|-)\s*\d+)*)", re.I)  # a citation of table rows
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE]-?\d+)?")


def _plain(text: str) -> str:
    text = text.replace("−", "-").replace("–", "-")
    return re.sub(r"(\d(?:\.\d+)?)\s*[×x]\s*10\^?([⁻⁰¹²³⁴⁵⁶⁷⁸⁹-]+\d*[⁰¹²³⁴⁵⁶⁷⁸⁹]*)",
                  lambda m: f"{m.group(1)}e{m.group(2).translate(_SUPERSCRIPT)}", text)


def _figures(text: str) -> list[tuple[str, float]]:
    text = _WORD_WITH_DIGITS.sub(" ", _NAMES.sub(" ", _STAMP.sub(" ", _WRITTEN_DATE.sub(" ", _URL.sub(" ", _plain(text))))))
    out = []
    for m in _NUMBER.finditer(text):
        raw = m.group(0).replace(",", "")
        try:
            out.append((raw, float(raw)))
        except ValueError:
            continue
    return out


def _names(text: str) -> set[str]:
    return {re.sub(r"^pmid:? ?", "", m.group(0).lower()) for m in _NAMES.finditer(text)}


def _supported(raw: str, value: float, known: list[float]) -> bool:
    n = abs(value)
    if "e" in raw.lower():
        return any(math.isclose(n, k, rel_tol=0.05, abs_tol=0.0) for k in known)
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    return any(abs(round(k, decimals) - n) < 10 ** -(decimals + 6) for k in known)


def unsupported(reply: str, evidence: list[str], asked: list[str]) -> list[str]:
    """The figures and record names in the reply that nothing read or typed accounts for."""
    ground = "\n".join(evidence + asked)
    known = [abs(v) for _, v in _figures(ground)]
    # a record name counts wherever it appears, including inside a longer path or a list
    haystack = _plain(ground).lower()
    bad = [name for name in sorted(_names(_URL.sub(" ", reply))) if name not in haystack]
    for u in (m.group(0).rstrip(".,;:").lower() for m in _URL.finditer(reply)):  # a link must have been read
        stem = u.split("<")[0]  # ".../evidence/<ID>" describes a pattern: its fixed start must have been read
        if (stem if stem != u else u) not in haystack:
            bad.append(u)
    rows = {int(n) for m in _ROWS.finditer(ground) for n in re.findall(r"\d+", m.group(1))}
    cited = {int(n) for m in _ROWS.finditer(_plain(reply)) for n in re.findall(r"\d+", m.group(1))}
    bad += [f"row {n}" for n in sorted(cited - rows)]
    for raw, value in _figures(_ROWS.sub(" ", _plain(reply))):
        if "." not in raw and (raw.startswith("0") and len(raw) > 2 or len(raw) >= 6) and re.search(rf"(?<!\d){raw}(?!\d)", haystack):
            continue  # a record number (subject 0414, a PubMed ID in a table) written exactly as it was read
        whole = "." not in raw and "e" not in raw.lower()
        if whole and (abs(value) <= 12 or 1900 <= value <= 2100):
            continue
        if whole and value in rows and re.search(r"\brows?\b", reply, re.I):
            continue  # a table with a "Row" column lists the numbers bare
        if not _supported(raw, value, known):
            bad.append(raw)
    return list(dict.fromkeys(bad))


def read_by_agents(since: float) -> list[str]:
    """What agents received since a moment: for a tool, the answer and sources they saw; otherwise the whole body."""
    out = []
    for h in AGENT_HTTP:
        if h["ts"] < since or h["status"] >= 400:
            continue
        text = h["text"]
        if h["path"].startswith("/api/tools/"):
            try:
                body = json.loads(text)
                text = body.get("answer", "") + "\n" + " ".join(map(str, body.get("sources", [])))
            except (ValueError, AttributeError):
                pass
        out.append(text)
    return out


def remember(conversation: str, texts: list[str]) -> list[str]:
    """Add what was just read to this conversation's evidence and return all of it."""
    seen = _SEEN.setdefault(conversation, [])
    seen += [t for t in texts if t not in seen]
    del seen[:-60]
    while len(_SEEN) > 200:
        _SEEN.pop(next(iter(_SEEN)))
    return list(seen)


def forget_all() -> None:
    _SEEN.clear()
    AGENT_HTTP.clear()


def notices(since: float) -> list[str]:
    """Facts about approval taken from tool results, so they do not depend on the agent saying them."""
    out = []
    for h in AGENT_HTTP:
        if h["ts"] < since or h["status"] >= 400 or not h["path"].startswith("/api/tools/"):
            continue
        try:
            data = json.loads(h["text"]).get("data") or {}
        except (ValueError, AttributeError):
            continue
        name = h["path"].removeprefix("/api/tools/")
        if name == "draft_report" and data.get("report_id"):
            out.append("Not shared. A person has to approve this report in Review before anyone else sees it.")
        if name == "build_cohort" and data.get("dataset_id"):
            out.append("Not shared. The cohort list waits for a second person's approval.")
    return list(dict.fromkeys(out))
