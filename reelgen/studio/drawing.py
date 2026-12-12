"""Draw and redraw library characters with Claude (the studio's counterpart of `design.ensure_extras`)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from reelgen import design, look_drawing, styles
from reelgen.llm import LLM
from reelgen.studio import library, tasks
from reelgen.studio.library import _facts, _hexes, new_item_id, read_json, truncate, write_studio_item

Step = Callable[[str], None]

_S = {"type": "string"}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props),
            "additionalProperties": False}


SPEC_SCHEMA = _obj({
    **{k: _S for k in ("name", "role", "age", "look", "outfit", "personality", "acting_notes")},
    "accessories": {"type": "array", "items": _S},
    "gestures": {"type": "array", "items": _S},
    "palette": _obj({k: _S for k in ("skin", "hair", "outfit", "outfit_accent", "detail")}),
})

REDRAW_NEW_LOOK = ("Redraw this character in the new look described under Series style; keep who they are "
                   "(face, hair, outfit idea, palette family)")


def look_context(look: str, lib: Path | None = None) -> tuple[dict, str]:
    """The design-bible style dict and mood saved for a look at the last harvest."""
    data = read_json((lib or library.LIB) / "looks" / look / "style.json")
    if not isinstance(data, dict) or not isinstance(data.get("style"), dict):
        raise ValueError(f"Refresh the library first; no design bible uses look {look}")
    return data["style"], data.get("mood") or ""


def _cast_in_look(look: str) -> list[dict]:
    return [{"name": i.name, "look": i.look, "palette": i.palette}
            for i in library.list_items("cast") if i.look == look]


def _checker(cfg: dict, char_id: str, step: Step) -> Callable[[str], tuple]:
    def check(svg: str) -> tuple:
        step("Checking the drawing")
        probs = (design.validate_svg(svg, design.CHAR_VB, limits=look_drawing.limits(cfg))
                 + design.validate_rig_extras(svg, design.CHAR_VB)
                 + design.drag_problems(svg, design.CHAR_VB))
        if probs:
            return probs, None
        m = design.measure_svgs(cfg, {char_id: svg}, {char_id: design.CHAR_VB})[char_id]
        return design.geometry_problems(m, viewbox=design.CHAR_VB, min_fill=("h", 0.7)) + design.anchor_problems(m, svg), m

    return check


def _draw_svg(cfg: dict, task: dict, character: dict, look: str, step: Step) -> tuple[str, str]:
    style, mood = look_context(look)
    cfg = look_drawing.apply(cfg, look)        # a rich look's prompt lines, references and limits (0055)
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")
    step("Drawing")
    variables = {"character": character, "style": style, "mood": mood}
    svg, _, _, notes = design._draw(llm, cfg, "s4_character_svg", variables, _checker(cfg, character["id"], step))
    return svg, notes


def _save(item_id: str, name: str, spec: dict, svg: str, look: str, *, derived_from: str | None) -> dict:
    folder = library.LIB / "cast" / item_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{item_id}.svg").write_text(svg, encoding="utf-8")
    (folder / "spec.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    write_studio_item("cast", {
        "id": item_id, "name": name, "look": look, "summary": truncate(spec.get("role", "")), "tags": [],
        "preview": f"{library.URL_PREFIX}/cast/{item_id}/{item_id}.svg", "audio": None, "gallery": [],
        "palette": _hexes(spec.get("palette")),
        "facts": _facts([
            ("Age", spec.get("age")), ("Look", spec.get("look")), ("Outfit", spec.get("outfit")),
            ("Accessories", spec.get("accessories")), ("Personality", spec.get("personality")),
            ("Acting notes", spec.get("acting_notes")), ("Gestures", spec.get("gestures")),
            ("Design notes", spec.get("design_notes")),
        ]),
        "origin": "studio", "derived_from": derived_from,
    })
    return {"kind": "cast", "id": item_id}


def _add_joints(cfg: dict, item_id: str, svg: str, step: Step) -> None:
    """Give a new library character a rubber-hose rig when its drawing converts cleanly (docs/rig.md): hose.json and
    a pose sheet beside the drawing, or a report saying why not. About 2 s plus the sheet, no Claude call."""
    from reelgen import rig_convert   # needs numpy and a browser; only imported when a character is drawn

    step("Adding joints")
    rig_convert.rig_folder(library.LIB / "cast" / item_id, svg, cfg, cid=item_id)


def draw_character(task: dict, cfg: dict, step: Step) -> dict:
    """Write a character sheet from the brief, draw it as a rigged SVG, save it as a new studio cast item."""
    p = task["params"]
    cfg = look_drawing.apply(cfg, p["look"])   # a rich look's prompt lines, references and limits (0055)
    style, _ = look_context(p["look"])
    step("Writing the character sheet")
    house = styles.section(p["look"], "House style")
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")
    spec = llm.ask("studio_character_spec", {
        "name": p["name"], "brief": p["brief"],
        "style": f"{house}\n\n{json.dumps(style, ensure_ascii=False)}",
        "cast": json.dumps(_cast_in_look(p["look"]), ensure_ascii=False),
    }, schema=SPEC_SCHEMA, model=cfg["model_default"], effort="low", max_tokens=8000)
    item_id = new_item_id("cast", spec["name"])
    character = {"id": item_id, **spec, "scale": 1.0, "rig_requirements": design.extra_rig_text(cfg)}
    svg, notes = _draw_svg(cfg, task, character, p["look"], step)
    saved = _save(item_id, spec["name"], {**spec, "design_notes": notes}, svg, p["look"], derived_from=None)
    _add_joints(cfg, item_id, svg, step)
    return saved


def redraw_character(task: dict, cfg: dict, step: Step) -> dict:
    """Redraw a library character with a change note (optionally in another look) as a new studio item."""
    p = task["params"]
    original = library.get_item("cast", p["item_id"])
    spec = read_json(library.LIB / "cast" / p["item_id"] / "spec.json")
    if not isinstance(spec, dict):
        raise ValueError("This character has no drawing brief; refresh the library first")
    item_id = new_item_id("cast", p["item_id"])
    base = {k: v for k, v in spec.items() if k not in ("history", "design_notes")}
    cfg = look_drawing.apply(cfg, p["look"])
    character = {**base, "id": item_id, "scale": 1.0, "rig_requirements": design.extra_rig_text(cfg),
                 "change_request": p["note"]}
    if p["look"] != original.look:
        character["redraw_in_new_look"] = REDRAW_NEW_LOOK
    svg, notes = _draw_svg(cfg, task, character, p["look"], step)
    new_spec = {**base, "design_notes": notes, "history": [*(spec.get("history") or []), p["note"]]}
    saved = _save(item_id, original.name, new_spec, svg, p["look"], derived_from=p["item_id"])
    _add_joints(cfg, item_id, svg, step)
    return saved
