"""Channels: a named setup (language, genre, look, narrator, endings, finder settings) that stories inherit from.

A channel is one file, `library/channels/<id>.json`. `validate` fills defaults and rejects anything off in plain
English; the studio pre-fills New story from a channel and a story records `channel: <id>`. Nothing here knows
about particular channels: a new topical channel may bring a new genre (`rulebook.genres` lists them).

Optional `sound` (the Sound step's defaults): `bed_words` (text, replaces the genre's music words in the bed search) and
`bed` (a music bed offered first when the creator and an earlier story of the series gave none): the sound as the
Sound step keeps it, `{freesound_id, name, username, license_url, duration, preview}` (id and name are required).

Optional `offers` (what a keyword ask gives: `{id, keyword, gives}`, "comment PHYSICS and get the formula sheet"),
`goals` (per goal, `{asks, pace}` a new reel of that goal starts with) and `defaults.goal` (story | educate | sell)
belong to ADR 0054 (reelgen/asks.py); they are always present in a saved channel.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from reelgen import asks, rulebook
from reelgen.config import ROOT

DIR = ROOT / "library" / "channels"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
GENRE_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
ENDINGS = ("question", "follow", "reveal")
WRITERS = ("room", "classic")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _strings(value: Any, what: str, limit: int, item_max: int = 200) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{what} must be a list of text")
    out = [v.strip() for v in value if v.strip()]
    if len(out) > limit:
        raise ValueError(f"{what} can have at most {limit} entries")
    if any(len(v) > item_max for v in out):
        raise ValueError(f"Each entry in {what} must be {item_max} characters or fewer")
    return out


def _known_look(look: str) -> bool:
    from reelgen import styles
    return look in styles.names()


def _known_voice(voice_id: str) -> bool:
    try:
        from reelgen.studio import library
        library.get_item("voices", voice_id)
        return True
    except (KeyError, FileNotFoundError, ValueError):
        return False


def validate(data: dict[str, Any], cid: str | None = None) -> dict[str, Any]:
    """The channel as it will be saved (every key present, defaults filled), or ValueError with a plain message.
    `created_at` / `updated_at` are not set here."""
    d = data or {}
    cid = cid if cid is not None else d.get("id")
    if not isinstance(cid, str) or not ID_RE.match(cid):
        raise ValueError("A channel id is 2-40 characters: lowercase letters, digits and dashes, starting with a letter or digit")
    name = (d.get("name") or "").strip() if isinstance(d.get("name"), str) else ""
    if not 1 <= len(name) <= 60:
        raise ValueError("A channel name is 1 to 60 characters")
    language = d.get("language") or "hinglish"
    if language not in rulebook.LANGUAGES:
        raise ValueError(f"Unknown language {language!r} (use {', '.join(rulebook.LANGUAGES)})")
    genre = d.get("genre") or "other"
    if not isinstance(genre, str) or not GENRE_RE.match(genre):
        raise ValueError("A genre is lowercase letters, digits and underscores, starting with a letter (2-31 characters)")
    topics = _strings(d.get("topics"), "Topics", 12, 80)
    audience = d.get("audience") or ""
    if not isinstance(audience, str) or len(audience) > 400:
        raise ValueError("The audience is text of 400 characters or fewer")
    accounts_in = d.get("accounts") or {}
    if not isinstance(accounts_in, dict):
        raise ValueError("Accounts must be a set of names")
    accounts = {k: (str(accounts_in.get(k) or "").strip()) for k in ("instagram", "youtube")}
    if any(len(v) > 100 for v in accounts.values()):
        raise ValueError("An account name is 100 characters or fewer")

    df = d.get("defaults") or {}
    look = df.get("look") or None
    if look is not None and not _known_look(look):
        raise ValueError(f"Unknown look {look!r}")
    narrator = df.get("narrator") or None
    if narrator is not None and not _known_voice(narrator):
        raise ValueError(f"Unknown narrator {narrator!r}: pick a voice from the library")
    fmt = df.get("format") or "story"
    if fmt not in rulebook.FORMATS:
        raise ValueError(f"Unknown format {fmt!r}")
    production = df.get("production") or "animation"
    if production != "animation":
        raise ValueError("ReelGen only makes animated reels so far")
    parts = df.get("parts", 1)
    if parts not in (1, 3) or isinstance(parts, bool):
        raise ValueError("A channel makes 1 or 3 parts")
    writer = df.get("writer") or None
    if writer is not None and writer not in WRITERS:
        raise ValueError("The writer is room or classic")
    length = df.get("length_s")
    if length is not None and (isinstance(length, bool) or not isinstance(length, int) or not 15 <= length <= 180):
        raise ValueError("The length is 15 to 180 seconds")
    goal = df.get("goal") or "story"
    if goal not in asks.GOALS:
        raise ValueError(f"Unknown goal {goal!r} (use {', '.join(asks.GOALS)})")
    offers = asks.check_offers(d.get("offers"))
    goals = asks.check_goals(d.get("goals"), offers)
    numbers = df.get("settings") or {}
    if not isinstance(numbers, dict) or any(not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float))
                                            for k, v in numbers.items()):
        raise ValueError("A channel's story numbers are names with numbers")
    # `settings`: rule numbers every new story of the channel starts with (the story's own numbers, story.json
    # `settings`; stories.own_settings applies the ones the config knows). The channel's style, e.g. an opening rule.
    defaults = {"look": look, "narrator": narrator, "format": fmt, "production": production, "parts": parts,
                "writer": writer, "length_s": length, "settings": dict(numbers), "goal": goal}

    en = d.get("endings") or {}
    endings = {}
    for k in ("instagram", "youtube"):
        v = en.get(k) or "follow"
        if v not in ENDINGS:
            raise ValueError(f"The {k} ending is {', '.join(ENDINGS)}")
        endings[k] = v

    f = d.get("finder") or {}
    cap = f.get("weekly_cap", 10)
    if isinstance(cap, bool) or not isinstance(cap, int) or not 0 <= cap <= 50:
        raise ValueError("The weekly cap is 0 to 50")
    finder = {"search_words": _strings(f.get("search_words"), "Search words", 40),
              "seed_instagram": _strings(f.get("seed_instagram"), "Seed Instagram accounts", 40),
              "seed_youtube": _strings(f.get("seed_youtube"), "Seed YouTube channels", 40), "weekly_cap": cap}
    return {"id": cid, "name": name, "language": language, "genre": genre, "topics": topics, "audience": audience,
            "accounts": accounts, "offers": offers, "goals": goals, "defaults": defaults, "endings": endings, "finder": finder,
            "sound": _sound(d.get("sound"))}


def _sound(value: Any) -> dict[str, Any]:
    s = value or {}
    if not isinstance(s, dict):
        raise ValueError("Sound must be a set of names")
    words = s.get("bed_words") or ""
    if not isinstance(words, str) or len(words) > 200:
        raise ValueError("The music words are text of 200 characters or fewer")
    bed = s.get("bed") or None
    if bed is not None:
        if not isinstance(bed, dict) or isinstance(bed.get("freesound_id"), bool) \
                or not isinstance(bed.get("freesound_id"), int) or bed["freesound_id"] < 1:
            raise ValueError("The channel's music bed needs a Freesound id")
        if not isinstance(bed.get("name"), str) or not bed["name"].strip():
            raise ValueError("The channel's music bed needs a name")
        dur = bed.get("duration")
        if dur is not None and (isinstance(dur, bool) or not isinstance(dur, (int, float)) or dur <= 0):
            raise ValueError("The channel's music bed duration is a number of seconds")
        bed = {"freesound_id": bed["freesound_id"], "name": bed["name"].strip(),
               "username": str(bed.get("username") or ""), "license_url": str(bed.get("license_url") or ""),
               "duration": float(dur) if dur else None, "preview": str(bed.get("preview") or "")}
    return {"bed": bed, "bed_words": words.strip()}


def _path(cid: str) -> Path:
    if not isinstance(cid, str) or not ID_RE.match(cid):
        raise KeyError(cid)
    return DIR / f"{cid}.json"


def _write(path: Path, data: dict[str, Any]) -> None:
    from reelgen.studio.stories import write_json
    write_json(path, data)


def list_channels() -> list[dict[str, Any]]:
    out = []
    for p in sorted(DIR.glob("*.json")) if DIR.is_dir() else []:
        try:
            c = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(c, dict) and c.get("id"):
            out.append(c)
    return sorted(out, key=lambda c: (str(c.get("name", "")).lower(), c["id"]))


def get_channel(cid: str) -> dict[str, Any]:
    p = _path(cid)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KeyError(cid) from exc


def create_channel(data: dict[str, Any]) -> dict[str, Any]:
    ch = validate(data)
    p = _path(ch["id"])
    if p.exists():
        raise ValueError(f"There is already a channel {ch['id']!r}")
    ch["created_at"] = ch["updated_at"] = _now()
    _write(p, ch)
    return ch


def update_channel(cid: str, data: dict[str, Any]) -> dict[str, Any]:
    old = get_channel(cid)
    data = {k: v for k, v in (data or {}).items() if k != "id"}
    if "sound" not in data and old.get("sound"):     # the studio's channel form has no sound fields: keep them
        data["sound"] = old["sound"]
    kept = (old.get("defaults") or {}).get("settings")
    if kept and isinstance(data.get("defaults"), dict) and data["defaults"].get("settings") is None:
        data["defaults"] = {**data["defaults"], "settings": kept}       # nor fields for the story numbers
    ch = validate(data, cid)
    ch["created_at"] = old.get("created_at") or _now()
    ch["updated_at"] = _now()
    _write(_path(cid), ch)
    return ch


def stories_using(cid: str) -> list[str]:
    from reelgen.studio import stories
    out = []
    for f in sorted(stories.WORK.glob("*/story.json")) if stories.WORK.is_dir() else []:
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("channel") == cid:
                out.append(f.parent.name)
        except (OSError, ValueError):
            continue
    return out


def delete_channel(cid: str) -> None:
    p = _path(cid)
    if not p.is_file():
        raise KeyError(cid)
    used = stories_using(cid)
    if used:
        raise ValueError(f"{len(used)} {'story uses' if len(used) == 1 else 'stories use'} this channel; "
                         "move them to another channel first")
    p.unlink()
