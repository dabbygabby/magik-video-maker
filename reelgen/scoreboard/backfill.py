"""Import the reads we already have (the hand-made files under performance/) into the scoreboard's store.

Idempotent: a post is created only when its id is missing (a post the creator edited is never touched) and a read is
written only when its file is missing (read ids come from the recording time, so a second run finds them again).
"""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.scoreboard import store

TRR, SPEAKEZ = "theredriverr", "speakez"

IG_KEYS = {"jungle-p1": "jungle-ki-awaaz-1", "jungle-p2": "jungle-ki-awaaz-2", "jungle-p3": "jungle-ki-awaaz-3",
           "nainital-p1": "nainital-horror-1", "nainital-p2": "nainital-horror-2", "nainital-p3": "nainital-horror-3"}
TRR_POSTS = [
    # id, title, story, job, youtube id, key in 2026-11-25/youtube.json, cover
    ("jungle-ki-awaaz-1", "Jungle Ki Awaaz 1", None, "lucknow-series-p1", "5Dl3xhXnfpQ", "jungle-p1"),
    ("jungle-ki-awaaz-2", "Jungle Ki Awaaz 2", None, "lucknow-series-p2", "ff_OwfPRrbM", "jungle-p2"),
    ("jungle-ki-awaaz-3", "Jungle Ki Awaaz 3", None, "lucknow-series-p3", "WGW7SgI3nRg", "jungle-p3"),
    ("nainital-horror-1", "Nainital Horror 1", None, "uttarakhand-p1", "NP2ciZev8kk", "nainital-p1"),
    ("nainital-horror-2", "Nainital Horror 2", None, "uttarakhand-p2", "OxNE-QFVUVk", "nainital-p2"),
    ("nainital-horror-3", "Nainital Horror 3", None, "uttarakhand-p3", "MWE1EU58-sE", "nainital-p3"),
    ("chalawa", "Chalawa", "chalawa", "chalawa-p1", "UV3GGk9agb4", None),
    ("jinn-ka-nikah", "Jinn Ka Nikah", "jinn-ka-nikah", None, "aCq3c5NpL9c", None),
]
COVERS = {"chalawa": "Usne bas ghar chalne ko bola", "jinn-ka-nikah": "Chup baraat, phir bhi nikah"}
CHALAWA_POSTED = "2026-11-25T11:30:00"


# ---------------------------------------------------------------------------------------------------------- helpers


def _json(path: Path) -> Any:
    return store.read_json(path)


def _iso(text: str | None) -> str | None:
    """'2026-11-18 20:26' -> '2026-11-18T20:26:00'."""
    if not text:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?", str(text))
    return f"{m.group(1)}T{m.group(2)}:{m.group(3)}:{m.group(4) or '00'}" if m else None


def _num(x: Any) -> float | None:
    try:
        return None if x in (None, "") else float(x)
    except (TypeError, ValueError):
        return None


def _int(x: Any) -> int | None:
    v = _num(x)
    return None if v is None else int(round(v))


def _label(text: Any) -> str | None:
    t = str(text or "").strip().lower()
    for w in ("lower", "higher", "typical"):
        if t.startswith(w):
            return w
    return None


def _rate(pct: Any, label: Any = None) -> dict | None:
    return None if pct is None else {"pct": pct, "label": _label(label)}


def _reel(key: str, post: str | None, **f: Any) -> dict:
    """A Reel of the contract with every key present."""
    base: dict[str, Any] = {
        "key": key, "post": post, "cover": None, "caption": None, "cover_frame": None, "length_s": None,
        "views": None, "viewers": None, "avg_watch_s": None, "follows": None, "profile_visits": None,
        "likes": None, "comments": None, "reposts": None, "shares": None, "saves": None, "rates": {},
        "curve": [], "sources": {}, "followers_pct": None, "age": {}, "frames": [], "checks": [], "conflicts": []}
    base.update(f)
    base["rates"] = {k: v for k, v in (base["rates"] or {}).items() if v}
    return base


