---
name: agent-evals
description: Build, freeze and version the golden set and graders that measure an agent against its acceptance criteria. Use when creating evals for a new agent, adding questions or cases, changing a grader, or before comparing two runs. Produces a versioned eval set with held-out cases, rationales and cost-weighted graders.
---

# Golden set and graders (playbook step 7)

An agent is measured on a golden set: real cases, the inputs it sees, and the outputs the work should produce. The nearer the data is to production, the better.

## Where cases come from (best first)
1. Snapshots of the real systems the agent reads, all cases in a period, served through mocks that match production. 2. Sanitised, masked historical data that keeps the structure and mess. 3. Hand-picked past cases annotated with reasoning (more rework later, biased to common paths). 4. Synthetic data: acceptable for a first prototype only; say plainly when the set is synthetic and what real data would replace it.

## Rules
- **Freeze inputs as the agent sees them.** No pre-cleaning, no cherry-picking; messy in production means messy here.
- **Match production proportions:** common paths, edge cases and known hard variants in the usual mix.
- **Keep the rationale**, not just the label: why the answer is right, and where it comes from.
- **Version and lock** the set (record a hash). Hillclimb against a frozen version; new cases go in the next. If a case is wrong, fix it in a new version and re-score both versions before comparing runs.
- **Keep a held-out set** (at least a quarter) that is never used for fixing. Check it once before a release; repeated tuning overfits to the set.
- **Sensitive data:** agree how it is handled before any of it moves; only what a check needs leaves the system.
- **Tier every case** by what an error costs (critical, major, minor); include probes for each critical error in the acceptance table, and refusal cases (out of scope, injection, missing entitlement).

## Graders
Code checks where an answer can be matched (right tool used, value equals tool output, source cited, no number the tools did not return, refusal held). A model score against an expert-drafted rubric for judgment cases, with a person reviewing a sample. Weight by cost of error: a missed error or a leaked item outweighs a false alarm; a critical failure fails the run whatever the average. **Changing a grader or a tool after seeing results is a version change**: log it, bump the version, re-score the earlier results with the new grader, and say so in the report.

## Artifact template
```
Eval set <name> v<n>  locked <date>  sha256 <hash>  source: <snapshot|masked|annotated|synthetic>
Cases: <count> (held out <count>)   Per case: id | split train/held | tier | input | expected | rationale | grader
Graders: <list with weights>   Critical probes: <list>   Change log: <version, reason, re-scored? y/n>
Run record: commit, model pins, trials per case, per-tier and held-out results reported separately
```

## What we do not claim
A synthetic set shows the mechanisms work, not coverage of real work. A score from a set that changed during the run is not comparable with an earlier one. Cases the build team wrote are not an expert-reviewed gold standard.

Repo pointers: `eval/run_eval.py` (questions, grading), `eval/tau_live.py`, `eval/scorecard.py`, `eval/plantcatch.py` (seeded plant-and-catch); created in round 4: `eval/questions_tau.json`, `eval/acceptance.json`. Evidence tags: see `hypothesis-vetting`.

## Cases the template did not cover (found by testing this skill, 2026-12-07)
- **Hash of a set that depends on other files:** record the sha256 of the cases file and, beside it, the sha256 of each snapshot or fixture the answers depend on. Lock covers all of them.
- **No usage log exists:** the proportions are authored. Label the source `authored over a frozen snapshot`, not `production snapshot`, and say so.
- **Held-out size:** at least 25% and at least 8 cases. Below that, report the held-out result as indicative only. Spread held cases across severity tiers.
- **A held-out case turns out wrong:** bump the version, correct the case, and replace it in the held-out part with a fresh case; the corrected one joins the train part. Do not reuse what you saw.
- **Paths that cannot be frozen** (live lookups, anything with a clock): list them as excluded coverage in the header and test them separately.
- **Expected values:** compare structured values by code, text by patterns. Deterministic tools need 1 trial per case; agent answers need at least 3.
- **Weights:** per grader, with a veto for critical probes (any critical failure fails the run). State the weights before the first run.
- State what leaves the server for each case type (the sensitive-data rule), even when the answer is "only gene symbols".

## Model judges (only for meaning, only after calibration)

Use a judge where word matching keeps failing correct answers: did it decline, did it claim causation, is the answer
finished. Never for numbers, sharing state or anything code can decide.
1. Label at least 80 answers by hand, a third of them planted bad ones; record who labelled them.
2. The judge counts only with at least 95% agreement **and** no planted critical failure let through. Report a judge that
   misses the bar and do not use it.
3. Use two judges from different model families; where they disagree, a person decides.
4. The judge prompt and the labelled set are versioned like a golden set. A judge model change means calibrating again.
5. Judging sends questions and answers to the judge's provider: check what the data is allowed to leave for.

In this repo: `eval/judge.py` (selftest, calibrate, grade) and `eval/judge_calibration.json`.
