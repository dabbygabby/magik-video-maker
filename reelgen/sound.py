"""Series mode sound: Freesound ambience + SFX (CC0 / CC-BY only) and the final mix.

See docs/series-mode.md ("Sound"). Network access is isolated in `_search` and `_download` for tests.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reelgen import media
from reelgen.config import load_env
from reelgen.job import Job, StageError
from reelgen.voice import SR, loudnorm_wav

SEARCH_URL = "https://freesound.org/apiv2/search/text/"
# bpm, key, loopable and category let the sound step match a music bed to measured reference reels (decision 0036)
FIELDS = ("id,name,username,license,duration,previews,avg_rating,num_downloads,tags,description,"
          "bpm,bpm_confidence,tonality,loopable,category")

VOICE_LUFS = -16.0
AMBIENCE_DB = -20.0
MUSIC_DB = -24.0          # a music bed sits under the ambience; it ducks with it while the voice speaks
MUSIC_FADE_IN, MUSIC_FADE_OUT = 1.0, 1.5
SFX_DB = -8.0
DUCK_DB = 4.0
DUCK_RAMP = 0.15
CROSSFADE = 0.6
EDGE_FADE = 0.5
SFX_MAX = 6.0
AMB_MAX = 300.0
# the rulebook's `mix_*` settings (rule sound.mix-levels) override these; today's values are the defaults
MIX_DEFAULTS = {
    "mix_voice_lufs": VOICE_LUFS, "mix_ambience_db": AMBIENCE_DB, "mix_music_db": MUSIC_DB, "mix_sfx_db": SFX_DB,
    "mix_reveal_boost_db": 2.0, "mix_duck_db": DUCK_DB, "mix_duck_ramp": DUCK_RAMP, "mix_crossfade": CROSSFADE,
    "mix_edge_fade": EDGE_FADE, "mix_music_fade_in": MUSIC_FADE_IN, "mix_music_fade_out": MUSIC_FADE_OUT,
    "mix_sfx_max": SFX_MAX, "mix_sfx_min": 0.2, "mix_sfx_tail_fade": 0.25, "mix_amb_max": AMB_MAX,
    "mix_amb_min_cap": 20.0, "mix_hit_search_max": 1.5, "mix_hit_play_max": 1.2, "mix_hit_lead": 0.08,
}


def mixv(cfg: dict | None, key: str):
    """A mix setting from the config (the rulebook's), else today's value."""
    return (cfg or {}).get(key, MIX_DEFAULTS[key])
STOP = {"a", "an", "the", "in", "of", "on", "at", "to", "very", "light", "lightly", "faint", "slight",
        "and", "with", "some", "getting", "while", "from", "into"}


# ---------------------------------------------------------------- licenses
def license_kind(lic: str | None) -> str | None:
    """'cc0' | 'by' | None (anything else: NonCommercial, ShareAlike, NoDerivs, Sampling+, unknown)."""
    s = (lic or "").strip().lower()
    if s == "creative commons 0" or "/publicdomain/zero/" in s:
        return "cc0"
    if s == "attribution" or re.search(r"/licenses/by/\d", s):
        return "by"
    return None


def license_label(lic: str | None) -> str:
    kind = license_kind(lic)
    if kind == "cc0":
        return "CC0"
    if kind == "by":
        m = re.search(r"/licenses/by/(\d(?:\.\d)?)", lic or "")
        return f"CC BY {m.group(1)}" if m else "CC BY"
    return str(lic)


# ---------------------------------------------------------------- queries / choice
def query_variants(text: str, max_variants: int = 8) -> list[str]:
    """The description first, then progressively fewer words (stop words dropped, then trailing words)."""
    words = re.findall(r"[A-Za-z0-9']+", text)
    out: list[str] = []

    def add(ws: list[str]) -> None:
        q = " ".join(ws).strip()
        if q and q.lower() not in [o.lower() for o in out]:
            out.append(q)

    add(words)
    # a leading comma clause is usually the main sound: "night forest crickets, very light wind"
    clause = re.findall(r"[A-Za-z0-9']+", text.split(",")[0])
    add(clause)
    add([w for w in words if w.lower() not in STOP])
    core = [w for w in clause if w.lower() not in STOP] or clause
    for n in range(len(core) - 1, 2, -1):
        add(core[:n])
    if len(core) > 2:
        add(core[:2])
    for n in (3, 2):  # the head noun is usually last: "dry twig snapping" -> "twig snapping"
        if len(core) > n:
            add(core[-n:])
    add(core[:1])
    return out[:max_variants]


def search_filter(min_dur: float, max_dur: float) -> str:
    return (f'duration:[{min_dur:g} TO {max_dur:g}] '
            'license:("Creative Commons 0" OR "Attribution")')


def name_matches(name: str, query: str) -> bool:
    """The sound's title starts a word with the first 4 letters of at least one (non-stop) query word."""
    n = (name or "").lower()
    ws = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in STOP]
    def hit(w: str) -> bool:
        pat = re.escape(w) + r"s?(?![a-z0-9])" if len(w) <= 4 else re.escape(w[:4])
        return bool(re.search(r"(?<![a-z0-9])" + pat, n))
    return not ws or any(hit(w) for w in ws)


