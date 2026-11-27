"""Thin Claude wrapper shared by all LLM stages: prompt templates, JSON schema output, validation retries, refusal
fallback, and a log file per attempt.

Two backends (config `llm_backend`):
- `api`: the Anthropic Messages API with ANTHROPIC_API_KEY (billed per token).
- `claude_code`: a headless Claude Code session (`claude -p`) authenticated with the long-lived subscription token
  from `claude setup-token` (CLAUDE_CODE_OAUTH_TOKEN), or the CLI's own login. The prompt, images and JSON schema go
  in through stream-json; tools, settings, hooks and CLAUDE.md are off, so the model sees exactly our prompt.
- `auto` (default): a Claude Code session first, the API when a session call fails (a usage limit, the CLI missing).
"""
from __future__ import annotations

import base64
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import anthropic

from reelgen.config import ROOT, load_env
from reelgen.job import StageError

BETA_FALLBACK = "server-side-fallback-2026-07-01"
_LOG_LOCK = threading.Lock()
_VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

RETRY_ECHO_MAX = 60000   # chars of a rejected answer echoed back on the retry
# A dropped connection or a busy server is worth waiting out on the same backend (26 Nov: three drawings of one Sets
# and props run died together on "Connection dropped (ECONNRESET)"). Only these errors are retried; a real error
# (a refusal, a bad request, a timeout of a long call) still fails at once. Seconds to wait before each retry:
NET_RETRY_WAITS = (10, 30, 60)
_TRANSIENT = re.compile(r"ECONNRESET|ECONNREFUSED|ETIMEDOUT|EPIPE|EAI_AGAIN|Connection dropped|connection (?:error|reset|"
                        r"closed|refused|aborted)|socket hang up|network error|fetch failed|overloaded|"
                        r"internal server error|bad gateway|service unavailable|\b(?:500|502|503|504|529)\b", re.I)


def transient(err: Exception | str) -> bool:
    """Whether an LLM failure is a passing network or server trouble that a wait and a retry can fix."""
    return bool(_TRANSIENT.search(str(err)))
CC_SYSTEM = ("You are a careful expert assistant inside an automated video pipeline. Follow the instructions in the "
             "user message exactly and answer with the requested output only.")
CC_TIMEOUT = 1800        # seconds for one Claude Code session call (big compose parts think for minutes)
_CC_DOWN: dict = {}      # process-wide: once the subscription hits a usage limit, stop trying sessions


class LLMError(StageError):
    pass


class SessionBlocked(LLMError):
    """The Claude subscription token can't be used right now: a usage limit, or the token expired / was rejected.
    In token_only mode the call waits for a new CLAUDE_CODE_OAUTH_TOKEN in .env instead of failing."""

NOTE_SECTION = ("\n\n## The creator's notes on the previous version\n\n{note}\n\n"
                "Make a new version that follows these notes; keep everything else that the rules above ask for.\n")
# with the previous version in the prompt, "keep everything else" can mean keeping what it already says
PREVIOUS_SECTION = ("\n\n## The previous version\n\n```json\n{previous}\n```\n\n"
                    "## The creator's notes on it\n\n{note}\n\n"
                    "Make a new version that changes what these notes ask for and keeps everything else from the previous "
                    "version as it is (names, wording, choices), while still following every rule above.\n")


def main_model(model_usage: Any, requested: str) -> str:
    """The model that wrote the answer: the modelUsage entry with the most output tokens (the CLI also lists small
    helper models it used for housekeeping). Falls back to the requested model when there are no counts."""
    best, best_n = None, 0
    if isinstance(model_usage, dict):
        for name, u in model_usage.items():
            if not isinstance(u, dict):
                continue
            n = u.get("outputTokens", u.get("output_tokens", 0))
            if isinstance(n, (int, float)) and n > best_n:
                best, best_n = name, n
    return best or requested


