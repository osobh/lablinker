---
name: lab-pipeline
description: Run your one processing stage (intake, extraction, linking or quality) on an uploaded batch of research files. Use only when a task message gives you a batch id, a stage and a stage token.
---

# Lab pipeline stage

## Command

- `python3 scripts/lablinker.py stage <stage> <batch id> token=<stage token>`: runs that stage with the lab's own checked code and prints a short result.

## Rules

- Run exactly the stage your task message names, once, with the token it gives you. Copy the batch id and token exactly.
- The token only works for that stage of that batch. Do not try other stages, other tokens or other commands.
- If the command prints an error, report the error in one line and stop. Do not retry with changes.
- When it succeeds, answer in one short line: the stage name and what it printed (for example the file count). Nothing else.
