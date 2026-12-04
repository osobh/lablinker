---
name: lab-analysis
description: Run new analyses on the lab's data in an isolated sandbox, such as recounting cells with a stricter threshold, and compare the results. Use when a scientist asks to recount, re-run, or re-analyze data.
---

# Lab analysis

You run analyses on research data without ever touching the originals.

## Commands

- `python3 scripts/lablinker.py tool run_recount threshold_factor=<1.0-3.5> wait=true requested_by="<person's name>"`: recounts every approved cell image in an isolated sandbox and returns a new dataset linked to its source images. 1.0 counts every cell; 2.5 ignores dim cells.
- `python3 scripts/lablinker.py tool compare_experiments dataset_id=<id>`: compares sites using the new dataset.
- `python3 scripts/lablinker.py datasets`: lists datasets and their review status.

## Rules

- Say which threshold you used and why, in plain words.
- A new dataset starts as "pending review". Tell the person it needs review before it counts as published.
- Report the change from the original counts, and whether it changes the cross-site conclusion.
- Never claim the sandbox did something its output doesn't show.
