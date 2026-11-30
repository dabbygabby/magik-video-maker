#!/usr/bin/env bash
# Creates a long-lived Claude subscription token and saves it into this repo's .env as CLAUDE_CODE_OAUTH_TOKEN,
# so LLM calls run on the subscription (REELGEN_LLM_MODE=token_only or token_then_api; see README).
# The pasted token is read with hidden input and never echoed or written anywhere else.
# Run it again whenever you need a new token (e.g. after a subscription limit pause):
#   scripts/set_claude_token.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$ROOT/.env.example" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
fi

echo "Step 1 of 2: approve in your browser. The token is printed here at the end."
echo
claude setup-token
echo
printf 'Step 2 of 2: copy the token above, paste it here (it stays hidden), then press Return: '
IFS= read -rs TOKEN
echo
TOKEN="${TOKEN//[[:space:]]/}"

if [[ ! "$TOKEN" =~ ^sk-ant-[A-Za-z0-9_-]+$ ]]; then
  echo "That doesn't look like a Claude token (it should start with sk-ant-). Nothing was saved."
  exit 1
fi

tmp="$(mktemp)"
T="$TOKEN" awk '
  /^CLAUDE_CODE_OAUTH_TOKEN=/ { print "CLAUDE_CODE_OAUTH_TOKEN=" ENVIRON["T"]; done = 1; next }
  { print }
  END { if (!done) print "CLAUDE_CODE_OAUTH_TOKEN=" ENVIRON["T"] }
' "$ENV_FILE" > "$tmp"
cat "$tmp" > "$ENV_FILE"   # keeps .env's private permissions
rm -f "$tmp"
unset TOKEN

echo "Saved to .env. Check it with: .venv/bin/reelgen doctor"