class LLM:
    def __init__(self, cfg: dict, log_dir: Path):
        load_env()
        self.cfg = cfg
        self.log_dir = Path(log_dir)
        self.backends = backends(cfg)
        if not self.backends:
            raise LLMError("no Claude backend available: set ANTHROPIC_API_KEY, or CLAUDE_CODE_OAUTH_TOKEN (from "
                           "`claude setup-token`) with the claude CLI installed, in .env")
        # token-only mode never builds an API client, so no call can reach the API with the key
        self.client = (anthropic.Anthropic(max_retries=4)
                       if "api" in self.backends and os.environ.get("ANTHROPIC_API_KEY") else None)

    # ---- prompts -----------------------------------------------------------
    def render_prompt(self, name: str, variables: dict) -> str:
        p = ROOT / "prompts" / f"{name}.md"
        if not p.exists():
            raise LLMError(f"prompt file not found: {p}")
        text = p.read_text()
        if "{{rules:" in text:   # the step's rules for this kind of reel, newest published rulebook (decision 0022)
            from reelgen import rulebook
            cfg = getattr(self, "cfg", None) or {}
            text = rulebook.expand(text, cfg.get("rulebook"), kind=cfg.get("reel_kind"))
        for k, v in variables.items():
            val = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2)
            text = text.replace("{{" + k + "}}", val)
        missing = sorted(set(_VAR.findall(text)))
        if missing:
            raise LLMError(f"prompt {name!r} has unfilled variables: {', '.join(missing)}")
        return text

    # ---- logging -----------------------------------------------------------
    def _log(self, name: str, **fields: Any) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"name": name, **fields}, ensure_ascii=False, indent=2, default=str)
        with _LOG_LOCK:
            seq = len(list(self.log_dir.glob("*.json"))) + 1
            while True:
                path = self.log_dir / f"{seq:03d}_{name}.json"
                try:
                    f = open(path, "x")
                except FileExistsError:
                    seq += 1
                    continue
                with f:
                    f.write(payload)
                break

    # ---- request -----------------------------------------------------------
    def _call_api(self, model, effort, schema, max_tokens, system, content, web=False):
        if self.client is None:
            raise LLMError("ANTHROPIC_API_KEY is not set (add it to .env)")
        try:
            return self._call_api_raw(model, effort, schema, max_tokens, system, content, web)
        except anthropic.AuthenticationError:
            raise LLMError("ANTHROPIC_API_KEY was rejected")
        except anthropic.NotFoundError:
            raise LLMError(f"model {model} not found")
        except anthropic.RateLimitError:
            raise LLMError("rate limited by the Anthropic API — try again shortly")
        except anthropic.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {getattr(e, 'message', e)}")
        except anthropic.APIConnectionError:
            raise LLMError("can't reach the Anthropic API")

    def _call_api_raw(self, model, effort, schema, max_tokens, system, content, web=False):
        kwargs: dict[str, Any] = dict(
            model=model, max_tokens=max_tokens,
            messages=[{"role": "user", "content": content}],
        )
        if system:
            kwargs["system"] = system
        if web:
            kwargs["tools"] = [{"type": WEB_SEARCH_TOOL, "name": "web_search",
                                "max_uses": int(self.cfg.get("research_max_searches", 8))}]
        oc: dict[str, Any] = {}
        if effort:
            oc["effort"] = effort
        if schema:
            oc["format"] = {"type": "json_schema", "schema": schema}
        if oc:
            kwargs["output_config"] = oc
        if self.cfg.get("llm_fallbacks") == "default" and "haiku" not in model.lower():
            stream_fn = self.client.beta.messages.stream
            kwargs["betas"] = [BETA_FALLBACK]
            if "fallbacks" in inspect.signature(stream_fn).parameters:
                kwargs["fallbacks"] = "default"
            else:
                kwargs["extra_body"] = {"fallbacks": "default"}
        else:
            stream_fn = self.client.messages.stream
        with stream_fn(**kwargs) as stream:
            msg = stream.get_final_message()
        usage = None
        try:
            usage = msg.usage.model_dump()
        except Exception:
            pass
        return {"text": "".join(b.text for b in msg.content if b.type == "text"), "stop_reason": msg.stop_reason,
                "stop_details": getattr(msg, "stop_details", None), "usage": usage,
                "served_by": getattr(msg, "model", None), "request_id": getattr(msg, "_request_id", None)}

    def _call_cc(self, model, effort, schema, max_tokens, system, content, web=False):
        """One headless Claude Code session call (see the module docstring). Raises LLMError on any failure."""
        exe = shutil.which(self.cfg.get("claude_cli", "claude"))
        if not exe:
            raise LLMError("the claude CLI is not installed (npm i -g @anthropic-ai/claude-code)")
        args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--model", model, "--tools", WEB_TOOLS if web else "",
                "--system-prompt", system or CC_SYSTEM, "--no-session-persistence", "--setting-sources", ""]
        if web:
            args += ["--allowedTools", WEB_TOOLS]
        if effort:
            args += ["--effort", effort]
        if schema:
            args += ["--json-schema", json.dumps(schema)]
        env = dict(os.environ)
        for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
                  "CLAUDE_CODE_USE_VERTEX"):
            env.pop(k, None)                        # the session runs on the subscription token, nothing else
        tok = _dotenv_token()
        if tok:                                     # .env wins over a token inherited from a parent Claude app
            env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
        elif mode(self.cfg) == "claude_code_only":
            raise LLMError("no CLAUDE_CODE_OAUTH_TOKEN in .env")
        line = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
        with tempfile.TemporaryDirectory(prefix="reelgen-cc-") as cwd:   # empty dir: no project CLAUDE.md
            try:
                p = subprocess.run(args, input=line + "\n", capture_output=True, text=True, cwd=cwd, env=env,
                                   timeout=float(self.cfg.get("claude_cli_timeout", CC_TIMEOUT)))
            except subprocess.TimeoutExpired:
                raise LLMError("the Claude Code session timed out")
        result = None
        for ln in (p.stdout or "").splitlines():
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if ev.get("type") == "result":
                result = ev
        if result is None:
            tail = (p.stderr or p.stdout or "").strip()[-300:]
            if _BLOCKED.search(tail):
                raise SessionBlocked(f"the Claude subscription token can't be used: {tail}")
            raise LLMError(f"the Claude Code session failed (exit {p.returncode}): {tail}")
        if result.get("is_error") or result.get("subtype") != "success":
            msg = str(result.get("result") or result.get("subtype") or "error")[:300]
            if _BLOCKED.search(msg):
                _CC_DOWN["reason"] = msg
                _CC_DOWN["token"] = _dotenv_token()
                raise SessionBlocked(f"the Claude subscription token can't be used: {msg}")
            raise LLMError(f"the Claude Code session returned an error: {msg}")
        if schema and result.get("structured_output") is not None:
            text = json.dumps(result["structured_output"], ensure_ascii=False)
        else:
            text = str(result.get("result") or "")
        mu = result.get("modelUsage") or {}
        return {"text": text, "stop_reason": "end_turn", "stop_details": None, "usage": result.get("usage"),
                "served_by": main_model(mu, model), "request_id": result.get("session_id"),
                "list_cost_usd": result.get("total_cost_usd")}

    def _call(self, model, effort, schema, max_tokens, system, content, rec):
        """Try the configured backends in order; record which one answered in rec["backend"]."""
        errors = []
        if _CC_DOWN and _dotenv_token() and _dotenv_token() != _CC_DOWN.get("token"):
            _CC_DOWN.clear()                         # a new token arrived: sessions are worth trying again
        only_sessions = self.backends == ["claude_code"]
        for b in self.backends:
            if b == "claude_code" and _CC_DOWN and not only_sessions:
                errors.append(f"claude_code skipped: {_CC_DOWN['reason'][:120]}")
                continue
            net_tries = 0
            waits = tuple(self.cfg.get("llm_net_retry_waits") or NET_RETRY_WAITS)
            while True:
                try:
                    out = (self._call_cc if b == "claude_code" else self._call_api)(
                        model, effort, schema, max_tokens, system, content, web=bool(rec.get("web")))
                    if b == "claude_code" and (_CC_DOWN or WAIT_FILE.exists()):
                        _resumed("Claude is available again")
                    rec["backend"] = b
                    if errors:
                        rec["backend_errors"] = errors
                    return out
                except SessionBlocked as e:
                    errors.append(f"{b}: {e}")
                    if only_sessions:                # token_only: pause until a new token is in .env, then retry
                        wait_for_new_token(self.cfg, str(e))
                        continue
                    if b == self.backends[-1]:
                        rec["backend_errors"] = errors
                        raise
                    break
                except LLMError as e:
                    errors.append(f"{b}: {e}")
                    if transient(e) and net_tries < len(waits):
                        time.sleep(float(waits[net_tries]))     # a dropped connection: wait, then the same backend
                        net_tries += 1
                        rec["net_retries"] = rec.get("net_retries", 0) + 1
                        continue
                    if b == self.backends[-1]:
                        rec["backend_errors"] = errors
                        raise
                    break
        raise LLMError("; ".join(errors) or "no Claude backend available")

    def ask(self, name: str, variables: dict, *, schema: dict | None = None, model: str | None = None,
            effort: str | None = None, max_tokens: int = 16000, images: list[Path] | None = None,
            system: str | None = None, validate: Callable[[Any], None] | None = None,
            retries: int = 1, note: str | None = None, previous: Any = None, web: bool = False) -> Any:
        """`note`: the creator's feedback on the previous version of this output (from the studio's "redo with a
        note"); it is appended to the prompt as its own section. `previous`: that version (JSON-able), shown with the
        note so Claude changes only what the note asks. `web`: the model may search and read the web while answering
        (research steps only; every other call sees exactly our prompt and nothing else)."""
        model = model or self.cfg["model_default"]
        base_prompt = self.render_prompt(name, variables)
        if note and note.strip():
            base_prompt += (PREVIOUS_SECTION.format(previous=json.dumps(previous, ensure_ascii=False, indent=1),
                                                    note=note.strip()) if previous is not None
                            else NOTE_SECTION.format(note=note.strip()))
        image_blocks = []
        for img in images or []:
            img = Path(img)
            mt = "image/jpeg" if img.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            image_blocks.append({"type": "image", "source": {
                "type": "base64", "media_type": mt,
                "data": base64.b64encode(img.read_bytes()).decode()}})

        prompt = base_prompt
        last_err = ""
        for attempt in range(retries + 1):
            t0 = time.time()
            rec: dict[str, Any] = dict(
                attempt=attempt + 1, model=model, served_by=None, effort=effort,
                max_tokens=max_tokens, system=system, prompt=prompt,
                images=[str(i) for i in images or []], schema=schema, web=web, response_text=None,
                stop_reason=None, usage=None, request_id=None, seconds=None, error=None)
            content = [*image_blocks, {"type": "text", "text": prompt}]
            try:
                msg = self._call(model, effort, schema, max_tokens, system, content, rec)
            except LLMError as err:
                rec.update(seconds=round(time.time() - t0, 2), error=str(err))
                self._log(name, **rec)
                raise

            text = msg["text"]
            rec.update(served_by=msg["served_by"], response_text=text, stop_reason=msg["stop_reason"],
                       usage=msg["usage"], request_id=msg["request_id"], seconds=round(time.time() - t0, 2))
            if msg.get("list_cost_usd") is not None:
                rec["list_cost_usd"] = msg["list_cost_usd"]

            if msg["stop_reason"] == "refusal":
                sd = msg.get("stop_details")
                category = getattr(sd, "category", None) or (sd.get("category") if isinstance(sd, dict) else None) or "unknown"
                expl = getattr(sd, "explanation", None) or (sd.get("explanation") if isinstance(sd, dict) else None) or ""
                e = LLMError(f"the model declined ({category}): {expl}")
                rec["error"] = str(e)
                self._log(name, **rec)
                raise e
            if msg["stop_reason"] == "max_tokens":
                e = LLMError(f"response hit max_tokens ({max_tokens}) before finishing; raise max_tokens or shorten the input")
                rec["error"] = str(e)
                self._log(name, **rec)
                raise e

            if not schema:
                self._log(name, **rec)
                return text
            try:
                data = json.loads(text)
                if validate:
                    validate(data)
            except (ValueError, AssertionError) as ex:  # JSONDecodeError is a ValueError
                last_err = str(ex) or ex.__class__.__name__
                rec["error"] = last_err
                self._log(name, **rec)
                # Show the model its own answer, so a retry fixes the listed problems instead of starting over
                # (a from-scratch retry of a 5k-token plan fixed one problem and made eight new ones).
                prev = f"\n\nYour previous answer:\n{text}" if len(text) <= RETRY_ECHO_MAX else ""
                prompt = (base_prompt + prev + f"\n\nIt was rejected: {last_err}\nReturn the full corrected "
                          "output, changing only what these problems need.")
                continue
            self._log(name, **rec)
            return data
        raise LLMError(f"{name}: model output failed validation after {retries + 1} attempts: {last_err}")


