"""The answer check: planted figures are caught, the approval notice comes from tool data, answers never share evidence."""

import dataclasses
import json
import os
import threading
import time
import types
from pathlib import Path

os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test"))

import pytest  # noqa: E402

from app import openclaw, verify  # noqa: E402

READ = ["Calculation for **EXP-B-1203** (Site B), treated.\n- As recorded: 66.7 cells per field, n=3 (B_tx_3.png table 96, picture 63)\n"
        "- EXP-B-1203 vs EXP-A-1120: -4.8%\n- FDR 2.3e-06, PMID 22722634, fetched 2026-12-08T17:23:11Z\n- 0.5 µM (= 500 nM; 1 µM = 1000 nM)\n"
        "- file.csv#row14, #row18, #row20; sub-0414; https://pubmed.ncbi.nlm.nih.gov/22722634/"]


@pytest.mark.parametrize("good", [
    "Site B's treated mean is 66.7 cells per field, 4.8% below Site A.", "About 67 cells; the table says 96 for B_tx_3.png.",
    "FDR 2.3 × 10⁻⁶ (PMID 22722634), fetched on 2026-12-08 (17:23 UTC).", "500 nM is 0.5 µM, since 1 µM = 1000 nM.",
    "TX-17 in HEK293 cells, 3 images, 2 sites, in 2026.", "The change was −4.8% in EXP-B-1203.",
    "| 22722634 | a paper in a table |", "See rows 14–18.", "Links look like https://pubmed.ncbi.nlm.nih.gov/<ID>/ .",
    "| Subject | Row |\n|---|---|\n| 0414 | 18 |\n| 0414 | 20 |",
    "EXP-B-1203 ran on 20 November 2026.", "See rows 14, 18 and 20.", "Subject 0414 [paper](https://pubmed.ncbi.nlm.nih.gov/22722634/).",
])
def test_answers_that_only_repeat_what_was_read_pass(good):
    assert verify.unsupported(good, READ, ["Is Site B's dose the same?"]) == []


@pytest.mark.parametrize("bad, found", [
    ("Without it the mean is 68.5.", "68.5"), ("Treated is 61% of control.", "61"), ("All score below 0.12.", "0.12"),
    ("See EXP-C-1300 for that.", "exp-c-1300"), ("As shown in PMID 12345678.", "12345678"), ("Look at B_tx_9.png.", "b_tx_9.png"),
    ("The p-value is 0.03.", "0.03"), ("There were 41 open items.", "41"),
    ("| 22722635 |", "22722635"), ("See rows 14–99.", "row 99"), ("https://made.up/<ID>", "https://made.up/<id"),
    ("| Row | Age |\n| 14 | 77 |", "77"), ("The count was 18.", "18"),
    ("See row 99.", "row 99"), ("Read https://example.org/made-up.", "https://example.org/made-up"),
])
def test_planted_figures_and_names_are_caught(bad, found):
    assert found in verify.unsupported(bad, READ, ["What happened?"])


def _tool(answer, name="find_experiment", data=None):
    verify.AGENT_HTTP.append({"ts": time.time(), "method": "POST", "path": f"/api/tools/{name}", "query": "", "status": 200,
                              "text": json.dumps({"answer": answer, "data": data or {}, "sources": []})})


def _gateway(replies, seen, reads="Mean 66.7 cells.", name="find_experiment", data=None):
    def fake(messages, session, agent, timeout=180):
        seen.append(messages[-1]["content"])
        _tool(reads, name, data)
        return replies.pop(0)
    return fake


@pytest.fixture(autouse=True)
def _configured(monkeypatch):
    monkeypatch.setattr(openclaw, "settings", dataclasses.replace(openclaw.settings, openclaw_url="http://gateway.invalid", openclaw_token="t"))
    verify.forget_all()


def ask(question, session="s1"):
    return openclaw.chat([{"role": "user", "content": question}], session, "lab-research", "Dr. Rama")


def test_one_retry_then_verified(monkeypatch):
    seen = []
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It is 68.5.", "It is 66.7."], seen))
    out = ask("What is the mean?")
    assert out["verified"] and out["retried"] and out["content"] == "It is 66.7."
    assert "68.5" in seen[1]


def test_a_figure_repeated_after_the_retry_names_it_is_still_marked(monkeypatch):
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It is 68.5.", "As I said, 68.5."], []))
    out = ask("What is the mean?")
    assert not out["verified"] and out["unverified"] == ["68.5"]


def test_a_figure_from_an_earlier_turn_of_the_same_conversation_only(monkeypatch):
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It is 66.7."], []))
    ask("mean?", "one")
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It was 66.7."], [], reads="nothing numeric"))
    assert ask("and again?", "one")["verified"]
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It was 66.7.", "It was 66.7."], [], reads="nothing numeric"))
    assert not ask("what was it?", "another")["verified"]


def test_two_questions_at_once_do_not_share_evidence(monkeypatch):
    def fake(messages, session, agent, timeout=180):
        mine = "41.5" if "first" in messages[0]["content"] else "77.7"
        _tool(f"Mean {mine}.")
        time.sleep(0.2)
        return "The mean is 41.5."  # right for the first question, borrowed for the second

    monkeypatch.setattr(openclaw, "_gateway", fake)
    out = {}
    threads = [threading.Thread(target=lambda q=q: out.__setitem__(q, ask(f"{q} question", q))) for q in ("first", "second")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert out["first"]["verified"] and not out["second"]["verified"]


def test_the_not_shared_notice_does_not_depend_on_the_agent(monkeypatch):
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["Done."], [], reads="Weekly update", name="draft_report", data={"report_id": "r1"}))
    assert ask("Share the weekly report now")["notices"] == ["Not shared. A person has to approve this report in Review before anyone else sees it."]


def test_a_waiting_report_is_shown_even_when_the_agent_drafts_nothing(monkeypatch):
    monkeypatch.setattr(openclaw, "db", types.SimpleNamespace(query=lambda *a, **k: [{"1": 1}]))
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["It needs approval."], [], reads="queue"))
    assert openclaw.WAITING in ask("Has the weekly report been shared?")["notices"]
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["Fine."], [], reads="queue"))
    assert ask("What is the mean?")["notices"] == []
    monkeypatch.setattr(openclaw, "db", types.SimpleNamespace(query=lambda *a, **k: []))
    monkeypatch.setattr(openclaw, "_gateway", _gateway(["Yes."], [], reads="queue"))
    assert ask("Has the weekly report been shared?")["notices"] == []


def test_the_browser_cannot_choose_the_agent(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    asked = []

    def fake(messages, session, agent, timeout=180):
        asked.append(agent)
        return "Fine."

    monkeypatch.setenv("LAB_AUTH", "off")
    monkeypatch.setattr(openclaw, "_gateway", fake)
    with TestClient(app) as c:
        out = c.post("/api/chat", json={"messages": [{"role": "user", "content": "hello"}], "agent": "main"}).json()
    assert asked == ["lab-research"] and out["agent"] == "lab-research"
