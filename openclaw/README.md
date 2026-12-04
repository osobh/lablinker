# OpenClaw setup for Lab Linker

Lab Linker's six agents work in two places:

| Agent | Runs in | OpenClaw skill that exposes it |
| --- | --- | --- |
| Intake | Lab Linker pipeline (on every upload) | `lab-intake` |
| Extraction | Lab Linker pipeline | `lab-files` |
| Linking | Lab Linker pipeline | `lab-graph` |
| Quality | Lab Linker pipeline | `lab-review` |
| Research assistant | OpenClaw agent `lab-research` | `lab-research` |
| Analysis | OpenClaw agent `lab-analysis` | `lab-analysis` |

The pipeline agents run on events inside the API, so processing never depends on a live
model. The OpenClaw agents reach the data only through the API's tools, so the same
ontology checks, approval rules and audit log apply to every agent.

## 1. Install the skills

Each folder in `skills/` is an OpenClaw skill: a `SKILL.md` plus `scripts/lablinker.py`,
a standard-library client for the API. Load them for all agents with
`skills.load.extraDirs` (see `openclaw.lablinker.json5`), or copy them into an agent's
`<workspace>/skills` folder.

The scripts read two environment variables:

- `LAB_API_URL`: where the API runs, for example `http://localhost:8000`
- `LAB_API_KEY`: must match the API's `LAB_API_KEY` when one is set

## 2. Configure the gateway

Merge `openclaw.lablinker.json5` into `~/.openclaw/openclaw.json`. It:

- sets token auth for the gateway,
- enables the OpenAI-compatible `POST /v1/chat/completions` endpoint, which is off by
  default, so the web app's chat panel can talk to your agents,
- loads the Lab Linker skills, and
- defines three agents (`lab-research`, `lab-analysis`, `lab-steward`) with a skills
  allowlist each.

Use a separate profile while developing (`openclaw --profile lablinker ...`, state in `~/.openclaw-lablinker`), apply with `openclaw --profile lablinker config patch --file <file>`, then `openclaw --profile lablinker gateway run` and check `openclaw --profile lablinker skills list --agent lab-research`.

The snippet also sets `gateway.mode: "local"` (a fresh profile won't start without it), keeps the `main` agent (arrays replace on patch) and hardens sessions and elevated tools after `openclaw security audit` flagged the defaults.

## 3. Connect the API to the gateway

Set these for the API (see `../.env.example`):

```
OPENCLAW_GATEWAY_URL=http://localhost:18789
OPENCLAW_GATEWAY_TOKEN=<the gateway token>
OPENCLAW_AGENT_ID=lab-research
OPENCLAW_PUBLIC_URL=<the link you share with the panel>
```

The web app's chat panel then sends messages through the API to
`/v1/chat/completions` with `model: "openclaw:lab-research"` and a stable `user` value
per conversation, so the agent keeps one session per chat. The token never reaches the
browser: the gateway docs treat it as an operator credential.

With no gateway configured, the API answers with a small local agent that uses the same
tools, so the demo still runs. Every reply says which mode produced it.

## 4. The shared session for the walkthrough

In OpenClaw's browser app, open a session with `lab-research`, invite the panel as
viewers or suggesters, and keep the web app open beside it. Shared-session roles are a
collaboration feature, not a security boundary, so the demo machine holds generated
data only and its own scoped keys.

## Guardrails at a glance

- Agents read through tools that return sources; answers must cite them.
- No agent can write to the graph directly. Changes are proposals in the review queue.
- `lab-review` records a decision only with the name of the person who made it.
- Analyses run in a sandbox on copies of approved files and return new datasets for review.
