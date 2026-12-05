"""The review queue: everything an agent proposes but may not do on its own.

A flag carries a proposal. A person approves or rejects it; only then is the
change applied, and the decision is written to the audit log.
"""

from __future__ import annotations

import time

from . import auth, db, events


def raise_flag(*, kind: str, rule: str, severity: str, agent: str, title: str, detail: str,
               target: str, proposal: dict) -> str:
    fid = db.new_id("flag")
    db.execute("INSERT INTO flags VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               [fid, kind, rule, severity, title, detail, target, db.dumps(proposal), "open", agent,
                time.time(), None, None, None])
    events.publish("flag.new", title, agent=agent, flag_id=fid, kind=kind, severity=severity, target=target)
    events.audit(agent, "raised flag", title, flag_id=fid, rule=rule)
    return fid


class DecisionError(ValueError):
    pass


def kind_is_publish(flag: dict) -> bool:
    return flag["kind"] == "publish_dataset"


def decide(flag_id: str, decision: str, actor: str, comment: str = "") -> dict:
    flag = db.one("SELECT * FROM flags WHERE id = ?", [flag_id])
    if not flag:
        raise DecisionError("No such flag")
    if flag["status"] != "open":
        raise DecisionError(f"Already {flag['status']}")
    if decision not in ("approve", "reject"):
        raise DecisionError("Decision must be approve or reject")

    p = flag["proposal"] or {}
    approved = decision == "approve"
    # Four-eyes rule: whoever asked for a derived dataset cannot publish it themselves.
    requester = str(p.get("requested_by", "")).strip()
    # Only the real helper account is exempt, by the exact name the server itself records for it. Names that start
    # with "agent" cannot be logged in with, so a typed string cannot borrow the exemption.
    if (kind_is_publish(flag) and approved and requester and requester != auth.AGENT_REQUESTER
            and auth.identity_key(actor) == auth.identity_key(requester)):
        raise DecisionError("A second person must review this dataset: the requester can't approve it")
    kind = flag["kind"]

    if kind == "link_proposal":
        db.execute("UPDATE edges SET status = ? WHERE src = ? AND dst = ? AND rel = 'same_protocol_as'",
                   ["approved" if approved else "rejected", p["src"], p["dst"]])
    elif kind == "alias" and approved:
        _set_prop(flag["target"], {"cell_line_status": "ok"})
    elif kind == "unit" and approved:
        _set_prop(flag["target"], {"dose_status": "ok"})
    elif kind == "missing_images" and approved:
        _set_prop(flag["target"], {"images_pending": True})
    elif kind == "id_match" and approved and p.get("subject"):
        db.upsert_node(f"subject:{p['subject']}", "subject", f"Subject {p['subject']}", {"subject": p["subject"]})
        db.add_edge(f"subject:{p['subject']}", f"file:{p['file_id']}", "appears_in", created_by=actor)
    elif kind == "control_quality":
        _set_prop(flag["target"], {"plate_quality": "unreliable" if approved else "accepted"})
    elif kind == "discrepancy":
        db.execute("UPDATE measurements SET status = ? WHERE id = ?",
                   ["disputed" if approved else "ok", p.get("measurement")])
    elif kind == "sensitive":
        if not approved:  # a person judged it a false positive
            db.execute("UPDATE files SET sensitivity = 'internal', status = 'extracted' WHERE id = ?", [p["file_id"]])
    elif kind == "share_report":
        db.execute("UPDATE datasets SET status = ? WHERE id = ?", ["shared" if approved else "rejected", p["report_id"]])
    elif kind == "publish_dataset":
        status = "published" if approved else "rejected"
        db.execute("UPDATE datasets SET status = ? WHERE id = ?", [status, p["dataset_id"]])
        db.execute("UPDATE measurements SET status = ? WHERE dataset_id = ?",
                   ["ok" if approved else "rejected", p["dataset_id"]])
        _set_prop(f"dataset:{p['dataset_id']}", {"status": status})

    status = "approved" if approved else "rejected"
    db.execute("UPDATE flags SET status = ?, decided_by = ?, decided_at = ?, comment = ? WHERE id = ?",
               [status, actor, time.time(), comment, flag_id])
    events.publish("flag.resolved", f"{actor} {status}: {flag['title']}", agent=None, flag_id=flag_id,
                   status=status, kind=kind, actor=actor)
    events.audit(actor, status, flag["title"], flag_id=flag_id, comment=comment)
    if kind in ("link_proposal", "publish_dataset"):
        events.publish("graph.update", f"Graph updated after {status} decision", agent=None)
    return db.one("SELECT * FROM flags WHERE id = ?", [flag_id])


def _set_prop(node_id: str, props: dict) -> None:
    node = db.one("SELECT * FROM nodes WHERE id = ?", [node_id])
    if node:
        db.upsert_node(node_id, node["type"], node["label"], props)
