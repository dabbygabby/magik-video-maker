"""The cast and kit drawing steps of a studio story, and the design view the Design pages show.

Both steps write into the story bible's folder exactly what the command-line pipeline writes, so the reel pipeline
uses the bible unchanged. The kit plan is saved as `design_spec.json`, the format `scripts/design_from_spec.py` reads.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import appeal, camera_angles, camera_height, character_demo, design, look_drawing, poses, prop_angles, styles, views
from reelgen import rig as rigmod
from reelgen import rig_convert, scriptgen
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.studio import drawing, library, stories, tasks
from reelgen.studio.schemas import CastCandidate, CastLineup, Drawing, DesignCharacter, DesignSet, StoryDesign, Task

Step = Callable[[str], None]

NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
POSE_NAMES = ("sitting", "kneeling", "lying")
CARRIED = ("svg", "rig", "poses", "views", "design_notes", "library_id", "library_drawings", "hose", "hose_report",
           "lineup", "drag")
LINEUP = "lineup.json"
SPEC_FILE, PLAN_FILE = "design_spec.json", "design_plan.json"


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S, _N, _I = {"type": "string"}, {"type": "number"}, {"type": "integer"}
def plan_schema(heights: bool = False) -> dict:
    """The kit plan's schema; with `heights` (rule storyboard.camera-height published) each angle also suggests the
    camera heights worth drawing it from (decision 0041)."""
    angle = {"setting": _S, "name": _S, "description": _S, "brief": _S, "ground_y": _N,
             "camera": {"type": "string", "enum": list(camera_angles.CAMERAS)}}
    if heights:
        angle["heights"] = {"type": "array", "items": {"type": "string", "enum": list(camera_height.DRAWN)}}
    return _obj({
        "angles": {"type": "array", "items": _obj(angle)},
        "props": {"type": "array", "items": _obj({"id": _S, "name": _S, "brief": _S, "width": _I, "height": _I, "grip": _S})},
        "poses": {"type": "array", "items": _obj({"character": _S, "pose": {"type": "string", "enum": list(POSE_NAMES)},
                                                  "brief": _S})},
        "views": {"type": "array", "items": _S},
    })


PLAN_SCHEMA = plan_schema(False)


def _one_line(err: object) -> str:
    return " ".join(str(err).split())[:300]


def _failure(failed: list[str]) -> StageError:
    return StageError("Couldn't draw " + "; ".join(failed))


# ------------------------------------------------------------------------------------------------- the plan


def plan_validator(bible: dict) -> Callable[[dict], None]:
    """A validate function for the plan: raises ValueError listing every problem (shown to Claude for its retry)."""
    chars = {c["id"] for c in bible["characters"]}
    sets = {s["id"] for s in bible["settings"]}

    def validate(plan: dict) -> None:
        errs: list[str] = []
        per_set: dict[str, list[str]] = {}
        for a in plan["angles"]:
            where = f"angle {a['setting']}/{a['name']}"
            if a["setting"] not in sets:
                errs.append(f"{where}: setting must be one of {sorted(sets)}")
                continue
            if not NAME_RE.match(a["name"]):
                errs.append(f"{where}: name must be lowercase letters, digits and underscores, starting with a letter")
            if a["name"] in per_set.setdefault(a["setting"], []):
                errs.append(f"{where}: the name repeats within this setting; give each angle its own name")
            per_set[a["setting"]].append(a["name"])
            if not 1100 <= a["ground_y"] <= 1600:
                errs.append(f"{where}: ground_y {a['ground_y']:g} must be between 1100 and 1600")
            hs = a.get("heights")
            if hs is not None:
                if any(h not in camera_height.DRAWN for h in hs):
                    errs.append(f"{where}: heights must be from {list(camera_height.DRAWN)}")
                if len(set(hs)) != len(hs):
                    errs.append(f"{where}: a height repeats; list each once")
            if len(a["brief"]) < 400:
                errs.append(f"{where}: the brief has {len(a['brief'])} characters; write at least 400 "
                            "(layers, light, ground line, what sits where)")
        for sid in sorted(sets):
            n = len(per_set.get(sid, []))
            if n == 0:
                errs.append(f"setting {sid} has no angle; give every setting 1 or 2 angles")
            elif n > 2:
                errs.append(f"setting {sid} has {n} angles; keep at most 2")
        if len(plan["props"]) > 4:
            errs.append(f"{len(plan['props'])} props; keep at most 4, only the ones the story's pictures really need")
        seen: set[str] = set()
        for p in plan["props"]:
            where = f"prop {p['id']}"
            if not NAME_RE.match(p["id"]):
                errs.append(f"{where}: id must be lowercase letters, digits and underscores, starting with a letter")
            if p["id"] in seen:
                errs.append(f"{where}: the id repeats; give each prop its own id")
            seen.add(p["id"])
            for dim in ("width", "height"):
                if not 60 <= p[dim] <= 700:
                    errs.append(f"{where}: {dim} {p[dim]} must be between 60 and 700")
            if len(p["brief"]) < 120:
                errs.append(f"{where}: the brief has {len(p['brief'])} characters; write at least 120")
        per_char: dict[str, int] = {}
        for p in plan["poses"]:
            if p["character"] not in chars:
                errs.append(f"pose {p['pose']}: character {p['character']!r} must be one of {sorted(chars)}")
                continue
            per_char[p["character"]] = per_char.get(p["character"], 0) + 1
            if per_char[p["character"]] == 3:
                errs.append(f"character {p['character']} has more than 2 poses; keep at most 2")
        for cid in plan["views"]:
            if cid not in chars:
                errs.append(f"view {cid!r}: must be one of {sorted(chars)}")
        if len(plan["views"]) > 3:
            errs.append(f"{len(plan['views'])} three-quarter views; keep at most 3")
        if errs:
            raise ValueError("\n".join(errs))

    return validate


def _to_spec(plan: dict, bp: Path) -> dict:
    """The plan in the format scripts/design_from_spec.py reads."""
    spec_poses: dict[str, list[str]] = {}
    briefs: dict[str, dict[str, str]] = {}
    for p in plan["poses"]:
        spec_poses.setdefault(p["character"], []).append(p["pose"])
        briefs.setdefault(p["character"], {})[p["pose"]] = p["brief"]
    angles: dict[str, dict] = {}
    for a in plan["angles"]:
        angles.setdefault(a["setting"], {})[a["name"]] = {
            "description": a["description"], "ground_y": a["ground_y"], "brief": a["brief"],
            "camera": camera_angles.camera_of(a["name"], a)}
        if "heights" in a:
            angles[a["setting"]][a["name"]]["heights"] = a.get("heights") or []
    props = {p["id"]: {"name": p["name"], "brief": p["brief"], "viewbox": [p["width"], p["height"]],
                       "ground": [p["width"] // 2, p["height"]], "groups": {},
                       "anchors": {"grip": p["grip"]} if p["grip"] else {}, "min_fill": 0.75}
             for p in plan["props"]}
    return {"bible": stories.rel_path(bp), "rig": [], "views": list(plan["views"]), "poses": spec_poses,
            "pose_briefs_by_char": briefs, "props": props, "angles": angles}


def _tuples(spec: dict) -> dict:
    return {**spec, "viewbox": tuple(spec["viewbox"]), "ground": tuple(spec["ground"])}


def _scenes_text(script: dict) -> str:
    blocks = []
    for part in script.get("parts") or []:
        for sc in part.get("scenes") or []:
            head = f"Part {part.get('part')} · {sc.get('id')} · {sc.get('place')} · characters: {', '.join(sc.get('characters') or [])}"
            pics = [f"- {ln['picture']}" for ln in sc.get("lines") or [] if ln.get("picture")]
            blocks.append("\n".join([head, *pics]))
    return "\n\n".join(blocks)


def _joints_text(entry: dict | None) -> str | None:
    """What the Cast page says under a side view: whether it walks with joints (decision 0033), and if not, why."""
    if (entry or {}).get("hose"):
        return "Walks with joints"
    probs = ((entry or {}).get("hose_report") or {}).get("problems") or []
    return f"Walks as a drawing: {_one_line(probs[0])}" if probs else None


def _extras_of(c: dict) -> list[str]:
    return [n for n in [*[v for v in views.VIEWS if (c.get("views") or {}).get(v)],
                        *[p for p in (c.get("poses") or {}) if p != "standing"]]]


def _plan_variables(bible: dict, script: dict) -> dict[str, str]:
    look = styles.direction(bible)
    chars = [{"id": c["id"], "name": c.get("name", ""), "role": c.get("role", ""),
              "look": (c.get("look") or "")[:300], "has": _extras_of(c)} for c in bible["characters"]]
    settings = [{**{k: v for k, v in s.items() if k != "angles"}, **({"has_angles": list(s["angles"])} if s.get("angles") else {})}
                for s in bible["settings"]]
    dump = lambda x: json.dumps(x, ensure_ascii=False, indent=2)  # noqa: E731
    return {"style": styles.section(look, "House style") + "\n\n" + styles.section(look, "Sets"),
            "characters": dump(chars), "settings": dump(settings), "scenes": _scenes_text(script)}


def _summary(n_angles: int, n_props: int, n_views: int, n_poses: int) -> str:
    parts = [f"{n} {word}{'' if n == 1 else 's'}" for n, word in
             ((n_angles, "set"), (n_props, "prop"), (n_views, "view"), (n_poses, "pose")) if n]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


# ------------------------------------------------------------------------------------------------- cast


def _drawn(bdir: Path, rel: str | None) -> bool:
    return bool(rel) and (bdir / rel).is_file()


def _copy_library(bp: Path, cfg: dict, c: dict) -> None:
    """Copy a library character's drawings (front, three-quarter view, poses) into the bible; no Claude call."""
    bdir, cid = bp.parent, c["id"]
    item = library.get_item("cast", c["library_id"])
    folder = library.LIB / "cast" / c["library_id"]
    main = folder / (item.preview or "").split("?")[0].rsplit("/", 1)[-1]
    if not item.preview or not main.is_file():
        raise ValueError(f"{item.name} has no drawing in the library")
    files = {cid: (main, f"characters/{cid}.svg", design.CHAR_VB)}
    for kind in (*views.VIEWS, *POSE_NAMES):      # only `<front stem>_<view or pose>.svg`: a folder may hold strays
        f = folder / f"{main.stem}_{kind}.svg"
        if f.is_file() and f != main:
            vb = design.CHAR_VB if kind in views.VIEWS else poses.POSES[kind]["viewbox"]
            files[f"{cid}__{kind}"] = (f, f"characters/{cid}_{kind}.svg", vb)
    (bdir / "characters").mkdir(parents=True, exist_ok=True)
    svgs = {}
    for key, (src, rel, _vb) in files.items():
        shutil.copyfile(src, bdir / rel)
        svgs[key] = src.read_text(encoding="utf-8")
    meas = design.measure_svgs(cfg, svgs, {k: tuple(v[2]) for k, v in files.items()})
    spec = stories.read_json(folder / "spec.json")
    notes = spec.get("design_notes") if isinstance(spec, dict) else None

    def fn(b: dict) -> None:
        x = next(y for y in b["characters"] if y["id"] == cid)
        x["svg"] = files[cid][1]
        x.pop("drag", None)
        for key, (_src, rel, _vb) in files.items():
            if key == cid:
                continue
            kind = key.split("__", 1)[1]
            if kind in views.VIEWS:
                x.setdefault("views", {})[kind] = {
                    "svg": rel, "viewbox": list(design.CHAR_VB), "ground": list(design.CHAR_GROUND),
                    "rig": design.char_rig(svgs[key], meas[key])}
            else:
                spec_p = poses.POSES[kind]
                x.setdefault("poses", {})[kind] = {"svg": rel, "viewbox": list(spec_p["viewbox"]),
                                                   "ground": list(spec_p["ground"]), "rig": poses._rig(svgs[key], meas[key])}
        if x.get("poses"):
            x["poses"] = {k: x["poses"][k] for k in poses._pose_order(x["poses"])}
        x["library_drawings"] = [v[1] for v in files.values()]
        if notes:
            x["design_notes"] = notes

    design._update(bp, fn)
    design._set_front(bp, cid, svgs[cid], meas[cid])
    _copy_hose(bp, cid, folder / "hose.json", svgs[cid])


