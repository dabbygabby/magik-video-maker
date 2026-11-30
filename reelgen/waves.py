"""Waves: one topic breaking out on short video right now, with a few proof reels, becomes several stand-alone story
angles for a channel (step 1; the angles become stories later).

A wave lives in `library/waves/<id>.json`: the channel, the topic, the proof reels (links read into views, sends and a
timed transcript; the audio is never kept) and the angles Claude plans. Angle 1 retells the biggest proof reel in the
channel's own world; the other angles are new stories on the same topic, each on a different template.
"""
from __future__ import annotations

import fcntl
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Any, Callable

from reelgen import channels, weekly_plan
from reelgen.room import takes
from reelgen.config import ROOT, load_config
from reelgen.llm import LLM

WAVES = ROOT / "library" / "waves"
COUNT = 5
COPY_RUN = 8                    # this many words in a row, shared with a proof reel's transcript, is a copy
BRIEF_WORDS = (100, 340)
TRANSCRIPT_CHARS = 1800
YT_RE = re.compile(r"(?:shorts/|v=|youtu\.be/)([A-Za-z0-9_-]{11})")
IG_RE = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]+)")
PART_RE = re.compile(r"\bpart\s*(?:\d+|one|two|three|ek|do|teen)\b", re.IGNORECASE)
YT_BASE = ["yt-dlp", "--no-update", "--js-runtimes", "node"]
SUB_ORDER = ("hi-orig", "ur-orig", "en-orig")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _write(path: Path, data: Any) -> None:
    from reelgen.studio.stories import write_json
    write_json(path, data)


# ------------------------------------------------------------------------------------------------------ storage

def wave_id(topic: str, today: Any = None) -> str:
    """`<date>-<slug of the topic>`, with -2, -3 ... when that file exists (two waves on one topic in a day)."""
    day = today or datetime.now().date()
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:40].strip("-") or "wave"
    base, n = f"{day.isoformat()}-{slug}", 1
    wid = base
    while (WAVES / f"{wid}.json").exists():
        n += 1
        wid = f"{base}-{n}"
    return wid


def save(wave: dict[str, Any]) -> None:
    _write(WAVES / f"{wave['id']}.json", wave)