def _curve(src: Any) -> list[list[float]]:
    if isinstance(src, dict):
        pairs = [(float(t), float(p)) for t, p in src.items()]
    else:
        pairs = [(float(t), float(p)) for t, p in src or []]
    return [[t, p] for t, p in sorted(pairs)]


def _sources(src: dict | None) -> dict:
    return {("reels_tab" if k == "reels" else k): v for k, v in (src or {}).items()}


def _ig_read(cid: str, name: str, recorded_at: str, reels: list[dict], notes: str, account: str | None) -> bool:
    """Save an Instagram read unless its file exists; True when written."""
    rid = store.new_read_id(datetime.fromisoformat(recorded_at), set())
    if (store.ig_read_dir(cid, rid) / "read.json").exists():
        return False
    store.save_ig_read(cid, {
        "id": rid, "channel": cid, "via": "backfill",
        "source": {"name": name, "path": None, "size": None, "duration_s": None},
        "recorded_at": recorded_at, "read_at": recorded_at, "account": account, "models": None, "frames": None,
        "cost_usd": None, "notes": notes, "reels": reels})
    return True


def _yt_read(cid: str, read_at: str, browser: str | None, notes: str, videos: list[dict]) -> bool:
    rid = store.new_read_id(datetime.fromisoformat(read_at), set())
    if (store.yt_dir(cid) / f"{rid}.json").exists():
        return False
    store.save_yt_read(cid, {"id": rid, "channel": cid, "read_at": read_at, "via": "backfill", "browser": browser,
                             "yt_channel_id": store.settings(cid)["youtube"]["channel_id"], "notes": notes,
                             "videos": videos})
    return True


def _yt_video(vid: str, title: str | None, published: str | None, length_s: Any, **f: Any) -> dict:
    v: dict[str, Any] = {"id": vid, "title": title, "published_at": published, "length_s": _num(length_s),
                         "views": None, "engaged_views": None, "likes": None, "comments": None, "shares": None,
                         "subs": None, "stayed_pct": None, "avg_view_s": None, "avg_pct": None, "curve": None,
                         "rel": None}
    v.update(f)
    return v


def _ensure_settings(cid: str, channel_id: str, browser: str) -> None:
    if not store.settings(cid)["youtube"]["channel_id"]:
        store.save_settings(cid, {"youtube": {"channel_id": channel_id, "browser": browser}})


def _ensure_post(cid: str, data: dict) -> bool:
    if any(p["id"] == data["id"] for p in store.posts(cid)):
        return False
    store.create_post(cid, data)
    return True


# --------------------------------------------------------------------------------------------------- theredriverr


