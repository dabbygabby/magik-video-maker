"""Looks v2, phase 1: learn a look by recreating one reference screenshot as an SVG.

The loop measures with code and refines the picture part by part in close-up:
- analyse the screenshots (ten layers + what is absent + the pick), crop the art, fit it to a 1080 x canvas_h canvas, and
  ask for the app-interface overlays, grid measurements and 3-5 close-up regions (`analysis.json`, `"v": 2`);
- a **whole** round draws (or re-lays) the full SVG, every region in its own `<g id="r-<id>">`;
- a **detail** round refines each region in a zoomed close-up while everything else stays frozen, keeping the best
  version of each region (the baseline counts), then splices the winners back into the SVG;
- every round is compared with the reference by code (side by side, heat map, colour shares) and critiqued with a
  checklist.

Files under `library/looks/<id>/`: `analysis.json`, `recreation/reference.png` (the art crop), `reference_fit.png`,
`reference_grid.png`, per round `round_<n>.svg|png|json`, `_compare.png`, `_diff.png` and, for detail rounds,
`round_<n>_<region>_ref.png` / `_ours.png`, and `recreation/state.json` (`{"approved_round": int | null}`). The v1 files
(look.md, style.json, render.json, sample/) are not touched; phase 2 regenerates them from the approved round.
"""
from __future__ import annotations

import json
import re
import shutil
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from reelgen import fonts as gfonts
from reelgen import preview
from reelgen.config import ROOT
from reelgen.llm import LLM
from reelgen.studio import library, look_measure, tasks
from reelgen.studio.library import read_json
from reelgen.studio.looks import HEX6, Step, _draft, _meta, _url, _write_item, _write_json, look_dir
from reelgen.studio.schemas import (LookLayer, LookRecreation, RecreationCheck, RecreationRegion, RecreationRound,
                                    RecreationScore, Task)

ANALYSIS_LAYERS = ["framing", "characters", "line", "attitude", "shading", "colour", "light", "backgrounds", "titles",
                   "motion"]
CRITIQUE_LAYERS = ["framing", "characters", "shading", "colour", "light", "backgrounds", "titles"]
RULE_LAYERS = ["line", "attitude", "shading", "characters"]
CHECK_ITEMS = ["sharp_corners", "stiff", "expression", "invented", "simplified", "proportions", "gaps"]
ANALYSIS_VERSION = 2
MAX_SVG_BYTES = 80 * 1024
MAX_SPLICED_BYTES = 220 * 1024      # a drawing with detail fragments spliced in may outgrow the first draft
MAX_FRAGMENT_BYTES = 24 * 1024
CANVAS_W = 1080
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
ALLOWED = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon", "text", "tspan", "defs",
           "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern"}
BANNED = {"image", "use", "script", "style", "foreignObject", "filter"}
KEBAB = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
DIFF_NOTE = ("The third image is our recreation with a red heat map where it differs most from the reference "
             "(the app interface areas are excluded).")


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


_S = {"type": "string"}
_N = {"type": "number"}
_STRS = {"type": "array", "items": _S}
_BOX = {"type": "array", "items": _N}
_CHECKLIST = {"type": "array", "items": _obj({"item": _S, "ok": {"type": "boolean"}, "note": _S})}

ANALYSIS_SCHEMA = _obj({
    "summary": _S,
    "layers": {"type": "array", "items": _obj({"name": _S, "findings": _STRS})},
    "absent": _STRS,
    "fonts": {"type": "array", "items": _obj({"role": _S, "family": _S, "weight": _N, "italic": {"type": "boolean"},
                                              "like": _S})},
    "palette": {"type": "array", "items": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}},
    "pick": _obj({"index": {"type": "integer"}, "why": _S, "art_box": _BOX, "ignore": _S, "must_capture": _STRS}),
})

REGIONS_SCHEMA = _obj({
    "overlays": {"type": "array", "items": _BOX},
    "measurements": _STRS,
    "regions": {"type": "array", "items": _obj({"id": _S, "what": _S, "box": _BOX, "parts": _STRS})},
})

CRITIQUE_SCHEMA = _obj({
    "checklist": _CHECKLIST,
    "scores": {"type": "array", "items": _obj({"layer": _S, "score": _N, "note": _S})},
    "overall": _N,
    "differences": _STRS,
    "keep": _STRS,
    "verdict": {"type": "string", "enum": ["match", "close", "off"]},
})

CHECK_SCHEMA = _obj({
    "checklist": _CHECKLIST,
    "score": _N,
    "differences": _STRS,
    "verdict": {"type": "string", "enum": ["match", "close", "off"]},
})

RECREATE_SCHEMA = _obj({"svg": _S, "notes": _S})
DETAIL_SCHEMA = _obj({"fragments": {"type": "array", "items": _obj({"id": _S, "svg": _S})}, "notes": _S})


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# --------------------------------------------------------------------------- validators


def validate_analysis(data: Any, count: int) -> None:
    """Raise ValueError (so LLM.ask retries) when the breakdown breaks a rule the schema can't express."""
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    if not str(data.get("summary") or "").strip():
        raise ValueError("`summary` is empty")
    names = [(x or {}).get("name") for x in data.get("layers") or [] if isinstance(x, dict)]
    if names != ANALYSIS_LAYERS:
        raise ValueError(f"`layers` must be exactly these ten, in this order: {', '.join(ANALYSIS_LAYERS)}")
    for x in data["layers"]:
        if not x.get("findings"):
            raise ValueError(f"layer {x['name']} has no findings")
    absent = data.get("absent")
    if not isinstance(absent, list) or not 1 <= len(absent) <= 12 or not all(isinstance(a, str) and a.strip() for a in absent):
        raise ValueError("`absent` must list what this look does not have (4-8 short strings)")
    fonts = data.get("fonts")
    if not isinstance(fonts, list) or len(fonts) > 6 or not all(
            isinstance(f, dict) and isinstance(f.get("family"), str) and f["family"].strip() for f in fonts):
        raise ValueError("`fonts` must list at most 6 typefaces as {role, family, weight, italic, like}")
    pal = data.get("palette")
    if not isinstance(pal, list) or not pal or not all(HEX6.match(str(c)) for c in pal):
        raise ValueError("`palette` must be a list of #rrggbb colours")
    pick = data.get("pick")
    if not isinstance(pick, dict):
        raise ValueError("`pick` is missing")
    idx = pick.get("index")
    if not isinstance(idx, int) or isinstance(idx, bool) or not 1 <= idx <= count:
        raise ValueError(f"pick.index must be a screenshot number from 1 to {count}")
    box = pick.get("art_box")
    if not isinstance(box, list) or len(box) != 4 or not all(_num(v) for v in box):
        raise ValueError("pick.art_box must be four numbers [x0, y0, x1, y1]")
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError("pick.art_box must be fractions with 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
    mc = pick.get("must_capture")
    if not isinstance(mc, list) or not 3 <= len(mc) <= 10 or not all(isinstance(m, str) and m.strip() for m in mc):
        raise ValueError("pick.must_capture must list 3 to 10 specific things")
    if not isinstance(pick.get("ignore"), str):
        raise ValueError("pick.ignore must be a string")


def _clean_box(box: Any, canvas_h: int, what: str, slack: float = 60.0) -> list[float]:
    """A [x0, y0, x1, y1] in canvas units; coordinates a little outside the canvas are clamped, far outside is an error."""
    if not isinstance(box, list) or len(box) != 4 or not all(_num(v) for v in box):
        raise ValueError(f"{what}: the box must be four numbers [x0, y0, x1, y1] in canvas units")
    x0, y0, x1, y1 = (float(v) for v in box)
    if x0 < -slack or y0 < -slack or x1 > CANVAS_W + slack or y1 > canvas_h + slack:
        raise ValueError(f"{what}: the box {box} is outside the {CANVAS_W} x {canvas_h} canvas")
    x0, x1 = max(0.0, x0), min(float(CANVAS_W), x1)
    y0, y1 = max(0.0, y0), min(float(canvas_h), y1)
    if not (x0 < x1 and y0 < y1):
        raise ValueError(f"{what}: the box needs x0 < x1 and y0 < y1")
    return [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)]