def _copy_hose(bp: Path, cid: str, src: Path, svg: str) -> None:
    """A library character with a rubber-hose rig (docs/rig.md) brings its hose file, if that rig was made from this
    very drawing; otherwise the character has no rig (and loses an old one)."""
    hose = rigmod.load(src)
    if hose and not rigmod.fits(hose, svg):
        hose = None
    rel = f"characters/{cid}_hose.json"
    if hose:
        shutil.copyfile(src, bp.parent / rel)
    _set_hose(bp, cid, rel, hose, None)


def _rig_drawn(bp: Path, cfg: dict, cid: str, svg: str) -> None:
    """Give a freshly drawn character joints when its drawing converts cleanly (reelgen/rig_convert.py, about 2 s, no
    Claude call). A drawing that does not convert keeps working exactly as before; the bible records why."""
    try:
        res = rig_convert.convert(svg, cfg, cid=cid)
    except Exception as e:   # noqa: BLE001 - joints are a bonus; they must never fail a drawing
        res = {"ok": False, "rig": None, "problems": [f"the drawing could not be measured: {e}"], "notes": []}
    rel = f"characters/{cid}_hose.json"
    hose = rigmod.stamp(res["rig"], svg) if res.get("ok") and res.get("rig") else None
    if hose:
        (bp.parent / rel).write_text(json.dumps(hose, ensure_ascii=False), encoding="utf-8")
    else:
        (bp.parent / rel).unlink(missing_ok=True)
    _set_hose(bp, cid, rel, hose, {"ok": bool(hose), "problems": list(res.get("problems") or [])[:3],
                                   "notes": list(res.get("notes") or [])[:4]})


def _set_hose(bp: Path, cid: str, rel: str, hose: dict | None, report: dict | None) -> None:
    def fn(b: dict) -> None:
        x = next(y for y in b["characters"] if y["id"] == cid)
        x.pop("hose", None)
        x.pop("hose_report", None)
        if report:
            x["hose_report"] = report
        for name, e in list((x.get("poses") or {}).items()):
            e.pop("hose", None)
            if not e.get("svg") and name != "standing":
                x["poses"].pop(name)
        if hose:
            rigmod.attach(x, rel, hose)

    design._update(bp, fn)


def _draw_character(bp: Path, cfg: dict, llm: LLM, bible: dict, c: dict, note: str | None) -> None:
    """Draw one character's front with Claude, save it and forget the extras that were drawn from the old front."""
    cid = c["id"]
    info = {k: v for k, v in c.items() if k not in CARRIED}
    info["rig_requirements"] = design.extra_rig_text(cfg)
    if note:
        info["change_request"] = note
    variables = {"character": info, "style": bible["style"], "mood": (bible.get("story") or {}).get("mood", "")}
    svg, _, m, notes = design._draw(llm, cfg, "s4_character_svg", variables, drawing._checker(cfg, cid, lambda _s: None))
    (bp.parent / "characters").mkdir(parents=True, exist_ok=True)
    (bp.parent / "characters" / f"{cid}.svg").write_text(svg, encoding="utf-8")

    def fn(b: dict) -> None:
        x = next(y for y in b["characters"] if y["id"] == cid)
        x["svg"], x["design_notes"] = f"characters/{cid}.svg", notes
        x.pop("library_id", None)
        x.pop("library_drawings", None)
        x.pop("hose", None)
        x.pop("hose_report", None)
        x.pop("lineup", None)
        x.pop("drag", None)
        x.pop("heights", None)         # drawings from below and above were made from the old front
        x["views"] = {k: v for k, v in (x.get("views") or {}).items() if k == "front"}   # other angles are stale
        x["poses"] = {k: v for k, v in (x.get("poses") or {}).items() if k == "standing"}

    design._update(bp, fn)
    design._set_front(bp, cid, svg, m)
    _rig_drawn(bp, cfg, cid, svg)


# --------------------------------------------------------------- characters built from a look's own drawings


def _lineup_dir(bp: Path, cid: str) -> Path:
    return bp.parent / "characters" / f"{cid}_lineup"


def _traced_look(raw: dict[str, Any]) -> Path | None:
    """The folder of this story's look when its characters are built from the look's own traced drawings (the
    creator switches that on per look), else None."""
    from reelgen.studio import look_trace
    return look_trace.cast_dir(raw.get("look"))


