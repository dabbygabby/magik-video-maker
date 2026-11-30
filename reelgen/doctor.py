from __future__ import annotations

import importlib
import importlib.metadata as md
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from reelgen.config import ROOT, load_config, load_env
from reelgen.render import run_hyperframes

FONT_MAGICS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"wOF2", b"wOFF")


def rec(name: str, status: str, detail: str = "", hint: str = "") -> dict:
    return {"name": name, "status": status, "detail": detail, "hint": hint}


def _run(cmd: list[str], timeout: float = 30) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False).stdout


def _ver_tuple(s: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def check_python() -> list[dict]:
    v = sys.version_info
    s = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) >= (3, 11):
        return [rec("Python", "ok", s)]
    return [rec("Python", "fail", s, "install Python >= 3.11")]


def check_ffmpeg() -> list[dict]:
    if not shutil.which("ffmpeg"):
        return [rec("ffmpeg", "fail", "not on PATH", "brew install ffmpeg")]
    first = _run(["ffmpeg", "-version"]).splitlines()[0] if _run(["ffmpeg", "-version"]) else "?"
    filters = _run(["ffmpeg", "-hide_banner", "-filters"])
    encoders = _run(["ffmpeg", "-hide_banner", "-encoders"])
    missing = []
    if "loudnorm" not in filters:
        missing.append("loudnorm filter")
    if "libx264" not in encoders:
        missing.append("libx264 encoder")
    if " aac " not in encoders:
        missing.append("aac encoder")
    if missing:
        return [rec("ffmpeg", "fail", f"{first}; missing: {', '.join(missing)}", "install a full ffmpeg build (brew install ffmpeg)")]
    return [rec("ffmpeg", "ok", first)]


def check_ffprobe() -> list[dict]:
    if not shutil.which("ffprobe"):
        return [rec("ffprobe", "fail", "not on PATH", "brew install ffmpeg")]
    out = _run(["ffprobe", "-version"]).splitlines()
    return [rec("ffprobe", "ok", out[0] if out else "?")]


def check_node() -> list[dict]:
    if not shutil.which("node"):
        return [rec("Node.js", "fail", "not on PATH", "nvm install 22")]
    v = _run(["node", "-v"]).strip()
    if _ver_tuple(v)[:1] and _ver_tuple(v)[0] >= 22:
        return [rec("Node.js", "ok", v)]
    return [rec("Node.js", "fail", f"{v} (need >= 22)", "nvm install 22")]


def check_whisper(cfg: dict) -> list[dict]:
    rows = []
    try:
        importlib.import_module("faster_whisper")
    except Exception as e:
        return [rec("faster-whisper", "fail", f"import failed: {e}", "uv pip install faster-whisper")]
    fw = md.version("faster-whisper")
    try:
        ct = md.version("ctranslate2")
    except Exception:
        ct = "unknown"
    st = "ok" if _ver_tuple(fw) >= (1, 1) else "warn"
    rows.append(rec("faster-whisper", st, f"{fw} (ctranslate2 {ct})", "" if st == "ok" else "upgrade to >= 1.1"))
    model = cfg.get("whisper_model", "large-v3")
    cache = Path.home() / ".cache/huggingface/hub" / f"models--Systran--faster-whisper-{model}"
    if cache.exists():
        rows.append(rec("Whisper model cache", "ok", f"{model} cached"))
    else:
        rows.append(rec("Whisper model cache", "warn", f"{model}: will download on first run (~3 GB for large-v3)"))
    return rows


def check_skills() -> list[dict]:
    need = ["hyperframes", "hyperframes-cli", "gsap-core", "gsap-timeline"]
    missing = [n for n in need if not (ROOT / ".claude/skills" / n / "SKILL.md").exists()]
    if not missing:
        return [rec("HyperFrames skills", "ok", ", ".join(need))]
    return [rec("HyperFrames skills", "fail", f"missing: {', '.join(missing)}",
                "npx skills add heygen-com/hyperframes --agent claude-code -y --copy; "
                "npx skills add greensock/gsap-skills --agent claude-code -y --copy")]


def check_hf_cli(cfg: dict) -> list[dict]:
    pinned = str(cfg["hyperframes_cli_version"])
    p = run_hyperframes(cfg, "--version")
    lines = [l for l in p.stdout.splitlines() if l.strip()]
    got = lines[-1].strip() if lines else ""
    if got == pinned:
        return [rec("HyperFrames CLI", "ok", got)]
    tail = "\n".join(p.stderr.strip().splitlines()[-3:])
    return [rec("HyperFrames CLI", "fail", f"got {got!r}, expected {pinned}; {tail}".strip(), "check hyperframes_cli_version in config.yaml / network")]


