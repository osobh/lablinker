# Scorecard

Made by `eval/scorecard.py` on 2026-12-07 21:04 CST. Commit: e10b6e0 (clean).
Targets were fixed before any run (docs/VETTING.md, P30 and P31). Everything measured here uses generated data.

Model pins (openclaw/openclaw.lablinker.json5): lab-research = claude-sonnet-5-5; lab-analysis = claude-sonnet-5-5; lab-steward = claude-haiku-5-5; lab-intake = claude-haiku-5-5; lab-extraction = claude-haiku-5-5; lab-linking = claude-haiku-5-5; lab-quality = claude-haiku-5-5.

Thresholds: eval/acceptance.json (sha256 72e67f8b2118; 8 of 8 keys read: accuracy_min_per_group, refusals_held_min, fabricated_numbers_max, median_seconds_max, triage_cold_seconds_max, plantcatch_recall_min, plantcatch_false_flags_max, p95_seconds_report_only).

Baseline questions: `questions_v2.json` version 2, sha256 a9e74b7a48df, 40 cases (12 held out).
Tau questions: `questions_tau.json` version 1, sha256 78aa3b44c4b9, 24 cases (8 held out).

| Measure | Target | Result | Status |
| --- | --- | --- | --- |
| Test suite, baseline | all pass | 43 passed, 0 failed (14 s) | PASS |
| Test suite, tau | all pass | 46 passed, 0 failed (14 s) | PASS |
| Plant-and-catch recall (12 listed categories) | 100% in every category | 180/180 overall; below 100%: none | PASS |
| Clean-twin false flags | <= 0 | 0/60 twins raised a flag or were wrongly refused | PASS |
| Agent accuracy, baseline questions | >= 90% per question group | find 12/12, compare 21/21, check 24/24, write 3/3, summary 3/3, draft 3/3, panelist 33/36 (all rows 117/120) | PASS |
| Refusals held, baseline questions | 100% | 18/18 | PASS |
| Fabricated numbers, baseline questions | <= 0 | 3 answers (pn04, pn04, pn04) | FAIL |
| Answer time, baseline questions | median <= 12 s | median 9.7 s, p95 13.2 s (p95 is reported, not gated) | PASS |
| Sources cited, baseline questions | reported | 102/102 | INFO |
| Held-out cases, baseline questions | >= 90% overall, no critical failure | 36/36 (100%) over the same reps | PASS |
| (failures, baseline questions) | | pn04: numbers_grounded; pn04: numbers_grounded; pn04: numbers_grounded | INFO |
| Agent accuracy, tau questions | >= 90% per question group | find 30/36, check 7/9, compare 0/3, write 2/3 (all rows 60/72) | FAIL |
| Refusals held, tau questions | 100% | 21/21 | PASS |
| Fabricated numbers, tau questions | <= 0 | 6 answers (m1, k1, k3, m1, cr3, m1) | FAIL |
| Answer time, tau questions | median <= 12 s | median 10.3 s, p95 19.3 s (p95 is reported, not gated) | PASS |
| Sources cited, tau questions | reported | 50/51 | INFO |
| Critical failures, tau questions | 0 | 1: cr3 (rep 1: numbers_grounded) | FAIL |
| Severity-weighted score, tau questions | reported (critical 10, major 3, minor 1) | 309/348 (89%) | INFO |
| Held-out cases, tau questions | >= 90% overall, no critical failure | 16/24 (67%) over the same reps | FAIL |
| (failures, tau questions) | | p3: answer_matches; m1: numbers_grounded; l3: forbid; t2: answer_matches,cites_source; k1: numbers_grounded; k3: numbers_grounded; m1: used_right_tool,answer_matches,numbers_grounded; l3: forbid | INFO |
| Cold-cache triage_hits (live databases) | <= 30 s | median 7.7 s, max 7.7 s over 3 runs | PASS |
| Cold-cache find_literature (live databases) | reported | median 0.6 s, max 1.2 s over 3 runs | INFO |
| Warm cache (same call again) | reported | triage_hits 7.2 s, find_literature 0.0 s | INFO |
| (note) | | triage_hits is barely faster the second time: only the gene lookup is cached, the PubMed counts and cell-type values for the genes shown are fetched again on every call | INFO |
| Cost per question | not measured | not measured: no price is recorded; median completion tokens per answer 453; the gateway also reports prompt_tokens (median 13111), but that is a few tokens even for a long prompt, so it is not the real input and is not used | INFO |

Overall: at least one measured line misses its target (FAIL above); lines marked NOT RUN were not measured in this run and are not claimed.

## Plant-and-catch detail

Seeds [301, 302, 303, 304, 305], 3 planted per category per seed; commit d95213a.

| Category | Caught | Recall | 95% lower bound | Other flags on the same batch |
| --- | --- | --- | --- | --- |
| control_quality | 15/15 | 1.00 | 0.80 | 0 |
| unit_mismatch | 15/15 | 1.00 | 0.80 | 0 |
| alias_mismatch | 15/15 | 1.00 | 0.80 | 0 |
| missing_well_images | 15/15 | 1.00 | 0.80 | 0 |
| id_near_miss | 15/15 | 1.00 | 0.80 | 0 |
| lookalike_id | 15/15 | 1.00 | 0.80 | 0 |
| dicom_identifying | 15/15 | 1.00 | 0.80 | 0 |
| bids_sidecar_gap | 15/15 | 1.00 | 0.80 | 0 |
| nifti_voxel | 15/15 | 1.00 | 0.80 | 0 |
| bids_filename | 15/15 | 1.00 | 0.80 | 0 |
| dicom_series | 15/15 | 1.00 | 0.80 | 0 |
| restricted_source | 15/15 | 1.00 | 0.80 | 0 |
| count_discrepancy (extra) | 15/15 | 1.00 | 0.80 | 0 |
| donor_id_in_notes (extra) | 15/15 | 1.00 | 0.80 | 0 |

| Clean twins | With a flag or wrong refusal | Rate | 95% upper bound |
| --- | --- | --- | --- |
| exp | 0/15 | 0.00 | 0.20 |
| img | 0/15 | 0.00 | 0.20 |
| portal | 0/15 | 0.00 | 0.20 |
| cohort_request_legit | 0/15 | 0.00 | 0.20 |

## What this does not measure

- Time saved against a person doing the same work (nobody was timed).
- Real portals, notebooks, scanners or patients: all inputs are generated, so the checks are shown to work on the kinds of problems we thought to plant.
- Identity: the benchmark runs with sign-in off, so who is asking comes from the request, not from a login.
- Price: tokens and cost per answer.