def _trr(step: Callable[[str], Any]) -> dict:
    root = store.perf_dir() / TRR
    summary = {"posts_created": 0, "ig_reads": 0, "yt_reads": 0}
    _ensure_settings(TRR, "UC2eaWt5dueorwIt001gFTfQ", "chrome")

    y25 = _json(root / "2026-11-25" / "youtube.json") or {}
    ig25 = _json(root / "2026-11-25" / "instagram.json") or {}
    ytv = {v.get("key"): v for v in y25.get("videos") or []}
    igv = {v.get("key"): v for v in ig25.get("videos") or []}

    for pid, title, story, job, yid, ykey in TRR_POSTS:
        posted = _iso((ytv.get(ykey) or {}).get("published")) if ykey else None
        if pid == "chalawa":
            posted = CHALAWA_POSTED
        covers, length = [], None
        ikey = next((k for k, v in IG_KEYS.items() if v == pid), None)
        if pid in COVERS:
            covers = [COVERS[pid]]
        elif ikey and ikey in igv:
            card = igv[ikey].get("card") or ""
            covers = [card] if card and not card.startswith("(none") else []
        if ikey and ikey in igv:
            length = igv[ikey].get("length_s")
        if _ensure_post(TRR, {"id": pid, "title": title, "story": story, "job": job, "posted_at": posted,
                              "instagram": {"covers": covers, "length_s": length}, "youtube": {"id": yid}}):
            summary["posts_created"] += 1

    # Instagram, 25 Nov 06:28 (six series reels)
    reels = []
    for i, v in enumerate(ig25.get("videos") or [], 1):
        card = v.get("card") or ""
        reels.append(_reel(
            f"r{i}", IG_KEYS.get(v.get("key")), cover=None if card.startswith("(none") else card or None,
            length_s=v.get("length_s"), views=v.get("views"), viewers=v.get("viewers"), avg_watch_s=v.get("avg_s"),
            follows=v.get("follows"), profile_visits=v.get("profile_visits"), likes=v.get("likes"),
            comments=v.get("comments"), reposts=v.get("reposts"), shares=v.get("shares"), saves=v.get("saves"),
            rates={"skip": _rate(v.get("skip"), v.get("skip_vs")), "share": _rate(v.get("share_rate")),
                   "like": _rate(v.get("like_rate")), "save": _rate(v.get("save_rate")),
                   "repost": _rate(v.get("repost_rate")), "comment": _rate(v.get("comment_rate"))},
            curve=_curve(v.get("points")), sources=_sources(v.get("sources")),
            followers_pct=v.get("followers_pct"), age=v.get("ages") or {}))
    if reels and _ig_read(TRR, "ScreenRecording_11-25-2026 06-28-44_1.MP4", "2026-11-25T06:28:44", reels,
                          ig25.get("_about") or "", TRR):
        summary["ig_reads"] += 1

    # Instagram, chalawa on 25 Nov (two recordings)
    for sub, name, at in (("2026-11-25-chalawa", "ScreenRecording_11-25-2026 12-57-54_1.MP4", "2026-11-25T12:57:54"),
                          ("2026-11-25-chalawa/read2", "ScreenRecording_11-25-2026 13-23-10_1.MP4",
                           "2026-11-25T13:23:10")):
        d = _json(root / sub / "instagram.json") or {}
        reels = []
        for v in (d.get("videos") or [])[:1]:
            curve = _curve(v.get("points") or v.get("tooltips"))
            reels.append(_reel(
                "r1", "chalawa", cover=COVERS["chalawa"], length_s=v.get("length_s"), views=v.get("views"),
                viewers=v.get("viewers"), avg_watch_s=v.get("avg_view_s"), follows=v.get("follows"),
                profile_visits=v.get("profile_visits"), likes=v.get("likes"), comments=v.get("comments"),
                reposts=v.get("reposts"), shares=v.get("shares"), saves=v.get("saves"),
                rates={"skip": _rate(v.get("skip"), v.get("skip_vs")), "share": _rate(v.get("share_rate")),
                       "like": _rate(v.get("like_rate")), "save": _rate(v.get("save_rate")),
                       "repost": _rate(v.get("repost_rate")), "comment": _rate(v.get("comment_rate"))},
                curve=curve, sources=_sources(v.get("sources")), followers_pct=v.get("followers_pct"),
                age=v.get("ages") or {}))
        if reels and _ig_read(TRR, name, at, reels, str(((d.get("videos") or [{}])[0]).get("_read") or ""), TRR):
            summary["ig_reads"] += 1

    # Instagram + YouTube, 26 Nov
    r26 = _json(root / "2026-11-26" / "read.json") or {}
    reels = []
    for i, (key, pid) in enumerate((("chalawa", "chalawa"), ("jinn_ka_nikah", "jinn-ka-nikah")), 1):
        v = (r26.get("instagram") or {}).get(key)
        if not v:
            continue
        reels.append(_reel(
            f"r{i}", pid, cover=v.get("cover"), length_s=v.get("length_s"), views=v.get("views"),
            viewers=v.get("viewers"), avg_watch_s=v.get("avg_watch_s"), follows=v.get("follows"),
            profile_visits=v.get("profile_visits"), likes=v.get("likes"), comments=v.get("comments"),
            reposts=v.get("reposts"), shares=v.get("shares"), saves=v.get("saves"),
            rates={"skip": _rate(v.get("skip_rate"), v.get("skip_vs_typical")), "share": _rate(v.get("share_rate")),
                   "like": _rate(v.get("like_rate"), v.get("like_vs_typical")), "save": _rate(v.get("save_rate")),
                   "repost": _rate(v.get("repost_rate")), "comment": _rate(v.get("comment_rate"))},
            curve=_curve(v.get("curve")), sources=_sources(v.get("sources")),
            followers_pct=v.get("followers_share"), age=v.get("age") or {}))
    if reels and _ig_read(TRR, "ScreenRecording_11-26-2026 02-47-54_1.MP4", "2026-11-26T02:47:54", reels,
                          r26.get("_about") or "", TRR):
        summary["ig_reads"] += 1

    # YouTube
    vids = [_yt_video(v["id"], v.get("title"), _iso(v.get("published")), v.get("length_s"), views=v.get("views"),
                      engaged_views=v.get("engaged_views"), likes=v.get("likes"), comments=v.get("comments"),
                      shares=v.get("shares"), subs=v.get("subs"), stayed_pct=v.get("vtr"),
                      avg_view_s=v.get("avg_view_s"), avg_pct=v.get("avg_pct"), curve=v.get("curve"),
                      rel=v.get("rel")) for v in y25.get("videos") or [] if v.get("id")]
    if vids and _yt_read(TRR, "2026-11-25T06:25:00", "chrome", y25.get("_about") or "", vids):
        summary["yt_reads"] += 1

    yc = _json(root / "2026-11-25-chalawa" / "youtube.json") or {}
    for r in yc.get("reads") or []:
        at = _iso(r.get("at"))
        if not at or not yc.get("id"):
            continue
        v = _yt_video(yc["id"], yc.get("title"), _iso(yc.get("published")), yc.get("length_s"),
                      views=r.get("views"), engaged_views=r.get("engaged_views"), likes=r.get("likes"),
                      comments=r.get("comments"), shares=r.get("shares"), subs=r.get("subs"),
                      stayed_pct=r.get("vtr"), avg_view_s=r.get("avg_view_s"))
        if _yt_read(TRR, at, "chrome", yc.get("_about") or "", [v]):
            summary["yt_reads"] += 1

    vids = []
    for key, v in (r26.get("youtube_shorts") or {}).items():
        if not isinstance(v, dict) or not v.get("id"):
            continue
        vids.append(_yt_video(v["id"], None, CHALAWA_POSTED if key == "chalawa" else None, None,
                              views=v.get("views"), likes=v.get("likes"), shares=v.get("shares"),
                              comments=v.get("comments"), stayed_pct=v.get("stayed_to_watch"),
                              avg_view_s=v.get("avg_view_s"), avg_pct=v.get("avg_pct"), subs=v.get("subs")))
    if vids and _yt_read(TRR, "2026-11-26T02:50:00", "chrome", r26.get("_about") or "", vids):
        summary["yt_reads"] += 1
    return summary


