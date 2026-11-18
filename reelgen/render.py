"""Renderer adapter. The only module that knows HyperFrames CLI details."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from reelgen import media
from reelgen.config import ROOT
from reelgen.job import StageError

# config render_preset -> hyperframes `render --quality`
QUALITY = {"fast": "draft", "standard": "looks", "final": "delivery"}

LAUNCHER = ROOT / ".claude/skills/hyperframes/scripts/plugin-cli.mjs"


def hyperframes_cmd(cfg: dict, *args: str) -> list[str]:
    return ["node", str(LAUNCHER), "--cli-version", str(cfg["hyperframes_cli_version"]), *args]


def hyperframes_env(cfg: dict) -> dict:
    env = dict(os.environ)
    if cfg.get("hyperframes_telemetry") is False:
        env["HYPERFRAMES_NO_TELEMETRY"] = "1"
    return env


def run_hyperframes(cfg: dict, *args: str, cwd: Path = ROOT, timeout: float = 240) -> subprocess.CompletedProcess:
    return subprocess.run(
        hyperframes_cmd(cfg, *args),
        cwd=str(cwd),
        env=hyperframes_env(cfg),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _tail(text: str, n: int = 12) -> str:
    return "\n".join((text or "").strip().splitlines()[-n:])


def _parse_json(stdout: str):
    """Parse the JSON document in stdout, tolerating lines printed before it."""
    i = stdout.find("{")
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(stdout[i:])[0]
    except json.JSONDecodeError:
        return None


def _run_json(cfg: dict, what: str, *args: str, timeout: float) -> dict:
    try:
        p = run_hyperframes(cfg, *args, cwd=ROOT, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise StageError(f"hyperframes {what} timed out after {timeout:.0f}s") from e
    data = _parse_json(p.stdout)
    if data is None:
        raise StageError(f"hyperframes {what} failed (exit {p.returncode}):\n{_tail(p.stderr or p.stdout)}")
    return data


def lint(cfg: dict, project: Path) -> dict:
    return _run_json(cfg, "lint", "lint", str(project), "--json", timeout=120)


def scaled_timeout(default: float, duration: float | None, k: float) -> float:
    """max(default, duration * k): long compositions get proportionally more time."""
    return max(default, float(duration or 0) * k)


def check(cfg: dict, project: Path, *extra: str, timeout: float | None = None) -> dict:
    return _run_json(cfg, "check", "check", str(project), "--json", *extra, timeout=timeout or 300)


# Layout codes that are only warnings for the creative layer's motion-design text (stacked counters, deliberate
# collage overlaps): the S7 vision review judges what is actually readable. Captions, the label and the Reels cards
# stay strict.
SOFT_LAYOUT = {"content_overlap", "text_occluded"}


def _reel_text(selector: str) -> bool:
    return any(s in selector for s in ("#captions", ".cap", "#label", "card-", ".slot"))


def findings(report: dict) -> tuple[list[dict], list[dict]]:
    """Flatten a lint/check report into (errors, warnings).

    A lint report has top-level `findings`; a check report has sections (lint, runtime, layout, motion,
    contrast, craft, audio), each with its own `findings`. Info findings are dropped.
    """
    raw: list[dict] = []
    if isinstance(report.get("findings"), list):
        raw.extend(report["findings"])
    for v in report.values():
        if isinstance(v, dict) and isinstance(v.get("findings"), list):
            raw.extend(v["findings"])
    errors, warnings, seen = [], [], set()
    for f in raw:
        item = {k: f[k] for k in ("code", "severity", "message", "selector", "time") if f.get(k) is not None}
        file = f.get("sourceFile") or f.get("file")
        if file:
            item["file"] = file
        item.setdefault("code", "")
        item.setdefault("message", "")
        key = (item["code"], item.get("selector"), item.get("time"), item["message"])
        if key in seen:
            continue
        seen.add(key)
        sev = item.get("severity")
        if sev == "error" and item["code"] in SOFT_LAYOUT and not _reel_text(item.get("selector") or ""):
            sev = "warning"
        if sev == "error":
            errors.append(item)
        elif sev == "warning":
            warnings.append(item)
    return errors, warnings


def snapshot(cfg: dict, project: Path, times: list[float], out_dir: Path, timeout: float | None = None) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    at = ",".join(f"{t:.3f}".rstrip("0").rstrip(".") for t in times)
    data = _run_json(cfg, "snapshot", "snapshot", str(project), "--at", at, "--no-end",
                     "--output", str(out_dir), "--json", timeout=timeout or 300)
    paths = [Path(f["path"]) for f in data.get("frames", []) if f.get("path")]
    if not paths or not all(p.exists() for p in paths):
        raise StageError("hyperframes snapshot produced no frames")
    return paths


def render(cfg: dict, project: Path, out: Path, quality: str | None = None, timeout: float | None = None) -> dict:
    timeout = timeout or 900
    quality = quality or QUALITY.get(cfg.get("render_preset", "fast"), "draft")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    t0 = time.monotonic()
    try:
        p = run_hyperframes(cfg, "render", str(project), "--output", str(out), "--quality", quality,
                            "--fps", str(cfg["fps"]), "--json", "--quiet", cwd=ROOT, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise StageError(f"hyperframes render timed out after {timeout:.0f}s") from e
    seconds = time.monotonic() - t0
    summary = _parse_json(p.stdout)
    if p.returncode != 0:
        raise StageError(f"hyperframes render failed (exit {p.returncode}):\n{_tail(p.stderr or p.stdout)}")
    if not out.exists() or out.stat().st_size == 0:
        raise StageError(f"hyperframes render produced no output at {out}:\n{_tail(p.stderr or p.stdout)}")
    return {"path": out, "seconds": seconds, "summary": summary}


def _fps(rate: str | None) -> float:
    try:
        num, _, den = (rate or "0/1").partition("/")
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def verify_output(path: Path, expected_duration: float, cfg: dict) -> dict:
    info = media.probe(Path(path))
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float(info.get("format", {}).get("duration") or 0)
    fails: list[str] = []
    m: dict = {"duration": dur, "expected_duration": expected_duration,
               "size_bytes": int(info.get("format", {}).get("size") or 0)}
    if v is None:
        fails.append("no video stream")
    else:
        fps = _fps(v.get("r_frame_rate") or v.get("avg_frame_rate"))
        m.update(vcodec=v.get("codec_name"), pix_fmt=v.get("pix_fmt"), width=v.get("width"),
                 height=v.get("height"), fps=fps)
        if v.get("codec_name") != "h264":
            fails.append(f"video codec is {v.get('codec_name')}, expected h264")
        if v.get("pix_fmt") != "yuv420p":
            fails.append(f"pixel format is {v.get('pix_fmt')}, expected yuv420p")
        if (v.get("width"), v.get("height")) != (cfg["width"], cfg["height"]):
            fails.append(f"resolution is {v.get('width')}x{v.get('height')}, expected {cfg['width']}x{cfg['height']}")
        if abs(fps - float(cfg["fps"])) > 0.01:
            fails.append(f"frame rate is {fps:g}, expected {cfg['fps']}")
    if a is None:
        fails.append("no audio stream")
    else:
        m["acodec"] = a.get("codec_name")
        if a.get("codec_name") != "aac":
            fails.append(f"audio codec is {a.get('codec_name')}, expected aac")
    if abs(dur - expected_duration) > 0.1:
        fails.append(f"duration is {dur:.2f}s, expected {expected_duration:.2f}s (±0.1s)")
    if fails:
        raise StageError(f"rendered file failed verification ({path}):\n- " + "\n- ".join(fails))
    return m


_CHROME_FALLBACK = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def browser_path(cfg: dict) -> str:
    """Path of the Chrome HyperFrames renders with (`hyperframes browser path`); system Chrome as a fallback."""
    try:
        p = run_hyperframes(cfg, "browser", "path", cwd=ROOT, timeout=60)
        if p.returncode == 0:
            for line in reversed((p.stdout or "").strip().splitlines()):
                line = line.strip()
                if line and Path(line).exists():
                    return line
    except (subprocess.TimeoutExpired, OSError):
        pass
    return _CHROME_FALLBACK
