"""A story's length: one number (seconds) that the word budget, the scene count and the part-length check follow.

The rulebook's numbers are written for one reel length, its `part_seconds` (40 s today). A story with another length
scales them by f = length_s / part_seconds:
  script_words_min / script_words_max / part_words_max = round(x * f)
  script_scenes_min = max(2, round(min * f)),  script_scenes_max = max(scenes_min + 1, round(max * f))
  part_seconds = length_s;  retention R6 (`length_range`) min_s / max_s = round(x * f)
e.g. 40 -> 60 s (f = 1.5): words 90-114, at most 150 with hooks and CTA, scenes 5-8 (from 3-5). Rounding is half-up.
"""
from __future__ import annotations

import re

PRESETS = (30, 45, 60, 90)
MIN_S, MAX_S = 15, 180
DEFAULT_S = 40


def _r(x: float) -> int:
    return int(x + 0.5)


def scale(cfg: dict, length_s: int) -> dict:
    """A copy of `cfg` with the length-dependent numbers scaled to `length_s`; `cfg["length_s"]` and
    `cfg["base_part_seconds"]` (the length the numbers were written for) are set. Scaling twice changes nothing."""
    out = dict(cfg)
    if "base_part_seconds" in out and out.get("length_s") == length_s:
        return out
    base = int(out.get("base_part_seconds") or out.get("part_seconds") or DEFAULT_S)
    f = length_s / base
    for key in ("script_words_min", "script_words_max", "part_words_max"):
        if out.get(key) is not None:
            out[key] = _r(int(out[key]) * f)
    smin = max(2, _r(int(out.get("script_scenes_min", 3)) * f))
    smax = max(smin + 1, _r(int(out.get("script_scenes_max", 5)) * f))
    out.update(script_scenes_min=smin, script_scenes_max=smax, part_seconds=length_s,
               length_s=length_s, base_part_seconds=base)
    return out


def scale_retention(rules: dict, cfg: dict) -> dict:
    """The retention rules with R6's (`length_range`) min_s / max_s scaled like the rest of the numbers."""
    if not cfg.get("length_s"):
        return rules
    f = int(cfg["length_s"]) / int(cfg.get("base_part_seconds") or cfg.get("part_seconds") or DEFAULT_S)
    for r in rules.get("rules") or []:
        if r.get("kind") == "length_range":
            p = r["params"]
            p["min_s"], p["max_s"] = _r(p["min_s"] * f), _r(p["max_s"] * f)
    return rules


_NUM = r"(\d+(?:[.,]\d+)?)"
_SECONDS = re.compile(rf"(?<![\w.]){_NUM}\s*(?:seconds?|secs?|s)\b", re.I)
_MINUTES = re.compile(rf"(?<![\w.]){_NUM}\s*(?:minutes?|mins?)\b", re.I)
_HINDI = re.compile(r"\b(ek|dedh|do)\s+(?:minute|min)\b", re.I)
_HINDI_S = {"ek": 60, "dedh": 90, "do": 120}
_NOT_LENGTH = re.compile(r"(?:first|last|within|under|before|by|every|each|next)\s+$", re.I)


def length_from_note(note: str | None) -> int | None:
    """A length named in a redo note ("60 seconds", "60s", "1 minute", "1.5 min", "ek minute"), clamped to 15-180 s
    and rounded to 5; None when the note names none. Numbers under 15 s ("a hook in 3 seconds") and ones that scope a
    part of the reel ("first 20 seconds") are not lengths."""
    found: list[float] = []
    text = note or ""
    for rx, mult in ((_SECONDS, 1), (_MINUTES, 60)):
        for m in rx.finditer(text):
            if _NOT_LENGTH.search(text[: m.start()]):
                continue
            found.append(float(m.group(1).replace(",", ".")) * mult)
    for m in _HINDI.finditer(text):
        if not _NOT_LENGTH.search(text[: m.start()]):
            found.append(_HINDI_S[m.group(1).lower()])
    found = [s for s in found if s >= MIN_S]
    if not found:
        return None
    return min(MAX_S, max(MIN_S, 5 * _r(found[0] / 5)))
