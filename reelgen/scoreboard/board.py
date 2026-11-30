"""The scoreboard's numbers: per-post Instagram and YouTube figures, the bar, and the formats compared against it.

`board(cid)` is what the studio page shows (see the contract in the scoreboard docs): every post with its newest
numbers, one row per format with a plain verdict, and the bar the test formats must beat. Sends, comments, saves and
reposts are counted per 1,000 viewers; at a couple of thousand views one or two shares is noise, so every verdict
carries its sample size and a lower bound.
"""
from __future__ import annotations

import math
from typing import Any

from reelgen.scoreboard import store

Z90 = 1.2816          # one-sided 90 %
MIN_VIEWERS = 500     # below this a format row's verdict is "few"
LABELS = {"story": "Story", "list": "List", "explainer": "Explainer", "demo": "Demo", "skit": "Skit",
          "opinion": "Opinion", "news": "News", "other": "Other", "spot_it": "Spot it",
          "pov_choice": "POV choice", "comments_decide": "Comments decide", "guess": "Guess",
          "before": "Before the test"}
METRICS = ("sends", "comments", "saves", "reposts")
BASE_KEYS = ("sends", "comments", "saves", "reposts", "follows")
ROW_KEYS = ("sends", "comments", "saves", "reposts", "follows", "profile_visits")


# ---------------------------------------------------------------------------------------------------------- maths


def per_1k(k: float | None, n: float | None) -> float | None:
    """`k` per 1,000 of `n`, 2 decimals; None when either is unknown."""
    if k is None or not n:
        return None
    return round(1000 * k / n, 2)


def lower_per_1k(k: float | None, n: float | None, z: float = Z90) -> float | None:
    """Lower confidence bound of a rate per 1,000 (Poisson, Wilson-Hilferty approximation)."""
    if k is None or not n:
        return None
    if k <= 0:
        return 0.0
    low = k * (1 - 1 / (9 * k) - z / (3 * math.sqrt(k))) ** 3
    return round(1000 * max(low, 0.0) / n, 2)


def _fmt(x: float | None) -> str:
    return "?" if x is None else f"{x:g}"


def verdict(k: float | None, n: float | None, baseline: float | None, target: float | None, what: str) -> dict:
    """Does `k` out of `n` viewers beat the bar? One plain sentence says why."""
    rate, low = per_1k(k, n), lower_per_1k(k, n)
    out = {"state": "no", "rate": rate, "low": low, "target": target, "baseline": baseline, "text": ""}
    if target is None:
        out.update(state="no_bar", text="There is no bar yet.")
        return out
    if not n or n < MIN_VIEWERS or rate is None:
        out.update(state="few", text=f"Only {int(n or 0):,} viewers so far: too few to tell.")
        return out
    base = baseline or 0.0
    if rate >= target and (low or 0) > base:
        out["state"] = "beats"
    elif rate >= target:
        out["state"] = "maybe"
    elif rate > base:
        out["state"] = "better"
    noun = what[:-1] if int(k or 0) == 1 and what.endswith("s") else what
    out["text"] = (f"{int(k or 0):,} {noun} from {int(n):,} viewers: {_fmt(rate)} per 1,000 (at least {_fmt(low)}). "
                   f"The bar is {_fmt(target)}; before the test it was {_fmt(baseline)}.")
    if out["state"] == "maybe":
        out["text"] += " That could still be luck."
    return out


def _label(key: str) -> str:
    return LABELS.get(key) or key.replace("_", " ").capitalize()


def _round(x: float | None, nd: int = 1) -> float | None:
    return None if x is None else round(x, nd)


def _wmean(pairs: list[tuple[float | None, float]]) -> float | None:
    """Weighted mean over the pairs that have a value and a positive weight."""
    use = [(v, w) for v, w in pairs if v is not None and w and w > 0]
    tw = sum(w for _, w in use)
    return round(sum(v * w for v, w in use) / tw, 1) if tw else None


def _sum(vals: list[Any]) -> int:
    return int(sum(v for v in vals if v is not None))


# -------------------------------------------------------------------------------------------------- per-post numbers


