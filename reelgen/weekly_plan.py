"""The weekly plan: once a week Claude proposes 7 story ideas per channel (format + mechanic each); the creator approves,
edits, rejects or replaces them, and an approved idea becomes a story ready to make (docs/channels-and-sharing.md).

Plans live in `library/channel_plans/<channel>/<week-monday>.json`; viewers' stories (DMs, comments the creator pastes in)
in `library/channel_plans/<channel>/viewer_stories.json`. Ideas come from reel-study winners (retold, never copied), the
creator's sources, viewers' stories and web research.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from reelgen import channels, rulebook
from reelgen.config import ROOT, load_config
from reelgen.llm import LLM

PLANS = ROOT / "library" / "channel_plans"
STUDY = ROOT / "examples" / "reel-study"
IDEAS = 7
MAX_PER_SLOT = 2
SOURCE_KINDS = ("study", "creator_source", "viewer", "web")
MECHANICS = ("none", "spot_it", "pov_choice", "comments_decide", "guess")
STATUSES = ("proposed", "approved", "rejected")
WEEK_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BRIEF_WORDS_MIN = 120

# The test formats per genre: key, label and the (format, mechanic) pairs that count as it. A new genre adds its own.
SLOTS: dict[str, list[dict[str, Any]]] = {
    "horror": [
        {"key": "story_share", "label": "Story with a share trigger", "options": [("story", "none")]},
        {"key": "rules_list", "label": "Folklore rules list", "options": [("list", "none")]},
        {"key": "pov", "label": "Interactive POV", "options": [("story", "pov_choice")]},
        {"key": "spot_it", "label": "Spot it", "options": [("story", "spot_it")]},
        {"key": "comments", "label": "Comments decide next", "options": [("story", "comments_decide")]},
    ],
    "tech": [
        {"key": "story_share", "label": "Story with a share trigger", "options": [("story", "none")]},
        {"key": "never_list", "label": "Things I'd never do (list)", "options": [("list", "none")]},
        {"key": "guess", "label": "Guess / what would you do",
         "options": [("story", "guess"), ("explainer", "guess"), ("story", "pov_choice"), ("explainer", "pov_choice")]},
        {"key": "comments", "label": "Comments decide next", "options": [("story", "comments_decide")]},
    ],
}
GENERIC_SLOTS = [
    {"key": "story_share", "label": "Story with a share trigger", "options": [("story", "none")]},
    {"key": "list", "label": "List", "options": [("list", "none")]},
    {"key": "guess", "label": "Guess / what would you do", "options": [("story", "guess"), ("story", "pov_choice")]},
    {"key": "comments", "label": "Comments decide next", "options": [("story", "comments_decide")]},
]


def slots_for(genre: str) -> list[dict[str, Any]]:
    return SLOTS.get(genre, GENERIC_SLOTS)


def slot_of(genre: str, fmt: str, mechanic: str) -> str | None:
    for s in slots_for(genre):
        if (fmt, mechanic) in [tuple(o) for o in s["options"]]:
            return s["key"]
    return None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def week_start(today: date | None = None) -> str:
    d = today or datetime.now().date()
    return (d - timedelta(days=d.weekday())).isoformat()


# ------------------------------------------------------------------------------------------------------ storage

def _folder(cid: str) -> Path:
    channels.get_channel(cid)   # KeyError for an unknown channel (also rejects odd ids)
    return PLANS / cid


def _check_week(week: str) -> None:
    if not isinstance(week, str) or not WEEK_RE.match(week):
        raise KeyError(week)


def _write(path: Path, data: Any) -> None:
    from reelgen.studio.stories import write_json
    write_json(path, data)


def get_plan(cid: str, week: str) -> dict[str, Any]:
    _check_week(week)
    p = _folder(cid) / f"{week}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KeyError(week) from exc


def list_plans(cid: str) -> list[dict[str, Any]]:
    out = []
    for p in sorted(_folder(cid).glob("????-??-??.json"), reverse=True):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def _save(plan: dict[str, Any]) -> None:
    _write(_folder(plan["channel"]) / f"{plan['week']}.json", plan)


def _idea(plan: dict[str, Any], n: int) -> dict[str, Any]:
    for i in plan["ideas"]:
        if i["n"] == n:
            return i
    raise KeyError(n)


# ------------------------------------------------------------------------------------------------ viewer stories

def _viewer_path(cid: str) -> Path:
    return _folder(cid) / "viewer_stories.json"


def list_viewer_stories(cid: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(_viewer_path(cid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def add_viewer_story(cid: str, text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not 20 <= len(text) <= 6000:
        raise ValueError("A viewer's story is 20 to 6000 characters")
    items = list_viewer_stories(cid)
    item = {"n": max([i["n"] for i in items], default=0) + 1, "text": text, "added_at": _now(), "used": False}
    _write(_viewer_path(cid), [*items, item])
    return item


def _mark_viewer_used(cid: str, n: int, week: str) -> None:
    items = list_viewer_stories(cid)
    for i in items:
        if i["n"] == n:
            i["used"], i["used_in"] = True, week
    _write(_viewer_path(cid), items)


# ------------------------------------------------------------------------------------------------------- inputs

def _s(x: Any) -> str:
    if isinstance(x, str):
        return x.strip()
    if isinstance(x, dict):
        return " ".join(_s(v) for v in x.values() if v)
    if isinstance(x, list):
        return " ".join(_s(v) for v in x[:4])
    return "" if x is None else str(x)


def _clip(text: str, words: int) -> str:
    w = text.split()
    return text if len(w) <= words else " ".join(w[:words]) + "..."


def _ranks(db: Path) -> dict[str, tuple[float, int]]:
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT id, share_rate, views FROM reels").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    return {r[0]: (float(r[1] or 0), int(r[2] or 0)) for r in rows}


def study_winners(genre: str, limit: int = 8, runs: Path | None = None, db: Path | None = None) -> list[dict[str, Any]]:
    """Study reels of the genre, best first (share rate, then views), each summarised in under ~80 words."""
    from reelgen import voice_examples
    runs = Path(runs or STUDY / "runs")
    ranks = _ranks(Path(db or STUDY / "game" / "game.db"))
    audit = voice_examples.study_genres(runs)
    found = []
    for folder in sorted(runs.glob("*")):
        try:
            anatomy = json.loads((folder / "anatomy.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(anatomy, dict):
            continue
        read = anatomy.get("read") if isinstance(anatomy.get("read"), dict) else {}
        g = voice_examples.reel_genre(folder, {**anatomy, "genre": anatomy.get("genre") or read.get("genre")}, audit)
        if g != genre:
            continue
        views = ranks.get(folder.name, (0.0, 0))
        if not views[1]:
            try:
                meta = json.loads((folder / "vault" / "reel.json").read_text(encoding="utf-8"))
                views = (views[0], int(meta.get("views") or 0))
            except (OSError, ValueError, TypeError):
                pass
        hook = read.get("hook") if isinstance(read.get("hook"), dict) else {}
        parts = [f"About: {_s(read.get('topic'))}", f"Opens: {_s(hook.get('said') or hook)}",
                 f"Shape: {_s(read.get('format_detail'))}", f"Ending: {_s(read.get('ending'))}"]
        found.append({"id": folder.name, "format": _s(anatomy.get("format") or read.get("format")),
                      "production": _s(anatomy.get("production") or read.get("production")),
                      "share_rate": views[0], "views": views[1],
                      "summary": _clip(" ".join(p for p in parts if not p.endswith(": ")), 80)})
    found.sort(key=lambda r: (r["share_rate"], r["views"]), reverse=True)
    return found[:limit]


def _archived(name: str) -> list[tuple[Path, dict[str, Any]]]:
    """(folder, the file read) for every story removed from the studio whose words were kept
    (`stories.archive_dir()/<folder>/<name>`)."""
    from reelgen.studio import stories
    root, out = stories.archive_dir(), []
    for f in sorted(root.glob(f"*/{name}")) if root.is_dir() else []:
        d = stories.read_json(f)
        if isinstance(d, dict):
            out.append((f.parent, d))
    return out


def _channel_stories(cid: str) -> list[dict[str, Any]]:
    """The channel's stories: the ones in the studio, then the removed ones whose words were kept, so a plan neither
    retells them nor reuses their source."""
    from reelgen.studio import stories
    out = []
    for sid in channels.stories_using(cid):
        raw = stories.read_json(stories.story_dir(sid) / "story.json")
        if isinstance(raw, dict):
            out.append(raw)
    live = {r.get("id") for r in out}
    out += [raw for folder, raw in _archived("story.json") if raw.get("channel") == cid and folder.name not in live]
    return out


def made_before() -> list[dict[str, str]]:
    """Every reel already made outside the studio's stories: the terminal series scripts (`work/<story>/script.json`,
    e.g. Jungle Ki Awaaz and Nainital Horror), with their title, logline and source transcript, so a plan neither
    retells a posted reel nor reuses its source (26 Nov: a first plan retold both)."""
    from reelgen.studio import stories
    out, seen = [], set()
    scripts = [f for f in sorted(stories.WORK.glob("*/script.json"))] + [f / "script.json" for f, _ in _archived("script.json")]
    for f in scripts:                    # the archive: a series removed from this machine was still made
        if (f.parent / "story.json").is_file() or f.parent.name in seen:
            continue                     # a studio story: _channel_stories has it
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not d.get("title"):
            continue
        seen.add(f.parent.name)
        out.append({"title": str(d.get("title") or ""), "logline": str(d.get("logline") or "")[:160],
                    "transcript": str((d.get("source") or {}).get("transcript") or "")})
    return out


def creator_sources(cid: str, limit: int = 10) -> list[dict[str, str]]:
    """The newest source transcripts in input/ that no story of this channel and no terminal series was made from."""
    from reelgen.studio import stories, story_views
    from reelgen.transcript import load_transcript
    used = {(s.get("source") or {}).get("transcript") for s in _channel_stories(cid)}
    used |= {m["transcript"] for m in made_before() if m["transcript"]}
    out = []
    for f in story_views.list_sources():
        if f.path in used:
            continue
        try:
            text = " ".join(str(seg.get("text", "")) for seg in load_transcript(stories.ROOT / f.path))
        except (ValueError, OSError):
            continue
        out.append({"name": f.name, "path": f.path, "text": " ".join(text.split())[:400]})
        if len(out) >= limit:
            break
    return out


def format_slots(cid: str, genre: str) -> list[dict[str, Any]]:
    """Which test format each of the week's 7 ideas takes: every format once, none more than twice, the ones least used
    in earlier weeks' plans first. Each item: key, label, options, count."""
    slots = slots_for(genre)
    used = {s["key"]: 0 for s in slots}
    for plan in list_plans(cid):
        for i in plan.get("ideas", []):
            if i.get("status") != "rejected" and (k := slot_of(genre, i.get("format", ""), i.get("mechanic", ""))):
                used[k] += 1
    counts = {s["key"]: 1 for s in slots}
    for _ in range(IDEAS - len(slots)):
        open_ = [s["key"] for s in slots if counts[s["key"]] < MAX_PER_SLOT]
        if not open_:
            break
        open_.sort(key=lambda k: (used[k] + counts[k], used[k]))   # stable: the slot order breaks ties
        counts[open_[0]] += 1
    return [{**s, "options": [list(o) for o in s["options"]], "count": counts[s["key"]]} for s in slots]