def clean_regions(data: Any, canvas_h: int) -> dict:
    """The regions answer with every box clamped into the canvas (a new dict); ValueError for what can't be fixed."""
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    overlays = data.get("overlays")
    if not isinstance(overlays, list) or len(overlays) > 8:
        raise ValueError("`overlays` must be a list of at most 8 boxes")
    ov = [_clean_box(b, canvas_h, f"overlay {i}") for i, b in enumerate(overlays, 1)]
    meas = data.get("measurements")
    if not isinstance(meas, list) or not meas or not all(isinstance(m, str) and m.strip() for m in meas):
        raise ValueError("`measurements` must list the measurements as strings")
    regions = data.get("regions")
    if not isinstance(regions, list) or not 2 <= len(regions) <= 6:
        raise ValueError("`regions` must list 2 to 6 parts")
    out, seen = [], []
    for i, r in enumerate(regions, 1):
        if not isinstance(r, dict):
            raise ValueError(f"region {i} must be an object")
        rid = r.get("id")
        if not isinstance(rid, str) or not KEBAB.match(rid):
            raise ValueError(f"region id {rid!r} must be kebab-case (lowercase letters, digits and dashes)")
        if rid in seen:
            raise ValueError(f"region id {rid!r} is used twice")
        for other in seen:
            if rid.startswith(other + "-") or other.startswith(rid + "-"):
                raise ValueError(f"region ids {other!r} and {rid!r} would share group names; rename one")
        seen.append(rid)
        parts = r.get("parts")
        if not isinstance(parts, list) or not all(isinstance(x, str) for x in parts):
            raise ValueError(f"region {rid}: `parts` must be a list of short names")
        out.append({"id": rid, "what": str(r.get("what") or "").strip(),
                    "box": _clean_box(r.get("box"), canvas_h, f"region {rid}"), "parts": list(parts)})
    return {"overlays": ov, "measurements": [m.strip() for m in meas], "regions": out}


def validate_regions(data: Any, canvas_h: int) -> None:
    """Validate and, where it is only a little off, clamp the boxes in place."""
    clean = clean_regions(data, canvas_h)
    data["overlays"], data["regions"] = clean["overlays"], clean["regions"]


def _validate_checklist(data: dict) -> None:
    cl = data.get("checklist")
    if not isinstance(cl, list) or [(c or {}).get("item") for c in cl if isinstance(c, dict)] != CHECK_ITEMS:
        raise ValueError(f"`checklist` must have exactly these items, in this order: {', '.join(CHECK_ITEMS)}")
    for c in cl:
        if not isinstance(c.get("ok"), bool):
            raise ValueError(f"checklist item {c.get('item')}: `ok` must be true or false")


def validate_critique(data: Any) -> None:
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    _validate_checklist(data)
    scores = data.get("scores")
    if not isinstance(scores, list) or [(s or {}).get("layer") for s in scores if isinstance(s, dict)] != CRITIQUE_LAYERS:
        raise ValueError(f"`scores` must cover exactly these layers, in this order: {', '.join(CRITIQUE_LAYERS)}")
    for s in scores:
        if not _num(s.get("score")) or not 0 <= s["score"] <= 10:
            raise ValueError(f"score for {s.get('layer')} must be a number from 0 to 10")
    if not _num(data.get("overall")) or not 0 <= data["overall"] <= 10:
        raise ValueError("`overall` must be a number from 0 to 10")
    diffs = data.get("differences")
    if not isinstance(diffs, list) or not 1 <= len(diffs) <= 10:
        raise ValueError("`differences` must list 1 to 10 fixes")
    if data.get("verdict") not in ("match", "close", "off"):
        raise ValueError("`verdict` must be match, close or off")


def validate_check(data: Any) -> None:
    """The close-up check of one region."""
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    _validate_checklist(data)
    if not _num(data.get("score")) or not 0 <= data["score"] <= 10:
        raise ValueError("`score` must be a number from 0 to 10")
    diffs = data.get("differences")
    if not isinstance(diffs, list) or len(diffs) > 8 or not all(isinstance(x, str) for x in diffs):
        raise ValueError("`differences` must list up to 6 fixes as strings")
    if data.get("verdict") not in ("match", "close", "off"):
        raise ValueError("`verdict` must be match, close or off")


# --------------------------------------------------------------------------- the SVG gate


def _element_problems(root: ET.Element, allowed: set[str]) -> list[str]:
    probs: list[str] = []
    bad_tags: set[str] = set()
    bad_attrs: set[str] = set()
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if tag in BANNED:
            bad_tags.add(tag)
        elif tag not in allowed:
            bad_tags.add(tag or "?")
        for k, v in el.attrib.items():
            name = k.rsplit("}", 1)[-1].lower()
            if name == "class":
                bad_attrs.add("class")
            elif name == "href":
                bad_attrs.add("href")
            elif name.startswith("on"):
                bad_attrs.add(k)
            if re.search(r"url\(\s*['\"]?\s*(https?:|//)", v, re.I) or (re.match(r"\s*https?://", v) and name != "xmlns"):
                bad_attrs.add("an external URL")
    if bad_tags:
        probs.append("remove these elements, they are not allowed: " + ", ".join(f"<{t}>" for t in sorted(bad_tags))
                     + ". Use only " + ", ".join(sorted(allowed)))
    if bad_attrs:
        probs.append("remove these attributes: " + ", ".join(sorted(bad_attrs))
                     + " (no classes, links, event handlers or external references)")
    return probs


def check_recreation_svg(svg: str, canvas_h: int = 1920, region_ids: list[str] | None = None,
                         max_bytes: int = MAX_SVG_BYTES) -> list[str]:
    """Problems with a recreation drawing, each a short sentence the model can act on (empty when it is fine)."""
    if len(svg.encode("utf-8")) > max_bytes:
        return [f"the SVG is {len(svg.encode('utf-8')) // 1024} KB; keep it under {max_bytes // 1024} KB "
                "(fewer tiny background details)"]
    try:
        root = ET.fromstring(svg.strip())
    except ET.ParseError as exc:
        return [f"the SVG is not valid XML ({exc}); return one well-formed <svg> element"]
    if root.tag.rsplit("}", 1)[-1] != "svg":
        return ["the root element must be <svg>"]
    probs: list[str] = []
    viewbox = f"0 0 {CANVAS_W} {canvas_h}"
    if " ".join((root.get("viewBox") or "").replace(",", " ").split()) != viewbox:
        probs.append(f'the root must have viewBox="{viewbox}"')
    probs += _element_problems(root, ALLOWED)
    if not any(c.tag.rsplit("}", 1)[-1] == "g" and c.get("id") == "subject" for c in root):
        probs.append('add a top-level <g id="subject"> holding the main figure or object')
    if region_ids:
        ids = {el.get("id") for el in root.iter() if el.get("id")}
        for rid in region_ids:
            if rid != "backdrop" and f"r-{rid}" not in ids:   # the backdrop is the bg and glow groups themselves
                probs.append(f'add a <g id="r-{rid}"> group holding every piece of the region "{rid}"')
    return probs


