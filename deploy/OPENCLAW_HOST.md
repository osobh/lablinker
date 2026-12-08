# Running OpenClaw on the gw-05 host (checklist for a person)

Today the hosted copy answers with the built-in helper (`openclaw: configured False`, `LAB_PIPELINE_MODE=local`).
This checklist adds a real OpenClaw gateway **on the same host**, so the hosted copy runs the real agents.
Run on gw-05 on 2026-12-07 (P28 in VETTING.md). What differed from the first draft of this page: the host had Node 22 and no sudo, so Node 24, OpenClaw and the Claude CLI went under `~/.local/node`; the repo files live in `~/lab-linker` (not `/opt`), with the config's paths rewritten by `sed` into a host-only copy; authentication is the Claude CLI login done by a person on the host (`ssh -t gw-05 claude`, then `/login`), not an API key; the gateway binds to the docker bridge (`gateway.bind custom`, `gateway.customBindHost 172.17.0.1`) as a systemd user service with linger; `ufw` needed `allow from <compose subnet> to 172.17.0.1 port 19002 proto tcp`; `.env` is copied to `src/.env` before `docker compose up -d --no-deps lablinker`. `openclaw config get` hides secrets, so read the gateway token from `~/.openclaw-lablinker/openclaw.json`.

## What connects to what

```
Cloudflare Access -> nginx (front, :8443) -> lablinker container (:8000)
                                                 |  ^
              OPENCLAW_GATEWAY_URL (chat + stages)|  | LAB_API_URL (skills call the API, X-Lab-Key)
                                                 v  |
                                     OpenClaw gateway on the host (:19002)
```

- The API is published on **127.0.0.1:8000 only** (`deploy/docker-compose.prod.yml`), so the host's gateway and
  its skills can reach it and nothing outside the host can.
- The API container reaches the gateway through `host.docker.internal` (added as `extra_hosts` in the same file).

## 0. Before you start (about 5 minutes)
- [ ] `ssh gw-05`, then `uname -m` (arch) and `docker --version`. Note them.
- [ ] `ls ~/lablinker/.env` exists; `cp ~/lablinker/.env ~/lablinker/.env.bak-before-openclaw`.
- [ ] Decide where the repo lives for the gateway. The shipped config uses `/opt/lab-linker/...` paths.
      Simplest: `sudo mkdir -p /opt/lab-linker && sudo chown $USER /opt/lab-linker`, then check out the deployed commit there
      (`git clone` with a read token, or copy `~/lablinker/src/openclaw` and `scripts/`). The gateway only needs `openclaw/` and `scripts/`.

## 1. Install the gateway
- [ ] Install OpenClaw the way the local machine did (Homebrew locally; on Linux use OpenClaw's own installer from its docs). **verify:** `openclaw --version` should print 2026.12.x or newer.
- [ ] Create the profile: `openclaw --profile lablinker config get gateway` (creates it if missing).
- [ ] Apply the repo config: `openclaw --profile lablinker config patch --file /opt/lab-linker/openclaw/openclaw.lablinker.json5`.
      It already uses `/opt/lab-linker/...` paths, loopback bind and port 19002, so no host-specific copy is needed.
- [ ] Set a long random gateway token (not the `change-me` placeholder): `openclaw --profile lablinker config set gateway.auth.token "$(openssl rand -hex 32)"`.
      Save the value for step 3. Never commit it.
- [ ] Provide the Anthropic key through OpenClaw's own auth setup for the profile (see `openclaw --profile lablinker --help`, auth/configure).
      **Do not** put it in the repo or the compose `.env`. After it is set: `chmod 600` on the profile's auth/config files
      (`ls -l ~/.openclaw-lablinker/`). Confirm the key's spend limit first.

## 2. Make the gateway reachable from the API container  (**verify**)
`host.docker.internal` resolves to the docker bridge address (e.g. 172.17.0.1), **not** the host's loopback, so a gateway bound
to `127.0.0.1` is not reachable from the container. Pick one, then test it (step 4):
- [ ] **A. Bind the gateway to the bridge address only** if OpenClaw's `gateway.bind` accepts an address (check `openclaw gateway --help` and the
      gateway docs; the shipped config uses `bind: "loopback"`). Then `OPENCLAW_GATEWAY_URL=http://host.docker.internal:19002`.
      Block outside access to that port with the host firewall (allow the docker bridge subnet only).
