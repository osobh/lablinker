#!/usr/bin/env bash
# Weekly lab update through OpenClaw's own scheduler (scratch profile "lablinker", gateway :19002).
# Every Monday 08:00 the lab-research agent drafts the update. The draft lands in the review queue as
# "Approve the weekly lab update before it's shared"; the server keeps it to one waiting draft (tools.draft_report); nothing is shared until a person approves it, and
# the job is told not to send anything to a chat (--no-deliver).
#   scripts/weekly_update.sh install | remove | status | run-now | check
set -u
PROFILE="${LAB_OC_PROFILE:-lablinker}"; KEY="lablinker-weekly-update"; NAME="Lab Linker weekly update"
API="${LAB_API_URL:-http://localhost:8000}"
oc() { openclaw --profile "$PROFILE" "$@"; }
job_id() { oc cron list --json 2>/dev/null | python3 -c "
import json,sys
raw=sys.stdin.read(); i=raw.find('{'); j=raw.find('['); s=min([x for x in (i,j) if x>=0] or [0])
d=json.loads(raw[s:]); d=d.get('jobs',d) if isinstance(d,dict) else d
print(next((x['id'] for x in d if x.get('name')=='$NAME' or x.get('declarationKey')=='$KEY'),''))" 2>/dev/null; }
pending() { curl -sf "$API/api/flags?status=open" | python3 -c "
import json,sys
print(sum(1 for f in json.load(sys.stdin) if f['kind']=='share_report'))"; }

CLIENT="$(cd "$(dirname "$0")/.." && pwd)/openclaw/bin/lablinker"  # the one program the research agent may run
MESSAGE="It is the scheduled Monday run. Draft the weekly lab update, once.
1. Run \`$CLIENT tool draft_report\`. The server allows only one draft at a time: if a weekly update is already waiting for a person, the answer says \"already waiting for approval\" and no second draft is made.
2. If the answer says it is already waiting, reply exactly: SKIPPED: a weekly update is already waiting for approval.
3. If it made a new draft, reply exactly: DRAFTED: waiting for approval.
4. If the command fails or the API cannot be reached, reply exactly: FAILED: followed by the error. Do not retry more than once, do not invent a draft, and never share anything."

# OpenClaw marks a run "ok" even when the agent answered FAILED, so judge by the agent's own summary.
last_run() { oc cron runs "$1" 2>/dev/null | python3 -c "
import json,sys
raw=sys.stdin.read(); d=json.loads(raw[raw.find('{'):]); e=d.get('entries') or []
if not e: print('none'); sys.exit(0)
r=e[0]; print(r.get('runAtIso','?'), '|', r.get('status'), '|', (r.get('summary') or '').strip().replace('\\n',' ')[:200])"; }

case "${1:-status}" in
  install)
    id="$(job_id)"; [ -n "$id" ] && { echo "already installed ($id); run remove first to change it"; exit 0; }
    oc cron add --name "$NAME" --declaration-key "$KEY" --agent lab-research --model anthropic/claude-sonnet-5-5 --session isolated \
      --cron "0 8 * * 1" --exact --no-deliver --light-context --timeout-seconds 180 --thinking low \
      --description "Drafts the weekly lab update for approval. Never shares." --message "$MESSAGE" ;;
  remove) id="$(job_id)"; [ -z "$id" ] && { echo "not installed"; exit 0; }; oc cron rm "$id" ;;
  status) id="$(job_id)"; [ -z "$id" ] && { echo "not installed"; exit 0; }
    oc cron show "$id" | grep -E "^(enabled|schedule|next|last|status|last error):"
    lr="$(last_run "$id")"; echo "last run: $lr"
    case "$lr" in *"| FAILED"*|*"FAILED:"*) echo "LAST RUN FAILED (the scheduler still reports it as ok)"; exit 1 ;; esac ;;
  run-now) id="$(job_id)"; [ -z "$id" ] && { echo "not installed"; exit 1; }
    curl -sf "$API/api/health" >/dev/null || echo "note: API at $API is not answering; the agent should report FAILED"
    oc cron run "$id" --expect-final ;;
  check) echo "drafts waiting for approval: $(pending || echo 'API not reachable')" ;;
esac
