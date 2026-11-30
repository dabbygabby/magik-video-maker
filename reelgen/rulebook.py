"""The rulebook: every rule a step follows, in one place (decision 0022).

A rule steers one or more steps in up to three ways:
- **instruction**: text placed in a step's prompt. A prompt holds `{{rules:<section>}}` slots; `expand` fills each slot
  with the active rules placed in that section, in order, joined by the section's joiner (so a published rulebook
  renders the prompt exactly as it was written before the rules moved here).
- **setting**: a number or switch the code reads from the config (`settings`, merged into the config by
  `reelgen.config.load_config`), e.g. the word budget, the part length, the voice speed.
- **check**: a measured test of a finished step (`check.engine`: `retention` today; see `retention`).

Each rule records where it came from (`source`), its evidence, the kinds of reel it applies to and its history.
`kinds` is {"format": [...], "production": [...], "language": [...], "genre": [...]}: a missing or empty list means every value, so
a rule with no kinds applies to every reel. A reel's kind is {"format", "production", "language", "genre"} (genre is None when unknown, which matches no
genre-restricted rule; the studio story's
choice, or the config's `reel_kind` for the command line); `None` means "no kind known" and applies every rule.
When two applying rules set the same number, the one tied to more of the reel's kind wins. The studio's Rules page edits `draft.json`; publishing freezes the draft as
`v<N>.json`, and every step reads the newest published version (a step records the version it used).

Files: `rules/rulebook/v<N>.json` (published, never edited) and `rules/rulebook/draft.json`.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from reelgen.config import ROOT

FOLDER = ROOT / "rules" / "rulebook"
SOURCES = ("creator", "channel_data", "research", "reel_study", "template_reels", "advice")
ADVICE = "advice"   # an outside teacher's methods (docs/kallaway-methods.md): ranked last, off with `craft_on: false`
STEPS = ("script", "hooks", "retention", "cast", "storyboard", "voices", "sound", "animation")
STATUSES = ("active", "retired")
# how hard a rule is: "must" = a hard check that sends a script back, "should" = guidance the writer balances against a
# clear, sensible story, "idea" = optional. A rule with no `strength` is a must (every older version behaves as before).
STRENGTHS = ("must", "should", "idea")
STRENGTH_NOTES = {"should": " *(Aim for this, but a clear story that makes sense comes first.)*",
                  "idea": " *(Optional idea: use it only where it fits.)*"}
WRITERS = ("classic", "room", "template")
GOALS = ("story", "educate", "sell")      # = reelgen.asks.GOALS (asks.py stays free of this module)
KIND_DIMS = ("format", "production", "language", "genre", "writer", "goal")
# the reel study's names (examples/reel-study/game/anatomy.py), so a lesson and a story speak the same words
FORMATS = ("list", "story", "explainer", "demo", "skit", "opinion", "news", "other")
PRODUCTIONS = ("animation", "talking_head", "voiceover_broll", "screen_recording", "acted_skit", "text_only", "mixed")
LANGUAGES = ("hinglish", "english", "hindi")
GENRES = ("horror", "mystery", "tech", "business", "finance", "education", "science", "comedy", "drama", "lifestyle",
          "health", "news", "other")
VOCAB = {"format": FORMATS, "production": PRODUCTIONS, "language": LANGUAGES, "genre": GENRES, "writer": WRITERS, "goal": GOALS}


def genres() -> tuple[str, ...]:
    """The built-in genres followed by any other genre a channel file uses (a new topical channel adds one)."""
    out = list(GENRES)
    try:
        from reelgen import channels   # lazily: channels imports this module
        for c in channels.list_channels():
            g = c.get("genre")
            if g and g not in out:
                out.append(g)
    except Exception:   # a missing or unreadable channels folder adds nothing
        pass
    return tuple(out)


def vocab() -> dict[str, tuple]:
    """VOCAB with the genre list including the channels' own genres."""
    return {**VOCAB, "genre": genres()}
# checks with engine "measure": what is measured -> the step that can measure it (`reelgen.rule_checks`)
MEASURES = {"proof_s": "retention", "words_per_s": "retention", "turns_per_min": "retention",
            "payoff_share": "retention", "face_share": "storyboard", "face_in_first_3s": "storyboard",
            "changes_per_10s": "animation", "longest_still_s": "animation",
            "pitch_range_st": "voices", "loudness_range_db": "voices", "emphasis_per_10s": "voices",
            "pause_before_payoff_s": "voices", "music_share": "sound", "music_under_voice": "sound",
            "music_level_db": "sound", "sfx_per_10s": "sound", "hit_on_turn_share": "sound",
            "words_per_caption": "animation", "caption_band_y": "animation", "caption_text_height": "animation"}
