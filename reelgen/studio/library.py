"""Shared asset library: harvest cast, sets, props, looks, voices and sounds out of the job folders.

Layout: `library/<kind>/<id>/item.json` (a LibraryItem) next to the item's copied files, plus
`library/index.json`. Items are grouped by identity (the same file, or bible id + look, plus the name for cast), so the same character
used by ten parts is one item with ten usages, and a redraw of it merges in as a newer version (the item shows the
newest drawing). Harvest removes items it made earlier that no story has any more, unless they have a `user.json`. An optional `user.json` beside an item (`name`, `tags`, `summary`) overrides harvested values.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen import chatterbox, styles
from reelgen.config import ROOT, load_config
from reelgen.studio.schemas import (
    KIND_LABELS,
    KINDS,
    Fact,
    ItemPatch,
    KindSummary,
    LibraryItem,
    LibrarySummary,
    LookRef,
    MediaRef,
    Usage,
)

WORK = ROOT / "work"
OUT = ROOT / "out"
LIB = ROOT / "library"

URL_PREFIX = "/files/library"
OVERRIDE_KEYS = ("name", "tags", "summary", "retired", "audio")
SPEC_DROP = ("svg", "rig", "poses", "views", "scale", "hose")
VOICE_NAMES = {
    "ibbx9zDYGvLgtYzRbqqG": ("Bunty", "ElevenLabs Voice Library, Hinglish narrator"),
    "2AGxQUV6OOIXdIgjYqjB": ("Your voice clone", "Cloned from the creator's own voice"),
}
HEX = re.compile(r"^#[0-9a-fA-F]{3,8}$")


@dataclass
class Job:
    name: str
    dir: Path
    bible: dict[str, Any]
    story: str
    part: int | None
    date: str
    rendered: bool

    def usage(self) -> Usage:
        return Usage(job=self.name, story=self.story, part=self.part, date=self.date, rendered=self.rendered)


@dataclass
class Entry:
    item: dict[str, Any]
    jobs: dict[str, Job] = field(default_factory=dict)
    hashes: set[str] = field(default_factory=set)
    built_date: str = ""


def story_slug(job: str) -> str:
    m = re.match(r"^(.*?)(?:-design|-p\d+.*)$", job)
    return m.group(1) if m else job


def job_part(job: str) -> int | None:
    if job.endswith("-design"):
        return None
    m = re.search(r"-p(\d+)", job)
    return int(m.group(1)) if m else None


def humanize(text: str) -> str:
    text = re.sub(r"[_-]+", " ", text).strip()
    return text[:1].upper() + text[1:]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def truncate(text: str, limit: int = 140) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",.;:-")
    return cut + "…"


def sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def load_jobs(work: Path, out: Path) -> list[Job]:
    names = sorted(p.name for p in work.iterdir() if p.is_dir()) if work.exists() else []
    names = sorted(names, key=lambda n: (not n.endswith("-design"), n))
    jobs: list[Job] = []
    for name in names:
        d = work / name
        bible_path = d / "bible.json"
        bible = read_json(bible_path) if bible_path.exists() else None
        mp4 = out / f"{name}.mp4"
        ref = mp4 if mp4.exists() else bible_path if bible_path.exists() else d
        jobs.append(
            Job(name, d, bible if isinstance(bible, dict) else {}, story_slug(name), job_part(name),
                _date(ref.stat().st_mtime), mp4.exists())
        )
    return jobs


def job_look(job: Job) -> str:
    return styles.direction(job.bible)


_reserved: set[str] = set()


def studio_ids(kind: str, lib: Path | None = None) -> set[str]:
    """Ids of studio-made items in a kind; harvest must never reuse or overwrite them."""
    base = (lib or LIB) / kind
    ids = set()
    for path in base.glob("*/item.json") if base.exists() else []:
        data = read_json(path)
        if isinstance(data, dict) and data.get("source") == "studio":
            ids.add(path.parent.name)
    return ids


def new_item_id(kind: str, base: str, lib: Path | None = None) -> str:
    """A fresh id for a studio item: the slug of `base` (`_` separators), then `-2`, `-3`... until free."""
    slug = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_") or "item"
    folder = (lib or LIB) / kind
    cand, n = slug, 2
    while (folder / cand).exists():
        cand = f"{slug}-{n}"
        n += 1
    return cand


def _unique_id(taken: set[str], base: str, story: str) -> str:
    taken = taken | _reserved
    if base not in taken:
        return base
    cand = f"{base}-{story}"
    n = 2
    while cand in taken:
        cand = f"{base}-{story}-{n}"
        n += 1
    return cand


class Writer:
    """Copies files into a library item folder and returns their URLs."""

    def __init__(self, lib: Path, kind: str, item_id: str) -> None:
        self.kind = kind
        self.id = item_id
        self.dir = lib / kind / item_id

    def url(self, name: str) -> str:
        return f"{URL_PREFIX}/{self.kind}/{self.id}/{name}"

    def copy(self, src: Path, name: str | None = None) -> str | None:
        if not src.is_file():
            return None
        name = name or src.name
        self.dir.mkdir(parents=True, exist_ok=True)
        dest = self.dir / name
        if not dest.exists() or dest.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dest)
        return self.url(name)


def _fact(label: str, value: Any) -> Fact | None:
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(v) for v in value if v)
    value = str(value).strip() if value not in (None, "") else ""
    return Fact(label=label, value=value) if value else None


def _facts(pairs: list[tuple[str, Any]]) -> list[dict[str, str]]:
    return [f.model_dump() for f in (_fact(k, v) for k, v in pairs) if f]


def _hexes(values: Any) -> list[str]:
    vals = values.values() if isinstance(values, dict) else values if isinstance(values, list) else []
    return [v for v in vals if isinstance(v, str) and HEX.match(v)]


def _svg_of(job: Job, rel: Any) -> Path | None:
    return job.dir / rel if isinstance(rel, str) and rel else None


def _register(entries: dict[str, Entry], idents: dict[tuple, str], ident: tuple, content_hash: str, base_id: str,
              job: Job, build: Callable[[str], dict[str, Any]]) -> None:
    """Add `job`'s copy of an item (identity tuples start with the bible id, then the look). A different drawing of the same identity is a new version: the item is rebuilt
    from it when it is newer, keeping the first story as its origin."""
    item_id = idents.get(ident) or idents.get(("#", ident[1], content_hash))
    if item_id is None:
        item_id = _unique_id(set(entries), base_id, job.story)
        entries[item_id] = Entry(build(item_id), hashes={content_hash}, built_date=job.date)
    else:
        entry = entries[item_id]
        if content_hash not in entry.hashes:
            entry.hashes.add(content_hash)
            if job.date > entry.built_date:
                entry.item = {**build(item_id), "origin": entry.item["origin"]}
                entry.built_date = job.date
    idents[ident] = idents[("#", ident[1], content_hash)] = item_id
    entries[item_id].jobs[job.name] = job


def _cast_item(lib: Path, job: Job, ch: dict[str, Any], item_id: str, main: Path) -> dict[str, Any]:
    w = Writer(lib, "cast", item_id)
    main_url = w.copy(main)
    gallery: list[MediaRef] = []
    seen = {main_url}
    for group in (ch.get("poses"), ch.get("views")):
        for pname, spec in (group or {}).items():
            src = _svg_of(job, (spec or {}).get("svg"))
            if src is None or not src.is_file() or src.read_bytes() == main.read_bytes():
                continue
            url = w.copy(src)
            if url and url not in seen:
                seen.add(url)
                gallery.append(MediaRef(label=humanize(pname), src=url))
    cid = ch.get("id", item_id)
    for fname, label in ((f"characters/poses_{cid}.png", "Pose sheet"), (f"design/cast_{cid}.png", "Design sheet")):
        url = w.copy(job.dir / fname, Path(fname).name)
        if url:
            gallery.append(MediaRef(label=label, src=url))
    w.copy(job.dir / f"characters/preview_{cid}.png")
    # a rig made for this drawing in the story (Cast rigs what it draws) becomes reusable; one already in the library
    # for the same drawing (it may be hand-tuned) stays
    from reelgen import rig as rigmod
    hose_rel, own = rigmod.hose_file(ch), w.dir / "hose.json"
    if hose_rel and (job.dir / hose_rel).is_file():
        front = main.read_text(encoding="utf-8")
        if rigmod.fits(rigmod.load(job.dir / hose_rel), front) and not rigmod.fits(rigmod.load(own), front):
            shutil.copyfile(job.dir / hose_rel, own)
    spec = {k: v for k, v in ch.items() if k not in SPEC_DROP}
    (w.dir).mkdir(parents=True, exist_ok=True)
    (w.dir / "spec.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    tags = [n for g in (ch.get("poses"), ch.get("views")) for n in (g or {}) if n not in ("standing", "front")]
    return {
        "kind": "cast", "id": item_id, "name": ch.get("name") or humanize(cid), "look": job_look(job),
        "summary": truncate(ch.get("role", "")), "tags": tags, "preview": main_url, "audio": None,
        "gallery": [g.model_dump() for g in gallery], "palette": _hexes(ch.get("palette")),
        "facts": _facts([
            ("Age", ch.get("age")), ("Look", ch.get("look")), ("Outfit", ch.get("outfit")),
            ("Accessories", ch.get("accessories")), ("Personality", ch.get("personality")),
            ("Acting notes", ch.get("acting_notes")), ("Gestures", ch.get("gestures")),
            ("Design notes", ch.get("design_notes")),
        ]),
        "origin": job.story,
    }


def harvest_cast(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    idents: dict[tuple, str] = {}
    studio = studio_ids("cast", lib)
    studio_uses: dict[str, dict[str, Job]] = {}
    for job in jobs:
        for ch in job.bible.get("characters") or []:
            main = _svg_of(job, ch.get("svg") or ((ch.get("poses") or {}).get("standing") or {}).get("svg"))
            if main is None or not main.is_file() or not ch.get("id"):
                continue
            lib_id = ch.get("library_id")
            if lib_id in studio:   # a studio-made character used by a story: record it there, no harvested copy
                studio_uses.setdefault(lib_id, {})[job.name] = job
                continue
            ident = (ch["id"], job_look(job), str(ch.get("name") or "").lower())
            # a swapped-in harvested character merges by its drawing; lib_id keeps its id if this job comes first
            _register(entries, idents, ident, sha1(main), lib_id or ch["id"], job,
                      lambda i, job=job, ch=ch, main=main: _cast_item(lib, job, ch, i, main))
    _record_studio_uses(lib, "cast", studio, studio_uses)
    return entries


def _record_studio_uses(lib: Path, kind: str, studio: set[str], uses: dict[str, dict[str, Job]]) -> None:
    """Studio items are never rebuilt by a harvest, but the stories that use them are recorded on them."""
    for item_id in studio:
        path = lib / kind / item_id / "item.json"
        data = read_json(path)
        if not isinstance(data, dict):
            continue
        used = sorted((j.usage() for j in (uses.get(item_id) or {}).values()), key=lambda u: u.job)
        used.sort(key=lambda u: u.date, reverse=True)
        fresh = {"used_in": [u.model_dump() for u in used], "uses": len(used), "last_used": used[0].date if used else None}
        if any(data.get(k) != v for k, v in fresh.items()):   # unchanged items keep their mtime (it orders new items)
            path.write_text(json.dumps({**data, **fresh}, indent=2, ensure_ascii=False), encoding="utf-8")


def _set_item(lib: Path, job: Job, st: dict[str, Any], item_id: str) -> dict[str, Any]:
    w = Writer(lib, "sets", item_id)
    urls: dict[str, str] = {}
    for angle, spec in (st.get("angles") or {}).items():
        src = _svg_of(job, (spec or {}).get("svg"))
        url = w.copy(src) if src else None
        if url:
            urls[angle] = url
        w.copy(job.dir / f"design/set_{st['id']}_{angle}.png")
    main = "wide" if "wide" in urls else next(iter(urls))
    return {
        "kind": "sets", "id": item_id, "name": st.get("name") or humanize(st["id"]), "look": job_look(job),
        "summary": truncate(st.get("description", "")), "tags": list(urls), "preview": urls[main], "audio": None,
        "gallery": [MediaRef(label=humanize(a), src=u).model_dump() for a, u in urls.items() if a != main],
        "palette": _hexes(st.get("palette")),
        "facts": _facts([
            ("Time of day", st.get("time_of_day")), ("Lighting", st.get("lighting")),
            ("Background", st.get("background")), ("Midground", st.get("midground")),
            ("Foreground", st.get("foreground")),
        ]),
        "origin": job.story,
    }


def harvest_sets(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    idents: dict[tuple, str] = {}
    for job in jobs:
        for st in job.bible.get("settings") or []:
            angles = st.get("angles") or {}
            first = _svg_of(job, (next(iter(angles.values()), None) or {}).get("svg")) if angles else None
            if first is None or not first.is_file() or not st.get("id"):
                continue
            _register(entries, idents, (st["id"], job_look(job)), sha1(first), st["id"], job,
                      lambda i, job=job, st=st: _set_item(lib, job, st, i))
    return entries


def _prop_item(lib: Path, job: Job, pid: str, spec: dict[str, Any], item_id: str, src: Path) -> dict[str, Any]:
    url = Writer(lib, "props", item_id).copy(src)
    vb = spec.get("viewbox")
    size = f"{vb[0]} x {vb[1]}" if isinstance(vb, list) and len(vb) == 2 else None
    return {
        "kind": "props", "id": item_id, "name": humanize(pid), "look": job_look(job), "summary": "", "tags": [],
        "preview": url, "audio": None, "gallery": [], "palette": [], "facts": _facts([("Size", size)]),
        "origin": job.story,
    }


def harvest_props(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    idents: dict[tuple, str] = {}
    for job in jobs:
        for pid, spec in (job.bible.get("props") or {}).items():
            spec = spec if isinstance(spec, dict) else {}
            src = _svg_of(job, spec.get("svg"))
            if src is None or not src.is_file():
                continue
            _register(entries, idents, (pid, job_look(job)), sha1(src), pid, job,
                      lambda i, job=job, pid=pid, spec=spec, src=src: _prop_item(lib, job, pid, spec, i, src))
    return entries


def _first_sentence(text: str) -> str:
    para = text.strip().split("\n\n")[0].replace("\n", " ")
    return re.split(r"(?<=[.!?])\s", para, maxsplit=1)[0]


def _plain(markdown: str) -> str:
    """Style prompts are Markdown; the studio shows plain text."""
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), markdown)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\n[ \t]+", " ", text)
    return re.sub(r"^[-*]\s+", "", text, flags=re.M)


def _section(name: str, title: str) -> str:
    try:
        return _plain(styles.section(name, title))
    except ValueError:
        return ""


def _record_studio_look_uses(lib: Path, studio: set[str], jobs: list[Job]) -> None:
    """A studio look keeps its own files, preview, summary, palette and facts; a harvest only adds the stories that use
    it and their frames, after the sample and reference images."""
    for look in studio:
        path = lib / "looks" / look / "item.json"
        data = read_json(path)
        if not isinstance(data, dict):
            continue
        w = Writer(lib, "looks", look)
        mine = sorted((j for j in jobs if job_look(j) == look), key=lambda j: (j.date, j.name), reverse=True)
        frames = []
        for j in [j for j in mine if (j.dir / "final_frames/f02.png").is_file()][:6]:
            url = w.copy(j.dir / "final_frames/f02.png", f"frames_{j.name}.png")
            if url:
                frames.append({"label": j.name, "src": url})
        base = [g for g in data.get("gallery") or [] if "/frames_" not in str(g.get("src"))]
        used = sorted((j.usage() for j in mine), key=lambda u: u.job)
        used.sort(key=lambda u: u.date, reverse=True)
        fresh = {"gallery": base + frames, "used_in": [u.model_dump() for u in used], "uses": len(used),
                 "last_used": used[0].date if used else None}
        if any(data.get(k) != v for k, v in fresh.items()):
            path.write_text(json.dumps({**data, **fresh}, indent=2, ensure_ascii=False), encoding="utf-8")


def harvest_looks(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    studio = studio_ids("looks", lib)
    _record_studio_look_uses(lib, studio, jobs)
    for look in styles.names():
        if look in studio:   # a look made in the studio: its files and item are never rebuilt by a harvest
            continue
        mine = [j for j in jobs if job_look(j) == look]
        tokens = styles.RENDER.get(look, {})
        house, sets = _section(look, "House style"), _section(look, "Sets")
        newest_first = sorted(mine, key=lambda j: (j.date, j.name), reverse=True)
        design = next((j for j in newest_first if j.name.endswith("-design")), None)
        style = (design.bible.get("style") or {}) if design else {}
        palette = [style[k] for k in ("ground", "ink", "accent", "shadow") if isinstance(style.get(k), str)
                   and HEX.match(style[k])]
        w = Writer(lib, "looks", look)
        if design and style:
            w.dir.mkdir(parents=True, exist_ok=True)
            mood = (design.bible.get("story") or {}).get("mood") or ""
            (w.dir / "style.json").write_text(
                json.dumps({"style": style, "mood": mood}, indent=2, ensure_ascii=False), encoding="utf-8")
        frames: list[MediaRef] = []
        for j in [j for j in newest_first if (j.dir / "final_frames/f02.png").is_file()][:6]:
            url = w.copy(j.dir / "final_frames/f02.png", f"frames_{j.name}.png")
            if url:
                frames.append(MediaRef(label=j.name, src=url))
        item = {
            "kind": "looks", "id": look, "name": humanize(look), "look": look,
            "summary": _first_sentence(house), "tags": [], "preview": frames[0].src if frames else None,
            "audio": None, "gallery": [f.model_dump() for f in frames], "palette": palette,
            "facts": _facts([
                ("Grain", "Yes" if tokens.get("grain") else "No"),
                ("Vignette", "Yes" if tokens.get("vignette") else "No"),
                ("Dust", "Yes" if tokens.get("dust") else "No"),
                ("Captions", tokens.get("caption")), ("House style", house), ("Sets", sets),
            ]),
            "origin": "",
        }
        entries[look] = Entry(item, {j.name: j for j in mine})
    return entries


def _voice_takes(jobs: list[Job]) -> dict[str, list[tuple[Path, dict[str, Any], Job]]]:
    found: dict[str, list[tuple[Path, dict[str, Any], Job]]] = {}
    for job in jobs:
        for js in sorted((job.dir / "voice").glob("take_*.json")):
            data = read_json(js)
            audio = next((a for a in (js.with_suffix(".mp3"), js.with_suffix(".wav")) if a.is_file()), None)
            if isinstance(data, dict) and data.get("voice_id") and audio:
                found.setdefault(data["voice_id"], []).append((audio, data, job))
    return found


VOICE_ID_LABELS = ("ElevenLabs voice ID", "Chatterbox voice")


def _chatterbox_voices(lib: Path, taken: set[str], takes: dict[str, list], defaults: set[str],
                       skip: set[str]) -> dict[str, Entry]:
    """The local Chatterbox voices (assets/voices/chatterbox/voices.json), listed whether or not a story has used
    them yet, with the stories that did. Their takes are popped from `takes`."""
    entries: dict[str, Entry] = {}
    for name, meta in chatterbox.catalog().items():
        vid = chatterbox.PREFIX + name
        if vid in skip or not isinstance(meta, dict):
            continue
        item_id = _unique_id(taken, slugify(f"chatterbox-{name}"), "local")
        taken.add(item_id)
        used = takes.pop(vid, [])
        sample = chatterbox.VOICES / str(meta.get("sample") or "")
        audio = Writer(lib, "voices", item_id).copy(sample, "sample.mp3") if meta.get("sample") else None
        item = {
            "kind": "voices", "id": item_id, "name": f"{meta.get('label') or humanize(name)} (Chatterbox)",
            "look": None, "summary": meta.get("summary") or "", "preview": None, "audio": audio, "gallery": [],
            "tags": ["chatterbox", "free"] + (["default"] if vid in defaults else []), "palette": [],
            "facts": _facts([
                ("Chatterbox voice", vid), ("Engine", "Chatterbox, runs on this computer (free)"),
                ("Made from", meta.get("made_from")), ("Takes", len(used) or None),
            ]),
            "origin": "",
        }
        entries[item_id] = Entry(item, {t[2].name: t[2] for t in used})
    return entries


def harvest_voices(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    try:
        cfg = load_config()
    except FileNotFoundError:
        cfg = {}
    defaults = {v for v in [cfg.get("narrator_voice_id"), *(cfg.get("narrator_voice_by_language") or {}).values()] if v}
    entries: dict[str, Entry] = {}
    taken: set[str] = set()
    studio = studio_ids("voices", lib)
    by_vid = {}   # voice id -> studio item id (voices added or designed in the studio)
    for item_id in studio:
        data = read_json(lib / "voices" / item_id / "item.json")
        vid = next((f.get("value") for f in (data or {}).get("facts") or [] if f.get("label") in VOICE_ID_LABELS), None)
        if vid:
            by_vid[vid] = item_id
    takes_by_vid = _voice_takes(jobs)
    entries.update(_chatterbox_voices(lib, taken, takes_by_vid, defaults, set(by_vid)))
    studio_uses: dict[str, dict[str, Job]] = {}
    for vid, takes in takes_by_vid.items():
        if vid in by_vid:   # a studio voice used by a story: record it there, no harvested copy
            studio_uses[by_vid[vid]] = {t[2].name: t[2] for t in takes}
            continue
        local = chatterbox.is_voice(vid)    # a Chatterbox voice no longer in voices.json
        name, blurb = VOICE_NAMES.get(vid, (f"{humanize(chatterbox.name_of(vid))} (Chatterbox)" if local
                                            else f"Voice {vid[:6]}", ""))
        item_id = _unique_id(taken, slugify(name), vid[:6])
        taken.add(item_id)
        newest = max(takes, key=lambda t: t[0].stat().st_mtime)
        w = Writer(lib, "voices", item_id)
        audio = w.copy(newest[0], "sample" + newest[0].suffix)
        item = {
            "kind": "voices", "id": item_id, "name": name, "look": None, "summary": blurb,
            "tags": ["default"] if vid in defaults else [], "preview": None, "audio": audio, "gallery": [],
            "palette": [],
            "facts": _facts([
                (VOICE_ID_LABELS[local], vid), ("Model", newest[1].get("model") or cfg.get("tts_model")),
                ("Tempo", cfg.get("voice_tempo")), ("Takes", len(takes)),
            ]),
            "origin": newest[2].story,
        }
        entries[item_id] = Entry(item, {t[2].name: t[2] for t in takes})
    _record_studio_uses(lib, "voices", studio, studio_uses)
    return entries


def harvest_sounds(lib: Path, jobs: list[Job]) -> dict[str, Entry]:
    picks: dict[int, list[tuple[dict[str, Any], Job]]] = {}
    for job in jobs:
        data = read_json(job.dir / "sound.json") if (job.dir / "sound.json").exists() else None
        for pick in data if isinstance(data, list) else []:
            if isinstance(pick, dict) and pick.get("freesound_id") is not None and pick.get("file"):
                picks.setdefault(pick["freesound_id"], []).append((pick, job))
    entries: dict[str, Entry] = {}
    for fid, group in picks.items():
        pick, job = next(((p, j) for p, j in group if (j.dir / p["file"]).is_file()), (None, None))
        if pick is None:
            continue
        w = Writer(lib, "sounds", str(fid))
        audio = w.copy(job.dir / pick["file"])
        dur = pick.get("duration")
        item = {
            "kind": "sounds", "id": str(fid), "name": Path(pick.get("name") or str(fid)).stem.strip() or str(fid), "look": None,
            "summary": f"by {pick.get('username', '?')} · {pick.get('license', '?')}",
            "tags": sorted({p.get("role") for p, _ in group if p.get("role")})
            + sorted({p.get("query") for p, _ in group if p.get("query")}),
            "preview": None, "audio": audio, "gallery": [], "palette": [],
            "facts": _facts([
                ("Duration", f"{dur:.1f} s" if isinstance(dur, (int, float)) else None),
                ("Author", pick.get("username")), ("License", pick.get("license")),
                ("Freesound page", pick.get("url")),
            ]),
            "origin": job.story,
        }
        entries[str(fid)] = Entry(item, {j.name: j for _, j in group})
    return entries


def _finalize(lib: Path, kind: str, entries: dict[str, Entry]) -> int:
    for item_id, entry in entries.items():
        if item_id in _reserved:
            continue
        used = sorted((j.usage() for j in entry.jobs.values()), key=lambda u: u.job)
        used.sort(key=lambda u: u.date, reverse=True)
        facts = list(entry.item.get("facts") or [])
        if len(entry.hashes) > 1:
            facts.append({"label": "Versions", "value": f"{len(entry.hashes)} drawings; showing the newest"})
        item = LibraryItem(**{**entry.item, "facts": facts, "used_in": used, "uses": len(used),
                              "last_used": used[0].date if used else None})
        folder = lib / kind / item_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "item.json").write_text(item.model_dump_json(indent=2), encoding="utf-8")
    _prune(lib, kind, set(entries))
    return len(entries)


def _prune(lib: Path, kind: str, produced: set[str]) -> None:
    """Remove items an earlier harvest made that this one no longer produces (never ones with a user.json)."""
    record = lib / kind / ".harvested.json"
    before = read_json(record) if record.exists() else None
    for item_id in set(before if isinstance(before, list) else []) - produced:
        folder = lib / kind / item_id
        if folder.is_dir() and Path(item_id).name == item_id and not (folder / "user.json").exists():
            shutil.rmtree(folder)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(sorted(produced)), encoding="utf-8")


def harvest(work: Path | None = None, out: Path | None = None, lib: Path | None = None) -> LibrarySummary:
    work, out, lib = work or WORK, out or OUT, lib or LIB
    lib.mkdir(parents=True, exist_ok=True)
    with open(lib / ".harvest.lock", "a") as lock:     # several stories end a step at once: one harvest at a time
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return _harvest(work, out, lib)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _harvest(work: Path, out: Path, lib: Path) -> LibrarySummary:
    jobs = load_jobs(work, out)
    with_bible = [j for j in jobs if j.bible]
    harvesters = {
        "cast": harvest_cast, "sets": harvest_sets, "props": harvest_props, "looks": harvest_looks,
        "voices": harvest_voices, "sounds": harvest_sounds,
    }
    lib.mkdir(parents=True, exist_ok=True)
    for kind, fn in harvesters.items():
        _reserved.clear()
        _reserved.update(studio_ids(kind, lib))
        _finalize(lib, kind, fn(lib, jobs if kind in ("voices", "sounds") else with_bible))
    (lib / "index.json").write_text(json.dumps({"harvested_at": datetime.now().isoformat(timespec="seconds")}))
    return summary(lib)


def _rig_fits(folder: Path, data: dict) -> bool:
    """The hose file beside a character counts only if it was made from the drawing the item shows now."""
    from reelgen import rig as rigmod
    main = folder / str(data.get("preview") or "").split("?")[0].rsplit("/", 1)[-1]
    try:
        return rigmod.fits(rigmod.load(folder / "hose.json"), main.read_text(encoding="utf-8"))
    except OSError:
        return False


def _load_item(folder: Path) -> LibraryItem:
    data = json.loads((folder / "item.json").read_text(encoding="utf-8"))
    user = read_json(folder / "user.json") if (folder / "user.json").exists() else None
    if isinstance(user, dict):
        data.update({k: user[k] for k in OVERRIDE_KEYS if k in user})
    if (folder / "hose.json").is_file() and _rig_fits(folder, data):
        # a character with a rubber-hose rig (docs/rig.md): say so, and show its pose sheet when there is one
        data["tags"] = ["jointed"] + [t for t in data.get("tags") or [] if t != "jointed"]
        sheet = folder / "rig_sheet.png"
        if sheet.is_file():
            src = f"{URL_PREFIX}/{folder.parent.name}/{folder.name}/rig_sheet.png?v={int(sheet.stat().st_mtime)}"
            data["gallery"] = [g for g in data.get("gallery") or [] if g.get("label") != "Rig poses"] + [
                {"label": "Rig poses", "src": src}]
    return LibraryItem(**data)


def list_items(kind: str, lib: Path | None = None, include_retired: bool = False) -> list[LibraryItem]:
    """Newest first: by last use, and a studio item nobody has used yet by when it was made (so a new drawing
    shows up at the top, above things last used the same day)."""
    base = (lib or LIB) / kind
    paths = sorted(base.glob("*/item.json")) if base.exists() else []
    rows = [(_load_item(p.parent), p.stat().st_mtime) for p in paths]
    if not include_retired:
        rows = [(i, m) for i, m in rows if not i.retired]

    def recency(row: tuple[LibraryItem, float]) -> tuple[str, float]:
        item, mtime = row
        if item.last_used or item.source != "studio":
            return item.last_used or "", 0.0
        return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d"), mtime

    rows.sort(key=lambda r: r[0].name.lower())
    rows.sort(key=recency, reverse=True)
    return [i for i, _ in rows]


def get_item(kind: str, item_id: str, lib: Path | None = None) -> LibraryItem:
    folder = (lib or LIB) / kind / item_id
    if not (folder / "item.json").is_file() or Path(item_id).name != item_id:
        raise KeyError(f"{kind}/{item_id}")
    return _load_item(folder)


def _look_name(lib: Path, look: str) -> str:
    """Display name: a studio look's own name (look.json), else the humanized id."""
    meta = read_json(lib / "looks" / look / "look.json")
    name = meta.get("name") if isinstance(meta, dict) else None
    return name.strip() if isinstance(name, str) and name.strip() else humanize(look)


