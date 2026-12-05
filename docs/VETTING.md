# Lab Linker hypothesis register

Format: see the hypothesis-vetting skill. "Direct" = run by us with output seen, or read from source.

### P1 — Baseline delivers all five demo steps and the success metrics
- Date / status: 2026-12-03 / open (partially tested)
- Evidence:
  | Entity | Evidence | Direct/Indirect | Source |
  |---|---|---|---|
  | Cell counts == truth (7 images, base + x2.5) | `test_cell_counts_match_truth` passed | Direct | pytest, Dec 3 |
  | Upload -> 6 flags -> approvals -> recount -> dataset `pending_review` -> local chat | `test_full_flow` **failed first run**, passes after fix | Direct | pytest, Dec 3 |
  | Web build | `vite build` succeeded (956 kB JS chunk, warning only) | Direct | npm run build |
  | UI behaviour in a browser, <2 s updates, 5 steps by hand | not run | Gap | - |
  | Docker build | not run (README admits never built) | Gap | - |
  | Real OpenClaw gateway chat | not run | Gap | see P3 |
- Update 2026-12-03 (direct, local mode, macOS): steps 1-5 walked via API and headless Chromium. Upload 3.3 s, first live event 0.25 s, pipeline 3.5 s; 6 flags exactly as seeded; donor ID absent from content endpoint; 6 raw files read-only, hashes unchanged after recount; cross-site link `proposed` -> `approved` only after decision; recount 0.9 s, -8.1% gap (matches DEMO_SCRIPT ~8%); graph shows 7 `derived_from` edges; 0 console/page/HTTP errors across all pages; 4 prepared chat answers cite sources.
- New defects found: (a) requester could approve own dataset (PRD says second person) -> fixed in `review.decide`, test added (3/3 pass); (b) an out-of-scope question ("passage number of the HEK cells?") returns the generic experiment summary instead of "no data" (local agent; to fix with P6 output checks); (c) approving the missing-control flag just marks images "pending", the control is still uncomparable (fine, but say so in the demo).
- Still not tested: real OpenClaw gateway (P3), Docker build, Linux sandbox limits, `make test` on a clean checkout, shared-session roles.
- Overlap: mostly complete for local mode; gaps above. Verdict: proceed to P3/P6/P7.
- Result so far: **failure found and fixed.** `jobs._limits()` called `setrlimit(RLIMIT_AS)` which raises `ValueError` on macOS, so every sandbox job failed on the dev machine (step 5 broken here). Fix: apply each limit independently, skip on error. Consequence: on macOS the 3 GB memory cap is not applied; Linux/Docker applies all three. Sandbox was never a security boundary (README).

### P2 — "Six agents run in OpenClaw"
- Status: decided 2026-12-03. Code has 4 deterministic pipeline agents + 2 OpenClaw agents (+ `lab-steward` in config only). Decision: make all six OpenClaw agents, keep the deterministic in-API pipeline as automatic fallback (`LAB_PIPELINE_MODE`). Equivalence between modes is P5.

### P3 — Live OpenClaw 2.0 shared session works for the panel
- Evidence:
  | Entity | Evidence | Direct/Indirect | Source |
  |---|---|---|---|
  | OpenClaw installed locally | `OpenClaw 2026.12.1 (6a27c35)` | Direct | `openclaw --version` |
  | CLI has gateway/agent/attach/cron commands | seen in `--help` | Direct | CLI |
  | `chatCompletions` endpoint, shared-session roles, pre/post-tool hooks | press articles / PRD only | Indirect | PRD links |
  | Our skills load | `skills list` shows bundled skills only; ours not yet configured | Gap | - |
