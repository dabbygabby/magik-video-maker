"""Freesound search and adding sounds to the library."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from reelgen import sound
from reelgen.job import StageError
from reelgen.studio import library
from reelgen.studio.library import Writer, _facts
from reelgen.studio.schemas import FreesoundHit, FreesoundSearch, LibraryItem

DETAIL_URL = "https://freesound.org/apiv2/sounds/{id}/?fields={fields}"
PREVIEW = "preview-hq-mp3"


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Token {sound._token()}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        hint = " (check FREESOUND_API_KEY)" if e.code in (401, 403) else ""
        if e.code == 404:
            raise ValueError("Freesound has no sound with that ID") from e
        raise StageError(f"Freesound request failed: HTTP {e.code}{hint}") from e
    except urllib.error.URLError as e:
        raise StageError(f"can't reach Freesound: {e.reason}") from e


def _in_library(freesound_id: int) -> bool:
    return (library.LIB / "sounds" / str(freesound_id) / "item.json").is_file()


def search(q: str, page: int = 1) -> FreesoundSearch:
    """One page of Freesound results (sounds from 0.2 s to 5 min), skipping any without an HQ preview."""
    qs = urllib.parse.urlencode({"query": q, "fields": sound.FIELDS, "page_size": 20, "page": page,
                                 "sort": "score", "filter": sound.search_filter(0.2, 300)})
    data = _get_json(f"{sound.SEARCH_URL}?{qs}")
    hits = []
    for r in data.get("results", []):
        preview = (r.get("previews") or {}).get(PREVIEW)
        if not preview:
            continue
        hits.append(FreesoundHit(
            id=r["id"], name=r.get("name", ""), username=r.get("username", ""),
            license=sound.license_label(r.get("license")), duration=float(r.get("duration") or 0),
            preview=preview, tags=list(r.get("tags") or [])[:8], in_library=_in_library(r["id"])))
    return FreesoundSearch(count=int(data.get("count") or 0), results=hits)


def _merge_tags(item: LibraryItem, query: str | None, role: str | None) -> LibraryItem:
    tags = list(item.tags)
    for t in (role, query):
        if t and t.strip() and t.strip() not in tags:
            tags.append(t.strip())
    return library.set_override("sounds", item.id, tags=tags, retired=False)


def add_sound(freesound_id: int, query: str | None = None, role: str | None = None) -> LibraryItem:
    """Download the HQ preview and add it as a studio sound (an existing one just gets the new tags)."""
    if _in_library(freesound_id):
        return _merge_tags(library.get_item("sounds", str(freesound_id)), query, role)
    info = _get_json(DETAIL_URL.format(id=freesound_id, fields=sound.FIELDS))
    preview = (info.get("previews") or {}).get(PREVIEW)
    if not preview:
        raise ValueError("That sound has no preview to download")
    item_id = str(freesound_id)
    w = Writer(library.LIB, "sounds", item_id)
    w.dir.mkdir(parents=True, exist_ok=True)
    sound._download(preview, w.dir / f"{item_id}.mp3")
    lic = sound.license_label(info.get("license"))
    dur = info.get("duration")
    name = info.get("name") or item_id
    return library.write_studio_item("sounds", {
        "id": item_id, "name": (name.rsplit(".", 1)[0] if "." in name else name).strip() or item_id, "look": None,
        "summary": f"by {info.get('username', '?')} · {lic}",
        "tags": [t for t in (role, query) if t], "preview": None, "audio": w.url(f"{item_id}.mp3"),
        "gallery": [], "palette": [],
        "facts": _facts([("Duration", f"{dur:.1f} s" if isinstance(dur, (int, float)) else None),
                         ("Author", info.get("username")), ("License", lic),
                         ("Freesound page", f"https://freesound.org/s/{freesound_id}/")]),
        "origin": "studio",
    })
