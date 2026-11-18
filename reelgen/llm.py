"""Thin Anthropic wrapper shared by all LLM stages: prompt templates, JSON schema output,
validation retries, refusal fallback, and a log file per attempt."""
from __future__ import annotations

import base64
import inspect
import json
import os
import re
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


class LLMError(StageError):
    pass


class LLM:
    def __init__(self, cfg: dict, log_dir: Path):
        load_env()
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise LLMError("ANTHROPIC_API_KEY is not set (add it to .env)")
        self.cfg = cfg
        self.log_dir = Path(log_dir)
        self.client = anthropic.Anthropic(max_retries=4)

    # ---- prompts -----------------------------------------------------------
    def render_prompt(self, name: str, variables: dict) -> str:
        p = ROOT / "prompts" / f"{name}.md"
        if not p.exists():
            raise LLMError(f"prompt file not found: {p}")
        text = p.read_text()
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
    def _call(self, model, effort, schema, max_tokens, system, content):
        kwargs: dict[str, Any] = dict(
            model=model, max_tokens=max_tokens,
            messages=[{"role": "user", "content": content}],
        )
        if system:
            kwargs["system"] = system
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
            return stream.get_final_message()

    def ask(self, name: str, variables: dict, *, schema: dict | None = None, model: str | None = None,
            effort: str | None = None, max_tokens: int = 16000, images: list[Path] | None = None,
            system: str | None = None, validate: Callable[[Any], None] | None = None,
            retries: int = 1) -> Any:
        model = model or self.cfg["model_default"]
        base_prompt = self.render_prompt(name, variables)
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
                images=[str(i) for i in images or []], schema=schema, response_text=None,
                stop_reason=None, usage=None, request_id=None, seconds=None, error=None)
            content = [*image_blocks, {"type": "text", "text": prompt}]
            try:
                msg = self._call(model, effort, schema, max_tokens, system, content)
            except anthropic.AuthenticationError as e:
                err = LLMError("ANTHROPIC_API_KEY was rejected")
            except anthropic.NotFoundError as e:
                err = LLMError(f"model {model} not found")
            except anthropic.RateLimitError as e:
                err = LLMError("rate limited by the Anthropic API — try again shortly")
            except anthropic.APIStatusError as e:
                err = LLMError(f"Anthropic API error {e.status_code}: {getattr(e, 'message', e)}")
            except anthropic.APIConnectionError as e:
                err = LLMError("can't reach the Anthropic API")
            else:
                err = None
            if err is not None:
                rec.update(seconds=round(time.time() - t0, 2), error=str(err))
                self._log(name, **rec)
                raise err

            text = "".join(b.text for b in msg.content if b.type == "text")
            usage = None
            try:
                usage = msg.usage.model_dump()
            except Exception:
                pass
            rec.update(served_by=getattr(msg, "model", None), response_text=text,
                       stop_reason=msg.stop_reason, usage=usage,
                       request_id=getattr(msg, "_request_id", None),
                       seconds=round(time.time() - t0, 2))

            if msg.stop_reason == "refusal":
                sd = getattr(msg, "stop_details", None)
                category = getattr(sd, "category", None) or (sd.get("category") if isinstance(sd, dict) else None) or "unknown"
                expl = getattr(sd, "explanation", None) or (sd.get("explanation") if isinstance(sd, dict) else None) or ""
                e = LLMError(f"the model declined ({category}): {expl}")
                rec["error"] = str(e)
                self._log(name, **rec)
                raise e
            if msg.stop_reason == "max_tokens":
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