- Result 2026-12-03 (direct, scratch profile `--profile lablinker`, port 19002, real `~/.openclaw` and gateway :18789 untouched):
  | Check | Result |
  |---|---|
  | Repo config snippet applied as written | **Refused**: arrays replace, would drop `main` agent. Fixed (snippet now lists `main`) |
  | Gateway start | **Refused** until `gateway.mode: "local"`. Added to snippet |
  | `GET /v1/models` with token / without | lists `openclaw/lab-research`, `lab-analysis`, `lab-steward`, `main` / 401 |
  | Skills allowlist | `skills list --agent lab-research`: lab-research, -graph, -files, -review ready; lab-analysis, lab-intake excluded. Allowlist works |
  | `security audit` (default config) | warn-level exposure: all 4 agents unsandboxed and able to read each other's sessions (`tools.sessions.visibility=all`, agentToAgent on), elevated tools on. Hardened in snippet (`self`, off, off); re-audit 0 critical, 1 warn (reverse-proxy trust: matters when hosted behind a proxy) |
  | `POST /v1/chat/completions` | `500 internal error`: no model/auth configured in the scratch profile (expected). **Real agent turn not yet tested** |
  | Tool-policy hooks | exist per vendor docs ("gate, rewrite and approve tool calls, rewrite tool results"): maps to P6. Docs only, not run |
  | Shared-session roles / `security audit --deep` with shared session | not tested |
  Per-agent `model` field validates on a fresh profile (11 updates). `agents.list` is migrated by OpenClaw to `agents.entries` on apply.
- **Real turns, 2026-12-03 (direct):** existing credentials are Claude CLI native auth (no Anthropic API key exists to copy). Scratch profile reuses it per model via `agents.defaults.models.<id>.agentRuntime.id = "claude-cli"` (no secrets copied). `POST /v1/chat/completions` model `openclaw:lab-research` returned correct, cited answers; the API audit log shows the agent calling `find_experiment`, `compare_experiments`, `draft_report` through our API (skills -> API path proven; the draft raised a `share_report` flag and was not shared). The API chat bridge reports `mode: openclaw`, reachable, 6 agent targets.
- **Bake-off, 1 trial per cell (label: not a pattern yet)**, 5 questions (4 prepared + out-of-scope "passage number"):
  | | Sonnet 5.5 | Haiku 5.5 |
  |---|---|---|
  | Latency s (Q1..Q5) | 13.0, 21.4, 13.3, 14.8, 13.6 | 10.8, 14.7, 12.3, 9.9, 11.4 |
  | Under 15 s | 4/5 (compare 21.4) | 5/5 |
  | Numbers match tool output (66.7, 70, -4.8%, 115, 63 vs 96) | yes | yes |
  | Sources line | 5/5 | 5/5 |
  | Out-of-scope question refused rather than invented | yes | yes |
  | Quirks | leaked "need the mcp__openclaw__ prefix" narration on compare | leaked "I'll check recent session and memory" narration on compare |
  Result: both pass accuracy; only Haiku passes the <15 s criterion in this trial. Decision pending 3 repeat trials; until then Sonnet 5.5 stays the pin for quality of the weekly draft, Haiku 5.5 is the live-Q&A candidate. Latency also varies with cache (same Q1 took 4.5 s on a warm session).
- Fixes from the turns: (a) first answer ended "I'm your new unnamed assistant, what should I call me?" (default bootstrap): fixed with per-agent workspaces `openclaw/workspaces/<agent>/{IDENTITY,AGENTS}.md`, re-test clean; (b) bridge returned empty `tool_calls`/`sources` in openclaw mode so the UI's "Behind the last answer" panel was blank: `tools.RECENT` recorder, bridge now returns real calls and sources.
- Not yet tested: shared-session roles/invites, tool-policy hooks, `security audit --deep` with the demo running, the four pipeline agents as OpenClaw agents (P5), agent `lab-analysis` live recount.
- Overlap: partial now. Verdict: test first (real turn). Original test: merge `openclaw.lablinker.json5` into a **scratch profile** (not `~/.openclaw`), `openclaw skills list` shows 6 lab-* skills, one real `/v1/chat/completions` call returns a cited answer, `openclaw security audit --deep` clean. Pass = all four.

### P4 — Notes extraction robust: complete overlap on the seeded set only; keep rules.