- [ ] **B. Keep loopback and add a tiny forwarder** on the bridge address (`socat TCP-LISTEN:19002,bind=172.17.0.1,fork TCP:127.0.0.1:19002`) as a systemd unit. Same firewall rule.
- [ ] Do **not** bind the gateway to `0.0.0.0`/lan. The gateway token is an operator credential.

## 3. Wire the API to the gateway
Edit only these lines in `~/lablinker/.env` (look at the file first; keep everything else):
```
LAB_PROFILE=tau                       # already set
LAB_PIPELINE_MODE=openclaw
OPENCLAW_GATEWAY_URL=http://host.docker.internal:19002
OPENCLAW_GATEWAY_TOKEN=<the token from step 1>
OPENCLAW_AGENT_ID=lab-research
LAB_API_KEY=<a new long random value>   # the shared key the skills send as X-Lab-Key
```
- [ ] `chmod 600 ~/lablinker/.env`.
- [ ] Give the **gateway process** the same API key and the API address, in its environment (systemd unit or the shell that runs it):
      `LAB_API_URL=http://127.0.0.1:8000` and `LAB_API_KEY=<same value>`. The skills read exactly these two variables.
- [ ] Start the gateway under systemd (or `nohup openclaw --profile lablinker gateway run`), loopback port 19002.
- [ ] Redeploy (CI push, or `docker compose -f deploy/docker-compose.prod.yml up -d lablinker`). The `front` container does not need to restart.

## 4. Checks (record what you see)
- [ ] From the host: `curl -s -H "Authorization: Bearer <gateway token>" http://127.0.0.1:19002/v1/models` answers (path may differ: **verify**).
- [ ] From inside the container: `docker exec lablinker-lablinker-1 python -c "import urllib.request;print(urllib.request.urlopen('http://host.docker.internal:19002/').status)"` returns an HTTP status (not a connection error).
- [ ] `docker exec ... curl`-style call to `/api/status`: `openclaw` shows configured and `profile` is `tau`.
- [ ] From the host, the skill client reaches the API: `LAB_API_URL=http://127.0.0.1:8000 LAB_API_KEY=... python3 /opt/lab-linker/openclaw/skills/lab-research/scripts/lablinker.py tool check_data`.
- [ ] In the app: upload Site B, watch the Process page show pipeline agents (not "built-in code finished the step"), then ask one question per new tool (protocol, cohort, hits) and confirm each answer cites files.
- [ ] Reset to the clean start state afterwards (`/api/demo/reset`).

## 5. Weekly update on the host
- [ ] `LAB_OC_PROFILE=lablinker LAB_API_URL=http://127.0.0.1:8000 /opt/lab-linker/scripts/weekly_update.sh install`
- [ ] Check the host time zone (`timedatectl`); the job has no `--tz`, so "Monday 08:00" is the gateway host's local time.
- [ ] `scripts/weekly_update.sh status` after the first Monday; it prints the last run and **exits 1 if the agent answered FAILED** (the scheduler itself shows "ok").

## 6. Rolling back or falling back
- [ ] Fall back to the built-in helper only: set `LAB_PIPELINE_MODE=local` and empty `OPENCLAW_GATEWAY_URL` in `.env`, recreate the `lablinker` container. The app answers using the same tools and says so.
- [ ] If the gateway is just down while `LAB_PIPELINE_MODE=openclaw`: the API already falls back stage by stage and logs it; chat falls back to the built-in helper. Confirm by stopping the gateway and asking one question.
- [ ] Full removal: stop the gateway, `weekly_update.sh remove`, delete the profile directory (it holds the Anthropic key), restore `.env.bak-before-openclaw`.

## Known limits (state them if asked)
- One host, one shared agent key; every agent tool call is attributed to "agent" on the server, not to the asking person.
- The Anthropic key lives on the host in OpenClaw's profile. Anyone with shell access as that user can read it.
- Not tested on gw-05: gateway install on that distro, bridge reachability, firewall rule, the cron firing on the host.

## Lock the agents down (VETTING P50)

The config gives each lab agent only the tools it needs; the research agent gets `exec` behind an allowlist. The
allowlist itself lives in the host's approvals file, so add it once per host, then check that anything else is refused:

```
openclaw --profile lablinker approvals allowlist add "$HOME/lab-linker/openclaw/bin/lablinker" --agent lab-research
openclaw --profile lablinker approvals get | grep lablinker
```
Copy `openclaw/bin/` with the skills and workspaces. Without the allowlist entry the research agent cannot run any
command and will say so.

