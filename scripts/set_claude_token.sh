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
echo "Step 2 of 2: copy the token above and paste it here (it stays hidden)."
echo "The terminal often wraps the token over two lines; that's fine. Press Return on an empty line to finish."
# A wrapped token pastes as several lines: keep reading until an empty line, then join them.
TOKEN=""
while IFS= read -rs LINE; do
  LINE="${LINE//[[:space:]]/}"
  [[ -z "$LINE" ]] && break
  TOKEN+="$LINE"
  echo "  got ${#TOKEN} characters; paste the rest, or press Return to finish"
done
unset LINE
echo

if [[ ! "$TOKEN" =~ ^sk-ant-[A-Za-z0-9_-]+$ ]]; then
  echo "That doesn't look like a Claude token (it should start with sk-ant-). Nothing was saved."
  exit 1
fi

# Check the token with one tiny call before saving, signed in with this token only: a throwaway config folder, so
# the CLI's own login can't stand in for a bad token.
echo "Checking the token with Claude..."
cfg_dir="$(mktemp -d)"
check_out="$(env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN -u ANTHROPIC_BASE_URL \
  CLAUDE_CONFIG_DIR="$cfg_dir" CLAUDE_CODE_OAUTH_TOKEN="$TOKEN" \
  claude -p --model haiku --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence \
  "Reply with the single word OK" </dev/null 2>&1)" && check_ok=1 || check_ok=0
rm -rf "$cfg_dir"
if [[ "$check_ok" == 0 ]] && grep -qiE 'oauth|invalid|401|403|authenticat|unauthori' <<<"$check_out"; then
  echo "Claude rejected this token (it may be cut off or revoked). Nothing was saved; run this again with a new one."
  unset TOKEN check_out
  exit 1
elif [[ "$check_ok" == 0 ]]; then
  echo "Couldn't check the token right now (no answer from Claude); saving it anyway."
else
  echo "Claude accepted the token."
fi
unset check_out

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
