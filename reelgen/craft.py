"""A teacher's methods (docs/kallaway-methods.md): rulebook rules of source `advice`, ids `craft.<area>-<name>`.

They reach the writers like any rule, through `{{rules:<prompt>.craft}}` slots whose header ranks them last: the
creator's rules, the copied reel's analysis and our own numbers win where they disagree. The analysts grade them as
`K:<rule id>` items next to the reel's checklist; a `K:` item never lowers the score, so it can't fail a draft alone,
but its fix may be one of the grader's three. `craft_on: false` (config, or a story's `settings`) switches every one of
them off for that story (`rulebook.advice_on`)."""
from __future__ import annotations

import re

from reelgen import rulebook

# the area in a rule id (craft.<area>-<name>) -> the analyst that grades it
AREA_ANALYST = {"hook": "hook", "story": "script", "script": "script", "ending": "cta", "cta": "cta",
                "picture": "composition", "cast": "composition", "sound": "composition"}

GRADE_HEAD = ("## Methods from a teacher of short-form video (graded last)\n\n"
              "Grade each method below that this draft can carry as a `K:` check (id `K:<rule id>`, e.g. "
              "`K:craft.hook-triple`), `pass` true or false with a one-line note. They rank **below** the winning reel "
              "and the pooled lessons: where the reel's checklist or its must-keep list does otherwise, the reel is "
              "right and the method passes. Leave `K:` checks out of the score. A failed one may give one of your "
              "fixes, after the reel's own, and never one that undoes what the reel must keep.\n\n")


def on(cfg: dict | None) -> bool:
    return rulebook.advice_on(cfg)


def analyst_of(rule_id: str) -> str | None:
    """The analyst kind that grades a craft rule (None for any other rule)."""
    m = re.match(r"^craft\.([a-z]+)-", rule_id or "")
    return AREA_ANALYST.get(m.group(1)) if m else None


def _book(cfg: dict | None) -> dict | None:
    book = (cfg or {}).get("rulebook")
    if book is not None:
        return book
    try:
        return rulebook.current()
    except FileNotFoundError:
        return None


def rules_for(kind: str, cfg: dict | None) -> list[dict]:
    """The craft rules in force for this story that the `kind` analyst grades (hook | script | cta | composition)."""
    book = _book(cfg)
    if not book or not on(cfg):
        return []
    return [r for r in rulebook.active(book, (cfg or {}).get("reel_kind"), cfg)
            if r.get("source") == rulebook.ADVICE and analyst_of(r["id"]) == kind]


def _plain(text: str) -> str:
    """A placement's text as one grading line: no bullet, no bold, one line."""
    t = re.sub(r"^\s*-\s*", "", text or "")
    return " ".join(t.replace("**", "").split())


_VAR = re.compile(r"\{\{([a-z_]+)\}\}")


def grading_text(r: dict, language: str | None = None) -> str:
    """What a grader checks for one rule: its writer placement (the first `.craft` one), else its first placement.
    A placeholder the writer's prompt fills ({{turn_words}}) is filled here from the story's language, so the grading
    prompt never carries one it can't fill."""
    from reelgen import language as lang
    pl = r.get("placements") or []
    pick = next((p for p in pl if str(p.get("section", "")).endswith(".craft")), pl[0] if pl else None)
    if not pick:
        return r.get("title", "")
    words = lang.prompt_vars(language)
    return _plain(_VAR.sub(lambda m: str(words.get(m.group(1), m.group(1).replace("_", " "))), pick["text"]))


def ids(kind: str, cfg: dict | None) -> set[str]:
    return {f"K:{r['id']}" for r in rules_for(kind, cfg)}


def grader_text(kind: str, cfg: dict | None) -> str:
    """The `{{craft}}` block of the analyst_grade prompt for this analyst ("" when none is in force)."""
    rs = rules_for(kind, cfg)
    if not rs:
        return ""
    language = ((cfg or {}).get("reel_kind") or {}).get("language")
    return GRADE_HEAD + "\n".join(f"- `K:{r['id']}` {grading_text(r, language)}" for r in rs) + "\n\n"
