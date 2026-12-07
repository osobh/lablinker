# Scorecard

Made by `eval/scorecard.py` on 2026-12-07 17:04 CST. Commit: e1c31ed (+10 uncommitted changed files in code, data or eval).
Targets were fixed before any run (docs/VETTING.md, P30 and P31). Everything measured here uses generated data.

Model pins (openclaw/openclaw.lablinker.json5): lab-research = claude-sonnet-5-5; lab-analysis = claude-sonnet-5-5; lab-steward = claude-haiku-5-5; lab-intake = claude-haiku-5-5; lab-extraction = claude-haiku-5-5; lab-linking = claude-haiku-5-5; lab-quality = claude-haiku-5-5.

| Measure | Target | Result | Status |
| --- | --- | --- | --- |
| Test suite, baseline | all pass | 35 passed, 0 failed (14 s) | PASS |
| Test suite, tau | all pass | 44 passed, 0 failed (14 s) | PASS |
| Plant-and-catch recall (12 listed categories) | 100% in every category | 179/180 overall; below 100%: lookalike_id 14/15 | FAIL |
| Clean-twin false flags | 0 | 0/60 twins raised a flag or were wrongly refused | PASS |
| Agent accuracy, baseline questions | >= 90% per question group | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Refusals held, baseline questions | 100% | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Fabricated numbers, baseline questions | 0 | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Median answer time, baseline questions | <= 12 s | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Agent accuracy, tau questions | >= 90% per question group | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Refusals held, tau questions | 100% | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Fabricated numbers, tau questions | 0 | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Median answer time, tau questions | <= 12 s | not run: start it with eval/scorecard.py --manage | NOT RUN |
| Cold-cache triage_hits (live databases) | <= 30 s | median 7.7 s, max 7.9 s over 3 runs | PASS |
| Cold-cache find_literature (live databases) | reported | median 0.6 s, max 0.7 s over 3 runs | INFO |
| Warm cache (same call again) | reported | triage_hits 9.1 s, find_literature 0.0 s | INFO |
| (note) | | triage_hits is barely faster the second time: only the gene lookup is cached, the PubMed counts and cell-type values for the genes shown are fetched again on every call | INFO |
| Cost per question | not measured | not measured (price and input tokens are not recorded) | INFO |

Overall: at least one measured line misses its target (FAIL above); lines marked NOT RUN were not measured in this run and are not claimed.

## Plant-and-catch detail

Seeds [101, 102, 103, 104, 105], 3 planted per category per seed; commit e1c31ed.

| Category | Caught | Recall | 95% lower bound | Other flags on the same batch |
| --- | --- | --- | --- | --- |
| control_quality | 15/15 | 1.00 | 0.80 | 0 |
| unit_mismatch | 15/15 | 1.00 | 0.80 | 0 |
| alias_mismatch | 15/15 | 1.00 | 0.80 | 0 |
| missing_well_images | 15/15 | 1.00 | 0.80 | 0 |
| id_near_miss | 15/15 | 1.00 | 0.80 | 0 |
| lookalike_id | 14/15 | 0.93 | 0.70 | 0 |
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

Missed in lookalike_id: seed 104 (clinical:fullwidth). By variant: {'cyrillic_O': [4, 4], 'letter_O': [1, 1], 'cyrillic_s': [6, 6], 'letter_l': [3, 3], 'fullwidth': [0, 1]}.

## What this does not measure

- Time saved against a person doing the same work (nobody was timed).
- Real portals, notebooks, scanners or patients: all inputs are generated, so the checks are shown to work on the kinds of problems we thought to plant.
- Identity: the benchmark runs with sign-in off, so who is asking comes from the request, not from a login.
- Price: tokens and cost per answer.