MECHANICS_HELP = ("What the mechanics mean: `none` (the story or list carries its own share moment), `spot_it` (a detail "
                  "hidden in the picture that viewers hunt for), `pov_choice` (the viewer is the character and picks what "
                  "to do), `comments_decide` (the story stops at a decision and the comments decide what happens next), "
                  "`guess` (the viewer guesses before the reveal).")
TEMPLATE_MAX = 2          # a template carries at most this many of the week's ideas (decision 0048)


def _slots_text(slots: list[dict[str, Any]]) -> str:
    lines = "\n".join(f"- {s['count']} x {s['label']}: " + " or ".join(f"format `{f}`, mechanic `{m}`" for f, m in s["options"])
                      for s in slots)
    return ("The week tests these formats against each other, so the scoreboard can compare them. Give exactly this many "
            "ideas of each, using the format and mechanic shown (where two are allowed, pick whichever fits the story), "
            "and set `template` to \"\":\n\n" + lines + "\n\n" + MECHANICS_HELP)


def channel_templates(cid: str, genre: str) -> list[dict[str, Any]]:
    """The skeletons this channel writes on (decision 0048); [] when it has none (then the week tests formats)."""
    from reelgen import templates
    try:
        return templates.for_story(cid, genre)
    except FileNotFoundError:
        return []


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
                    f"{(t.get('ask') or {}).get('kind', '')}. Why it works: {why}")
    n = min(4, len(tpls))
    return ("This channel writes every story on a template: a reel that worked, read into its skeleton (below). Each "
            "idea is a new, original story built on one of them: set `template` to its id and give the idea that "
            "skeleton's kind of hook, want, ending and ask, in this channel's own world. Never retell the template's "
            f"own story, characters, place or lines. Use each template at most {TEMPLATE_MAX} times this week and at "
            f"least {n} different ones. Set `format` to \"story\" and `mechanic` to \"none\" (the skeleton carries its "
            "own ask).\n\n" + "\n".join(rows))