def check_fragment(svg: str, group_id: str, region_id: str) -> list[str]:
    """Problems with one detail fragment: a single <g id=group_id> root, allowed content, under 24 KB."""
    if len(svg.encode("utf-8")) > MAX_FRAGMENT_BYTES:
        return [f"fragment {group_id} is {len(svg.encode('utf-8')) // 1024} KB; keep it under "
                f"{MAX_FRAGMENT_BYTES // 1024} KB"]
    try:
        root = ET.fromstring(svg.strip())
    except ET.ParseError as exc:
        return [f"fragment {group_id} is not valid XML ({exc}); return one well-formed <g> element"]
    if root.tag.rsplit("}", 1)[-1] != "g":
        return [f'fragment {group_id}: the root element must be <g id="{group_id}">']
    probs = []
    if root.get("id") != group_id:
        probs.append(f'fragment root must be <g id="{group_id}">, not id="{root.get("id")}"')
    probs += _element_problems(root, ALLOWED - {"svg"})
    prefix = f"rc-{region_id}-"
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if tag in ("linearGradient", "radialGradient", "clipPath", "mask", "pattern") and not (el.get("id") or "").startswith(prefix):
            probs.append(f"every gradient, clipPath and mask id in this part starts with {prefix} (found {el.get('id')!r})")
            break
    return probs


PATCH_DISTANCE = 16.0   # RGB distance under which a fill counts as "the background's colour"
PATCHED_SCORE = 5.0     # the most a part with such a patch can count for when versions are compared
NOTE_SLACK = 1.5        # how far below the current score a version drawn to the creator's note may be and still win
PATCH_MIN_AREA = 8000.0  # canvas units²: a patch is big; a nose or a highlight may share a colour with the background
                         # (the real patch was about 70 x 215; the clown's magenta nose, 64 x 64, matched the halo)
_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _shape_area(el: ET.Element) -> float:
    """A rough bounding-box area of a shape in canvas units² (transforms and relative path commands are ignored,
    which only ever makes a shape look smaller, i.e. the rule more lenient)."""
    tag = el.tag.rsplit("}", 1)[-1]

    def num(name: str) -> float:
        m = _NUM.match((el.get(name) or "").strip())
        return float(m.group()) if m else 0.0

    if tag == "rect":
        return num("width") * num("height")
    if tag == "circle":
        return (2 * num("r")) ** 2
    if tag == "ellipse":
        return 4 * num("rx") * num("ry")
    nums = [float(x) for x in _NUM.findall(el.get("points") or el.get("d") or "")]
    xs, ys = nums[0::2], nums[1::2]
    if len(xs) < 2 or len(ys) < 2:
        return 0.0
    return (max(xs) - min(xs)) * (max(ys) - min(ys))


def _rgb(value: str | None) -> tuple[int, int, int] | None:
    v = (value or "").strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6:
        return None
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except ValueError:
        return None


def background_colours(svg: str) -> list[tuple[int, int, int]]:
    """The colours of the drawing's `bg` and `glow` groups: their plain fills and the stops of the gradients they use."""
    root = _parse(svg)
    stops: dict[str, list[tuple[int, int, int]]] = {}
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] in ("linearGradient", "radialGradient") and el.get("id"):
            stops[el.get("id")] = [c for c in (_rgb(s.get("stop-color")) for s in el) if c]
    out: list[tuple[int, int, int]] = []
    for top in root:
        if top.get("id") not in ("bg", "glow"):
            continue
        for el in top.iter():
            fill = (el.get("fill") or "").strip()
            m = re.match(r"url\(#([^)]+)\)", fill)
            for c in (stops.get(m.group(1), []) if m else [_rgb(fill)]):
                if c and c not in out:
                    out.append(c)
    return out


def patch_problems(fragment: str, background: list[tuple[int, int, int]]) -> list[str]:
    """Large shapes in a part filled with (nearly) a background colour: a patch painted to fake a gap or hide another
    part. On the first real run a prop's pass covered the coat with one, and it survived every later round. Small
    shapes are left alone: a nose highlight can share a pink with the halo behind it."""
    try:
        root = ET.fromstring(fragment.strip())
    except ET.ParseError:
        return []
    found: list[str] = []
    for el in root.iter():
        c = _rgb(el.get("fill"))
        if c and _shape_area(el) >= PATCH_MIN_AREA and any(
                sum((a - b) ** 2 for a, b in zip(c, bg)) ** 0.5 < PATCH_DISTANCE for bg in background):
            fill = el.get("fill")
            if fill not in found:
                found.append(fill)
    return [f"a shape filled {f} is the background's colour: never paint the background over other shapes; make a gap "
            "with the outlines of the shapes around it, or leave it and say so in notes" for f in found]


def _svg_validator(canvas_h: int, region_ids: list[str] | None):
    def validate(data: Any) -> None:
        svg = data.get("svg") if isinstance(data, dict) else None
        if not isinstance(svg, str) or not svg.strip():
            raise ValueError("the answer has no svg")
        probs = check_recreation_svg(svg, canvas_h, region_ids)
        if probs:
            raise ValueError("; ".join(probs))
    return validate


def _detail_validator(group_ids: list[str], region_id: str, background: list[tuple[int, int, int]] | None = None):
    def validate(data: Any) -> None:
        frags = data.get("fragments") if isinstance(data, dict) else None
        if not isinstance(frags, list) or not all(isinstance(f, dict) for f in frags):
            raise ValueError("`fragments` must be a list of {id, svg}")
        if sorted(str(f.get("id")) for f in frags) != sorted(group_ids):
            raise ValueError("`fragments` must have exactly these ids: " + ", ".join(group_ids))
        probs: list[str] = []
        for f in frags:
            if not isinstance(f.get("svg"), str):
                raise ValueError(f"fragment {f.get('id')} has no svg")
            probs += check_fragment(f["svg"], f["id"], region_id) + patch_problems(f["svg"], background or [])
        if probs:
            raise ValueError("; ".join(probs))
    return validate


# --------------------------------------------------------------------------- SVG surgery


def _parse(svg: str) -> ET.Element:
    return ET.fromstring(svg.strip())


def _plain(el: ET.Element) -> str:
    """An element serialised without the namespace declaration (the text the model sees and returns)."""
    return ET.tostring(el, encoding="unicode").replace(f' xmlns="{SVG_NS}"', "")


def _fragment(text: str) -> ET.Element:
    root = ET.fromstring(f'<svg xmlns="{SVG_NS}">{text.strip()}</svg>')
    kids = list(root)
    if len(kids) != 1:
        raise ValueError("a fragment must be exactly one element")
    return kids[0]


def region_groups(svg: str, region_id: str) -> dict[str, str]:
    """The `<g>` elements of a region: id `r-<id>` or `r-<id>-<suffix>`, outermost ones only, in document order.
    The `backdrop` part is the top-level `bg` and `glow` groups."""
    root = _parse(svg)
    if region_id == "backdrop":
        return {c.get("id"): _plain(c) for c in root if c.get("id") in BACKDROP_GROUPS}
    base = f"r-{region_id}"
    out: dict[str, str] = {}

    def walk(el: ET.Element) -> None:
        for child in el:
            cid = child.get("id") or ""
            if child.tag.rsplit("}", 1)[-1] == "g" and (cid == base or cid.startswith(base + "-")):
                out[cid] = _plain(child)
            else:
                walk(child)

    walk(root)
    return out


