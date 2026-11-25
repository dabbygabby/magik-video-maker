"""The reel finder: looks for winning reels in a channel's genre, screens them cheaply and keeps a shortlist per channel.

    python finder.py run <channel> [--channels DIR]     # one search pass (writes finder/<channel>/candidates.json)
    python finder.py channels [--channels DIR]
    python finder.py research-profile
    python finder.py show <channel>                      # the top 20 new candidates

Where reels come from: YouTube Shorts searches (search words), the Shorts tabs of seed channels, and Instagram seed
creators (read through the Edge profile named "Research", never the creator's own channel login). Cheap checks come
first (views, length, age, compilations, reposts), then three of YouTube's own frames and the title go to one small
Claude call per candidate (how it is made, narrated or not, language, genre, fit). The creator approves from the
shortlist; approving queues the reel as a normal study job.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.cookiejar import MozillaCookieJar
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import claude_call  # noqa: E402
import fetch  # noqa: E402
import genres  # noqa: E402

FINDER = Path(__file__).resolve().parent.parent / "finder"
CAND_RE = re.compile(r"^(yt|ig)-[A-Za-z0-9_-]{5,40}$")
CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
MODEL = "claude-sonnet-5-5"
YT_DELAY = 1.0
IG_DELAY = 8.0
EDGE_DIR = Path.home() / "Library" / "Application Support" / "Microsoft Edge"
DESKTOP_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0.0.0 Safari/537.36")
IG_APP_ID = "936619743392459"
SHORTS_FILTER = "&sp=EgIQCQ%253D%253D"

JOBS_DIR = None  # tests point it at a temp jobs folder; None means runner.JOBS
RUN = fetch.run_ytdlp  # tests replace it
CALL = claude_call.ask  # tests replace it: CALL(blocks, schema, model=...) -> {"data", ...}
SLEEP = time.sleep  # tests replace it


def NOW() -> datetime:  # tests replace it
    return datetime.now().astimezone()


def run_ytdlp(args, timeout: int = 300, cwd=None):
    return RUN(args, timeout=timeout, cwd=cwd)


def HTTP_GET(url: str) -> bytes:  # tests replace it
    req = urllib.request.Request(url, headers={"User-Agent": DESKTOP_UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def HTTP_JSON(url: str, data=None, headers=None, jar=None) -> dict:  # tests replace it
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {})
    handlers = [urllib.request.HTTPCookieProcessor(jar)] if jar is not None else []
    with urllib.request.build_opener(*handlers).open(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


# ------------------------------------------------------------------ small helpers

def _iso(dt: datetime | None = None) -> str:
    return (dt or NOW()).isoformat(timespec="seconds")


def _read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _int(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def compact(n) -> str:
    """48000 -> "48K", 1200000 -> "1.2M"."""
    n = float(n)
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            v = round(n / size, 1)
            return (f"{v:.1f}".rstrip("0").rstrip(".")) + suffix
    return str(int(n))


def _clock(seconds) -> str:
    s = int(round(seconds))
    return f"{s} s" if s < 60 else f"{s // 60}:{s % 60:02d}"


def _median(values: list) -> int | None:
    vals = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return int(statistics.median(vals)) if vals else None


def _parse_date(text) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.astimezone()


def code_of(c: dict) -> str:
    """The code a reel has in the study: yt-<id> for YouTube, the bare shortcode for Instagram."""
    return f"yt-{c['video_id']}" if c.get("platform") == "youtube" else str(c.get("video_id"))


def _cand_id(platform: str, video_id: str) -> str:
    return f"{'yt' if platform == 'youtube' else 'ig'}-{video_id}"


# ------------------------------------------------------------------ channels

def _channels_dir(channels_dir=None) -> Path:
    return Path(channels_dir or genres.CHANNELS_DIR)


def load_channels(channels_dir=None) -> list[dict]:
    out = []
    try:
        files = sorted(_channels_dir(channels_dir).glob("*.json"))
    except OSError:
        files = []
    for f in files:
        ch = _read(f)
        if isinstance(ch, dict) and isinstance(ch.get("id"), str) and ch["id"]:
            out.append(ch)
    return sorted(out, key=lambda c: c["id"])


def channel(cid: str, channels_dir=None) -> dict | None:
    return next((c for c in load_channels(channels_dir) if c["id"] == cid), None)


NUMBERS = {"min_s": 20, "max_s": 120, "max_age_days": 365, "min_views": 10000, "min_vs_usual": 0.7, "per_word": 25,
           "per_seed": 10, "usual_reels": 30, "max_detail": 80, "per_ig_seed": 12}


def _strings(x) -> list[str]:
    return [s.strip() for s in x if isinstance(s, str) and s.strip()] if isinstance(x, list) else []


def settings_of(ch: dict) -> dict:
    f = (ch or {}).get("finder")
    f = f if isinstance(f, dict) else {}
    out: dict = {"search_words": _strings(f.get("search_words")), "seed_instagram": _strings(f.get("seed_instagram")),
                 "seed_youtube": _strings(f.get("seed_youtube")), "weekly_cap": 10}
    cap = f.get("weekly_cap")
    if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 0:
        out["weekly_cap"] = cap
    for k, default in NUMBERS.items():
        v = f.get(k)
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
        out[k] = (type(default)(v) if isinstance(default, int) else float(v)) if ok else default
    return out


# ------------------------------------------------------------------ the Research Edge profile

def _forbidden_folders() -> set[str]:
    own = fetch.COOKIES.split(":", 1)[1] if ":" in fetch.COOKIES else ""
    return {"Profile 1", own} - {""}


def _forbidden(folder: str) -> bool:
    return folder in _forbidden_folders() or folder.strip().lower() == "profile 1"


def research_profile(edge_dir=None) -> dict:
    """The Edge profile named "Research" (the creator's own channel login is never used for research)."""
    base = Path(edge_dir or EDGE_DIR)
    names: dict[str, str] = {}
    state = _read(base / "Local State")
    cache = ((state or {}).get("profile") or {}).get("info_cache") if isinstance(state, dict) else None
    for folder, info in (cache or {}).items() if isinstance(cache, dict) else []:
        if isinstance(info, dict) and isinstance(info.get("name"), str):
            names[folder] = info["name"]
    try:
        prefs = sorted(base.glob("*/Preferences"))
    except OSError:
        prefs = []
    for p in prefs:
        data = _read(p)
        name = ((data or {}).get("profile") or {}).get("name") if isinstance(data, dict) else None
        if isinstance(name, str) and name:
            names[p.parent.name] = name
    matches = sorted(f for f, n in names.items() if n.strip().lower() == "research")
    ok = [f for f in matches if not _forbidden(f)]
    if ok:
        return {"ready": True, "folder": ok[0], "name": names[ok[0]],
                "why": 'Instagram seed creators are read through the Edge profile "Research"'}
    if matches:
        return {"ready": False, "folder": None, "name": None,
                "why": f'The Edge profile named "Research" is the folder "{matches[0]}", which is the creator\'s own '
                       "channel login, so it is not used. Make a separate Edge profile for research."}
    return {"ready": False, "folder": None, "name": None,
            "why": 'No Edge profile named "Research" yet, so Instagram seed creators are skipped and only YouTube is '
                   "searched. Make one in Edge, log in to the research Instagram account there, then find reels again."}


# ------------------------------------------------------------------ state files

def _cdir(cid: str, finder_dir=None) -> Path:
    if not CHANNEL_RE.match(str(cid)):
        raise ValueError(f"not a channel id: {cid!r}")
    return Path(finder_dir or FINDER) / cid


def load_state(cid: str, finder_dir=None) -> dict:
    data = _read(_cdir(cid, finder_dir) / "candidates.json")
    data = data if isinstance(data, dict) else {}
    out = {"channel": cid, "updated_at": None, "instagram": {"ran": False, "why": ""}, "last_run": None,
           "creators": {}, "candidates": [], "screened_out": {}}
    out.update({k: v for k, v in data.items() if k in out and v is not None})
    out["channel"] = cid
    return out


def save_state(cid: str, state: dict, finder_dir=None) -> None:
    state["updated_at"] = _iso()
    _write(_cdir(cid, finder_dir) / "candidates.json", state)


def frame_path(cid: str, cand_id: str, n: int, finder_dir=None) -> Path | None:
    if not CHANNEL_RE.match(str(cid)) or not CAND_RE.match(str(cand_id)) or n not in (1, 2, 3):
        return None
    p = Path(finder_dir or FINDER) / cid / "frames" / cand_id / f"{n}.jpg"
    return p if p.is_file() else None


def comments_path(cid: str, cand_id: str, finder_dir=None) -> Path:
    if not CHANNEL_RE.match(str(cid)) or not CAND_RE.match(str(cand_id)):
        raise ValueError(f"not a valid channel or candidate id: {cid!r} {cand_id!r}")
    return Path(finder_dir or FINDER) / cid / "comments" / f"{cand_id}.json"


# ------------------------------------------------------------------ YouTube search

_VIEWS = re.compile(r",\s*([\d][\d.,]*)\s*(thousand|million|billion|[KMB])?\s*views?\b", re.I)
_MULT = {"": 1, "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}


def parse_lockup_text(text: str) -> tuple[str, int | None]:
    """"Title #tag, 81 million views - play Short" -> ("Title #tag", 81000000)."""
    text = re.sub(r"\s*-\s*play short\s*$", "", str(text or ""), flags=re.I).strip()
    last = None
    for last in _VIEWS.finditer(text):
        pass
    if last is None:
        return text, None
    try:
        n = float(last.group(1).replace(",", ""))
    except ValueError:
        return text, None
    return text[:last.start()].strip(), int(round(n * _MULT[(last.group(2) or "").lower()]))


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def lockups_from_dump(text: str) -> list[dict]:
    i = text.find("{")
    if i < 0:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(text[i:])
    except ValueError:
        return []
    out = []
    for d in _walk(data):
        lk = d.get("shortsLockupViewModel")
        if not isinstance(lk, dict):
            continue
        try:
            vid = lk["onTap"]["innertubeCommand"]["reelWatchEndpoint"]["videoId"]
        except (KeyError, TypeError):
            continue
        if not isinstance(vid, str) or not vid:
            continue
        title, views = parse_lockup_text(lk.get("accessibilityText") or "")
        out.append({"video_id": vid, "title": title, "views_hint": views})
    return out


def _stdout_json(p) -> dict:
    try:
        data = json.loads(p.stdout or "")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _entries(info: dict) -> list[dict]:
    return [e for e in info.get("entries") or [] if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"]]


def _yt_candidate(vid: str, title, views_hint, found_by: str) -> dict:
    return {"platform": "youtube", "video_id": vid, "title": title or "", "views_hint": views_hint,
            "found_by": [found_by], "url": fetch.youtube_url(vid)}


def youtube_search(word: str, limit: int) -> list[dict]:
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(word) + SHORTS_FILTER
    found: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="finder-search-") as tmp:
        p = run_ytdlp(fetch.youtube_args() + ["--flat-playlist", "--write-pages", "-I", "1:100", "-J", url],
                      timeout=180, cwd=tmp)
        for e in _entries(_stdout_json(p)):
            found[e["id"]] = {"video_id": e["id"], "title": e.get("title") or "", "views_hint": _int(e.get("view_count"))}
        for f in sorted(Path(tmp).glob("*.dump")):
            for lk in lockups_from_dump(f.read_text(encoding="utf-8", errors="ignore")):
                old = found.get(lk["video_id"])
                if old is None:
                    found[lk["video_id"]] = lk
                else:
                    old["title"] = old.get("title") or lk["title"]
                    if old.get("views_hint") is None:
                        old["views_hint"] = lk["views_hint"]
    rows = sorted(found.values(), key=lambda r: -(r.get("views_hint") or -1))[:max(0, int(limit))]
    return [_yt_candidate(r["video_id"], r["title"], r["views_hint"], f"search: {word}") for r in rows]


def _shorts_url(who: str) -> str:
    who = str(who).strip()
    if who.startswith("http"):
        return who.rstrip("/") if who.rstrip("/").endswith("/shorts") else who.rstrip("/") + "/shorts"
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", who):
        return f"https://www.youtube.com/channel/{who}/shorts"
    return f"https://www.youtube.com/{'@' + who.lstrip('@')}/shorts"


def _shorts_listing(who: str, n: int) -> list[dict]:
    p = run_ytdlp(fetch.youtube_args() + ["-J", "--flat-playlist", "-I", f"1:{max(1, int(n))}", _shorts_url(who)],
                  timeout=120)
    return _entries(_stdout_json(p))


def youtube_seed(handle: str, limit: int, usual_n: int) -> tuple[list[dict], dict]:
    """A channel's Shorts tab -> (the shorts that beat its median, {"median", "n"})."""
    entries = _shorts_listing(handle, max(usual_n, limit))
    views = [_int(e.get("view_count")) for e in entries]
    known = [v for v in views if v is not None]
    usual = {"median": _median(known), "n": len(known)}
    med = usual["median"]
    rows = []
    for e, v in zip(entries, views):
        if med and v is not None and v / med >= 1.0:
            rows.append((v / med, e, v))
    rows.sort(key=lambda r: -r[0])
    return [_yt_candidate(e["id"], e.get("title"), v, f"seed: {handle}") for _, e, v in rows[:max(0, int(limit))]], usual


def creator_usual(who: str, n: int, creators: dict | None = None, now: datetime | None = None) -> dict:
    """A creator's usual Shorts views: the median over the Shorts tab; remembered in `creators` for 7 days."""
    key = f"yt:{who}"
    now = now or NOW()
    hit = (creators or {}).get(key)
    if isinstance(hit, dict) and hit.get("at"):
        at = _parse_date(hit["at"])
        if at and now - at < timedelta(days=7):
            return {"median": hit.get("median"), "n": hit.get("n") or 0}
    known = [v for v in (_int(e.get("view_count")) for e in _shorts_listing(who, n)) if v is not None]
    out = {"median": _median(known), "n": len(known)}
    if creators is not None:
        creators[key] = {**out, "at": _iso(now)}
    return out


def youtube_details(video_id: str, log=print) -> dict | None:
    try:
        p = run_ytdlp(fetch.youtube_args() + ["--skip-download", "-J", fetch.youtube_url(video_id)], timeout=120)
        info = _stdout_json(p)
        if getattr(p, "returncode", 0) != 0 or not info:
            log(f"details failed for {video_id}: {(getattr(p, 'stderr', '') or '')[-120:].strip()}")
            return None
        return fetch.stats_from_youtube(info)
    except Exception as exc:  # noqa: BLE001
        log(f"details failed for {video_id}: {exc}")
        return None


# ------------------------------------------------------------------ Instagram seeds

def instagram_seed(handle: str, folder: str, limit: int) -> tuple[list[dict], dict]:
    """An Instagram creator's reels, read with the Research profile's login -> (candidates that beat the median, usual)."""
    if _forbidden(str(folder)):
        raise ValueError(f"the Edge profile {folder!r} is the creator's own channel login: not used for research")
    h = str(handle).strip().lstrip("@").rstrip("/").split("/")[-1]
    with tempfile.TemporaryDirectory(prefix="finder-ig-") as tmp:
        jar_path = Path(tmp) / "cookies.txt"
        SLEEP(IG_DELAY)
        try:  # yt-dlp saves the jar on exit even when its extractor fails
            run_ytdlp(["--no-update", "--cookies-from-browser", f"edge:{folder}", "--cookies", str(jar_path),
                       "--skip-download", "--flat-playlist", f"https://www.instagram.com/{h}/"], timeout=120, cwd=tmp)
        except Exception:  # noqa: BLE001
            pass
        jar = MozillaCookieJar(str(jar_path))
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except (OSError, ValueError):
            pass
    headers = {"X-IG-App-ID": IG_APP_ID, "User-Agent": DESKTOP_UA}
    csrf = next((c.value for c in jar if c.name == "csrftoken"), None)
    if csrf:
        headers["X-CSRFToken"] = csrf
    SLEEP(IG_DELAY)
    prof = HTTP_JSON("https://www.instagram.com/api/v1/users/web_profile_info/?username=" + urllib.parse.quote(h),
                     headers=headers, jar=jar)
    uid = (((prof or {}).get("data") or {}).get("user") or {}).get("id")
    if not uid:
        raise RuntimeError(f"Instagram gave no profile for @{h}: is the Research profile logged in?")
    SLEEP(IG_DELAY)
    clips = HTTP_JSON("https://www.instagram.com/api/v1/clips/user/",
                      data={"target_user_id": uid, "page_size": limit, "include_feed_video": "true"},
                      headers=headers, jar=jar)
    medias = [i.get("media") for i in (clips or {}).get("items") or [] if isinstance(i, dict) and isinstance(i.get("media"), dict)]
    rows = []
    for m in medias:
        code = m.get("code")
        if not isinstance(code, str) or not code:
            continue
        st = fetch.stats_from_media(m)
        cap = (m.get("caption") or {}).get("text") if isinstance(m.get("caption"), dict) else ""
        thumb = ((m.get("image_versions2") or {}).get("candidates") or [{}])[0].get("url")
        rows.append((code, st, str(cap or ""), thumb))
    plays = [st.get("views") for _, st, _, _ in rows]
    med = _median([v for v in plays if v is not None])
    usual = {"median": med, "n": len([v for v in plays if v is not None])}
    out = []
    for code, st, cap, thumb in rows:
        v = st.get("views")
        if not med or v is None or v / med < 1.0:
            continue
        first = cap.strip().splitlines()[0][:120] if cap.strip() else ""
        c = {"platform": "instagram", "video_id": code, "title": first, "views_hint": v, "found_by": [f"seed: @{h}"],
             "url": f"https://www.instagram.com/reel/{code}/", "thumbnail": thumb, "caption": cap, "detailed": True,
             "usual_views": med, "usual_n": usual["n"]}
        c["_stats"] = st
        out.append((v / med, c))
    out.sort(key=lambda r: -r[0])
    return [c for _, c in out[:max(0, int(limit))]], usual


# ------------------------------------------------------------------ known reels

def known_codes(jobs=None) -> set[str]:
    jobs = jobs or JOBS_DIR
    if jobs is None:
        import runner  # noqa: PLC0415
        jobs = runner.JOBS
    known: set[str] = set()
    for f in sorted(Path(jobs).glob("*/job.json")):
        j = _read(f)
        if not isinstance(j, dict):
            continue
        src = j.get("source") if isinstance(j.get("source"), dict) else {}
        meta = j.get("meta") if isinstance(j.get("meta"), dict) else {}
        if src.get("shortcode"):
            known.add(str(src["shortcode"]))
        for _, code in fetch.find_links(f"{src.get('url') or ''} {meta.get('url') or ''}"):
            known.add(code)
    return known


# ------------------------------------------------------------------ screening

COMPILATION = re.compile(r"\bcompilation|\ball parts\b|\bpart\s*1\s*(?:-|–|to)\s*\d|\bmashup\b|\bbest of\b", re.I)
REPOST = re.compile(r"\brepost|\bre-?upload|\bcredits?\s*(?::|-|to\b|goes)|\bvia @|not my (?:video|content)|"
                    r"all rights (?:go|belong)|copyright disclaimer|fair use|dm (?:for|me for) (?:credit|removal)", re.I)


def flat_screen(c: dict, settings: dict, known: set[str], seen: set[str] | None = None) -> list[str]:
    """The checks that need only the search listing (before details are fetched)."""
    why = []
    if code_of(c) in known:
        why.append("already in the study")
    if seen and c.get("id") in seen:
        why.append("already in this channel's shortlist")
    hint = c.get("views_hint")
    if hint is not None and hint < settings["min_views"]:
        why.append(f"fewer than {compact(settings['min_views'])} views")
    return why


def screen(c: dict, settings: dict, now: datetime, known: set[str]) -> list[str]:
    why = []
    if code_of(c) in known:
        why.append("already in the study")
    d = c.get("duration")
    if isinstance(d, (int, float)):
        if d < settings["min_s"]:
            why.append(f"too short ({_clock(d)})")
        elif d > settings["max_s"]:
            why.append(f"too long ({_clock(d)})")
    posted = _parse_date(c.get("posted"))
    if posted and (now - posted).days > settings["max_age_days"]:
        why.append(f"older than {round(settings['max_age_days'] / 30.4)} months (posted {c['posted']})")
    views = c.get("views")
    if views is None:
        why.append("views unknown")
    else:
        if views < settings["min_views"]:
            why.append(f"fewer than {compact(settings['min_views'])} views")
        usual = c.get("usual_views")
        if usual and views / usual < settings["min_vs_usual"]:
            why.append(f"below the creator's usual views ({views / usual:.1f}×)")
    text = f"{c.get('title') or ''} {c.get('caption') or ''}"
    if COMPILATION.search(text):
        why.append("a compilation")
    if REPOST.search(text):
        why.append("a repost")
    if c.get("remixed") is True:
        why.append("a remix")
    return why


# ------------------------------------------------------------------ candidates from stats

def apply_stats(c: dict, st: dict, now: datetime) -> None:
    """Fold a stats dict (fetch.stats_from_youtube / stats_from_media) into a candidate."""
    for k in ("creator", "creator_name", "creator_url", "creator_id", "subscribers", "views", "likes", "comments",
              "shares", "duration", "posted", "remixed"):
        if st.get(k) is not None:
            c[k] = st[k]
    if st.get("title"):
        c["title"] = st["title"]
    if st.get("language"):
        c["language_code"] = str(st["language"])
    if st.get("captions_orig") is not None:
        c["captions_orig"] = list(st["captions_orig"])
    if st.get("tags"):
        c["tags"] = list(st["tags"])[:15]
    if st.get("caption") is not None and st.get("platform") == "youtube":
        c["caption"] = str(st["caption"])[:300]
    posted = _parse_date(c.get("posted"))
    c["age_days"] = max(0, (now - posted).days) if posted else None
    v = c.get("views")
    for src, dst in (("likes", "like_rate"), ("comments", "comment_rate"), ("shares", "share_rate")):
        c[dst] = round(c[src] / v * 1000, 1) if v and c.get(src) is not None else None
    if c.get("usual_views") and v is not None:
        c["views_vs_usual"] = round(v / c["usual_views"], 2)


# ------------------------------------------------------------------ frames and quick checks

def ensure_frames(cid: str, c: dict, finder_dir=None) -> list[Path]:
    """Three of YouTube's own frames (about 25 / 50 / 75 %); an Instagram reel gets its cover. Missing ones are fine."""
    folder = Path(finder_dir or FINDER) / cid / "frames" / c["id"]
    if c.get("platform") == "youtube":
        urls = {n: f"https://i.ytimg.com/vi/{c['video_id']}/hq{n}.jpg" for n in (1, 2, 3)}
    else:
        urls = {1: c["thumbnail"]} if c.get("thumbnail") else {}
    out = []
    for n, url in urls.items():
        p = folder / f"{n}.jpg"
        if not p.is_file():
            try:
                data = HTTP_GET(url)
                if not data:
                    continue
                folder.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            except Exception:  # noqa: BLE001
                continue
        out.append(p)
    return out


BRIEF = (
    "You see up to three frames from a short vertical video (about a quarter, half and three quarters of the way "
    "in) plus its title, the start of its description, its tags and its caption tracks. Say how it is made, whether "
    "someone narrates or speaks, the spoken language and its genre, and whether it fits the channel below. Judge "
    "only what the frames and words show."
)


def check_schema() -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["look", "narrated", "spoken_language", "genre", "fits_channel", "why"],
            "properties": {
                "look": {"type": "string", "enum": ["animated", "filmed", "mixed", "slides", "unclear"],
                         "description": "animated = drawn, animated, 3D or AI-generated cartoon picture; filmed = real "
                                        "camera footage; mixed = both; slides = text cards or still images"},
                "narrated": {"type": "string", "enum": ["yes", "no", "unclear"],
                             "description": "a narrator or people speaking words; burned-in captions or speech "
                                            "caption tracks are evidence"},
                "spoken_language": {"type": "string", "enum": ["hindi", "hinglish", "english", "other", "unclear"]},
                "genre": {"type": "string", "enum": genres.all_genres()},
                "fits_channel": {"type": "string", "enum": ["yes", "partly", "no"]},
                "why": {"type": "string", "description": "at most 25 words"}}}


def quick_check(c: dict, frames: list, ch: dict) -> dict:
    """One small call: how the reel is made, narration, language, genre, fit. Raises when the call fails."""
    dflt = ch.get("defaults") if isinstance(ch.get("defaults"), dict) else {}
    chan = [f"name: {ch.get('name') or ch.get('id')}", f"genre: {ch.get('genre')}",
            f"topics: {', '.join(_strings(ch.get('topics')))}", f"language: {ch.get('language')}",
            f"production: {dflt.get('production')}"]
    cand = [f"title: {c.get('title')}", f"description: {str(c.get('caption') or '')[:300]}",
            f"tags: {', '.join(_strings(c.get('tags'))[:15])}",
            f"caption tracks: {', '.join(c.get('captions_orig') or []) or 'none'}",
            f"YouTube language code: {c.get('language_code') or 'unknown'}"]
    blocks = [{"type": "text", "text": BRIEF}, {"type": "text", "text": "## The channel\n" + "\n".join(chan)},
              {"type": "text", "text": "## The video\n" + "\n".join(cand)}]
    for i, f in enumerate(frames, 1):
        blocks.append({"type": "text", "text": f"Frame {i}:"})
        blocks.append({"type": "image", "path": str(f)})
    res = CALL(blocks, check_schema(), model=MODEL)
    data = res.get("data") if isinstance(res, dict) else None
    if not isinstance(data, dict):
        raise ValueError("the check gave no answer")
    return data


LANG = {"hi": "hindi", "en": "english"}


def _lang_name(code: str) -> str:
    base = str(code).lower().replace("_", "-").split("-")[0]
    return LANG.get(base, base)


def derive_language(c: dict, check: dict) -> tuple[str | None, str | None, str | None]:
    """(language, code, where it came from): metadata, else caption tracks, else the check's read."""
    said = check.get("spoken_language")
    code = c.get("language_code")
    src = "metadata"
    if not code and c.get("captions_orig"):
        code, src = c["captions_orig"][0], "captions"
    if code:
        name = _lang_name(code)
        if name == "hindi" and said == "hinglish":
            name = "hinglish"
        return name, str(code), src
    if said and said not in ("unclear",):
        return said, {"hindi": "hi", "hinglish": "hi", "english": "en"}.get(said), "frames and title"
    return None, None, None


def teaches_of(narrated, look) -> list[str]:
    out = ["words", "story", "sharing"] if narrated else []
    if look == "animated":
        out += ["picture", "motion"]
    return out


def apply_check(c: dict, check: dict | None, ch: dict) -> list[str]:
    """Fold the check into the candidate; returns the reasons to drop it (empty = keep)."""
    check = check or {}
    c["look"] = check.get("look") or "unclear"
    said = check.get("narrated")
    c["narrated"] = True if said == "yes" else (True if said == "unclear" and c.get("captions_orig") else
                                               (False if said == "no" else None))
    c["language"], c["language_code"], c["language_from"] = derive_language(c, check)
    c["genre"] = check.get("genre")
    c["fits_channel"] = check.get("fits_channel")
    c["check_why"] = check.get("why") or ""
    c["teaches"] = teaches_of(c["narrated"], c["look"])
    c["checked_at"] = _iso()
    out = []
    if c["fits_channel"] == "no":
        out.append(f"{c['genre']}, not {ch.get('genre')}" if c["genre"] and ch.get("genre") else "does not fit the channel")
    if check and not c["teaches"]:
        out.append("not narrated and not animated: nothing to learn here")
    return out


# ------------------------------------------------------------------ score

def _pct(x: float, values: list[float]) -> float:
    return sum(1 for v in values if v < x) / len(values)


def score(c: dict, pool: list[dict], ch: dict) -> tuple[float, list[str]]:
    total, why = 0.0, []
    usual, views = c.get("usual_views"), c.get("views")
    if usual and views:
        ratio = views / usual
        total += 2 * max(-2.0, min(4.0, math.log2(ratio)))
        what = "reels" if c.get("platform") == "instagram" else "Shorts"
        why.append(f"{ratio:.1f}× the creator's usual views (median of {c.get('usual_n') or '?'} {what}: {compact(usual)})")
    others = [p for p in pool if p.get("id") != c.get("id")]
    for key, noun, weight in (("like_rate", "likes", 4), ("comment_rate", "comments", 6), ("share_rate", "shares", 6)):
        x = c.get(key)
        vals = [p[key] for p in others if p.get(key) is not None]
        if x is None or not vals:
            continue
        p = _pct(x, vals)
        total += weight * (p - 0.5)
        why.append(f"{x:.1f} {noun} per 1,000 views" + (" (top 20% here)" if p >= 0.8 else ""))
    fits = c.get("fits_channel")
    if fits == "yes":
        total += 3
        why.append(f"{c.get('genre') or ch.get('genre')}: fits the channel")
    elif fits == "partly":
        total += 1
        why.append(f"partly fits: {c.get('check_why') or c.get('genre')}")
    lang, chl = c.get("language"), str(ch.get("language") or "").lower()
    if lang and chl:
        same = (lang in ("hindi", "hinglish")) == (chl in ("hindi", "hinglish")) and \
               ((lang == "english") == (chl == "english"))
        if same:
            total += 2
            why.append(f"{lang.title()}, like the channel")
        else:
            total -= 3
            why.append(f"{lang.title()}: the channel is in {chl.title()}")
    dflt = ch.get("defaults") if isinstance(ch.get("defaults"), dict) else {}
    if dflt.get("production") == "animation" and c.get("look") == "animated":
        total += 2
        why.append("animated: teaches picture and motion too")
    age = c.get("age_days")
    if isinstance(age, (int, float)) and age <= 90:
        total += 1
        why.append(f"posted {int(age)} days ago")
    if c.get("narrated") is False:
        total -= 2
        why.append("no narration")
    return round(total, 1), why


# ------------------------------------------------------------------ the run

class Status:
    """run.json: a run's live status."""

    def __init__(self, path: Path, log):
        self.path, self.out = path, log
        self.data = {"state": "running", "pid": os.getpid(), "started": _iso(), "ended": None, "stage": "Starting",
                     "progress": None, "log": [], "summary": None, "error": None}
        self.flush()

    def flush(self) -> None:
        try:
            _write(self.path, self.data)
        except OSError:
            pass

    def stage(self, name: str, done: int | None = None, total: int | None = None) -> None:
        self.data["stage"] = name
        self.data["progress"] = {"done": done, "total": total} if total is not None else None
        self.flush()

    def progress(self, done: int, total: int) -> None:
        self.data["progress"] = {"done": done, "total": total}
        self.flush()

    def log(self, line: str) -> None:
        self.out(line)
        self.data["log"] = (self.data["log"] + [str(line)])[-100:]
        self.flush()

    def finish(self, summary=None, error=None) -> None:
        self.data.update(state="failed" if error else "done", ended=_iso(), summary=summary, error=error)
        self.flush()


def _merge(into: dict, c: dict) -> None:
    for b in c.get("found_by") or []:
        if b not in into["found_by"]:
            into["found_by"].append(b)
    if (c.get("views_hint") or -1) > (into.get("views_hint") or -1):
        into["views_hint"] = c["views_hint"]
    for k, v in c.items():
        if k not in into or into[k] in (None, ""):
            into[k] = v


def _round_robin(cands: list[dict], limit: int) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for c in cands:
        groups.setdefault(c["found_by"][0], []).append(c)
    for g in groups.values():
        g.sort(key=lambda c: -(c.get("views_hint") or -1))
    out: list[dict] = []
    while len(out) < limit and any(groups.values()):
        for g in groups.values():
            if g and len(out) < limit:
                out.append(g.pop(0))
    return out


def _out_entry(c: dict, why: list[str]) -> dict:
    return {"why": why, "title": c.get("title") or "", "url": c.get("url"), "at": _iso()}


def run(cid: str, channels_dir=None, finder_dir=None, log=print) -> dict:
    """One search pass for a channel; returns the last_run summary. run.json shows it live."""
    ch = channel(cid, channels_dir)
    if ch is None:
        raise ValueError(f"unknown channel: {cid}")
    st = Status(_cdir(cid, finder_dir) / "run.json", log)
    t0 = time.time()
    try:
        summary = _run(cid, ch, st, finder_dir, t0)
    except BaseException as exc:
        st.finish(error=str(exc) or exc.__class__.__name__)
        raise
    st.finish(summary=summary)
    return summary


def _run(cid: str, ch: dict, st: Status, finder_dir, t0: float) -> dict:
    s = settings_of(ch)
    research = research_profile()
    state = load_state(cid, finder_dir)
    now = NOW()
    raw: list[dict] = []
    # 1. YouTube searches
    words = s["search_words"]
    st.stage("Searching YouTube", 0, len(words))
    for i, w in enumerate(words):
        try:
            got = youtube_search(w, s["per_word"])
            st.log(f"search '{w}': {len(got)} Shorts")
            raw += got
        except Exception as exc:  # noqa: BLE001
            st.log(f"search '{w}' failed: {exc}")
        st.progress(i + 1, len(words))
        if i + 1 < len(words):
            SLEEP(YT_DELAY)
    # 2. seed channels
    seeds = s["seed_youtube"]
    st.stage("Reading seed channels", 0, len(seeds))
    for i, h in enumerate(seeds):
        try:
            got, usual = youtube_seed(h, s["per_seed"], s["usual_reels"])
            for c in got:
                c["usual_views"], c["usual_n"] = usual["median"], usual["n"]
            st.log(f"seed {h}: {len(got)} above its usual views (median {usual['median']})")
            raw += got
        except Exception as exc:  # noqa: BLE001
            st.log(f"seed {h} failed: {exc}")
        st.progress(i + 1, len(seeds))
        SLEEP(YT_DELAY)
    # 3. Instagram seeds
    ig_seeds = s["seed_instagram"]
    ig_read = 0
    if not research["ready"]:
        ig = {"ran": False, "why": research["why"]}
        ig_text = f"skipped: {research['why']}"
        st.log("Instagram seeds skipped: " + research["why"])
    elif not ig_seeds:
        ig = {"ran": False, "why": "no Instagram seed creators set"}
        ig_text = "skipped: no Instagram seed creators set"
    else:
        st.stage("Reading Instagram seeds", 0, len(ig_seeds))
        for i, h in enumerate(ig_seeds):
            try:
                got, usual = instagram_seed(h, research["folder"], s["per_ig_seed"])
                ig_read += 1
                st.log(f"instagram @{h}: {len(got)} above its usual views (median {usual['median']})")
                raw += got
            except Exception as exc:  # noqa: BLE001
                st.log(f"instagram @{h} failed: {exc}")
            st.progress(i + 1, len(ig_seeds))
        ig = {"ran": ig_read > 0, "why": f"read {ig_read} seed creators"}
        ig_text = ig["why"]
    state["instagram"] = ig
    # 4. dedupe, drop what the state already has, flat screen
    pool: dict[str, dict] = {}
    for c in raw:
        c["id"] = _cand_id(c["platform"], c["video_id"])
        if c["id"] in pool:
            _merge(pool[c["id"]], c)
        else:
            pool[c["id"]] = c
    found = len(pool)
    have = {c["id"] for c in state["candidates"]} | set(state["screened_out"])
    known = known_codes()
    fresh = [c for i, c in pool.items() if i not in have]
    out_now: dict[str, dict] = {}
    keep: list[dict] = []
    for c in fresh:
        why = flat_screen(c, s, known)
        (out_now.__setitem__(c["id"], _out_entry(c, why)) if why else keep.append(c))
    # 5. details
    ig_c = [c for c in keep if c.get("detailed")]
    yt_c = _round_robin([c for c in keep if not c.get("detailed")], s["max_detail"])
    st.stage("Reading details", 0, len(yt_c))
    detailed: list[dict] = []
    for i, c in enumerate(yt_c):
        info = youtube_details(c["video_id"], st.log)
        if info:
            c["thumbnail"] = f"https://i.ytimg.com/vi/{c['video_id']}/hq2.jpg"
            apply_stats(c, info, now)
            detailed.append(c)
        st.progress(i + 1, len(yt_c))
        SLEEP(YT_DELAY)
    for c in ig_c:
        apply_stats(c, c.pop("_stats", {}), now)
        c["detailed"] = False
        detailed.append(c)
    # 6. creators' usual views
    todo = [c for c in detailed if not c.get("usual_views") and c.get("platform") == "youtube"]
    who_list = sorted({c.get("creator_id") or c.get("creator") for c in todo if c.get("creator_id") or c.get("creator")})
    st.stage("Creators' usual views", 0, len(who_list))
    usuals: dict[str, dict] = {}
    for i, who in enumerate(who_list):
        key = who if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", who) else "@" + who.lstrip("@")
        cached = f"yt:{key}" in state["creators"]
        try:
            usuals[who] = creator_usual(key, s["usual_reels"], state["creators"], now)
        except Exception as exc:  # noqa: BLE001
            st.log(f"usual views of {who} failed: {exc}")
        st.progress(i + 1, len(who_list))
        if not cached:
            SLEEP(YT_DELAY)
    for c in todo:
        u = usuals.get(c.get("creator_id") or c.get("creator"))
        if u and u.get("median"):
            c["usual_views"], c["usual_n"] = u["median"], u["n"]
            if c.get("views") is not None:
                c["views_vs_usual"] = round(c["views"] / c["usual_views"], 2)
    for c in detailed:
        if c.get("usual_views") and c.get("views") is not None:
            c["views_vs_usual"] = round(c["views"] / c["usual_views"], 2)
    # 7. full screen
    passed: list[dict] = []
    for c in detailed:
        why = screen(c, s, now, known)
        (out_now.__setitem__(c["id"], _out_entry(c, why)) if why else passed.append(c))
    # 8. quick checks
    st.stage("Quick checks", 0, len(passed))
    done = [0]

    def one(c: dict):
        frames = ensure_frames(cid, c, finder_dir)
        c["frames"] = [p.name for p in frames]
        try:
            return c, quick_check(c, frames, ch), None
        except Exception as exc:  # noqa: BLE001
            return c, None, exc

    kept: list[dict] = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for c, check, err in ex.map(one, passed):
            if err is not None:
                st.log(f"quick check failed for {c['id']}: {err}")
            why = apply_check(c, check, ch)
            why = [] if check is None else why
            if why:
                out_now[c["id"]] = _out_entry(c, why)
            else:
                kept.append(c)
            done[0] += 1
            st.progress(done[0], len(passed))
    # 9. add and score
    st.stage("Scoring")
    for c in kept:
        c.update(id=c["id"], status="new", found_at=_iso(now), approved_at=None, rejected_at=None, job_id=None)
        c.pop("views_hint", None)
        c.pop("detailed", None)
        c.setdefault("teaches", [])
    state["candidates"] += kept
    state["screened_out"].update(out_now)
    rescore(state, ch)
    summary = {"found": found, "new": len(kept), "checked": len(passed), "kept": len(kept),
               "screened_out": len(out_now), "instagram": ig_text, "seconds": round(time.time() - t0, 1), "at": _iso()}
    state["last_run"] = summary
    save_state(cid, state, finder_dir)
    st.log(f"done: {len(kept)} new, {len(out_now)} screened out")
    return summary


def rescore(state: dict, ch: dict) -> None:
    """Score every new candidate against the pool (everything not rejected) and sort the shortlist."""
    pool = [c for c in state["candidates"] if c.get("status") != "rejected"]
    for c in state["candidates"]:
        if c.get("status") == "new":
            c["score"], c["why"] = score(c, pool, ch)
    order = {"new": 0, "approved": 1, "rejected": 2}
    state["candidates"].sort(key=lambda c: (order.get(c.get("status"), 3),
                                            -(c.get("score") or 0) if c.get("status") == "new" else 0))


def run_status(cid: str, finder_dir=None) -> dict | None:
    d = _read(_cdir(cid, finder_dir) / "run.json")
    if not isinstance(d, dict):
        return None
    if d.get("state") == "running":
        alive = False
        try:
            if isinstance(d.get("pid"), int):
                os.kill(d["pid"], 0)
                alive = True
        except PermissionError:
            alive = True
        except (OSError, ProcessLookupError):
            alive = False
        if not alive:
            d = {**d, "state": "failed", "error": "the finder stopped unexpectedly"}
    return d


# ------------------------------------------------------------------ the shortlist

def week(state: dict, settings: dict, now: datetime | None = None) -> dict:
    now = (now or NOW())
    now = now if now.tzinfo else now.astimezone()
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    used = 0
    for c in state.get("candidates") or []:
        at = _parse_date(c.get("approved_at"))
        if at and at >= start:
            used += 1
    cap = settings.get("weekly_cap", 10)
    return {"start": start.strftime("%Y-%m-%d"), "used": used, "cap": cap, "left": max(0, cap - used)}


def approve(cid: str, ids: list[str], jobs=None, finder_dir=None, channels_dir=None, now=None, make_job=None) -> dict:
    ch = channel(cid, channels_dir)
    if ch is None:
        raise ValueError(f"unknown channel: {cid}")
    s = settings_of(ch)
    if make_job is None:
        def make_job(url, code, extra):
            import runner  # noqa: PLC0415
            return runner.new_link_job(url, code, jobs or runner.JOBS, extra=extra)
    now = now or NOW()
    state = load_state(cid, finder_dir)
    by_id = {c["id"]: c for c in state["candidates"]}
    known = known_codes(jobs)
    approved, skipped = [], []
    for cand_id in ids:
        c = by_id.get(cand_id)
        if c is None:
            skipped.append({"id": cand_id, "why": "not in this channel's shortlist"})
        elif c.get("status") != "new":
            skipped.append({"id": cand_id, "why": f"already {c.get('status')}"})
        elif code_of(c) in known:
            skipped.append({"id": cand_id, "why": "already in the study"})
        elif week(state, s, now)["left"] <= 0:
            skipped.append({"id": cand_id, "why": f"over this week's cap of {s['weekly_cap']}"})
        else:
            extra = {"platform": c.get("platform"), "channel": cid, "finder_id": cand_id,
                     "comments_file": str(comments_path(cid, cand_id, finder_dir)) if c.get("platform") == "youtube" else None}
            job = make_job(c["url"], code_of(c), extra)
            c.update(status="approved", approved_at=_iso(now), job_id=job["id"])
            known.add(code_of(c))
            approved.append({"id": cand_id, "job_id": job["id"]})
    if approved:
        save_state(cid, state, finder_dir)
    return {"approved": approved, "skipped": skipped, "week": week(state, s, now)}


def reject(cid: str, ids: list[str], undo: bool = False, finder_dir=None) -> dict:
    state = load_state(cid, finder_dir)
    by_id = {c["id"]: c for c in state["candidates"]}
    changed = []
    for cand_id in ids:
        c = by_id.get(cand_id)
        if c is None:
            continue
        if not undo and c.get("status") == "new":
            c.update(status="rejected", rejected_at=_iso())
        elif undo and c.get("status") == "rejected":
            c.update(status="new", rejected_at=None)
        else:
            continue
        changed.append(cand_id)
    if changed:
        save_state(cid, state, finder_dir)
    return {"changed": changed}


# ------------------------------------------------------------------ CLI

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "channels", "show"):
        p = sub.add_parser(name)
        if name != "channels":
            p.add_argument("channel")
        p.add_argument("--channels", type=Path, default=None)
    sub.add_parser("research-profile")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(a.channel, channels_dir=a.channels), indent=1, ensure_ascii=False))
    elif a.cmd == "channels":
        for c in load_channels(a.channels):
            print(c["id"], c.get("name") or "", c.get("genre") or "", json.dumps(settings_of(c)["search_words"], ensure_ascii=False))
    elif a.cmd == "research-profile":
        print(json.dumps(research_profile(), indent=1, ensure_ascii=False))
    else:
        state = load_state(a.channel)
        for c in [c for c in state["candidates"] if c.get("status") == "new"][:20]:
            x = c.get("views_vs_usual")
            print(f"{c.get('score')}\t{compact(c['views']) if c.get('views') is not None else '?'}\t"
                  f"{f'{x}×' if x else '-'}\t{c.get('look')}\t{c.get('language')}\t{c.get('title')}")


if __name__ == "__main__":
    main()
