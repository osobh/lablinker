#!/bin/sh
# One command to refresh the saved public-database copies. Default is a dry run into a scratch folder.
#   scripts/refresh_snapshots.sh            check only (safe to run weekly; changes nothing committed)
#   scripts/refresh_snapshots.sh --apply    replace data/*_snapshot.json if every check passes (a person commits the result)
# Optional weekly hook: run without --apply from cron or the weekly flow and read the output; never pass --apply unattended.
cd "$(dirname "$0")/.." || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" scripts/refresh_snapshots.py "$@"
