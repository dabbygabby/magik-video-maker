"""Fonts from Google Fonts, installed on demand.

A look can name the typefaces it needs (the studio's look analysis does); `install` fetches the static TTF for one
family, weight and style from Google Fonts once and keeps it in `assets/fonts/google/` with a manifest. Rendering only
ever reads those local files, so there is still no network access at render time. Every family on Google Fonts is under
an open licence (OFL, Apache or UFL); the manifest records where each file came from.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from reelgen.config import ROOT

GOOGLE_DIR = ROOT / "assets" / "fonts" / "google"
CSS_API = "https://fonts.googleapis.com/css2"
USER_AGENT = "ReelGen-studio"          # a plain client gets TrueType files; no personal details are sent
MAX_BYTES = 6 * 1024 * 1024
FAMILY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ]{0,39}$")
_SRC = re.compile(r"url\((https://fonts\.gstatic\.com/[^)\s]+)\)\s*format\('truetype'\)")
_MAGIC = (b"\x00\x01\x00\x00", b"true", b"OTTO")

Fetch = Callable[[str], bytes]


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:   # noqa: S310 - fixed https hosts only (see callers)
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("the font file is larger than 6 MB")
    return data


def clean_weight(weight) -> int:
    try:
        w = int(round(float(weight) / 100.0)) * 100
    except (TypeError, ValueError):
        return 400
    return min(900, max(100, w))


def file_name(family: str, weight: int, italic: bool) -> str:
    return f"{family.replace(' ', '')}-{weight}{'i' if italic else ''}.ttf"


def _manifest() -> list[dict]:
    try:
        data = json.loads((GOOGLE_DIR / "fonts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def installed(family: str, weight: int, italic: bool) -> dict | None:
    for f in _manifest():
        if (f.get("family"), f.get("weight"), bool(f.get("italic"))) == (family, weight, italic) \
                and (ROOT / f.get("file", "")).is_file():
            return f
    return None


def install(family: str, weight=400, italic: bool = False, fetch: Fetch = _fetch) -> dict | None:
    """Make one style of a Google Fonts family available locally. Returns `{family, weight, italic, file, source}`
    (`file` relative to the repo root; weight and italic are what was really installed, which may be the nearest
    style the family has), or None when Google Fonts has no such family or it can't be reached."""
    family = " ".join(str(family or "").split())
    if not FAMILY.match(family):
        return None
    want_w, want_i = clean_weight(weight), bool(italic)
    tried = []
    for w, i in ((want_w, want_i), (400, want_i), (want_w, False), (400, False)):
        if (w, i) in tried:
            continue
        tried.append((w, i))
        have = installed(family, w, i)
        if have:
            return have
        url = f"{CSS_API}?family={urllib.parse.quote_plus(family)}:ital,wght@{1 if i else 0},{w}"
        try:
            css = fetch(url).decode("utf-8", "replace")
            m = _SRC.search(css)
            if not m:
                continue
            data = fetch(m.group(1))
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if not data.startswith(_MAGIC):
            continue
        GOOGLE_DIR.mkdir(parents=True, exist_ok=True)
        path = GOOGLE_DIR / file_name(family, w, i)
        path.write_bytes(data)
        entry = {"family": family, "weight": w, "italic": i, "file": path.relative_to(ROOT).as_posix(),
                 "source": f"https://fonts.google.com/specimen/{urllib.parse.quote_plus(family)}"}
        rest = [f for f in _manifest() if (f.get("family"), f.get("weight"), bool(f.get("italic"))) != (family, w, i)]
        (GOOGLE_DIR / "fonts.json").write_text(json.dumps([*rest, entry], indent=2), encoding="utf-8")
        return entry
    return None