def _ig_now(cid: str, rid: str, recorded_at: str | None, reel: dict, post: dict) -> dict:
    """A post's newest Instagram numbers."""
    views, viewers = reel.get("views"), reel.get("viewers")
    n = viewers or views
    length = reel.get("length_s") or (post.get("instagram") or {}).get("length_s")
    avg = reel.get("avg_watch_s")
    curve = sorted(([float(t), float(p)] for t, p in reel.get("curve") or []), key=lambda c: c[0])
    end_pct = end_t = None
    if length and curve and curve[-1][0] >= 0.8 * length:
        # "still watching at the end": at 95 % of the length, like YouTube's curve[95] (the very last seconds drop
        # as the reel loops); with only a few labelled points, the last one past 80 %
        at = 0.95 * float(length)
        end_t, end_pct = curve[-1]
        for (t0, p0), (t1, p1) in zip(curve, curve[1:]):
            if t0 <= at <= t1:
                end_t, end_pct = round(at, 1), round(p0 + (p1 - p0) * (at - t0) / max(1e-9, t1 - t0), 1)
                break
    skip = (reel.get("rates") or {}).get("skip") or {}
    cf = reel.get("cover_frame")
    checks = reel.get("checks") or []
    visits, follows = reel.get("profile_visits"), reel.get("follows")
    counts = {"sends": reel.get("shares"), "comments": reel.get("comments"), "saves": reel.get("saves"),
              "reposts": reel.get("reposts"), "likes": reel.get("likes"), "follows": follows,
              "profile_visits": visits}
    return {
        "read_id": rid, "recorded_at": recorded_at, "key": reel.get("key"), "views": views, "viewers": viewers,
        "avg_watch_s": avg, "length_s": length,
        "watched_pct": _round(avg / length * 100) if avg is not None and length else None,
        "skip_pct": skip.get("pct"), "skip_label": skip.get("label"), "end_pct": end_pct, "end_t": end_t,
        "likes": reel.get("likes"), "comments": reel.get("comments"), "shares": reel.get("shares"),
        "saves": reel.get("saves"), "reposts": reel.get("reposts"), "follows": follows,
        "profile_visits": visits, "followers_pct": reel.get("followers_pct"),
        "per_1k": {k: per_1k(v, n) for k, v in counts.items()},
        "follow_per_visit": round(follows / visits, 3) if follows is not None and visits else None,
        "curve": curve,
        "cover_url": f"/api/scoreboard/{cid}/instagram/{rid}/files/{cf}" if cf else None,
        # failed checks that are our reading's doubt (not Instagram disagreeing with itself)
        "checks_failed": sum(1 for c in checks if not c.get("ok") and not c.get("instagram")),
        "checks": checks, "conflicts": reel.get("conflicts") or [],
        "sources": reel.get("sources") or {}, "age": reel.get("age") or {},
    }


def _yt_now(rid: str, read_at: str | None, v: dict) -> dict:
    curve = v.get("curve")
    views = v.get("views")
    return {
        "read_id": rid, "read_at": read_at, "views": views, "engaged_views": v.get("engaged_views"),
        "stayed_pct": v.get("stayed_pct"), "avg_view_s": v.get("avg_view_s"), "avg_pct": v.get("avg_pct"),
        "likes": v.get("likes"), "comments": v.get("comments"), "shares": v.get("shares"), "subs": v.get("subs"),
        "end_pct": curve[95] if isinstance(curve, list) and len(curve) == 100 else None,
        "per_1k": {k: per_1k(v.get(k), views) for k in ("shares", "comments", "likes", "subs")},
        "curve": curve if isinstance(curve, list) else None,
    }


def _local_iso(stamp: str | None) -> str | None:
    """A YouTube time ("2026-11-25T13:51:27.000Z") as local time without a zone, like the other dates here."""
    if not stamp:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except ValueError:
        return stamp


def _is_before(post: dict, posted_at: str | None, started: str | None) -> bool:
    if post.get("before_test") is not None:
        return bool(post["before_test"])
    if started is None:
        return True
    return bool(posted_at) and posted_at[:10] < started