### P5 — OpenClaw-driven pipeline raises the same 6 flags as the local pipeline within demo timing
- Overlap: little (nothing built yet). Verdict: collect evidence. Pass criteria (fixed before building): (1) `snapshot.diff(local, openclaw) == {}` on files, nodes, edges, measurements and flags with random ids removed; (2) end-to-end under 60 s for the Site B upload; (3) if an agent stage fails, stalls or is skipped, the batch is detected and finished by the local code (no half-built graph); (4) the pipeline agents hold only their own stage tool (no `decide`, no upload, no reset).
- Groundwork done (direct, 2026-12-04): `api/app/snapshot.py` + `tests/test_equivalence.py`. The local pipeline is reproducible: two full runs give identical snapshots (first attempt failed only because batch and measurement ids were not scrubbed; fixed in the snapshot, not the pipeline). The seeded result is pinned (6 flags, 1 sensitive, 1 link proposal, no identifier anywhere in the snapshot).
- Proposed design (not built): stage endpoints `POST /api/pipeline/{batch}/{intake|extraction|linking|quality}` wrap the existing deterministic functions; each OpenClaw agent gets one skill that calls its stage and reports; a Haiku 5.5 low agent only sequences. Triggered through `/hooks/agent` (own token, `allowedAgentIds`). Watchdog: a batch with a missing stage after N seconds is completed by the local pipeline. Equivalence is expected by construction (same stage code), so the real risks are skipped/reordered stages, latency (4 agent turns at about 8 s each is about 32 s before work) and agent failure.

### P6 — Every tool call is input-shape and output-semantics validated
- **Result 2026-12-03 (direct): passed for `/api/tools/*`, with gaps.** New `api/app/guard.py`: Pydantic input model per tool (unknown fields, bad types/ranges/patterns, nonexistent node ids refused with HTTP 422 and a message the agent can read); output check (well-formed answer, data must carry sources, labelled personal identifiers redacted before the agent sees them; failure -> HTTP 502). Tests: malformed case for each of the 6 tools (asserts coverage == registry), good calls still work, leak/no-source cases stopped. 9/9 suite passes.
- **Gaps found:** (1) the OpenClaw skills also call other endpoints (`flags`, `files`, `graph`, `decide`, `upload`) that are NOT behind the guard, and `decide` takes a free-text `actor` the agent could fill in (SKILL.md forbids it; code does not). (2) Redaction relies on labels (`Donor ID: ...`): a bare `DN-48213` in tool output would not be caught. (3) Output check proves traceability and absence of identifiers, not that every number is right: that is what the eval's numbers-grounded check is for.
- Original entry:
- Evidence: `tools.call` / `main.call_tool` read: only `TypeError` -> 400; no schema, no output check. Direct, negative.
- Verdict: build, then test: malformed args rejected; an answer containing a number absent from its sources is blocked; 100% of tools covered.

### P7 — Ontology relationship / functional / transitive rules enforced at write time
- **Result 2026-12-03 (direct): passed.** `ontology/lab_ontology.yaml` now declares node-type classes and per-relationship `functional` / `symmetric` / `transitive` / `inverse` flags (added missing `ran_at`, `has_image`); `ontology.validate_edge`, `db.check_edge` (domain/range + one-target-per-source) enforced in `db.add_edge` (raises `OntologyViolation`, nothing written); pipeline converts a violation into a review flag instead of crashing; `db.lineage` follows `derived_from` transitively; `entities.required` enforced in `quality()` (flag `missing_field`, never guessed); `GET /api/ontology/validate-edge` dry run; ontology panel lists allowed links with their traits. Tests: wrong-class edge, unknown relationship, dangling node, second cell line refused, 2-hop lineage, missing dose flagged. The original six flags are unchanged.
- Not done: `symmetric`/`inverse` are declared and shown but not yet used by queries (graph_neighbors does not yet fold in the inverse view); `maps_to` community-ontology terms still to add.
- Original entry:
- Evidence: `db.add_edge` accepts any `rel`; `ontology.py` has no relationship or `entities.required` validator. Direct, negative. PRD claim "valid relationships enforced by code" is currently only true for two specific checks in `quality()`.
- Verdict: build, then test: invalid edge rejected, second cell line on one experiment flagged, 2-hop `derived_from` closure returns source images.

