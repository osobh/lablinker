# Handoff (2026-12-09)

Read this first in a new session. Numbers below come from earlier runs; rerun before quoting them as current.

## What this is

Lab Linker (FastAPI + DuckDB API, React/Vite web, OpenClaw agents) for the OpenClaw Foundation Forward Deployed
Engineer "Health System Challenge", positioned on Rainwater Charitable Foundation tauopathy research. All data is
generated. Current phase: **demo preparation**.

- Repo: https://git.redclaw.dev/osobh/lablinker (only branch: `main`)
- Hosted: https://lablinker.redclaw.dev (Cloudflare Access), host `gw-05`, tau profile, real agents
- A push to `main` runs tests and deploys the app through Gitea Actions

## State

| Item | Last measured | Where |
| --- | --- | --- |
| Test suites | baseline 84 passed, tau 47 passed | local |
| Plant-and-catch | 180/180, 0 false flags on 60 clean twins | SCORECARD.md, commit cb44720 |
| Baseline questions | 115/120 (find 10/12, panelist 33/36 miss), refusals 18/18, median 6.3 s | SCORECARD.md |
| Tau questions | set v1.5: 126/132, refusals 48/48, 0 critical, 0 fabricated, held-out 38/39, median 6.3 s; **compare 4/9 FAILS** | SCORECARD.md |
| Hosted | 24/24, median 7.2 s, p95 19.2 s (target: median 12 s) | gw-05 |
| Pre-demo check | READY on gw-05 on 2026-12-09 (steps 1, 2, 4 and 5); demo then reset to a clean start | `scripts/demo_preflight.py` |

Tau set v1.5 (VETTING.md P52, graders changed after the failing replies were read, disclosed) fixed `cr4`, `l3`, `l4` and `m3`'s tool check. Still missing: compare 4/9 (`m2` always uses `recalculate`; the numbers are right) and `l5`/`m1` once each; the original scenario dropped to 115/120 (`t02`, `pn03` narration, `pn02`), probably run-to-run variation, not shown. Widening `m2`/`l5` would be a v1.6 fitted to results; not done. Decision 2026-12-09: pushed as measured.

## Next work, in order

1. Step 5 (re-count and second-person approval) is now part of `scripts/demo_preflight.py` (2026-12-09 on gw-05, after the deploy of e660b19: READY, including step 5: re-count done in 3 s, the requester refused with HTTP 400, a second person approved and the results were published; the 11 questions took 5 to 23 s). A human rehearsal in a browser is still worth doing once.
2. Slides: **done**, served at `/slides` (source `web/public/slides/index.html`, one self-contained file; also opens from disk as a backup). Keys: arrows or space, `N` speaker notes (the demo run sheet is on slide 18; slide 17 is the scaling plan, design reasoning only), `O` slide list, `F` full screen, Cmd+P for a PDF. Every figure on it comes from SCORECARD.md (commit 72a20eb) or the 2026-12-08 hosted run; update both together if numbers change.
3. The user rehearses in a browser, then record the backup video (the demo script refers to it; it does not exist yet).
4. Judges: waiting for new Z.ai and Kimi keys in the user's main OpenClaw profile (both failed to authenticate; the
   local vllm endpoint refused the connection). The user runs, on this Mac:
   `openclaw models auth paste-api-key --provider zai --profile-id zai:default` and
   `openclaw models auth paste-api-key --provider kimi --profile-id kimi-coding:default`.
   Then test with a one-word prompt, then `.venv/bin/python eval/judge.py calibrate --model zai/<model> --model kimi/kimi-for-coding`.
   Bar: at least 95% agreement and no planted critical failure missed.
5. Cloudflare Access: needs `LAB_ACCESS_TEAM_DOMAIN`, `LAB_ACCESS_AUD`, `LAB_ACCESS_NAMES` from the user, then verify.
   The user also still has to expire the Cloudflare Global API key and the scoped token.

## Other open items

- On gw-05 the `main` agent still has every tool (reachable only with the gateway token); the non-research lab agents
  still have unrestricted exec.
- Weekly jobs ran by hand on the host; not yet seen firing on schedule (Mondays 08:00 and 09:00 UTC).
- README and FIT.md may quote old timings.
- No domain expert, no real data, no shadow run against people. Keep saying so.
- OpenClaw's agent logs (`DREAMS.md`, `memory/`) are no longer tracked. Older copies stay in git history; they hold
  one-stage batch tokens from test runs and made-up data.

## Rules the user set

- Never print keys or tokens. Keep the user's personal details out of requests to outside services.
- GLM and Kimi may be used "since everything is synthetic": synthetic data only.
- Do not stop or change the user's main OpenClaw gateway (port 18789).
- Confirm before hard-to-reverse or outward-facing actions not already asked for.
- Plain-language UI. Deterministic fallback stays. Models: Haiku 5.5 / Sonnet 5.5 (lab-research on Sonnet 5.5).

## Working notes and traps

- Tests: tau tests run in their own pytest process with an absolute `LAB_DATA_DIR`. Commit only when they exit 0.
- Golden sets are frozen by sha256 (`eval/frozen.py`). Any case or grader change is a new version.
- Local test gateway: profile `lablinker`, port 19002, started with `scripts/gateway_env.sh lablinker`. Starting it
  from a Claude Code shell without this leaks session variables into the lab agents.
- **A push does not update the gateway on gw-05.** `openclaw/` and `scripts/` are copied by hand (scp) to
  `~/lab-linker`. The command allowlist lives in the host's approvals file (see deploy/OPENCLAW_HOST.md).
- Tool HTTP body is `{"args": {...}}`. Eval runs abort with "RUN INVALID" on 401, 403 or 429.
- Pre-demo check against gw-05, from this Mac (it **resets the hosted demo**; local port 8000 must be free):

```bash
ssh -f -N -L 8000:127.0.0.1:8000 gw-05
DEMO_PASSWORD="$(ssh gw-05 'grep ^LAB_PASSWORD= ~/lablinker/.env' | cut -d= -f2-)" python3 scripts/demo_preflight.py
```

## Where to look

[DEMO_SCRIPT.md](DEMO_SCRIPT.md) and [DEMO_SCRIPT_SIMPLE.md](DEMO_SCRIPT_SIMPLE.md) (change both together) ·
[SCORECARD.md](SCORECARD.md) · [VETTING.md](VETTING.md) (P1 to P50) · [ACCEPTANCE.md](ACCEPTANCE.md) ·
[RUNBOOK.md](RUNBOOK.md) · [PLAYBOOK.md](PLAYBOOK.md) · [ARD.md](ARD.md)