def summary(lib: Path | None = None) -> LibrarySummary:
    lib = lib or LIB
    kinds = [KindSummary(kind=k, label=KIND_LABELS[k], count=len(list((lib / k).glob("*/item.json"))))
             for k in KINDS]
    index = read_json(lib / "index.json") if (lib / "index.json").exists() else None
    return LibrarySummary(
        kinds=kinds, looks=[LookRef(id=n, name=_look_name(lib, n), status=styles.studio_status(n)) for n in styles.names()],
        harvested_at=index.get("harvested_at") if isinstance(index, dict) else None,
    )


def patch_item(kind: str, item_id: str, patch: ItemPatch, lib: Path | None = None) -> LibraryItem:
    """Merge the given fields into the item's user.json (survives re-harvests) and return the reloaded item."""
    item = get_item(kind, item_id, lib)
    fields = patch.model_dump(exclude_none=True)
    if "name" in fields:
        fields["name"] = fields["name"].strip()
        if not fields["name"]:
            raise ValueError("name can't be empty")
    if "tags" in fields:
        fields["tags"] = [t.strip() for t in fields["tags"] if t and t.strip()]
    return set_override(kind, item.id, lib, **fields)


def set_override(kind: str, item_id: str, lib: Path | None = None, **fields: Any) -> LibraryItem:
    """Write fields into the item's user.json (created if missing) and return the reloaded item."""
    folder = (lib or LIB) / kind / item_id
    user = read_json(folder / "user.json") if (folder / "user.json").exists() else None
    user = {**user, **fields} if isinstance(user, dict) else dict(fields)
    (folder / "user.json").write_text(json.dumps(user, indent=2, ensure_ascii=False), encoding="utf-8")
    return _load_item(folder)


def write_studio_item(kind: str, item: dict[str, Any], lib: Path | None = None) -> LibraryItem:
    """Write item.json for an item made in the studio (never touched by harvest)."""
    data = {**item, "kind": kind, "used_in": [], "uses": 0, "last_used": None, "source": "studio",
            "retired": False}
    model = LibraryItem(**data)
    folder = (lib or LIB) / kind / model.id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "item.json").write_text(model.model_dump_json(indent=2), encoding="utf-8")
    return model