def _cast_traced(bp: Path, cfg: dict, llm: LLM, c: dict, note: str | None, look: Path) -> None:
    """Build one character with the look's own shapes and proportions (reelgen/looktrace/kit.py: rules measured on the
    artist's drawings, every shape a clean primitive or a few-point curve): three candidates, each a full standing
    figure with joints. All of them are kept in characters/<id>_lineup/ so the creator can switch; the first that
    passes every check becomes the character's drawing."""
    from reelgen.looktrace import kit

    cid = c["id"]
    brief = {k: v for k, v in c.items() if k not in CARRIED}
    if note:
        brief["change_request"] = note
    folder = _lineup_dir(bp, cid)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    model = cfg.get("model_look") or cfg.get("model_compose") or cfg["model_default"]
    res = kit.make_character(brief, look, llm=llm, model=model, cfg=cfg, n=3, dest=folder / "lineup.png")
    rows = []
    for cand in res.get("candidates") or []:
        key = str(cand.get("id"))
        problems = [str(x) for x in cand.get("problems") or []]
        if cand.get("svg"):
            (folder / f"{key}.svg").write_text(cand["svg"], encoding="utf-8")
        if cand.get("rig"):
            (folder / f"{key}_hose.json").write_text(json.dumps(cand["rig"], ensure_ascii=False), encoding="utf-8")
        rows.append({"id": key, "base": cand.get("base"), "idea": (cand.get("recipe") or {}).get("idea"),
                     "drawn": bool(cand.get("svg")), "fit": bool(cand.get("svg")) and bool(cand.get("rig")) and not problems,
                     "problems": problems[:3], "notes": [str(x) for x in cand.get("notes") or []][:3],
                     "score": (cand.get("scores") or {}).get("same_artist")})
    stories.write_json(folder / LINEUP, {"look": look.name, "candidates": rows})
    usable = [r for r in rows if r["fit"]] or [r for r in rows if r["drawn"]]
    if not usable:
        first = next((r["problems"][0] for r in rows if r["problems"]), "no candidate could be drawn")
        raise StageError(f"none of the candidates could be drawn: {first}")
    best = max(usable, key=lambda r: r["score"] or 0.0)
    _use_candidate(bp, cfg, cid, best["id"])


def _use_candidate(bp: Path, cfg: dict, cid: str, key: str) -> None:
    """Make one candidate of the character's line-up its drawing (and its joints, when that candidate has them)."""
    folder = _lineup_dir(bp, cid)
    data = stories.read_json(folder / LINEUP)
    row = next((r for r in (data or {}).get("candidates") or [] if r.get("id") == key), None) if isinstance(data, dict) else None
    src = folder / f"{key}.svg"
    if row is None or not src.is_file():
        raise ValueError(f"{cid} has no candidate {key!r} to switch to")
    svg = src.read_text(encoding="utf-8")
    (bp.parent / "characters").mkdir(parents=True, exist_ok=True)
    (bp.parent / "characters" / f"{cid}.svg").write_text(svg, encoding="utf-8")
    m = design.measure_svgs(cfg, {cid: svg}, {cid: tuple(design.CHAR_VB)})[cid]

    def fn(b: dict) -> None:
        x = next(y for y in b["characters"] if y["id"] == cid)
        x["svg"], x["design_notes"] = f"characters/{cid}.svg", row.get("idea") or ""
        x.pop("library_id", None)
        x.pop("library_drawings", None)
        x.pop("drag", None)            # a new drawing: whether its floppy parts were marked is not known yet
        x.pop("heights", None)         # drawings from below and above were made from the old front
        x["views"] = {k: v for k, v in (x.get("views") or {}).items() if k == "front"}   # other angles are stale
        x["poses"] = {k: v for k, v in (x.get("poses") or {}).items() if k == "standing"}
        x["lineup"] = {"picked": key}

    design._update(bp, fn)
    design._set_front(bp, cid, svg, m)
    rel = f"characters/{cid}_hose.json"
    hose = rigmod.load(folder / f"{key}_hose.json")
    if hose:
        (bp.parent / rel).write_text(json.dumps(rigmod.stamp(hose, svg), ensure_ascii=False), encoding="utf-8")
    else:
        (bp.parent / rel).unlink(missing_ok=True)
    _set_hose(bp, cid, rel, hose, {"ok": bool(hose), "problems": list(row.get("problems") or []),
                                   "notes": list(row.get("notes") or [])})


def _view_of(item: dict[str, Any]) -> str:
    view = item.get("view") or "three_quarter"
    if view not in views.VIEWS:
        raise ValueError(f"Unknown angle {view!r}; one of {', '.join(views.VIEWS)}")
    return view


def _view_label(key: str) -> str:
    """"ravi/side" -> "ravi side" (design.ensure_views keys its results by character and angle)."""
    cid, _, view = key.partition("/")
    return f"{cid} {views.LABELS.get(view, view).lower()}"


def _cast_views(bp: Path, cfg: dict, cids: list[str], step: Step, only: tuple[str, ...] = views.VIEWS,
                force: bool = False, note: str | None = None) -> None:
    """Draw the other angles of these characters (decision 0030); the ones already drawn stay unless `force`. Then
    every side view without joints gets them when it converts (decision 0033; no Claude call, a few seconds each),
    also the ones drawn before side views could be rigged."""
    res = {"failed": {}}
    if cids:
        n = len(cids)
        step(f"Drawing the other angles of {n} character{'' if n == 1 else 's'}")
        res = design.ensure_views(bp, cfg, characters=cids, force=force, views=only,
                                  notes={c: note for c in cids} if note else None)
    for c in design._load(bp)["characters"]:
        for view in design.RIGGED_VIEWS:
            e = (c.get("views") or {}).get(view) or {}
            if e.get("svg") and not e.get("hose") and not e.get("hose_report"):
                step(f"Giving {c.get('name') or c['id']}'s {views.LABELS.get(view, view).lower()} view joints")
                design.rig_view(bp, cfg, c["id"], view)
    if res["failed"]:
        raise _failure([f"{_view_label(k)}: {_one_line(v)}" for k, v in res["failed"].items()])