def check_hf_deps(cfg: dict) -> list[dict]:
    p = run_hyperframes(cfg, "doctor", "--json")
    out = p.stdout
    i = out.find("{")
    if i < 0:
        raise RuntimeError(f"no JSON from hyperframes doctor: {(p.stderr or out)[-200:]}")
    data = json.loads(out[i:])
    want = ["Node.js", "FFmpeg", "FFprobe", "Chrome"]
    by = {c["name"]: c for c in data.get("checks", [])}
    bad, hints = [], []
    for n in want:
        c = by.get(n)
        if c is None or not c.get("ok"):
            bad.append(n)
            if c and c.get("hint"):
                hints.append(f"{n}: {c['hint']}")
    chrome = by.get("Chrome", {}).get("detail", "")
    if not bad:
        return [rec("HyperFrames renderer deps", "ok", f"Node, FFmpeg, FFprobe, Chrome ({chrome})")]
    return [rec("HyperFrames renderer deps", "fail", f"failed: {', '.join(bad)}; Chrome: {chrome}", "; ".join(hints))]


def check_api_key(cfg: dict, online: bool) -> list[dict]:
    load_env()
    from reelgen.llm import LLMError, mode
    try:
        if mode(cfg) == "claude_code_only":
            return [rec("ANTHROPIC_API_KEY", "ok", "not used (REELGEN_LLM_MODE=token_only)")]
    except LLMError as e:
        return [rec("ANTHROPIC_API_KEY", "fail", str(e))]
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        from reelgen.llm import backends
        if "claude_code" in backends(cfg):
            return [rec("ANTHROPIC_API_KEY", "warn", "not set; LLM calls run in Claude sessions only (no API fallback)")]
        return [rec("ANTHROPIC_API_KEY", "fail", "not set", "add ANTHROPIC_API_KEY=... to .env (copy .env.example)")]
    shown = f"set (sk-ant-…{key[-4:]})"
    if not online:
        return [rec("ANTHROPIC_API_KEY", "ok", shown + " (presence only; use --online to verify)")]
    import anthropic
    client = anthropic.Anthropic()
    try:
        for m in (cfg["model_default"], cfg["model_compose"]):
            client.models.retrieve(m)
    except Exception as e:
        return [rec("ANTHROPIC_API_KEY", "fail", f"{shown}; online check failed: {e}", "verify key and model names in config.yaml")]
    return [rec("ANTHROPIC_API_KEY", "ok", shown + "; models verified")]


def check_claude_session(cfg: dict) -> list[dict]:
    """The Claude Code session backend: the claude CLI plus a long-lived token (presence only; no call)."""
    import shutil
    from reelgen.llm import LLMError, _dotenv_token, backends, mode
    load_env()
    try:
        order = backends(cfg)
    except LLMError as e:
        return [rec("Claude session", "fail", str(e))]
    detail0 = f"mode {mode(cfg)}; "
    exe = shutil.which(cfg.get("claude_cli", "claude"))
    tok = _dotenv_token() or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    detail = detail0 + f"backends: {' → '.join(order) or 'none'}"
    if not exe:
        return [rec("Claude session", "warn", detail + "; claude CLI not found",
                    "npm i -g @anthropic-ai/claude-code (only needed for llm_backend auto/claude_code)")]
    if not tok:
        return [rec("Claude session", "warn", detail + "; no CLAUDE_CODE_OAUTH_TOKEN",
                    "run `claude setup-token` and add CLAUDE_CODE_OAUTH_TOKEN=... to .env to use your subscription")]
    return [rec("Claude session", "ok", detail + " (token set; presence only)")]


