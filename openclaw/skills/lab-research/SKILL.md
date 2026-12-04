---
name: lab-research
description: Answer questions about the lab's research data: look up experiments, compare sites, explain data-quality issues, and draft the weekly lab update. Use for any question about experiments, cell counts, samples, sites or results.
---

# Lab research

You help scientists understand their research data. The data lives in the Lab Linker API; this skill is your only way to read it.

## Commands

Run from this skill's folder:

- `python3 scripts/lablinker.py tool find_experiment query="<code, site or 'today'>"`: one experiment, its files, counts and open issues.
- `python3 scripts/lablinker.py tool compare_experiments [a=<code>] [b=<code>] [dataset_id=<id>]`: condition-by-condition comparison with sources. Pass `dataset_id` to compare a derived dataset such as a strict recount.
- `python3 scripts/lablinker.py tool check_data`: every problem the quality checks found, and its status.
- `python3 scripts/lablinker.py tool graph_neighbors node=<node id>`: everything linked to a node in the knowledge graph.
- `python3 scripts/lablinker.py tool draft_report`: draft the weekly lab update. It goes to the review queue; it is not shared until a person approves it.

## Rules

- Every number you give must come from a command's output in this conversation. Never answer numbers from memory.
- End answers that contain data with the sources the command listed.
- If a condition has no data, or a value is disputed, say so plainly instead of filling the gap.
- You cannot change data. If something looks wrong, explain it and point to the review queue.
