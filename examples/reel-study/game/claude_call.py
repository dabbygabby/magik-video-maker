"""One headless Claude call: blocks of text and images in, one JSON object (checked against a schema) out.

Runs the Claude Code CLI with no tools, no project notes and no session, in an empty folder, exactly as the main
ReelGen project does. The subscription token is read from the first .env found above this file; it is never printed.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

MODEL = "claude-opus-5-5"
SYSTEM = ("You are a careful, literal analyst in a prediction game about short videos. "
          "Answer only with the JSON object the schema asks for.")
TIMEOUT = 900
DROP_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
            "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")


class CallError(Exception):
    pass


def _oauth_token() -> str | None:
    here = Path(__file__).resolve().parent
    for d in [here, *here.parents]:
        env = d / ".env"
        if env.is_file():
            for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, sep, v = line.partition("=")
                if sep and k.strip() == "CLAUDE_CODE_OAUTH_TOKEN":
                    return v.strip().strip("'\"") or None
            return None
    return None


def _content(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        if b.get("type") == "image":
            p = Path(b["path"])
            media = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            out.append({"type": "image", "source": {
                "type": "base64", "media_type": media,
                "data": base64.b64encode(p.read_bytes()).decode("ascii")}})
        else:
            out.append({"type": "text", "text": b["text"]})
    return out


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in DROP_ENV}
    token = _oauth_token()
    if token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


def _json_from_text(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise CallError("the answer holds no JSON object: " + text[-300:])
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise CallError(f"the answer is not valid JSON ({exc}): " + text[-300:]) from exc


def ask(blocks: list[dict], schema: dict, model: str = MODEL, timeout: int = TIMEOUT) -> dict:
    claude = shutil.which("claude")
    if not claude:
        raise CallError("the claude command is not installed")
    cmd = [claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--model", model, "--tools", "", "--system-prompt", SYSTEM, "--no-session-persistence",
           "--setting-sources", "", "--json-schema", json.dumps(schema)]
    line = json.dumps({"type": "user", "message": {"role": "user", "content": _content(blocks)}}) + "\n"
    started = time.time()
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = subprocess.run(cmd, input=line, capture_output=True, text=True, timeout=timeout,
                                  cwd=cwd, env=_env())
        except subprocess.TimeoutExpired as exc:
            raise CallError(f"the call timed out after {timeout} s") from exc
    result = None
    for raw in proc.stdout.splitlines():
        try:
            ev = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "result":
            result = ev
    if result is None:
        tail = (proc.stderr or proc.stdout or "")[-300:]
        raise CallError("no result from the claude command: " + tail)
    if result.get("is_error") or result.get("subtype") != "success":
        raise CallError(f"the call failed ({result.get('subtype')}): " + str(result.get("result", ""))[-300:])
    if result.get("structured_output") is not None:
        data = result["structured_output"]
    else:
        data = _json_from_text(str(result.get("result", "")))
    usage_by_model = result.get("modelUsage") or {}
    spent = {k: float((v or {}).get("costUSD") or 0.0) for k, v in usage_by_model.items()}
    # the CLI can add a small side call on another model (it was listed first, so every saved call before 21 Nov
    # 2026 says claude-haiku-5-5 although Opus did the work, as the costs show); report the model that did the work
    main = max(spent, key=spent.get) if spent else model
    return {"data": data, "seconds": round(time.time() - started, 2), "model": main,
            "models": {k: round(v, 6) for k, v in spent.items()},
            "cost_usd": result.get("total_cost_usd") or 0.0, "usage": result.get("usage")}
