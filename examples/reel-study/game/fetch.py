"""Download an Instagram reel and read its public details with yt-dlp, using the creator's browser login.

    find_links(text)  ->  [(canonical url, shortcode)]
    fetch_reel(url, code, input_dir)  ->  {"file": Path, "meta": {...}}
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

COOKIES = os.environ.get("REEL_GAME_COOKIES", "edge:Profile 1")
LINK = re.compile(r"https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]+)")


class FetchError(Exception):
    pass


def find_links(text: str) -> list[tuple[str, str]]:
    seen, out = set(), []
    for m in LINK.finditer(text or ""):
        code = m.group(1)
        if code in seen:
            continue
        seen.add(code)
        out.append((f"https://www.instagram.com/reel/{code}/", code))
    return out


def run_ytdlp(args: list[str], timeout: int = 300, cwd: Path | None = None) -> subprocess.CompletedProcess:   # tests replace it
    return subprocess.run(["yt-dlp", *args], capture_output=True, text=True, timeout=timeout, cwd=cwd)


def counts_from_pages(folder: Path) -> dict:
    """The play and share counts from Instagram's own media details, which yt-dlp fetches anyway but does not pass on.
    `--write-pages` saves those responses as .dump files; nothing extra is asked of Instagram."""
    found: dict = {}
    for f in sorted(Path(folder).glob("*.dump")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        for key in ("play_count", "ig_play_count", "reshare_count", "like_count", "comment_count"):
            m = re.search(r'"%s"\s*:\s*(\d+)' % key, text)
            if m and key not in found:
                found[key] = int(m.group(1))
    return found


def media_from_pages(folder: Path, code: str) -> dict | None:
    """items[0] of the saved media-details response for this shortcode (text before the first "{" is a header)."""
    for f in sorted(Path(folder).glob("*.dump")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        i = text.find("{")
        if i < 0:
            continue
        try:
            items = json.loads(text[i:]).get("items")
        except (ValueError, AttributeError):
            continue
        if isinstance(items, list) and items and isinstance(items[0], dict) and items[0].get("code") == code:
            return items[0]
    return None


def music_attribution_from_pages(folder: Path) -> dict | None:
    """The web page's `clips_music_attribution_info` object -> {"title", "artist", "original"}, or None."""
    key = re.compile(r'"clips_music_attribution_info"\s*:\s*(?=\{)')
    for f in sorted(Path(folder).glob("*.dump")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        for m in key.finditer(text):
            try:
                obj, _ = json.JSONDecoder().raw_decode(text, m.end())
            except ValueError:
                continue
            if isinstance(obj, dict) and (obj.get("song_name") or obj.get("artist_name")):
                return {"title": obj.get("song_name") or None, "artist": obj.get("artist_name") or None,
                        "original": bool(obj.get("uses_original_audio"))}
    return None


def _count(text) -> int | None:
    """"1.2K" -> 1200, "3M" -> 3000000, 845 -> 845."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return int(text)
    m = re.fullmatch(r"\s*([\d.,]+)\s*([KkMmBb]?)\s*", str(text or ""))
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(round(n * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2).lower()]))


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def stats_from_media(item: dict) -> dict:
    """The shortlist of stats that Instagram's media details give; every missing piece is None."""
    item = _d(item)
    user, clips = _d(item.get("user")), _d(item.get("clips_metadata"))
    osi, music = _d(clips.get("original_sound_info")), _d(clips.get("music_info"))
    asset = _d(music.get("music_asset_info"))
    views = _int(item.get("play_count"))
    if views is None:
        views = _int(item.get("ig_play_count"))
    taken = item.get("taken_at")
    posted_at = posted = None
    if isinstance(taken, (int, float)) and not isinstance(taken, bool):
        dt = datetime.fromtimestamp(taken, tz=timezone.utc)
        posted_at, posted = dt.isoformat(), dt.strftime("%Y-%m-%d")
    kind = "original" if (clips.get("audio_type") == "original_sounds" or osi) else ("music" if music else None)
    src = osi if kind == "original" else music
    title = osi.get("original_audio_title") if kind == "original" else asset.get("title")
    artist = _d(osi.get("ig_artist")).get("username") if kind == "original" else asset.get("display_artist")
    using = _count(src.get("formatted_clips_media_count")) if src else None
    if using is None and music:
        using = _count(asset.get("formatted_clips_media_count"))
    rank = osi.get("trend_rank")
    info_c = _d(music.get("music_consumption_info"))
    allow = info_c.get("allow_media_creation_with_music")
    over = _d(clips.get("mashup_info")).get("has_nonmimicable_additional_audio")
    aid = asset.get("audio_asset_id") if kind == "music" else None
    audio = {"kind": kind, "title": title or None, "artist": artist or None, "reels_using_it": using,
             "trend_rank": _int(rank),
             "start_ms": _int(info_c.get("audio_asset_start_time_in_ms")) if kind == "music" else None,
             "asset_id": str(aid) if aid not in (None, "") else None,
             "can_use": allow if kind == "music" and isinstance(allow, bool) else None,
             "voice_over": over if isinstance(over, bool) else None}
    gen = item.get("gen_ai_detection_method")
    gen = gen.get("detection_method") if isinstance(gen, dict) else gen
    ai = str(gen).strip() if gen and str(gen).strip().upper() not in ("NONE", "NULL", "") else None
    mashed = _d(clips.get("mashup_info")).get("has_been_mashed_up")
    collab = [c.get("username") for c in (item.get("coauthor_producers") or []) if isinstance(c, dict) and c.get("username")]
    pk = user.get("pk")
    return {"creator": user.get("username") or None, "creator_name": user.get("full_name") or None,
            "creator_id": str(pk) if pk not in (None, "") else None,
            "verified": user.get("is_verified") if isinstance(user.get("is_verified"), bool) else None,
            "account_type": {1: "personal", 2: "business", 3: "creator"}.get(user.get("account_type")),
            "views": views, "likes": _int(item.get("like_count")), "comments": _int(item.get("comment_count")),
            "shares": _int(item.get("reshare_count")), "reposts": _int(item.get("media_repost_count")),
            "counts_hidden": item.get("like_and_view_counts_disabled")
            if isinstance(item.get("like_and_view_counts_disabled"), bool) else None,
            "posted_at": posted_at, "posted": posted, "language": item.get("original_lang_for_translations") or None,
            "has_audio": item.get("has_audio") if isinstance(item.get("has_audio"), bool) else None,
            "duration": item.get("video_duration") if isinstance(item.get("video_duration"), (int, float)) else None,
            "audio": audio, "collab_with": collab,
            "paid_partnership": item.get("is_paid_partnership") if isinstance(item.get("is_paid_partnership"), bool) else None,
            "affiliate": item.get("is_affiliate_post") if isinstance(item.get("is_affiliate_post"), bool) else None,
            "ai_label": ai, "remixed": mashed if isinstance(mashed, bool) else None,
            "from_template": bool(clips.get("template_info"))}


def _int(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _error(stderr: str) -> str:
    low = (stderr or "").lower()
    if "login" in low or "private" in low or "rate-limit" in low or "rate limit" in low:
        return "Instagram needs a login or blocked the request: log in to Instagram in Edge and try again"
    if "no video formats" in low:
        return "this link has no video (is it a photo post?)"
    return (stderr or "yt-dlp failed").strip()[-300:]


def fetch_reel(url: str, code: str, input_dir: Path, download: bool = True) -> dict:
    input_dir = Path(input_dir)
    if download:
        input_dir.mkdir(parents=True, exist_ok=True)
        args = ["--no-update", "--cookies-from-browser", COOKIES, "-f", "bv*+ba/b", "--merge-output-format", "mp4",
                "-o", str(input_dir.resolve() / f"ig-{code}.%(ext)s"), "--write-pages", "--no-simulate", "-J", url]
    else:
        args = ["--no-update", "--cookies-from-browser", COOKIES, "--skip-download", "--write-pages", "-J", url]
    pages = Path(tempfile.mkdtemp(prefix="reel-pages-"))
    try:
        try:
            p = run_ytdlp(args, cwd=pages)
        except subprocess.TimeoutExpired as exc:
            raise FetchError("the download took too long; try again") from exc
        except FileNotFoundError as exc:
            raise FetchError("yt-dlp is not installed") from exc
        if p.returncode != 0:
            raise FetchError(_error(p.stderr or ""))
        try:
            info = json.loads(p.stdout)
        except ValueError as exc:
            raise FetchError("yt-dlp gave no readable details for this link") from exc
        file = input_dir / f"ig-{code}.mp4" if download else None
        if download and not file.exists():
            raise FetchError("the download finished but the video file is missing")
        media = media_from_pages(pages, code)
        counts = counts_from_pages(pages)
        attribution = music_attribution_from_pages(pages)
    finally:
        shutil.rmtree(pages, ignore_errors=True)
    up = str(info.get("upload_date") or "")
    posted = f"{up[:4]}-{up[4:6]}-{up[6:8]}" if re.fullmatch(r"\d{8}", up) else None
    views = _int(info.get("view_count"))
    if views is None:
        views = _int(info.get("play_count"))
    if views is None:
        views = counts.get("play_count") or counts.get("ig_play_count")
    meta = {"creator": info.get("channel") or info.get("uploader_id") or "",
            "creator_name": info.get("uploader") or "", "views": views,
            "likes": _int(info.get("like_count")), "comments": _int(info.get("comment_count")),
            "shares": counts.get("reshare_count"),
            "posted": posted, "caption": info.get("description") or "", "url": url,
            "duration": info.get("duration")}
    if media:
        for k, v in stats_from_media(media).items():
            if v is not None or k not in meta:
                meta[k] = v
    if not _d(meta.get("audio")).get("kind"):
        keep = _d(meta.get("audio")).get("voice_over")
        blank = {"reels_using_it": None, "trend_rank": None, "start_ms": None, "asset_id": None, "can_use": None,
                 "voice_over": keep}
        if attribution:
            meta["audio"] = {"kind": "original" if attribution["original"] else "music",
                             "title": attribution["title"], "artist": attribution["artist"], **blank}
        elif info.get("track"):
            meta["audio"] = {"kind": "music", "title": info["track"],
                             "artist": info.get("artist") or info.get("creator") or None, **blank}
    return {"file": file, "meta": meta, "raw": media}