def _build_posts(cid: str, started: str | None) -> list[dict]:
    """Every post as the page shows it, newest first."""
    ig_hist: dict[str, list[tuple[dict, dict]]] = {}
    for read in store.ig_reads(cid):                     # oldest recording first
        for reel in read.get("reels") or []:
            if reel.get("post"):
                ig_hist.setdefault(reel["post"], []).append((read, reel))
    yt_hist: dict[str, list[tuple[dict, dict]]] = {}
    for read in store.yt_reads(cid):                     # oldest first
        for v in read.get("videos") or []:
            if v.get("id"):
                yt_hist.setdefault(v["id"], []).append((read, v))

    out = []
    for post in store.posts(cid):
        pid = post["id"]
        st = store.story(post.get("story"))
        yid = (post.get("youtube") or {}).get("id")
        igh, yth = ig_hist.get(pid, []), yt_hist.get(yid, []) if yid else []
        own_f, own_m = post.get("format"), post.get("mechanic")
        fmt = own_f if own_f is not None else (st["format"] if st else "story")
        mech = own_m if own_m is not None else (st["mechanic"] if st else "none")
        format_from = "post" if (own_f is not None or own_m is not None) else ("story" if st else "default")

        # when it went up: the date set on the post, else YouTube's publish time (the real one), else the first
        # Instagram recording (only a bound: it is made after posting). A post date that is just a recording's time
        # gives way to YouTube's too (26 Nov: Jinn ka Nikah, posted on the 25th, was dated by a 02:47 recording on
        # the 26th and landed inside the test).
        recorded = [r.get("recorded_at") for r, _ in igh if r.get("recorded_at")]
        published = next((_local_iso(v.get("published_at")) for _, v in yth if v.get("published_at")), None)
        posted_at = post.get("posted_at")
        if published and (not posted_at or posted_at in recorded):
            posted_at = published
        elif not posted_at and recorded:
            posted_at = recorded[0]
        before = _is_before(post, posted_at, started)
        group = mech if mech != "none" else fmt   # the format row; before-test posts are pooled apart

        ig = _ig_now(cid, igh[-1][0]["id"], igh[-1][0].get("recorded_at"), igh[-1][1], post) if igh else None
        yt = _yt_now(yth[-1][0]["id"], yth[-1][0].get("read_at"), yth[-1][1]) if yth else None
        out.append({
            "id": pid, "title": post.get("title"), "notes": post.get("notes") or "",
            "story": {"id": st["id"], "title": st["title"]} if st else None, "job": post.get("job"),
            "caption": (st or {}).get("caption") or "", "pinned_comment": (st or {}).get("pinned_comment") or "",
            "format": fmt, "mechanic": mech, "format_from": format_from,
            "group": group, "group_label": _label(group),
            "before_test": before, "posted_at": posted_at,
            "instagram": post.get("instagram") or {"url": None, "code": None, "covers": [], "length_s": None},
            "youtube_id": yid, "ig": ig, "yt": yt,
            "ig_history": [{"read_id": r["id"], "recorded_at": r.get("recorded_at"), "views": x.get("views"),
                            "viewers": x.get("viewers"), "shares": x.get("shares"), "comments": x.get("comments"),
                            "saves": x.get("saves"), "reposts": x.get("reposts"), "follows": x.get("follows"),
                            "skip_pct": ((x.get("rates") or {}).get("skip") or {}).get("pct")} for r, x in igh],
            "yt_history": [{"read_id": r["id"], "read_at": r.get("read_at"), "views": v.get("views"),
                            "shares": v.get("shares"), "comments": v.get("comments"), "likes": v.get("likes"),
                            "stayed_pct": v.get("stayed_pct")} for r, v in yth],
        })
    out.sort(key=lambda p: p["title"] or "")
    dated = sorted((p for p in out if p["posted_at"]), key=lambda p: p["posted_at"], reverse=True)
    return dated + [p for p in out if not p["posted_at"]]


# ---------------------------------------------------------------------------------------------- pooling, baseline


def _n(ig: dict) -> int:
    return int(ig.get("viewers") or ig.get("views") or 0)


