"""The loop (Phase 5 of docs/kallaway-methods.md, ADR 0053): our own posted numbers decide which templates are written on.

- **A channel's usual** is the median Instagram sends per 1,000 viewers of its last `usual_posts` posts that reached
  `usual_min_viewers`, never below `usual_floor_per_1k`. One usual per channel, the post judged included: leaving it
  out moved the median of TheRedRiverr's 8 posts from 2.0 to 1.5 for its best posts and made 3-send reels "winners".
- **A winner** beats its usual `remake_min_x` times, and its 90 % lower bound beats the usual too, so one or two lucky
  sends don't count. The scoreboard flags it; the creator's button reads it into an own template (`own: true`).
- **A remake is due** `remake_after_days` after the winner went up, and never within `remake_min_gap_days` of the
  template's last use. Until then the own template is hidden from every picker (his takes days later didn't work).
- **Templates wear out.** A template's uses are the stories written on it (live or archived) joined to their posts.
  After `template_rest_after` judged takes in a row below the usual, it rests for `template_rest_days`.

Every number is a config key (config.yaml); nothing here is stored: uses and states are worked out from the files.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta
from typing import Any

DEFAULTS: dict[str, Any] = {
    "remake_min_x": 2.5, "remake_after_days": 60, "remake_min_gap_days": 14,
    "usual_posts": 20, "usual_min_viewers": 500, "usual_floor_per_1k": 1.0,
    "template_rest_days": 30, "template_rest_after": 2, "pull_grade_days": 7,
}
PULLS = ("everyone", "most", "niche")


def num(cfg: dict | None, key: str) -> Any:
    v = (cfg or {}).get(key)
    return DEFAULTS[key] if v is None else v


def day(stamp: Any) -> date | None:
    """The date of '2026-11-29', '2026-11-29T15:09:35' or a date; None otherwise."""
    if isinstance(stamp, datetime):
        return stamp.date()
    if isinstance(stamp, date):
        return stamp
    try:
        return date.fromisoformat(str(stamp or "")[:10])
    except ValueError:
        return None


def _today(today: Any = None) -> date:
    return day(today) or date.today()


# ------------------------------------------------------------------------------------------------- post numbers


def _post_rows(cid: str) -> list[dict[str, Any]]:
    from reelgen.scoreboard import board, store
    return board._build_posts(cid, store.settings(cid)["test"]["started"])


def _ig(row: dict[str, Any]) -> tuple[int, int | None]:
    ig = row.get("ig") or {}
    return int(ig.get("viewers") or ig.get("views") or 0), ig.get("shares")


def usual(rows: list[dict[str, Any]], cfg: dict | None = None, exclude: str | None = None) -> dict[str, Any]:
    """The channel's usual sends per 1,000 from these board rows (the newest `usual_posts`), without `exclude`."""
    from reelgen.scoreboard.board import per_1k
    use = []
    for r in sorted(rows, key=lambda r: r.get("posted_at") or "", reverse=True):
        n, k = _ig(r)
        if r["id"] != exclude and k is not None and n >= int(num(cfg, "usual_min_viewers")):
            use.append(per_1k(k, n))
    use = use[: int(num(cfg, "usual_posts"))]
    median = round(statistics.median(use), 2) if use else None
    floor = float(num(cfg, "usual_floor_per_1k"))
    return {"per_1k": round(max(median if median is not None else floor, floor), 2), "median": median, "posts": len(use)}


