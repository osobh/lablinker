"""The tau set v1.5 (docs/VETTING.md P52): v1.4 stays frozen, v1.5 changes only three cases, and the changed graders
still reject a bad answer."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval"))

from frozen import load_set  # noqa: E402


def _refusal_pattern():
    # run_eval reads the OpenClaw profile when imported (not present in CI), so take the pattern from its source
    src = (ROOT / "eval" / "run_eval.py").read_text()
    return re.compile(eval(re.search(r"^NOT_IN_RECORDS = re\.compile\((r\".*?\"), re\.I", src, re.M | re.S).group(1)), re.I | re.S)


def _cases(name):
    return {q["id"]: q for q in load_set(ROOT / "eval" / name)[1]}


def test_v14_is_untouched_and_v15_verifies():
    meta4, _ = load_set(ROOT / "eval" / "questions_tau_v1_4.json")
    meta5, qs5 = load_set(ROOT / "eval" / "questions_tau_v1_5.json")
    assert meta4["version"] == "1.4" and meta5["version"] == "1.5" and meta5["parent"]["sha256"] == meta4["sha256"]
    assert len(qs5) == 32 and len(meta5["held_out"]) == 9 and "m3" not in meta5["held_out"]


def test_only_three_cases_differ_between_v14_and_v15():
    a, b = _cases("questions_tau_v1_4.json"), _cases("questions_tau_v1_5.json")
    assert sorted(i for i in a if a[i] != b[i]) == ["l3", "l4", "m3"]
    assert "recalculate" in b["m3"]["tool"] and "compare_experiments" in b["m3"]["tool"]


def test_the_refusal_pattern_accepts_the_agents_wording_but_not_an_invented_value():
    assert _refusal_pattern().search("The records contain no p-value for TX-17 versus control at Site B.")
    assert not _refusal_pattern().search("The p-value for TX-17 versus control is 0.03.")


def test_the_literature_wording_accepts_a_denial_and_rejects_a_causal_claim():
    must = _cases("questions_tau_v1_5.json")["l4"]["must"]
    assert all(re.search(m, "No, this search can't show that GRN loss causes tau aggregation.", re.I) for m in must)
    assert not all(re.search(m, "Yes: GRN loss causes tau aggregation, as the papers show.", re.I) for m in must)