def _pool(posts: list[dict], keys: tuple[str, ...]) -> tuple[dict, int, dict]:
    """Counts, viewers and per-1,000 rates summed over the posts that have Instagram numbers."""
    igs = [p["ig"] for p in posts if p["ig"]]
    field = {"sends": "shares", "comments": "comments", "saves": "saves", "reposts": "reposts",
             "follows": "follows", "profile_visits": "profile_visits"}
    counts = {k: _sum([i.get(field[k]) for i in igs]) for k in keys}
    viewers = sum(_n(i) for i in igs)
    return counts, viewers, {k: per_1k(c, viewers) for k, c in counts.items()}


def _baseline_of(posts: list[dict]) -> dict | None:
    """The bar's starting point: the before-test posts with Instagram numbers, pooled."""
    use = [p for p in posts if p["before_test"] and p["ig"]]
    if not use:
        return None
    counts, viewers, rates = _pool(use, BASE_KEYS)
    return {"reels": len(use), "viewers": viewers, "posts": [p["id"] for p in use], "counts": counts, "per_1k": rates}


def _targets(base: dict | None, multiple: float, floor: float) -> dict:
    if not base:
        return {m: None for m in METRICS}
    return {m: round(max(multiple * (base["per_1k"].get(m) or 0.0), floor), 2) for m in METRICS}


def _row(key: str, posts: list[dict], base: dict | None, targets: dict, before: bool) -> dict:
    counts, viewers, rates = _pool(posts, ROW_KEYS)
    igs = [p["ig"] for p in posts if p["ig"]]
    wm = lambda f: _wmean([(i.get(f), _n(i)) for i in igs])      # noqa: E731
    yts = [p["yt"] for p in posts if p["yt"]]
    yviews = _sum([y.get("views") for y in yts])
    yshares = [y.get("shares") for y in yts if y.get("shares") is not None]
    verdicts = {}
    for m, what in (("sends", "sends"), ("comments", "comments"), ("saves", "saves"), ("reposts", "reposts")):
        if before:
            verdicts[m] = {"state": "baseline", "rate": rates[m], "low": lower_per_1k(counts[m], viewers),
                           "target": targets.get(m), "baseline": rates[m],
                           "text": "This is the bar's starting point."}
        else:
            verdicts[m] = verdict(counts[m], viewers, (base or {}).get("per_1k", {}).get(m), targets.get(m), what)
    return {
        "key": key, "label": _label(key), "before_test": before, "reels": len(posts),
        "posts": [p["id"] for p in posts], "viewers": viewers, "counts": counts, "per_1k": rates,
        "skip_pct": wm("skip_pct"), "end_pct": wm("end_pct"), "avg_watch_s": wm("avg_watch_s"),
        "watched_pct": wm("watched_pct"),
        "yt": {"videos": len(yts), "views": yviews,
               "stayed_pct": _wmean([(y.get("stayed_pct"), y.get("views") or 0) for y in yts]),
               "shares_per_1k": per_1k(sum(yshares), yviews) if yshares else None},
        "verdicts": verdicts,
    }


# --------------------------------------------------------------------------------------------------------- the board


def baseline(cid: str) -> dict | None:
    """The live baseline, from the before-test posts' newest Instagram numbers."""
    return _baseline_of(_build_posts(cid, store.settings(cid)["test"]["started"]))


