"""A narrator voice's measured pace (words per second of speech, after the tempo), from every part it voiced, so a
story's word budget follows the narrator it will be read by (decided 2026-11-25: Minku reads ~2.55 words/s where
the rulebook's numbers assume 2.95)."""
from __future__ import annotations

import json
from typing import Any

from reelgen.config import ROOT

PACE_FILE = ROOT / "library" / "voice_pace.json"
MIN_WORDS = 60     # below this much measured speech the pace isn't trusted
WORD_KEYS = ("script_words_min", "script_words_max", "part_words_max")


def measure(lines: list[dict], voice_id: str) -> tuple[int, float]:
    """Words and seconds of the lines read by `voice_id` (older rows without a voice count for the narrator)."""
    words, secs = 0, 0.0
    for row in lines or []:
        if not isinstance(row, dict):
            continue
        if "voice" in row:
            mine = row.get("voice") == voice_id
        else:
            mine = row.get("speaker", "narrator") == "narrator"
        if not mine:
            continue
        try:
            dur = float(row["end"]) - float(row["start"])
        except (KeyError, TypeError, ValueError):
            continue
        if dur <= 0:
            continue
        words += len((row.get("hinglish") or "").split())
        secs += dur
    return words, secs


def _read() -> dict[str, Any]:
    try:
        data = json.loads(PACE_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record(voice_id: str, job_id: str, lines: list[dict]) -> None:
    if not voice_id:
        return
    words, secs = measure(lines, voice_id)
    if words == 0:
        return
    data = _read()
    entry = data.setdefault(voice_id, {})
    entry.setdefault("jobs", {})[job_id] = {"words": words, "seconds": round(secs, 3)}
    PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PACE_FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def wps(voice_id: str | None) -> float | None:
    if not voice_id:
        return None
    jobs = ((_read().get(voice_id) or {}).get("jobs") or {}).values()
    try:
        words = sum(int(j["words"]) for j in jobs)
        secs = sum(float(j["seconds"]) for j in jobs)
    except (KeyError, TypeError, ValueError):
        return None
    if words < MIN_WORDS or secs <= 0:
        return None
    return round(words / secs, 2)


def apply(cfg: dict, voice_id: str | None) -> dict:
    """The config with the narrator's pace: the word numbers scale by measured / default words per second.
    Call before `story_length.scale`, which multiplies the same keys by length."""
    out = dict(cfg)
    if cfg.get("pace_voice") == voice_id:
        return out
    measured = wps(voice_id)
    try:
        base = float(cfg.get("voice_wps") or 0)
    except (TypeError, ValueError):
        base = 0
    if measured is None or base <= 0:
        return out
    r = measured / base
    for k in WORD_KEYS:
        if cfg.get(k) is not None:
            out[k] = int(int(cfg[k]) * r + 0.5)
    out["voice_wps"] = measured
    out["pace_voice"] = voice_id
    out["pace_ratio"] = round(r, 3)
    return out
