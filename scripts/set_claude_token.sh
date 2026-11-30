#!/usr/bin/env bash
# Saves a long-lived Claude subscription token into this repo's .env as CLAUDE_CODE_OAUTH_TOKEN, so LLM calls run on
# the subscription (REELGEN_LLM_MODE=token_only or token_then_api; see README).
#
#   scripts/set_claude_token.sh            # create a new token with `claude setup-token`, then paste it
#   scripts/set_claude_token.sh --paste    # paste a token you already have (no new token is created)
#
# The pasted token is read with hidden input, checked with one tiny Claude call, and never echoed or written anywhere
# else. Run it again whenever you need a new token (e.g. after a subscription limit pause).
set -euo pipefail

# Everything runs from main(), called on the last line: bash then reads the whole file before running any of it, so
# editing this file while a copy waits at its prompt can't change what that copy does.
main() {
  local root env_file token line cfg_dir check_out check_ok tmp
  root="$(cd "$(dirname "$0")/.." && pwd)"
  env_file="$root/.env"
  if [[ ! -f "$env_file" ]]; then
    cp "$root/.env.example" "$env_file"
    chmod 600 "$env_file"
  fi

  if [[ "${1:-}" == "--paste" ]]; then
    echo "Paste the token you already have (it stays hidden)."
  elif [[ -n "${1:-}" ]]; then
    echo "Unknown option: $1 (use --paste to paste a token you already have)"
    exit 2
  else
    echo "Step 1 of 2: approve in your browser. The token is printed here at the end."
    echo
    claude setup-token
    echo
    echo "Step 2 of 2: copy the token above and paste it here (it stays hidden)."
  fi
  echo "The terminal often wraps the token over two lines; that's fine. Press Return on an empty line to finish."

  # A wrapped token pastes as several lines: keep reading until an empty line, then join them.
  token=""
  while IFS= read -rs line; do
    line="${line//[[:space:]]/}"
    [[ -z "$line" ]] && break
    token+="$line"
    echo "  got ${#token} characters; paste the rest, or press Return to finish"
  done
  echo

  if [[ ! "$token" =~ ^sk-ant-[A-Za-z0-9_-]+$ ]]; then
    echo "That doesn't look like a Claude token (it should start with sk-ant-). Nothing was saved."
    exit 1
  fi

  # Check the token with one tiny call before saving, signed in with this token only: a throwaway config folder, so
  # the CLI's own login can't stand in for a bad token.
  echo "Checking the token with Claude..."
  cfg_dir="$(mktemp -d)"
  check_out="$(env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN -u ANTHROPIC_BASE_URL \
    CLAUDE_CONFIG_DIR="$cfg_dir" CLAUDE_CODE_OAUTH_TOKEN="$token" \
    claude -p --model haiku --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence \
    "Reply with the single word OK" </dev/null 2>&1)" && check_ok=1 || check_ok=0
  rm -rf "$cfg_dir"
  if [[ "$check_ok" == 0 ]] && grep -qiE 'oauth|invalid|401|403|authenticat|unauthori' <<<"$check_out"; then
    echo "Claude rejected this token (it may be cut off or revoked). Nothing was saved; run this again."
    exit 1
  elif [[ "$check_ok" == 0 ]]; then
    echo "Couldn't check the token right now (no answer from Claude); saving it anyway."
  else
    echo "Claude accepted the token."
  fi

  tmp="$(mktemp)"
  T="$token" awk '
    /^CLAUDE_CODE_OAUTH_TOKEN=/ { print "CLAUDE_CODE_OAUTH_TOKEN=" ENVIRON["T"]; done = 1; next }
    { print }
    END { if (!done) print "CLAUDE_CODE_OAUTH_TOKEN=" ENVIRON["T"] }
  ' "$env_file" > "$tmp"
  cat "$tmp" > "$env_file"   # keeps .env's private permissions
  rm -f "$tmp"

  echo "Saved to .env. Check it with: .venv/bin/reelgen doctor"
}

main "$@"; exit