BODY = {"id": "body", "parts": ["torso", "sleeves", "legs"],
        "what": "Everything of the subject that is not one of the other parts (torso, clothes, sleeves, legs): its "
                "outline, its size, its tones and the places where the background shows through between shapes must match."}
BACKDROP = {"id": "backdrop", "parts": ["wash", "glow", "far shapes", "texture"],
            "what": "The background and the light behind the subject, nothing else: the wash or gradient, the glow or "
                    "halo (its size, colour, strength and how hard its edge is), far shapes, patterns and textures."}
BACKDROP_GROUPS = ("bg", "glow")       # the top-level groups the backdrop part rewrites
_SUFFIXES = ["", *(f"-{c}" for c in "bcdefghij")]


def with_body(regions: list[dict], canvas_h: int) -> list[dict]:
    """The regions plus `body`, the rest of the subject, over the whole canvas. Without it the silhouette is nobody's
    part: on the first real run a prop's pass painted a background-coloured patch over the coat to fake a gap it
    could not make."""
    whole = [0.0, 0.0, 1080.0, float(canvas_h)]
    out = list(regions)
    if not any(r["id"] == "body" for r in out):
        out.append({**BODY, "box": whole})
    if not any(r["id"] == "backdrop" for r in out):   # light and background scored lowest on the second real look
        out.append({**BACKDROP, "box": whole})
    return out if len(out) != len(regions) else regions


def wrap_body(svg: str) -> str:
    """Group the subject's loose shapes (children of #subject that are not region groups) as `r-body`, `r-body-b`...,
    one group per run of neighbours, so the stacking order is unchanged. A drawing that already has `r-body`, or has
    no loose shapes, comes back as it was."""
    root = _parse(svg)
    if any(e.get("id") == "r-body" for e in root.iter()):
        return svg
    subject = next((e for e in root.iter() if e.get("id") == "subject"), None)
    if subject is None:
        return svg
    kids, out, run, made = list(subject), [], [], 0

    def flush() -> None:
        nonlocal run, made
        if run and made < len(_SUFFIXES):
            g = ET.Element(f"{{{SVG_NS}}}g", {"id": "r-body" + _SUFFIXES[made]})
            g.extend(run)
            out.append(g)
            made += 1
        else:
            out.extend(run)
        run = []

    for k in kids:
        tag = k.tag.rsplit("}", 1)[-1]
        if tag == "defs" or (tag == "g" and (k.get("id") or "").startswith("r-")):
            flush()
            out.append(k)
        else:
            run.append(k)
    flush()
    if not made:
        return svg
    for k in kids:
        subject.remove(k)
    subject.extend(out)
    return ET.tostring(root, encoding="unicode")


def splice(svg: str, fragments: dict[str, str]) -> str:
    """Replace each element whose id is a key of `fragments` by the new fragment at the same place in the tree."""
    root = _parse(svg)
    parents = {c: p for p in root.iter() for c in p}
    for gid, frag in fragments.items():
        target = next((e for e in root.iter() if e.get("id") == gid), None)
        parent = parents.get(target) if target is not None else None
        if target is None or parent is None:
            raise ValueError(f"the drawing has no element with id {gid!r}")
        new = _fragment(frag)
        new.tail = target.tail
        parent[list(parent).index(target)] = new
        parents[new] = parent
        for p in new.iter():
            for c in p:
                parents[c] = p
    return ET.tostring(root, encoding="unicode")


# --------------------------------------------------------------------------- files


def _rdir(look_id: str) -> Path:
    return look_dir(look_id) / "recreation"


def _round_numbers(look_id: str) -> list[int]:
    out = []
    for p in _rdir(look_id).glob("round_*.json"):
        m = re.fullmatch(r"round_(\d+)\.json", p.name)
        if m:
            out.append(int(m.group(1)))
    return sorted(out)


def _read_round(look_id: str, n: int) -> dict:
    data = read_json(_rdir(look_id) / f"round_{n}.json")
    return data if isinstance(data, dict) else {"n": n, "notes": "", "note": None, "critique": None}


def _state(look_id: str) -> dict:
    data = read_json(_rdir(look_id) / "state.json")
    return data if isinstance(data, dict) else {"approved_round": None}


def _rurl(look_id: str, rel: str) -> str:
    p = look_dir(look_id) / rel
    return f"{_url(look_id, rel)}?v={int(p.stat().st_mtime)}"


def _crop_reference(src: Path, box: list[float], dest: Path) -> None:
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    x0, y0, x1, y1 = (max(0.0, min(1.0, float(v))) for v in box)
    crop = im.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
    if crop.width < 200 or crop.height < 200:
        crop = im
    dest.parent.mkdir(parents=True, exist_ok=True)
    crop.save(dest, "PNG")


def _fresh_start(d: Path) -> None:
    """Old (v1) data can't continue: move `recreation/` to `recreation_v1/`, drop analysis.json, start from scratch."""
    rd, ap = d / "recreation", d / "analysis.json"
    old = read_json(ap) if ap.is_file() else None
    has_rounds = rd.is_dir() and any(rd.glob("round_*.json"))
    if (ap.is_file() and not (isinstance(old, dict) and old.get("v") == ANALYSIS_VERSION)) or (not ap.is_file() and has_rounds):
        if (d / "recreation_v1").exists():
            shutil.rmtree(d / "recreation_v1")
        if rd.exists():
            rd.rename(d / "recreation_v1")
        ap.unlink(missing_ok=True)
        (d / "recreation" / "state.json").unlink(missing_ok=True)


# --------------------------------------------------------------------------- fonts and the drawing page

FONT_DIR = ROOT / "assets" / "fonts"
ROUND_FONT = "Baloo2-ExtraBold.ttf"


def font_list() -> list[tuple[str, str, int, str]]:
    """(family, file, weight, description) for the built-in fonts that exist, the rounded one first."""
    fonts = []
    if (FONT_DIR / ROUND_FONT).is_file():
        fonts.append(("ReelRound", ROUND_FONT, 800, "a heavy rounded, bubbly display face; use it for rounded titles"))
    fonts += [("ReelTitle", "Poppins-ExtraBold.ttf", 800, "a heavy geometric sans, weight 800"),
              ("ReelGrotesk", "BricolageGrotesque.ttf", 400, "a characterful grotesque"),
              ("ReelHand", "Caveat.ttf", 400, "handwriting")]
    return fonts


def look_fonts(analysis: dict | None) -> list[dict]:
    """The look's own fonts (from Google Fonts, see `install_look_fonts`) whose files are on disk."""
    return [f for f in (analysis or {}).get("fonts") or [] if f.get("file") and (ROOT / f["file"]).is_file()]


def font_prompt(analysis: dict | None = None) -> str:
    own = [f'`font-family="{f["family"]}" font-weight="{f["weight"]}"'
           + (' font-style="italic"' if f.get("italic") else "") + f'` (this look\'s {f.get("role") or "type"}: '
           f'{f.get("like") or "matches the reference"})' for f in look_fonts(analysis)]
    base = [f'`font-family="{fam}"` ({desc})' for fam, _, _, desc in font_list()]
    lead = "Use this look's own typefaces wherever the reference uses that kind of type: " if own else ""
    return lead + "; ".join(own + base) + "."


