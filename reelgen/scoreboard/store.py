"""The scoreboard's files: posts linked to stories, per-channel settings (the bar), and every Instagram and YouTube read.

Everything lives under `performance/` (untracked data, like `library/`):

    performance/scoreboard.json                      global settings: the folder recordings are picked up from, models
    performance/recordings.json                      ledger of recordings already read (or ignored)
    performance/_uploads/<name>                      recordings added through the page
    performance/<channel>/scoreboard.json            the channel's settings: accounts, test start, the bar
    performance/<channel>/posts.json                 every posted reel, linked to its story
    performance/<channel>/instagram/<read_id>/read.json   one screen recording's read (+ frames/, covers)
    performance/<channel>/youtube/<read_id>.json     one YouTube Studio read

`REELGEN_SCOREBOARD_ROOT` points the scoreboard at another checkout's data (a test copy of the studio in a worktree,
whose own `performance/`, `library/` and `work/` are empty).
"""
from __future__ import annotations

import difflib
import fcntl
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from reelgen.config import ROOT
from reelgen.job import StageError

class ScoreError(ValueError, StageError):
    """A plain-English problem for the creator: a 400 from the API (ValueError comes first), and a clean one-line
    error in a studio task (the worker prints StageError messages as they are)."""


MECHANICS = ("none", "spot_it", "pov_choice", "comments_decide", "guess")
BROWSERS = ("chrome", "edge")
READ_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}(-\d+)?$")
POST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")

GLOBAL_DEFAULTS: dict[str, Any] = {
    "watch_folder": "~/Downloads",
    "pattern": "ScreenRecording_*.MP4",
    # the first pass reads every distinct frame; the check pass re-reads only frames whose numbers disagree
    "vision_model": "claude-haiku-5-5",
    "check_model": "claude-sonnet-5-5",
}
BAR_DEFAULTS: dict[str, Any] = {"set_at": None, "multiple": 3.0, "floor_per_1k": 1.0, "baseline": None}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def data_root() -> Path:
    return Path(os.environ.get("REELGEN_SCOREBOARD_ROOT") or ROOT)


def perf_dir() -> Path:
    return data_root() / "performance"


