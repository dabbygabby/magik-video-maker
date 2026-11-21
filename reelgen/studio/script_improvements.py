"""The Script improvements page: the reel-study playbook reviewed, published and tried on a story (decision 0019).

Files (all under library/.playbook/, beside .tasks, so library scans never see them):
- `draft.json`: the latest export from the experiment and, per item, Claude's suggested mark and reason and the
  creator's switch: `{source, fetched_at, items: [item + mark, reason, marked_by, on, on_by]}`.
- `trials/<id>.json`: one part of a story written with and without the published playbook, with both checked.
Published versions live in rules/playbook/v<N>.json (`reelgen.playbook`).
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import playbook, retention, rulebook
from reelgen.config import ROOT
from reelgen.llm import LLM
from reelgen.studio import library, stories, tasks

Step = Callable[[str], None]
KEEP = ("mark", "reason", "marked_by", "on", "on_by")


def folder() -> Path:
    return library.LIB / ".playbook"


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_draft() -> dict:
    d = _read(folder() / "draft.json")
    return d if isinstance(d, dict) else {"source": None, "fetched_at": None, "items": []}


def save_draft(d: dict) -> None:
    _write(folder() / "draft.json", d)


# ------------------------------------------------------------------------------------------ refresh from the experiment

def refresh(source: Path | None = None) -> dict:
    """Take the experiment's current playbook. Items whose text is unchanged keep their mark and switch; new or
    changed items start unmarked and off."""
    export = playbook.fetch(source)
    old = {i["id"]: i for i in load_draft()["items"]}
    items = []
    for it in export["items"]:
        prev = old.get(it["id"])
        if prev and prev.get("text") == it["text"] and prev.get("target") == it.get("target"):
            items.append({**it, **{k: prev.get(k) for k in KEEP}})
        else:
            items.append({**it, "mark": None, "reason": "", "marked_by": None, "on": False, "on_by": None,
                          "changed": bool(prev)})
    draft = {"source": {k: v for k, v in export.items() if k != "items"}, "fetched_at": stories.now(), "items": items}
    save_draft(draft)
    return draft


def set_item(item_id: str, on: bool | None = None, mark: str | None = None) -> dict:
    """The creator's own switch or mark for one item (never overwritten by a later suggestion)."""
    d = load_draft()
    item = next((i for i in d["items"] if i["id"] == item_id), None)
    if item is None:
        raise KeyError(item_id)
    if mark is not None:
        if mark not in playbook.MARKS:
            raise ValueError(f"mark must be one of {', '.join(playbook.MARKS)}")
        item.update(mark=mark, marked_by="you")
    if on is not None:
        item.update(on=bool(on), on_by="you")
    save_draft(d)
    return d


def publish(note: str = "") -> dict:
    return playbook.publish(load_draft(), note)


# ------------------------------------------------------------------------------------------ Claude's suggested marks

def _neutral(text: str) -> str:
    """A prompt's own text, quoted inside another prompt: its {{placeholders}} would otherwise look unfilled."""
    return re.sub(r"\{\{(\w+)\}\}", r"[\1]", text)


def rules_text() -> str:
    """What ReelGen's scripts already follow: the script prompt's rules, the hooks prompt and the retention rules."""
    script = rulebook.expand((ROOT / "prompts" / "s0_script.md").read_text(encoding="utf-8"))
    m = re.search(r"## How to write it(.*?)(?:Return only the JSON object|\Z)", script, re.S)
    hooks = rulebook.expand((ROOT / "prompts" / "s0_hooks.md").read_text(encoding="utf-8"))
    rules = retention.load_rules()
    ret = "\n".join(f"- {r.get('title', r['id'])}: {r.get('why', '')}" for r in retention.enabled_rules(rules))
    return "\n\n".join(["### From the script prompt", _neutral((m.group(1) if m else script)[:12000]).strip(),
                        "### From the hooks and call-to-action prompt", _neutral(hooks[:8000]).strip(),
                        "### Retention rules (measured on their own reels)", ret])


def _items_text(items: list[dict]) -> str:
    rows = []
    for i in items:
        scope = "" if i.get("applies_to") in ("all", "", None) else f" [for {i['applies_to']} reels]"
        target = f" Target: {i['target']}." if i.get("target") else ""
        rows.append(f"- {i['id']} ({i['kind']}{scope}; {i.get('evidence', '')}) {i['text']}{target}")
    return "## The lessons\n\n" + "\n".join(rows)


def marks_schema(ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False, "required": ["id", "mark", "reason"],
            "properties": {"id": {"type": "string", "enum": ids}, "mark": {"type": "string", "enum": list(playbook.MARKS)},
                           "reason": {"type": "string"}}}
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": item}}}


def _marks_validator(ids: list[str]):
    def validate(data: Any) -> None:
        got = [i.get("id") for i in data.get("items") or []]
        missing = [i for i in ids if i not in got]
        twice = sorted({i for i in got if got.count(i) > 1})
        if missing or twice:
            raise ValueError("Give exactly one mark per lesson"
                             + (f"; missing: {', '.join(missing[:20])}" if missing else "")
                             + (f"; twice: {', '.join(twice)}" if twice else ""))
        empty = [i["id"] for i in data["items"] if not str(i.get("reason") or "").strip()]
        if empty:
            raise ValueError("Every mark needs a reason: " + ", ".join(empty[:20]))
    return validate


