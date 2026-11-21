"""The rulebook: every rule a step follows, in one place (decision 0022).

A rule steers one or more steps in up to three ways:
- **instruction**: text placed in a step's prompt. A prompt holds `{{rules:<section>}}` slots; `expand` fills each slot
  with the active rules placed in that section, in order, joined by the section's joiner (so a published rulebook
  renders the prompt exactly as it was written before the rules moved here).
- **setting**: a number or switch the code reads from the config (`settings`, merged into the config by
  `reelgen.config.load_config`), e.g. the word budget, the part length, the voice speed.
- **check**: a measured test of a finished step (`check.engine`: `retention` today; see `retention`).

Each rule records where it came from (`source`), its evidence, the kinds of reel it applies to (`kinds`, empty =
every kind) and its history. The studio's Rules page edits `draft.json`; publishing freezes the draft as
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
SOURCES = ("creator", "channel_data", "research", "reel_study")
STEPS = ("script", "hooks", "retention", "storyboard", "voices", "sound", "animation")
STATUSES = ("active", "retired")
SLOT = re.compile(r"\{\{rules:([A-Za-z0-9_.\-]+)\}\}")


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

def active(book: dict) -> list[dict]:
    return [r for r in book.get("rules") or [] if r.get("status", "active") == "active"]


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


def section_text(book: dict, section: str) -> str:
    sections = book.get("sections") or {}
    if section not in sections:
        raise KeyError(f"no rulebook section {section!r}")
    placed = sorted(((p.get("order", 0), r["id"], p["text"]) for r in active(book)
                     for p in r.get("placements") or [] if p["section"] == section))
    return sections[section].get("joiner", "\n").join(t for _, _, t in placed)


def expand(text: str, book: dict | None = None) -> str:
    """Fill every `{{rules:<section>}}` slot of a prompt with that section's active rules."""
    if "{{rules:" not in text:
        return text
    book = book if book is not None else current()
    return SLOT.sub(lambda m: section_text(book, m.group(1)), text)


def step_prompts(step: str, book: dict) -> list[tuple[str, str]]:
    """(prompt name, its text filled with `book`'s rules) for every prompt with a section of `step`; the prompt's
    own {{variables}} stay as they are."""
    names = sorted({s["prompt"] for s in (book.get("sections") or {}).values() if s["step"] == step})
    return [(n, expand((ROOT / "prompts" / f"{n}.md").read_text(encoding="utf-8"), book)) for n in names]


def settings(book: dict | None = None) -> dict[str, Any]:
    """{config key: value} of every active rule's settings (merged into the config by `load_config`)."""
    book = book if book is not None else current()
    return {s["key"]: s["value"] for r in active(book) for s in r.get("settings") or []}


def retention(book: dict | None = None) -> dict:
    """The retention rules in the shape `reelgen.retention` reads (the former rules/retention.json): the group's
    version, source, summary, labels and history, and each active rule with a retention check."""
    book = book if book is not None else current()
    group = copy.deepcopy((book.get("groups") or {}).get("retention") or {})
    rules = []
    for r in active(book):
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