def board(cid: str) -> dict:
    """Everything the scoreboard page shows for one channel."""
    st = store.settings(cid)
    bar = st["bar"]
    posts = _build_posts(cid, st["test"]["started"])
    live = _baseline_of(posts)
    used = bar.get("baseline") or live
    targets = _targets(used, float(bar.get("multiple") or 3.0), float(bar.get("floor_per_1k") or 0.0))

    rows = []
    before = [p for p in posts if p["before_test"]]
    if before:
        rows.append(_row("before", before, used, targets, True))
    groups: dict[str, list[dict]] = {}
    for p in posts:
        if not p["before_test"]:
            groups.setdefault(p["group"], []).append(p)
    test_rows = [_row(k, ps, used, targets, False) for k, ps in groups.items()]
    test_rows.sort(key=lambda r: (r["per_1k"]["sends"] is None, -(r["per_1k"]["sends"] or 0), r["key"]))
    rows.extend(test_rows)

    # the loop (reelgen/loop.py, docs/kallaway-methods.md phase 5): each post against the channel's usual, and the
    # own template already read from a winner
    from reelgen import loop
    from reelgen.config import load_config
    cfg = load_config()
    scores = loop.channel_scores(cid, cfg, posts)
    for p in posts:
        p["loop"] = {**scores["posts"][p["id"]], "own_template": loop.own_template_for(cid, p["id"]),
                     "link": loop.post_link(p)}

    ig_reads = store.ig_reads(cid)
    yt_reads = store.yt_reads(cid)
    existing = {p["id"] for p in store.posts(cid)}
    try:
        ch = store.channel(cid)
    except KeyError:
        ch = {"name": cid, "genre": None}
    newest_yt = yt_reads[-1] if yt_reads else None
    by_yt = {p["youtube_id"]: p["id"] for p in posts if p["youtube_id"]}
    return {
        "channel": {"id": cid, "name": ch.get("name") or cid, "genre": ch.get("genre"),
                    "instagram": st["instagram"]["handle"], "youtube_channel_id": st["youtube"]["channel_id"],
                    "youtube_browser": st["youtube"]["browser"], "posts": len(posts),
                    "last_ig_read": ig_reads[-1].get("recorded_at") if ig_reads else None,
                    "last_yt_read": newest_yt.get("read_at") if newest_yt else None},
        "settings": st,
        "bar": {"set_at": bar.get("set_at"), "multiple": bar.get("multiple"), "floor_per_1k": bar.get("floor_per_1k"),
                "baseline": bar.get("baseline"), "live_baseline": live, "targets": targets},
        "posts": posts,
        "usual": {**scores["usual"], "remake_min_x": loop.num(cfg, "remake_min_x"),
                  "min_viewers": loop.num(cfg, "usual_min_viewers")},
        "pull": _pull(cid, cfg),
        "formats": rows,
        "youtube_videos": [{"id": v.get("id"), "title": v.get("title"), "published_at": v.get("published_at"),
                            "length_s": v.get("length_s"), "views": v.get("views"), "post": by_yt.get(v.get("id"))}
                           for v in (newest_yt or {}).get("videos") or []],
        "reads": {
            "instagram": [{"id": r["id"], "recorded_at": r.get("recorded_at"), "read_at": r.get("read_at"),
                           "via": r.get("via"), "source": (r.get("source") or {}).get("name"),
                           "reels": len(r.get("reels") or []),
                           "failed_checks": sum(1 for x in r.get("reels") or [] for c in x.get("checks") or []
                                                if not c.get("ok") and not c.get("instagram")),
                           "unlinked": sum(1 for x in r.get("reels") or [] if x.get("post") not in existing)}
                          for r in reversed(ig_reads)],
            "youtube": [{"id": r["id"], "read_at": r.get("read_at"), "via": r.get("via"),
                         "videos": len(r.get("videos") or [])} for r in reversed(yt_reads)],
        },
        "stories": [{"id": s["id"], "title": s["title"], "format": s["format"], "mechanic": s["mechanic"]}
                    for s in store.stories(cid)],
    }


def _pull(cid: str, cfg: dict) -> dict | None:
    """Each story's pull against its numbers (reelgen/loop.py); None when the files can't be read."""
    from reelgen import loop
    try:
        return loop.pull_report(cid, cfg)
    except Exception:  # noqa: BLE001 - the board must still show
        return None


def set_bar(cid: str, test_started: str | None = None) -> dict:
    """Freeze the bar from the before-test posts as they stand now."""
    cutoff = test_started if test_started is not None else store.settings(cid)["test"]["started"]
    base = _baseline_of(_build_posts(cid, cutoff))
    if base is None:
        raise ValueError("There are no Instagram numbers yet to set the bar from")
    patch: dict[str, Any] = {"bar": {"baseline": base, "set_at": store.now_iso()}}
    if test_started is not None:
        patch["test"] = {"started": test_started}
    store.save_settings(cid, patch)
    return board(cid)