def start_marks() -> tasks.Task:
    if not load_draft()["items"]:
        refresh()
    return tasks.create("playbook_marks", "Suggesting which playbook items fit our scripts", {})


def run_marks(task: dict, cfg: dict, step: Step) -> dict:
    """Claude marks every item; items the creator marked keep their mark, switches the creator set stay."""
    d = load_draft()
    if not d["items"]:
        d = refresh()
    ids = [i["id"] for i in d["items"]]
    step(f"Reading {len(ids)} items against our script rules")
    data = LLM(cfg, folder() / "llm").ask(
        "studio_playbook_marks",
        {"rules": rules_text(), "items": _items_text(d["items"]), "reels": str((d["source"] or {}).get("reels", "?")),
         "part_seconds": str(cfg.get("part_seconds", 40))},
        schema=marks_schema(ids), model=cfg.get("model_script", cfg.get("model_compose", cfg["model_default"])),
        effort="medium", max_tokens=24000, validate=_marks_validator(ids), retries=2)
    got = {i["id"]: i for i in data["items"]}
    d = load_draft()          # the creator may have switched something while Claude read
    for it in d["items"]:
        g = got.get(it["id"])
        if not g:
            continue
        if it.get("marked_by") != "you":
            it.update(mark=g["mark"], reason=g["reason"].strip(), marked_by="claude")
        elif not it.get("reason"):
            it["reason"] = g["reason"].strip()
        if it.get("on_by") != "you":
            it.update(on=it["mark"] == "fits", on_by="claude")
        it.pop("changed", None)
    d["marked_at"] = stories.now()
    save_draft(d)
    return {"kind": "playbook", "id": "marks"}


# ------------------------------------------------------------------------------------------ try it on a story

def start_trial(story_id: str, part: int = 1) -> tasks.Task:
    if not playbook.published():
        raise ValueError("Publish a playbook version first")
    raw = stories.load_raw(story_id)
    if not (stories.story_dir(story_id) / "bible.json").exists():
        raise ValueError("The story needs its bible first")
    return tasks.create("playbook_trial", f"Trying the playbook on {raw.get('title') or story_id}",
                        {"story": story_id, "part": int(part)})


def _checked(part: dict, cfg: dict, language: str, pub: dict) -> dict:
    lines, dur = retention.estimate_timing(part, cfg)
    rules = retention.load_rules()
    own = retention.check_part(rules, lines, dur)
    return {"part": part, "duration": round(dur, 2), "checks": own, "playbook_checks": playbook.checks(lines, dur, language, pub)}


def run_trial(task: dict, cfg: dict, step: Step) -> dict:
    from reelgen.scriptgen import draft_script
    p = task["params"]
    story_id = p["story"]
    raw = stories.load_raw(story_id)
    language = raw.get("language") or "hinglish"
    transcript = stories.abs_path(raw["source"]["transcript"])
    bible = stories.story_dir(story_id) / "bible.json"
    pub = playbook.published()
    out = folder() / "trials"
    llm_dir = out / task["id"] / "llm"
    step("Writing the part with and without the playbook")

    def one(use: bool) -> dict:
        data = draft_script(transcript, bible, cfg, 1, llm_dir / ("with" if use else "without"),
                            language=language, use_playbook=use)
        return _checked(data["parts"][0], cfg, language, pub)
    with ThreadPoolExecutor(2) as pool:
        with_book, without = pool.map(one, (True, False))
    trial = {"id": task["id"], "story": story_id, "title": raw.get("title") or story_id, "part": p["part"],
             "language": language, "playbook_version": pub["version"], "created_at": stories.now(),
             "with_playbook": with_book, "without_playbook": without}
    _write(out / f"{task['id']}.json", trial)
    return {"kind": "playbook", "id": task["id"]}


def trials() -> list[dict]:
    out = []
    for f in (folder() / "trials").glob("*.json"):
        t = _read(f)
        if isinstance(t, dict):
            out.append({k: t.get(k) for k in ("id", "story", "title", "part", "language", "playbook_version",
                                              "created_at")})
    return sorted(out, key=lambda t: t["created_at"] or "", reverse=True)


def trial(trial_id: str) -> dict:
    t = _read(folder() / "trials" / f"{trial_id}.json")
    if not isinstance(t, dict):
        raise KeyError(trial_id)
    return t


# ------------------------------------------------------------------------------------------ the page

def view() -> dict:
    d = load_draft()
    counts = {m: sum(1 for i in d["items"] if i.get("mark") == m) for m in playbook.MARKS}
    running = next((t for t in tasks.list_tasks(limit=30)
                    if t.action in ("playbook_marks", "playbook_trial") and t.status in ("queued", "running")), None)
    return {"source": d.get("source"), "fetched_at": d.get("fetched_at"), "marked_at": d.get("marked_at"),
            "items": d["items"], "counts": {**counts, "unmarked": sum(1 for i in d["items"] if not i.get("mark")),
                                            "on": sum(1 for i in d["items"] if i.get("on"))},
            "versions": playbook.versions(), "current": (playbook.versions() or [{}])[0].get("version"),
            "running": running.model_dump() if running else None, "trials": trials()}
