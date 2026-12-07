# Fit to the Rainwater Charitable Foundation's tauopathy research

This page answers the challenge's five questions for the kind of research the Rainwater Charitable Foundation
(RCF) and its Tau Consortium support, and says plainly which parts are built, which are partly built and which
are not. Everything demonstrated uses **generated data**: no real donor, patient, compound or result.

Evidence is tagged **direct** (we ran it and saw the output) or **indirect** (read, not run). The test that
backs each claim is in [VETTING.md](VETTING.md) (P14 to P17).

## What we know about RCF, and how we know it

| Fact | Source | Status |
| --- | --- | --- |
| The Learning Research Network (LRN) is a new Tau Consortium initiative for AI-driven primary tauopathy research. Its three focus areas: FAIR, well-curated datasets; AI-enabled shared research environments (knowledge graphs, foundation models, data-sharing frameworks); reusable infrastructure, tools and standards. | A university listing of the call, and the foundation's site, seen through search results | Indirect (page text not opened in full); the listed deadline (30 Oct 2026) has passed |
| T-PEP (Tau Pipeline Enabling Program) is a joint Alzheimer's Association and RCF programme; the Tau Consortium runs under the foundation and has a bioinformatics hub with curated multi-omics datasets | Alzheimer's Association RFP pages and the foundation's site, via search | Indirect |
| Tools, file formats, imaging scales and specific bottlenecks in the briefing material we were given | AI-written summaries with no sources | Indirect. Used only to choose scenarios. Plausible domain knowledge, not verified. |

The LRN's three areas map onto what this project is: provenance and an editable rulebook are the FAIR-data
layer, the knowledge graph and review queue are the shared environment, and the OpenClaw skills, ontology
files and approval flow are reusable pieces that can be contributed back.

## The five questions

### 1. Where do researchers spend time retrieving or understanding data?

We have **not measured** this: no interviews, no time study. The briefing material names four places, and the
platform addresses each one in a way we can show:

| Where time goes (assumed) | What Lab Linker does | Evidence |
| --- | --- | --- |
| Reconciling subject IDs across portals, and checking whether a diagnosis was clinical or confirmed at autopsy | Reads three sources with different ID styles, reduces them to one subject number, states the diagnosis basis, and leaves out and names anyone it cannot place | Direct (P15): matches the generated ground truth exactly, before and after a person decides |
| Protocol details buried in free-text notebooks (heparin, shaking, differentiation day) | Reads them from notes, keeps the line each came from, and answers "what did Site B use?" with that line | Direct (P14), and through the real OpenClaw agent: 10 of 10 protocol answers used the tool and cited the notes |
| Finding out late that a plate's controls were bad | Computes Z-prime from the control wells on upload and raises it for a person | Direct (P14): the planted failure (Z-prime -0.17) is flagged; the clean site is not |
| Cross-referencing a hit list against public databases | Ranks hits with UniProt, Open Targets and PubMed annotations, each with its URL | Direct (P17), live and from a dated saved copy |

What we can say about speed: through the real agent a protocol or cohort answer took about 8 to 12 seconds (median 9 to 10) and a
20-gene hit triage about 17 to 22 seconds (live databases). We did **not** time a person doing the same work, so
no "time saved" is claimed.

### 2. Where do differing formats create friction?

