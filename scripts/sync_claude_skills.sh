#!/usr/bin/env bash
# Copy the repo's build-process skills (.claude/skills/agent-*) into the user's ~/.claude/skills.
#   scripts/sync_claude_skills.sh --dry-run      show what would happen, change nothing
#   scripts/sync_claude_skills.sh                copy only skills that are not there yet
#   scripts/sync_claude_skills.sh --force        also overwrite skills that already exist (the old copy is kept as <name>.bak-<time>)
# Env: CLAUDE_SKILLS_DIR overrides the target (default ~/.claude/skills).
set -eu
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$HERE/.claude/skills"
DEST="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
DRY=0; FORCE=0
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1;;
    --force) FORCE=1;;
    -h|--help) sed -n 2,7p "$0"; exit 0;;
    *) echo "unknown option: $a" >&2; exit 2;;
  esac
done
[ -d "$SRC" ] || { echo "no $SRC" >&2; exit 1; }
n=0
for d in "$SRC"/agent-*/; do
  [ -f "$d/SKILL.md" ] || continue
  name="$(basename "$d")"; target="$DEST/$name"
  if [ -e "$target" ]; then
    if [ "$FORCE" = 0 ]; then echo "skip   $name (exists; use --force to replace)"; continue; fi
    echo "replace $name (old copy kept as $name.bak-<time>)"
    [ "$DRY" = 1 ] || mv "$target" "$target.bak-$(date +%Y%m%d%H%M%S)"
  else
    echo "copy   $name -> $target"
  fi
  if [ "$DRY" = 0 ]; then mkdir -p "$DEST"; cp -R "$d" "$target"; fi
  n=$((n+1))
done
[ "$DRY" = 1 ] && echo "dry run: nothing written ($n would change)" || echo "done: $n skill(s) written to $DEST"