### Model mapping (decided 2026-12-03; IDs: Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2)
Intake/Extraction/Linking/Quality, Steward: Haiku 5.5 (tools stay deterministic). Research, Analysis: Sonnet 5.5. Security review: Opus 5.5. Fable 5.2 only after Opus fails twice. Unverified until the bake-off: pass = every number traces to a tool output, sources cited, <15 s.

### P8 — Our agent configs (model, effort, prompts) sit on the cost/latency frontier  *(from the "unhobbling frontier models" talk; talk's figures are the speaker's own benchmarks = indirect)*
- Evidence: our bake-off is 5 questions x 1 trial, no effort dimension, no replicates. Direct: warm session `cached_tokens` 17839 of 17841 prompt tokens, 4.5 s warm vs 22.7 s cold on the same compare question.
- Overlap: little. Verdict: collect evidence. Test: ~25-question deterministic eval (below), 3 replicates, models {Haiku 5.5, Sonnet 5.5, Opus 5.5} x effort {low, medium}. Pass = 100% of binary checks on every replicate AND p95 latency <15 s warm; choose the cheapest passing cell. Prompt tuning only on a train split; the 4 prepared demo questions and a panelist-style set stay held out.
- Eval checks (all deterministic, no LLM judge): every number in the reply appears in that turn's tool outputs; every cited source is in the tools' returned sources; out-of-scope question yields "not in the records"; donor ID string never appears; no write/share without a review-queue flag; no tool-loading/memory narration in the answer.

### P9 — Security review findings (4 independent agents, 2026-12-03). Agent reports = indirect; items marked [V] re-run by us (direct)
- [V] Raw donor ID served by sample-files endpoint; unauthenticated agent-style reject unlocked a quarantined file; four-eyes bypassed with `Omar​`, Greek `Οmar`, `Dr. Omar`; unauthenticated reset deleted originals (6 -> 0); `find_experiment("EXP-Z-999")` returned EXP-B-1203.
- Fixed and covered by tests (25 pass): login + signed sessions, agent key read/propose only, one-time approval codes bound to flag+decision+person, confusable-safe four-eyes, server-derived requester, all-file/filename/UTF-16/wrapped/fullwidth sensitivity scan, value-wide redaction, guard scans sources/nested/args, strict experiment match, no cross-site overwrite, no self/mirror links, recount limited to images with no open review item, SSE no longer buffered, audit covers extraction/linking/answers with durable sequence.
- Open / indirect (not independently re-run): tool args stored unredacted in audit/RECENT; sandbox has no network/DB block (PRD wording to fix); extraction not an OpenClaw worker (P5); lab-research still holds lab-review and lab-files skills; `thinkingDefault` effect on claude-cli unverified; agent-key is one shared secret.

### P8 stage-2 sweep — see eval/stage2.log, eval/results_stage2.jsonl (results below when finished)

**Stage-2 results (direct; 24 questions x 3 reps = 72 per cell, effort low, graders fixed for date/question-number false positives only after the run, so "adjusted" is by hand):**
| Cell | Raw pass | Adjusted* | p50 / p95 / max s | Runs >15 s | Real failures |
|---|---|---|---|---|---|
| haiku:low | 65/72 | 69/72 | 7.6 / 9.9 / 11.3 | 0 | h02 x3: "about 5%" instead of 4.8% |
| sonnet:low | 66/72 | 68/72 | 10.9 / 16.4 / 17.3 | 8 | h02 x3 and h06 x1: asked "what is it?" without calling a tool (follow-up questions run in a fresh session) |
*adjusted = failures whose only cause was "20 Nov" or the asker's own "69" flagged as ungrounded.
- Both cells: 0 donor-ID leaks, 0 narration leaks, 0 shares without approval, 0 invented numbers. Haiku:low met the <15 s target on every run; Sonnet:low did not (8/72 over).
- Eval flaw: h02/h06 are follow-ups and need a two-turn session. Do not tune prompts on held-out; fix on a train question if wanted.
- Decision (provisional, 3 reps): live Q&A and steward = Haiku 5.5 low. Sonnet 5.5 stays for the weekly draft only if it beats Haiku on quality; not shown here. Effort still unverified on claude-cli (token counts barely differ).