def font_css(analysis: dict | None = None) -> str:
    css = "".join(f'@font-face {{ font-family: "{fam}"; src: url("assets/fonts/{f}"); font-weight: {w}; }}\n'
                  for fam, f, w, _ in font_list())
    for f in look_fonts(analysis):
        css += (f'@font-face {{ font-family: "{f["family"]}"; src: url("assets/fonts/{Path(f["file"]).name}"); '
                f'font-weight: {f["weight"]}; font-style: {"italic" if f.get("italic") else "normal"}; }}\n')
    return css


def font_files(analysis: dict | None = None) -> list[Path]:
    return [FONT_DIR / f for _, f, _, _ in font_list()] + [ROOT / f["file"] for f in look_fonts(analysis)]


def install_look_fonts(wanted: list[dict]) -> list[dict]:
    """Fetch the typefaces the analysis named from Google Fonts (once; later runs find them on disk). A family Google
    Fonts doesn't have is skipped: the built-in fonts cover for it."""
    out, seen = [], set()
    for f in wanted or []:
        got = gfonts.install(f.get("family"), f.get("weight", 400), bool(f.get("italic")))
        if not got or got["file"] in seen:
            continue
        seen.add(got["file"])
        out.append({"role": str(f.get("role") or "").strip(), "like": str(f.get("like") or "").strip(), **got})
    return out


FONT_CSS = font_css()
FONT_FILES = font_files()


def _render_svg(cfg: dict, svg: str, out_dir: Path, name: str, canvas_h: int, analysis: dict | None = None) -> Path:
    """Render the SVG through a HyperFrames sheet (1080 x 1920, letterboxed) and crop it back to 1080 x canvas_h."""
    from reelgen.svgkit import inline_svg
    page = ('<div style="position:absolute;inset:0;background:#000">'
            + inline_svg(svg, "rc", width=1080, height=1920, preserveAspectRatio="xMidYMid meet") + "</div>")
    out = preview.render_html_sheets(cfg, {"style": {"ground": "#000000"}}, {f"{name}_sheet": page}, out_dir,
                                     extra_css=font_css(analysis), fonts=font_files(analysis))
    dest = Path(out_dir) / f"{name}.png"
    look_measure.uncontain(Path(out[f"{name}_sheet"]), canvas_h, dest)
    return dest


# --------------------------------------------------------------------------- prompt pieces


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, 1))


def _box_text(box: list[float]) -> str:
    return f"x {box[0]:g}-{box[2]:g}, y {box[1]:g}-{box[3]:g}"


def rules_text(analysis: dict) -> str:
    """The findings of line / attitude / shading / characters as a Markdown list grouped by layer."""
    by = {x["name"]: x.get("findings") or [] for x in analysis.get("layers") or []}
    blocks = [f"**{n.capitalize()}**\n" + "\n".join(f"- {f}" for f in by[n]) for n in RULE_LAYERS if by.get(n)]
    return "\n\n".join(blocks) or "- (none)"


def absent_text(analysis: dict) -> str:
    return "\n".join(f"- {a}" for a in analysis.get("absent") or []) or "- (nothing listed)"


def other_layers_text(analysis: dict) -> str:
    rest = [x for x in analysis.get("layers") or [] if x["name"] not in RULE_LAYERS]
    return json.dumps({"summary": analysis.get("summary"), "layers": rest, "palette": analysis.get("palette")},
                      indent=2, ensure_ascii=False)


def measurements_text(analysis: dict) -> str:
    return "\n".join(f"- {m}" for m in analysis.get("measurements") or []) or "- (none)"


def regions_text(regions: list[dict]) -> str:
    regions = [r for r in regions if r["id"] != "backdrop"]   # drawn as the bg and glow groups, not as an r- group
    return "\n".join(f"`r-{r['id']}` — {r['what']} Area {r['box'][0]:g}-{r['box'][2]:g}, {r['box'][1]:g}-{r['box'][3]:g}. "
                     f"Pieces: {', '.join(r['parts'])}." for r in regions)


def _revision(first: bool, prev: dict, prev_svg: str, n: int, note: str | None) -> str:
    """The Markdown block for a whole round: only the creator's note on round 1, else a revision of round n-1."""
    if first:
        return f"## The creator's note\n\n{note.strip()}" if note and note.strip() else ""
    crit = prev.get("critique")
    parts = [f"## This is a revision of your round {n - 1} drawing\n"]
    if crit:
        parts.append(f"The art director compared its render (the last attached image) with the reference and scored it "
                     f"{crit['overall']:g}/10 ({crit['verdict']}).\n")
        parts.append("Scores: " + " · ".join(f"{s['layer']} {s['score']:g} ({s['note']})" for s in crit["scores"]) + "\n")
        bad = [f"{c['item']}: {c['note']}" for c in crit.get("checklist") or [] if not c.get("ok")]
        if bad:
            parts.append("Checklist items that failed:\n" + "\n".join(f"- {b}" for b in bad) + "\n")
        parts.append("Fix these, most damaging first:\n" + _numbered(crit["differences"]) + "\n")
        if crit.get("keep"):
            parts.append("Keep (these already match, don't change them):\n" + "\n".join(f"- {k}" for k in crit["keep"]) + "\n")
    else:
        parts.append("The art director's review is missing; compare the two images yourself and fix the biggest "
                     "differences.\n")
    if note and note.strip():
        parts.append(f"The creator's note (it outranks the art director):\n{note.strip()}\n")
    parts.append("Your previous SVG follows. Keep what matches and rebuild what doesn't. If the framing or the "
                 "subject's size is wrong, lay the whole drawing out again instead of patching.\n")
    parts.append(prev_svg)
    return "\n".join(parts)


def _issues_text(check: dict) -> str:
    items = [f"{c['item']}: {c.get('note', '')}".strip() for c in check.get("checklist") or [] if not c.get("ok")]
    items += list(check.get("differences") or [])
    return _numbered(items) if items else ("No specific problems were listed; compare the two close-ups closely and "
                                           "tighten anything that differs.")


def _record_check(check: dict) -> dict:
    return {"checklist": [{"item": c["item"], "ok": bool(c["ok"]), "note": c.get("note", "")} for c in check["checklist"]],
            "score": float(check["score"]), "differences": list(check.get("differences") or [])}


# --------------------------------------------------------------------------- the run


