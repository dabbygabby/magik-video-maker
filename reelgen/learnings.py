"""The learnings pool (docs/analysts.md, "The pool"): lessons from analysed reels, merged per genre.

`library/learnings/<genre>.json` holds generic lessons, each with the reels that showed it, a strength that grows with
evidence, and the creator's edits. The writer and graders get the strongest ones of each kind."""
from __future__ import annotations

import fcntl
import json
import math
import os
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable

from reelgen.config import ROOT as REPO
from reelgen.llm import LLM

KINDS = ("hook", "script", "cta", "composition")
KIND_TITLES = {"hook": "Hook", "script": "Script", "cta": "Ending and ask", "composition": "Picture and sound"}
ROOT = REPO / "library" / "learnings"
OPS = ("reinforce", "add", "clash")

MERGE_SCHEMA = {
    "type": "object",
    "properties": {"ops": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": list(OPS)},
            "kind": {"type": "string", "enum": list(KINDS)},
            "new": {"type": "integer"},
            "id": {"type": "string"},
            "text": {"type": "string"},
            "how": {"type": "string"},
            "depends_on": {"type": "string"},
        },
        "required": ["op", "kind", "new", "id", "text", "how", "depends_on"],
        "additionalProperties": False,
    }}},
    "required": ["ops"],
    "additionalProperties": False,
}


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ store


