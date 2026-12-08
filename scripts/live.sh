#!/usr/bin/env bash
# Run the whole stack on this machine: an OpenClaw gateway (scratch profile "lablinker", port 19002),
# the Lab Linker API with OpenClaw agents running the pipeline, and the Vite dev server for the web app.
# It never touches your normal OpenClaw (profile default, port 18789).
#   scripts/live.sh start | stop | status
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="${LAB_LIVE_DIR:-$ROOT/var-live}"; mkdir -p "$STATE"
PROFILE="${LAB_OC_PROFILE:-lablinker}"; GW_PORT="${LAB_GW_PORT:-19002}"
# Secrets for this local run are generated once and kept in var-live/secrets.env (never committed).
if [ ! -f "$STATE/secrets.env" ]; then
  umask 077
  printf 'LAB_API_KEY=%s\nLAB_PASSWORD=%s\n' "$(openssl rand -hex 16)" "$(openssl rand -base64 9 | tr -d '/+=')" > "$STATE/secrets.env"
fi
set -a; . "$STATE/secrets.env"; set +a
export LAB_API_URL="http://localhost:8000"

listening() { lsof -ti "tcp:$1" -sTCP:LISTEN 2>/dev/null | head -1; }
stop_port() { local p; p="$(listening "$1")"; [ -n "$p" ] && kill "$p" && echo "stopped :$1 (pid $p)"; }

case "${1:-status}" in
  start)
    [ -z "$(listening "$GW_PORT")" ] && { (nohup "$ROOT/scripts/gateway_env.sh" "$PROFILE" >"$STATE/gateway.log" 2>&1 </dev/null &); }
    for _ in $(seq 40); do [ -n "$(listening "$GW_PORT")" ] && break; sleep 0.5; done
    # `config get` redacts secrets, so read the profile's own file (never printed or copied elsewhere)
    TOKEN="$(python3 -c "import json,os,sys;print(json.load(open(os.path.expanduser('~/.openclaw-$PROFILE/openclaw.json')))['gateway']['auth']['token'])")"
    [ -z "$(listening 8000)" ] && { (cd "$ROOT/api" && LAB_DATA_DIR="$STATE/data" LAB_PIPELINE_MODE=openclaw \
        OPENCLAW_GATEWAY_URL="http://localhost:$GW_PORT" OPENCLAW_GATEWAY_TOKEN="$TOKEN" \
        nohup "$ROOT/.venv/bin/python" -m uvicorn app.main:app --port 8000 >"$STATE/api.log" 2>&1 </dev/null &); }
    [ -z "$(listening 5173)" ] && { (cd "$ROOT/web" && nohup npm run dev >"$STATE/web.log" 2>&1 </dev/null &); }
    sleep 5; "$0" status ;;
  stop) stop_port 5173; stop_port 8000; stop_port "$GW_PORT" ;;
  status)
    for pair in "gateway:$GW_PORT" "api:8000" "web:5173"; do
      n="${pair%%:*}"; p="${pair##*:}"; echo "$n :$p $([ -n "$(listening "$p")" ] && echo UP || echo down)"
    done
    echo "real OpenClaw :18789 $([ -n "$(listening 18789)" ] && echo up '(untouched)' || echo down)"
    echo "login: any name, password in $STATE/secrets.env   app: http://localhost:5173 (dev) or http://localhost:8000 (built)" ;;
esac