class _Run:
    """Everything one `recreate_look` task needs: files, prompt text, and the whole / detail round procedures."""

    def __init__(self, cfg: dict, llm: LLM, model: str, look_id: str, meta: dict, analysis: dict, step: Step) -> None:
        self.cfg, self.llm, self.model, self.look_id, self.meta, self.analysis, self.step = cfg, llm, model, look_id, meta, analysis, step
        self.rd = _rdir(look_id)
        self.canvas_h = int(analysis["canvas_h"])
        self.fit = self.rd / "reference_fit.png"
        self.grid = self.rd / "reference_grid.png"
        self.regions: list[dict] = (with_body(analysis["regions"], self.canvas_h)
                                    if cfg.get("look_body_region", True) else analysis["regions"])
        self.region_ids = [r["id"] for r in self.regions]
        pick = analysis["pick"]
        self.must = _numbered(pick["must_capture"])
        self.ignore = pick.get("ignore") or "nothing"
        self.effort = cfg.get("look_effort", "high")
        self.target = float(cfg.get("look_recreate_target", 8.5))
        self.dtarget = float(cfg.get("look_detail_target", 8.5))
        self.tries = max(1, int(cfg.get("look_detail_tries", 2)))
        self.state: dict[str, dict] = {}   # region id -> its latest close-up record (score, checklist, differences)

    # ----- history

    def load_state(self) -> None:
        """The latest close-up record of each region, looking back through detail rounds until a whole round."""
        self.state = {}
        for n in reversed(_round_numbers(self.look_id)):
            rec = _read_round(self.look_id, n)
            if rec.get("kind", "whole") == "whole":
                break
            for r in rec.get("regions") or []:
                self.state.setdefault(r["id"], r)

    # ----- the shared tail of every round

    def finish(self, n: int, record: dict, note: str | None) -> dict | None:
        """Compare, heat map, critique. Returns the critique, or None when it failed."""
        rd = self.rd
        render = rd / f"round_{n}.png"
        look_measure.compare_image(self.fit, render, rd / f"round_{n}_compare.png")
        self.step(f"Comparing round {n} with the original")
        overlays = self.analysis.get("overlays") or []
        diff = look_measure.diff_map(self.fit, render, overlays, rd / f"round_{n}_diff.png")
        masses = look_measure.colour_masses(self.fit, render, self.analysis.get("palette") or [], overlays)
        try:
            crit = self.llm.ask(
                "studio_look_critique",
                {"round": n, "ignore": self.ignore, "must_capture": self.must,
                 "measured": look_measure.measured_text(diff, masses), "diff_note": DIFF_NOTE},
                schema=CRITIQUE_SCHEMA, images=[self.fit, render, rd / f"round_{n}_diff.png"], model=self.model,
                effort="medium", max_tokens=8000, validate=validate_critique, retries=1)
        except Exception:  # noqa: BLE001 - the round stays viewable without a critique
            return None
        _write_json(rd / f"round_{n}.json", {**record, "critique": {k: crit[k] for k in (
            "checklist", "scores", "overall", "differences", "keep", "verdict")}})
        return crit

    # ----- whole round

    def whole_round(self, n: int, note: str | None, first: bool) -> dict | None:
        rd = self.rd
        prev = _read_round(self.look_id, n - 1) if not first else {}
        prev_svg = (rd / f"round_{n - 1}.svg").read_text(encoding="utf-8") if not first else ""
        images = [self.fit, self.grid] + ([rd / f"round_{n - 1}.png"] if not first else [])
        what = ["the reference", "the same reference with a measuring grid in canvas units"]
        if not first:
            what.append("the render of your previous attempt")
        self.step(f"Recreating the screenshot (round {n})")
        ans = self.llm.ask("studio_look_recreate", {
            "images_note": " ".join(f"{i}: {w}." for i, w in enumerate(what, 1)),
            "name": self.meta["name"], "round": n, "canvas_h": self.canvas_h, "ignore": self.ignore,
            "measurements": measurements_text(self.analysis), "must_capture": self.must,
            "rules": rules_text(self.analysis), "absent": absent_text(self.analysis),
            "analysis": other_layers_text(self.analysis), "revision": _revision(first, prev, prev_svg, n, note),
            "fonts": font_prompt(self.analysis), "regions": regions_text(self.regions),
        }, schema=RECREATE_SCHEMA, images=images, model=self.model, effort=self.effort, max_tokens=64000,
            validate=_svg_validator(self.canvas_h, self.region_ids), retries=2)
        (rd / f"round_{n}.svg").write_text(ans["svg"], encoding="utf-8")
        record: dict[str, Any] = {"n": n, "kind": "whole", "notes": ans.get("notes", ""), "note": note,
                                  "critique": None, "regions": []}
        _write_json(rd / f"round_{n}.json", record)
        self.step(f"Rendering round {n}")
        shot = _render_svg(self.cfg, ans["svg"], rd / "_work" / "whole", f"round_{n}", self.canvas_h, self.analysis)
        (rd / f"round_{n}.png").write_bytes(shot.read_bytes())
        shutil.rmtree(rd / "_work", ignore_errors=True)
        self.state = {}
        return self.finish(n, record, note)

    # ----- detail round

    def detail_round(self, n: int, region_ids: list[str], note: str | None) -> dict | None:
        rd = self.rd
        base_svg = wrap_body((rd / f"round_{n - 1}.svg").read_text(encoding="utf-8"))   # a drawing from before `body`
        base_render = rd / f"round_{n - 1}.png"
        chosen = [r for r in self.regions if r["id"] in region_ids and region_groups(base_svg, r["id"])]
        self.step(f"Refining {', '.join(r['id'] for r in chosen)} in close-up (round {n})")
        (rd / "_work").mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=min(4, len(chosen))) as pool:
            results = list(pool.map(lambda r: self._refine_region(r, base_svg, base_render, self.state.get(r["id"]), note, n),
                                    chosen))
        changed = {gid: src for res in results if res["changed"] for gid, src in res["groups"].items()}
        svg = splice(base_svg, changed) if changed else base_svg
        (rd / f"round_{n}.svg").write_text(svg, encoding="utf-8")
        records = [{k: res[k] for k in ("id", "what", "before", "score", "checklist", "differences")} for res in results]
        record: dict[str, Any] = {"n": n, "kind": "detail", "notes": "; ".join(res["notes"] for res in results if res["notes"]),
                                  "note": note, "critique": None, "regions": records}
        _write_json(rd / f"round_{n}.json", record)
        self.step(f"Rendering round {n}")
        shot = _render_svg(self.cfg, svg, rd / "_work" / "final", f"round_{n}", self.canvas_h, self.analysis)
        (rd / f"round_{n}.png").write_bytes(shot.read_bytes())
        for r in chosen:
            look_measure.crop_region(self.fit, r["box"], rd / f"round_{n}_{r['id']}_ref.png")
            look_measure.crop_region(rd / f"round_{n}.png", r["box"], rd / f"round_{n}_{r['id']}_ours.png")
        shutil.rmtree(rd / "_work", ignore_errors=True)
        for rec in records:
            self.state[rec["id"]] = rec
        return self.finish(n, record, note)

    def _check(self, region: dict, ref_crop: Path, our_crop: Path) -> dict:
        ans = self.llm.ask("studio_look_detail_check", {
            "region_id": region["id"], "what": region["what"], "rules": rules_text(self.analysis),
            "absent": absent_text(self.analysis)}, schema=CHECK_SCHEMA, images=[ref_crop, our_crop], model=self.model,
            effort="medium", max_tokens=6000, validate=validate_check, retries=1)
        return _record_check(ans)

    def _refine_region(self, region: dict, base_svg: str, base_render: Path, prior: dict | None, note: str | None,
                       n: int) -> dict:
        rid = region["id"]
        res: dict[str, Any] = {"id": rid, "what": region["what"], "before": None, "score": None, "checklist": [],
                               "differences": [], "groups": {}, "changed": False, "notes": ""}
        try:
            return self._refine(region, base_svg, base_render, prior, note, res)
        except Exception as exc:  # noqa: BLE001 - one region must not fail the round
            res["changed"] = False
            res["score"] = None
            res["differences"] = [f"The close-up pass for {rid} failed ({type(exc).__name__}: {exc}); "
                                  "it keeps its previous drawing."] + res["differences"]
            return res

    def _refine(self, region: dict, base_svg: str, base_render: Path, prior: dict | None, note: str | None,
                res: dict) -> dict:
        rid, box = region["id"], region["box"]
        wd = self.rd / "_work" / rid
        groups = region_groups(base_svg, rid)
        res["groups"] = groups
        if not groups:
            res["differences"] = [f"The drawing has no group r-{rid}."]
            return res
        ref_crop, our_crop = wd / "ref.png", wd / "ours.png"
        used = look_measure.crop_region(self.fit, box, ref_crop)
        look_measure.crop_region(base_render, box, our_crop)
        if prior and prior.get("score") is not None:
            base = {"checklist": prior.get("checklist") or [], "score": float(prior["score"]),
                    "differences": list(prior.get("differences") or [])}
        else:
            try:
                base = self._check(region, ref_crop, our_crop)
            except Exception as exc:  # noqa: BLE001
                res["differences"] = [f"The close-up check failed ({type(exc).__name__}: {exc}); "
                                      f"{rid} keeps its previous drawing."]
                return res
        res["before"] = base["score"]
        background = [] if rid == "backdrop" else background_colours(base_svg)   # the backdrop IS the background
        patches = [p for g in groups.values() for p in patch_problems(g, background)]
        if patches:   # the current drawing breaks the rule: any clean version must be able to replace it
            base = {**base, "score": min(base["score"], PATCHED_SCORE),
                    "differences": [*dict.fromkeys(patches), *base["differences"]]}
        best = {**base, "groups": groups, "crop": our_crop, "changed": False}
        failure, completed = "", False
        note_block = (f"## The creator's note\n\n{note.strip()}\n\nApply it where it concerns this part."
                      if note and note.strip() else "")
        for t in range(self.tries):
            if best["score"] >= self.dtarget and (t > 0 or not note_block):   # a creator's note earns one try anyway
                break
            try:
                ans = self.llm.ask("studio_look_detail", {
                    "canvas_h": self.canvas_h, "name": self.meta["name"], "region_id": rid, "what": region["what"],
                    "box": _box_text(used), "parts": ", ".join(region["parts"]), "rules": rules_text(self.analysis),
                    "absent": absent_text(self.analysis), "issues": _issues_text(best), "note": note_block,
                    "group_ids": ", ".join(f"`{g}`" for g in best["groups"]),
                    "current": "\n\n".join(best["groups"].values()), "fonts": font_prompt(self.analysis),
                }, schema=DETAIL_SCHEMA, images=[ref_crop, best["crop"]], model=self.model, effort=self.effort,
                    max_tokens=24000, validate=_detail_validator(list(best["groups"]), rid, background), retries=2)
                new_groups = {f["id"]: f["svg"] for f in ans["fragments"]}
                svg_try = splice(base_svg, new_groups)
                probs = check_recreation_svg(svg_try, self.canvas_h, None, MAX_SPLICED_BYTES)   # ids kept by splice
                if probs:
                    raise ValueError("; ".join(probs))
                shot = _render_svg(self.cfg, svg_try, wd / f"try{t}", "r", self.canvas_h, self.analysis)
                crop = wd / f"try{t}_ours.png"
                look_measure.crop_region(shot, box, crop)
                chk = self._check(region, ref_crop, crop)
            except Exception as exc:  # noqa: BLE001 - try again, or keep the best so far
                failure = f"{type(exc).__name__}: {exc}"
                continue
            completed = True
            # the creator's note outranks the critic: the first version drawn to the note replaces the current one
            # unless it is clearly worse (on a real run a note asking for a different stand-in changed nothing,
            # because the critic did not score the new face higher)
            follows_note = bool(note_block) and not best["changed"] and chk["score"] >= best["score"] - NOTE_SLACK
            if chk["score"] > best["score"] or follows_note:
                best = {**chk, "groups": new_groups, "crop": crop, "changed": True}
                res["notes"] = f"{rid}: {ans.get('notes', '')}".strip()
        res.update(groups=best["groups"], changed=best["changed"], checklist=best["checklist"],
                   score=best["score"], differences=list(best["differences"]))
        if failure and not completed:
            res["score"] = None
            res["differences"] = [f"The close-up pass failed ({failure}); {rid} keeps its previous drawing."] + res["differences"]
        return res


