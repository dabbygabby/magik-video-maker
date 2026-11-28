"""The outline step (brief sources only): Claude writes three alternative angles on the brief, the creator picks one
(and may edit it), and the script is written from it. A transcript source has no outline (the step is skipped).

Output: `work/<story>/outline.json` {angles, chosen, edited, recommended, why}.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from reelgen.llm import LLM
from reelgen.studio import stories
from reelgen.studio.schemas import OutlineAngle, OutlineChoice, StoryOutline

Step = Callable[[str], None]

FILE = "outline.json"
ANGLE_FIELDS = ("title", "logline", "who", "want", "what_goes_wrong", "payoff", "ending")
_STR = {"type": "string"}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["angles", "recommended", "why"],
    "properties": {
        "angles": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": [*ANGLE_FIELDS, "turns"],
            "properties": {**{k: _STR for k in ANGLE_FIELDS}, "turns": {"type": "array", "items": _STR}}}},
        "recommended": {"type": "integer"}, "why": _STR,
    },
}


def _validate(data: Any) -> None:
    angles = (data or {}).get("angles") or []
    if len(angles) != 3:
        raise ValueError(f"write exactly 3 angles, got {len(angles)}")
    for i, a in enumerate(angles):
        for k in ANGLE_FIELDS:
            if not str(a.get(k) or "").strip():
                raise ValueError(f"angle {i} has an empty {k}")
        if not 2 <= len(a.get("turns") or []) <= 4:
            raise ValueError(f"angle {i} needs 2 to 4 turns")
    if data.get("recommended") not in (0, 1, 2):
        raise ValueError("recommended must be 0, 1 or 2")


def _path(story_id: str) -> Path:
    return stories.story_dir(story_id) / FILE


def _length(cfg: dict) -> str:
    if cfg.get("length_auto") and not cfg.get("length_s"):
        return (f"as long as the story needs ({cfg.get('length_auto_min_s', 20)}-{cfg.get('length_auto_max_s', 120)} "
                "seconds; the writer decides)")
    return f"{cfg.get('length_s') or cfg.get('part_seconds') or 40} seconds"


def run_outline(raw: dict[str, Any], cfg: dict, note: str | None, item: dict | None, step_cb: Step) -> None:
    story_id = raw["id"]
    brief = (raw.get("source") or {}).get("brief")
    if not brief:
        raise ValueError("This story starts from a transcript, so it has no outline")
    bible = stories.read_json(stories.abs_path(raw["bible"])) or {}
    story = bible.get("story") or {}
    old = stories.read_json(_path(story_id)) if note else None
    chars = [{"id": c.get("id"), "name": c.get("name"), "role": c.get("role"), "look": (c.get("look") or "")[:160]}
             for c in bible.get("characters") or []]
    sets = [{"id": s.get("id"), "name": s.get("name"), "description": (s.get("description") or "")[:160]}
            for s in bible.get("settings") or []]
    kind = stories.reel_kind(raw)
    step_cb("Asking Claude")
    data = LLM(cfg, stories.story_dir(story_id) / "llm").ask(
        "studio_story_outline",
        {"brief": brief, "characters": chars, "settings": sets, "genre": story.get("genre", ""),
         "mood": story.get("mood", ""), "kind": f"{kind['format']} ({kind['production']})",
         "language": kind["language"], "length": _length(cfg)},
        schema=SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("outline_effort", "medium"),
        max_tokens=6000, validate=_validate, retries=2, note=note,
        previous=({"angles": old.get("angles")} if isinstance(old, dict) and old.get("angles") else None))
    rec = data["recommended"]
    stories.write_json(_path(story_id), {"angles": data["angles"], "chosen": rec, "edited": None,
                                         "recommended": rec, "why": data.get("why", "")})


def _read(story_id: str) -> dict[str, Any]:
    stories.load_raw(story_id)
    data = stories.read_json(_path(story_id))
    if not isinstance(data, dict) or not data.get("angles"):
        raise KeyError(f"{story_id} has no outline yet")
    return data


def _view(data: dict[str, Any]) -> StoryOutline:
    return StoryOutline(angles=[OutlineAngle(**a) for a in data["angles"]], chosen=int(data.get("chosen") or 0),
                        edited=data.get("edited"), recommended=int(data.get("recommended") or 0),
                        why=data.get("why", ""))


def get_outline(story_id: str) -> StoryOutline:
    return _view(_read(story_id))


def choose(story_id: str, req: OutlineChoice) -> StoryOutline:
    """Save the creator's pick (and edit of it). When the script was already written from another outline, the script
    and everything after it are marked out of date."""
    data = _read(story_id)
    if not 0 <= req.chosen < len(data["angles"]):
        raise ValueError(f"There is no angle {req.chosen}")
    edited = (req.edited or "").strip() or None
    changed = req.chosen != data.get("chosen") or edited != data.get("edited")
    data.update(chosen=req.chosen, edited=edited)
    stories.write_json(_path(story_id), data)
    if changed:
        def stale(raw: dict[str, Any]) -> bool | None:
            if raw["steps"]["script"]["status"] == "not_started":
                return False
            stories.mark_stale(raw, [s for s in stories.STEPS[stories.STEPS.index("script"):]])
            return None
        stories.update_raw(story_id, stale)
    return _view(data)


def angle_text(angle: dict[str, Any]) -> str:
    turns = "; ".join(angle.get("turns") or [])
    return (f"{angle.get('title', '')}: {angle.get('logline', '')}\n"
            f"Who: {angle.get('who', '')}\nWant: {angle.get('want', '')}\n"
            f"What goes wrong: {angle.get('what_goes_wrong', '')}\nTurns: {turns}\n"
            f"Payoff: {angle.get('payoff', '')}\nEnding: {angle.get('ending', '')}")


def outline_text(story_id: str) -> str | None:
    """The chosen angle (or the creator's edited version) as plain prose for the script writer; None when the story
    has no outline (a transcript source)."""
    data = stories.read_json(_path(story_id))
    if not isinstance(data, dict) or not data.get("angles"):
        return None
    if (data.get("edited") or "").strip():
        return data["edited"].strip()
    i = int(data.get("chosen") or 0)
    return angle_text(data["angles"][i if 0 <= i < len(data["angles"]) else 0])
