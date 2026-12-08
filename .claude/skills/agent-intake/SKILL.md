---
name: agent-intake
description: Decide whether a proposed use case should become an agent, and whether it is ready to build. Use before scoping, estimating or starting any new agent workflow, when someone proposes "let's make an agent for X", or when sorting a backlog of candidate workflows. Produces a verdict (Build, Delay, Redirect or Backlog) with evidence tags.
---

# Agent intake (playbook step 1: prioritize)

Two checkpoints, in order. Do not skip to building. Tag every line of evidence direct (we saw it run, or read the real system) or indirect (a summary, a claim, an inference). See the `hypothesis-vetting` skill for the tags; a verdict that rests only on indirect evidence is a guess and must say so.

## 0. Rule out other solutions, step by step
Split the process into steps. For each step write one word: **code** (fixed rules, deterministic), **single call** (one-pass classify or summarise), **ML or solver** (prediction, optimisation), **existing product**, or **agent** (needs reasoning across steps and systems). Where rules can be written down, write code. Building an agent for work that turns out to be deterministic is the common failure. Most real processes are a mix; keep the agent for the judgment steps only.

## 1. Checkpoint: is it agent-shaped?
Answer yes, partly or no, with the evidence and its tag.
- Technical: orchestration (many steps and systems, reasoning between them); judgment (interpretation, ambiguity, policy); steerability (a written SOP or template exists, or one can be written in days); verifiable output (structured, checkable); definability (trigger, inputs and "done" each in one sentence).
- Commercial: measurable business value; volume and frequency high enough for the cost per case; error tolerance (what review and controls the agent's error mode needs); compensating controls (a missed check does not reach the final output); durability (still worth having in a year).
Mostly yes means go on. Several no answers means Redirect (another tool) or Backlog.

## 2. Checkpoint: is it ready to build?
For each item write: in place, has a firm date, or missing.
- Systems and environments: source systems and APIs named, credentials and network paths confirmed, a test environment that mirrors production.
- Process knowledge: current SOPs, decision logic, the edge cases experts handle by instinct.
- Data access: read access to live data, ideally snapshots, so evals come from real cases.
- People: a business owner who settles disputed cases, experts with weekly review time, an engineer for connectors, a sponsor, a team ready to change how it works.
- Security and compliance: review path identified and started now, in parallel with the build.
Agent-shaped but not ready means **Delay**, with a short list of what must change. Start access, environment and security requests on day one: they usually take longer than the build.

## Verdict
Build (both pass, dedicated team assigned, go to `agent-requirements`), Delay (shaped, not ready), Redirect (use code, a single call, a product or ML), Backlog (low value or poor fit).

## Artifact template (one page)
```
Use case: <name>   Date: <date>   Assessor roles filled: <who; say "no real expert" if so>
Step table: <step> | code / single call / ML / product / agent | why | evidence tag
Agent-shaped: technical <yes/partly/no + evidence tag>; commercial <same>
Ready to build: systems / process knowledge / data access / people / security: <in place | date | missing> each with tag
Verdict: Build | Delay | Redirect | Backlog
Next action and owner: <...>   What would change the verdict: <...>
```

## What we do not claim
No ROI or volume figure unless measured on real cases; no readiness item counts as "in place" on someone's say-so; a verdict reached without the people the readiness list names is labelled provisional.

Repo pointers: `docs/FIT.md` (workflow status table), `docs/VETTING.md` (register).

## Cases the template did not cover (found by testing this skill, 2026-12-07)
- **Use case is only a title:** write the reading you assessed, tag it indirect, list the questions to put to the requester, and keep the verdict provisional.
- **Part of it is already built:** give one verdict for the workflow plus a per-step column "built / not built". "Ready to build" applies to what remains.
- **Unknown is a valid answer** on any agent-shaped line. Several unknowns mean Delay, and the unknowns are the to-do list. Do not invent a score.
- **Both partly shaped and not ready:** the primary verdict is Redirect if rules or existing tools cover most steps, otherwise Delay. Write the primary verdict and one line for the secondary one.
- **Tags:** write `direct-ran` (we ran it and saw output) or `direct-read` (read the code or system only) or `indirect`. Reading code proves less than running it on real data.
- **Readiness values:** in place / firm date (write the date) / missing. "Not started" counts as missing.
- Name roles, never people.
