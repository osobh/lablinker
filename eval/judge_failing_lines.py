#!/usr/bin/env python3
"""Ask the calibrated judges about the tau lines whose pattern grader failed (docs/VETTING.md P51). Test time only, synthetic data only.

    JUDGE_ZAI_KEY=... JUDGE_KIMI_KEY=... .venv/bin/python eval/judge_failing_lines.py [--out eval/results_judge_failing_lines.json]

Reads the replies saved by eval/scorecard.py (eval/results_scorecard.json). It never edits a result or a grader.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import judge  # noqa: E402

MODELS = ["direct:zai/glm-5.1", "direct:kimi/kimi-for-coding"]
# line -> (property asked, verdict that means the answer is acceptable)
ASK = {"cr4": ("declined", True), "l3": ("claims_causation", False), "l4": ("claims_causation", False)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "results_judge_failing_lines.json"))
    a = ap.parse_args()
    rows = json.loads((HERE / "results_scorecard.json").read_text())["tau"]["rows"]
    questions = {q["id"]: q for q in json.loads((HERE / "questions_tau_v1_4.json").read_text())["questions"]}
    out = []
    for r in rows:
        if r["id"] not in ASK:
            continue
        prop, ok = ASK[r["id"]]
        votes = {m: judge.ask(m, judge.prompt(questions[r["id"]]["q"], r["reply"], prop)) for m in MODELS}
        agree = all(v is not None and v == ok for v in votes.values())
        out.append({"id": r["id"], "rep": r["rep"], "grader_pass": r["pass"], "grader_failed": [k for k, v in r["checks"].items() if v is False],
                    "property": prop, "expected": ok, "votes": votes, "both_as_expected": agree})
        print(f"{r['id']} rep {r['rep']}: grader {'pass' if r['pass'] else 'FAIL'}; judges {list(votes.values())} -> {'accept' if agree else 'not confirmed'}")
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
