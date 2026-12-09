# Lab Linker

Agents that make sense of every research file a multi-site lab produces, link it into one
knowledge graph, catch what doesn't add up, and let scientists ask questions and run new
analyses through OpenClaw, with a person approving every change.

Built for the OpenClaw Foundation's Forward Deployed Engineer challenge. Everything here
uses generated data. There is no real patient, donor or lab information anywhere.

## The problem

A research lab with several sites stores one experiment's evidence across three formats:
cell images, notes and plots. Nothing ties them together, and each site records the same
thing differently (cell line names, units, condition labels). Comparing sites, catching
mistakes and preparing lab meetings is manual work that repeats every week.

## Who it's for

| User | What Lab Linker gives them |
| --- | --- |
| Postdoc at a site | Upload once; get a linked record and a cross-site comparison with sources |
| Lab head | A drafted weekly update to approve, with every figure traceable |
| Data steward | One review queue of proposed fixes, each explained |
| Lab IT and security | Originals untouched, sensitive data locked, every change, decision and answer logged (reads are not) |

## What it does (the five-step demo)

1. **Upload.** Mixed files from Site B go in by drag and drop.
2. **Process, link, check.** Four pipeline agents store each original read-only, extract
   facts with the right tool per format, link them into the knowledge graph, and check
   everything against the lab's ontology. Problems become proposals in a review queue.
3. **Meet the agents.** Six agents, each with a skill, tools, hard limits and approval rules (a seventh, the steward, runs the weekly checks). All six run in OpenClaw when `LAB_PIPELINE_MODE=openclaw` and a gateway is configured: each pipeline agent runs its one stage through its own skill with a one-stage token, and the checked code does the work. If an agent fails or skips its stage, the local code finishes it and the audit log says so. With no gateway the same code runs locally; the two modes produce identical results (tested).
4. **Talk to the data.** A research assistant in OpenClaw answers questions, compares sites,
   explains problems and drafts the weekly update, citing the records behind every number.
5. **Work on it together.** An analysis agent reruns the cell count with a stricter
   threshold in an isolated sandbox and returns a new dataset linked to its sources, which
   a second person reviews before it is published.

The generated Site B upload contains five problems for the agents to find: a cell-line
alias (`HEK-293`), a dose in nM instead of µM, a control condition with no images, a table
count that disagrees with its image (96 vs 63), and a fake donor ID in the notes. They also
propose one cross-site link (same protocol as Site A).

## Two scenarios, one codebase

`LAB_PROFILE` picks the ontology and the demo data together (same code, different YAML and generated files):

| Profile | Scenario | What it adds |
| --- | --- | --- |
| `baseline` (default) | The five-step demo above: two sites, one cell experiment | The original tests (`make test`, first part) |
| `tau` | A tau seeding assay in iPSC-derived neurons across two labs, plus a consortium cohort scene, an imaging export and a screen hit list | A plate-map reader, control-well quality check (Z-prime), protocol memory (`find_protocol`), a format registry with a DICOM privacy lock and a BIDS sidecar check, a cohort builder across sources with different ID styles (`build_cohort`), and hit triage with public databases (`triage_hits`, now with brain cell-type RNA from the Human Protein Atlas), plus literature links (`find_literature`: PubMed papers that name a gene, each with PMID and sentence, kept in the knowledge graph as co-mentions, not findings) |

[docs/FIT.md](docs/FIT.md) answers the challenge's five questions for the Rainwater Charitable Foundation's
tauopathy research and lists, workflow by workflow, what is built, partly built and not built.

Hit triage asks UniProt, Open Targets and PubMed about gene symbols. **Only a gene symbol and a disease
identifier leave the server.** `LAB_REFDATA=auto` (default) tries the live databases and falls back to the dated
copy in `data/refdata_snapshot.json`, and every answer says which one it used. `scripts/refresh_refdata.py` remakes
the copy. Tests and CI never use the network.