def filter_candidates(results: list[dict], min_dur: float, max_dur: float, query: str | None = None) -> list[dict]:
    out = []
    for r in results or []:
        if query and not name_matches(r.get("name", ""), query):
            continue
        if license_kind(r.get("license")) is None:
            continue
        d = r.get("duration")
        if d is None or not (min_dur <= float(d) <= max_dur):
            continue
        if not ((r.get("previews") or {}).get("preview-hq-mp3")):
            continue
        out.append(r)
    return out


def choose(cands: list[dict], used: set[int] | None = None) -> dict | None:
    """Best candidate: rating and popularity, mildly favouring the API's own ranking and unused sounds."""
    used = used or set()
    best, best_s = None, -1e9
    for rank, r in enumerate(cands):
        s = float(r.get("avg_rating") or 0) + math.log10(1 + float(r.get("num_downloads") or 0)) - 0.4 * rank
        if r.get("id") in used:
            s -= 3.0
        if s > best_s:
            best, best_s = r, s
    return best


# ---------------------------------------------------------------- network
def _token() -> str:
    load_env()
    key = os.environ.get("FREESOUND_API_KEY")
    if not key:
        raise StageError("FREESOUND_API_KEY is not set (add it to .env)")
    return key


# Freesound allows 60 searches a minute (and 2000 a day). The searches go out as they come, at most
# SEARCHES_PER_MINUTE in any 60 s and SEARCH_GAP_S apart, instead of one every 1.1 s: a Sound run's 50-100 searches
# took 1.1 s each, all of the step's waiting. A 429 still waits for the window to pass (`_search_net`).
SEARCH_GAP_S = 0.1
SEARCHES_PER_MINUTE = 55
SEARCH_WINDOW_S = 60.0
SEARCH_CACHE_DAYS = 14.0
_search_lock = threading.Lock()
_last_search = [0.0]
_recent_searches: deque[float] = deque()


def configure(cfg: dict | None) -> None:
    """The step's named settings: `freesound_search_gap_s` (the least time between two searches),
    `freesound_searches_per_minute` (at most this many in any minute) and `freesound_cache_days` (how long a saved
    search answer is used; 0 turns the saved answers off)."""
    global SEARCH_GAP_S, SEARCHES_PER_MINUTE, SEARCH_CACHE_DAYS
    cfg = cfg or {}
    SEARCH_GAP_S = float(cfg.get("freesound_search_gap_s", 0.1))
    SEARCHES_PER_MINUTE = max(1, int(cfg.get("freesound_searches_per_minute", 55)))
    SEARCH_CACHE_DAYS = float(cfg.get("freesound_cache_days", 14.0))


def _throttle() -> None:
    with _search_lock:
        now = time.monotonic()
        while _recent_searches and now - _recent_searches[0] >= SEARCH_WINDOW_S:
            _recent_searches.popleft()
        wait = _last_search[0] + SEARCH_GAP_S - now
        if len(_recent_searches) >= SEARCHES_PER_MINUTE:
            wait = max(wait, _recent_searches[len(_recent_searches) - SEARCHES_PER_MINUTE] + SEARCH_WINDOW_S - now)
        if wait > 0:
            time.sleep(wait)
        _last_search[0] = time.monotonic()
        _recent_searches.append(_last_search[0])


# ---------------------------------------------------------------- the per-machine cache
# Freesound answers and files are kept once per machine (not per story): a search answer for SEARCH_CACHE_DAYS,
# a preview file for good (a Freesound id's file never changes), and a file's loudness by its content.
_flights: dict[str, threading.Lock] = {}
_flights_lock = threading.Lock()


def cache_root() -> Path:
    return Path(os.environ.get("REELGEN_SOUND_CACHE") or Path.home() / ".cache" / "reelgen" / "freesound")


def _flight(key: str) -> threading.Lock:
    """One lock per thing being fetched, so two threads asking for the same search or file make one request."""
    with _flights_lock:
        return _flights.setdefault(key, threading.Lock())


