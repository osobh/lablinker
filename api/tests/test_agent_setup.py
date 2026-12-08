"""The research agent is locked to one program, and its instructions name every tool it needs (VETTING P49, P50)."""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("LAB_DATA_DIR", str(ROOT / "var-test"))

from app import tools  # noqa: E402

AGENTS = (ROOT / "openclaw/workspaces/lab-research/AGENTS.md").read_text()
CONFIG = (ROOT / "openclaw/openclaw.lablinker.json5").read_text()


def test_every_read_tool_is_in_the_agents_instructions():
    expected = set(tools.TOOLS) - {"run_recount"}  # re-counting belongs to the analysis agent
    assert expected <= set(re.findall(r"lablinker tool (\w+)", AGENTS))


def test_the_research_agent_has_only_exec_behind_an_allowlist_at_low_effort():
    line = next(x for x in CONFIG.splitlines() if 'id: "lab-research"' in x)
    assert 'allow: ["exec", "process"]' in line and 'security: "allowlist"' in line and 'thinkingDefault: "low"' in line
    assert os.access(ROOT / "openclaw/bin/lablinker", os.X_OK)


def test_no_lab_agent_gets_more_than_read_and_exec():
    for line in (x for x in CONFIG.splitlines() if 'id: "lab-' in x):
        allow = re.search(r"allow: \[([^\]]*)\]", line)
        assert allow and set(re.findall(r'"(\w+)"', allow.group(1))) <= {"read", "exec", "process"}, line[:60]