def _language_rules(language: str) -> str:
    if language == "hinglish":
        return ("Hinglish: Hindi as people speak it, with English mixed in, written in Roman letters (as typed on WhatsApp), "
                "never Devanagari. `hook_line` and `end_question` are in Hinglish.")
    if language == "hindi":
        return "Hindi in Devanagari for `hook_line` and `end_question`; the rest in English."
    return "English, plain and spoken. `hook_line` and `end_question` are in English. No Devanagari anywhere."


def gather(cid: str, week: str, runs: Path | None = None, db: Path | None = None) -> dict[str, Any]:
    ch = channels.get_channel(cid)
    winners = study_winners(ch["genre"], runs=runs, db=db)
    sources = creator_sources(cid)
    viewers = [v for v in list_viewer_stories(cid) if not v.get("used")]
    recent = [str(s.get("title") or "") for s in _channel_stories(cid)]
    recent += [f"{m['title']}: {m['logline']}" if m["logline"] else m["title"] for m in made_before()]
    for p in list_plans(cid):
        if p["week"] != week:
            recent += [i["title"] for i in p.get("ideas", []) if i.get("status") != "rejected"]
    tpls = channel_templates(cid, ch["genre"])
    slots = [] if tpls else format_slots(cid, ch["genre"])
    from reelgen import loop
    return {"channel": ch, "study": winners, "sources": sources, "viewers": viewers,
            "recent": [t for t in recent if t][:40], "slots": slots, "templates": tpls,
            "remakes": loop.due_remakes(tpls, load_config()) if tpls else []}