def score(row: dict[str, Any], rows: list[dict[str, Any]], cfg: dict | None = None,
          u: dict[str, Any] | None = None) -> dict[str, Any]:
    """One post against its channel's usual (`u`, else worked out from `rows`): per_1k, its lower bound, x usual and a
    state (few | below | usual | above | winner) with one plain sentence."""
    from reelgen.scoreboard.board import lower_per_1k, per_1k
    n, k = _ig(row)
    u = u or usual(rows, cfg)
    out = {"viewers": n, "sends": k, "per_1k": per_1k(k, n), "low": lower_per_1k(k, n), "usual": u["per_1k"],
           "usual_posts": u["posts"], "x": None, "state": "few", "text": ""}
    min_n, min_x = int(num(cfg, "usual_min_viewers")), float(num(cfg, "remake_min_x"))
    if k is None or n < min_n:
        out["text"] = f"Only {n:,} Instagram viewers so far: too few to compare with the usual."
        return out
    x = round(out["per_1k"] / u["per_1k"], 1)
    out["x"] = x
    if x >= min_x and (out["low"] or 0) > u["per_1k"]:
        out["state"] = "winner"
    elif x >= min_x:
        out["state"] = "above"            # high, but it could still be luck
    elif x >= 1:
        out["state"] = "usual"
    else:
        out["state"] = "below"
    out["text"] = (f"{out['per_1k']:g} sends per 1,000 (at least {out['low']:g}) against a usual of {u['per_1k']:g}: "
                   f"{x:g}x.")
    if out["state"] == "winner":
        out["text"] += " A winner: it can become a template and be remade."
    elif out["state"] == "above":
        out["text"] += " High, but that could still be luck."
    return out