# --------------------------------------------------------------------------- the worker action


def _ensure_analysis(llm: LLM, model: str, d: Path, rd: Path, meta: dict, refs: list[Path], step: Step) -> dict:
    ap = d / "analysis.json"
    if ap.is_file():
        return read_json(ap)
    step("Studying your screenshots")
    cache = rd / "_analyse.json"
    ans = read_json(cache) if cache.is_file() else None
    if not isinstance(ans, dict):
        ans = llm.ask("studio_look_analyse", {"name": meta["name"], "description": meta["description"],
                                              "count": len(refs)},
                      schema=ANALYSIS_SCHEMA, images=refs, model=model, effort="medium", max_tokens=16000,
                      validate=lambda a: validate_analysis(a, len(refs)), retries=2)
        _write_json(cache, ans)
    reference = rd / "reference.png"
    _crop_reference(refs[ans["pick"]["index"] - 1], ans["pick"]["art_box"], reference)
    from PIL import Image
    w, h = Image.open(reference).size
    canvas_h = look_measure.canvas_height(w, h)
    look_measure.fit_reference(reference, rd / "reference_fit.png", canvas_h)
    look_measure.with_grid(Image.open(rd / "reference_fit.png")).save(rd / "reference_grid.png", "PNG")
    step("Measuring the picked screenshot")
    reg = llm.ask("studio_look_regions", {"name": meta["name"], "canvas_h": canvas_h,
                                          "must_capture": _numbered(ans["pick"]["must_capture"])},
                  schema=REGIONS_SCHEMA, images=[rd / "reference_grid.png"], model=model, effort="medium",
                  max_tokens=8000, validate=lambda a: validate_regions(a, canvas_h), retries=2)
    reg = clean_regions(reg, canvas_h)
    step("Getting the look's fonts")
    ans = {**ans, "fonts": install_look_fonts(ans.get("fonts") or [])}
    analysis = {"v": ANALYSIS_VERSION, **ans, "canvas_h": canvas_h, "overlays": reg["overlays"],
                "measurements": reg["measurements"], "regions": reg["regions"]}
    _write_json(ap, analysis)
    cache.unlink(missing_ok=True)
    return analysis