def path(genre: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", genre or ""):
        raise KeyError(genre)
    return ROOT / f"{genre}.json"


def load(genre: str) -> dict:
    try:
        data = json.loads(path(genre).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.setdefault("genre", genre)
    data.setdefault("updated_at", None)
    data.setdefault("subjects", [])
    data.setdefault("lessons", [])
    return data


def save(genre: str, data: dict) -> None:
    p = path(genre)
    p.parent.mkdir(parents=True, exist_ok=True)
    data["genre"] = genre
    data["updated_at"] = _stamp()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ------------------------------------------------------------------------------------------------ numbers and text


def strength(lesson: dict) -> float:
    total = 0.0
    for ev in lesson.get("evidence") or []:
        total += 1 + math.log10(max(1.0, float(ev.get("x_usual") or 1)))
    for res in lesson.get("results") or []:
        total += 0.5 if res.get("held") else -0.5
    return round(total, 2)


def _reels(lesson: dict) -> int:
    return len({e.get("subject") for e in lesson.get("evidence") or []})


def next_id(data: dict, kind: str) -> str:
    top = 0
    for les in data.get("lessons", []):
        m = re.fullmatch(rf"{re.escape(kind)}-(\d+)", les.get("id", ""))
        if m:
            top = max(top, int(m.group(1)))
    return f"{kind}-{top + 1:03d}"


def _active(data: dict, kind: str | None = None) -> list[dict]:
    return [l for l in data.get("lessons", [])
            if l.get("status", "active") != "retired" and (kind is None or l.get("kind") == kind)]


def existing_text(data: dict) -> str:
    rows = []
    for l in _active(data):
        row = (f"{l['id']} | {l['kind']} | strength {l.get('strength', strength(l)):.2f} | "
               f"seen in {_reels(l)} reels | {l['text']}")
        if l.get("how"):
            row += f" | how: {l['how']}"
        if l.get("depends_on"):
            row += f" | depends on: {l['depends_on']}"
        rows.append(row)
    return "\n".join(rows) or "(none yet)"


def _lessons_of(analyses: dict, kind: str) -> list[dict]:
    return list(((analyses or {}).get(kind) or {}).get("lessons") or [])


def new_text(analyses: dict) -> str:
    rows = []
    for kind in KINDS:
        for i, les in enumerate(_lessons_of(analyses, kind), 1):
            rows.append(f"{kind} #{i}: {les.get('text', '')} — evidence: {les.get('evidence', '')}")
    return "\n".join(rows) or "(none)"


# ------------------------------------------------------------------------------------------------ merge


def validate_ops(ops: list, analyses: dict, data: dict) -> None:
    by_id = {l["id"]: l for l in data.get("lessons", [])}
    wanted = {(k, i) for k in KINDS for i in range(1, len(_lessons_of(analyses, k)) + 1)}
    seen: set = set()
    for op in ops or []:
        key = (op.get("kind"), op.get("new"))
        if key not in wanted:
            raise ValueError(f"op points at {op.get('kind')} #{op.get('new')}, which is not a new lesson")
        if key in seen:
            raise ValueError(f"two ops for {key[0]} #{key[1]}: give each new lesson exactly one")
        seen.add(key)
        kind = op["op"]
        if kind not in OPS:
            raise ValueError(f"unknown op '{kind}'")
        if kind in ("reinforce", "clash"):
            les = by_id.get(op.get("id"))
            if les is None:
                raise ValueError(f"{kind} for {key[0]} #{key[1]} names unknown lesson id '{op.get('id')}'")
            if les.get("status") == "retired":
                raise ValueError(f"lesson {les['id']} is retired; it cannot be {kind}d")
            if les["kind"] != key[0]:
                raise ValueError(f"lesson {les['id']} is a {les['kind']} lesson, not {key[0]}")
        if kind in ("add", "clash") and not (op.get("text") or "").strip():
            raise ValueError(f"{kind} for {key[0]} #{key[1]} needs a non-empty text")
        if kind == "clash" and not (op.get("depends_on") or "").strip():
            raise ValueError(f"clash for {key[0]} #{key[1]} needs depends_on (when each holds)")
    missing = sorted(wanted - seen)
    if missing:
        raise ValueError("no op for " + ", ".join(f"{k} #{i}" for k, i in missing))


def _evidence(subject: str, channel: str | None, info: dict | None, where: str) -> dict:
    info = info or {}
    return {"subject": subject, "channel": channel, "views": info.get("views"),
            "x_usual": info.get("x_usual"), "where": where, "added_at": _stamp()}


def _new_lesson(data: dict, kind: str, text: str, how: str, ev: dict, depends_on: str = "") -> dict:
    les = {"id": next_id(data, kind), "kind": kind, "text": text, "how": how, "evidence": [ev], "strength": 0.0,
           "depends_on": depends_on, "status": "active",
           "creator": {"edited": False, "pinned": False, "note": ""}, "results": [], "clashes_with": []}
    les["strength"] = strength(les)
    data["lessons"].append(les)
    return les


@contextmanager
def _locked(genre: str):
    """One merge of a genre at a time: a merge reads the pool, asks Claude, then writes it back, so two at once (two
    templates added side by side) would each write over the other's lessons."""
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / f".{genre}.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def merge(genre: str, subject: str, analyses: dict, cfg: dict, channel: str | None = None, info: dict | None = None,
          log_dir=None, step: Callable[[str], None] = print, force: bool = False) -> dict:
    with _locked(genre):
        return _merge(genre, subject, analyses, cfg, channel, info, log_dir, step, force)


def _merge(genre: str, subject: str, analyses: dict, cfg: dict, channel: str | None, info: dict | None,
           log_dir, step: Callable[[str], None], force: bool) -> dict:
    data = load(genre)
    if any(s.get("subject") == subject for s in data["subjects"]) and not force:
        return {"skipped": True}
    counts = {"reinforced": 0, "added": 0, "clashed": 0}
    if not any(_lessons_of(analyses, k) for k in KINDS):
        return counts
    if not data["lessons"]:
        ops = [{"op": "add", "kind": k, "new": i, "id": "", "text": les.get("text", ""), "how": "", "depends_on": ""}
               for k in KINDS for i, les in enumerate(_lessons_of(analyses, k), 1)]
    else:
        parts = [f"subject {subject}"]
        if channel:
            parts.append(f"channel {channel}")
        info_ = info or {}
        if info_.get("views") is not None:
            parts.append(f"{info_['views']} views")
        if info_.get("x_usual") is not None:
            parts.append(f"{info_['x_usual']}x usual")
        step(f"learnings: merging {subject} into the {genre} pool")
        res = LLM(cfg, log_dir or ROOT / "llm").ask(
            "learnings_merge",
            {"genre": genre, "reel": ", ".join(parts), "existing": existing_text(data), "new": new_text(analyses)},
            schema=MERGE_SCHEMA, model=cfg.get("learnings_model") or cfg["model_default"], effort="medium",
            max_tokens=12000, validate=lambda d: validate_ops(d["ops"], analyses, data), retries=2)
        ops = res["ops"]
    by_id = {l["id"]: l for l in data["lessons"]}
    for op in ops:
        new = _lessons_of(analyses, op["kind"])[op["new"] - 1]
        ev = _evidence(subject, channel, info, new.get("evidence", ""))
        if op["op"] == "reinforce":
            les = by_id[op["id"]]
            if not any(e.get("subject") == subject for e in les["evidence"]):
                les["evidence"].append(ev)
            counts["reinforced"] += 1
        else:
            clash = op["op"] == "clash"
            les = _new_lesson(data, op["kind"], op["text"], op.get("how", ""), ev,
                              op.get("depends_on", "") if clash else "")
            if clash:
                old = by_id[op["id"]]
                les["clashes_with"].append(old["id"])
                old.setdefault("clashes_with", []).append(les["id"])
            counts["clashed" if clash else "added"] += 1
    for les in data["lessons"]:
        les["strength"] = strength(les)
    if not any(s.get("subject") == subject for s in data["subjects"]):
        data["subjects"].append({"subject": subject, "channel": channel, "merged_at": _stamp()})
    save(genre, data)
    return counts


# ------------------------------------------------------------------------------------------------ reading


def top(data: dict, kind: str, channel: str | None = None, n: int = 6) -> list[dict]:
    def key(l):
        has = bool(channel) and any(e.get("channel") == channel for e in l.get("evidence") or [])
        return (not l.get("creator", {}).get("pinned"), not has, -strength(l))
    return sorted(_active(data, kind), key=key)[:n]


def _line(l: dict, tag: str) -> str:
    out = f"- [{tag}] {l['text']}"
    if l.get("how"):
        out += f" How: {l['how']}."
    out += f" (seen in {_reels(l)} reels, strength {strength(l):.2f})"
    if l.get("depends_on"):
        out += f"\n  Depends: {l['depends_on']}"
    return out


def for_writer(genre: str, channel: str | None = None, cfg: dict | None = None) -> str:
    n = (cfg or {}).get("learnings_per_kind", 6)
    data = load(genre)
    out = []
    for kind in KINDS:
        rows = top(data, kind, channel, n)
        if rows:
            out.append(f"### {KIND_TITLES[kind]}\n" + "\n".join(_line(l, l["id"]) for l in rows))
    return "\n\n".join(out) or "(no lessons pooled yet for this genre)"


def for_grader(genre: str, kind: str, channel: str | None = None, cfg: dict | None = None) -> str:
    n = (cfg or {}).get("learnings_per_kind", 6)
    rows = top(load(genre), kind, channel, n)
    return "\n".join(_line(l, "L:" + l["id"]) for l in rows) or "(no pooled lessons yet)"


# ------------------------------------------------------------------------------------------------ creator and results


def edit(genre: str, lid: str, *, text=None, how=None, pinned=None, status=None, note=None) -> dict:
    if status is not None and status not in ("active", "retired"):
        raise ValueError("status must be 'active' or 'retired'")
    data = load(genre)
    les = next((l for l in data["lessons"] if l["id"] == lid), None)
    if les is None:
        raise KeyError(lid)
    cr = les.setdefault("creator", {"edited": False, "pinned": False, "note": ""})
    if text is not None:
        les["text"] = text
        cr["edited"] = True
    if how is not None:
        les["how"] = how
        cr["edited"] = True
    if pinned is not None:
        cr["pinned"] = bool(pinned)
    if status is not None:
        les["status"] = status
    if note is not None:
        cr["note"] = note
    save(genre, data)
    return les


def record_result(genre: str, lesson_ids, story: str, held: bool, note: str = "") -> None:
    data = load(genre)
    ids = set(lesson_ids)
    for les in data["lessons"]:
        if les["id"] in ids:
            les.setdefault("results", []).append({"story": story, "held": bool(held), "note": note, "at": _stamp()})
            les["strength"] = strength(les)
    save(genre, data)


def show(genre: str, kind: str | None = None) -> str:
    data = load(genre)
    rows = []
    for l in data["lessons"]:
        if kind and l["kind"] != kind:
            continue
        marks = ""
        if l.get("creator", {}).get("pinned"):
            marks += " [pinned]"
        if l.get("status") == "retired":
            marks += " [retired]"
        row = f"{l['id']}{marks} | strength {strength(l):.2f} | {len(l.get('evidence') or [])} evidence | {l['text']}"
        if l.get("depends_on"):
            row += f" | depends on: {l['depends_on']}"
        rows.append(row)
    return "\n".join(rows) or f"(no lessons for {genre})"
