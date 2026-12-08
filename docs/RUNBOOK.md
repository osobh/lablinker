# Runbook: keeping the hosted Lab Linker healthy

Written 2026-12-07 for the hosted copy on gw-05 (Ubuntu, Docker, OpenClaw gateway as a user service). Commands marked
*observed* were run during VETTING P28 and P32; the rest are read from scripts and the host checklist
([deploy/OPENCLAW_HOST.md](../deploy/OPENCLAW_HOST.md)).

## Who owns it

| Role | Holder |
| --- | --- |
| Tech lead (runs this page, changes prompts, tools and models) | **OPEN** |
| Expert lead (reads sampled output, agrees any reduction in review) | **OPEN** |

Until both roles are filled, nobody is on call. The bar the owners keep the agent to is
[ACCEPTANCE.md](ACCEPTANCE.md) (`eval/acceptance.json`, version 1).

## Check health (about two minutes)

```
ssh gw-05
systemctl --user status lablinker-gateway              # active (running)?   (observed)
journalctl --user -u lablinker-gateway -n 50 --no-pager # last log lines
curl -s http://127.0.0.1:8000/api/health               # {"ok":true,...}    (observed)
K=$(grep ^LAB_API_KEY= ~/lablinker/.env | cut -d= -f2-)
curl -s -H "X-Lab-Key: $K" http://127.0.0.1:8000/api/status   # profile tau; openclaw configured and reachable (observed)
docker ps --format '{{.Names}} {{.Status}}' | grep lablinker  # lablinker-lablinker-1 and lablinker-front-1 up
export PATH=$HOME/.local/node/bin:$PATH
LAB_OC_PROFILE=lablinker ~/lab-linker/scripts/weekly_update.sh status   # last weekly run; exits 1 if the agent answered FAILED
```
The host time zone is UTC, so the Monday job runs at 08:00 UTC. Do not print the key or the gateway token.

Weekly eval check: `scripts/weekly_eval.sh status` (created in round 4; it did not exist when this page was written).
Shadow comparison: `eval/shadow.py` (created in round 4, same caveat).

Before a demo or after any change: `DEMO_PASSWORD=... python3 scripts/demo_preflight.py --base <url>` must say READY
(it resets the demo data). The research agent may run only `openclaw/bin/lablinker`; if it says it cannot run commands,
check the allowlist entry (deploy/OPENCLAW_HOST.md).

## Rollback triggers: act without a meeting

Roll back to the built-in helper (below) when **any** of these is true:
1. A check shows a **fabricated number** or **restricted data given without an agreement** (any critical error in
   ACCEPTANCE.md). One occurrence is enough.
2. The gateway has been **unreachable for more than 10 minutes** while `LAB_PIPELINE_MODE=openclaw`
   (`/api/status` shows `reachable: false`, or `systemctl --user status lablinker-gateway` is not active and one restart
   does not fix it). Short outages need no action: the API already falls back stage by stage and chat falls back to the
   helper, and says so.
3. The **weekly check is below the locked bar** (any question group under 90%, refusals under 100%, any fabricated
   number).

**Rollback to the built-in helper** (same tools and answers, no agents; observed in P28):
```
cd ~/lablinker
cp -p .env .env.bak-before-rollback
# in .env set:  LAB_PIPELINE_MODE=local   (and optionally empty OPENCLAW_GATEWAY_URL=)
cp -f .env src/.env                      # deploy.sh does this on a CI deploy; do it by hand here
cd src && docker compose -f deploy/docker-compose.prod.yml up -d --no-deps lablinker
curl -s http://127.0.0.1:8000/api/health
```
Then ask one question in the app: the answer says the built-in helper answered. Stop the gateway only if the trigger
was a critical error: `systemctl --user stop lablinker-gateway`. To go back: reverse the `.env` edit, repeat the
`cp` and `docker compose` lines, `systemctl --user start lablinker-gateway`, wait about 25 s, check `/api/status`.
Write what happened in `docs/VETTING.md` (a new dated line) before closing the incident.

## Restart the gateway
`systemctl --user restart lablinker-gateway`, then wait about 25 s (it logs startup phases) and check `/api/status`.
The gateway's environment (`LAB_API_URL=http://127.0.0.1:8000` and `LAB_API_KEY`) comes from `~/lab-linker/gateway.env`;
without the key every tool call returns 401 (found in round 2). That file is mode 600: never print it.

## Reset the hosted state
Use the **Start over** button in the web app (clears Site B and every decision, puts Site A back). It calls
`POST /api/demo/reset`, which needs a signed-in person. A clean state shows 10 files, 0 open flags (observed in P28).

## Staged rollout and review reduction (a proposed rule, never exercised)
- Start with the case types that did best in the checks (protocol questions, plate-control quality, literature) and
  keep every share, publish and data-use decision with a person.
- A flag kind may move from reviewing every item to sampling only after four consecutive weekly checks with zero
  critical errors **and** the expert lead agreeing in writing. Never for sharing, publishing or data-use decisions.
- Before widening to new case types, re-run the scorecard on them first.

## When the model changes (an upgrade or a different pin)
Pins are in `openclaw/openclaw.lablinker.json5` (lab-research and lab-analysis on Sonnet 5.5, pipeline and steward
agents on Haiku 5.5; lab-research stayed on Sonnet 5.5 after P20).
1. Change the pin in a branch, apply it to a scratch profile (`scripts/live.sh`), not the host.
2. Run `.venv/bin/python eval/scorecard.py --manage` and compare with `docs/SCORECARD.md`, including the **held-out**
   questions (8 in `eval/questions.json`) and the critical-error checks.
3. Run the hosted parity run (`eval/tau_live.py` pointed at the host with `EVAL_SECRETS`, `EVAL_GW_TOKEN`, `EVAL_OUT`
   through an ssh tunnel, as in P32).
4. Any critical error or a group under the bar: do not deploy. Otherwise patch the host profile
   (`openclaw --profile lablinker config patch --file ...`), restart the gateway, run the health check.
5. Record the before and after in VETTING.md.

## Updating the code
Push to `main`; CI tests, then `deploy/deploy.sh` runs on the host as the forced command for the deploy key, copies
`~/lablinker/.env` to `src/.env` and rebuilds. Validate `.gitea/workflows/ci.yml` locally before pushing a change to it
(a colon in a step name once made CI fail with no jobs).

## Weekly refresh of outside data
`scripts/refresh_snapshots.sh` checks new reference and literature snapshots; it replaces the committed files only with
`--apply`, and a person reads the diff first. Nothing runs it on a schedule yet.

## Known limits (state them if asked)
One host, one shared agent key, one person's Claude login on that host; Cloudflare Access identity untested with a real
login; the weekly job on the host has not fired yet (first: Monday 08:00 UTC after installation); no alerting beyond
`status` commands until the weekly check is installed.