PASSES = ("at_least_low", "at_most_high", "within", "is_true")
SLOT = re.compile(r"\{\{rules:([A-Za-z0-9_.\-]+)\}\}")
# a config number inside a rule's text ("{{cfg:opening_seconds}}"): filled from the step's config when the prompt is
# expanded; a placement that names a number the config does not set (missing, 0 or off) is left out, so a rule can
# speak only to the reels whose config asks for it. The colon keeps it out of a prompt's own {{variables}}.
CFG = re.compile(r"\{\{cfg:([A-Za-z_][A-Za-z0-9_]*)\}\}")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _dir(folder: Path | None) -> Path:
    return Path(folder or FOLDER)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------------------------------ versions

def versions(folder: Path | None = None) -> list[dict]:
    """Every published version, newest first: {version, published_at, note, rules}."""
    out = []
    for f in _dir(folder).glob("v*.json"):
        if not re.fullmatch(r"v\d+\.json", f.name):
            continue
        d = _read(f)
        out.append({"version": d["version"], "published_at": d.get("published_at", ""), "note": d.get("note", ""),
                    "rules": len(active(d))})
    return sorted(out, key=lambda v: -v["version"])


def published(version: int | None = None, folder: Path | None = None) -> dict | None:
    """One published version (the newest when `version` is None), or None when nothing is published."""
    if version is None:
        vs = versions(folder)
        if not vs:
            return None
        version = vs[0]["version"]
    f = _dir(folder) / f"v{version}.json"
    return _read(f) if f.exists() else None


def version(folder: Path | None = None) -> int | None:
    """The newest published version number (a step records it next to its result), or None."""
    vs = versions(folder)
    return vs[0]["version"] if vs else None


def current(folder: Path | None = None) -> dict:
    """The newest published version; every step reads this one."""
    book = published(folder=folder)
    if book is None:
        raise FileNotFoundError(f"no published rulebook in {_dir(folder)}")
    return book


def draft(folder: Path | None = None) -> dict:
    """The working draft (the Rules page edits it), else a copy of the newest published version."""
    f = _dir(folder) / "draft.json"
    if f.exists():
        return _read(f)
    book = copy.deepcopy(current(folder))
    book.pop("published_at", None)
    book["note"] = ""
    return book


def save_draft(book: dict, folder: Path | None = None) -> None:
    validate(book)
    _write(_dir(folder) / "draft.json", book)


def publish(note: str = "", folder: Path | None = None) -> dict:
    """Freeze the draft as the next version; it becomes the one every step reads."""
    book = copy.deepcopy(draft(folder))
    validate(book)
    prev = published(folder=folder)
    ids = changed(book, prev)
    if prev is not None and not ids:
        raise ValueError("Nothing changed since the last version")
    n = max((v["version"] for v in versions(folder)), default=0) + 1
    old = {r["id"] for r in (prev or {}).get("rules") or []}
    for r in book.get("rules") or []:
        if r["id"] in ids:
            what = ("Retired" if r.get("status") == "retired" else "Edited" if r["id"] in old else "Added")
            r.setdefault("history", []).append({"version": n, "date": _now()[:10],
                                                "change": what + (f": {note.strip()}" if note.strip() else "")})
    book["version"], book["published_at"], book["note"] = n, _now(), note.strip()
    _write(_dir(folder) / f"v{n}.json", book)
    nxt = copy.deepcopy(book)
    nxt.pop("published_at", None)
    nxt["note"] = ""
    _write(_dir(folder) / "draft.json", nxt)
    return book


def changed(book: dict, base: dict | None) -> list[str]:
    """Ids of the rules that differ between a draft and a published version (added, edited or retired)."""
    if base is None:
        return [r["id"] for r in book.get("rules") or []]
    old = {r["id"]: r for r in base.get("rules") or []}
    new = {r["id"]: r for r in book.get("rules") or []}
    out = [i for i, r in new.items() if old.get(i) != r]
    return out + [i for i in old if i not in new]


# ------------------------------------------------------------------------------------------ reading rules

def applies(r: dict, kind: dict | None) -> bool:
    """Whether a rule applies to a reel of this kind (every rule applies when the kind is not known)."""
    if not kind:
        return True
    want = r.get("kinds") or {}
    # a kind without a writer (old stored kinds) counts as the writers' room, one without a goal as a story
    miss = {"writer": "room", "goal": "story"}
    return all(not want.get(d) or ((kind.get(d) or miss.get(d)) in want[d]) for d in KIND_DIMS)


def specificity(r: dict) -> int:
    """How many of the kind's parts a rule is tied to (0 = every reel)."""
    return sum(1 for d in KIND_DIMS if (r.get("kinds") or {}).get(d))


