"""Drawings that are never mirrored.

A character faces the other way by flipping its drawing, which is invisible on a person but turns letters and logos
backwards. A drawing whose root says so (`<svg ... data-mirror="never">`, e.g. a device whose eyes are the letters
"E Z") always shows as drawn: every facing "left" its shots give it, on the character or in a turn, becomes "right".
The mark travels with the drawing file (library, story kits, reused casts), so no bible field has to follow it.
"""
from __future__ import annotations

import re
from pathlib import Path

NEVER_RE = re.compile(r"<svg\b[^>]*\bdata-mirror\s*=\s*[\"']never[\"']", re.IGNORECASE)
TURNS = ("turn",)


def never_mirrored_svg(text: str) -> bool:
    return bool(NEVER_RE.search(text or ""))


def never_mirrored(bdir: Path, bible: dict) -> set[str]:
    """Ids of the bible's characters whose front drawing is marked data-mirror="never" (paths are relative to bdir)."""
    out = set()
    for c in bible.get("characters") or []:
        rel = c.get("svg")
        if not rel:
            continue
        try:
            if never_mirrored_svg((Path(bdir) / rel).read_text(encoding="utf-8")):
                out.add(c["id"])
        except OSError:
            continue
    return out


def _name(a: dict) -> str | None:
    return a.get("do") or a.get("kind") or a.get("action") or a.get("type")


def unmirror(shots: list[dict], ids: set[str] | frozenset[str]) -> list[dict]:
    """The shots with those characters always facing as drawn (copies; other characters untouched)."""
    if not ids:
        return shots
    out = []
    for s in shots:
        chars = []
        for ch in s.get("characters") or []:
            if ch.get("id") in ids:
                ch = {**ch, "facing": "right"} if ch.get("facing") == "left" else dict(ch)
                for key in ("actions", "acting"):
                    if ch.get(key):
                        ch[key] = [{**a, "facing": "right"} if _name(a) in TURNS and a.get("facing") == "left" else a
                                   for a in ch[key]]
            chars.append(ch)
        out.append({**s, "characters": chars})
    return out
