---
name: agent-hillclimb
description: Improve an agent against its evals in a disciplined loop of run, read traces, cluster failures, patch one cause, rerun. Use when eval results miss the acceptance bar, when a failure list comes back from a run, or when tempted to patch the latest failing case. Produces a cluster table, a patch plan, a budget and stop rule, and new eval cases.
---

# Hillclimbing (playbook step 8)

Hillclimbing is refining the agent's instructions, tools and skills until it meets the locked acceptance criteria on a frozen golden set (see `agent-evals`). Fix the most common failure mode first, not the most recent case.

## Before starting
Write a **budget and stop rule**: maximum rounds and maximum cost, and what result ends the climb (bar met on the frozen set) or the attempt (no gain after N rounds). Each round runs every case plus graders, so use a small subset for quick checks and full runs only to confirm. Record the starting version and score.

## One round
1. **Run the full set**, several trials per case (a single trial cannot show a rate).
2. **Read the traces**, not only the answers: tool calls, arguments, intermediate results, and the final text. Mark positive and negative steps.
3. **Cluster the failures.** Group by root cause, for example: wrong tool, stopped before verifying, added a number the tool never returned, narrated instead of answering, grader flagged a correct answer, a tool result too long to use, slow because of payload size. Count each cluster. Tag each cause direct (seen in a trace) or indirect (guessed).
4. **Check ground truth first.** Sometimes the label or the grader is wrong and the agent is right. That is a version change in the eval set, not an agent patch.
5. **Patch the primitives**, smallest first: tool output or tool description, then skill text, then system prompt. Prefer fixing at the source (let the tool return the total) over asking the model to compute.
6. **Rerun** the failed cases plus a regression subset, then the full set to confirm. Ship as a versioned release (commit, model pins). Each fixed failure becomes a new eval case in the next set version.
7. **Held-out check once**, at the end, before release. If it fell while the training part rose, stop: it is overfitting.

## Artifact template
```
Climb record <date>  start: version <v>, score <s>   budget: <rounds, cost>   stop rule: <...>
| Cluster | Cases | Trials failed | Root cause (tag) | Patch (file, change) | After |
Ground-truth or grader fixes: <list, with version bump>
New cases added: <ids>   Held-out before / after: <x / y>   Release: <commit, model pins>
Outcome: bar met | not met, reasons; remaining clusters, ranked
```

## What we do not claim
A rate from one or two trials; improvement shown only on the cases used for fixing; a cause nobody saw in a trace. If the bar is not met, report it as not met and keep the target; do not lower it afterwards.

Repo pointers: `eval/run_eval.py`, `eval/tau_live.py`, `eval/scorecard.py`, results in `eval/results_*.jsonl`, record in `docs/VETTING.md`; agent files under `openclaw/skills/` and `openclaw/workspaces/*/AGENTS.md` (run `make sync-skills` after editing). Tags: `hypothesis-vetting`.

## Cases the template did not cover (found by testing this skill, 2026-12-07)
- **Defaults when none are given:** 3 trials per case, at most 2 rounds, and the bar is the locked acceptance bar. If no bar is locked, stop and say so; never invent one.
- **Cluster order:** first check ground truth and grader (step 4): a grader fix is a version bump, not an agent patch. Then rank agent and tool failures by trials failed (not cases). A real agent failure outranks a grader artefact only after the grader fix is confirmed. Write which rule you applied.
- **Template additions:** a `status` column (proposed / already in tree / deployed / confirmed) and a line "run predates fix? yes/no, evidence" with the commit and run timestamps.
- **Starting version:** results rows should carry the commit and model pin. If they do not, derive from commit and file timestamps and tag it indirect; the first patch is then to log them.
- **Tool output missing from the log:** say so, tag the cause indirect, and make logging the tool text the first action.
- **Code changes** (tools, grader) have a release step: deploy, check the deployed commit, then rerun. Prompt and skill files need the repo's sync step.
- **Slow answers** are a cluster when over the locked time target; find where the time goes (tool versus agent) before patching.
- **New cases:** one per distinct cause plus one negative control; name them `<origin id>-v<version>-<n>`.
- The held-out check needs a named held-out set; if none exists, say so rather than leaving blanks.