WEB_TOOLS = "WebSearch,WebFetch"            # a research session may search and read pages, nothing else
WEB_SEARCH_TOOL = "web_search_20260209"     # the API's server-side web search (current models)

_BLOCKED = re.compile(r"usage limit|session limit|weekly limit|limit reached|hit your (?:\w+ )?limit|"
                      r"out of (?:extra )?usage|quota|resets? (?:at |in )?\d|"
                      r"oauth|invalid (?:api key|token)|token (?:has )?expired|not logged in|please run /login|"
                      r"authentication|unauthori[sz]ed|\b401\b|\b403\b", re.I)
WAIT_FILE = ROOT / "work" / "CLAUDE_TOKEN_WAITING.txt"
_WAIT_LOCK = threading.Lock()


def wait_for_new_token(cfg: dict, reason: str, poll: float = 15.0) -> None:
    """token_only mode: the subscription token hit its limit (or stopped working). Say so loudly, write
    work/CLAUDE_TOKEN_WAITING.txt, and block until CLAUDE_CODE_OAUTH_TOKEN in .env changes (all waiting calls
    resume together), or give up after `claude_token_wait` seconds."""
    old = _CC_DOWN.get("token") or _dotenv_token()
    limit = float(cfg.get("claude_token_wait", 6 * 3600))
    retry = float(cfg.get("claude_token_retry", 600))     # also retry the SAME token this often (a reset limit)
    since = _CC_DOWN.setdefault("since", time.time())
    with _WAIT_LOCK:
        if not WAIT_FILE.exists() and _dotenv_token() == old:
            msg = (f"⏸ Claude subscription limit reached or token rejected: {reason[:200]}\n"
                   f"  Waiting for a new CLAUDE_CODE_OAUTH_TOKEN in .env (checked every {poll:.0f} s) and retrying the "
                   f"current token every {retry / 60:.0f} min (a reset limit); the run continues by itself; gives up "
                   f"after {limit / 3600:.1f} h.")
            print(msg, flush=True)
            WAIT_FILE.parent.mkdir(parents=True, exist_ok=True)
            WAIT_FILE.write_text(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    t0 = time.time()
    while time.time() - since < limit:
        tok = _dotenv_token()
        if tok and tok != old:
            _resumed("new Claude token found in .env")
            return
        if time.time() - t0 >= retry:
            return                                    # let the caller try the same token again (the limit may have reset)
        time.sleep(poll)
    raise LLMError(f"gave up waiting for a new CLAUDE_CODE_OAUTH_TOKEN after {limit / 3600:.1f} h ({reason[:120]})")


def _resumed(why: str) -> None:
    with _WAIT_LOCK:
        if WAIT_FILE.exists():
            WAIT_FILE.unlink(missing_ok=True)
            print(f"▶ {why}; continuing", flush=True)
    _CC_DOWN.clear()


def _dotenv_token() -> str | None:
    try:
        from dotenv import dotenv_values
        return dotenv_values(ROOT / ".env").get("CLAUDE_CODE_OAUTH_TOKEN") or None
    except Exception:  # noqa: BLE001 - no .env / no python-dotenv: use the environment as is
        return None


# REELGEN_LLM_MODE in .env (wins over config `llm_backend`):
#   token_only     — only a Claude Code session on the long-lived token in .env; the API key is never used
#   token_then_api — a session first, the API key when a session fails
#   api_only       — only the API key
MODES = {"token_only": "claude_code_only", "token_then_api": "claude_code", "api_only": "api"}


def mode(cfg: dict) -> str:
    m = (os.environ.get("REELGEN_LLM_MODE") or "").strip().lower()
    if m:
        if m not in MODES:
            raise LLMError(f"REELGEN_LLM_MODE={m!r}; use one of: {', '.join(MODES)}")
        return MODES[m]
    return str(cfg.get("llm_backend", "auto")).lower()


def backends(cfg: dict) -> list[str]:
    """The backends to try, in order, from REELGEN_LLM_MODE / config `llm_backend` and what is available (callers load
    .env first)."""
    m = mode(cfg)
    if m == "claude_code_only":
        if not _dotenv_token():
            raise LLMError("REELGEN_LLM_MODE=token_only needs CLAUDE_CODE_OAUTH_TOKEN in .env (run `claude setup-token`)")
        if not shutil.which(cfg.get("claude_cli", "claude")):
            raise LLMError("REELGEN_LLM_MODE=token_only needs the claude CLI (npm i -g @anthropic-ai/claude-code)")
        return ["claude_code"]
    has_api = bool(os.environ.get("ANTHROPIC_API_KEY"))
    has_cc = bool(shutil.which(cfg.get("claude_cli", "claude"))) and (
        bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or _dotenv_token()) or m == "claude_code")
    if m == "api":
        return ["api"] if has_api else []
    if m == "claude_code":
        return ["claude_code"] + (["api"] if has_api and cfg.get("llm_api_fallback", True) else [])
    return (["claude_code"] if has_cc else []) + (["api"] if has_api else [])
