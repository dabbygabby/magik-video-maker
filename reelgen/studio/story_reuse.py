"""A story that starts from an earlier story's cast and sets (decision 0025): the characters and places come back,
drawings and all, so a recurring teacher or family looks the same in every reel.

- New story records `cast_from` (same look, the earlier cast drawn: `stories._check_cast_from`).
- The writers' room's takes are told who and where (`cast_text`), so every take is written for them.
- The story bible step copies the earlier bible and its pictures (characters, sets, props) into this story's design
  folder, then one call rewrites only what belonged to the earlier story: the story block, each character's role and
  acting notes in this story, and each place's description, lighting, layers and camera angles (`reuse_bible`). The
  looks, outfits, palettes and drawings never change; a place the story doesn't need is left out.
- Cast drawings exist, so the cast step skips them; the kit keeps a drawn set angle or prop unless its brief changed
  (`story_design.run_kit`)."""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from reelgen.llm import LLM
from reelgen.studio import stories

PICTURE_DIRS = ("characters", "sets", "props")
CHAR_TEXT = ("role", "acting_notes")
SET_TEXT = ("name", "description", "lighting")
SET_LISTS = ("background", "midground", "foreground")

_S = {"type": "string"}
_SL = {"type": "array", "items": _S}


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


SCHEMA = _obj({
    "story": _obj({k: _S for k in ("title", "logline", "genre", "mood", "part_summary")}),
    "characters": {"type": "array", "items": _obj({"id": _S, **{k: _S for k in CHAR_TEXT}})},
    "settings": {"type": "array", "items": _obj({
        "id": _S, "keep": {"type": "boolean"}, **{k: _S for k in SET_TEXT}, **{k: _SL for k in SET_LISTS},
        "angles": {"type": "array", "items": _obj({"name": _S, "description": _S})}})},
})


def source(raw: dict[str, Any]) -> tuple[dict[str, Any], Path] | None:
    """The earlier story's bible and its folder, when this story starts from one."""
    sid = raw.get("cast_from")
    if not sid:
        return None
    src = stories.load_raw(sid)
    path = stories.abs_path(src["bible"])
    bible = stories.read_json(path)
    if not isinstance(bible, dict) or not bible.get("characters"):
        raise ValueError(f"{sid} has no story bible to take the cast from")
    return bible, path.parent


def cast_text(raw: dict[str, Any]) -> str:
    """Who and where, for the takes: '' when the story makes its own cast."""
    found = source(raw)
    if not found:
        return ""
    bible, _ = found
    title = (bible.get("story") or {}).get("title") or raw["cast_from"]
    chars = "\n".join(f"- {c.get('name') or c['id']} ({c.get('age', '')}): {str(c.get('role', '')).rstrip('.')}. "
                      f"Personality: {c.get('personality', '')}" for c in bible["characters"])
    places = "\n".join(f"- {s.get('name') or s['id']}: {s.get('description', '')}" for s in bible.get("settings") or [])
    return (f"These characters and places come back from an earlier reel (\"{title}\") and are already drawn. Tell "
            "the story with them: any of them may sit a take out, but add no new characters or places. What was "
            "written, shown or happening in a place belonged to that reel; the place itself is the same.\n\n"
            f"Characters:\n{chars}\n\nPlaces:\n{places}")


def _earlier_text(bible: dict[str, Any]) -> dict[str, Any]:
    return {
        "story": bible.get("story") or {},
        "characters": [{k: c.get(k) for k in ("id", "name", "age", "look", "personality", *CHAR_TEXT)}
                       for c in bible["characters"]],
        "settings": [{**{k: s.get(k) for k in ("id", "time_of_day", *SET_TEXT, *SET_LISTS)},
                      "angles": [{"name": n, "description": (a or {}).get("description", "")}
                                 for n, a in (s.get("angles") or {}).items()]}
                     for s in bible.get("settings") or []],
    }


def validator(bible: dict[str, Any]):
    char_ids = [c["id"] for c in bible["characters"]]
    sets = {s["id"]: sorted((s.get("angles") or {}).keys()) for s in bible.get("settings") or []}

    def validate(data: dict) -> None:
        errs = []
        story = data.get("story") or {}
        errs += [f"story.{k} is empty" for k in ("title", "logline", "genre", "mood", "part_summary")
                 if not str(story.get(k, "")).strip()]
        got = [c.get("id") for c in data.get("characters") or []]
        if sorted(got) != sorted(char_ids):
            errs.append(f"give every character once, by id: {', '.join(char_ids)} (got {', '.join(map(str, got))})")
        for c in data.get("characters") or []:
            errs += [f"{c.get('id')}.{k} is empty" for k in CHAR_TEXT if not str(c.get(k, "")).strip()]
        got = [s.get("id") for s in data.get("settings") or []]
        if sorted(got) != sorted(sets):
            errs.append(f"give every place once, by id: {', '.join(sets)} (got {', '.join(map(str, got))})")
        kept = [s for s in data.get("settings") or [] if s.get("keep")]
        if not kept:
            errs.append("keep at least one place: the story happens somewhere")
        for s in kept:
            sid = s.get("id")
            errs += [f"{sid}.{k} is empty" for k in SET_TEXT if not str(s.get(k, "")).strip()]
            names = sorted(a.get("name") for a in s.get("angles") or [])
            if sid in sets and names != sets[sid]:
                errs.append(f"{sid}: describe each drawn camera angle once, by name: {', '.join(sets[sid])}")
        if errs:
            raise ValueError("\n".join(errs))
    return validate


