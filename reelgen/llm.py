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
import fcntl
import inspect
import json
import os
import re
import shutil
import signal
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
# A session's StructuredOutput tool is not held to the schema while the model writes (the API backend's is): the CLI
# checks the answer afterwards and, on any mismatch, has the model write the whole answer again (measured 27 Nov:
# a null in a string field cost two more requests). Say the rules up front.
CC_SCHEMA_NOTE = ("When you call StructuredOutput, give every property its schema lists, each with its declared type "
                  "(never null unless the type allows it) and, for an enum, one of the listed values exactly.")
CC_TIMEOUT = 1800        # seconds for one Claude Code session call (big compose parts think for minutes)
_CC_DOWN: dict = {}      # process-wide: once the subscription hits a usage limit, stop trying sessions
# A session that prints nothing for this long is taken as stalled (a dropped connection left calls hanging for
# minutes), killed and asked once more. With --include-partial-messages a healthy call prints every token.
CC_IDLE = 300
# Hard ceiling per session call: a base plus max_tokens at a slow output rate (the median is ~170 tokens/s).
CC_CEILING_BASE, CC_CEILING_RATE = 180, 40
MAX_CONCURRENT = 16      # model calls in flight per process (config `llm_max_concurrent`; 0 = no limit)
PRIORITIES = ("critical", "background")


