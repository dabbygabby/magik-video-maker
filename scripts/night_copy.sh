#!/bin/bash
# Make or refresh the night runs' own copy of the code (docs/night-runs.md): committed code only, so a prompt or
# file being edited in the main folder never changes a run mid-way. The data folders are links to the main folder's.
# Usage: night_copy.sh [MAIN] [NIGHT] [REF]   (defaults: this repo, ~/Developer/reelgen-night, origin/main)
set -euo pipefail
MAIN="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
NIGHT="${2:-$HOME/Developer/reelgen-night}"
REF="${3:-origin/main}"
cd "$MAIN"
git fetch -q origin
# the scheduler's code reaches main when its PR is merged; until then the branch is used
if ! git cat-file -e "$REF:reelgen/night/run.py" 2>/dev/null; then REF="origin/claude/night-scheduler"; fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git archive "$REF" | tar -x -C "$TMP"
mkdir -p "$NIGHT"
LINKS=(.env work library performance input out examples/reel-study/game/game.db examples/reel-study/game/models)
EXCL=()
for p in "${LINKS[@]}"; do EXCL+=(--exclude="/$p"); done
rsync -a --delete "${EXCL[@]}" --exclude=__pycache__ "$TMP"/ "$NIGHT"/
for p in "${LINKS[@]}"; do
  if [ -e "$MAIN/$p" ] && [ ! -L "$NIGHT/$p" ]; then rm -rf "${NIGHT:?}/$p"; ln -s "$MAIN/$p" "$NIGHT/$p"; fi
done
# rulebook versions the creator published but nobody committed yet
for f in "$MAIN"/rules/rulebook/v*.json; do
  n="$(basename "$f")"; [ -e "$NIGHT/rules/rulebook/$n" ] || ln -s "$f" "$NIGHT/rules/rulebook/$n"
done
git rev-parse "$REF" > "$NIGHT/.night-commit"
echo "night copy at $NIGHT: $(git log --oneline -1 "$REF")"