def _read_cached(path: Path, max_age_s: float | None = None):
    try:
        if max_age_s is not None and time.time() - path.stat().st_mtime > max_age_s:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_cached(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass        # a cache that can't be written is only a cache that doesn't help


def _search(query: str, filt: str, page_size: int = 15) -> list[dict]:
    """One Freesound search, answered from the machine's saved answers when a fresh one exists."""
    key = hashlib.sha1(json.dumps([query, filt, page_size, FIELDS]).encode()).hexdigest()
    path = cache_root() / "search" / f"{key}.json"
    days = SEARCH_CACHE_DAYS
    with _flight("search:" + key):
        if days > 0:
            hit = _read_cached(path, days * 86400)
            if isinstance(hit, list):
                return hit
        res = _search_net(query, filt, page_size)
        if days > 0:
            _write_cached(path, res)
        return res


def _search_net(query: str, filt: str, page_size: int = 15) -> list[dict]:
    qs = urllib.parse.urlencode({"query": query, "filter": filt, "fields": FIELDS, "sort": "score",
                                 "page_size": page_size})
    req = urllib.request.Request(f"{SEARCH_URL}?{qs}", headers={"Authorization": f"Token {_token()}"})
    for attempt in range(6):
        _throttle()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read()).get("results", [])
        except urllib.error.HTTPError as e:
            # a 429 means the minute's 60 searches are used up (the studio searches many slots at once): wait for
            # the window to pass (Retry-After when given), up to about three minutes in all
            if e.code in (429, 502, 503) and attempt < 5:
                wait = e.headers.get("Retry-After") if e.headers else None
                time.sleep(float(wait) if wait and wait.replace(".", "", 1).isdigit() else 12.0 * (attempt + 1))
                continue
            hint = " (check FREESOUND_API_KEY)" if e.code in (401, 403) else ""
            raise StageError(f"Freesound search failed: HTTP {e.code}{hint}") from e
        except urllib.error.URLError as e:
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise StageError(f"can't reach Freesound: {e.reason}") from e
    raise StageError("Freesound search failed: still rate-limited after retries")


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"Authorization": f"Token {_token()}"})
    tmp = dest.with_suffix(".part")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            tmp.write_bytes(r.read())
        os.replace(tmp, dest)
    except urllib.error.URLError as e:
        raise StageError(f"Freesound download failed: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


def cached_preview(freesound_id: int, url: str) -> Path:
    """The preview file of a Freesound id from the machine's cache, downloaded once (by any story, any thread)."""
    path = cache_root() / "previews" / f"{int(freesound_id)}.mp3"
    with _flight(f"preview:{freesound_id}"):
        if not (path.is_file() and path.stat().st_size > 0):
            path.parent.mkdir(parents=True, exist_ok=True)
            _download(url, path)
    return path


def fetch_preview(freesound_id: int, url: str, dest: Path) -> Path:
    """`dest` holds the preview of a Freesound id: already there, else linked (or copied) from the machine's cache."""
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        src = cached_preview(freesound_id, url)
    except OSError:             # the cache folder can't be used: download straight into place
        _download(url, dest)
        return dest
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        try:
            os.link(src, tmp)
        except OSError:
            shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


# Voice-type effects are never fetched: the cloned narration already speaks every whisper, call and breath, and on
# lucknow-series-p1 these queries returned a gunshot, a "woman war call" and an evil laugh.
VOICE_WORDS = {"whisper", "whispers", "whispering", "voice", "voices", "calling", "call", "calls", "shout", "shouting",
               "scream", "screaming", "laugh", "laughing", "breath", "breathing", "breathy", "speaking", "talking",
               "moan", "moaning", "murmuring", "murmur", "name"}


def is_voice_like(desc: str) -> bool:
    return bool(set(re.findall(r"[a-z]+", (desc or "").lower())) & VOICE_WORDS)


def _words(q: str) -> frozenset[str]:
    return frozenset(w.lower() for w in re.findall(r"[A-Za-z0-9']+", q))


class EmptyLog:
    """Queries Freesound answered with nothing, per search filter. Freesound matches every word of a query, so a
    query holding all the words of one that found nothing finds nothing too: it is skipped, not searched. One log is
    shared by the searches of one Sound run (thread-safe)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._empty: dict[str, list[frozenset[str]]] = {}

    def add(self, q: str, filt: str) -> None:
        with self._lock:
            self._empty.setdefault(filt, []).append(_words(q))

    def covers(self, q: str, filt: str) -> bool:
        ws = _words(q)
        with self._lock:
            return any(z <= ws for z in self._empty.get(filt, ()))


def candidates_for(variants: list[str], min_dur: float, max_dur: float, used: set[int], limit: int = 12,
                   empty: EmptyLog | None = None, stats: dict | None = None) -> list[dict]:
    """Up to `limit` licence/duration-valid candidates across the query variants, in their order (no name filter:
    the judge reads names, tags and descriptions instead). The first variant is searched first; when it finds
    nothing, the run of ever-shorter variants after it is bisected (a longer one can't find what a shorter one
    didn't), so the long descriptions that find nothing cost a few searches instead of one each. The candidates are
    the same as searching every variant in turn. `stats` counts `searched` and `skipped`."""
    filt = search_filter(min_dur, max_dur)
    empty = empty if empty is not None else EmptyLog()
    stats = stats if stats is not None else {}
    answers: dict[int, list[dict]] = {}
    words = [_words(q) for q in variants]

    def ask(i: int) -> list[dict]:
        if i not in answers:
            if empty.covers(variants[i], filt):
                stats["skipped"] = stats.get("skipped", 0) + 1
                answers[i] = []
            else:
                stats["searched"] = stats.get("searched", 0) + 1
                answers[i] = _search(variants[i], filt) or []
                if not answers[i]:
                    empty.add(variants[i], filt)
        return answers[i]

    def bisect_from(k: int) -> None:
        """Before searching variant k (after one that found nothing): the later variants whose words each sit inside
        the one before form a shrinking chain from k; find where it starts finding something by halving it."""
        chain = [k]
        for j in range(k + 1, len(variants)):
            if words[j] <= words[chain[-1]]:
                chain.append(j)
        lo, hi = 0, len(chain) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if ask(chain[mid]):
                hi = mid
            else:
                lo = mid + 1

    seen, out = set(), []
    for i, q in enumerate(variants):
        if i > 0 and i not in answers and not answers.get(i - 1, True):
            bisect_from(i)
        res = ask(i)
        for r in filter_candidates(res, min_dur, max_dur, None):
            if r["id"] in seen or r["id"] in used:
                continue
            seen.add(r["id"])
            out.append(dict(r, _query=q))
            if len(out) >= limit:
                return out
    return out


def judge(cfg: dict, job, needs: list[dict]) -> dict:
    """One cheap model call picks the best candidate (or none) for every need. Returns {key: candidate or None}."""
    from reelgen.llm import LLM
    if not needs:
        return {}
    lines = []
    for n in needs:
        lines.append(f"[{n['key']}] {n['role']} for scene {n['scene']}: {n['desc']}")
        for c in n["cands"]:
            tags = ", ".join((c.get("tags") or [])[:10])
            desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c.get("description") or ""))[:160]
            fit = f" | fits the reference reels: {c['_fit_reason']}" if c.get("_fit_reason") else ""
            lines.append(f"    id {c['id']}: \"{c['name']}\" ({float(c['duration']):.1f}s) tags: {tags} | {desc}{fit}")
        if not n["cands"]:
            lines.append("    (no candidates)")
    schema = {"type": "object", "additionalProperties": False, "required": ["picks"], "properties": {
        "picks": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                  "required": ["key", "id", "reason"],
                  "properties": {"key": {"type": "string"}, "id": {"type": "integer"}, "reason": {"type": "string"}}}}}}
    res = LLM(cfg, job.llm_dir).ask("s_sound_pick", {"needs": "\n".join(lines)}, schema=schema,
                                    model=cfg.get("model_sound", cfg["model_default"]), effort="low", max_tokens=8000)
    by_id = {n["key"]: {c["id"]: c for c in n["cands"]} for n in needs}
    out = {}
    for p in res["picks"]:
        out[p["key"]] = by_id.get(p["key"], {}).get(p["id"]) if p["id"] else None
    return out


# ---------------------------------------------------------------- scene windows
def scene_windows(lines: list[dict]) -> list[dict]:
    """[{scene, start, end}] in order, from lines.json."""
    order: dict[str, dict] = {}
    for ln in lines:
        w = order.setdefault(ln["scene"], {"scene": ln["scene"], "start": ln["start"], "end": ln["end"]})
        w["start"] = min(w["start"], ln["start"])
        w["end"] = max(w["end"], ln["end"])
    return list(order.values())


def ambience_windows(scenes: list[dict], total: float, crossfade: float = CROSSFADE,
                     edge_fade: float = EDGE_FADE) -> list[dict]:
    """One window per scene: boundaries sit in the middle of the pause between scenes, each side extended by
    half a crossfade so neighbours overlap; the clip edges get a plain fade."""
    out = []
    for k, sc in enumerate(scenes):
        if k == 0:
            a, fi = 0.0, edge_fade
        else:
            a = (scenes[k - 1]["end"] + sc["start"]) / 2 - crossfade / 2
            fi = crossfade
        if k == len(scenes) - 1:
            b, fo = total, edge_fade
        else:
            b = (sc["end"] + scenes[k + 1]["start"]) / 2 + crossfade / 2
            fo = crossfade
        out.append({"scene": sc["scene"], "start": round(max(0.0, a), 3), "end": round(min(total, b), 3),
                    "fade_in": fi, "fade_out": fo})
    return out



def cover_ambience_gaps(windows: list[dict], have: set[str]) -> dict[str, dict]:
    """Windows by scene, where a scene whose ambience search found nothing is covered by its neighbour's bed:
    the previous scene's keeps running through it (else the next scene's starts early), so no stretch of the
    clip drops to bare voice and the borrowed bed doesn't restart."""
    out = {w["scene"]: dict(w) for w in windows}
    order = [w["scene"] for w in windows]
    if not have:
        return out
    for k, sc in enumerate(order):
        if sc in have:
            continue
        prev = next((order[j] for j in range(k - 1, -1, -1) if order[j] in have), None)
        if prev is not None:
            if out[sc]["end"] > out[prev]["end"]:
                out[prev]["end"], out[prev]["fade_out"] = out[sc]["end"], out[sc]["fade_out"]
        else:
            nxt = next(order[j] for j in range(k + 1, len(order)) if order[j] in have)
            if out[sc]["start"] < out[nxt]["start"]:
                out[nxt]["start"], out[nxt]["fade_in"] = out[sc]["start"], out[sc]["fade_in"]
    return out

# ---------------------------------------------------------------- fetch
def _find(cfg_filter: str, variants: list[str], min_dur: float, max_dur: float, used: set[int]):
    for q in variants:
        res = _search(q, cfg_filter)
        pick = choose(filter_candidates(res, min_dur, max_dur, q), used)
        if pick:
            return pick, q
    return None, None


def _record(role, scene, line, query, pick, rel_file, start, end, gain_db) -> dict:
    return {"role": role, "scene": scene, "line": line, "query": query, "freesound_id": pick["id"],
            "name": pick["name"], "username": pick["username"], "license": license_label(pick["license"]),
            "license_url": pick["license"], "url": f"https://freesound.org/s/{pick['id']}/", "file": rel_file,
            "duration": round(float(pick["duration"]), 3), "start": round(start, 3), "end": round(end, 3),
            "gain_db": gain_db}


def credits_text(sounds: list[dict]) -> str:
    seen, lines = set(), []
    for s in sounds:
        if license_kind(s.get("license_url") or s.get("license")) == "cc0" or s.get("license") == "CC0":
            continue
        if s["freesound_id"] in seen:
            continue
        seen.add(s["freesound_id"])
        lines.append(f'"{s["name"]}" by {s["username"]} (freesound.org/s/{s["freesound_id"]}) — {s["license"]}')
    return "\n".join(lines) + "\n" if lines else "No attribution required (all sounds are CC0).\n"


def fetch_sounds(job: Job, cfg: dict, part: dict, lines: list[dict]) -> list[dict]:
    sdir = job.path("sound")
    sdir.mkdir(parents=True, exist_ok=True)
    by_line = {(ln["scene"], ln["i"]): ln for ln in lines}
    wins = {w["scene"]: w for w in scene_windows(lines)}
    used: set[int] = set()
    sounds: list[dict] = []
    misses: list[dict] = []

    def fetch(pick: dict) -> str:
        dest = sdir / f"{pick['id']}.mp3"
        if not (dest.exists() and dest.stat().st_size > 0):
            _download(pick["previews"]["preview-hq-mp3"], dest)
        return f"sound/{dest.name}"

    needs: list[dict] = []
    for sc in part.get("scenes", []):
        w = wins.get(sc["id"])
        if not w:
            continue
        amb = (sc.get("ambience") or "").strip()
        if amb:
            lo = min(w["end"] - w["start"], mixv(cfg, "mix_amb_min_cap"))
            needs.append({"key": f"{sc['id']}:amb", "role": "ambience", "scene": sc["id"], "line": None,
                          "desc": amb, "min": lo, "max": mixv(cfg, "mix_amb_max"), "start": w["start"], "end": w["end"]})
        for fx in sc.get("sfx") or []:
            ln = by_line.get((sc["id"], fx["line"]))
            if ln is None or not fx.get("sound"):
                misses.append({"role": "sfx", "scene": sc["id"], "line": fx.get("line"), "query": fx.get("sound"),
                               "why": "no such line"})
                continue
            if is_voice_like(fx["sound"]):
                misses.append({"role": "sfx", "scene": sc["id"], "line": fx["line"], "query": fx["sound"],
                               "why": "voice-like: the narration carries it"})
                continue
            needs.append({"key": f"{sc['id']}:{fx['line']}", "role": "sfx", "scene": sc["id"], "line": fx["line"],
                          "desc": fx["sound"], "min": mixv(cfg, "mix_sfx_min"), "max": mixv(cfg, "mix_sfx_max"), "start": ln["start"], "end": None})

    # one shared hit sound for every turn / reveal line (skipping lines that already have a script sfx)
    hit_lines: list[dict] = []
    if cfg.get("turn_hits", True):
        sfx_on = {(n["scene"], n["line"]) for n in needs if n["role"] == "sfx"}
        for sc in part.get("scenes", []):
            for i, pl in enumerate(sc.get("lines") or []):
                if not isinstance(pl, dict) or pl.get("beat") not in ("turn", "reveal"):
                    continue
                ln = by_line.get((sc["id"], i))
                if ln is not None and (sc["id"], i) not in sfx_on:
                    hit_lines.append({"scene": sc["id"], "i": i, "beat": pl["beat"], "start": ln["start"]})
    if hit_lines:
        f = hit_lines[0]
        needs.append({"key": "turn_hit", "role": "sfx", "scene": f["scene"], "line": f["i"],
                      "desc": cfg.get("turn_hit_query", "short cinematic whoosh impact hit"),
                      "min": 0.2, "max": 1.5, "start": f["start"], "end": None})

    for n in needs:
        n["cands"] = candidates_for(query_variants(n["desc"]), n["min"], n["max"], set())
    picks = judge(cfg, job, needs)
    hit_pick = picks.get("turn_hit")
    if hit_lines and hit_pick is not None:
        used.add(hit_pick["id"])  # reserved: no other need may reuse it
        rel = fetch(hit_pick)
        dur = min(float(hit_pick["duration"]), mixv(cfg, "mix_hit_play_max"))
        for h in hit_lines:
            st = max(0.0, h["start"] - mixv(cfg, "mix_hit_lead"))
            sounds.append(_record("sfx", h["scene"], h["i"], hit_pick.get("_query", "turn hit"), hit_pick, rel, st, st + dur,
                                  mixv(cfg, "mix_sfx_db") + (mixv(cfg, "mix_reveal_boost_db") if h["beat"] == "reveal" else 0)))
    elif hit_lines:
        misses.append({"role": "sfx", "scene": hit_lines[0]["scene"], "line": hit_lines[0]["i"],
                       "query": cfg.get("turn_hit_query", "short cinematic whoosh impact hit"), "why": "no candidate fitted"})
    for n in needs:
        if n["key"] == "turn_hit":
            continue
        pick = picks.get(n["key"])
        if pick is None or pick["id"] in used:
            misses.append({"role": n["role"], "scene": n["scene"], "line": n["line"], "query": n["desc"],
                           "why": "no candidate fitted" if pick is None else "duplicate"})
            continue
        used.add(pick["id"])
        end_t = n["end"] if n["role"] == "ambience" else n["start"] + min(float(pick["duration"]), mixv(cfg, "mix_sfx_max"))
        sounds.append(_record(n["role"], n["scene"], n["line"], pick.get("_query", n["desc"]), pick, fetch(pick),
                              n["start"], end_t, mixv(cfg, "mix_ambience_db") if n["role"] == "ambience" else mixv(cfg, "mix_sfx_db")))

    job.write_json("sound.json", sounds)
    job.path("credits.txt").write_text(credits_text(sounds))
    job.write_json("sound_misses.json", misses)
    return sounds


# ---------------------------------------------------------------- mix: pure builders
def merge_speech(lines: list[dict], gap: float = 0.5) -> list[tuple[float, float]]:
    wins: list[list[float]] = []
    for ln in sorted(lines, key=lambda x: x["start"]):
        if wins and ln["start"] - wins[-1][1] < gap:
            wins[-1][1] = max(wins[-1][1], ln["end"])
        else:
            wins.append([ln["start"], ln["end"]])
    return [(a, b) for a, b in wins]


def duck_expr(windows: list[tuple[float, float]], depth_db: float = DUCK_DB, ramp: float = DUCK_RAMP) -> str:
    """ffmpeg `volume` expression (eval=frame): 1 outside speech, 10^(-depth/20) inside, linear ramps."""
    if not windows:
        return "1"
    terms = [f"clip(min((t-{a - ramp:.3f})/{ramp},({b + ramp:.3f}-t)/{ramp}),0,1)" for a, b in windows]
    e = terms[-1]
    for t in reversed(terms[:-1]):
        e = f"max({t},{e})"
    depth = 1 - 10 ** (-depth_db / 20)
    return f"1-{depth:.4f}*{e}"


def curve_expr(points: list) -> str:
    """ffmpeg expression for the linear gain of a dB curve, piecewise linear through [t, db] points."""
    pts = sorted((float(t), float(db)) for t, db in points)
    if not pts:
        return "1"
    if len(pts) == 1:
        return f"pow(10,{pts[0][1]:.3f}/20)"
    e = f"{pts[-1][1]:.3f}"
    for (t0, d0), (t1, d1) in reversed(list(zip(pts, pts[1:]))):
        seg = f"{d0:.3f}+({d1 - d0:.3f})*(t-{t0:.3f})/{max(t1 - t0, 1e-3):.3f}"
        e = f"if(lt(t,{t1:.3f}),{seg},{e})"
    return f"pow(10,(if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.3f},{e}))/20)"


def dips_expr(dips: list, bed_end: float | None = None) -> str:
    """ffmpeg gain expression: the bed dips (depth dB) over [t0, t1] with 0.05 s ramps, and ends at bed_end."""
    r = 0.05
    terms = []
    for t0, t1, depth in dips or []:
        k = 1 - 10 ** (-float(depth) / 20)
        w = f"clip(min((t-{float(t0) - r:.3f})/{r},({float(t1) + r:.3f}-t)/{r}),0,1)"
        terms.append(f"(1-{k:.4f}*{w})")
    if bed_end is not None:
        terms.append(f"clip(({float(bed_end) + r:.3f}-t)/{r},0,1)")
    return "*".join(terms) if terms else "1"


def build_mix(total_samples: int, voice: str, ambs: list[dict], sfxs: list[dict],
              speech: list[tuple[float, float]], duck_db: float = DUCK_DB, sr: int = SR,
              duck_ramp: float = DUCK_RAMP, sfx_max: float = SFX_MAX, sfx_tail_fade: float = 0.25,
              moves: dict | None = None) -> tuple[list[str], str]:
    """(input args, filter_complex) producing [out]. Each stream is padded/trimmed to total_samples.
    ambs: {file,start,end,fade_in,fade_out,applied_db}; sfxs: {file,start,dur,applied_db}."""
    moves = moves or {}
    args = ["-i", voice]
    parts: list[str] = []
    fin = f"apad=whole_len={total_samples},atrim=end_sample={total_samples}"
    mono = f"aformat=sample_rates={sr}:channel_layouts=mono"
    parts.append(f"[0:a]{mono},{fin}[v]")
    idx = 1
    amb_labels, mix_labels = [], ["[v]"]
    for a in ambs:
        args += ["-stream_loop", "-1", "-i", a["file"]]
        L = max(0.1, a["end"] - a["start"])
        chain = [mono, f"atrim=0:{L:.3f}", "asetpts=PTS-STARTPTS"]
        if a["fade_in"] > 0:
            chain.append(f"afade=t=in:st=0:d={a['fade_in']:.3f}")
        if a["fade_out"] > 0:
            chain.append(f"afade=t=out:st={max(0.0, L - a['fade_out']):.3f}:d={a['fade_out']:.3f}")
        chain.append(f"volume={a['applied_db']:.2f}dB")
        if moves.get("contour") and a.get("music"):
            chain.append(f"volume='{curve_expr(moves['contour'])}':eval=frame")
        chain += [f"adelay={round(a['start'] * 1000)}:all=1", fin]
        parts.append(f"[{idx}:a]{','.join(chain)}[a{idx}]")
        amb_labels.append(f"[a{idx}]")
        idx += 1
    if amb_labels:
        if len(amb_labels) > 1:
            parts.append(f"{''.join(amb_labels)}amix=inputs={len(amb_labels)}:normalize=0:duration=longest[ambsum]")
        else:
            parts.append(f"{amb_labels[0]}anull[ambsum]")
        dips = dips_expr(moves.get("dips"), moves.get("bed_end"))
        extra = f",volume='{dips}':eval=frame" if dips != "1" else ""
        parts.append(f"[ambsum]volume='{duck_expr(speech, duck_db, duck_ramp)}':eval=frame{extra}[amb]")
        mix_labels.append("[amb]")
    for s in sfxs:
        args += ["-i", s["file"]]
        d = max(0.1, min(float(s["dur"]), sfx_max))
        chain = [mono, f"atrim=0:{d:.3f}", "asetpts=PTS-STARTPTS", f"afade=t=out:st={max(0.0, d - sfx_tail_fade):.3f}:d={sfx_tail_fade:g}",
                 f"volume={s['applied_db']:.2f}dB", "alimiter=limit=0.7:level=disabled",
                 f"adelay={round(s['start'] * 1000)}:all=1", fin]
        parts.append(f"[{idx}:a]{','.join(chain)}[s{idx}]")
        mix_labels.append(f"[s{idx}]")
        idx += 1
    parts.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:normalize=0:duration=longest[out]"
                 if len(mix_labels) > 1 else f"{mix_labels[0]}anull[out]")
    return args, ";".join(parts)