class _Limiter:
    """A process-wide cap on model calls in flight. Critical-path calls take a free slot before any waiting
    background call. It does not coordinate separate processes (each studio worker has its own)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self.active = 0
        self.waiting = {p: 0 for p in PRIORITIES}

    def acquire(self, limit: int, priority: str) -> float:
        """Wait for a slot; returns the seconds waited."""
        t0 = time.monotonic()
        with self._cond:
            self.waiting[priority] += 1
            try:
                while limit > 0 and (self.active >= limit or (priority != "critical" and self.waiting["critical"])):
                    self._cond.wait()
                self.active += 1
            finally:
                self.waiting[priority] -= 1
                self._cond.notify_all()      # a background call may be next once no critical one waits
        return time.monotonic() - t0

    def release(self) -> None:
        with self._cond:
            self.active -= 1
            self._cond.notify_all()


LIMITER = _Limiter()

CACHE_MIN_CHARS = 4000   # about the smallest prefix the prompt cache keeps (1-2k tokens)


class CacheGate:
    """For a fan-out of calls that share one long `system` text (see `ask`). The first call through the gate goes
    at once; the others wait, holding no limiter slot, until that call's model starts answering. By then the shared
    prefix is in the prompt cache, so they read it instead of each writing its own copy (calls that start together
    all miss: nothing is cached yet). If the first call fails, or hasn't started after `timeout` seconds, the others
    go anyway."""

    def __init__(self, timeout: float = 180.0) -> None:
        self.timeout = timeout
        self._lock = threading.Lock()
        self._led = False
        self._open = threading.Event()

    def enter(self) -> bool:
        """True for the first caller (it leads and must call `open`); others block until it is open."""
        with self._lock:
            if not self._led:
                self._led = True
                return True
        self._open.wait(self.timeout)
        return False

    def open(self) -> None:
        self._open.set()


class LLMError(StageError):
    pass


class Stalled(LLMError):
    """A session printed nothing for too long or ran past its ceiling; it was killed."""


class SessionBlocked(LLMError):
    """The Claude subscription token can't be used right now: a usage limit, or the token expired / was rejected.
    In token_only mode the call waits for a new CLAUDE_CODE_OAUTH_TOKEN in .env instead of failing."""

NOTE_SECTION = ("\n\n## The creator's notes on the previous version\n\n{note}\n\n"
                "Make a new version that follows these notes; keep everything else that the rules above ask for.\n")
# with the previous version in the prompt, "keep everything else" can mean keeping what it already says
PREVIOUS_SECTION = ("\n\n## The previous version\n\n```json\n{previous}\n```\n\n"
                    "## The creator's notes on it\n\n{note}\n\n"
                    "Make a new version that changes what these notes ask for and keeps everything else from the previous "
                    "version as it is (names, wording, choices), while still following every rule above. When the notes "
                    "change who or what appears somewhere (another character, a different prop or place), change those "
                    "ids too: keeping an old id the notes replace is not keeping the version.\n")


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
        cfg0 = getattr(self, "cfg", None) or {}
        if cfg0.get("drawing_variant"):   # a look drawn as a rich illustration swaps its drawing lines (decision 0055)
            from reelgen import look_drawing
            text = look_drawing.patch_prompt(cfg0, name, text)
        if "{{rules:" in text:   # the step's rules for this kind of reel, newest published rulebook (decision 0022)
            from reelgen import rulebook
            cfg = getattr(self, "cfg", None) or {}
            text = rulebook.expand(text, cfg.get("rulebook"), kind=cfg.get("reel_kind"), cfg=cfg)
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
    def _call_api(self, model, effort, schema, max_tokens, system, content, web=False, on_start=None):
        if self.client is None:
            raise LLMError("ANTHROPIC_API_KEY is not set (add it to .env)")
        try:
            return self._call_api_raw(model, effort, schema, max_tokens, system, content, web, on_start)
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

    def _call_api_raw(self, model, effort, schema, max_tokens, system, content, web=False, on_start=None):
        kwargs: dict[str, Any] = dict(
            model=model, max_tokens=max_tokens,
            messages=[{"role": "user", "content": content}],
        )
        if system:
            # a long system prompt is the text calls share (see `ask`): mark it for the prompt cache
            kwargs["system"] = ([{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
                                if len(system) >= CACHE_MIN_CHARS else system)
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
            if on_start:
                on_start()
            msg = stream.get_final_message()
        usage = None
        try:
            usage = msg.usage.model_dump()
        except Exception:
            pass
        return {"text": "".join(b.text for b in msg.content if b.type == "text"), "stop_reason": msg.stop_reason,
                "stop_details": getattr(msg, "stop_details", None), "usage": usage,
                "served_by": getattr(msg, "model", None), "request_id": getattr(msg, "_request_id", None)}

    def _call_cc(self, model, effort, schema, max_tokens, system, content, web=False, on_start=None):
        """One headless Claude Code session call (see the module docstring). Raises LLMError on any failure.
        `on_start` is called once the model starts answering (the prompt is read, so its cache entry exists)."""
        exe = shutil.which(self.cfg.get("claude_cli", "claude"))
        if not exe:
            raise LLMError("the claude CLI is not installed (npm i -g @anthropic-ai/claude-code)")
        args = cc_args(exe, model, effort, schema, system, web)
        env = cc_env(os.environ)
        tok = _dotenv_token()
        if tok:                                     # .env wins over a token inherited from a parent Claude app
            env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
        elif mode(self.cfg) == "claude_code_only":
            raise LLMError("no CLAUDE_CODE_OAUTH_TOKEN in .env")
        line = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
        idle, ceiling = cc_limits(self.cfg, max_tokens, web)
        own_config = bool(env.get("CLAUDE_CODE_OAUTH_TOKEN")) and self.cfg.get("claude_config_dir", "pool") != "inherit"
        cfg_dir = CONFIG_POOL.take(CC_CONFIG_POOL) if own_config else None
        if cfg_dir:
            env["CLAUDE_CONFIG_DIR"] = str(cfg_dir)
        t0 = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="reelgen-cc-") as cwd:   # empty dir: no project CLAUDE.md
                events, stderr, code, killed = _run_cli(args, line + "\n", cwd, env, idle=idle, ceiling=ceiling,
                                                        on_start=on_start)
        finally:
            if cfg_dir:
                CONFIG_POOL.give(cfg_dir)
        stats = cc_stats(events, model)
        stats["wall_s"] = round(time.monotonic() - t0, 2)
        result = next((ev for ev in reversed(events) if ev.get("type") == "result"), None)
        if killed:
            raise _with_stats(Stalled(f"the Claude Code session stalled ({killed}) and was stopped"), stats)
        if result is None:
            tail = (stderr or "").strip()[-300:] or json.dumps(events[-1:], ensure_ascii=False)[-300:]
            if _BLOCKED.search(tail):
                raise SessionBlocked(f"the Claude subscription token can't be used: {tail}")
            raise _with_stats(LLMError(f"the Claude Code session failed (exit {code}): {tail}"), stats)
        if result.get("is_error") or result.get("subtype") != "success":
            msg = str(result.get("result") or result.get("subtype") or "error")[:300]
            if _BLOCKED.search(msg):
                _CC_DOWN["reason"] = msg
                _CC_DOWN["token"] = _dotenv_token()
                raise SessionBlocked(f"the Claude subscription token can't be used: {msg}")
            raise _with_stats(LLMError(f"the Claude Code session returned an error: {msg}"), stats)
        if schema and result.get("structured_output") is not None:
            text = json.dumps(result["structured_output"], ensure_ascii=False)
        else:
            text = str(result.get("result") or "")
        return {"text": text, "stop_reason": "end_turn", "stop_details": None, "usage": result.get("usage"),
                "served_by": stats.get("served_by") or model, "request_id": result.get("session_id"),
                "list_cost_usd": result.get("total_cost_usd"), "cc": stats}

    def _call(self, model, effort, schema, max_tokens, system, content, rec, gate: CacheGate | None = None):
        """Try the configured backends in order; record which one answered in rec["backend"]. Every attempt holds
        a slot of the process-wide limiter while it runs (not while it waits to retry); the wait is logged. With a
        `gate`, a follower first waits for the leading call to start answering (logged as cache_wait_s)."""
        if gate is None:
            return self._call_backends(model, effort, schema, max_tokens, system, content, rec, None)
        t0 = time.monotonic()
        lead = gate.enter()
        if not lead:
            rec["cache_wait_s"] = round(time.monotonic() - t0, 2)
            return self._call_backends(model, effort, schema, max_tokens, system, content, rec, None)
        rec["cache_lead"] = True
        try:
            return self._call_backends(model, effort, schema, max_tokens, system, content, rec, gate.open)
        finally:
            gate.open()                              # failed or done: never keep the others waiting

    def _call_backends(self, model, effort, schema, max_tokens, system, content, rec, on_start):
        errors = []
        if _CC_DOWN and _dotenv_token() and _dotenv_token() != _CC_DOWN.get("token"):
            _CC_DOWN.clear()                         # a new token arrived: sessions are worth trying again
        only_sessions = self.backends == ["claude_code"]
        priority = rec.get("priority") or self.cfg.get("llm_priority") or "background"
        if priority not in PRIORITIES:
            raise LLMError(f"unknown call priority {priority!r}; use one of: {', '.join(PRIORITIES)}")
        limit = int(self.cfg.get("llm_max_concurrent", MAX_CONCURRENT) or 0)
        rec["priority"] = priority
        for b in self.backends:
            if b == "claude_code" and _CC_DOWN and not only_sessions:
                errors.append(f"claude_code skipped: {_CC_DOWN['reason'][:120]}")
                continue
            net_tries = stall_tries = 0
            waits = tuple(self.cfg.get("llm_net_retry_waits") or NET_RETRY_WAITS)
            while True:
                try:
                    waited = LIMITER.acquire(limit, priority)
                    rec["queue_s"] = round(rec.get("queue_s", 0) + waited, 2)
                    try:
                        fn = self._call_cc if b == "claude_code" else self._call_api
                        kw = {"on_start": on_start} if on_start else {}
                        out = fn(model, effort, schema, max_tokens, system, content, web=bool(rec.get("web")), **kw)
                    finally:
                        LIMITER.release()
                    if b == "claude_code" and (_CC_DOWN or WAIT_FILE.exists()):
                        _resumed("Claude is available again")
                    rec["backend"] = b
                    if out.get("cc"):
                        rec["cc"] = out["cc"]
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
                    if getattr(e, "cc", None):
                        rec["cc"] = e.cc
                    if isinstance(e, Stalled) and stall_tries < 1:
                        stall_tries += 1             # a hung session: kill it and ask once more, at once
                        rec["stall_retries"] = rec.get("stall_retries", 0) + 1
                        print(f"LLM call stalled, retrying once: {e}", flush=True)
                        continue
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
            retries: int = 1, note: str | None = None, previous: Any = None, web: bool = False,
            priority: str | None = None, cache_gate: CacheGate | None = None, shared: str | None = None) -> Any:
        """`note`: the creator's feedback on the previous version of this output (from the studio's "redo with a
        note"); it is appended to the prompt as its own section. `previous`: that version (JSON-able), shown with the
        note so Claude changes only what the note asks. `web`: the model may search and read the web while answering
        (research steps only; every other call sees exactly our prompt and nothing else). `priority`: "critical"
        (on the run's critical path: takes a free slot first) or "background"; default config `llm_priority`, else
        background.

        Prompt cache: a cache entry covers the request up to the end of the system prompt, so text shared by many
        calls belongs in `system` (byte-identical in each) and the per-call text in the prompt. Calls that start
        together all miss; give every call of a fan-out the same `cache_gate` (a CacheGate) and the first one
        writes the entry while the rest wait for it to start answering, then read it. `shared`: the start of this
        call's rendered prompt that every call of the fan-out has word for word; it is sent as system text (after the
        usual system line) and the rest as the message, so the model reads the same words and the cache can hold
        the shared part. Ignored when the prompt does not start with it."""
        model = model or self.cfg["model_default"]
        if self.cfg.get("drawing_variant"):   # a rich look's drawings: its reference frames and more room (0055)
            from reelgen import look_drawing
            effort, max_tokens = look_drawing.call_overrides(self.cfg, name, effort, max_tokens)
            images = [*look_drawing.ref_images(self.cfg, name), *(images or [])]
        base_prompt = self.render_prompt(name, variables)
        if shared and base_prompt.startswith(shared) and len(base_prompt) > len(shared):
            system = (system or CC_SYSTEM) + "\n\n" + shared.rstrip()
            base_prompt = base_prompt[len(shared):].lstrip("\n")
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
                stop_reason=None, usage=None, request_id=None, seconds=None, error=None, priority=priority)
            content = [*image_blocks, {"type": "text", "text": prompt}]
            try:
                gate = {"gate": cache_gate} if cache_gate is not None and attempt == 0 else {}
                msg = self._call(model, effort, schema, max_tokens, system, content, rec, **gate)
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

# Never in a session's environment: any of these would move the call off the subscription token (in -p mode an
# API key wins over the token and bills the API) or to another provider.
CC_ENV_DROP = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
# Set in every session's environment: no small-model call to name a terminal window nobody sees; and the CLI's
# file watchers poll instead of registering macOS FSEvents streams. Measured 27 Nov: each start registers several
# streams with fseventsd, the registration blocks the CLI until fseventsd answers, and with fseventsd busy (it sat
# at 100% CPU on this machine) a burst of 16 calls waited a median 45 s before sending its request (28: 58 s,
# max 96 s). Polling the few config files a short session watches costs nothing.
CC_ENV_SET = {"CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1", "CHOKIDAR_USEPOLLING": "1"}
# Each session gets a config folder of its own (CLAUDE_CONFIG_DIR) from a small reused pool, when it signs in with
# a token from the environment: no user skills, plugins or settings to watch and load, and no shared ~/.claude.json
# for many processes to rewrite at once. A session on the CLI's own login keeps ~/.claude (the login lives there).
CC_CONFIG_POOL = ROOT / "work" / ".claude-cli"


class _ConfigPool:
    """Config folders `slot-<n>` for sessions: one session at a time per folder, across processes too (a file lock
    claims a slot), reused from call to call so the pool stays as big as the most sessions ever run at once."""

    def __init__(self) -> None:
        self._held: dict[str, Any] = {}
        self._lock = threading.Lock()

    def take(self, base: Path) -> Path:
        base.mkdir(parents=True, exist_ok=True)
        n = 0
        while True:
            d = base / f"slot-{n}"
            with self._lock:
                if str(d) not in self._held:
                    f = open(base / f"slot-{n}.lock", "a")
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except OSError:
                        f.close()           # another process has it
                    else:
                        self._held[str(d)] = f
                        d.mkdir(exist_ok=True)
                        return d
            n += 1

    def give(self, d: Path) -> None:
        with self._lock:
            f = self._held.pop(str(d), None)
        if f:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()


CONFIG_POOL = _ConfigPool()


def cc_args(exe: str, model: str, effort: str | None, schema: dict | None, system: str | None, web: bool) -> list[str]:
    """The `claude -p` command line. --include-partial-messages makes a live call print as it goes (the stall
    watchdog's heartbeat); --strict-mcp-config skips looking for MCP servers. Neither changes the answer."""
    sysprompt = system or CC_SYSTEM
    if schema:
        sysprompt += "\n\n" + CC_SCHEMA_NOTE
    args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--model", model, "--tools", WEB_TOOLS if web else "",
            "--system-prompt", sysprompt, "--no-session-persistence", "--setting-sources", "",
            "--strict-mcp-config"]
    if web:
        args += ["--allowedTools", WEB_TOOLS]
    if effort:
        args += ["--effort", effort]
    if schema:
        args += ["--json-schema", json.dumps(schema)]
    return args