def active(book: dict, kind: dict | None = None, cfg: dict | None = None) -> list[dict]:
    """The active rules, only those that apply to `kind` when one is given. With `cfg`, a teacher's methods (source
    `advice`) are left out when the story switched them off (`craft_on: false`)."""
    return [r for r in book.get("rules") or [] if r.get("status", "active") == "active" and applies(r, kind)
            and (r.get("source") != ADVICE or advice_on(cfg))]


def advice_on(cfg: dict | None) -> bool:
    """Whether a teacher's methods (source `advice`) are in force for this config (on unless `craft_on: false`)."""
    return (cfg or {}).get("craft_on", True) is not False


def rule(book: dict, rule_id: str) -> dict:
    for r in book.get("rules") or []:
        if r["id"] == rule_id:
            return r
    raise KeyError(f"no rule {rule_id!r}")


def steps_of(r: dict, book: dict) -> list[str]:
    """The steps a rule steers: where its text is placed, what its settings and its check belong to."""
    sections = book.get("sections") or {}
    steps = [sections[p["section"]]["step"] for p in r.get("placements") or [] if p["section"] in sections]
    steps += [s["step"] for s in r.get("settings") or [] if s.get("step")]
    if r.get("check"):
        steps.append(r["check"].get("step") or "retention")
    return [s for s in STEPS if s in steps] + sorted({s for s in steps if s not in STEPS})


def _weighed(text: str, strength: str) -> str:
    """A rule's text, marked at the end of its first line when it is not a must so the writer knows how to weigh it."""
    note = STRENGTH_NOTES.get(strength)
    if not note:
        return text
    first, sep, rest = text.partition("\n")
    return first.rstrip() + note + sep + rest


def _cfg_value(v) -> str | None:
    """A config value as rule text, None when it is not set (missing, 0, off or empty)."""
    if v is None or v is False or v == "" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0):
        return None
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def fill_cfg(text: str, cfg: dict | None) -> str | None:
    """A placement's text with its {{cfg:<key>}} numbers filled from `cfg`; None when one of them is not set there
    (then the placement is left out)."""
    if "{{cfg:" not in text:
        return text
    vals = {k: _cfg_value((cfg or {}).get(k)) for k in CFG.findall(text)}
    if any(v is None for v in vals.values()):
        return None
    return CFG.sub(lambda m: vals[m.group(1)], text)


def section_text(book: dict, section: str, kind: dict | None = None, cfg: dict | None = None) -> str:
    sections = book.get("sections") or {}
    if section not in sections:
        return ""     # a slot newer than this version (the prompts follow the draft; a test checks the slots)
    placed = sorted(((p.get("order", 0), r["id"], _weighed(t, r.get("strength", "must")))
                     for r in active(book, kind, cfg)
                     for p in r.get("placements") or [] if p["section"] == section
                     for t in [fill_cfg(p["text"], cfg)] if t is not None))
    sec = sections[section]
    if not placed:
        return ""
    text = sec.get("joiner", "\n").join(t for _, _, t in placed)
    if sec.get("header"):           # a heading shown only when the section has rules for this reel
        text = sec["header"] + "\n" + text
    return text + sec.get("after", "")


def expand(text: str, book: dict | None = None, kind: dict | None = None, cfg: dict | None = None) -> str:
    """Fill every `{{rules:<section>}}` slot of a prompt with that section's active rules for this kind of reel (and
    their {{cfg:<key>}} numbers from `cfg`)."""
    if "{{rules:" not in text:
        return text
    book = book if book is not None else current()
    return SLOT.sub(lambda m: section_text(book, m.group(1), kind, cfg), text)


def step_prompts(step: str, book: dict, kind: dict | None = None) -> list[tuple[str, str]]:
    """(prompt name, its text filled with `book`'s rules for this kind) for every prompt with a section of `step`;
    the prompt's own {{variables}} stay as they are."""
    names = sorted({s["prompt"] for s in (book.get("sections") or {}).values() if s["step"] == step})
    return [(n, expand((ROOT / "prompts" / f"{n}.md").read_text(encoding="utf-8"), book, kind)) for n in names]


def settings(book: dict | None = None, kind: dict | None = None) -> dict[str, Any]:
    """{config key: value} of the settings of every active rule for this kind (merged into the config by
    `load_config` and, per story, by `for_kind`); a rule tied to more of the kind wins over a general one."""
    book = book if book is not None else current()
    out: dict[str, Any] = {}
    for r in sorted(active(book, kind), key=specificity):
        out.update({s["key"]: s["value"] for s in r.get("settings") or []})
    return out