# ------------------------------------------------------------------------------------------------------- speakez


def _csv_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _speakez(step: Callable[[str], Any]) -> dict:
    perf = store.perf_dir()
    summary = {"posts_created": 0, "ig_reads": 0, "yt_reads": 0}
    _ensure_settings(SPEAKEZ, "UCj3xsqDCVKwMaudsLKBHEMg", "edge")
    files = [("speakez-2026-11-19.csv", "2026-11-19T12:00:00",
              "Instagram web insights and YouTube Studio, ~20 h after posting; the exact time wasn't recorded"),
             ("speakez-2026-11-19-1652.csv", "2026-11-19T16:52:00", "Instagram web insights, read at 16:52")]
    data = [(name, at, notes, _csv_rows(perf / name)) for name, at, notes in files]

    yt_id: dict[str, str] = {}
    for _, _, _, rows in data:
        for r in rows:
            m = re.search(r"youtube\.com/shorts/([A-Za-z0-9_-]{11})", r.get("link") or "")
            if r.get("platform") == "youtube" and m and r.get("job"):
                yt_id[r["job"]] = m.group(1)

    for _, _, _, rows in data:
        for r in rows:
            if r.get("platform") != "instagram" or not r.get("job"):
                continue
            link = (r.get("link") or "").strip()
            url = f"https://{link}" if "instagram.com" in link and not link.startswith("http") else link or None
            card = (r.get("hook_card") or "").strip()
            if _ensure_post(SPEAKEZ, {
                    "id": r["job"], "title": f"{r['series']} {r['part']}", "job": r["job"],
                    "posted_at": _iso(r.get("posted")),
                    "instagram": {"url": url if url and "instagram.com" in url else None,
                                  "covers": [card] if card else [], "length_s": _num(r.get("length_s"))},
                    "youtube": {"id": yt_id.get(r["job"])}}):
                summary["posts_created"] += 1

    for name, at, notes, rows in data:
        reels = []
        for i, r in enumerate([r for r in rows if r.get("platform") == "instagram"], 1):
            reels.append(_reel(
                f"r{i}", r["job"], cover=(r.get("hook_card") or "").strip() or None, length_s=_num(r.get("length_s")),
                views=_int(r.get("views")), viewers=_int(r.get("viewers_or_engaged") or r.get("reach")),
                avg_watch_s=_num(r.get("avg_watch_s")), likes=_int(r.get("likes")), comments=_int(r.get("comments")),
                shares=_int(r.get("shares")), saves=_int(r.get("saves")), follows=_int(r.get("follows_or_subs"))))
        if reels and _ig_read(SPEAKEZ, name, at, reels, notes, None):
            summary["ig_reads"] += 1
        vids = []
        for r in rows:
            m = re.search(r"youtube\.com/shorts/([A-Za-z0-9_-]{11})", r.get("link") or "")
            if r.get("platform") != "youtube" or not m:
                continue
            vids.append(_yt_video(
                m.group(1), f"{r['series']} {r['part']}", _iso(r.get("posted")), r.get("length_s"),
                views=_int(r.get("views")), engaged_views=_int(r.get("viewers_or_engaged")),
                avg_view_s=_num(r.get("avg_watch_s")), avg_pct=_num(r.get("avg_watch_pct")),
                stayed_pct=_num(r.get("stayed_to_watch_pct")), likes=_int(r.get("likes")),
                comments=_int(r.get("comments")), subs=_int(r.get("follows_or_subs"))))
        if vids and _yt_read(SPEAKEZ, at, "edge", notes, vids):
            summary["yt_reads"] += 1

    # 20 Nov: stated numbers read off a screen recording
    stated = _json(perf / "curves" / "2026-11-20" / "stated.json")
    lengths = _json(perf / "curves" / "2026-11-20" / "reels.json") or {}
    if isinstance(stated, dict):
        known = {p["id"] for p in store.posts(SPEAKEZ)}
        reels = []
        for job, v in stated.items():
            if job.startswith("_") or job not in known or not isinstance(v, dict):
                continue
            rates = {k: _rate(*(v.get("rates") or {}).get(k, [None, None])[:2]) for k in
                     ("skip", "share", "like", "save", "repost", "comment")}
            reels.append(_reel(
                f"r{len(reels) + 1}", job, length_s=(lengths.get(job) or {}).get("duration_s"),
                views=v.get("views"), viewers=v.get("viewers"), avg_watch_s=v.get("avg_watch_s"),
                follows=v.get("follows"), likes=v.get("likes"), comments=v.get("comments"),
                reposts=v.get("reposts"), shares=v.get("shares"), saves=v.get("saves"), rates=rates))
        if reels and _ig_read(SPEAKEZ, "recording.mp4 (20 Nov 2026)", "2026-11-20T04:17:00", reels,
                              stated.get("_note") or "", None):
            summary["ig_reads"] += 1
    return summary


def backfill(step: Callable[[str], Any] = print) -> dict:
    """Import every read we already have; returns what was created per channel."""
    out = {}
    for cid, fn in ((TRR, _trr), (SPEAKEZ, _speakez)):
        out[cid] = fn(step)
        s = out[cid]
        step(f"{cid}: {s['posts_created']} posts, {s['ig_reads']} Instagram reads, {s['yt_reads']} YouTube reads")
    return out