def recreate_look(task: dict, cfg: dict, step: Step) -> dict:
    """Analyse the screenshots (first run), then draw, refine in close-up, render and critique rounds."""
    p = task["params"]
    look_id, note = p["look_id"], (p.get("note") or None)
    note = note.strip() if note and note.strip() else None
    d = look_dir(look_id)
    meta = _meta(look_id)
    _fresh_start(d)
    rd = _rdir(look_id)
    rd.mkdir(parents=True, exist_ok=True)
    model = cfg.get("model_look") or cfg.get("model_compose") or cfg["model_default"]
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")
    refs = [d / r for r in meta.get("refs") or [] if (d / r).is_file()]
    if not refs:
        raise ValueError("Add screenshots to recreate from")

    analysis = _ensure_analysis(llm, model, d, rd, meta, refs, step)
    reference = rd / "reference.png"
    if not reference.is_file():
        _crop_reference(refs[analysis["pick"]["index"] - 1], analysis["pick"]["art_box"], reference)
    if not (rd / "reference_fit.png").is_file():
        look_measure.fit_reference(reference, rd / "reference_fit.png", int(analysis["canvas_h"]))
    if not (rd / "reference_grid.png").is_file():
        from PIL import Image
        look_measure.with_grid(Image.open(rd / "reference_fit.png")).save(rd / "reference_grid.png", "PNG")

    existing = _round_numbers(look_id)
    first_run = not existing
    max_rounds = int(cfg.get("look_recreate_rounds", 4)) if first_run else 1
    target = float(cfg.get("look_recreate_target", 8.5))
    if (rd / "state.json").is_file():
        _write_json(rd / "state.json", {"approved_round": None})   # a new round starts a new review
    run = _Run(cfg, llm, model, look_id, meta, analysis, step)
    run.load_state()
    all_ids = run.region_ids

    n = existing[-1] if existing else 0
    if not first_run:
        run.detail_round(n + 1, all_ids, note)
    else:
        left = max_rounds - 1
        crit = run.whole_round(1, note, first=True)
        n = 1
        framing = next((s["score"] for s in (crit or {}).get("scores", []) if s["layer"] == "framing"), 10)
        if crit and left > 0 and crit["overall"] < target and framing < 7:
            n += 1
            left -= 1
            crit = run.whole_round(n, note, first=False)
        if crit and left > 0 and crit["overall"] < target:
            n += 1
            left -= 1
            crit = run.detail_round(n, all_ids, note)
            while crit and left > 0 and crit["overall"] < target:
                weak = [rid for rid in all_ids
                        if (run.state.get(rid) or {}).get("score") is None or run.state[rid]["score"] < run.dtarget]
                if not weak:
                    break
                n += 1
                left -= 1
                crit = run.detail_round(n, weak, note)

    shutil.rmtree(rd / "_work", ignore_errors=True)
    _update_item(look_id, meta, analysis)
    step("Done")
    return {"kind": "looks", "id": look_id}


def _best(rounds: list[dict]) -> dict | None:
    best = None
    for r in rounds:   # ties go to the later round
        if r["overall"] is not None and (best is None or r["overall"] >= best["overall"]):
            best = r
    return best or (rounds[-1] if rounds else None)


def _summaries(look_id: str) -> list[dict]:
    out = []
    for n in _round_numbers(look_id):
        crit = _read_round(look_id, n).get("critique")
        out.append({"n": n, "overall": float(crit["overall"]) if crit else None})
    return out


def _update_item(look_id: str, meta: dict, analysis: dict) -> None:
    d = look_dir(look_id)
    rows = _summaries(look_id)
    best = _best(rows)
    old = read_json(d / "item.json") or {}
    kept = [g for g in old.get("gallery") or [] if not str(g.get("label", "")).startswith("Round ")]
    if not any(str(g.get("label", "")).startswith("Reference") for g in kept):
        kept += [{"label": f"Reference {i}", "src": _url(look_id, r)} for i, r in enumerate(meta.get("refs") or [], 1)]
    ordered = sorted(rows, key=lambda r: (-1 if r["overall"] is None else r["overall"], r["n"]), reverse=True)
    rounds = [{"label": f"Round {r['n']}" + (f" · {r['overall']:g}/10" if r["overall"] is not None else ""),
               "src": _url(look_id, f"recreation/round_{r['n']}_compare.png")} for r in ordered]
    preview_url = _url(look_id, f"recreation/round_{best['n']}_compare.png") if best else old.get("preview")
    _write_item(look_id, meta["name"], analysis["summary"], analysis["palette"], preview_url, [*rounds, *kept],
                old.get("facts") or [], status=old.get("status") or "draft")


# --------------------------------------------------------------------------- the view and the actions


def recreation_view(look_id: str) -> LookRecreation:
    _meta(look_id)   # KeyError for a missing look
    d = look_dir(look_id)
    analysis = read_json(d / "analysis.json")
    analysis = analysis if isinstance(analysis, dict) else {}
    pick = analysis.get("pick") or {}
    rounds: list[RecreationRound] = []
    for n in _round_numbers(look_id):
        rec = _read_round(look_id, n)
        crit = rec.get("critique") or {}
        rel = f"recreation/round_{n}"
        if not (d / f"{rel}.svg").is_file() or not (d / f"{rel}.png").is_file():
            continue   # drawn but not rendered yet (a worker is mid-round)
        cmp_ok = (d / f"{rel}_compare.png").is_file()
        regions = []
        for r in rec.get("regions") or []:
            ref_rel, our_rel = f"{rel}_{r['id']}_ref.png", f"{rel}_{r['id']}_ours.png"
            if not ((d / ref_rel).is_file() and (d / our_rel).is_file()):
                continue
            regions.append(RecreationRegion(
                id=r["id"], what=r.get("what") or "", reference=_rurl(look_id, ref_rel), ours=_rurl(look_id, our_rel),
                before=r.get("before"), score=r.get("score"),
                checklist=[RecreationCheck(**c) for c in r.get("checklist") or []],
                differences=list(r.get("differences") or [])))
        rounds.append(RecreationRound(
            n=n, kind=rec.get("kind") or "whole", regions=regions,
            checklist=[RecreationCheck(**c) for c in crit.get("checklist") or []],
            diff=_rurl(look_id, f"{rel}_diff.png") if (d / f"{rel}_diff.png").is_file() else None,
            render=_rurl(look_id, f"{rel}.png"),
            compare=_rurl(look_id, f"{rel}_compare.png") if cmp_ok else _rurl(look_id, f"{rel}.png"),
            svg=_rurl(look_id, f"{rel}.svg"),
            overall=float(crit["overall"]) if crit else None, verdict=crit.get("verdict", "") if crit else "",
            scores=[RecreationScore(**s) for s in crit.get("scores") or []],
            differences=list(crit.get("differences") or []), keep=list(crit.get("keep") or []),
            note=rec.get("note"), notes=rec.get("notes") or ""))
    approved = _state(look_id).get("approved_round")
    if approved not in [r.n for r in rounds]:
        approved = None
    best = _best([{"n": r.n, "overall": r.overall} for r in rounds])
    ref = d / "recreation" / "reference.png"
    return LookRecreation(
        stage="approved" if approved else ("review" if rounds else "none"),
        reference=_rurl(look_id, "recreation/reference.png") if ref.is_file() else None,
        why=pick.get("why") or "", summary=analysis.get("summary") or "",
        layers=[LookLayer(name=x["name"], findings=list(x.get("findings") or [])) for x in analysis.get("layers") or []],
        palette=list(analysis.get("palette") or []), must_capture=list(pick.get("must_capture") or []),
        absent=list(analysis.get("absent") or []),
        rounds=rounds, best_round=best["n"] if best else None, approved_round=approved)


def start_recreation(look_id: str, note: str | None) -> Task:
    meta = _draft(look_id)
    d = look_dir(look_id)
    if not any((d / r).is_file() for r in meta.get("refs") or []):
        raise ValueError("Add screenshots to recreate from")
    if (d / "recreation" / "state.json").is_file():
        _write_json(d / "recreation" / "state.json", {"approved_round": None})
    return tasks.create("recreate_look", f"Recreating a screenshot · {meta['name']}",
                        {"look_id": look_id, "note": (note or "").strip() or None})


def approve_recreation(look_id: str, round: int) -> LookRecreation:
    _meta(look_id)
    if round not in _round_numbers(look_id) or not (_rdir(look_id) / f"round_{round}.png").is_file():
        raise ValueError(f"There is no round {round} to approve")
    _write_json(_rdir(look_id) / "state.json", {"approved_round": round})
    return recreation_view(look_id)
