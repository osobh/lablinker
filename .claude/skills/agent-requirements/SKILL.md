---
name: agent-requirements
description: Write the Agent Requirement Document (ARD) and the written acceptance criteria for an agent, and lock the bar before building. Use right after an intake verdict of Build, at the start of discovery, when designing the agent or its platform, or when stakeholders disagree on what "good enough" means. Produces an ARD and an acceptance table with a version and a date.
---

# Agent requirements and acceptance criteria (playbook steps 2 to 5)

Start the ARD on day one of discovery, before most sections can be filled. The empty sections set the agenda for each session with the people who do the work, which is a better use of their hour than an open interview. Tag every statement direct (observed in the real process or system) or indirect (summary, claim, inference); see `hypothesis-vetting`.

## ARD sections (all required; write OPEN where nobody has answered)
1. Business problem and impact. 2. Current-state workflow (every step, system and tool; observed end to end) plus **baseline metrics**: volume, cycle time, error rate, one quality measure. If not measured, write "not measured", never an estimate dressed as a number. 3. Proposed agent scope: target-state workflow at the same level of detail as the current state, so an expert can lay the two side by side and see nothing was dropped; which steps the agent takes, which stay with people, where a person reviews, what happens to a case the agent cannot handle. 4. Guardrails and human review. 5. Evaluation and success criteria (link the acceptance table). 6. Security and governance. 7. Roles, risks, dependencies and timeline, each with an owner.

## Design notes to fold in (steps 3 and 4)
Architecture: triggers, tools, decision points, escalation paths, how work splits into sub-agents and tools; keep code where rules suffice. Platform: how tools reach the systems (design tools around the agent's tasks, not around every API endpoint), the runtime and its isolation, credentials and network access, session state, observability. One shared platform per organisation or unit, not one per use case.

## Acceptance table (step 5; agree it in writing with the approvers BEFORE the build)
- Accuracy targets: how measured, sampling coverage, regression approach.
- Critical errors: a short list the agent must never make or must always have caught, agreed with the risk owner; tier the risk and set targets per tier.
- Human-in-the-loop checkpoints for high-risk or irreversible actions.
- Entitlements: what it reads, what it writes, what stays human only.
- Interaction: trigger, where users see output, how they escalate and override.
- Business metrics: leading and lagging, each with its baseline.
Treat targets as a starting point until real experiments exist, then **lock** them (version and date) before production testing. A bar that moves after results is the common reason go-live slips. The bar is a gate, not a ceiling. Any later change is a new version with the reason written down.

## Artifact template
```
ARD v<n>  <date>  Roles: sponsor <name|OPEN> / business owner <name|OPEN> / experts <name|OPEN> / risk owner <name|OPEN> / engineer <name|OPEN>
1..7 sections as above, each statement tagged direct|indirect, gaps written OPEN
Acceptance v<n> LOCKED <date>:
| Measure | Target | How measured | Risk tier | Gate or info | Baseline |
Critical errors: <list>   HITL checkpoints: <list>   Entitlements: <read / write / human only>
```

## What we do not claim
A target is not "agreed" unless the approver named in the roles line has seen it; if every role is played by the build team say so. No baseline, no "improvement" claim.

Repo pointers: `docs/FIT.md`, `docs/VETTING.md`; created in round 4: `docs/ACCEPTANCE.md`, `eval/acceptance.json`, `docs/RUNBOOK.md`.

## Cases the template did not cover (found by testing this skill, 2026-12-07)
- **States:** `DRAFT v0` until every approver role is filled and has seen the targets; only then `LOCKED vN <date> <approver roles>`. With roles OPEN the document stays DRAFT and its targets are proposals, not agreements.
- **Risk tiers:** High = privacy, data sharing, anything irreversible or that reaches another person; Medium = a wrong answer that a person would catch in review; Low = wording and convenience. **Gate** = blocks go-live; **info** = tracked, never blocks.
- **Targets before data:** set them before seeing results. A target chosen after a result is marked `anchored on result` and cannot be a gate until re-measured on fresh cases.
- **Tag syntax:** put `[direct-ran]`, `[direct-read]` or `[indirect]` at the end of each factual sentence or table row.
- **System already built (retrospective mode):** write the ARD from evidence, mark each section `reconstructed`, and treat empty sections as the questions for the first expert session.
- **Design notes** (architecture, platform, sub-agents, observability) go under section 3 as the sub-headings "architecture" and "platform".
- Add "sampling" and "regression approach" columns to the accuracy rows.
- Name roles, never people.
