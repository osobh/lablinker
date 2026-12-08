# Agent Requirement Document: Lab Linker for tauopathy research

Version 1, 2026-12-07. Written by us from [FIT.md](FIT.md) and the code, **not** from sessions with the people who do
this work. Where a fact would have to come from them it says *not measured* or *OPEN*. Evidence tags: direct (we ran
it and saw the output) or indirect (read, or a summary written by someone else).

## 1. Business problem and impact

**Problem (indirect).** Research on primary tauopathies (the Rainwater Charitable Foundation's Tau Consortium and its
Learning Research Network are the setting we aimed at) depends on data that sits in different systems, formats and
naming styles: instrument files, free-text notebooks, plate maps, portal exports with different subject-ID styles,
and public databases. Our source for this is a university listing of the call and AI-written briefing summaries with
no sources, so the problem statement is plausible domain knowledge, not verified (FIT.md, "What we know about RCF").

**What we assumed costs time (FIT.md, question 1).**
- Reconciling subject IDs across portals and checking whether a diagnosis was clinical or confirmed at autopsy.
- Protocol details buried in free-text notes.
- Finding out late that a plate's controls were bad.
- Cross-referencing a hit list against public databases.

**Impact.** *Not measured.* No interviews, no time study, no baseline of cycle time or error rate. We claim no time
saved. What we can show is that each of the four tasks above runs on generated data with a cited source for every
value (SCORECARD.md, VETTING P14 to P17, P28, P32).

## 2. Current-state workflow (assumed, indirect)

A scientist collects files from an instrument, a plate map in a spreadsheet and typed notes; exports clinical,
imaging and biospecimen tables from separate portals; reconciles IDs by hand; reads protocol details out of notes;
checks control wells by eye or in a separate tool; looks up hit genes in public databases one by one; and writes the
weekly update. **No expert described this to us.** To do before any real build: observe it end to end with at least
one wet-lab scientist and one computational scientist and replace this section (the article's discovery step).

## 3. Proposed agent scope

Target-state workflow (built, on generated data): drag in files; four stage agents (intake, extraction, linking,
quality) process them with checked code as fallback; a person reviews proposed fixes and flags; answering agents
(research and analysis; the gateway config `openclaw/openclaw.lablinker.json5` also defines `lab-steward`, which FIT.md does not count) answer questions through tools that read the API; a weekly update is drafted and waits for
approval. What the agent takes, what stays with people, and where people review: see sections 4 and the table in
[ACCEPTANCE.md](ACCEPTANCE.md).

| Workflow (from FIT.md) | In scope? | Status |
| --- | --- | --- |
| A. Cohort and multimodal data assembler | yes | partial: three generated sources, ID reconciliation, manifest, rebuild script, data-use check, second-person approval |
| B. Format ingestion and metadata repair | yes | partial: plate map, notes, images, tables; recognised-not-analysed formats |
| C. Hit triage and hypothesis grounding | yes | partial, stronger: UniProt, Open Targets, PubMed, Human Protein Atlas, with sources |
| D. Neuroimaging and biomarker QC | narrowly | minimal: header checks only (DICOM privacy, BIDS sidecars and names, NIfTI header, DICOM series) |
| E. Literature to knowledge graph | narrowly | minimal: PubMed co-mentions with PMID and sentence |

**Too narrow.** If we only count cells in Site A and Site B pictures (the original baseline), the work does not speak
to tauopathy research at all. Dropping the cohort, hit triage or the data-use check would remove the parts that
matter to the setting we chose.

**Too wide.** Claiming workflows D and E as built, real portal connectors, DICOM-to-NIfTI/BIDS or microscopy
conversion, single sign-on, chat channels, or running extraction inside an OpenClaw worker. None of these exist; they
stay out of scope (FIT.md and README list them).

## 4. Guardrails and human review

- Every change to shared state waits for a person (list in ACCEPTANCE.md, "Human-in-the-loop checkpoints").
- A cohort is built only for someone who holds the data-use agreement; the shared agent needs that person's
  one-time code; the requester of a cohort cannot approve its publication.
- Locked files (restricted or quarantined) are never served.
- Only gene symbols and a disease ID leave the server (public-database lookups).
- Anything the checks cannot resolve is shown to a person, not guessed (near-miss IDs, unknown formats).
- Every answer lists its files and rows; the audit log redacts free text and codes.

## 5. Evaluation and success criteria

Locked bar and thresholds: [ACCEPTANCE.md](ACCEPTANCE.md) and `eval/acceptance.json` (version 1). Measurements:
[SCORECARD.md](SCORECARD.md), plant-and-catch benchmark (`eval/plantcatch.py`), real-agent question sets
(`eval/questions.json`: 30 questions, 8 of them held out; `eval/tau_live.py`: 8 tau questions, no held-out part yet),
and the hypothesis register [VETTING.md](VETTING.md). All inputs are generated; no production snapshot exists.

## 6. Security and governance

- Sign-in is one shared password with a typed name; a name can be verified through Cloudflare Access (JWT checked for
  signature, audience and expiry) but that path is tested with a locally signed key only.
- Fail-closed data-use check, server-bound requester, reserved names, one-time codes (single use, 10 minutes),
  audit redaction (VETTING P21, P22, P24).
- The shared agent key and the Claude CLI login on the host belong to one account; anyone with shell access as that
  host user can use them (VETTING P28 limits).
- No security or compliance review has happened. OPEN: the review path, who owns it, and when it starts.

## 7. Roles, risks and timeline

| Role | Holder |
| --- | --- |
| Business owner (decides disputed cases, signs go/no-go) | **OPEN** |
| Domain experts (review outputs, a few hours a week) | **OPEN** |
| Engineer who builds and runs connectors | us (this project) |
| Executive sponsor | **OPEN** |
| Security and compliance reviewer | **OPEN** |
| Agent owner after launch (tech lead and expert lead) | **OPEN** (see [RUNBOOK.md](RUNBOOK.md)) |

| Risk | Where it stands |
| --- | --- |
| Our data is generated, so tests prove mechanisms, not coverage of real portals or notebooks | open, stated in FIT.md |
| Eval set is small and ours; several bar lines currently miss (baseline panelist group 28 of 36 and refusals 17 of 18, fabricated numbers, hosted median 12.4 s) | open, SCORECARD.md and VETTING P31, P32 |
| One account's login and one shared key on one host | open, VETTING P28 |
| No expert review, so correctness of domain wording (for example diagnosis categories) is unchecked | open |
| Co-mentions in the literature graph could be read as findings | mitigated by wording in answers; not removable |

**Timeline.** No schedule exists; none was agreed. The facts that drive any real one (from the article, indirect): system access, expert
time, scope definition and sign-off take longer than the build.