def run_cast(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    """Draw (or copy from the library) the front drawing of every character that needs one, then the other angles
    (three-quarter, side, back) of every drawn character that lacks them (decision 0030); or, for an item of kind
    "drag", mark the floppy parts of an existing drawing. Afterwards the cast is checked for look-alikes."""
    try:
        _run_cast(raw, cfg, note, item, step)
    finally:
        _check_cast(stories.abs_path(raw["bible"]), cfg)


def _rig_again(bp: Path, cfg: dict, cid: str, svg: str) -> None:
    """After the front drawing changed (floppy parts marked): a character that had joints gets them again from the new
    drawing and keeps the stances a hand-made rig had (Arjun's sitting), which a converted rig does not know."""
    c = next(x for x in design._load(bp)["characters"] if x["id"] == cid)
    rel = rigmod.hose_file(c)
    old = rigmod.load(bp.parent / rel) if rel else None
    if not rel:
        return
    _rig_drawn(bp, cfg, cid, svg)
    stances = (old or {}).get("stances")
    c = next(x for x in design._load(bp)["characters"] if x["id"] == cid)
    new_rel = rigmod.hose_file(c)
    new = rigmod.load(bp.parent / new_rel) if new_rel else None
    if new and stances and not new.get("stances"):
        new["stances"] = stances
        (bp.parent / new_rel).write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        _set_hose(bp, cid, new_rel, new, c.get("hose_report"))


def _cast_drag(bp: Path, cfg: dict, cid: str, note: str | None, step: Step) -> None:
    c = next(x for x in design._load(bp)["characters"] if x["id"] == cid)
    step(f"Marking {c.get('name') or cid}'s floppy parts")
    res = design.ensure_drag_parts(bp, cfg, cid, note, rig_front=lambda svg: _rig_again(bp, cfg, cid, svg))
    if res["failed"]:     # the front failing raises; a view that failed keeps its old drawing
        raise _failure([f"{c.get('name') or cid} {k}: {_one_line(v)}" for k, v in res["failed"].items()])


def _check_cast(bp: Path, cfg: dict) -> None:
    """Appeal: two characters whose silhouettes overlap too much (rule cast.distinct-silhouettes, when published).
    Never fails the step; the bible records the result or why it could not be made."""
    try:
        if not scriptgen.rule_on(scriptgen.strengths_of(cfg), "cast.distinct-silhouettes"):
            return
        bible = design._load(bp)
        drawn = [c for c in bible["characters"] if _drawn(bp.parent, c.get("svg"))]
        if len(drawn) < 2:
            return
        out = appeal.cast_overlaps({c["id"]: (bp.parent / c["svg"]).read_text(encoding="utf-8") for c in drawn}, cfg,
                                   {c["id"]: c.get("name") or c["id"] for c in drawn})
        result = {**out, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    except Exception as exc:  # noqa: BLE001 - a check must never fail the step
        result = {"error": _one_line(exc), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    def fn(b: dict) -> None:
        b["cast_check"] = result

    try:
        design._update(bp, fn)
    except Exception:  # noqa: BLE001
        pass


def _run_cast(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    bp = stories.abs_path(raw["bible"])
    bdir, bible = bp.parent, design._load(bp)
    chars = bible["characters"]
    if item is not None and item.get("kind") == "drag":
        if item.get("id") == "all":
            failed = []
            for c in chars:
                if not _drawn(bdir, c.get("svg")):
                    continue
                try:
                    _cast_drag(bp, cfg, c["id"], note, step)
                except Exception as exc:  # noqa: BLE001 - keep going; the others stay saved
                    failed.append(_one_line(exc))
            if failed:
                raise StageError("; ".join(failed))
            return
        c = next((x for x in chars if x["id"] == item.get("id")), None)
        if c is None:
            raise KeyError(f"character {item.get('id')}")
        if not _drawn(bdir, c.get("svg")):
            raise stories.Conflict(f"{c.get('name') or c['id']} isn't drawn yet")
        _cast_drag(bp, cfg, c["id"], note, step)
        return
    if item is not None and item.get("kind") == "view":
        c = next((x for x in chars if x["id"] == item.get("id")), None)
        if c is None:
            raise KeyError(f"character {item.get('id')}")
        if not _drawn(bdir, c.get("svg")):
            raise stories.Conflict(f"{c.get('name') or c['id']} isn't drawn yet")
        if item.get("view") == "all":     # an older story: draw the angles it does not have yet
            _cast_views(bp, cfg, [c["id"]], step)
        else:
            _cast_views(bp, cfg, [c["id"]], step, only=(_view_of(item),), force=True, note=note)
        return
    if item is not None:
        if item.get("kind") != "character":
            raise ValueError("The cast step redraws characters and their angles only")
        c = next((x for x in chars if x["id"] == item.get("id")), None)
        if c is None:
            raise KeyError(f"character {item.get('id')}")
        if item.get("pick"):
            step(f"Switching {c.get('name') or c['id']} to candidate {item['pick']}")
            _use_candidate(bp, cfg, c["id"], str(item["pick"]))
            _cast_views(bp, cfg, [c["id"]], step)      # the new version's other angles
            return
        targets, fresh = [c], {c["id"]}
    elif note:
        targets = list(chars)
        fresh = {c["id"] for c in chars if not c.get("library_id")}
    else:
        targets = [c for c in chars if not _drawn(bdir, c.get("svg"))]
        fresh = {c["id"] for c in targets if not c.get("library_id")}
    if not targets:
        step("Every character is already drawn")
        _cast_views(bp, cfg, _missing_views(bp), step)
        return
    failed = _draw_fronts(raw, cfg, note, targets, fresh, step)
    if failed:
        raise _failure(failed)
    _cast_views(bp, cfg, _missing_views(bp), step)


CAST_WORKERS = 4


def _draw_fronts(raw: dict[str, Any], cfg: dict, note: str | None, targets: list[dict], fresh: set[str], step: Step,
                 on_drawn: Callable[[str], None] | None = None) -> list[str]:
    """Draw (or build from the look, or copy from the library) these characters' fronts at once, each with its rig;
    "name: error" for each that failed. on_drawn(id) runs as each one is saved."""
    bp = stories.abs_path(raw["bible"])
    bdir, bible = bp.parent, design._load(bp)
    cfg = look_drawing.apply_bible(cfg, bible)   # a rich look's prompt lines, references and limits (0055)
    n = len(targets)
    look = _traced_look(raw) if fresh else None
    word = "Copying" if not fresh else ("Building" if look else "Drawing")
    step(f"{word} {n} character{'' if n == 1 else 's'}" + (" from the look's own drawings" if look else ""))
    llm = LLM(cfg, bdir / "llm")
    lock, count, failed = threading.Lock(), {"n": 0}, []
    if look is not None:
        from reelgen.looktrace import body, kit
        # the look's rules and body numbers are made once and kept: make them before the characters run side by side
        kit.build_kit(look)
        body.body_spec(look, llm=llm, model=cfg.get("model_look") or cfg.get("model_compose") or cfg["model_default"])

    def one(c: dict) -> None:
        try:
            if c["id"] in fresh and look is not None:
                _cast_traced(bp, cfg, llm, c, note, look)
            elif c["id"] in fresh:
                _draw_character(bp, cfg, llm, bible, c, note)
            else:
                _copy_library(bp, cfg, c)
        except Exception as exc:  # noqa: BLE001 - keep going; the others stay saved
            with lock:
                failed.append(f"{c.get('name') or c['id']}: {_one_line(exc)}")
            return
        with lock:
            count["n"] += 1
            step(f"Drew {count['n']} of {n}: {c.get('name') or c['id']}")
        if on_drawn is not None:
            try:
                on_drawn(c["id"])
            except Exception as exc:  # noqa: BLE001 - the caller's follow-up never undoes a drawing
                step(f"After {c.get('name') or c['id']}: {_one_line(exc)}")

    with ThreadPoolExecutor(max_workers=CAST_WORKERS) as ex:
        list(ex.map(one, targets))
    return failed


def draw_cast(raw: dict[str, Any], cfg: dict, step: Step, on_drawn: Callable[[str], None] | None = None,
              views: tuple[str, ...] = ()) -> None:
    """Draw the front of every character that has none (built from the look's drawings, or copied from the library,
    as the Cast step does), each with its rig, and check the cast for look-alikes. Needs only the bible: it can run as
    soon as the bible step is done, while the words are written. The other angles are left for when a plan uses them
    (ensure_for_plan), unless named in `views`. on_drawn(id) runs as each front is saved (e.g. to start that
    character's poses).
    Reads: D/bible.json (characters, style, mood), the story's look. Writes: D/characters/<id>.svg and its rig
    (<id>_hose.json); in D/bible.json only characters[<id>] (svg, design_notes, rig, hose, poses.standing,
    views.front) and cast_check. Raises StageError naming every character that failed (the others stay saved)."""
    bp = stories.abs_path(raw["bible"])
    try:
        bdir, bible = bp.parent, design._load(bp)
        targets = [c for c in bible["characters"] if not _drawn(bdir, c.get("svg"))]
        fresh = {c["id"] for c in targets if not c.get("library_id")}
        if not targets:
            step("Every character is already drawn")
            failed: list[str] = []
        else:
            failed = _draw_fronts(raw, cfg, None, targets, fresh, step, on_drawn)
        if views:
            drawn = [c["id"] for c in design._load(bp)["characters"] if _drawn(bdir, c.get("svg"))]
            _cast_views(bp, cfg, drawn, step, only=views)
        if failed:
            raise _failure(failed)
    finally:
        _check_cast(bp, cfg)


def _missing_views(bp: Path) -> list[str]:
    """Drawn characters that lack one of the other angles."""
    bdir = bp.parent
    return [c["id"] for c in design._load(bp)["characters"] if _drawn(bdir, c.get("svg"))
            and any(not _drawn(bdir, ((c.get("views") or {}).get(v) or {}).get("svg")) for v in views.VIEWS)]


# ------------------------------------------------------------------------------------------------- kit


def _forget_library(bp: Path, cid: str, rel: str) -> None:
    def fn(b: dict) -> None:
        c = next((x for x in b["characters"] if x["id"] == cid), None)
        if c and rel in (c.get("library_drawings") or []):
            c["library_drawings"].remove(rel)

    design._update(bp, fn)


def _note_sentence(note: str | None) -> str:
    return note.strip() if note else ""


def _redraw_one(bp: Path, cfg: dict, spec: dict, note: str | None, item: dict[str, Any]) -> None:
    kind, iid = item.get("kind"), item.get("id")
    extra = f"\n\nThe creator's note on the previous drawing (change this, keep everything else): {note}" if note else ""
    forget: tuple[str, str] | None = None
    if kind == "character":
        raise ValueError("Redraw characters on the Cast drawings step")
    if kind == "angle" and item.get("height"):     # a set angle seen from below or above (decision 0041)
        h = item["height"]
        if h not in camera_height.DRAWN:
            raise ValueError(f"Unknown camera height {h!r}")
        key = f"{item['setting']}/{iid}/{h}"
        res = design.ensure_set_heights(bp, cfg, {(item["setting"], iid): [h]}, force=True,
                                        notes={key: _note_sentence(note)} if note else None)
        failed = res["failed"]
    elif kind == "height":                         # a character's drawing from below or above
        h, view = item.get("height"), item.get("view") or "front"
        if h not in camera_height.DRAWN:
            raise ValueError(f"Unknown camera height {h!r}")
        if not any(c["id"] == iid for c in design._load(bp)["characters"]):
            raise KeyError(f"character {iid}")
        res = design.ensure_height_views(bp, cfg, {iid: [(view, h)]}, force=True,
                                         notes={f"{iid}/{view}@{h}": _note_sentence(note)} if note else None)
        failed = res["failed"]
    elif kind == "angle":
        a = spec["angles"][item["setting"]][iid]
        res = design.ensure_set_angles(bp, cfg, item["setting"], angles={iid: {**a, "brief": a["brief"] + extra}}, force=True)
        failed = res["failed"]
    elif kind == "prop" and item.get("view"):      # one of the sides a shot showed it from (decision 0034)
        if iid not in (design._load(bp).get("props") or {}):
            raise KeyError(f"prop {iid}")
        key = f"{iid}/{item['view']}"
        res = design.ensure_prop_views(bp, cfg, {iid: [item["view"]]}, force=True, notes={key: note} if note else None)
        failed = res["failed"]
    elif kind == "prop":
        p = spec["props"][iid]
        res = design.ensure_props(bp, cfg, props={iid: _tuples({**p, "brief": p["brief"] + extra})}, force=True)
        failed = res["failed"]
    elif kind == "view":
        if not any(c["id"] == iid for c in design._load(bp)["characters"]):
            raise KeyError(f"character {iid}")
        view = _view_of(item)
        res = design.ensure_views(bp, cfg, characters=[iid], force=True, notes={iid: note} if note else None,
                                  views=(view,))
        failed, forget = res["failed"], (iid, f"characters/{iid}_{view}.svg")
    elif kind == "pose":
        pose = item["pose"]
        brief = ((spec.get("pose_briefs_by_char") or {}).get(iid) or {}).get(pose) or poses.POSES[pose]["brief"]
        res = design.ensure_pose_drawings(bp, cfg, iid, {pose: brief + extra}, force=True)
        failed, forget = res["failed"], (iid, f"characters/{iid}_{pose}.svg")
    else:
        raise ValueError(f"Can't redraw a {kind}")
    if failed:
        raise _failure([f"{k}: {_one_line(v)}" for k, v in failed.items()])
    if forget:
        _forget_library(bp, *forget)


def _remove_dropped(bp: Path, old: dict, spec: dict) -> None:
    """Set angles and props planned last time and not now leave the bible (their files stay on disk). A character's
    poses and views stay: they are drawings of that character, whoever made them (the plan, a redraw, the creator), and
    the storyboard may still use them. Removing them deleted a pose drawn by hand after the plan that had once listed
    the same pose name (Do Maa, 29 Nov: the lying Maa vanished from the bible mid-make)."""
    def fn(b: dict) -> None:
        for sid, angles in (old.get("angles") or {}).items():
            s = next((x for x in b["settings"] if x["id"] == sid), None)
            for name in angles:
                if s and name not in (spec["angles"].get(sid) or {}):
                    (s.get("angles") or {}).pop(name, None)
        for pid in old.get("props") or {}:
            if pid not in spec["props"]:
                (b.get("props") or {}).pop(pid, None)

    design._update(bp, fn)


def _plan_kit(raw: dict[str, Any], cfg: dict, note: str | None, bp: Path, bible: dict) -> dict:
    bdir = bp.parent
    script = stories.read_json(stories.story_dir(raw["id"]) / "script.json")
    if not isinstance(script, dict):
        raise ValueError("Write the script first")
    old_plan = stories.read_json(bdir / PLAN_FILE)
    cfg = look_drawing.apply_bible(cfg, bible)
    llm = LLM(cfg, bdir / "llm")
    heights_on = scriptgen.rule_on(scriptgen.strengths_of(cfg), camera_height.RULE)
    validate = plan_validator(bible)

    def check(plan: dict) -> None:
        repair_plan(plan)
        validate(plan)

    plan = llm.ask("studio_design_plan", _plan_variables(bible, script), schema=plan_schema(heights_on), model=cfg["model_compose"],
                   effort="medium", max_tokens=32000, validate=check, retries=2, note=note,
                   previous=old_plan if note and old_plan is not None else None)
    stories.write_json(bdir / PLAN_FILE, plan)
    return plan


PROP_SIZE = (60, 700)     # a prop's planned width and height (viewBox units), as plan_validator checks them


def repair_plan(plan: dict) -> list[str]:
    """Repairs made in code before the plan is checked: a prop's width or height outside PROP_SIZE is set to the
    nearest bound (its canvas grows or shrinks; the brief and the drawing's fill rule are unchanged). Returns notes."""
    notes = []
    for p in plan.get("props") or []:
        for dim in ("width", "height"):
            v = p.get(dim)
            if isinstance(v, (int, float)) and not PROP_SIZE[0] <= v <= PROP_SIZE[1]:
                p[dim] = int(min(max(v, PROP_SIZE[0]), PROP_SIZE[1]))
                notes.append(f"prop {p.get('id')}: {dim} {v:g} -> {p[dim]}")
    return notes


# --- what the kit still has to draw. design_spec.json is the plan; design_todo.json lists the planned pictures that
# must be drawn (again) although a drawing may exist (a changed brief); a picture leaves it once drawn. A planned
# picture with no drawing is always drawn.
TODO_FILE = "design_todo.json"
_EMPTY_TODO = {"angles": {}, "props": [], "views": [], "poses": {}}


def _read_todo(bdir: Path) -> dict:
    t = stories.read_json(bdir / TODO_FILE)
    return {**json.loads(json.dumps(_EMPTY_TODO)), **t} if isinstance(t, dict) else json.loads(json.dumps(_EMPTY_TODO))


def _done_todo(bdir: Path, angles: dict[str, list[str]] | None = None, props: list[str] | None = None,
               views: list[str] | None = None, poses_: dict[str, list[str]] | None = None) -> None:
    """Take these drawn pictures off design_todo.json (under the kit lock: other pieces update it too)."""
    def fn(t: dict) -> None:
        for k, v in _EMPTY_TODO.items():
            t.setdefault(k, type(v)())
        for sid, names in (angles or {}).items():
            left = [n for n in t["angles"].get(sid, []) if n not in names]
            t["angles"][sid] = left
            if not left:
                t["angles"].pop(sid, None)
        t["props"] = [p for p in t["props"] if p not in (props or [])]
        t["views"] = [c for c in t["views"] if c not in (views or [])]
        for cid, names in (poses_ or {}).items():
            left = [p for p in t["poses"].get(cid, []) if p not in names]
            t["poses"][cid] = left
            if not left:
                t["poses"].pop(cid, None)

    design.update_json(bdir / TODO_FILE, fn, _EMPTY_TODO)


def _read_spec(bdir: Path) -> dict | None:
    spec = stories.read_json(bdir / SPEC_FILE)
    return spec if isinstance(spec, dict) else None


def _setting(bible: dict, sid: str) -> dict:
    return next((s for s in bible["settings"] if s["id"] == sid), {})


def _pending(bdir: Path, bible: dict, spec: dict, todo: dict) -> dict:
    """The planned pictures to draw now: in the todo list, or without a drawing."""
    chars = {c["id"]: c for c in bible["characters"]}
    angles = {}
    for sid, planned in (spec.get("angles") or {}).items():
        drawn = _setting(bible, sid).get("angles") or {}
        a = {n: x for n, x in planned.items()
             if n in todo["angles"].get(sid, []) or not _drawn(bdir, (drawn.get(n) or {}).get("svg"))}
        if a:
            angles[sid] = a
    have = bible.get("props") or {}
    props = {pid: p for pid, p in (spec.get("props") or {}).items()
             if pid in todo["props"] or not _drawn(bdir, (have.get(pid) or {}).get("svg"))}
    views_ = [cid for cid in spec.get("views") or [] if cid in chars and (
        cid in todo["views"] or not _drawn(bdir, ((chars[cid].get("views") or {}).get("three_quarter") or {}).get("svg")))]
    poses_: dict[str, dict[str, str]] = {}
    for cid, names in (spec.get("poses") or {}).items():
        for pose in names:
            if cid in chars and (pose in todo["poses"].get(cid, []) or
                                 not _drawn(bdir, ((chars[cid].get("poses") or {}).get(pose) or {}).get("svg"))):
                poses_.setdefault(cid, {})[pose] = ((spec.get("pose_briefs_by_char") or {}).get(cid) or {}).get(pose) \
                    or poses.POSES[pose]["brief"]
    return {"angles": angles, "props": props, "views": views_, "poses": poses_}


def plan_kit(raw: dict[str, Any], cfg: dict, note: str | None, step: Step) -> dict:
    """The kit's planning call (studio_design_plan). Needs the bible and the directed script, no drawing.
    Reads: S/script.json, D/bible.json, the last D/design_spec.json, D/design_plan.json (shown with a note) and
    D/design_todo.json. Writes: D/design_plan.json, D/design_spec.json, D/design_todo.json (the planned pictures whose
    brief changed, added to what was still to draw), and in D/bible.json it removes the pictures planned last time and
    not now. Returns the spec."""
    bp = stories.abs_path(raw["bible"])
    bdir = bp.parent
    step("Planning the sets and props")
    spec = _to_spec(_plan_kit(raw, cfg, note, bp, design._load(bp)), bp)
    bible = design._load(bp)        # fresh: other pieces may have drawn while the plan was written
    chars = {c["id"]: c for c in bible["characters"]}

    def changed(was: Any, now: Any) -> bool:
        if isinstance(was, dict) and isinstance(now, dict):
            # a changed suggestion of heights to draw must not redraw the eye-level angle
            was = {k: v for k, v in was.items() if k != "heights"}
            now = {k: v for k, v in now.items() if k != "heights"}
        return was is not None and was != now

    with design.kit_lock(bdir):
        prev = _read_spec(bdir) or {}
        old_todo = _read_todo(bdir)
        todo = json.loads(json.dumps(_EMPTY_TODO))
        for sid, angles in spec["angles"].items():
            names = [n for n, a in angles.items()
                     if changed((prev.get("angles") or {}).get(sid, {}).get(n), a) or n in old_todo["angles"].get(sid, [])]
            if names:
                todo["angles"][sid] = names
        todo["props"] = [pid for pid, p in spec["props"].items()
                         if changed((prev.get("props") or {}).get(pid), p) or pid in old_todo["props"]]
        todo["views"] = [cid for cid in spec["views"] if cid in old_todo["views"]]
        for cid, names in spec["poses"].items():
            for pose in names:
                was = ((prev.get("pose_briefs_by_char") or {}).get(cid) or {}).get(pose)
                if changed(was, spec["pose_briefs_by_char"][cid][pose]) or pose in old_todo["poses"].get(cid, []):
                    todo["poses"].setdefault(cid, []).append(pose)
        # poses and views drawn already (e.g. copied from the library) stay out of the spec unless planned before
        for cid in list(spec["poses"]):
            keep = [p for p in spec["poses"][cid]
                    if p in todo["poses"].get(cid, []) or p in (prev.get("poses") or {}).get(cid, [])
                    or not _drawn(bdir, (((chars.get(cid) or {}).get("poses") or {}).get(p) or {}).get("svg"))]
            for p in spec["poses"][cid]:
                if p not in keep:
                    del spec["pose_briefs_by_char"][cid][p]
            if keep:
                spec["poses"][cid] = keep
            else:
                del spec["poses"][cid]
                spec["pose_briefs_by_char"].pop(cid, None)
        spec["views"] = [cid for cid in spec["views"] if cid in todo["views"] or cid in (prev.get("views") or [])
                         or not _drawn(bdir, (((chars.get(cid) or {}).get("views") or {}).get("three_quarter") or {}).get("svg"))]
        stories.write_json(bdir / SPEC_FILE, spec)
        stories.write_json(bdir / TODO_FILE, todo)
        _remove_dropped(bp, prev, spec)
    return spec


def _jobs_result(jobs: list[tuple[Callable[[], dict], Callable[[str], str]]]) -> list[str]:
    """Run drawing jobs at once; "label: error" for every picture that failed."""
    failed: list[str] = []
    if not jobs:
        return failed
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = [(ex.submit(fn), label) for fn, label in jobs]
        for fut, label in futs:
            try:
                failed += [f"{label(k)}: {_one_line(v)}" for k, v in fut.result()["failed"].items()]
            except Exception as exc:  # noqa: BLE001
                failed.append(_one_line(exc))
    return failed


def _sets_props(raw: dict[str, Any], cfg: dict, step: Step, only: tuple[str, ...] = ("sets", "props")) -> list[str]:
    bp = stories.abs_path(raw["bible"])
    bdir = bp.parent
    spec = _read_spec(bdir)
    if spec is None:
        raise ValueError("Plan the sets and props first")
    todo = _pending(bdir, design._load(bp), spec, _read_todo(bdir))
    angles = todo["angles"] if "sets" in only else {}
    props = todo["props"] if "props" in only else {}
    jobs: list[tuple[Callable[[], dict], Callable[[str], str]]] = []

    def props_job() -> dict:
        res = design.ensure_props(bp, cfg, props={k: _tuples(v) for k, v in props.items()}, force=True)
        _done_todo(bdir, props=[k for k in props if k not in res["failed"]])
        return res

    def angles_job(sid: str, a: dict) -> dict:
        res = design.ensure_set_angles(bp, cfg, sid, angles=a, force=True)
        _done_todo(bdir, angles={sid: [n for n in a if n not in res["failed"]]})
        return res

    if props:
        jobs.append((props_job, lambda k: f"prop {k}"))
    for sid, a in angles.items():
        jobs.append((lambda sid=sid, a=a: angles_job(sid, a),
                     lambda k, sid=sid: stories.picture_label({"kind": "angle", "setting": sid, "id": k})))
    return _jobs_result(jobs)


def draw_sets_props(raw: dict[str, Any], cfg: dict, step: Step, only: tuple[str, ...] = ("sets", "props")) -> None:
    """Draw the planned set angles and props that are new, changed or missing, all at once. Needs only the plan (no
    character drawing: a prop is drawn next to the first drawn character for scale and style, or with a note when
    none is drawn yet; `only=("sets",)` leaves the props for later).
    Reads: D/design_spec.json, D/design_todo.json, D/bible.json. Writes: D/sets/<setting>_<angle>.svg,
    D/props/<id>.svg; in D/bible.json only settings[<setting>].angles[<angle>] and props[<id>] of what it drew; takes
    them off D/design_todo.json. Raises StageError naming every picture that failed (the others stay saved)."""
    failed = _sets_props(raw, cfg, step, only)
    if failed:
        raise _failure(failed)


def _character_extras(raw: dict[str, Any], cfg: dict, cid: str, step: Step,
                      views_: tuple[str, ...] = ()) -> list[str]:
    bp = stories.abs_path(raw["bible"])
    bdir = bp.parent
    bible = design._load(bp)
    c = next((x for x in bible["characters"] if x["id"] == cid), None)
    if c is None:
        raise KeyError(f"character {cid}")
    if not _drawn(bdir, c.get("svg")):
        raise ValueError(f"Draw {c.get('name') or cid} first")
    spec = _read_spec(bdir) or {}
    todo = _pending(bdir, bible, spec, _read_todo(bdir))
    briefs = todo["poses"].get(cid) or {}
    planned_view = cid in todo["views"]
    extra = tuple(v for v in views_ if v != "three_quarter" or not planned_view)
    jobs: list[tuple[Callable[[], dict], Callable[[str], str]]] = []

    def views_job() -> dict:
        res = design.ensure_views(bp, cfg, characters=[cid], force=True)
        if design.view_key(cid, "three_quarter") not in res["failed"]:
            _done_todo(bdir, views=[cid])
            _forget_library(bp, cid, f"characters/{cid}_three_quarter.svg")
        return res

    def poses_job() -> dict:
        res = design.ensure_pose_drawings(bp, cfg, cid, briefs, force=True)
        done = [p for p in briefs if design.pose_key(cid, p) not in res["failed"]]
        _done_todo(bdir, poses_={cid: done})
        for p in done:
            _forget_library(bp, cid, f"characters/{cid}_{p}.svg")
        return res

    if planned_view:
        jobs.append((views_job, _view_label))
    if extra:          # other angles asked for by name: drawn when missing
        jobs.append((lambda: design.ensure_views(bp, cfg, characters=[cid], views=extra), _view_label))
    if briefs:
        jobs.append((poses_job, lambda k: k))
    return _jobs_result(jobs)


def draw_character_extras(raw: dict[str, Any], cfg: dict, cid: str, step: Step, views: tuple[str, ...] = ()) -> None:
    """Draw one character's planned poses and three-quarter view that are new, changed or missing, at once, plus the
    other angles named in `views` that it lacks. Needs only that character's front drawing (and the plan, for poses).
    Reads: D/design_spec.json, D/design_todo.json, D/bible.json, D/characters/<id>.svg. Writes:
    D/characters/<id>_<pose|view>.svg (a side view's rig too); in D/bible.json only characters[<id>].poses[<pose>] and
    .views[<view>] (and the pose sheet's previews entry); takes them off D/design_todo.json. Raises StageError naming
    every picture that failed."""
    failed = _character_extras(raw, cfg, cid, step, views)
    if failed:
        raise _failure(failed)


def run_kit(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    """Plan the sets, props, poses and views with Claude and draw what's new or changed; or redraw one picture.
    The same as plan_kit, then draw_sets_props and every character's draw_character_extras at the same time."""
    bp = stories.abs_path(raw["bible"])
    bdir, bible = bp.parent, design._load(bp)
    if any(not _drawn(bdir, c.get("svg")) for c in bible["characters"]):
        raise ValueError("Draw the cast first")
    if item is not None:
        old = _read_spec(bdir)
        if old is None:
            raise ValueError("Run Sets and props first")
        step(f"Redrawing {stories.picture_label(item)}")
        _redraw_one(bp, cfg, old, note, item)
        return
    spec = plan_kit(raw, cfg, note, step)
    todo = _pending(bdir, design._load(bp), spec, _read_todo(bdir))
    n_angles = sum(len(a) for a in todo["angles"].values())
    n_poses = sum(len(p) for p in todo["poses"].values())
    if not (n_angles or todo["props"] or todo["views"] or n_poses):
        step("Everything in the plan is already drawn")
        return
    step("Drawing " + _summary(n_angles, len(todo["props"]), len(todo["views"]), n_poses))
    cids = [c["id"] for c in bible["characters"] if c["id"] in todo["views"] or c["id"] in todo["poses"]]
    jobs: list[Callable[[], list[str]]] = []
    if n_angles or todo["props"]:
        jobs.append(lambda: _sets_props(raw, cfg, step))
    jobs += [lambda cid=cid: _character_extras(raw, cfg, cid, step) for cid in cids]
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, len(jobs))) as ex:
        for fut in [ex.submit(fn) for fn in jobs]:
            try:
                failed += fut.result()
            except Exception as exc:  # noqa: BLE001
                failed.append(_one_line(exc))
    if failed:
        raise _failure(failed)


# ------------------------------------------------------------------------------- drawing what a plan uses


def _need_list(needs: dict | list) -> tuple[list, list, list]:
    """needs: {"characters": [(id, pose, view)], "props": [id], "sets": [(setting, angle)]} (dicts with those keys
    work too) -> (characters, props, sets) as tuples."""
    if not isinstance(needs, dict):
        raise ValueError("needs: {'characters': [...], 'props': [...], 'sets': [...]}")
    chars = []
    for x in needs.get("characters") or []:
        cid, pose, view = (x.get("id") or x.get("character"), x.get("pose"), x.get("view")) if isinstance(x, dict) else tuple(x)
        chars.append((cid, pose or "standing", view or "front"))
    props = [x.get("id") if isinstance(x, dict) else x for x in needs.get("props") or []]
    sets = [(x.get("setting"), x.get("angle")) if isinstance(x, dict) else tuple(x) for x in needs.get("sets") or []]
    return chars, props, sets


def ensure_for_plan(raw: dict[str, Any], cfg: dict, needs: dict, step: Step) -> dict:
    """Draw only what a storyboard uses and the kit lacks, all at once: character poses and turned views, props and
    set angles. A pose is drawn from its brief in the kit plan, else the catalogue's (poses.POSES), and is added to
    the plan so the Kit page shows it; a pose is drawn facing as the catalogue says (its `view` is not used); props
    and set angles must be in the kit plan. Never raises for a picture: returns {"drawn": [label], "had": [label],
    "failed": {label: error}} so the caller can fall back (front / standing / another angle).
    Reads: D/bible.json, D/design_spec.json, the characters' fronts. Writes: the pictures and their bible entries as
    draw_sets_props and draw_character_extras do; D/design_spec.json (poses added)."""
    bp = stories.abs_path(raw["bible"])
    bdir = bp.parent
    bible = design._load(bp)
    chars = {c["id"]: c for c in bible["characters"]}
    spec = _read_spec(bdir) or {}
    want_c, want_p, want_s = _need_list(needs)
    out: dict[str, Any] = {"drawn": [], "had": [], "failed": {}}
    views_by: dict[str, list[str]] = {}
    poses_by: dict[str, dict[str, str]] = {}
    for cid, pose, view in want_c:
        c = chars.get(cid)
        label = f"{cid} {pose if pose != 'standing' else views.LABELS.get(view, view).lower()}"
        if c is None:
            out["failed"][label] = f"no character {cid!r} in the bible"
            continue
        if not _drawn(bdir, c.get("svg")):
            out["failed"][label] = f"{c.get('name') or cid} isn't drawn yet"
            continue
        if pose != "standing":
            if pose not in poses.POSES:
                out["failed"][label] = f"unknown pose {pose!r}"
            elif _drawn(bdir, ((c.get("poses") or {}).get(pose) or {}).get("svg")) or rigmod.bible_stances(c).count(pose):
                out["had"].append(label)
            else:
                poses_by.setdefault(cid, {})[pose] = (((spec.get("pose_briefs_by_char") or {}).get(cid) or {}).get(pose)
                                                      or poses.POSES[pose]["brief"])
            continue
        if view == "front":
            out["had"].append(label)
        elif view not in views.VIEWS:
            out["failed"][label] = f"unknown view {view!r}"
        elif _drawn(bdir, ((c.get("views") or {}).get(view) or {}).get("svg")):
            out["had"].append(label)
        elif view not in views_by.get(cid, []):
            views_by.setdefault(cid, []).append(view)
    have_props = bible.get("props") or {}
    props_todo = {}
    for pid in dict.fromkeys(want_p):
        if _drawn(bdir, (have_props.get(pid) or {}).get("svg")):
            out["had"].append(f"prop {pid}")
        elif pid in (spec.get("props") or {}):
            props_todo[pid] = _tuples(spec["props"][pid])
        else:
            out["failed"][f"prop {pid}"] = "not in the kit plan"
    sets_todo: dict[str, dict] = {}
    for sid, name in dict.fromkeys(want_s):
        label = stories.picture_label({"kind": "angle", "setting": sid, "id": name})
        if _drawn(bdir, ((_setting(bible, sid).get("angles") or {}).get(name) or {}).get("svg")):
            out["had"].append(label)
        elif name in ((spec.get("angles") or {}).get(sid) or {}):
            sets_todo.setdefault(sid, {})[name] = spec["angles"][sid][name]
        else:
            out["failed"][label] = "not in the kit plan"
    if poses_by:
        def add(s: dict) -> None:
            for cid, briefs in poses_by.items():
                names = s.setdefault("poses", {}).setdefault(cid, [])
                for pose, brief in briefs.items():
                    if pose not in names:
                        names.append(pose)
                    s.setdefault("pose_briefs_by_char", {}).setdefault(cid, {}).setdefault(pose, brief)
        if spec:
            design.update_json(bdir / SPEC_FILE, add)

    jobs: list[tuple[Callable[[], dict], Callable[[str], str], list[str]]] = []
    for cid, vs in views_by.items():
        jobs.append((lambda cid=cid, vs=vs: design.ensure_views(bp, cfg, characters=[cid], views=tuple(vs)), _view_label,
                     [_view_label(design.view_key(cid, v)) for v in vs]))
    for cid, briefs in poses_by.items():
        jobs.append((lambda cid=cid, briefs=briefs: design.ensure_pose_drawings(bp, cfg, cid, briefs), lambda k: k,
                     [design.pose_key(cid, p) for p in briefs]))
    if props_todo:
        jobs.append((lambda: design.ensure_props(bp, cfg, props=props_todo), lambda k: f"prop {k}",
                     [f"prop {k}" for k in props_todo]))
    for sid, a in sets_todo.items():
        lab = lambda k, sid=sid: stories.picture_label({"kind": "angle", "setting": sid, "id": k})  # noqa: E731
        jobs.append((lambda sid=sid, a=a: design.ensure_set_angles(bp, cfg, sid, angles=a), lab, [lab(k) for k in a]))
    n = sum(len(j[2]) for j in jobs)
    if not n:
        return out
    step(f"Drawing {n} picture{'' if n == 1 else 's'} the storyboard uses")
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = [(ex.submit(fn), label, names) for fn, label, names in jobs]
        for fut, label, names in futs:
            try:
                failed = {label(k): _one_line(v) for k, v in fut.result()["failed"].items()}
            except Exception as exc:  # noqa: BLE001
                failed = {nm: _one_line(exc) for nm in names}
            out["failed"].update(failed)
            out["drawn"] += [nm for nm in names if nm not in failed]
    return out


# ------------------------------------------------------------------------------------------------- the view


def _lineup_view(bdir: Path, c: dict, url) -> CastLineup | None:
    """The candidates this character was chosen from, when it was built from the look's own drawings."""
    if not isinstance(c.get("lineup"), dict):
        return None
    rel = f"characters/{c['id']}_lineup"
    data = stories.read_json(bdir / rel / LINEUP)
    if not isinstance(data, dict):
        return None
    cands = []
    for r in data.get("candidates") or []:
        base = re.sub(r"^r\d+-", "", str(r.get("base") or ""))
        note = (r.get("problems") or [None])[0] if not r.get("fit") else r.get("idea")
        cands.append(CastCandidate(id=str(r.get("id")), src=url(f"{rel}/{r.get('id')}.svg"), built_from=library.humanize(base),
                                   fit=bool(r.get("fit")), note=note, score=r.get("score")))
    return CastLineup(picture=url(f"{rel}/lineup.png"), picked=c["lineup"].get("picked"), candidates=cands)


def design_view(story_id: str) -> StoryDesign:
    """Every picture of the story's design kit: drawn, or planned and not drawn yet (src None)."""
    raw = stories.load_raw(story_id)
    bp = stories.abs_path(raw["bible"]) if raw.get("bible") else None
    bible = stories.read_json(bp) if bp else None
    if not isinstance(bible, dict):
        raise KeyError(f"{story_id} has no story bible yet")
    bdir = bp.parent
    spec = stories.read_json(bdir / SPEC_FILE)
    spec = spec if isinstance(spec, dict) else None
    sp = spec or {}

    def url(rel: str | None) -> str | None:
        path = bdir / rel if rel else None
        if not path or not path.is_file():
            return None
        try:
            return f"/files/work/{path.relative_to(stories.WORK).as_posix()}?v={int(path.stat().st_mtime)}"
        except ValueError:
            return None

    characters = []
    for c in bible["characters"]:
        cid, lib = c["id"], c.get("library_drawings") or []
        front = Drawing(ref={"kind": "character", "id": cid}, label="Front", src=url(c.get("svg")),
                        from_library=c.get("svg") in lib)
        extras = []
        for view in views.VIEWS:
            entry = (c.get("views") or {}).get(view)
            if entry or (view == "three_quarter" and cid in (sp.get("views") or [])):
                rel = (entry or {}).get("svg")
                extras.append(Drawing(ref={"kind": "view", "id": cid, "view": view}, label=views.LABELS[view],
                                      src=url(rel), from_library=rel in lib if rel else False,
                                      joints=_joints_text(entry) if view in design.RIGGED_VIEWS else None))
        for h in camera_height.DRAWN:               # drawings from below and above (decision 0041)
            for view in ("front", *views.VIEWS):
                e = camera_height.char_entry(c, view, h)
                if e:
                    eye = (c.get("views") or {}).get(view) if view != "front" else c
                    extras.append(Drawing(ref={"kind": "height", "id": cid, "view": view, "height": h},
                                          label=f"{views.LABELS[view]} · {camera_height.LABELS[h]}", src=url(e.get("svg")),
                                          joints=_joints_text(e) if (eye or {}).get("hose") else None))
        for pose in POSE_NAMES:
            entry = (c.get("poses") or {}).get(pose)
            if entry or pose in (sp.get("poses") or {}).get(cid, []):
                rel = (entry or {}).get("svg")
                brief = ((sp.get("pose_briefs_by_char") or {}).get(cid) or {}).get(pose)
                extras.append(Drawing(ref={"kind": "pose", "id": cid, "pose": pose}, label=pose.capitalize(),
                                      src=url(rel), brief=brief, from_library=rel in lib if rel else False))
        drag = c.get("drag") if isinstance(c.get("drag"), dict) else None
        parts: list[str] = []
        for pid in [*((drag or {}).get("parts") or []), *[i for v in ((drag or {}).get("views") or {}).values() for i in v],
                    *[i for v in ((drag or {}).get("poses") or {}).values() for i in v]]:
            if pid not in parts:
                parts.append(pid)
        if not drag:      # drawn with floppy parts from the start: the rig entries say which
            for e in [(c.get("views") or {}).get("front") or {}, *((c.get("views") or {}).get(v) or {} for v in views.VIEWS),
                      *((c.get("poses") or {}).get(p) or {} for p in POSE_NAMES)]:
                for p in ((e.get("rig") or {}).get("drag") or []):
                    if p.get("id") and p["id"] not in parts:
                        parts.append(p["id"])
        failed = list(((drag or {}).get("failed") or {}).values())
        characters.append(DesignCharacter(
            drag_parts=parts, drag_checked=drag is not None, drag_note=_one_line(failed[0]) if failed else None,
            id=cid, name=c.get("name", ""), role=c.get("role", ""), library_id=c.get("library_id"),
            palette=[str(v) for v in (c.get("palette") or {}).values()], front=front, extras=extras,
            lineup=_lineup_view(bdir, c, url), test_video=url(character_demo.clip_file(cid))))

    sets = []
    for s in bible["settings"]:
        sid, planned, drawn = s["id"], (sp.get("angles") or {}).get(s["id"]) or {}, s.get("angles") or {}
        names = [*planned, *[n for n in drawn if n not in planned]]
        angles = []
        for n in names:
            a = drawn.get(n) or {}
            angles.append(Drawing(ref={"kind": "angle", "id": n, "setting": sid}, label=library.humanize(n),
                                  src=url(a.get("svg")), brief=(planned.get(n) or {}).get("brief")))
            for h in camera_height.DRAWN:             # the same angle seen from below / above (decision 0041)
                e = camera_height.set_entry(a, h)
                if e or h in (a.get("heights_planned") or (planned.get(n) or {}).get("heights") or []):
                    angles.append(Drawing(
                        ref={"kind": "angle", "id": n, "setting": sid, "height": h},
                        label=f"{library.humanize(n)} · {camera_height.LABELS[h]}", src=url((e or {}).get("svg")),
                        brief=None if e else "Drawn when a shot uses it, or now with Redraw"))
        sets.append(DesignSet(id=sid, name=s.get("name", ""), description=s.get("description", ""), angles=angles))

    planned_props, drawn_props = sp.get("props") or {}, bible.get("props") or {}
    props = []
    for pid in [*planned_props, *[p for p in drawn_props if p not in planned_props]]:
        name = (planned_props.get(pid) or {}).get("name") or library.humanize(pid)
        props.append(Drawing(ref={"kind": "prop", "id": pid}, label=name,
                             src=url((drawn_props.get(pid) or {}).get("svg")), brief=(planned_props.get(pid) or {}).get("brief")))
        # the other sides a storyboard needed (decision 0034), each redrawable on its own
        for view in prop_angles.VIEWS:
            e = ((drawn_props.get(pid) or {}).get("views") or {}).get(view)
            if e:
                props.append(Drawing(ref={"kind": "prop", "id": pid, "view": view},
                                     label=f"{name} · {design.PROP_VIEW_LABELS[view][0].replace(', facing right', '')}",
                                     src=url(e.get("svg"))))
    alike = [str(a.get("text")) for a in ((bible.get("cast_check") or {}).get("alike") or []) if a.get("text")]
    return StoryDesign(characters=characters, sets=sets, props=props, planned=spec is not None, alike=alike)


# ------------------------------------------------------------------------------- animation test (character_demo.py)


def start_character_test(story_id: str, cid: str) -> Task:
    """Start rendering one character's animation test (every move the kit can make with it, labelled)."""
    raw = stories.load_raw(story_id)
    bp = stories.abs_path(raw["bible"]) if raw.get("bible") else None
    bible = stories.read_json(bp) if bp else None
    if not isinstance(bible, dict):
        raise KeyError(f"{story_id} has no story bible yet")
    c = next((x for x in bible.get("characters") or [] if x.get("id") == cid), None)
    if c is None:
        raise KeyError(f"character {cid}")
    name = c.get("name") or cid
    if not _drawn(bp.parent, c.get("svg")):
        raise stories.Conflict(f"{name} isn't drawn yet")
    return tasks.create("character_test", f"Animation test · {name}", {"story": story_id, "character": cid})


def run_character_test(task: dict, cfg: dict, step: Step) -> dict[str, Any]:
    p = task["params"]
    raw = stories.load_raw(p["story"])
    character_demo.make(stories.abs_path(raw["bible"]), p["character"], stories.story_cfg(cfg, raw), step)
    return {"kind": "story", "id": p["story"], "step": "cast"}