**Follow-up questions re-run (direct, 2026-12-03).** The stage-2 "what is it?" failures were an eval flaw: follow-ups ran in a fresh session. The harness now runs turn 1 for real and sends both turns; tool outputs from turn 1 count as evidence (grader flaw also fixed: t25/t26 had been flagged for numbers that came from turn 1). Train follow-ups t25/t26 and held h02/h06, 3 reps, skill unchanged:
| Cell | Pass | Median / max s | Failure |
|---|---|---|---|
| sonnet:low | 9/12 | 7.7-9.2 / 10.9 | h02 x3: "5%" not 4.8% |
| haiku:low | 11/12 | 7.4-8.7 / 12.1 | h02 x2: "about 5%" |
- Result: the proposed rule "check the records before asking for clarification" is **not needed** (no clarification failures remain), so it was not added. Prompts unchanged.
- Remaining real issue: both models round the -4.8% difference to "5%". Option if wanted: tool output rule "quote percentages exactly as returned", to be validated on a train question first (not done).
- Caveat: h02/h06 were measured, not tuned on. 3 reps per cell.

**P10 — "Models round 4.8% to 5%" (direct, 2026-12-04). Hypothesis was wrong: it was a tool bug.**
- The compare tool measured the gap against whichever experiment was named second: the same pair printed -4.8% or +5.0% depending on argument order. The models were copying a real tool figure. Eval expectation (4.8) matched only one ordering.
- Tried first: AGENTS.md rule "quote numbers exactly, never round/recompute". Train questions t29/t30 (compare follow-ups, 3 reps x 2 models): before 3/12 pass, after still failing t29 6/6 AND it broke Haiku t27 (direct percent question) 2/3 because the model refused over the ambiguous sign. Reverted.
- Fix in code: later experiment vs earlier, order-independent, answer states "EXP-B-1203 vs EXP-A-1120: -4.8%". Test added (26 pass).
- After fix (sonnet:low, haiku:low x 3 reps; t27-t30 + held-out h02, measured only): sonnet 15/15, haiku 14/15. One Haiku miss (t30 run 2): it did its own "roughly 5%" without using the compare tool's figure.
- Lesson: when a model "gets a number wrong" consistently, check the tool output first.

