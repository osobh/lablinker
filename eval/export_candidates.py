"""Turn reviewers' verdicts into CANDIDATE eval cases (never into a frozen question file).

  python eval/export_candidates.py --feedback <data dir>/feedback.jsonl [--out eval/candidates.jsonl] [--all]

By default only "wrong" and "unsure" verdicts become candidates (a "right" is not a failure to learn from; --all keeps them).
A candidate keeps the question, what the assistant answered, the verdict and the reviewer's note as the REASON, and leaves
`severity` and `must` empty: a person fills those in, then moves the case into the NEXT version of the question set
(a frozen set is never edited; see the agent-evals skill). Running it twice adds nothing: ids come from the content.
"""
import argparse, hashlib, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cand_id(row: dict) -> str:
    return "cand-" + hashlib.sha1(f"{row.get('ts')}|{row.get('question')}|{row.get('answer')}".encode()).hexdigest()[:10]


def to_candidate(row: dict) -> dict:
    return {"id": cand_id(row), "source": "feedback", "status": "candidate", "q": row["question"],
            "observed_answer": row["answer"], "verdict": row["verdict"], "reason": row.get("note", ""),
            "tools": row.get("tools", []), "sources": row.get("sources", []), "reviewer": row.get("reviewer"), "ts": row.get("ts"),
            "severity": None, "must": []}


def existing_ids(path: str) -> set:
    if not os.path.exists(path):
        return set()
    return {json.loads(l)["id"] for l in open(path) if l.strip()}


def export(feedback_path: str, out: str, keep_right: bool = False) -> list[dict]:
    if os.path.basename(out).startswith("questions"):
        raise SystemExit("refusing to write into a question file: candidates go to their own file")
    rows = [json.loads(l) for l in open(feedback_path) if l.strip()]
    seen, new = existing_ids(out), []
    for r in rows:
        if r["verdict"] == "right" and not keep_right:
            continue
        c = to_candidate(r)
        if c["id"] not in seen:
            new.append(c); seen.add(c["id"])
    if new:
        with open(out, "a") as f:
            for c in new:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    return new


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--feedback", required=True, help="feedback.jsonl in the API's data dir")
    ap.add_argument("--out", default=os.path.join(ROOT, "eval", "candidates.jsonl"))
    ap.add_argument("--all", action="store_true", help="also keep verdicts of 'right'")
    a = ap.parse_args()
    got = export(a.feedback, a.out, a.all)
    print(f"{len(got)} new candidate(s) written to {a.out}")
    for c in got:
        print(f"- {c['id']} [{c['verdict']}] {c['q'][:70]}  reason: {c['reason'] or '(none given)'}")