def _week_text(g: dict[str, Any]) -> str:
    from reelgen import loop
    if g.get("templates"):
        return _templates_text(g["templates"]) + loop.remake_text(g.get("remakes") or [])
    return _slots_text(g["slots"])


# ------------------------------------------------------------------------------------------------------ the call

FIRST_SCHEMA = {"type": "object", "properties": {
    "broke": {"type": "string"}, "covered_by": {"type": "integer"}, "rivals": {"type": "string"}, "why": {"type": "string"}},
    "required": ["broke", "covered_by", "rivals", "why"], "additionalProperties": False}


def _idea_schema(genre: str | None = None) -> dict[str, Any]:
    s = {"type": "string"}
    props = {"day": {"type": "integer"}, "title": s, "premise": s, "format": {"type": "string", "enum": list(rulebook.FORMATS)},
             "mechanic": {"type": "string", "enum": list(MECHANICS)}, "hook_line": s, "twist": s, "end_question": s,
             "send_to": s, "source_kind": {"type": "string", "enum": list(SOURCE_KINDS)}, "source_ref": s, "brief": s, "why": s,
             "template": s, "pull": _pull_schema()}
    if genre == "news":                   # being first (docs/kallaway-methods.md phase 5): how new, who covered it
        props["first"] = FIRST_SCHEMA
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _pull_schema() -> dict[str, Any]:
    from reelgen.room import takes
    return takes.PULL


