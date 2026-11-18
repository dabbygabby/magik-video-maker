"""Small ffmpeg/ffprobe helpers shared by stages."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from reelgen.job import StageError


def run(cmd: list[str], timeout: float = 600) -> subprocess.CompletedProcess:
    """Run a command; raise StageError with the stderr tail if it fails."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as e:
        raise StageError(f"{cmd[0]} not found on PATH (run `reelgen doctor`)") from e
    except subprocess.TimeoutExpired as e:
        raise StageError(f"{cmd[0]} timed out after {timeout:.0f}s") from e
    if p.returncode != 0:
        tail = "\n".join((p.stderr or p.stdout or "").strip().splitlines()[-12:])
        raise StageError(f"{cmd[0]} failed (exit {p.returncode}):\n{tail}")
    return p


def probe(path: Path) -> dict:
    """ffprobe -show_format -show_streams as a dict."""
    p = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 60)
    return json.loads(p.stdout)


def duration(path: Path) -> float:
    info = probe(path)
    d = info.get("format", {}).get("duration")
    if d is None:
        raise StageError(f"could not read the duration of {path}")
    return float(d)


def has_stream(path: Path, kind: str) -> bool:
    """kind = 'audio' | 'video'."""
    return any(s.get("codec_type") == kind for s in probe(path).get("streams", []))