def channel_dir(cid: str) -> Path:
    if not isinstance(cid, str) or not CHANNEL_RE.match(cid):
        raise KeyError(cid)
    return perf_dir() / cid


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def locked(name: str = "posts") -> Iterator[None]:
    """A cross-process lock: the studio API and worker processes both change posts.json."""
    perf_dir().mkdir(parents=True, exist_ok=True)
    with open(perf_dir() / f".{name}.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def slug(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:limit].strip("-")
    return s or "reel"


def norm_text(text: str | None) -> str:
    """Cover text compared loosely: lowercase letters and digits, single spaces."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def similar(a: str | None, b: str | None) -> float:
    a, b = norm_text(a), norm_text(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ------------------------------------------------------------------------------------------------ channels, stories


def channels() -> list[dict[str, Any]]:
    """The studio's channels (library/channels/*.json): id, name, language, genre, accounts."""
    out = []
    folder = data_root() / "library" / "channels"
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        c = read_json(p)
        if isinstance(c, dict) and isinstance(c.get("id"), str) and CHANNEL_RE.match(c["id"]):
            out.append({"id": c["id"], "name": c.get("name") or c["id"], "language": c.get("language"),
                        "genre": c.get("genre"), "accounts": c.get("accounts") or {}})
    return sorted(out, key=lambda c: (str(c["name"]).lower(), c["id"]))


def channel(cid: str) -> dict[str, Any]:
    for c in channels():
        if c["id"] == cid:
            return c
    raise KeyError(cid)


def stories(cid: str | None = None) -> list[dict[str, Any]]:
    """Studio stories (work/<id>/story.json): id, title, channel, format, mechanic. `cid` keeps one channel's stories
    and those without a channel."""
    out = []
    work = data_root() / "work"
    for f in sorted(work.glob("*/story.json")) if work.is_dir() else []:
        s = read_json(f)
        if not isinstance(s, dict):
            continue
        ch = s.get("channel")
        if cid and ch not in (cid, None):
            continue
        out.append({"id": f.parent.name, "title": s.get("title") or f.parent.name, "channel": ch,
                    "format": s.get("format") or "story", "mechanic": s.get("mechanic") or "none"})
    return out


def story(sid: str | None) -> dict[str, Any] | None:
    """A studio story with what it was posted with: format, mechanic, and part 1's caption and pinned comment
    (script.json, else the part's folder: the writers' room writes both, ADR 0045)."""
    if not sid:
        return None
    work = data_root() / "work"
    s = read_json(work / sid / "story.json")
    if not isinstance(s, dict):
        return None
    script = read_json(work / sid / "script.json", {})
    parts = script.get("parts") if isinstance(script, dict) else None
    part = parts[0] if isinstance(parts, list) and parts and isinstance(parts[0], dict) else {}
    pj = read_json(work / f"{sid}-p1" / "part.json", {})
    pj = pj if isinstance(pj, dict) else {}
    return {"id": sid, "title": s.get("title") or sid, "channel": s.get("channel"),
            "format": s.get("format") or "story", "mechanic": s.get("mechanic") or "none",
            "caption": str(part.get("caption") or pj.get("caption") or ""),
            "pinned_comment": str(part.get("pinned_comment") or pj.get("pinned_comment") or "")}


# ------------------------------------------------------------------------------------------------------ settings


def global_settings() -> dict[str, Any]:
    data = read_json(perf_dir() / "scoreboard.json", {})
    return {**GLOBAL_DEFAULTS, **(data if isinstance(data, dict) else {})}


def save_global_settings(patch: dict[str, Any]) -> dict[str, Any]:
    with locked("settings"):
        cur = global_settings()
        cur.update({k: v for k, v in (patch or {}).items() if k in GLOBAL_DEFAULTS})
        write_json(perf_dir() / "scoreboard.json", cur)
    return cur


def settings(cid: str) -> dict[str, Any]:
    """The channel's scoreboard settings with every key present."""
    raw = read_json(channel_dir(cid) / "scoreboard.json", {})
    raw = raw if isinstance(raw, dict) else {}
    try:
        ch = channel(cid)
    except KeyError:
        ch = {"accounts": {}}
    ig = raw.get("instagram") or {}
    yt = raw.get("youtube") or {}
    test = raw.get("test") or {}
    bar = {**BAR_DEFAULTS, **(raw.get("bar") or {})}
    return {
        "channel": cid,
        "instagram": {"handle": (ig.get("handle") or (ch["accounts"].get("instagram") or "")).lstrip("@") or None},
        "youtube": {"channel_id": yt.get("channel_id") or None,
                    "browser": yt.get("browser") if yt.get("browser") in BROWSERS else None},
        "test": {"started": test.get("started") or None},
        "bar": bar,
    }


def save_settings(cid: str, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial settings dict (instagram / youtube / test / bar sections) and save."""
    with locked("settings"):
        cur = settings(cid)
        for section in ("instagram", "youtube", "test", "bar"):
            if isinstance((patch or {}).get(section), dict):
                cur[section] = {**cur[section], **patch[section]}
        yt = cur["youtube"]
        if yt.get("browser") not in (None, *BROWSERS):
            raise ValueError(f"The browser is {' or '.join(BROWSERS)}")
        if yt.get("channel_id") and not re.match(r"^UC[\w-]{22}$", yt["channel_id"]):
            raise ValueError("A YouTube channel id starts with UC and has 24 characters")
        started = cur["test"].get("started")
        if started and not re.match(r"^\d{4}-\d{2}-\d{2}$", started):
            raise ValueError("The test start is a date like 2026-11-27")
        write_json(channel_dir(cid) / "scoreboard.json", cur)
    return cur


# --------------------------------------------------------------------------------------------------------- posts


def _posts_path(cid: str) -> Path:
    return channel_dir(cid) / "posts.json"


def posts(cid: str) -> list[dict[str, Any]]:
    data = read_json(_posts_path(cid), {})
    rows = data.get("posts") if isinstance(data, dict) else None
    return [p for p in rows or [] if isinstance(p, dict) and p.get("id")]


def _save_posts(cid: str, rows: list[dict[str, Any]]) -> None:
    write_json(_posts_path(cid), {"version": 1, "posts": rows})


def get_post(cid: str, pid: str) -> dict[str, Any]:
    for p in posts(cid):
        if p["id"] == pid:
            return p
    raise KeyError(pid)


def _clean_post(data: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    """A post as saved, every key present; ValueError with a plain message."""
    d = {**(old or {}), **(data or {})}
    title = str(d.get("title") or "").strip()
    if not 1 <= len(title) <= 120:
        raise ValueError("A post title is 1 to 120 characters")
    mech = d.get("mechanic")
    if mech not in (None, *MECHANICS):
        raise ValueError(f"Unknown mechanic {mech!r} (use {', '.join(MECHANICS)})")
    fmt = d.get("format")
    if fmt is not None and (not isinstance(fmt, str) or not re.match(r"^[a-z][a-z_]{1,30}$", fmt)):
        raise ValueError("A format is a lowercase word like story or list")
    ig = {**{"url": None, "code": None, "covers": [], "length_s": None}, **(d.get("instagram") or {})}
    url = (ig.get("url") or "").strip() or None
    if url:
        m = re.search(r"instagram\.com/(?:[\w.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]+)", url)
        if not m:
            raise ValueError("That doesn't look like an Instagram reel link")
        ig["code"] = m.group(1)
        url = f"https://www.instagram.com/reel/{m.group(1)}/"
    ig["url"] = url
    ig["covers"] = [str(c).strip() for c in ig.get("covers") or [] if str(c).strip()][:10]
    yt = {**{"id": None}, **(d.get("youtube") or {})}
    yid = (yt.get("id") or "").strip() or None
    if yid:
        m = re.search(r"(?:shorts/|v=|youtu\.be/|^)([A-Za-z0-9_-]{11})(?:[?&/#]|$)", yid)
        if not m:
            raise ValueError("A YouTube video id has 11 characters (or paste the Shorts link)")
        yid = m.group(1)
    yt["id"] = yid
    before = d.get("before_test")
    if before not in (None, True, False):
        raise ValueError("before_test is true, false or empty")
    return {
        "id": d["id"], "title": title, "story": d.get("story") or None, "job": d.get("job") or None,
        "format": fmt, "mechanic": mech, "before_test": before, "posted_at": d.get("posted_at") or None,
        "instagram": ig, "youtube": yt, "notes": str(d.get("notes") or "")[:1000],
        "created_at": d.get("created_at") or now_iso(), "updated_at": now_iso(),
    }


def create_post(cid: str, data: dict[str, Any]) -> dict[str, Any]:
    with locked():
        rows = posts(cid)
        taken = {p["id"] for p in rows}
        pid = data.get("id") or slug(data.get("title") or "reel")
        if not POST_ID_RE.match(pid):
            raise ValueError("A post id is lowercase letters, digits and dashes")
        base, n = pid, 2
        while pid in taken:
            pid, n = f"{base}-{n}", n + 1
        post = _clean_post({**data, "id": pid})
        rows.append(post)
        _save_posts(cid, rows)
    return post


def update_post(cid: str, pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    with locked():
        rows = posts(cid)
        for i, p in enumerate(rows):
            if p["id"] == pid:
                merged = dict(patch or {})
                for k in ("instagram", "youtube"):   # nested sections merge rather than replace
                    if isinstance(merged.get(k), dict):
                        merged[k] = {**(p.get(k) or {}), **merged[k]}
                rows[i] = _clean_post({**merged, "id": pid}, p)
                _save_posts(cid, rows)
                return rows[i]
    raise KeyError(pid)


def delete_post(cid: str, pid: str) -> None:
    with locked():
        rows = posts(cid)
        keep = [p for p in rows if p["id"] != pid]
        if len(keep) == len(rows):
            raise KeyError(pid)
        _save_posts(cid, keep)


def match_post(cid: str, cover: str | None, length_s: float | None = None, min_ratio: float = 0.72) -> str | None:
    """The post whose Instagram cover text best matches (lengths, when both known, within 2.5 s)."""
    best, best_r = None, 0.0
    for p in posts(cid):
        ig = p.get("instagram") or {}
        if length_s and ig.get("length_s") and abs(float(ig["length_s"]) - float(length_s)) > 2.5:
            continue
        for c in [*(ig.get("covers") or []), p.get("title")]:
            r = similar(cover, c)
            if r > best_r:
                best, best_r = p["id"], r
    return best if best_r >= min_ratio else None


def match_post_any(cid: str, texts: list[str | None], length_s: float | None = None) -> str | None:
    """The first post matched by any of these texts (the cover first, then the insights thumbnail's caption)."""
    for t in texts:
        pid = match_post(cid, t, length_s) if t else None
        if pid:
            return pid
    return None


def match_or_create_post(cid: str, cover: str | None, length_s: float | None, title: str | None = None,
                         thumb: str | None = None) -> str:
    """The post an Instagram reel belongs to; a new post (not linked to a story yet) when none matches. The post
    remembers both texts: a later recording may show only the insights thumbnail (its caption is another frame of the
    reel than the cover)."""
    texts = [t for t in (cover, thumb) if t]
    with locked("match"):
        pid = match_post_any(cid, texts, length_s)
        if pid:
            p = get_post(cid, pid)
            ig = p.get("instagram") or {}
            known = list(ig.get("covers") or [])
            for t in texts:
                if all(similar(t, c) < 0.95 for c in known):
                    known.append(t)
            patch: dict[str, Any] = {}
            if known != list(ig.get("covers") or []):
                patch["covers"] = known
            if length_s and not ig.get("length_s"):
                patch["length_s"] = length_s
            if patch:
                update_post(cid, pid, {"instagram": patch})
            return pid
        name = (title or cover or thumb or "Instagram reel").strip()[:120]
        return create_post(cid, {"title": name, "instagram": {"covers": texts, "length_s": length_s}})["id"]


# ---------------------------------------------------------------------------------------------------------- reads


def new_read_id(when: datetime, taken: set[str]) -> str:
    rid = when.strftime("%Y-%m-%d_%H%M%S")
    base, n = rid, 2
    while rid in taken:
        rid, n = f"{base}-{n}", n + 1
    return rid


def ig_dir(cid: str) -> Path:
    return channel_dir(cid) / "instagram"


def ig_read_dir(cid: str, rid: str) -> Path:
    if not READ_ID_RE.match(rid or ""):
        raise KeyError(rid)
    return ig_dir(cid) / rid


def ig_reads(cid: str) -> list[dict[str, Any]]:
    """Every Instagram read of the channel, oldest recording first."""
    out = []
    folder = ig_dir(cid)
    for f in sorted(folder.glob("*/read.json")) if folder.is_dir() else []:
        r = read_json(f)
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    return sorted(out, key=lambda r: (r.get("recorded_at") or "", r["id"]))


def ig_read(cid: str, rid: str) -> dict[str, Any]:
    r = read_json(ig_read_dir(cid, rid) / "read.json")
    if not isinstance(r, dict):
        raise KeyError(rid)
    return r


def save_ig_read(cid: str, read: dict[str, Any]) -> dict[str, Any]:
    """Write `read` (its `id` set by the caller with new_read_id) to instagram/<id>/read.json."""
    write_json(ig_read_dir(cid, read["id"]) / "read.json", read)
    return read


def assign_ig_reel(cid: str, rid: str, key: str, pid: str | None) -> dict[str, Any]:
    """Point one reel of an Instagram read at another post (or none)."""
    if pid is not None:
        get_post(cid, pid)
    read = ig_read(cid, rid)
    for reel in read.get("reels") or []:
        if reel.get("key") == key:
            reel["post"] = pid
            save_ig_read(cid, read)
            return read
    raise KeyError(key)


def yt_dir(cid: str) -> Path:
    return channel_dir(cid) / "youtube"


def yt_reads(cid: str) -> list[dict[str, Any]]:
    out = []
    folder = yt_dir(cid)
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        r = read_json(f)
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    return sorted(out, key=lambda r: (r.get("read_at") or "", r["id"]))


def save_yt_read(cid: str, read: dict[str, Any]) -> dict[str, Any]:
    if not READ_ID_RE.match(read.get("id") or ""):
        raise ValueError("bad read id")
    write_json(yt_dir(cid) / f"{read['id']}.json", read)
    return read


# --------------------------------------------------------------------------------------------- recordings ledger


def ledger() -> dict[str, Any]:
    data = read_json(perf_dir() / "recordings.json", {})
    files = data.get("files") if isinstance(data, dict) else None
    return files if isinstance(files, dict) else {}


def ledger_key(path: Path) -> str:
    """A recording is known by its name and size (the same file copied elsewhere is still the same recording)."""
    st = Path(path).stat()
    return f"{Path(path).name}|{st.st_size}"


def ledger_set(key: str, **fields: Any) -> dict[str, Any]:
    with locked("ledger"):
        files = ledger()
        files[key] = {**files.get(key, {}), **fields, "at": now_iso()}
        write_json(perf_dir() / "recordings.json", {"version": 1, "files": files})
        return files[key]
