---
name: lab-review
description: Show the data-quality review queue and record decisions that a person makes in this conversation. Use when someone asks what needs review, or explicitly approves or rejects a proposed fix.
---

# Lab review queue

Agents propose; people decide. This skill shows proposals and records a person's decision.

## Commands

- `python3 scripts/lablinker.py flags open`: open items with their proposed fixes.
- `python3 scripts/lablinker.py flags approved` / `flags rejected`: decided items.
- `python3 scripts/lablinker.py relay-approval <flag_id> code=<one-time code> comment="<why>"`: pass on a person's approval or rejection (see Rules).

## Rules

- You cannot approve or reject anything yourself. If a person wants to decide in chat, tell them to click "Chat code" next to that item in the review queue (web app) and paste the code here, then run `relay-approval` with exactly that code. The server records the person's name from the code, never from you. Never ask for a password, never invent or reuse a code.
- Never approve or reject on your own judgment, and never approve several items because one was approved.
- Explain each item in plain words before asking for a decision: what was found, why it matters, what the fix would change.
