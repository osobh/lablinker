---
name: agent-release
description: Gate a release of an agent, record the go or no-go decision with its evidence, and plan rollout and upkeep. Use before pushing prompt, skill, tool or model changes to production, when deciding go-live, when planning staged rollout or reducing human review, or after a model upgrade. Produces a go/no-go record with owner, rollback trigger and monitoring plan.
---

# Release gate, go-live and upkeep (playbook steps 9, 11, 12, 13)

Go-live should be close to mechanical: the bar was agreed earlier (`agent-requirements`), the evidence comes from `agent-evals` runs, and the approvers confirm a bar they set.

## Gate checklist (answer each pass, fail or not done, with evidence tag)
- Production stack up: tools repointed to real systems with production credentials, trigger working, UI deployed, identity and entitlements as agreed; a **smoke test** shows the agent reaches every tool and completes a case.
- Scorecard against the **locked** bar: every gate line, per tier, held-out reported separately. Any critical error fails the gate. Misses are reported as misses.
- Fallback and rollback tested (stop the agent runtime, confirm the safe path answers and says so).
- **Shadow mode** (agent runs on live cases beside the current process, experts grade both on one rubric): done or not done. Say which; a code-vs-agent comparison is not the same thing.
- Cost and latency measured, not assumed.
- Operations ready: a named owner (role and person), a rollback trigger specific enough for whoever is on call to act on without a meeting, a trained team, governance documents matching the new process.
Two common failure modes: no single decision owner; operations not ready.

## Rollout (step 12)
Choose all at once, by case type, or a time-boxed pilot. Start where the agent did best in shadow or evals, then widen. Human review comes down the same way: launch with a person checking some or all output, and agree in advance the evidence that allows smaller samples. Plan cutover for cases in flight. Train people on what it does, what it does not, how to escalate and override, and that overriding is expected.

## Upkeep (step 13)
Owner keeps the runbook, eval suite, prompts and rollback current. Changes to prompts, tools or the model go through review, the eval suite, and staged rollout. Run sampled quality checks on live output, regression evals on every change including model upgrades (a routine change when the suite exists), and alerts on drift and on cost per case. Each case reviewers find wrong joins the next eval version. When a procedure changes, change the agent's instructions at the same time.

## Artifact template
```
Go/no-go record  <date>  release <commit, model pins>  bar version <v> locked <date>
Decision: GO | NO-GO | GO with conditions <list>   Decision owner: <role/name | OPEN>   Approvers: <names | "build team only">
Gate table: item | result | evidence | tag
Misses against the bar: <list, unchanged targets>   Shadow mode: done | not done
Rollback trigger: <condition -> action -> who>   Rollout stage: <...>   Review level: <...>
Monitoring: <checks, schedule, alert threshold, owner>   Next review date: <...>
```

## What we do not claim
No GO without the named owner's decision; if the build team decided, write "build team only". A passing scorecard on generated data supports the mechanisms, not production readiness.

Repo pointers: `docs/SCORECARD.md`, `eval/scorecard.py`, `scripts/weekly_update.sh` (scheduled job pattern, `status` exits non-zero on failure), `docs/VETTING.md`; created in round 4: `docs/RUNBOOK.md`, `docs/ACCEPTANCE.md`, `eval/acceptance.json`. Tags: `hypothesis-vetting`.

## Cases the template did not cover (found by testing this skill, 2026-12-07)
- **One release commit:** name it. Evidence from an earlier commit counts only if the diff since then does not touch the path it tested; otherwise write `not covering`.
- **A fix made after seeing a failing run:** the next pass is a caveat, not a clean pass. For GO, also run once on cases not used when the fix was made.
- **GO with conditions** only for items that are not on the locked bar. Any miss of a locked bar line is NO-GO, however small; fix and re-run, never re-grade.
- **Which environment is the gate:** the one users will use (the hosted stack for a hosted pilot). Local results are info.
- **Tiers:** use the tiers in the acceptance document; if none exist, say "no tiers defined" and report per question group.
- **Rollback trigger:** give conditions with the numbers left for the owner to fill in, and mark the whole trigger `proposed, not agreed` until an owner confirms.
- **Rollout and review fields** may be sections, not single fields, when a rule over time is needed.
- Name roles, never people.