| Format situation | Handled? |
| --- | --- |
| Cell images, typed notes, plots and the tables behind them (the challenge's three formats) | Built and tested. Counts match generated truth for every image. |
| A messy Excel plate map next to images and a counts table | Built (P14). Wells are read, roles resolved against the rulebook, mapped wells with no picture are flagged. |
| Different names and units for the same thing (a line alias, nM vs µM, "unseeded control" vs "negative control") | Built. Proposed as corrections, original kept beside the corrected value. |
| IDs in different styles across systems (`ALLFTD-0412`, `0412`, `sub-0412`) | Built for the three generated sources (P15). A near-miss ID is proposed, never guessed. |
| DICOM, NIfTI, BIDS sidecars, MRC, STAR, OME-TIFF, ND2, CZI, AnnData, Parquet, FASTQ, BAM, VCF | **Recognised, stored read-only and labelled "recognised, not analysed"** (P16). Two real checks: a DICOM header with identifying fields locks the file; a BIDS sidecar missing scan settings is flagged. |
| Scan geometry and naming (NIfTI voxel size and orientation, BIDS file names, DICOM slices that disagree on pixel spacing within one series) | **Built on generated fixtures** (P27): each planted problem flagged once, clean set raises none. Header-only; real scanner series not tested. |
| Converting formats (DICOM to NIfTI/BIDS, vendor microscopy to OME-Zarr), reading cryo-EM maps, spatial-to-single-cell alignment | **Not built.** |

A real finding along the way: the table reader turned the ID `0412` into the number 412, the classic
spreadsheet leading-zero loss. It is fixed, and the cohort test would catch it again.

### 3. Which workflows suit an agent that reasons, acts and works with existing data?

The briefing material proposes five. Honest status of each:

| Workflow | Status | What exists | What does not |
| --- | --- | --- | --- |
| A. Cohort and multimodal data assembler | **Partial** | Three generated sources, ID reconciliation, diagnosis-basis harmonisation, a manifest (CSV and Parquet) with the file and row behind every field, who was left out and why, a script that rebuilds it, a data-use-agreement check, second-person approval | Connections to real portals; BIDS validation of whole datasets; a notebook (we give a script and the manifest) |
| B. Format ingestion and metadata repair | **Partial** | Plate map, notes, images and tables read together; alias and unit repairs proposed; control-well quality alert; sensitive data locked | `.nd2` reading, OME-Zarr conversion, a containerised CellProfiler job, compound standardisation against ChEMBL/PubChem (names come from the lab's own YAML) |
| C. Hit triage and hypothesis grounding | **Partial, stronger** | Live UniProt, Open Targets and PubMed with a dated saved copy; ranking and tractability evidence with sources; the lab's own watch list; brain cell-type enrichment from the Human Protein Atlas with a URL per value (P26) | Allen Brain Atlas (its public API gives gene metadata only); filtering false positives beyond the watch list; a dossier export; links to Tau Consortium iPSC lines |
| D. Neuroimaging and biomarker QC orchestrator | **Minimal, wider** | DICOM header privacy lock; BIDS sidecar completeness and file names; NIfTI header sanity; DICOM series consistency (P27) | `dcm2niix`, a full BIDS validator, motion or coverage checks, FreeSurfer and TAME-Q pipelines |
| E. Living literature-to-knowledge-graph extractor | **Minimal** | PubMed papers that name a gene with tauopathy become `paper` nodes with `mentions` edges, each with PMID, link and the sentence behind it; live or dated saved copy; ambiguous symbols handled (P25) | These are co-mentions, not extracted relations; no weekly refresh of the graph; no full-text reading; no claims about what a paper shows |

"Acts" here means: proposes a fix, builds a cohort, re-runs a calculation in an isolated workspace, drafts a
report. Every one waits for a person before anything is shared or changed.

### 4. How would OpenClaw be deployed?

What runs today (direct, locally and on the hosted copy since 2026-12-07, P28): six agents in OpenClaw, each with its own skill, tools, limits and approval rules;
four run the upload pipeline stage by stage with a one-stage token, two answer questions. The gateway token
stays server-side. People approve in the web app or by pasting a one-time code into chat; the agent relays it and
the server records the person. If an agent fails, the checked code finishes the step and the log says so.

Deployment pattern for a consortium lab: one Lab Linker API next to the lab's data, one OpenClaw gateway, skills
read only through the API (one door, one audit log), and approval by named people. A weekly update runs from OpenClaw's own scheduler (`make weekly-on`, Mondays 08:00): the research agent drafts it and it waits in the review queue; it is never shared automatically, and it skips if a draft is already waiting (P19). Not built: OpenClaw
**channels** (the lab's chat tool), routing restricted data to local models only, and single sign-on.

Identity and the data-use check (P21, P22), as built now: an unlisted name gets **no** agreements (fail closed). The
server, not the model, decides who a cohort is built for: a signed-in person is recorded under their login name, and
the shared agent can read a source behind an agreement only when a person who holds it hands over a one-time code
(single use, 10 minutes, spent by the server, and the person who gave it cannot approve the cohort). Through the real
agent: no code means a refusal that says how to get one; a code from Dr. Rama builds the cohort. Behind Cloudflare
Access the verified identity can come from the Access token (signature, audience, expiry checked; the bare email
header is never trusted), but that is **tested only with a locally signed key**, and the hosted copy still uses typed
names until its team domain and audience are set. Still true: sign-in is one shared password with a typed name, and
a code is a bearer secret for ten minutes, so this is a real check at query time, not single sign-on.

### 5. What would a useful solution look like for the people using it?

| Person | What they get here | Gap |
| --- | --- | --- |
| Wet-lab biologist | Drag in files; fixes proposed with the original kept; control quality checked on upload; protocol answers with the note line | No instrument-file reading; no hit-triage workspace beyond a ranked answer |
| Computational scientist | A cohort manifest (CSV, Parquet), a script that rebuilds it, an API | No CLI or Jupyter integration, no pipeline orchestration |
| Consortium lead | A map linking sources, experiments and results; a review queue; every number traceable to a file and row | No cross-cohort replication checks; the map is small |

Four principles scientists look for, and where we stand: **show the receipts** (every answer lists its files
and rows: built), **human in the loop** (everything shared or changed waits for a person, and the requester
cannot approve their own dataset: built), **zero-friction interfaces** (drag and drop and plain-language pages:
built; CLI and Jupyter: not), **governance and privacy** (sensitive data locked, locked files never served,
agreement check enforced by the server, identity not verified without Access: partly, see above).

## Limits and what we did not test

- Everything is generated and small. The ID patterns, diagnosis wording and plate-map styles are ours, so the
  tests prove the mechanisms, not coverage of real portals or notebooks.
- The note reader is rule-based; its dose and incubation fallbacks take the first match in free text.
- Open Targets lists weak signals for almost every gene; the dossier shows only the best label per modality, and
  no gene is called a target. Gene symbols and a disease ID are the only things sent out.
- The built-in helper and the real agent share the tools, but only the real agent was exercised live (5 runs per
  question, 25 in all, one model setting: Sonnet 5.5, low effort). 23 of 25 passed our automatic checks (right tool,
  answer matches the tool, source cited, no invented number, refusal held). Of the two misses, one was our number
  grader not seeing a row citation (`file#row20`) and one was the agent rounding two tool values into a range. The
  agent's skills were trimmed from four to two partway through; all 10 runs after the trim passed. After round 2 (sign-in
  on, eight questions incl. literature, cell types, a cohort with and without a person's code, 2 runs each): 15 of 16
  passed; the miss was one answer that opened with "Let me read the skill first", not a wrong number.
- Extraction runs in the API process, not inside an OpenClaw worker; the sandbox for re-runs is not a security
  boundary; the audit log now redacts free text and codes but still names who asked and is readable by any signed-in
  caller; the hosted copy runs the real agents on a native x86 host (P28), signed in with the Claude CLI login of one person's account.
- Not yet done: the weekly job has run only by hand on the scratch gateway (its first scheduled firing is Monday
  2026-12-07 08:00 local), two browsers sharing one session, a cold-cache timing, and a human-timed comparison.
- Co-mention links in the literature graph are not findings; the expression values say where a gene is enriched,
  not where it is absent.