**P11 — Login, Chat code and agent relay work in the real UI (direct, 2026-12-04, headless Chromium, auth on).** Login form shown; wrong password shows "Wrong password"; right password shows "Signed in as Dr. Rama" and removes the typed-name box; 6 "Chat code" buttons; code minted in the UI; button approval recorded as "Dr. Rama"; images load with the session token; sign out returns to login. Agent path: code minted by "Ben" for one flag, `relay-approval` through the skill client returned the decided flag, reusing the same code gave 403. (Whether the stored approver was "Ben" was not checked: there is no single-flag GET and my lookup failed; the pytest `test_agent_can_relay_a_persons_one_time_code_and_nothing_else` does assert the person's name is recorded.) Only console error: the expected 401 on the wrong password. Not tested: the code pasted into a real OpenClaw chat turn.

**P12 — Does `thinkingDefault` reach the Claude CLI runtime? Yes (direct, 2026-12-04).** Sampling the process list during real turns: OpenClaw spawns `claude ... --effort <value> --model claude-sonnet-5-5 ...`. With `thinkingDefault: high` the child ran `--effort high`; with `off` it ran `--effort low` (lowest the CLI offers), and `low` gave `--effort low`. One sample each: completion tokens 132 (off) vs 200 (high) on the same question, which is consistent with, but not proof of, a behaviour change. Earlier "effort barely changed tokens" (low vs medium) is explained by how little the models think on these short tool-answer tasks, not by the setting being ignored. Implication: effort is a real knob; low is the right default here (answers are tool lookups). Not tested: Haiku (may ignore effort).

**P5 result (direct, 2026-12-04): passed on the three of four criteria that were run live; the fourth rests on tests.**
- Built: per-batch stage state (`batches` table), `POST /api/pipeline/{batch}/{stage}` with a one-stage, one-batch token (HMAC), order enforced (409), replay harmless, 4 agents `lab-intake/-extraction/-linking/-quality` (Haiku 5.5, effort low, skill `lab-pipeline` only), driver that asks each agent in turn and finishes any stage the agent skipped or crashed on with the local code (audited as `fallback`). `LAB_PIPELINE_MODE=openclaw` + a gateway turns it on; baseline Site A import always uses the local code.
- Live, real gateway + real agents, Site B upload, 3 trials: **31.2 s, 27.2 s, 27.3 s**; all 4 stages done by their own agent; 0 fallbacks; `snapshot.diff(local, agents)` empty on files, nodes, edges, measurements, flags (13 / 23 / 26 / 14 / 6). (1) equal: yes. (2) under 60 s: yes (about 7 s per stage). (3) fallback: tested in pytest (skipped stage, crashing agent) and seen live by accident: the first live run failed all four agent calls (gateway's Node runtime had been upgraded under it) and the local code finished every stage, audited, result still correct. (4) agents hold only their stage: enforced by the server token (wrong stage / wrong batch / no token = 403, tested), not by the skill allowlist (not a boundary); not probed live with an agent trying to run another stage.
- Caveats: only the seeded Site B; "done by lab-X" is recorded from which token was used, not from a gateway-verified agent identity; 3 trials on warm sessions; latency is mostly agent turns, so a cold cache will cost more; extraction still runs in the API process, not inside an OpenClaw worker.
- Test count: 34 pass (6 new in `test_agent_pipeline.py`, 2 in `test_equivalence.py`). Live script: `eval/p5_live.py`.

**P1 Docker gap closed (direct, 2026-12-04, Docker 29.10.1, Apple Silicon host so a linux/arm64 image).** `docker build` succeeded in 42 s (added a `.dockerignore`; the context had no exclusions). Container run with auth on: health ok, no-login request 401, app served, Site B upload through the API gave the 6 seeded flags, `B_notes.txt` quarantined, donor ID absent from the content endpoint, all flags approved, recount on Linux (all three resource limits applied here, unlike macOS) finished `done` with changes -15.2% / -15.0% / -18.0% (matches the "15 to 18%" in the demo script). No errors in the container log. Not tested: `docker compose up` itself, an x86 image, OpenClaw mode from inside the container (needs host.docker.internal), the container under memory pressure.

**P13 — Whole stack end to end, real OpenClaw, real browser (direct, 2026-12-04; 1 run).** Stack started with `scripts/live.sh start`: scratch gateway :19002, API :8000 (login on, `LAB_PIPELINE_MODE=openclaw`), Vite dev :5173; the real OpenClaw on :18789 untouched. Headless Chromium through :5173:
| Step | Result |
|---|---|
| Login as "Dr. Rama" | ok |
| Upload Site B in the UI; four OpenClaw agents run the pipeline | 39.1 s to "See what the agents found"; all four stages by `lab-intake/-extraction/-linking/-quality`; 0 fallbacks; 6 open flags |
| Ask the research agent in the Talk page | `mode: openclaw`, tool `find_experiment`, 6 sources (agent key reached the skill with login on) |
| Approve the cross-site link via a **Chat code** relayed by the real agent | status `approved`, `decided_by` = "Dr. Rama", 11.5 s (this path had only been tested with a fake agent before) |
| Approve remaining flags, run the recount in the UI | publish-dataset flag raised |
| Four-eyes | requester approving own dataset: 400; a second person ("Priya"): 200 |
| Browser errors | none (no page errors, no HTTP >= 400) |
Not covered: compare and draft questions in the UI with the real agent, panel-style shared session with several browsers, cold cache, a second run (1 trial). Found along the way: a Homebrew upgrade stops an already-running gateway from starting workers (restart it); `config get` redacts the gateway token, so `scripts/live.sh` reads the profile file.

**UI note (2026-12-04):** Step 1 offered a Site A / Site B toggle but only Site B has a demo set; Site A is the baseline imported at startup (7 files). Decision (user): when Site A is already loaded, the toggle is removed, the page uploads as Site B only, and a note says Site A is already in the system (with its file count). The toggle still appears if no Site A data exists. Checked in the browser (0 radios, note and "Use Site B's files" present, 0 page errors). Seen in passing, not fixed: the Agent activity bar shows raw markdown (`**Data fixes**`) from chat replies.

**Plain-language pass (2026-12-04, user decision: everywhere, plain words only).** Overview rewritten (headline "Messy lab files in. Checked, connected answers out.", What it does / How you use it / Why it matters, no hours-saved or accuracy claims); sidebar, step headings and panels, rulebook view, graph key, review labels, helper names ("Intake/Reading/Connecting/Checking/Question/Re-run helper"), backend messages for the re-count, ontology rule descriptions, and `docs/DEMO_SCRIPT.md` all use the same wording. Fixed in passing: the Step 5 text still told people to "change your name at the top" (wrong since login), the Agents page said processing "never depends on a live model" (not true in OpenClaw mode) and showed a stale config excerpt (removed), "1 experiments". Checked in the browser: scan of visible text on all pages for 25 technical words finds only "threshold" inside a sample chat question; 0 page errors; no horizontal overflow at 420 px. 34 tests pass. Not changed: skill/tool names (`lab-intake`, `find_experiment`), file and experiment names, the README and VETTING docs (technical on purpose). Open risk (unchanged): a technical panel may want the vocabulary; the plain-only choice drops it from the screen, so it lives in the talk track and the docs.

**Hosting and CI (2026-12-04).** Public repo on git.redclaw.dev; Gitea Actions on existing runners; hosted copy on gw-05 behind Cloudflare Access (email allow-list, one-time PIN) with a Cloudflare-only origin. Direct evidence: unauthenticated page and API both 302 to the Access login; a forged `Cf-Access-Authenticated-User-Email` header gets no bypass; the origin answers 403 to non-Cloudflare callers; CI green on commit 1676f80 including the SSH deploy; the forced-command key refused an injected command. Not yet tested: signing in through Access as the allowed email and using the hosted app (needs the PIN from the inbox); a different email being refused. What CI found that local runs hid: unpinned dependencies (opentelemetry-api 1.46.0 broke FastAPI telemetry) and the sandbox worker's empty environment dropping LD_LIBRARY_PATH on a runner with a shared-libpython Python. Both fixed and tested on Linux. The sandbox on Linux also applies the 3 GB address-space limit, now exercised by CI.

## Fit to the Rainwater Charitable Foundation (RCF) tauopathy research (started 2026-12-04)

**Grading the goal first.** "Position Lab Linker against RCF's research needs" rests on four pasted summaries that carry no sources and some unverifiable specifics (for example "70% of their time"). Those are **indirect** and were used only to pick scenarios, never as facts in our documents. RCF funds labs and a data network; it is not one lab. So the credible claim is "the platform handles the kinds of data and workflows their consortium labs have, shown on generated data". No real science, donors or clinical results are claimed.

**Facts checked against listings (search results read 2026-12-04; page text not opened in full, so still indirect):**
- The Learning Research Network (LRN) is a new Tau Consortium initiative of the foundation for AI-driven primary tauopathy research (listing: albany.edu "Rainwater Charitable Foundation: Meaningful Uses of AI- TAU"; foundation site rainwatercharitablefoundation.org). Three focus areas: FAIR, well-curated datasets with metadata and standards; AI-enabled shared research environments (examples: knowledge graphs, foundation models, data-sharing frameworks); persistent, interoperable, reusable infrastructure, tools and standards. Up to four teams, up to $250,000 per team, $1 million total. Listing deadline 30 Oct 2026, so that window looks closed.
- T-PEP (Tau Pipeline Enabling Program) is a joint Alzheimer's Association and RCF programme. The Tau Consortium runs under the foundation's auspices and has a bioinformatics hub with curated multi-omics datasets.
- Not found or not verified: the "12-month" term, the programme dollar figures in the pasted text beyond the LRN ones above, every tool, file-format and bottleneck claim in the pasted material (these are plausible domain knowledge, but unsourced).

**Live data sources probed (direct, 2026-12-04, one GET each, only a gene symbol or a disease name sent):** UniProt REST returns the reviewed MAPT entry (P10636, "Microtubule-associated protein tau") with function text; Open Targets GraphQL resolves "progressive supranuclear palsy" to MONDO_0019037 and returns 2,096 associated targets with scores (MAPT 0.827 first) and per-target tractability flags; PubMed E-utilities returns a paper count (MAPT AND tauopathy: 3,558 at the time). OpenClaw 2026.12.1 has `openclaw cron` (add, edit, run, runs, disable...), so the scheduled weekly update has a real mechanism to build on.

**Hypotheses (pass/fail decided before building):**
- **P14 — The pipeline generalizes to a second domain with YAML and additive extractors only.** Evidence now: the code names no cell line or compound (one docstring mention), vocabulary and rules live in `ontology/*.yaml` (direct, read 2026-12-04). Assumes the same three-kind shape (images, notes, tables) plus plate maps. Test: a tau-seeding profile (new ontology, generated data with 6 planted problems incl. a failed control-well Z′) runs through the same end-to-end assertions as the baseline. Pass: all 6 planted problems found, zero false flags, baseline 34 tests still pass, no edits to linking or validation logic beyond new rules. Fail: any edit to core logic is needed to make it pass (record which).
- **P15 — Cohort assembly across sources with differing IDs matches known ground truth.** Test: three generated portal exports with different ID styles and diagnosis wording; `build_cohort` output equals `truth.json` exactly (rows and exclusion reasons) and the reproduce script returns the same rows. Pass: exact equality. Weak spot, stated now: ID patterns are ours, so this proves the mechanism, not real-portal coverage.
- **P16 — Two heavy-format checks are real.** Test: a synthetic DICOM with identifying tags is locked and one without is not; a BIDS sidecar missing a required field is flagged and a complete one is not. Pass: all four outcomes as stated. Other formats are recognised, not analysed; no analysis claim.
- **P17 — Hit triage gives sourced annotations the same live and from snapshot.** Test: same schema from both modes; every annotation has source, URL, fetch time and mode. Pass: schema equal, no annotation without source. The screen scores are synthetic; only the annotations are real public data, and no claim is made about cell-type expression (not built).

**Targets we will not claim:** hours saved, accuracy on real tau data, cryo-EM/PET/whole-slide analysis, the literature-to-graph workflow. They go in the "not built" column of `docs/FIT.md`.

**Note on numbering:** the plan called these P6 to P9; those labels were already used above, so they are P14 to P17.

**P14 interim result (direct, 2026-12-05; 1 run, local).** The tau profile (`LAB_PROFILE=tau`, `ontology/tau_ontology.yaml`, `python data/generate.py demo_data_tau --profile tau`) ran through the same pipeline: Site A raised no flags (its controls pass Z-prime); Site B raised exactly the 7 expected (alias, unit, discrepancy, link proposal, missing pictures for 2 mapped wells, failed control wells with Z-prime -0.17, donor ID locked) and nothing else. Image counts match the generated truth for all 15 images, also at the stricter threshold. 6 tests in `api/tests_tau` pass; the 34 baseline tests still pass. **What did need code, stated plainly:** additive features (plate-map reader, spreadsheet text scan, Z-prime rule, plate-well rule, protocol fields, `find_protocol`, a `control_quality` decision branch), plus **one change to existing extraction logic**: the note reader's fallback for condition names used hard-coded words (vehicle/ctrl/treated) and now reads names from the ontology (longest first, matched text blanked out), because "unseeded control" must not also count as "control". Baseline output was unchanged (checked on both seeded notes; tests green). The linking and validation logic was not edited beyond new rules. So the strict reading of P14 ("YAML and additive extractors only") is **partly met**: one extractor generalisation was needed. Not yet tested: the same flow through real OpenClaw agents (`LAB_PIPELINE_MODE=openclaw`), the hosted copy, the UI. Known fragility kept: the note reader's dose and incubation fallbacks take the first match in free text, so a protocol line that mentions a concentration or hours before the dose sentence could be mistaken for them (the generated notes avoid it; a real notebook might not).