def schema(count: int = IDEAS, genre: str | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": {"ideas": {"type": "array", "items": _idea_schema(genre)}},
            "required": ["ideas"], "additionalProperties": False}


def idea_problems(idea: dict[str, Any], language: str, genre: str) -> list[str]:
    from reelgen.room import takes
    from reelgen.studio import stories
    label = f"idea {idea.get('day', '?')}"
    errs = [f"{label}: {e}" for e in takes.pull_problems(idea.get("pull"))]
    if genre == "news":
        errs += [f"{label}: {e}" for e in first_problems(idea.get("first"))]
    for k in ("title", "premise", "hook_line", "twist", "end_question", "send_to", "why", "source_ref"):
        if not str(idea.get(k, "")).strip():
            errs.append(f"{label}: {k} is empty")
    if idea.get("format") not in rulebook.FORMATS:
        errs.append(f"{label}: unknown format {idea.get('format')!r}")
    if idea.get("mechanic") not in MECHANICS:
        errs.append(f"{label}: unknown mechanic {idea.get('mechanic')!r}")
    if idea.get("source_kind") not in SOURCE_KINDS:
        errs.append(f"{label}: source_kind must be one of {', '.join(SOURCE_KINDS)}")
    brief = str(idea.get("brief", "")).strip()
    if len(brief.split()) < BRIEF_WORDS_MIN:
        errs.append(f"{label}: the brief has {len(brief.split())} words; write at least {BRIEF_WORDS_MIN}")
    if not stories.BRIEF_MIN <= len(brief) <= stories.BRIEF_MAX:
        errs.append(f"{label}: the brief must be {stories.BRIEF_MIN} to {stories.BRIEF_MAX} characters")
    if language in ("hinglish", "english"):
        text = " ".join(str(idea.get(k, "")) for k in ("title", "premise", "hook_line", "twist", "end_question", "send_to", "brief", "why"))
        if re.search(r"[ऀ-ॿ]", text):
            errs.append(f"{label}: write in Roman letters, not Devanagari")
    return errs


def validate_ideas(data: Any, slots: list[dict[str, Any]], language: str, genre: str, count: int = IDEAS,
                   template_ids: list[str] | None = None, remake_ids: list[str] | None = None) -> None:
    """`template_ids`: the channel writes on templates (decision 0048): each idea names one, none more than
    TEMPLATE_MAX times, and the format test is off. `remake_ids`: our own winners whose remake is due
    (reelgen/loop.py): a full week puts at least one idea on each."""
    ideas = data.get("ideas") if isinstance(data, dict) else None
    if not isinstance(ideas, list) or len(ideas) != count:
        raise ValueError(f"give exactly {count} ideas, got {len(ideas) if isinstance(ideas, list) else 0}")
    errs: list[str] = []
    if count == IDEAS:
        days = sorted(i.get("day") for i in ideas)
        if days != list(range(1, IDEAS + 1)):
            errs.append("days must be 1 to 7, each once")
    got: dict[str, int] = {}
    if template_ids is not None:
        for i in ideas:
            errs += idea_problems(i, language, genre)
            t = str(i.get("template", "")).strip()
            if t not in template_ids:
                errs.append(f"idea {i.get('day')}: template {t!r} is not one of {', '.join(template_ids)}")
            got[t] = got.get(t, 0) + 1
        if count == IDEAS:
            over = [t for t, c in got.items() if c > TEMPLATE_MAX]
            if over:
                errs.append(f"use each template at most {TEMPLATE_MAX} times; too many on {', '.join(over)}")
            need = min(4, len(template_ids))
            if len(got) < need:
                errs.append(f"use at least {need} different templates this week, not {len(got)}")
            for t in remake_ids or []:
                if t in template_ids and not got.get(t):
                    errs.append(f"template {t} is our own winner due for a remake: put at least one idea on it")
        if errs:
            raise ValueError("\n".join(errs))
        return
    for i in ideas:
        errs += idea_problems(i, language, genre)
        if str(i.get("template", "")).strip():
            errs.append(f"idea {i.get('day')}: this channel has no templates; set template to \"\"")
        k = slot_of(genre, i.get("format", ""), i.get("mechanic", ""))
        if k is None:
            errs.append(f"idea {i.get('day')}: format {i.get('format')!r} with mechanic {i.get('mechanic')!r} is not one of the week's test formats")
        else:
            got[k] = got.get(k, 0) + 1
    if count == IDEAS:
        for s in slots:
            if got.get(s["key"], 0) != s["count"]:
                errs.append(f"the week needs {s['count']} x {s['label']}, got {got.get(s['key'], 0)}")
    if errs:
        raise ValueError("\n".join(errs))


