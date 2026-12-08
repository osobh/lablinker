#!/usr/bin/env bash
# Start the local OpenClaw gateway with only what it needs. Anything else in the caller's shell (a Claude Code
# session's own variables, for example) would be inherited by every agent and change how it behaves (VETTING P45).
#   scripts/gateway_env.sh <profile>     (LAB_API_URL and LAB_API_KEY must be set)
exec env -i HOME="$HOME" USER="${USER:-$(id -un)}" LOGNAME="${LOGNAME:-$(id -un)}" SHELL="${SHELL:-/bin/bash}" \
  PATH="$PATH" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-en_US.UTF-8}" \
  LAB_API_URL="${LAB_API_URL:-http://localhost:8000}" LAB_API_KEY="${LAB_API_KEY:-}" \
  openclaw --profile "$1" gateway run