**Refreshing the saved copies (`data/refdata_snapshot.json`, `data/literature_snapshot.json`).** `scripts/refresh_snapshots.sh`
fetches both live into a scratch folder, checks them against the committed copies (no gene lost, at least 80% of the
papers, every paper has its PubMed ID and every gene link its sentence) and prints what changed. It replaces the committed
files only with `--apply`, and a person then reviews `git diff` and commits. It is safe to run weekly without `--apply`
(for example from cron next to the weekly update); the API and the agents never write these files.

## Run it

Requirements: Python 3.11+, Node 20+.

```bash
make setup          # Python and Node dependencies
make data           # generate the demo data for both profiles (fixed seed, reproducible)
make build          # build the web app
make api            # http://localhost:8000 serves the app and the API
```

For development, run `make api` and `make web` in two terminals and open
http://localhost:5173. API docs are at http://localhost:8000/docs.

With Docker: `cp .env.example .env && docker compose up --build`.

`make test` runs the end-to-end tests in two processes (the ontology is chosen at start-up): the baseline
profile (cell counts against the generated truth, the full upload-to-review flow, redaction, the sandboxed job
and the chat) and the tau profile (the same bar on a second domain, plus plate maps, formats, the cohort builder
against its ground truth, hit triage from the saved copy, and the built-in helper's routing). To run the tau
scenario: `LAB_PROFILE=tau make api`.

To run everything locally with a real OpenClaw gateway (a separate profile, never your normal one), API and web app: `scripts/live.sh start` (stop with `scripts/live.sh stop`, check with `scripts/live.sh status`); sign in with any name and the password in the script output. For a different gateway, see [openclaw/README.md](openclaw/README.md). Without
one, a small local agent answers using the same tools, and every reply says which mode
produced it.

## How answers are checked and how we measure

- **Every agent answer is checked by the running app** (`api/app/verify.py`). A figure, experiment code, PubMed ID, file
  name, link or table row must appear in what the agents read in that conversation, or in what the person typed. If not,
  the app asks once more, and then the screen says **Not verified**. It does not catch whole numbers 0 to 12 and years,
  rounding matches, a real number attached to the wrong thing, or claims made in words ([docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)).
- **The answering agent is locked down.** It may run exactly one program (the lab's own data client) from an allowlist: no web,
  no file writing, no other commands. The browser cannot choose which agent answers (`docs/VETTING.md` P49, P50).
- **Measured, not claimed.** `python3 eval/scorecard.py` writes [docs/SCORECARD.md](docs/SCORECARD.md): tests, planted mistakes
  and whether each is caught, questions through the real agents with held-out cases, invented numbers, answer time. Targets were
  fixed before any run ([docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)) and misses are printed, not removed.

## Documentation map

| Read | For |
| --- | --- |
| [docs/FIT.md](docs/FIT.md) | The challenge's five questions applied to tau research; what is built, partly built, not built |
| [docs/ARD.md](docs/ARD.md), [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | Requirements, guardrails and the acceptance bar |
| [docs/SCORECARD.md](docs/SCORECARD.md), [docs/VETTING.md](docs/VETTING.md) | Measured results; every plan step as a written claim with its test and outcome |
| [docs/PLAYBOOK.md](docs/PLAYBOOK.md) | The 13-step agent build process against our evidence, and what a real deployment must supply |
| [docs/RUNBOOK.md](docs/RUNBOOK.md), [deploy/OPENCLAW_HOST.md](deploy/OPENCLAW_HOST.md), [openclaw/README.md](openclaw/README.md) | Running, checking and rolling back the hosted copy and the agents |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/DEMO_SCRIPT_SIMPLE.md](docs/DEMO_SCRIPT_SIMPLE.md) | The 25-minute demo, in full and in plain words |
| [docs/HANDOFF.md](docs/HANDOFF.md) | Where the work stands and what is next |

The slides for the demo are served by the app itself at `/slides` (source: `web/public/slides/index.html`).

## Hosted copy and deployment

A copy runs at https://lablinker.redclaw.dev, behind Cloudflare Access (one-time PIN to an allowed email address), on one Docker host.

- **Path in:** Cloudflare (Access login, then proxy) to an HTTPS front on port 8443, which only accepts Cloudflare's published address ranges, then the app. The app has its own sign-in as well, so there are two locks.
- **CI/CD:** `.gitea/workflows/ci.yml` runs the tests and the web build on every push. On `main` it then deploys over SSH with a key that can only run one script on the host (`deploy/deploy.sh`), which checks out that commit and restarts the stack. Secrets live in the repository settings and on the host, never in the repository.
- **Dependencies are pinned** (`api/requirements.txt`). A clean install picked up a newer `opentelemetry-api` that broke the app; CI caught it.

## Architecture

```
            Scientists, lab head, data steward, the panel
               |                                   |
        Lab Linker web app                     OpenClaw
     (React, Vite, Tailwind)        (browser app, shared session,
               |                     lab-research / lab-analysis agents)
   REST + live events                      skills call API tools
               |                                   |
               +--------- Lab Linker API (FastAPI) +
                 uploads, agent pipeline, ontology checks, knowledge graph,
                 query tools, sandboxed jobs, live events, OpenClaw bridge
                                   |
       raw file store | graph catalog (DuckDB) | derived data | audit log | job sandboxes
```

| Folder | What's in it |
| --- | --- |
| `api/app/pipeline.py` | The four pipeline agents: intake, extraction, linking, quality |
| `api/app/extract.py` | One deterministic tool per format: cell counter, note reader, table reader, plot matcher |
| `api/app/ontology.py` | Vocabulary, unit, relationship and sensitivity rules, enforced in code |
| `api/app/review.py` | The review queue: proposals, decisions, and what each approval changes |
| `api/app/tools.py` | The only way agents read data; every answer returns its sources |
| `api/app/jobs.py`, `sandbox_worker.py` | Sandboxed analysis jobs that create derived datasets |
| `api/app/openclaw.py` | Bridge to the gateway's chat endpoint, plus the local fallback agent |
| `ontology/lab_ontology.yaml` | The ontology, readable and editable by the lab |
| `openclaw/` | Seven skills, gateway config, setup guide |
| `web/` | The guided demo app |
| `data/generate.py` | Generated images with known cell counts, notes, plots and tables for two sites |

## Technical decisions

- **Deterministic tools, agentic orchestration.** Cell counting, parsing and validation are
  plain code that gives the same answer every time. Agents decide which tool to use, link,
  flag and explain. An agent can't talk its way past a validator.
- **Agents propose, people decide.** Corrections, cross-site links, redaction decisions,
  shared reports and new datasets are proposals until someone approves them. Data is never
  silently "smoothed": the original value is kept next to any correction.
- **One door to the data.** Pipeline agents, OpenClaw agents and the web app all go through
  the API, so the same checks and the same audit log apply everywhere.
- **A graph on ordinary tables.** Nodes and edges live in DuckDB next to the catalog. It's
  one file, easy to ship and query, and the graph view is built from it. A dedicated graph
  database is a later option if the graph grows large.
- **A readable ontology.** A YAML file scientists can edit, instead of a formal ontology
  language. It maps cleanly to standards such as LOINC, UCUM or MIABIS later.
- **Processing doesn't need a live model.** The pipeline runs without one, so the core works
  offline and during outages. Models are used where judgement helps: in OpenClaw's agents.
- **The gateway token stays server-side.** The chat endpoint's token acts as an operator
  credential, so the browser talks to the API, never to the gateway directly.
- **Retrieval, not fine-tuning.** Agents look facts up through tools. Nothing is trained on
  research data, so nothing can be memorized or go stale in model weights.

## Assumptions

- Each site can export files, or be connected through its systems' APIs later.
- Experiments carry identifiers (date, cell line, treatment) that can be matched even when
  spelled differently.
- Scientists already use a chat tool, so approvals and questions happen where they work.
- Hosted models are acceptable on generated data; a real deployment routes by data
  sensitivity, with restricted data on local models only.

## Tradeoffs and known limitations

- **Sandbox.** Jobs run in a separate process with an empty environment, their own folder, CPU
  and file limits (memory limit on Linux only; macOS refuses it), and copies of only approved
  images. It has no database connection, but it is **not** blocked from the network and is not a
  security boundary against hostile code. Production would use microVMs (for example Firecracker)
  or OpenClaw's own sandboxed workers, with the network off.
- **Who approves.** People sign in with the lab password and the server records their name
  from the signed session. The agent key can read and propose, never decide. To approve in chat, a
  person copies a one-time code (one item, one decision, 10 minutes) from the review queue; the
  agent relays it and the server records that person. The requester of a dataset cannot approve
  it, including lookalike names. This is a shared lab password, not single sign-on; production would
  use the lab's identity provider. `LAB_AUTH=off` disables login for tests only.
- **Sensitive data.** Every upload and filename is scanned (text, csv, UTF-16; unreadable binary
  files are locked), after Unicode clean-up. A labelled identifier is redacted everywhere it
  appears. Pattern-based: an identifier with no recognisable label or shape can still pass.
- **Notes extraction is rule-based.** It handles both labelled and free-text notes in the
  demo set, and the ontology validates every field. Messier notebooks would add a model
  step, with the same validation after it.
- **One experiment type, two sites, three formats.** The schema and checks are written to
  grow, but only this slice is exercised.
- **Connectors are stand-ins.** Uploads and folders stand in for an electronic lab
  notebook, an image server such as OMERO, and a lab information system.
- **Outside knowledge.** Public-database annotations are facts with a source URL each, not verdicts. Open Targets
  lists weak signals for almost every gene, so triage shows only the best label per modality. No claim is made
  about cell-type expression (not built). The saved copy ages; its date is shown with every answer.
- **Recognised formats are not analysed.** DICOM, NIfTI, MRC, OME-TIFF, ND2, CZI, AnnData, Parquet, FASTQ, BAM and
  VCF are stored read-only and labelled as such. Only a DICOM header privacy lock and a BIDS sidecar completeness
  check are real. Real scanner files carry vendor tags the DICOM check does not read.
- **Data-use agreements are enforced by the server, identity is not single sign-on.** An unlisted name gets no
  agreement. The shared agent reads a restricted source only with a person's one-time code (single use, ten
  minutes). Behind Cloudflare Access the person can come from the verified Access token
  (`LAB_ACCESS_TEAM_DOMAIN`, `LAB_ACCESS_AUD`, `LAB_ACCESS_NAMES`); that path is tested with a locally signed key
  only. Locally, and in the shared window without a code, a name is whatever was typed.
- **Docker.** The image builds and passes a smoke run (login, upload, six flags, redaction, approval,
  recount), tested on an Apple Silicon host (arm64). An amd64 image also builds and runs under emulation (not a
  native x86 run). Plain `docker compose up` on a laptop is untested. The production compose has run on the gw-05 host since
  2026-12-07 (every push to `main` redeploys it after the tests pass, and it publishes the API on `127.0.0.1:8000`
  only, for the host gateway: see `deploy/OPENCLAW_HOST.md`).

## What I'd do next

1. Real connectors to the lab's notebook, image server and information system.
2. Identity from single sign-on, and per-user data access enforced at query time.
3. MicroVM sandboxes for analysis jobs.
4. A semantic layer over the catalog (for example NVIDIA's Auto Ontology over MCP), so
   agents can answer questions the prepared tools don't cover.
5. Contribute the reusable parts back to OpenClaw: the schema-mapping and validation skills,
   the provenance logging, and the approval workflow.

## License

MIT, see [LICENSE](LICENSE). All data in this repository is generated; there is no real patient, donor or lab information.