def first_problems(first: Any) -> list[str]:
    """A news idea's `first`: the date the story broke and how many rival short videos covered it already."""
    if not isinstance(first, dict):
        return ["first is missing: when the story broke and who already covered it"]
    errs = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(first.get("broke") or "")):
        errs.append("first.broke must be the date the story broke, like 2026-11-28")
    n = first.get("covered_by")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        errs.append("first.covered_by must be a whole number, 0 or more")
    if not str(first.get("why") or "").strip():
        errs.append("first.why is empty")
    return errs


def first_score(first: dict[str, Any], week: str, cfg: dict[str, Any] | None = None) -> float:
    """Higher is more first: new (days between the story breaking and the week, `news_fresh_days` counting as still
    new) and not yet covered (each rival video costs a point, `news_covered_max` or more is late)."""
    cfg = cfg or {}
    fresh = float(cfg.get("news_fresh_days") or 3)
    late = int(cfg.get("news_covered_max") or 3)
    try:
        age = max(0, (date.fromisoformat(week) - date.fromisoformat(str(first.get("broke"))[:10])).days)
    except ValueError:
        age = fresh * 3
    n = int(first.get("covered_by") or 0)
    return round(4 * (1 - age / fresh) - min(n, late) - (3 if n >= late else 0), 2)


