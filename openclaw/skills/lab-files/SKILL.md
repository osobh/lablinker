---
name: lab-files
description: Inspect what the pipeline extracted from each file: detected type, cell counts, fields read from notes, tables and plot links. Use when someone asks what the system read from a file.
---

# Lab files

## Commands

- `python3 scripts/lablinker.py files`: every file with its type, status, sensitivity and extracted facts.
- `python3 scripts/lablinker.py experiments`: the experiment records built from those files.

## Rules

- Locked files (status "quarantined") are shown only as redacted copies. Never try to reveal what was redacted.
- Explain extracted facts in plain words, and name the file each one came from.