# ---------------------------------------------------------------- mix: run
def parse_ebur128(stderr: str) -> tuple[float | None, float | None]:
    """(integrated LUFS, sample peak dBFS) from the ebur128 summary block."""
    tail = stderr.rsplit("Summary:", 1)[-1]
    i = re.search(r"\bI:\s+(-?[\d.]+|-inf)\s+LUFS", tail)
    p = re.search(r"Peak:\s+(-?[\d.]+|-inf)\s+dBFS", tail)
    f = lambda m: (float(m.group(1)) if m and m.group(1) != "-inf" else None)  # noqa: E731
    return f(i), f(p)


def _file_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def measure(path: Path) -> tuple[float | None, float | None]:
    """(integrated LUFS, sample peak) of a file, measured once per content: the answer is kept by the file's hash,
    so a second mix (or another story using the same Freesound file) doesn't run ffmpeg again."""
    try:
        cache = cache_root() / "loudness" / f"{_file_hash(Path(path))}.json"
    except OSError:
        return _measure(path)
    hit = _read_cached(cache)
    if isinstance(hit, list) and len(hit) == 2:
        return hit[0], hit[1]
    res = _measure(path)
    _write_cached(cache, list(res))
    return res


def _measure(path: Path) -> tuple[float | None, float | None]:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-af",
                        "ebur128=peak=sample", "-f", "null", "-"], capture_output=True, text=True)
    return parse_ebur128(p.stderr or "")


