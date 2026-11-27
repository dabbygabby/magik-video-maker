"""The sounds a story's family already chose (stories joined by `cast_from`, directly or through a world).

Stories that share a cast keep returning to the same places, so a scene's room tone can come from what an earlier
story of the family used for the same place in a scene that reads alike, with no search, and the music bed from the nearest family story that
has one (a world has no sound plan of its own). Sound effects belong to their lines and are always searched.
A story with no family (no `cast_from`, nothing earlier made from the same cast) gets nothing here.
"""
from __future__ import annotations

import re
from typing import Any

from reelgen.studio import stories

PLAN_FILE = "sound_plan.json"
WORD = re.compile(r"[a-z0-9']+")
FILLER = {"a", "an", "the", "of", "in", "on", "at", "to", "and", "with", "now", "then", "far", "off", "faint", "soft",
          "low", "quiet", "light", "back", "same", "like", "it", "its", "is", "outside", "inside", "away"}


def _all_stories() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in stories.WORK.glob("*/story.json"):
        raw = stories.read_json(path)
        if isinstance(raw, dict) and raw.get("id"):
            out[raw["id"]] = raw
    return out


def family(raw: dict[str, Any]) -> list[str]:
    """The other stories of this story's family, nearest first: the stories its cast comes from (parent first), then
    the others joined to them by `cast_from` that were made before this one, newest first."""
    everyone = _all_stories()
    everyone[raw["id"]] = raw
    ancestors: list[str] = []
    cur = raw.get("cast_from")
    while cur and cur not in ancestors and cur != raw["id"]:
        ancestors.append(cur)
        cur = (everyone.get(cur) or {}).get("cast_from")
    if not ancestors:
        return []
    children: dict[str, list[str]] = {}
    for sid, r in everyone.items():
        if r.get("cast_from"):
            children.setdefault(r["cast_from"], []).append(sid)
    seen = {raw["id"], *ancestors}
    todo, others = list(ancestors), []
    while todo:
        sid = todo.pop()
        for nxt in [*children.get(sid, []), *([everyone[sid]["cast_from"]] if (everyone.get(sid) or {}).get("cast_from") else [])]:
            if nxt not in seen:
                seen.add(nxt)
                others.append(nxt)
                todo.append(nxt)
    mine = str(raw.get("created_at") or "")
    earlier = [s for s in others if s in everyone and (not mine or str(everyone[s].get("created_at") or "") < mine)]
    earlier.sort(key=lambda s: str(everyone[s].get("created_at") or ""), reverse=True)
    return ancestors + earlier


def _plan(story_id: str) -> dict[str, Any] | None:
    plan = stories.read_json(stories.story_dir(story_id) / PLAN_FILE)
    return plan if isinstance(plan, dict) else None


def chosen(slot: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(slot, dict) or slot.get("chosen") is None:
        return None
    return next((c for c in slot.get("candidates") or [] if c.get("freesound_id") == slot["chosen"]), None)


def bed(members: list[str]) -> tuple[str, dict[str, Any]] | None:
    """(story id, the chosen bed as the plan stores a candidate) of the nearest family story that has one."""
    for sid in members:
        c = chosen((_plan(sid) or {}).get("music"))
        if c:
            return sid, c
    return None


def room_tones(members: list[str]) -> dict[str, list[dict[str, Any]]]:
    """place -> the room tones the family chose there, nearest story first: {story, scene, query, slot}."""
    out: dict[str, list[dict[str, Any]]] = {}
    for sid in members:
        plan = _plan(sid)
        script = stories.read_json(stories.story_dir(sid) / "script.json")
        if not plan or not isinstance(script, dict):
            continue
        place = {sc.get("id"): sc.get("place") for p in script.get("parts") or [] for sc in p.get("scenes") or []}
        for pp in (plan.get("parts") or {}).values():
            for slot in pp.get("slots") or []:
                where = place.get(slot.get("scene"))
                if slot.get("role") == "ambience" and where and chosen(slot):
                    out.setdefault(where, []).append({"story": sid, "scene": slot["scene"],
                                                      "query": slot.get("query") or "", "slot": slot})
    return out


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if w not in FILLER}


def tone_for(place: str | None, desc: str, min_dur: float, tones: dict[str, list[dict[str, Any]]],
             least: float = 0.5) -> dict[str, Any] | None:
    """The family's room tone for this place that reads like this scene's and is long enough: at least `least` of the
    scene's own words (fillers left out) are in the earlier scene's description; the largest share wins, the nearest
    story on a tie. None otherwise: a place sounds different at dawn and at midnight, so the place alone is not
    enough, and the scene is searched as before."""
    mine = _words(desc)
    if not mine:
        return None
    best, best_score = None, 0.0
    for t in tones.get(place or "", []):
        c = chosen(t["slot"])
        if not c or float(c.get("duration") or 0) < min_dur:
            continue
        score = len(mine & _words(t["query"])) / len(mine)
        if score >= least and score > best_score:
            best, best_score = t, score
    return best
