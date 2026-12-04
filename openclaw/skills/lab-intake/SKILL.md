---
name: lab-intake
description: Send files a scientist shares in chat (cell images, notes, plots, tables) into the Lab Linker pipeline for processing. Use when someone attaches research files or asks to upload them.
---

# Lab intake

## Commands

- `python3 scripts/lablinker.py upload <site letter> <file> [<file> ...]`: sends files to the pipeline, which stores originals read-only, extracts facts, links them into the knowledge graph, and runs the quality checks.

## Rules

- Ask which site the files came from if it isn't clear.
- After uploading, tell the person the pipeline is running and that problems will appear in the review queue.
- Never upload files that contain real patient information. If a person says a file does, stop and tell them.