def cc_env(base: dict) -> dict:
    env = {k: v for k, v in base.items() if k not in CC_ENV_DROP}
    env.update(CC_ENV_SET)
    return env


def cc_limits(cfg: dict, max_tokens: int, web: bool) -> tuple[float, float]:
    """(idle, ceiling) seconds for one session call. Research calls search the web for minutes on a small
    max_tokens, so only the overall timeout bounds them."""
    overall = float(cfg.get("claude_cli_timeout", CC_TIMEOUT))
    idle = float(cfg.get("llm_idle_timeout", CC_IDLE))
    if web:
        return idle, overall
    scaled = float(cfg.get("llm_ceiling_base", CC_CEILING_BASE)) + max_tokens / float(cfg.get("llm_ceiling_rate",
                                                                                              CC_CEILING_RATE))
    return idle, min(overall, scaled)


def _with_stats(err: LLMError, stats: dict) -> LLMError:
    err.cc = stats
    return err


def _kill(proc: subprocess.Popen, sig: int = signal.SIGKILL) -> None:
    try:
        os.killpg(proc.pid, sig)                # the CLI's own children too (it runs in its own session)
    except (ProcessLookupError, PermissionError):
        try:
            proc.send_signal(sig)
        except ProcessLookupError:
            pass


def _run_cli(args: list[str], stdin: str, cwd: str, env: dict, *, idle: float, ceiling: float,
             on_start: Callable[[], None] | None = None) -> tuple[list[dict], str, int | None, str | None]:
    """Run the CLI, reading its stream-json events as they come. Returns (events, stderr, exit code, why it was
    killed or None). Partial-message chunks only feed the heartbeat; they are not kept. Retry notices
    (system/api_retry) are kept but are not progress, so a session stuck retrying a dead connection still stalls."""
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            cwd=cwd, env=env, start_new_session=True)
    events: list[dict] = []
    err_chunks: list[str] = []
    last = [time.monotonic()]
    done = threading.Event()
    started = [False]

    def read_out() -> None:
        for ln in proc.stdout:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "stream_event":
                last[0] = time.monotonic()
                sev = ev.get("event") or {}
                if sev.get("type") == "message_start":     # one per model request: keep the count, drop the chunks
                    events.append({"type": "_turn_start"})
                    if on_start and not started[0]:
                        started[0] = True
                        try:
                            on_start()
                        except Exception:  # noqa: BLE001 - a caller's hook must not break the call
                            pass
                elif sev.get("type") == "message_delta":   # the request's final output tokens
                    events.append({"type": "_turn_end", "usage": sev.get("usage") or {}})
                continue
            if not (ev.get("type") == "system" and ev.get("subtype") == "api_retry"):
                last[0] = time.monotonic()
            events.append(ev)
            if ev.get("type") == "result":
                done.set()

    def read_err() -> None:
        err_chunks.append(proc.stderr.read())

    readers = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
    for t in readers:
        t.start()
    try:
        proc.stdin.write(stdin)
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass                                        # it exited early; its stderr says why
    t0 = time.monotonic()
    killed = None
    while True:
        try:
            proc.wait(timeout=0.25 if done.is_set() else 1.0)
            break
        except subprocess.TimeoutExpired:
            pass
        if done.is_set():
            # the answer is in: the CLI's own shutdown (language servers, telemetry flush) takes ~1-2 s more and
            # nothing of it is ours (sessions aren't saved). Ask it to stop (SIGTERM lets it finish a config write),
            # then make sure.
            _kill(proc, signal.SIGTERM)
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                _kill(proc)
                proc.wait()
            break
        now = time.monotonic()
        if now - last[0] > idle:
            killed = f"no output for {now - last[0]:.0f} s"
        elif now - t0 > ceiling:
            killed = f"still running after {ceiling:.0f} s"
        if killed:
            _kill(proc)
            proc.wait()
            break
    for t in readers:
        t.join(timeout=5)
    return events, "".join(err_chunks), proc.returncode, killed