def applied_gain(target_rel_db: float, lufs: float | None, peak: float | None, sfx: bool = False,
                 voice_lufs: float = VOICE_LUFS) -> float:
    """dB to apply so the sound sits `target_rel_db` relative to the voice loudness (peak-safe for SFX)."""
    src = lufs if lufs is not None and lufs > -60 else -23.0
    g = voice_lufs + target_rel_db - src
    if sfx and peak is not None:
        g = min(g, -3.0 - peak)
    return max(-40.0, min(40.0, g))


def mix(job: Job, cfg: dict, part: dict, lines: list[dict], sounds: list[dict],
        moves: dict | None = None) -> Path:
    voice = job.path("audio_voice.wav")
    if not voice.exists():
        raise StageError("missing audio_voice.wav (voice step first)")
    total_n = _wav_nframes(voice)
    total = total_n / SR
    scenes = scene_windows(lines)
    vl, edge = mixv(cfg, "mix_voice_lufs"), mixv(cfg, "mix_edge_fade")
    awins = cover_ambience_gaps(ambience_windows(scenes, total, mixv(cfg, "mix_crossfade"), edge),
                                {s["scene"] for s in sounds if s["role"] == "ambience"})

    ambs, sfxs = [], []
    files = [job.path(s["file"]) for s in sounds]
    with ThreadPoolExecutor(max_workers=max(1, min(6, len(files)))) as pool:     # one ffmpeg run per file, side by side
        levels = list(pool.map(lambda f: measure(f), files))
    for s, f, (lufs, peak) in zip(sounds, files, levels):
        if s["role"] == "music":       # one bed under the whole part, looped, faded at both ends
            ambs.append({"file": str(f), "start": 0.0, "end": total, "fade_in": mixv(cfg, "mix_music_fade_in"),
                         "fade_out": (moves["end_fade"] if moves and isinstance(moves.get("end_fade"), (int, float))
                                      else mixv(cfg, "mix_music_fade_out")), "applied_db": applied_gain(s["gain_db"], lufs, peak, voice_lufs=vl),
                         "scene": None, "freesound_id": s["freesound_id"], "music": True})
        elif s["role"] == "ambience":
            w = awins.get(s["scene"], {"start": s["start"], "end": s["end"], "fade_in": edge, "fade_out": edge})
            ambs.append({"file": str(f), "start": w["start"], "end": w["end"], "fade_in": w["fade_in"],
                         "fade_out": w["fade_out"], "applied_db": applied_gain(s["gain_db"], lufs, peak, voice_lufs=vl),
                         "scene": s["scene"], "freesound_id": s["freesound_id"]})
        else:
            sfxs.append({"file": str(f), "start": s["start"], "dur": s["end"] - s["start"],
                         "applied_db": applied_gain(s["gain_db"], lufs, peak, sfx=True, voice_lufs=vl),
                         "scene": s["scene"], "line": s["line"], "freesound_id": s["freesound_id"]})
    speech = merge_speech(lines)
    duck = mixv(cfg, "mix_duck_db")
    args, fc = build_mix(total_n, str(voice), ambs, sfxs, speech, duck, duck_ramp=mixv(cfg, "mix_duck_ramp"),
                         sfx_max=mixv(cfg, "mix_sfx_max"), sfx_tail_fade=mixv(cfg, "mix_sfx_tail_fade"), moves=moves)
    raw = job.path(".mix_raw.wav")
    try:
        media.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args, "-filter_complex", fc, "-map", "[out]",
                   "-ac", "1", "-ar", str(SR), "-c:a", "pcm_f32le", str(raw)], timeout=900)
        final = job.path("audio.wav")
        loudnorm_wav(raw, final, total_n)
    finally:
        raw.unlink(missing_ok=True)
    job.write_json("mix_plan.json", {
        "duration": round(total, 3), "voice_lufs": vl, "duck_db": duck,
        "speech_windows": [[round(a, 3), round(b, 3)] for a, b in speech],
        "ambience": ambs, "sfx": sfxs, "filter_complex": fc, **({"moves": moves} if moves is not None else {})})
    return final


def _wav_nframes(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return w.getnframes()
