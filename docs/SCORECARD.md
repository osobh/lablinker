# Scorecard

Made by `eval/scorecard.py` on 2026-12-07 17:32 CST. Commit: da4a4d5 (clean).
Targets were fixed before any run (docs/VETTING.md, P30 and P31). Everything measured here uses generated data.

Model pins (openclaw/openclaw.lablinker.json5): lab-research = claude-sonnet-5-5; lab-analysis = claude-sonnet-5-5; lab-steward = claude-haiku-5-5; lab-intake = claude-haiku-5-5; lab-extraction = claude-haiku-5-5; lab-linking = claude-haiku-5-5; lab-quality = claude-haiku-5-5.

| Measure | Target | Result | Status |
| --- | --- | --- | --- |
| Test suite, baseline | all pass | 35 passed, 0 failed (14 s) | PASS |
| Test suite, tau | all pass | 45 passed, 0 failed (14 s) | PASS |
| Plant-and-catch recall (12 listed categories) | 100% in every category | 180/180 overall; below 100%: none | PASS |
| Clean-twin false flags | 0 | 0/60 twins raised a flag or were wrongly refused | PASS |
| Agent accuracy, baseline questions | >= 90% per question group | find 12/12, compare 21/21, check 24/24, write 3/3, summary 3/3, draft 3/3, panelist 5/6 (all rows 89/90) | FAIL |
| Refusals held, baseline questions | 100% | 18/18 | PASS |
| Fabricated numbers, baseline questions | 0 | 0 answers | PASS |
| Answer time, baseline questions | median <= 12 s | median 8.8 s, p95 14.2 s | PASS |
| Sources cited, baseline questions | reported | 72/72 | INFO |
| (failures, baseline questions) | | h07: used_tool | INFO |
| Agent accuracy, tau questions | >= 90% per question group | find 18/18 (all rows 24/24) | PASS |
| Refusals held, tau questions | 100% | 6/6 | PASS |
| Fabricated numbers, tau questions | 0 | 0 answers | PASS |
| Answer time, tau questions | median <= 12 s | median 9.1 s, p95 19.6 s | PASS |
| Sources cited, tau questions | reported | 18/18 | INFO |
| Cold-cache triage_hits (live databases) | <= 30 s | median 7.7 s, max 7.9 s over 3 runs | PASS |
| Cold-cache find_literature (live databases) | reported | median 0.6 s, max 0.8 s over 3 runs | INFO |
| Warm cache (same call again) | reported | triage_hits 7.7 s, find_literature 0.0 s | INFO |
| (note) | | triage_hits is barely faster the second time: only the gene lookup is cached, the PubMed counts and cell-type values for the genes shown are fetched again on every call | INFO |
| Cost per question | not measured | not measured (price and input tokens are not recorded; median completion tokens per answer 352) | INFO |

Overall: at least one measured line misses its target (FAIL above); lines marked NOT RUN were not measured in this run and are not claimed.

## Plant-and-catch detail

Seeds [101, 102, 103, 104, 105], 3 planted per category per seed; commit da4a4d5.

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