def load(wid: str) -> dict[str, Any]:
    try:
        return json.loads((WAVES / f"{wid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise KeyError(wid) from exc


def list_waves(channel: str | None = None) -> list[dict[str, Any]]:
    out = []
    for p in WAVES.glob("*.json") if WAVES.is_dir() else []:
        try:
            w = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(w, dict) and (channel is None or w.get("channel") == channel):
            out.append(w)
    return sorted(out, key=lambda w: w.get("made_at") or "", reverse=True)


_LOCAL = threading.local()


@contextmanager
def wave_lock(wid: str):
    """One writer at a time on a wave's file: the driver, the make queue and the creator's approvals all load, change
    and save it, so each does it under this lock (an flock beside the file; re-entrant within a thread)."""
    held = _LOCAL.__dict__.setdefault("held", {})
    if held.get(wid):
        held[wid] += 1
        try:
            yield
        finally:
            held[wid] -= 1
        return
    WAVES.mkdir(parents=True, exist_ok=True)
    with open(WAVES / f".{wid}.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        held[wid] = 1
        try:
            yield
        finally:
            held.pop(wid, None)
            fcntl.flock(f, fcntl.LOCK_UN)


def llm_dir(wid: str) -> Path:
    return WAVES / wid / "llm"


# ------------------------------------------------------------------------------------------------- proof reels

def yt_id(url: str) -> str | None:
    m = YT_RE.search(url or "")
    return m.group(1) if m else None


def ig_code(url: str) -> str | None:
    m = IG_RE.search(url or "")
    return m.group(1) if m else None


_GAME_ADDED = False


def _game():
    """The reel study's finder and fetch modules (that folder is not a package, so it goes on the path once)."""
    global _GAME_ADDED
    if not _GAME_ADDED:
        sys.path.insert(0, str(ROOT / "examples" / "reel-study" / "game"))
        _GAME_ADDED = True
    import fetch
    import finder
    return finder, fetch


def _json_out(run: Callable, cmd: list[str], **kw: Any) -> Any:
    r = run(cmd, capture_output=True, text=True, **kw)
    if getattr(r, "returncode", 0) != 0:
        raise RuntimeError(f"{cmd[0]} failed: {(r.stderr or '').strip()[-300:]}")
    return json.loads(r.stdout)


def _int(x: Any) -> int | None:
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _json3_lines(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for ev in data.get("events") or []:
        text = " ".join("".join(s.get("utf8") or "" for s in ev.get("segs") or []).split())
        if text:
            lines.append(f"[{(ev.get('tStartMs') or 0) / 1000:5.1f}s] {text}")
    return "\n".join(lines)


def _youtube_transcript(url: str, run: Callable) -> str:
    tmp = Path(tempfile.mkdtemp(prefix="wave-yt-"))
    try:
        run([*YT_BASE, "--skip-download", "--write-auto-subs", "--sub-langs", ",".join(SUB_ORDER),
             "--sub-format", "json3", "-o", str(tmp / "%(id)s.%(ext)s"), url], capture_output=True, text=True)
        files = sorted(tmp.glob("*.json3"))
        for lang in SUB_ORDER:
            for f in files:
                if f.name.endswith(f".{lang}.json3"):
                    return _json3_lines(f)
        return _json3_lines(files[0]) if files else ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _channel_usual(info: dict[str, Any], run: Callable) -> int | None:
    base = info.get("channel_url") or info.get("uploader_url")
    if not base:
        return None
    try:
        feed = _json_out(run, [*YT_BASE, "-J", "--flat-playlist", "-I", "1:30", f"{base}/shorts"])
    except (RuntimeError, ValueError):
        return None
    views = [v for e in feed.get("entries") or [] if (v := _int((e or {}).get("view_count")))]
    return int(statistics.median(views)) if views else None


def proof_from_youtube(url: str, run: Callable = subprocess.run) -> dict[str, Any]:
    info = _json_out(run, [*YT_BASE, "--skip-download", "-J", url])
    usual = _channel_usual(info, run)
    views = _int(info.get("view_count"))
    return {"platform": "youtube", "url": url, "title": info.get("title") or "",
            "creator": info.get("uploader_id") or info.get("channel") or "", "views": views,
            "likes": _int(info.get("like_count")), "comments": _int(info.get("comment_count")), "shares": None,
            "duration": info.get("duration"), "usual": usual,
            "x_usual": round(views / usual, 1) if views and usual else None,
            "transcript": _youtube_transcript(url, run)}


def _research_cookies() -> str:
    """Instagram is only ever read through the Edge profile named "Research", never a channel's own login."""
    finder, _ = _game()
    prof = finder.research_profile()
    if not prof.get("ready"):
        raise RuntimeError(prof.get("why") or "no Research browser profile")
    return "edge:" + prof["folder"]


def _spoken_lines(raw: dict[str, Any]) -> str:
    words = [w for w in raw.get("words") or [] if w.get("type") in ("word", "audio_event")]
    lines, cur, start = [], [], 0.0
    for w in words:
        if not cur:
            start = float(w.get("start") or 0)
        cur.append(str(w.get("text") or ""))
        if len(cur) >= 14 or cur[-1].rstrip().endswith((".", "?", "!", "।")):
            lines.append(f"[{start:5.1f}s] {' '.join(cur)}")
            cur = []
    if cur:
        lines.append(f"[{start:5.1f}s] {' '.join(cur)}")
    return "\n".join(lines)


def proof_from_instagram(url: str, run: Callable = subprocess.run, transcribe: Callable | None = None) -> dict[str, Any]:
    from reelgen import templates
    cookies = _research_cookies()
    _, fetch = _game()
    tmp = Path(tempfile.mkdtemp(prefix="wave-ig-"))
    try:
        info = _json_out(run, ["yt-dlp", "--no-update", "--cookies-from-browser", cookies, "-f", "ba/b",
                               "-o", str(tmp / "a.%(ext)s"), "--write-pages", "--no-simulate", "-J", url], cwd=str(tmp))
        counts = fetch.counts_from_pages(tmp)
        media = sorted(p for p in tmp.glob("a.*") if p.suffix not in (".dump", ".json"))
        text = ""
        if media:
            raw = (transcribe or templates.transcribe)(media[0], tmp / "words.json")
            text = _spoken_lines(raw)
        caption = (info.get("description") or info.get("title") or "").strip()
        return {"platform": "instagram", "url": url, "title": (caption.splitlines() or [""])[0][:120],
                "creator": info.get("uploader") or info.get("channel") or info.get("uploader_id") or "",
                "views": _int(info.get("view_count")) or counts.get("play_count") or counts.get("ig_play_count"),
                "likes": _int(info.get("like_count")) or counts.get("like_count"),
                "comments": _int(info.get("comment_count")) or counts.get("comment_count"),
                "shares": counts.get("reshare_count"), "duration": info.get("duration"), "usual": None,
                "x_usual": None, "transcript": text}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)       # the audio is never kept


def gather_proofs(urls: list[str], log: Callable = print, run: Callable = subprocess.run,
                  transcribe: Callable | None = None) -> list[dict[str, Any]]:
    out = []
    for u in urls:
        try:
            if yt_id(u):
                log(f"reading {u} (YouTube)")
                out.append(proof_from_youtube(u, run=run))
            elif ig_code(u):
                log(f"reading {u} (Instagram)")
                out.append(proof_from_instagram(u, run=run, transcribe=transcribe))
            else:
                log(f"not a YouTube Short or Instagram reel link, skipped: {u}")
        except Exception as exc:  # noqa: BLE001 - one bad link must not lose the others
            log(f"proof failed: {u}: {exc}")
    if not out:
        raise ValueError("no proof reel could be read")
    return out


# ----------------------------------------------------------------------------------------------------- angles

def _rank(p: dict[str, Any]) -> tuple[float, int]:
    return (p.get("x_usual") or 0, p.get("views") or 0)


def biggest(proofs: list[dict[str, Any]]) -> dict[str, Any]:
    return max(proofs, key=_rank)


def _template_id(url: str) -> str | None:
    """The id `templates.add` gives a reel: yt-<id> or ig-<code>."""
    if yt_id(url):
        return f"yt-{yt_id(url)}"
    if ig_code(url):
        return f"ig-{ig_code(url)}"
    return None


def learn_from_proofs(wave: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None] = print) -> list[dict[str, Any]]:
    """Read the proofs worth copying into templates (the four analysts run inside `templates.add`) and pool their
    lessons: those at least `wave_template_min_x` times their channel's usual views, biggest first, at most
    `wave_templates`; when none qualifies, the biggest proof. Saved on the wave as `templates`."""
    if not cfg.get("analysts_on", True) or not wave.get("proofs"):
        return []
    from reelgen import analysts, templates
    proofs = wave["proofs"]
    bar, most = float(cfg.get("wave_template_min_x", 3)), int(cfg.get("wave_templates", 2))
    picked = sorted((p for p in proofs if (p.get("x_usual") or 0) >= bar),
                    key=lambda p: (p.get("x_usual") or 0, p.get("views") or 0), reverse=True)[:most]
    picked = picked or [biggest(proofs)]
    out = []
    for p in picked:
        tid = _template_id(p.get("url") or "")
        row = {"id": tid, "url": p.get("url"), "x_usual": p.get("x_usual"), "views": p.get("views"),
               "status": "failed", "error": None}
        try:
            if tid and analysts.load(tid):
                row["status"] = "existed"
            else:
                step(f"Learning from {p.get('title') or p.get('url')}")
                t = templates.add(p["url"], [wave["channel"]], cfg, step)
                row.update(id=t.get("id") or tid, status="added")
        except Exception as exc:  # noqa: BLE001 - one reel failing doesn't stop the others
            row["error"] = " ".join(str(exc).split())[:300] or type(exc).__name__
        out.append(row)
    wave["templates"] = out
    save(wave)
    return out


def _proofs_text(proofs: list[dict[str, Any]]) -> str:
    out = []
    for p in sorted(proofs, key=_rank, reverse=True):
        bits = [f"{p.get('views') or '?'} views"]
        if p.get("x_usual"):
            bits.append(f"{p['x_usual']}x its channel's usual")
        if p.get("shares"):
            bits.append(f"{p['shares']} sends")
        if p.get("duration"):
            bits.append(f"{round(float(p['duration']))} s")
        if p.get("creator"):
            bits.append(f"@{p['creator']}")
        text = (p.get("transcript") or "")[:TRANSCRIPT_CHARS].replace("\n", "\n    ")
        out.append(f"- [{p['platform']}] {p.get('title', '')} ({p['url']})\n  " + ", ".join(bits)
                   + f"\n  Transcript:\n    {text}")
    return "\n".join(out)


def _templates_text(tpls: list[dict[str, Any]]) -> str:
    rows = []
    for t in tpls:
        st = t.get("stats") or {}
        why = (t.get("why_it_works") or [""])[0]
        rows.append(f"- `{t['id']}` **{t.get('name', '')}** (@{t.get('account', '')}, {st.get('likes') or '?'} likes, "
                    f"{st.get('comments') or '?'} comments, {round(float(t.get('duration_s') or 0))} s, told by "
                    f"{t.get('told_by', '')}). Hook ({(t.get('hook') or {}).get('type', '')}): "
                    f"{(t.get('hook') or {}).get('shape', '')} Premise: {t.get('premise', '')} Ending "
                    f"({(t.get('ending') or {}).get('type', '')}): {(t.get('ending') or {}).get('shape', '')} Ask: "
                    f"{(t.get('ask') or {}).get('kind', '')}. Why it works: {why}" + _analysts_line(t["id"]))
    return "\n".join(rows)


def _analysts_line(tid: str) -> str:
    try:
        from reelgen import analysts
        a = analysts.load(tid)
    except Exception:  # noqa: BLE001
        return ""
    if not a:
        return ""

    def keep(kind: str) -> str:
        return "; ".join(str(x) for x in (a.get(kind, {}).get("must_keep") or [])[:2])

    hook = (a.get("hook") or {}).get("details") or {}
    mech = hook.get("mechanism") if isinstance(hook, dict) else ""
    return f" Analysts: hook - {mech or ''}; must keep - {keep('hook')}; {keep('script')}"


def _made_list(cid: str) -> list[str]:
    titles = [str(m.get("title") or "") for m in weekly_plan.made_before()]
    titles += [str(s.get("title") or "") for s in weekly_plan._channel_stories(cid)]
    seen, out = set(), []
    for t in titles:
        if t.strip() and t.strip().lower() not in seen:
            seen.add(t.strip().lower())
            out.append(t.strip())
    return out[:80]


def _made_text(titles: list[str]) -> str:
    return "\n".join(f"- {t}" for t in titles) or "(none)"


def schema(count: int = COUNT) -> dict[str, Any]:
    s = {"type": "string"}
    props = {"n": {"type": "integer"}, "kind": {"type": "string", "enum": ["retell", "new"]}, "retell_of": s,
             "title": s, "premise": s, "brief": s, "template": s,
             "opening": {"type": "string", "enum": ["dialogue", "narration"]}, "opening_line": s, "role": s, "why": s,
             "differs": s, "pull": takes.PULL}
    item = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    return {"type": "object", "properties": {"angles": {"type": "array", "items": item}},
            "required": ["angles"], "additionalProperties": False}


def _norm_words(text: str) -> list[str]:
    return "".join(c if c.isalnum() else " " for c in (text or "").lower()).split()


def copied_run(text: str, sources: list[str], n: int = COPY_RUN) -> str | None:
    """The first run of `n` words of `text` that also stands, word for word, in any source (punctuation and case
    ignored), else None."""
    grams = set()
    for s in sources:
        w = _norm_words(s)
        grams.update(tuple(w[i:i + n]) for i in range(len(w) - n + 1))
    words = _norm_words(text)
    for i in range(len(words) - n + 1):
        if tuple(words[i:i + n]) in grams:
            return " ".join(words[i:i + n])
    return None


def _same_reel(a: str, b: str) -> bool:
    return bool(a) and bool(b) and (a.strip() == b.strip() or (yt_id(a) and yt_id(a) == yt_id(b))
                                    or (ig_code(a) and ig_code(a) == ig_code(b)))


def validate_angles(data: dict[str, Any], template_ids: list[str], proofs: list[dict[str, Any]],
                    made_titles: list[str], count: int = COUNT, top_template: str | None = None,
                    remake_ids: list[str] | None = None) -> None:
    """Every problem at once (so one retry can fix them all), as a ValueError. `remake_ids`: our own winners whose
    remake is due (reelgen/loop.py): one of the new angles is written on each."""
    angles = (data or {}).get("angles") or []
    errs: list[str] = []
    if len(angles) != count:
        errs.append(f"give exactly {count} angles, not {len(angles)}")
    if sorted(a.get("n") for a in angles) != list(range(1, count + 1)):
        errs.append(f"`n` must be exactly 1..{count}, each once")
    top = biggest(proofs)["url"] if proofs else ""
    for a in angles:
        n = a.get("n")
        if n == 1:
            if a.get("kind") != "retell":
                errs.append("angle 1 must be a retell of the biggest proof reel")
            elif not _same_reel(str(a.get("retell_of") or ""), top):
                errs.append(f"angle 1 `retell_of` must be the biggest proof reel's link ({top})")
            if top_template and a.get("template") != top_template:
                errs.append(f"angle 1 retells the biggest proof reel, which was read into the template "
                            f"\"{top_template}\": its `template` must be \"{top_template}\"")
        elif a.get("kind") != "new" or str(a.get("retell_of") or "").strip():
            errs.append(f"angle {n} must be kind \"new\" with an empty `retell_of`")
    used = [a.get("template") for a in angles]
    for a in angles:
        if a.get("template") not in template_ids:
            errs.append(f"angle {a.get('n')} uses unknown template \"{a.get('template')}\"")
    if template_ids:
        if len(template_ids) >= count:
            if len(set(used)) != len(used):
                errs.append("every angle needs a different template")
        else:
            cap = ceil(count / len(template_ids))
            for t in sorted(set(used)):
                if used.count(t) > cap:
                    errs.append(f"template {t} is used {used.count(t)} times; at most {cap}")
    for a in angles:
        errs += [f"angle {a.get('n')}: {e}" for e in takes.pull_problems(a.get("pull"))]
    for t in remake_ids or []:
        if t in template_ids and t not in used:
            errs.append(f"template {t} is our own winner due for a remake: write one of the new angles on it")
    if count >= 4:
        for kind in ("dialogue", "narration"):
            if sum(a.get("opening") == kind for a in angles) < 2:
                errs.append(f"at least 2 angles must open with {kind}")
    if not any(str(a.get("role") or "").strip() for a in angles):
        errs.append("at least one angle needs a `role` (who the viewer could be)")
    sources = [p.get("transcript") or "" for p in proofs]
    seen = set(t.lower().strip() for t in made_titles)
    titles: set[str] = set()
    for a in angles:
        n = a.get("n")
        words = len(str(a.get("brief") or "").split())
        if not BRIEF_WORDS[0] <= words <= BRIEF_WORDS[1]:
            errs.append(f"angle {n} brief is {words} words; write {BRIEF_WORDS[0]} to {BRIEF_WORDS[1]}")
        for k in ("premise", "opening_line"):
            if not str(a.get(k) or "").strip():
                errs.append(f"angle {n} needs a `{k}`")
        for k in ("title", "premise", "brief", "opening_line"):
            if PART_RE.search(str(a.get(k) or "")):
                errs.append(f"angle {n} plans a part: one complete story in one reel (no \"Part N\" in `{k}`)")
        for k in ("brief", "opening_line"):
            run_ = copied_run(str(a.get(k) or ""), sources)
            if run_:
                errs.append(f"angle {n} copies \"{run_}\" from a proof reel; use your own words")
                break
        t = str(a.get("title") or "").strip().lower()
        if t in titles:
            errs.append(f"angle {n} repeats another angle's title")
        titles.add(t)
        if t in seen:
            errs.append(f"angle {n} title \"{a.get('title')}\" was already made")
    if errs:
        raise ValueError("\n".join(errs))


def _learnings_text(ch: dict[str, Any], cfg: dict[str, Any]) -> str:
    if not cfg.get("analysts_on", True):
        return ""
    try:
        from reelgen import learnings
        body = learnings.for_writer(ch["genre"], ch.get("id"), cfg)
    except Exception:  # noqa: BLE001
        return ""
    return ("## What winning reels of this genre do (pooled, strongest first)\n\n" + body) if body else ""


def plan_angles(wave: dict[str, Any], llm: Any = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    ch = channels.get_channel(wave["channel"])
    tpls = weekly_plan.channel_templates(wave["channel"], ch["genre"])
    own = [t["id"] for t in wave.get("templates") or [] if t.get("status") in ("added", "existed") and t.get("id")]
    have = {t["id"] for t in tpls}
    from reelgen import templates as _templates
    extra = []
    for tid in own:
        if tid not in have:
            try:
                extra.append(_templates.load(tid))
            except KeyError:
                pass
    tpls = sorted(extra + tpls, key=lambda t: t["id"] not in own)
    if not tpls:
        raise ValueError(f"channel {wave['channel']} has no templates; add some with `reelgen template add`")
    ids = [t["id"] for t in tpls]
    made = _made_list(wave["channel"])
    top = biggest(wave["proofs"])
    top_tid = _template_id(top["url"]) if _template_id(top["url"]) in own else None
    retell = f'"{top["title"]}" ({top["url"]}): {top.get("views") or "?"} views'
    if top.get("x_usual"):
        retell += f", {top['x_usual']}x its channel's usual"
    from reelgen import loop
    due = loop.due_remakes(tpls, cfg)[: max(0, COUNT - 1)]          # angle 1 is the retell
    rids = [d["id"] for d in due]
    variables = {"count": str(COUNT), "channel": {k: ch.get(k) for k in ("name", "language", "genre", "topics", "audience")},
                 "topic": wave["topic"], "proofs": _proofs_text(wave["proofs"]), "retell_of": retell,
                 "templates": _templates_text(tpls) + loop.remake_text(due), "made_titles": _made_text(made),
                 "language_rules": weekly_plan._language_rules(ch["language"]),
                 "learnings": _learnings_text(ch, cfg)}
    llm = llm or LLM(cfg, llm_dir(wave["id"]))
    data = llm.ask("wave_angles", variables, schema=schema(), model=cfg["room_model_write"], effort="high",
                   max_tokens=16000, web=True, retries=2,
                   validate=lambda d: validate_angles(d, ids, wave["proofs"], made, top_template=top_tid,
                                                      remake_ids=rids))
    wave["angles"] = [{**a, "status": "planned", "story_id": None, "remake": a.get("template") in rids}
                      for a in sorted(data["angles"], key=lambda a: a["n"])]
    wave.update(status="angles", model=cfg["room_model_write"], angles_at=_now())
    save(wave)
    return wave


def new_wave(channel: str, topic: str, urls: list[str], log: Callable = print, run: Callable = subprocess.run,
             transcribe: Callable | None = None) -> dict[str, Any]:
    channels.get_channel(channel)        # KeyError for an unknown channel
    if not (topic or "").strip():
        raise ValueError("a wave needs a topic")
    proofs = gather_proofs(urls, log=log, run=run, transcribe=transcribe)
    wave = {"id": wave_id(topic), "channel": channel, "topic": topic.strip(), "made_at": _now(), "proofs": proofs,
            "angles": [], "status": "proofs"}
    save(wave)
    return wave


# ----------------------------------------------------------------------------------------------- step 2: the stories

POLL = 5                        # seconds between looks at the stories
RETRIES = 1                     # a failed step is run once more, then the angle is given up
DRIVE_LIMIT = 120 * 60          # seconds; after this the driver stops and marks what is left failed
_sleep = time.sleep


def brief_for(angle: dict[str, Any], wave: dict[str, Any]) -> str:
    return (angle["brief"] + "\n\n"
            + f"One of {len(wave['angles'])} stand-alone reels riding a wave: {wave['topic']}.")


def start(wid: str, cfg: dict[str, Any] | None = None) -> Any:
    """Create the studio story of every angle that has none (the way an approved weekly idea becomes one) and start
    the task that drives them to finished scripts. Returns that task."""
    from reelgen.studio import stories, tasks
    from reelgen.studio.schemas import BriefSource, CreateStoryRequest
    wave = load(wid)
    if not wave.get("angles"):
        raise ValueError("this wave has no angles yet; run `reelgen wave angles` first")
    ch = channels.get_channel(wave["channel"])
    d = ch.get("defaults") or {}
    if not d.get("look"):
        raise ValueError(f"Channel {ch['name']} has no look; set one on the channel before starting a wave")
    for a in wave["angles"]:
        if a.get("story_id"):
            continue
        story = stories.create_story(CreateStoryRequest(
            title=a["title"], look=d["look"], parts=1, language=ch["language"], length_s=d.get("length_s"),
            format="story", production=d.get("production") or "animation", telling=a["premise"][:4000],
            writer="room", channel=wave["channel"], mechanic="none", from_templates=True, template=a["template"],
            cast_from=wave.get("cast_from"),        # a ready world (its cast and places drawn), when the wave has one
            source=BriefSource(kind="brief", brief=brief_for(a, wave))))
        info = {"id": wid, "n": a["n"], "opening": a["opening"], "opening_line": a["opening_line"],
                "role": a.get("role") or ""}

        def mark(raw: dict[str, Any], info: dict[str, Any] = info, pull: Any = a.get("pull"),
                 remake: bool = bool(a.get("remake"))) -> None:
            raw["wave"] = info
            if isinstance(pull, dict):
                raw["idea_pull"] = pull          # graded against the post when no take's pull replaces it (loop.py)
            if remake:
                raw["remake"] = True
        stories.update_raw(story.id, mark)
        a.update(story_id=story.id, status="created", times={"created": _now()})
        save(wave)                                   # a crash now never loses a created story
    task = tasks.create("wave_drive", f"Wave \u00b7 {wave['topic']}", {"wave": wid})
    wave.update(status="writing", drive_task=task.id, started_at=_now())
    save(wave)
    return task


def _choose_recommended(sid: str) -> None:
    from reelgen.room import common
    from reelgen.studio import story_room
    from reelgen.studio.schemas import TakeChoice
    data = common.read(sid, "takes.json") or {}
    story_room.choose_take(sid, TakeChoice(chosen=int(data.get("recommended") or 0)))


def _default_api() -> Any:
    from types import SimpleNamespace
    from reelgen.studio import make_run, stories
    return SimpleNamespace(load_raw=stories.load_raw, run_step=stories.run_step, approve_step=stories.approve_step,
                           choose_recommended=_choose_recommended, start_cast_early=make_run.start_cast_early)


def _fail_or_retry(angle: dict[str, Any], api: Any, sid: str, step: str, error: str | None) -> None:
    tries = angle.setdefault("retries", {})
    if tries.get(step, 0) < RETRIES:
        tries[step] = tries.get(step, 0) + 1
        api.run_step(sid, step)
    else:
        angle.update(status="failed", error=error or f"the {step} step failed")


def _stamp(angle: dict[str, Any], key: str) -> None:
    angle.setdefault("times", {})[key] = _now()


def advance(angle: dict[str, Any], cfg: dict[str, Any], api: Any = None) -> None:
    """One move for one story, read from its step statuses: Story (takes, the recommended one is taken), Bible (drawn
    early in the background), Script. At most one action a call; a refused start (the story is busy) is tried again
    on the next call."""
    if angle.get("status") in ("script_ready", "failed", *DECIDED):
        return
    api = api or _default_api()
    sid = angle["story_id"]
    steps = api.load_raw(sid)["steps"]

    def st(name: str) -> str:
        return (steps.get(name) or {}).get("status", "not_started")

    def err(name: str) -> str | None:
        return (steps.get(name) or {}).get("error")

    try:
        if st("outline") != "approved":
            s = st("outline")
            if s in ("not_started", "stale"):
                api.run_step(sid, "outline")
                angle["status"] = "story"
            elif s == "failed":
                _fail_or_retry(angle, api, sid, "outline", err("outline"))
            elif s == "review":
                api.choose_recommended(sid)
                api.approve_step(sid, "outline")
                api.run_step(sid, "bible")
                angle["status"] = "bible"
                _stamp(angle, "story_done")
        elif st("bible") != "approved":
            s = st("bible")
            if s in ("not_started", "stale"):
                api.run_step(sid, "bible")
            elif s == "failed":
                _fail_or_retry(angle, api, sid, "bible", err("bible"))
            elif s == "review":
                api.approve_step(sid, "bible")
                api.start_cast_early(sid, cfg)
                api.run_step(sid, "script")
                angle["status"] = "script"
                _stamp(angle, "bible_done")
        else:
            s = st("script")
            if s in ("not_started", "stale"):
                api.run_step(sid, "script")
            elif s == "failed":
                _fail_or_retry(angle, api, sid, "script", err("script"))
            elif s in ("review", "approved"):
                angle["status"] = "script_ready"
                _stamp(angle, "script_done")
    except Exception as exc:  # noqa: BLE001 - e.g. the story is busy; try again next round
        angle["last_error"] = f"{type(exc).__name__}: {exc}"


DECIDED = ("approved", "rejected", "making", "made", "make_failed")   # past the script: the driver leaves them be


def _counts(wave: dict[str, Any]) -> tuple[int, int, bool]:
    ready = sum(a.get("status") in ("script_ready", *DECIDED) for a in wave["angles"])
    failed = sum(a.get("status") == "failed" for a in wave["angles"])
    return ready, failed, ready + failed == len(wave["angles"])


def run_drive(task_raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """The worker action: look at every story every POLL seconds and move it on, until each has a script to approve
    (or is given up on), or DRIVE_LIMIT passes."""
    wid = task_raw["params"]["wave"]
    began = time.monotonic()
    while True:
        with wave_lock(wid):
            wave = load(wid)
            for a in wave["angles"]:
                if a.get("story_id"):
                    advance(a, cfg)
            ready, failed, done = _counts(wave)
            timed_out = not done and time.monotonic() - began > DRIVE_LIMIT
            if timed_out:
                for a in wave["angles"]:
                    if a.get("status") not in ("script_ready", "failed", *DECIDED):
                        a.update(status="failed", error="took too long")
                ready, failed, done = _counts(wave)
            if done:
                wave.update(status="scripts_ready", finished_at=_now())
            save(wave)
        step(f"{ready} of {len(wave['angles'])} scripts ready" + (f", {failed} failed" if failed else ""))
        if done:
            return {"wave": wid, "ready": ready, "failed": failed}
        _sleep(POLL)


def status_rows(wave: dict[str, Any]) -> list[dict[str, Any]]:
    from reelgen.studio import stories
    rows = []
    for a in wave.get("angles") or []:
        current = None
        if a.get("story_id"):
            try:
                steps = stories.load_raw(a["story_id"])["steps"]
                for name in stories.order(stories.load_raw(a["story_id"])):
                    s = steps[name]["status"]
                    if s not in ("approved", "skipped"):
                        current = (name, s)
                        break
            except KeyError:
                pass
        rows.append({"n": a["n"], "title": a["title"], "story_id": a.get("story_id"), "status": a.get("status"),
                     "current": current, "times": a.get("times") or {}})
    return rows


# ---------------------------------------------------------------------------------------- studio: the Waves page

def create_stub(channel: str, topic: str, urls: list[str]) -> dict[str, Any]:
    """The wave as the page first sees it: saved at once, with the proof reels still to be read."""
    channels.get_channel(channel)                    # KeyError for an unknown channel
    topic = (topic or "").strip()
    if not 3 <= len(topic) <= 200:
        raise ValueError("the topic must be 3 to 200 characters")
    urls = [str(u).strip() for u in urls or []]
    if not 1 <= len(urls) <= 10:
        raise ValueError("give 1 to 10 proof reel links")
    for u in urls:
        if not (yt_id(u) or ig_code(u)):
            raise ValueError(f"not a YouTube Short or Instagram reel link: {u}")
    wave = {"id": wave_id(topic), "channel": channel, "topic": topic, "made_at": _now(), "proof_urls": urls,
            "proofs": [], "angles": [], "status": "reading", "error": None}
    save(wave)
    return wave


def run_new(task_raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """The worker action for "wave_new": read the proof reels, plan the angles, start the stories."""
    wid = task_raw["params"]["wave"]
    wave = load(wid)
    try:
        step("Reading the proof reels")
        wave["proofs"] = gather_proofs(wave["proof_urls"], log=step)
        wave["status"] = "planning"
        save(wave)
        step("Learning from the proof reels")
        learn_from_proofs(wave, cfg, step)
        step("Planning the angles")
        plan_angles(wave, cfg=cfg)
        step("Starting the stories")
        start(wid, cfg)
    except Exception as exc:  # noqa: BLE001 - recorded on the wave, then the task records it too
        wave = load(wid)
        msg = " ".join(str(exc).split())[:300] or type(exc).__name__
        wave.update(status="failed", error=msg)
        save(wave)
        raise
    return {"wave": wid}


def _template_name(tid: str) -> str:
    try:
        from reelgen import templates
        return str(templates.load(tid).get("name") or "")
    except Exception:  # noqa: BLE001 - a missing template is just a blank name
        return ""


def _current_step(sid: str) -> dict[str, str] | None:
    from reelgen.studio import stories
    try:
        raw = stories.load_raw(sid)
        for name in stories.order(raw):
            s = raw["steps"][name]
            if s.get("status") in ("approved", "skipped") or "Not used" in str(s.get("note") or ""):
                continue
            return {"name": stories.STEP_LABELS.get(name, name), "status": s.get("status") or "not_started"}
    except Exception:  # noqa: BLE001
        pass
    return None


def _script_of(sid: str) -> dict[str, Any] | None:
    from reelgen.studio import stories
    try:
        data = json.loads((stories.story_dir(sid) / "script.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return None
    parts = data.get("parts") if isinstance(data, dict) else None
    part = parts[0] if isinstance(parts, list) and parts else data
    if not isinstance(part, dict):
        return None
    lines: list[dict[str, str]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("hinglish"), str):
                lines.append({"speaker": node.get("speaker") or "", "beat": node.get("beat") or "",
                              "text": node["hinglish"]})
            for k in ("scenes", "lines"):
                walk(node.get(k))
        elif isinstance(node, list):
            for x in node:
                walk(x)
    walk(part.get("scenes") if "scenes" in part else part.get("lines"))
    return {"seconds": part.get("seconds"), "caption": part.get("caption") or "", "lines": lines}


MAKE_LIMIT = 45 * 60            # seconds one video may take before the queue gives it up
MAKE_EMPTY = {"status": "waiting", "task": None, "node": None, "seconds": None, "error": None, "video": None}


def make_info(angle: dict[str, Any]) -> dict[str, Any] | None:
    m = angle.get("make")
    if not isinstance(m, dict):
        return None
    return {k: m.get(k) for k in MAKE_EMPTY}


def _task_running(task_id: str | None) -> bool:
    from reelgen.studio import tasks
    if not task_id:
        return False
    try:
        return tasks.get(task_id).status in ("queued", "running")
    except (KeyError, ValueError):
        return False


def queue_make(wid: str) -> Any:
    """Start the wave's queue task unless it is already queued or running. Returns the new task or None."""
    from reelgen.studio import tasks
    with wave_lock(wid):
        wave = load(wid)
        if _task_running(wave.get("make_task")):
            return None
        task = tasks.create("wave_make", f"Making \u00b7 {wave['topic']}", {"wave": wid})
        wave["make_task"] = task.id
        save(wave)
        return task


def _other_make_running() -> bool:
    from reelgen.studio import tasks
    return any(t.action == "story_make" and t.status in ("queued", "running") for t in tasks.list_tasks(limit=200))


def _running_node(rec: dict[str, Any]) -> str | None:
    nodes = rec.get("nodes") or {}
    for name, n in (nodes.items() if isinstance(nodes, dict) else enumerate(nodes)):
        if isinstance(n, dict) and n.get("status") == "running":
            return n.get("label") or n.get("name") or (name if isinstance(name, str) else None)
    return None


def _video_for(sid: str) -> str | None:
    from reelgen.studio import stories
    if (stories.WORK / f"{sid}-p1" / f"{sid}-p1.mp4").is_file():
        return f"/files/work/{sid}-p1/{sid}-p1.mp4"
    return None


def _make_failed(angle: dict[str, Any], error: str) -> None:
    angle["make"].update(status="failed", error=error)
    angle["status"] = "make_failed"
    angle.setdefault("times", {})["make_failed_at"] = _now()


def _queue_readback(angle: dict[str, Any]) -> None:
    """Once per made angle, ask the analysts to read our video back (never fails the make)."""
    if angle.get("readback_task"):
        return
    try:
        from reelgen.studio import tasks
        cfg = load_config()
        if not (cfg.get("readback_after_make", True) and cfg.get("analysts_on", True)):
            return
        angle["readback_task"] = tasks.create("story_readback", f"Read back · {angle.get('title') or angle['story_id']}",
                                              {"story": angle["story_id"]}).id
    except Exception:  # noqa: BLE001
        pass


def _check_making(angle: dict[str, Any], step: Callable[[str], None]) -> None:
    """Look at the run of the angle that is being made now and record how it stands."""
    from reelgen.studio import make_run, stories
    m, sid = angle["make"], angle["story_id"]
    rec = make_run.read_run(sid) or {}
    ours = bool(rec) and rec.get("task_id") in (None, m.get("task"))
    status = rec.get("status") if ours else None
    if status == "done":
        m.update(status="done", seconds=rec.get("seconds"), node=None, video=_video_for(sid))
        angle["status"] = "made"
        angle.setdefault("times", {})["made_at"] = _now()
        _queue_readback(angle)
    elif status == "failed":
        bad = next((n for n in (rec.get("nodes") or {}).values()
                    if isinstance(n, dict) and n.get("status") == "failed" and n.get("error")), None)
        _make_failed(angle, str(rec.get("error") or (bad or {}).get("error") or "The video could not be made"))
    elif ours and (status in ("running", "queued") or stories.run_active(sid)):
        node = _running_node(rec)
        m["node"] = node
        step(f"Making {angle.get('title') or sid}: {node or 'starting'}")
    elif not ours and not _task_running(m.get("task")) and m.get("task"):
        _make_failed(angle, "The make stopped before it recorded a result")
    else:
        step(f"Making {angle.get('title') or sid}: starting")
    if angle["status"] == "making":
        began = angle.get("times", {}).get("make_started_at")
        try:
            late = began and (datetime.now() - datetime.fromisoformat(began)).total_seconds() > MAKE_LIMIT
        except ValueError:
            late = False
        if late:
            _make_failed(angle, "took too long")


def run_make(task_raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """The worker action: make the wave's approved scripts into videos strictly one after another. Each round reads
    and saves the wave under its lock; every wait happens outside it."""
    from reelgen.studio import make_run
    wid = task_raw["params"]["wave"]
    while True:
        with wave_lock(wid):
            wave = load(wid)
            angles = wave.get("angles") or []
            making = next((a for a in angles if a.get("status") == "making"), None)
            if making is not None:
                _check_making(making, step)
                save(wave)
                wait = making.get("status") == "making"
                angle = None
            else:
                waiting = sorted((a for a in angles if a.get("status") == "approved"
                                  and (a.get("make") or {}).get("status") == "waiting"), key=lambda a: a.get("n") or 0)
                if not waiting:
                    return {"wave": wid, "made": sum(a.get("status") == "made" for a in angles),
                            "failed": sum(a.get("status") == "make_failed" for a in angles)}
                angle, wait = waiting[0], False
        if making is not None:
            if wait:
                _sleep(POLL)
            continue
        while _other_make_running():
            step("Waiting for another video to finish")
            _sleep(POLL)
        try:
            task = make_run.start(angle["story_id"])
        except Exception as exc:  # noqa: BLE001 - e.g. the story is busy; the next round tries again
            with wave_lock(wid):
                wave = load(wid)
                a = next(x for x in wave["angles"] if x.get("n") == angle.get("n"))
                a["make"]["error"] = str(exc)
                save(wave)
            step(f"Waiting to start {angle.get('title') or angle['story_id']}")
            _sleep(POLL)
            continue
        with wave_lock(wid):
            wave = load(wid)
            a = next(x for x in wave["angles"] if x.get("n") == angle.get("n"))
            a["make"].update(status="running", task=task.id, error=None)
            a["status"] = "making"
            a.setdefault("times", {})["make_started_at"] = _now()
            save(wave)
        step(f"Making {angle.get('title') or angle['story_id']}")


def summary(wave: dict[str, Any]) -> dict[str, Any]:
    angles = wave.get("angles") or []
    n = lambda s: sum(a.get("status") == s for a in angles)  # noqa: E731
    return {"id": wave.get("id"), "channel": wave.get("channel"), "topic": wave.get("topic"),
            "status": wave.get("status"), "error": wave.get("error"), "made_at": wave.get("made_at"),
            "started_at": wave.get("started_at"), "finished_at": wave.get("finished_at"),
            "counts": {"angles": len(angles), "ready": n("script_ready"), "approved": n("approved"),
                       "rejected": n("rejected"), "failed": n("failed"),
                       "making": n("making"), "made": n("made")}}


def _json_of(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _scores_of(sid: str | None) -> dict[str, Any] | None:
    """The analysts' scores for the best round of the story's writing, and the picture score."""
    if not sid:
        return None
    from reelgen.job import WORK
    room = _json_of(WORK / sid / "room" / "room.json")
    rounds = room.get("rounds") or []
    best = room.get("best", 0)
    got = (rounds[best] if isinstance(best, int) and 0 <= best < len(rounds) else {}).get("analysts") or {}
    pic = ((_json_of(WORK / sid / "script.json").get("room") or {}).get("picture_score"))
    out = {"hook": got.get("hook"), "script": got.get("script"), "cta": got.get("cta"), "picture": pic}
    return out if any(v is not None for v in out.values()) else None


def _readback_of(sid: str | None) -> dict[str, Any] | None:
    if not sid:
        return None
    from reelgen.job import WORK
    grades = _json_of(WORK / f"{sid}-p1" / "analysis" / "readback.json").get("grades") or {}
    out = {k: g.get("score") for k, g in grades.items() if isinstance(g, dict) and g.get("score") is not None}
    return out or None


def detail(wave: dict[str, Any]) -> dict[str, Any]:
    proofs = [{"platform": p.get("platform"), "url": p.get("url"), "title": p.get("title") or "",
               "creator": p.get("creator") or "", "views": p.get("views"), "x_usual": p.get("x_usual"),
               "shares": p.get("shares"), "duration": p.get("duration")} for p in wave.get("proofs") or []]
    angles = []
    for a in wave.get("angles") or []:
        sid = a.get("story_id")
        angles.append({"n": a.get("n"), "kind": a.get("kind"), "title": a.get("title") or "",
                       "premise": a.get("premise") or "", "template": a.get("template") or "",
                       "template_name": _template_name(a.get("template") or ""), "opening": a.get("opening"),
                       "opening_line": a.get("opening_line") or "", "role": a.get("role") or "",
                       "status": a.get("status"), "story_id": sid, "error": a.get("error"),
                       "times": a.get("times") or {}, "step": _current_step(sid) if sid else None,
                       "script": _script_of(sid) if sid else None, "make": make_info(a),
                       "scores": _scores_of(sid), "readback": _readback_of(sid)})
    tpls = [{**{k: t.get(k) for k in ("id", "url", "x_usual", "views", "status", "error")},
             "name": _template_name(t.get("id") or "")} for t in wave.get("templates") or []]
    return {**summary(wave), "drive_task": wave.get("drive_task"), "make_task": wave.get("make_task"), "proofs": proofs,
            "templates": tpls, "angles": angles}


def decide(wid: str, n: int, decision: str) -> dict[str, Any]:
    from reelgen.studio import stories
    with wave_lock(wid):
        wave = load(wid)
        angle = next((a for a in wave.get("angles") or [] if a.get("n") == n), None)
        if angle is None:
            raise KeyError(f"{wid}/{n}")
        if angle.get("status") != "script_ready":
            raise ValueError("this script isn't ready for a decision")
        times = angle.setdefault("times", {})
        if decision == "approve":
            stories.approve_step(angle["story_id"], "script")
            angle["status"] = "approved"
            times["approved_at"] = _now()
            angle["make"] = dict(MAKE_EMPTY)
        elif decision == "reject":
            angle["status"] = "rejected"
            times["rejected_at"] = _now()
        else:
            raise ValueError(f"unknown decision {decision!r}")
        save(wave)
    if decision == "approve":
        queue_make(wid)
        wave = load(wid)
    return wave