def kind_of(fmt: str | None, production: str | None, language: str | None, genre: str | None = None,
            writer: str | None = None, goal: str | None = None) -> dict:
    """A reel's kind; unknown or missing parts fall back to story, animation and Hinglish (what ReelGen makes today)."""
    return {"format": fmt if fmt in FORMATS else "story",
            "production": production if production in PRODUCTIONS else "animation",
            "language": language if language in LANGUAGES else "hinglish",
            "genre": genre if genre else None,
            "writer": writer if writer in WRITERS else "room",
            "goal": goal if goal in GOALS else "story"}


def for_kind(cfg: dict, kind: dict, book: dict | None = None) -> dict:
    """The config for one reel: its kind (read by the prompts, `cfg["reel_kind"]`) and the rule numbers for that kind
    on top. With `book` (a draft to try, say), the prompts and numbers come from it instead of the newest published
    version (`cfg["rulebook"]`). Falls back to the config as it is when nothing is published."""
    out = dict(cfg)
    out["reel_kind"] = dict(kind)
    if book is not None:
        out["rulebook"] = book
    try:
        out.update(settings(book=book, kind=kind))
    except FileNotFoundError:
        pass
    return out


def retention(book: dict | None = None, kind: dict | None = None) -> dict:
    """The retention rules in the shape `reelgen.retention` reads (the former rules/retention.json): the group's
    version, source, summary, labels and history, and each active rule with a retention check."""
    book = book if book is not None else current()
    group = copy.deepcopy((book.get("groups") or {}).get("retention") or {})
    rules = []
    for r in active(book, kind):
        c = r.get("check") or {}
        if c.get("engine") != "retention":
            continue
        rules.append({"id": c["id"], "title": r["title"], "kind": c["kind"],
                      "params": copy.deepcopy(c.get("params") or {}), "broken": c.get("broken", "warn"),
                      "confidence": c.get("confidence", ""), "why": r.get("evidence", ""), "fix": c.get("fix", "")})
    out = {k: group[k] for k in ("version", "updated", "source", "summary", "labels") if k in group}
    out["rules"] = rules
    out["history"] = group.get("history", [])
    return out


# ------------------------------------------------------------------------------------------ checking a rulebook

def validate(book: dict) -> None:
    """A rulebook the steps can read: unique ids, known sections, sources and statuses, typed settings."""
    names = vocab()   # read the channels' genres once
    sections = book.get("sections") or {}
    for sid, s in sections.items():
        if s.get("step") not in STEPS:
            raise ValueError(f"section {sid}: unknown step {s.get('step')!r}")
    seen: set[str] = set()
    for r in book.get("rules") or []:
        rid = r.get("id") or ""
        if not rid or rid in seen:
            raise ValueError(f"rule id {rid!r} is empty or used twice")
        seen.add(rid)
        if not str(r.get("title") or "").strip():
            raise ValueError(f"rule {rid}: no title")
        if r.get("source") not in SOURCES:
            raise ValueError(f"rule {rid}: unknown source {r.get('source')!r}")
        if r.get("strength", "must") not in STRENGTHS:
            raise ValueError(f"rule {rid}: unknown strength {r.get('strength')!r} (use {', '.join(STRENGTHS)})")
        if r.get("status", "active") not in STATUSES:
            raise ValueError(f"rule {rid}: unknown status {r.get('status')!r}")
        for p in r.get("placements") or []:
            if p.get("section") not in sections:
                raise ValueError(f"rule {rid}: unknown section {p.get('section')!r}")
            if not isinstance(p.get("text"), str):
                raise ValueError(f"rule {rid}: placement text must be text")
        for s in r.get("settings") or []:
            if not s.get("key") or "value" not in s:
                raise ValueError(f"rule {rid}: a setting needs a key and a value")
            if s.get("step") not in STEPS:
                raise ValueError(f"rule {rid}: setting {s['key']} has unknown step {s.get('step')!r}")
        if not (r.get("placements") or r.get("settings") or r.get("check")):
            raise ValueError(f"rule {rid}: it steers nothing (no text, setting or check)")
        c = r.get("check") or {}
        if c.get("engine") == "measure":
            if c.get("measure") not in MEASURES or c.get("pass") not in PASSES:
                raise ValueError(f"rule {rid}: a measure check needs a known `measure` and `pass`")
            if c.get("pass") != "is_true" and not all(k in (c.get("row") or {}) for k in ("low", "high", "median")):
                raise ValueError(f"rule {rid}: a measure check needs its row (low, high, median)")
        for dim, values in (r.get("kinds") or {}).items():
            if dim not in names:
                raise ValueError(f"rule {rid}: unknown kind {dim!r} (use {', '.join(KIND_DIMS)})")
            bad = [v for v in values or [] if v not in names[dim]]
            if bad:
                raise ValueError(f"rule {rid}: unknown {dim} {bad}")