def cc_stats(events: list[dict], model: str) -> dict:
    """What the session did, for the call's log: turns (each model request with its output tokens and blocks),
    StructuredOutput errors fed back to the model, the result's subtype and timings. A schema answer that took two
    turns shows here as two StructuredOutput blocks or a tool error between them."""
    turns: dict[str, dict] = {}
    tool_errors: list[str] = []
    retries = 0
    for ev in events:
        t = ev.get("type")
        if t == "system" and ev.get("subtype") == "api_retry":
            retries += 1
        elif t == "assistant":
            msg = ev.get("message") or {}
            mid = msg.get("id") or f"m{len(turns)}"
            turn = turns.setdefault(mid, {"blocks": []})
            for b in msg.get("content") or []:
                kind = b.get("type")
                if kind == "tool_use":
                    kind = f"tool_use:{b.get('name')}"
                elif kind == "text":
                    kind = f"text:{len(b.get('text') or '')}"
                turn["blocks"].append(kind)
        elif t == "user":
            for b in (ev.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    c = b.get("content")
                    if isinstance(c, list):
                        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                    tool_errors.append(str(c)[:600])
    result = next((ev for ev in reversed(events) if ev.get("type") == "result"), {})
    mu = result.get("modelUsage") or {}
    # modelUsage also lists side calls (a title, a summary): the model we asked for answered, when it is there
    served = model if model in mu else (max(mu, key=lambda m: (mu[m] or {}).get("outputTokens", 0)) if mu else None)
    # output tokens of each model request, from the stream's message_delta (the assistant events carry a partial count)
    request_out = [(e.get("usage") or {}).get("output_tokens") for e in events if e.get("type") == "_turn_end"]
    stats = {"num_turns": result.get("num_turns"), "subtype": result.get("subtype"),
             "terminal_reason": result.get("terminal_reason"),
             "requests": sum(1 for e in events if e.get("type") == "_turn_start"), "request_out_tokens": request_out,
             "turns": list(turns.values()), "tool_errors": tool_errors, "api_retries": retries,
             "duration_ms": result.get("duration_ms"), "duration_api_ms": result.get("duration_api_ms"),
             "ttft_ms": result.get("ttft_ms"), "time_to_request_ms": result.get("time_to_request_ms"),
             "models": {m: (u or {}).get("outputTokens") for m, u in mu.items()}, "served_by": served}
    return {k: v for k, v in stats.items() if v not in (None, [], {})}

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