def rank_first(ideas: list[dict[str, Any]], week: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """News ideas in the order to make them: the most first on day 1 (days renumbered); each keeps its score."""
    for i in ideas:
        if isinstance(i.get("first"), dict):
            i["first"] = {**i["first"], "score": first_score(i["first"], week, cfg)}
    ranked = sorted(ideas, key=lambda i: -((i.get("first") or {}).get("score", -99)))
    return [{**i, "day": d} for d, i in enumerate(ranked, 1)]


def first_text(genre: str, cfg: dict[str, Any] | None = None) -> str:
    """What a news week adds to the prompt: being first counts."""
    if genre != "news":
        return ""
    cfg = cfg or {}
    return ("\n\nBeing first: on news, the first reels on a new story are the ones that break out; later takes on "
            "the same story rarely do. Prefer stories that broke in the last few days and that few other short-video "
            "creators have covered yet. For every idea, search the web for when the story broke and for Shorts, Reels "
            "or TikToks already made about it, and fill `first`: `broke` (the date, YYYY-MM-DD), `covered_by` (how many "
            "rival short videos you found on it, 0 when none), `rivals` (who, briefly, or \"none found\") and `why` (one "
            f"sentence). A story more than {int(cfg.get('news_fresh_days') or 3)} days old or covered by "
            f"{int(cfg.get('news_covered_max') or 3)} or more rivals needs a new angle nobody took, said in `why`. The "
            "ideas are ranked by this after you answer.")


def _llm(cid: str) -> LLM:
    return LLM(load_config(), _folder(cid) / "llm")


def _variables(g: dict[str, Any], week: str, count: int, slots_text: str) -> dict[str, Any]:
    ch = g["channel"]
    chan = {k: ch.get(k) for k in ("name", "language", "genre", "topics", "audience")}
    chan.update(accounts=ch.get("accounts"), endings=ch.get("endings"), look=(ch.get("defaults") or {}).get("look"))
    study = "\n\n".join(f"- {r['id']} ({r['format']}, {r['production']}, share rate {r['share_rate']:.4f}, {r['views']} views): {r['summary']}"
                        for r in g["study"]) or "(none yet)"
    srcs = "\n\n".join(f"- {s['name']}: {s['text']}" for s in g["sources"]) or "(none)"
    viewers = "\n\n".join(f"- Viewer story {v['n']}: {v['text'][:1200]}" for v in g["viewers"]) or "(none)"
    return {"count": str(count), "channel": chan, "week_start": week, "language_rules": _language_rules(ch["language"]),
            "format_slots": slots_text, "study_winners": study, "creator_sources": srcs, "viewer_stories": viewers,
            "recent_titles": "\n".join(f"- {t}" for t in g["recent"]) or "(none)"}


def _new_idea(raw: dict[str, Any], n: int, remake_ids: list[str] | tuple = ()) -> dict[str, Any]:
    keep = ("day", "title", "premise", "format", "mechanic", "hook_line", "twist", "end_question", "send_to",
            "source_kind", "source_ref", "brief", "why")
    idea = {"n": n, **{k: raw[k] for k in keep}, "template": str(raw.get("template") or "").strip() or None,
            "status": "proposed", "story_id": None}
    if idea["template"]:                       # the skeleton carries the format and the ask (decision 0048)
        idea.update(format="story", mechanic="none")
    idea["remake"] = bool(idea["template"]) and idea["template"] in remake_ids
    for k in ("pull", "first"):    # an idea's pull and, for news, how first it is (reelgen/loop.py)
        if raw.get(k) is not None:
            idea[k] = raw[k]
    return idea


def make_plan(cid: str, week: str | None = None, runs: Path | None = None, db: Path | None = None) -> dict[str, Any]:
    """Ask Claude for the week's 7 ideas and store them (replacing a plan made for the same week)."""
    week = week or week_start()
    _check_week(week)
    g = gather(cid, week, runs=runs, db=db)
    ch = g["channel"]
    llm = _llm(cid)
    cfg = load_config()
    variables = _variables(g, week, IDEAS, _week_text(g) + first_text(ch["genre"], cfg))
    tids = [t["id"] for t in g["templates"]] or None
    rids = [r["id"] for r in g.get("remakes") or []]
    data = llm.ask("plan_week", variables, schema=schema(genre=ch["genre"]), model=cfg["model_default"], effort="medium", max_tokens=16000,
                   web=True, retries=2,
                   validate=lambda d: validate_ideas(d, g["slots"], ch["language"], ch["genre"], template_ids=tids,
                                                     remake_ids=rids))
    ideas = sorted(data["ideas"], key=lambda i: i["day"])
    if ch["genre"] == "news":
        ideas = rank_first(ideas, week, cfg)
    plan = {"channel": cid, "week": week, "made_at": _now(), "model": cfg["model_default"],
            "ideas": [_new_idea(i, k, rids) for k, i in enumerate(ideas, 1)]}
    _save(plan)
    return plan


def replace(cid: str, week: str, n: int, runs: Path | None = None, db: Path | None = None) -> dict[str, Any]:
    """One new idea in slot n (same test format, a different story); the others are context so nothing repeats."""
    plan = get_plan(cid, week)
    old = _idea(plan, n)
    if old["status"] == "approved":
        raise ValueError("That idea is already a story; reject it first or make a new story")
    from reelgen import loop
    g = gather(cid, week, runs=runs, db=db)
    ch = g["channel"]
    g["recent"] += [i["title"] for i in plan["ideas"] if i["n"] != n]
    if g["templates"]:                          # the new idea keeps the old one's template when it still exists
        keep = [t for t in g["templates"] if t["id"] == old.get("template")] or g["templates"]
        tids = [t["id"] for t in keep]
        cfg = load_config()
        variables = _variables(g, week, 1, _templates_text(keep) + loop.remake_text(
            [r for r in g.get("remakes") or [] if r["id"] in tids]) + first_text(ch["genre"], cfg))
        variables["recent_titles"] += f"\n- {old['title']} (the idea being replaced)"
        data = _llm(cid).ask("plan_week", variables, schema=schema(genre=ch["genre"]), model=cfg["model_default"], effort="medium",
                             max_tokens=8000, web=True, retries=2,
                             validate=lambda d: validate_ideas(d, [], ch["language"], ch["genre"], count=1, template_ids=tids))
        new = {**_new_idea({**data["ideas"][0], "day": old["day"]}, n, [r["id"] for r in g.get("remakes") or []])}
        if isinstance(new.get("first"), dict):
            new["first"] = {**new["first"], "score": first_score(new["first"], week, cfg)}
        plan["ideas"] = [new if i["n"] == n else i for i in plan["ideas"]]
        _save(plan)
        return new
    k = slot_of(ch["genre"], old["format"], old["mechanic"])
    slot = next((s for s in g["slots"] if s["key"] == k), None)
    one = [{**slot, "count": 1}] if slot else []
    cfg = load_config()
    variables = _variables(g, week, 1, (_slots_text(one) if one else
                           _slots_text([{"count": 1, "label": "the same format", "options": [(old["format"], old["mechanic"])]}]))
                           + first_text(ch["genre"], cfg))
    variables["recent_titles"] += f"\n- {old['title']} (the idea being replaced)"

    def check(d: Any) -> None:
        validate_ideas(d, one, ch["language"], ch["genre"], count=1)
        if one and slot_of(ch["genre"], d["ideas"][0]["format"], d["ideas"][0]["mechanic"]) != k:
            raise ValueError(f"the idea must be the test format {slot['label']}")

    data = _llm(cid).ask("plan_week", variables, schema=schema(genre=ch["genre"]), model=cfg["model_default"], effort="medium",
                         max_tokens=8000, web=True, retries=2, validate=check)
    new = {**_new_idea({**data["ideas"][0], "day": old["day"]}, n)}
    plan["ideas"] = [new if i["n"] == n else i for i in plan["ideas"]]
    _save(plan)
    return new


# ----------------------------------------------------------------------------------------------------- decisions

def approve(cid: str, week: str, n: int, edits: dict[str, Any] | None = None) -> str:
    """Make the idea a story ready to make (created, nothing run); returns its id."""
    from reelgen.studio import stories
    from reelgen.studio.schemas import BriefSource, CreateStoryRequest
    plan = get_plan(cid, week)
    idea = _idea(plan, n)
    if idea["status"] == "approved" and idea.get("story_id"):
        raise ValueError("That idea is already a story")
    ch = channels.get_channel(cid)
    d = ch.get("defaults") or {}
    if not d.get("look"):
        raise ValueError(f"Channel {ch['name']} has no look; set one on the channel before approving ideas")
    for k in ("title", "brief", "format", "mechanic"):
        v = (edits or {}).get(k)
        if v is not None:
            idea[k] = v.strip() if isinstance(v, str) else v
    if idea["format"] not in rulebook.FORMATS:
        raise ValueError(f"Unknown format {idea['format']!r}")
    if idea["mechanic"] not in MECHANICS:
        raise ValueError(f"Unknown mechanic {idea['mechanic']!r}")
    story = stories.create_story(CreateStoryRequest(
        title=idea["title"], look=d["look"], parts=1, language=ch["language"], length_s=d.get("length_s"),
        format=idea["format"], production=d.get("production") or "animation", telling=idea["premise"][:4000],
        writer=d.get("writer") or "room", channel=cid, mechanic=idea["mechanic"],
        from_templates=True if idea.get("template") else None, template=idea.get("template") or None,
        source=BriefSource(kind="brief", brief=idea["brief"])))
    if isinstance(idea.get("pull"), dict) or idea.get("remake"):
        def mark(raw: dict[str, Any]) -> None:
            if isinstance(idea.get("pull"), dict):
                raw["idea_pull"] = idea["pull"]      # graded against the post when no take's pull replaces it
            if idea.get("remake"):
                raw["remake"] = True
        stories.update_raw(story.id, mark)
    idea.update(status="approved", story_id=story.id)
    _save(plan)
    if idea.get("source_kind") == "viewer" and str(idea.get("source_ref", "")).strip().isdigit():
        _mark_viewer_used(cid, int(idea["source_ref"]), week)
    return story.id


def reject(cid: str, week: str, n: int) -> dict[str, Any]:
    plan = get_plan(cid, week)
    idea = _idea(plan, n)
    if idea["status"] == "approved":
        raise ValueError("That idea is already a story")
    idea["status"] = "rejected"
    _save(plan)
    return idea