def merge(bible: dict[str, Any], ans: dict[str, Any], cast_from: str) -> dict[str, Any]:
    """The earlier bible with this story's text: looks, outfits, palettes, drawings and rigs stay as they were."""
    out = copy.deepcopy(bible)
    out["story"] = dict(ans["story"])
    chars = {c["id"]: c for c in ans["characters"]}
    for c in out["characters"]:
        c.update({k: chars[c["id"]][k].strip() for k in CHAR_TEXT})
    sets = {s["id"]: s for s in ans["settings"]}
    kept = []
    for st in out.get("settings") or []:
        new = sets[st["id"]]
        if not new.get("keep"):
            continue
        st.update({k: new[k].strip() for k in SET_TEXT})
        st.update({k: [x for x in new[k] if str(x).strip()] for k in SET_LISTS})
        angles = {a["name"]: a["description"].strip() for a in new.get("angles") or []}
        for name, a in (st.get("angles") or {}).items():
            if angles.get(name):
                a["description"] = angles[name]
        kept.append(st)
    out["settings"] = kept
    out["reused_from"] = bible.get("reused_from") or {"story": cast_from,
                                                      "title": (bible.get("story") or {}).get("title", "")}
    return out


def copy_pictures(src_dir: Path, dest_dir: Path) -> None:
    """The earlier story's drawings (characters with their rigs and poses, set angles, props) into this story."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for name in PICTURE_DIRS:
        if (src_dir / name).is_dir():
            shutil.copytree(src_dir / name, dest_dir / name, dirs_exist_ok=True)


def copy_voices(raw: dict[str, Any]) -> None:
    """The earlier story's voice choices: the narrator, and the voices of characters that came along. A voices.json
    this story already has stays."""
    dest = stories.story_dir(raw["id"]) / "voices.json"
    src = stories.read_json(stories.story_dir(raw["cast_from"]) / "voices.json")
    if dest.exists() or not isinstance(src, dict):
        return
    bible = stories.read_json(stories.abs_path(raw["bible"]))
    ids = {c.get("id") for c in (bible or {}).get("characters") or []} if isinstance(bible, dict) else set()
    chars = {k: v for k, v in (src.get("characters") or {}).items() if k in ids}
    stories.write_json(dest, {"narrator": src.get("narrator"), "characters": chars,
                              "designs": {}, "scenes": {}})


def reuse_bible(raw: dict[str, Any], cfg: dict, story_text: str, note: str | None, previous: Any) -> None:
    """The story bible step for a story that starts from an earlier cast: copy, then rewrite the story's own text."""
    target = stories.abs_path(raw["bible"])
    current = stories.read_json(target)
    if isinstance(current, dict) and (current.get("reused_from") or {}).get("story") == raw["cast_from"]:
        # a redo starts from this story's own bible (its redrawn pictures, poses and props stay); the places it left
        # out are offered again, their pictures were copied with the rest
        earlier, _ = source(raw)  # type: ignore[misc]
        bible = copy.deepcopy(current)
        have = {st["id"] for st in bible.get("settings") or []}
        bible["settings"] = [*(bible.get("settings") or []),
                             *(copy.deepcopy(st) for st in earlier.get("settings") or [] if st["id"] not in have)]
    else:
        bible, src_dir = source(raw)  # type: ignore[misc]
        copy_pictures(src_dir, target.parent)
    llm = LLM(cfg, stories.story_dir(raw["id"]) / "llm")
    ans = llm.ask("studio_bible_reuse", {
        "story": story_text, "earlier": json.dumps(_earlier_text(bible), ensure_ascii=False, indent=2),
    }, schema=SCHEMA, model=cfg.get("model_bible", cfg["model_compose"]), effort="medium", max_tokens=16000,
        validate=validator(bible), retries=2, note=note, previous=previous)
    stories.write_json(target, merge(bible, ans, raw["cast_from"]))
    copy_voices(raw)