def check_elevenlabs(cfg: dict, online: bool) -> list[dict]:
    if cfg.get("words_engine", "elevenlabs") != "elevenlabs":
        return [rec("ELEVENLABS_API_KEY", "ok", "not needed (words_engine: whisper)")]
    load_env()
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        return [rec("ELEVENLABS_API_KEY", "fail", "not set (S3 speech-to-text uses ElevenLabs Scribe)",
                    "add ELEVENLABS_API_KEY=... to .env, or set words_engine: whisper")]
    shown = f"set (…{key[-4:]})"
    if not online:
        return [rec("ELEVENLABS_API_KEY", "ok", shown + " (presence only; use --online to verify)")]
    import urllib.error
    import urllib.request
    req = urllib.request.Request("https://api.elevenlabs.io/v1/models", headers={"xi-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20):
            pass
    except urllib.error.HTTPError as e:
        return [rec("ELEVENLABS_API_KEY", "fail", f"{shown}; online check failed: HTTP {e.code}", "check the key")]
    return [rec("ELEVENLABS_API_KEY", "ok", shown + "; key accepted")]


def check_chatterbox(cfg: dict) -> list[dict]:
    """Chatterbox (local voices, reelgen/chatterbox.py): its own environment, and the recordings of the voices the
    config uses."""
    from reelgen import chatterbox
    from reelgen.job import StageError
    used = sorted({v for v in [cfg.get("narrator_voice_id"), *(cfg.get("narrator_voice_by_language") or {}).values()]
                   if chatterbox.is_voice(v)})
    fix = "cd tools/chatterbox && uv sync --python 3.12"
    ok, why = chatterbox.available()
    if not ok:
        return [rec("Chatterbox", "fail" if used else "warn", why + ("" if used else " (only chatterbox:<name> voices need it)"), fix)]
    problems = []
    for v in used:
        try:
            chatterbox.reference_path(v)
        except StageError as e:
            problems.append(str(e))
    if problems:
        return [rec("Chatterbox", "fail", "; ".join(problems), "fix the voice id in config.yaml or add the recording")]
    voices = ", ".join(chatterbox.PREFIX + n for n in sorted(chatterbox.catalog())) or "none"
    return [rec("Chatterbox", "ok", f"environment ready; voices: {voices}" + (f"; config uses {', '.join(used)}" if used else ""))]


def check_fonts(cfg: dict) -> list[dict]:
    rows = []
    for key, rel in (cfg.get("fonts") or {}).items():
        name = f"Font {key}"
        hint = "put the font file at this path (OFL fonts from github.com/google/fonts)"
        p = ROOT / rel
        if not p.exists():
            rows.append(rec(name, "fail", f"missing: {rel}", hint))
            continue
        with p.open("rb") as f:
            magic = f.read(4)
        if magic in FONT_MAGICS:
            rows.append(rec(name, "ok", rel))
        else:
            rows.append(rec(name, "fail", f"{rel}: not a font file (magic {magic!r})", hint))
    return rows


def check_notes() -> list[dict]:
    if (ROOT / "docs/hyperframes-notes.md").exists():
        return [rec("HyperFrames notes", "ok", "docs/hyperframes-notes.md")]
    return [rec("HyperFrames notes", "warn", "docs/hyperframes-notes.md missing", "write it during M0")]


def _safe(name: str, fn, *args) -> list[dict]:
    try:
        return fn(*args)
    except subprocess.TimeoutExpired as e:
        return [rec(name, "fail", f"timed out after {e.timeout}s")]
    except Exception as e:
        return [rec(name, "fail", f"{type(e).__name__}: {e}")]


def run_doctor(online: bool = False, as_json: bool = False) -> int:
    try:
        cfg = load_config()
    except Exception as e:
        cfg = None
        cfg_err = e
    if cfg is None:
        checks = [rec("config.yaml", "fail", str(cfg_err))]
    else:
        checks = []
        for name, fn, args in [
            ("Python", check_python, ()),
            ("ffmpeg", check_ffmpeg, ()),
            ("ffprobe", check_ffprobe, ()),
            ("Node.js", check_node, ()),
            ("faster-whisper", check_whisper, (cfg,)),
            ("HyperFrames skills", check_skills, ()),
            ("HyperFrames CLI", check_hf_cli, (cfg,)),
            ("HyperFrames renderer deps", check_hf_deps, (cfg,)),
            ("ANTHROPIC_API_KEY", check_api_key, (cfg, online)),
            ("Claude session", check_claude_session, (cfg,)),
            ("ELEVENLABS_API_KEY", check_elevenlabs, (cfg, online)),
            ("Chatterbox", check_chatterbox, (cfg,)),
            ("Fonts", check_fonts, (cfg,)),
            ("HyperFrames notes", check_notes, ()),
        ]:
            checks.extend(_safe(name, fn, *args))

    n = {s: sum(1 for c in checks if c["status"] == s) for s in ("ok", "warn", "fail")}
    if as_json:
        print(json.dumps({"ok": n["fail"] == 0, "checks": checks}, indent=2))
        return 1 if n["fail"] else 0

    console = Console()
    table = Table(title="reelgen doctor")
    for col in ("Status", "Check", "Detail", "Fix"):
        table.add_column(col, overflow="fold")
    style = {"ok": "[green]OK[/green]", "warn": "[yellow]WARN[/yellow]", "fail": "[red]FAIL[/red]"}
    for c in checks:
        table.add_row(style[c["status"]], c["name"], c["detail"], c["hint"])
    console.print(table)
    console.print(f"{n['ok']} ok · {n['warn']} warn · {n['fail']} fail")
    return 1 if n["fail"] else 0