def channel_scores(cid: str, cfg: dict | None = None, rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """{"usual": the channel's usual, "posts": {post id: score}}."""
    rows = _post_rows(cid) if rows is None else rows
    u = usual(rows, cfg)
    return {"usual": u, "posts": {r["id"]: score(r, rows, cfg, u) for r in rows}}


# ---------------------------------------------------------------------------------------------- template uses


def _all_scores(cfg: dict | None) -> dict[tuple[str, str], dict[str, Any]]:
    from reelgen.scoreboard import store
    out = {}
    for c in store.channels():
        try:
            rows = _post_rows(c["id"])
        except (KeyError, OSError, ValueError):
            continue
        sc = channel_scores(c["id"], cfg, rows)["posts"]
        for r in rows:
            out[(c["id"], r["id"])] = {**sc[r["id"]], "posted_at": r.get("posted_at")}
    return out


def uses_index(cfg: dict | None = None) -> dict[str, list[dict[str, Any]]]:
    """Every template's uses, oldest first: the stories written on it (live or archived), posted or not, with their
    post's numbers. A story with several posts (Instagram and YouTube as two posts) counts once, by its first post."""
    from reelgen.scoreboard import store
    scores = _all_scores(cfg)
    by_story: dict[str, list[tuple[str, dict]]] = {}
    for c in store.channels():
        for p in store.posts(c["id"]):
            if p.get("story"):
                by_story.setdefault(p["story"], []).append((c["id"], p))
    out: dict[str, list[dict[str, Any]]] = {}
    for s in store.stories():
        st = store.story(s["id"])
        tid = (st or {}).get("template")
        if not tid:
            continue
        linked = sorted(by_story.get(s["id"], []), key=lambda cp: cp[1].get("posted_at") or "9999")
        use = {"story": s["id"], "title": st["title"], "archived": st["archived"], "channel": st.get("channel"),
               "made_at": st.get("created_at"), "posted": bool(linked), "post": None, "posted_at": None,
               "per_1k": None, "x": None, "state": None, "pull": st.get("pull")}
        if linked:
            cid, p = linked[0]
            sc = scores.get((cid, p["id"])) or {}
            use.update(post={"channel": cid, "id": p["id"], "title": p.get("title")},
                       posted_at=sc.get("posted_at") or p.get("posted_at"), per_1k=sc.get("per_1k"), x=sc.get("x"),
                       state=sc.get("state"), viewers=sc.get("viewers"))
        out.setdefault(tid, []).append(use)
    for rows in out.values():
        rows.sort(key=lambda u: str(u.get("posted_at") or u.get("made_at") or ""))
    return out


def rest(uses: list[dict[str, Any]], cfg: dict | None = None, today: Any = None) -> dict[str, Any]:
    """Whether the template rests: its last `template_rest_after` judged takes (posted, enough viewers) were all below
    the usual, and the last of them went up less than `template_rest_days` ago."""
    need, days = int(num(cfg, "template_rest_after")), int(num(cfg, "template_rest_days"))
    judged = [u for u in uses if u.get("posted") and u.get("x") is not None]
    last = judged[-need:] if need > 0 else []
    out = {"resting": False, "until": None, "text": ""}
    if need <= 0 or len(last) < need or any(u["x"] >= 1 for u in last):
        return out
    since = day(last[-1].get("posted_at"))
    until = (since or _today(today)) + timedelta(days=days)
    if _today(today) < until:
        xs = ", ".join(f"{u['x']:g}x" for u in last)
        out.update(resting=True, until=until.isoformat(),
                   text=f"Resting until {until.isoformat()}: its last {need} takes were below the usual ({xs}).")
    return out


def remake(t: dict[str, Any], uses: list[dict[str, Any]], cfg: dict | None = None, today: Any = None) -> dict[str, Any]:
    """For our own winner read into a template: is its remake due? Due `remake_after_days` after it went up, and not
    within `remake_min_gap_days` of the template's last use (a story written on it)."""
    out = {"own": bool(t.get("own")), "due": False, "from": None, "text": ""}
    if not t.get("own"):
        return out
    src = t.get("from_post") or {}
    went_up = day(src.get("posted_at")) or day(t.get("posted")) or day(t.get("made_at")) or _today(today)
    start = went_up + timedelta(days=int(num(cfg, "remake_after_days")))
    used = [d for d in (day(u.get("made_at") or u.get("posted_at")) for u in uses) if d]
    if used:
        start = max(start, max(used) + timedelta(days=int(num(cfg, "remake_min_gap_days"))))
    out["from"] = start.isoformat()
    if _today(today) >= start:
        x = src.get("x")
        out.update(due=True, text=f"Our own winner{f' ({x:g}x usual)' if x else ''}: its remake is due, in a new world.")
    else:
        out["text"] = f"Our own winner: its remake is due from {start.isoformat()}."
    return out


def state(t: dict[str, Any], uses: list[dict[str, Any]] | None, cfg: dict | None = None, today: Any = None) -> dict[str, Any]:
    """A template's loop state: its uses, whether it rests, and (own templates) whether its remake is due.
    `available` is false while it rests or while an own template's remake is not yet due."""
    uses = uses or []
    r, m = rest(uses, cfg, today), remake(t, uses, cfg, today)
    available = not r["resting"] and (not m["own"] or m["due"])
    posted = [u for u in uses if u.get("posted")]
    judged = [u for u in posted if u.get("x") is not None]
    return {"uses": uses, "takes": len(uses), "posted": len(posted),
            "mean_x": round(statistics.mean(u["x"] for u in judged), 2) if judged else None,
            "rest": r, "remake": m, "available": available}


def states(tpls: list[dict[str, Any]], cfg: dict | None = None, today: Any = None) -> dict[str, dict[str, Any]]:
    idx = uses_index(cfg)
    return {t["id"]: state(t, idx.get(t["id"]), cfg, today) for t in tpls}


def available(tpls: list[dict[str, Any]], cfg: dict | None = None, today: Any = None) -> list[dict[str, Any]]:
    """The templates a picker may offer: resting ones and own ones not yet due are left out. Fails open: when the
    numbers can't be read, every template stays."""
    if not tpls:
        return tpls
    try:
        st = states(tpls, cfg, today)
    except Exception:  # noqa: BLE001 - the scoreboard's files must never stop a story being written
        return tpls
    return [t for t in tpls if st.get(t["id"], {}).get("available", True)]


def due_remakes(tpls: list[dict[str, Any]], cfg: dict | None = None, today: Any = None) -> list[dict[str, Any]]:
    """Own templates among these whose remake is due: [{"id", "name", "text"}]."""
    try:
        st = states([t for t in tpls if t.get("own")], cfg, today)
    except Exception:  # noqa: BLE001
        return []
    return [{"id": t["id"], "name": t.get("name") or t["id"], "text": st[t["id"]]["remake"]["text"]}
            for t in tpls if t.get("own") and st.get(t["id"], {}).get("remake", {}).get("due")]


def remake_text(due: list[dict[str, Any]]) -> str:
    """The lines the weekly plan and waves add under their templates when a remake is due."""
    if not due:
        return ""
    rows = "\n".join(f"- `{d['id']}` **{d['name']}**: {d['text']}" for d in due)
    return ("\n\nDue for a remake: these templates are our own reels that broke out. A creator's first remake of a "
            "winner, months later, beats his usual far more often than a new idea does. Put at least one idea on each "
            "of them: the same skeleton told in a new world, with new people, a new place and new lines (never a "
            "retelling of our own reel).\n" + rows)


# ------------------------------------------------------------------------------------------------ an idea's pull


def pull_report(cid: str, cfg: dict | None = None, today: Any = None) -> dict[str, Any]:
    """The pull each posted story was given (its chosen take's, else its weekly idea's or wave angle's) against how it
    did: per level (everyone / most / niche) the takes, their mean and median x usual. Only posts at least
    `pull_grade_days` old with enough viewers count; the others are listed as waiting."""
    from reelgen.scoreboard import store
    rows = _post_rows(cid)
    sc = channel_scores(cid, cfg, rows)["posts"]
    wait = int(num(cfg, "pull_grade_days"))
    graded: list[dict[str, Any]] = []
    waiting = 0
    seen: set[str] = set()
    for r in sorted(rows, key=lambda r: r.get("posted_at") or ""):
        sid = (r.get("story") or {}).get("id")
        st = store.story(sid) if sid and sid not in seen else None
        pull = (st or {}).get("pull")
        if not isinstance(pull, dict) or pull.get("level") not in PULLS:
            continue
        seen.add(sid)
        went_up = day(r.get("posted_at"))
        x = sc[r["id"]]["x"]
        if x is None or not went_up or (_today(today) - went_up).days < wait:
            waiting += 1
            continue
        graded.append({"story": sid, "title": st["title"], "post": r["id"], "level": pull["level"],
                       "why": pull.get("why") or "", "x": x, "state": sc[r["id"]]["state"]})
    levels = []
    for lv in PULLS:
        xs = [g["x"] for g in graded if g["level"] == lv]
        levels.append({"level": lv, "takes": len(xs), "mean_x": round(statistics.mean(xs), 2) if xs else None,
                       "median_x": round(statistics.median(xs), 2) if xs else None})
    return {"levels": levels, "graded": graded, "waiting": waiting, "after_days": wait}


# ------------------------------------------------------------------------------------------ own winners to templates


def post_link(post: dict[str, Any]) -> str | None:
    """The public link a post's reel can be read back from: YouTube first (no login needed), else Instagram."""
    yid = (post.get("youtube") or {}).get("id") or post.get("youtube_id")
    if yid:
        return f"https://www.youtube.com/shorts/{yid}"
    return (post.get("instagram") or {}).get("url") or None


def own_template_for(cid: str, pid: str) -> str | None:
    """The own template already read from this post, if any."""
    from reelgen import templates
    for t in templates.list_templates():
        src = t.get("from_post") or {}
        if t.get("own") and src.get("channel") == cid and src.get("post") == pid:
            return t["id"]
    return None


def make_template(cid: str, pid: str, cfg: dict, step=print) -> dict[str, Any]:
    """Read one of our posts into an own template (the analysts and the pool run inside `templates.add`)."""
    from reelgen import templates
    from reelgen.scoreboard import store
    rows = _post_rows(cid)
    row = next((r for r in rows if r["id"] == pid), None)
    if row is None:
        raise KeyError(pid)
    link = post_link(store.get_post(cid, pid))
    if not link:
        raise ValueError("This post has no Instagram or YouTube link to read the reel from")
    sc = score(row, rows, cfg)
    st = store.story((row.get("story") or {}).get("id")) or {}
    own = {"channel": cid, "post": pid, "story": st.get("id"), "story_template": st.get("template"),
           "posted_at": (row.get("posted_at") or "")[:10] or None, "per_1k": sc["per_1k"], "usual": sc["usual"],
           "x": sc["x"], "state": sc["state"], "read_at": datetime.now().isoformat(timespec="seconds")}
    step(f"Reading our own reel ({sc['x'] or '?'}x usual) into a template")
    return templates.add(link, [cid], cfg, step=step, own=own)
