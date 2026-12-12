"""Design kit v2: rig upgrades (legs + hand anchors), three-quarter views, props, extras and set angles,
drawn once per story with Opus, validated and measured in HyperFrames' Chrome, recorded in bible.json, and
laid out on review sheets (see docs/series-mode.md, "Design kit v2")."""
from __future__ import annotations

import fcntl
import html
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from rich.console import Console

from reelgen import look_drawing, styles
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.preview import (band_luma, geometry_problems, image_diff, measure_groups, measure_svgs,
                             render_html_sheets)
from reelgen.stages.s4_bible import SVG_SCHEMA
from reelgen.svgkit import (SET_BACK_GROUPS, SET_FG_GROUPS, SET_GROUPS, SET_VIEWBOX, add_missing_hands, hoist_defs,
                            fg_confinement_problems, fit_fg,
                            drag_parts, drag_problems, inline_svg, parts_info, prop_anchors, prop_groups_info, rig_anchors, set_ground_y,
                            validate_prop_svg, validate_rig_extras, validate_set_svg, validate_svg)

CHAR_VB = (600, 900)
CHAR_GROUND = (300, 880)
IDENTITY_TOL = 0.02          # rig upgrade: mean abs pixel difference allowed between the old and the new drawing
CAPTION_BAND = (1248, 1464)  # set angles: viewBox y range of the caption band
CAPTION_X = (108, 1188)      # ... and the frame-centre crop
CAPTION_MAX_LUMA = 0.30
FRAME_X0, FRAME_Y0 = 108, 192   # where the 1080x1920 frame sits inside the 1296x2304 set viewBox

_BIBLE_LOCK = threading.RLock()
_HELD = threading.local()

# --------------------------------------------------------------------------- story defaults (lucknow-p1)
RIG_CHARACTERS = ("mohit", "kavita", "tall_figure")
VIEW_CHARACTERS = ("mohit", "kavita")

STORY_PROPS = {
    "cow": {
        "viewbox": (900, 600), "ground": (450, 580),
        "groups": {"head": True, "tail": True, "body": False}, "anchors": {},
        "min_fill": 0.75,
        "brief": (
            "An Indian village cow (humped zebu, Gir/Sahiwal type) in pure side profile, facing RIGHT, standing relaxed "
            "with all four hooves on the ground at y=580. It must read instantly as a real COW, not a horse, deer or blob. "
            "Anatomy to get right: (1) a barrel-shaped body, length about 1.6x the shoulder height, with a smooth "
            "continuous topline that rises into the shoulder hump as part of the SAME silhouette and the SAME coat colour "
            "(shade it subtly; the hump is never a separate dome or a darker patch stuck on top); (2) a loose dewlap fold "
            "hanging from the throat to the chest; (3) a cow's head is a short deep wedge: broad flat forehead between the "
            "horns, tapering to a wide, blunt, square-ish muzzle with a big nostril and a pale rim; the head is about a "
            "third as long as the trunk and is NOT long and tapering like a horse; (4) two short horns curving up and "
            "slightly back from the top of the head, one drooping ear sticking out sideways just below them, a large calm "
            "dark eye; (5) four sturdy legs, thin below the knees, with visible knees/hocks and dark cloven hooves, the two "
            "far-side legs a little darker and offset; (6) a thin tail hanging from the rump with a dark tuft, an udder "
            "and a slightly sagging belly line, a hint of ribs and hip bone. Colour: dusty fawn-brown coat with a few "
            "pale patches, lighter belly and legs, darker muzzle and hooves. Flat shapes, soft shading in a slightly "
            "darker tone, minimal brown outline. Groups: `#head` (head, ears, horns and the neck as far as the shoulder; "
            "data-pivot at the neck base where it meets the shoulder), `#tail` (the whole tail; data-pivot at its root on "
            "the rump) and `#body` (torso, hump, dewlap, legs, udder). `#head` and `#tail` are top-level siblings of "
            "`#body`, drawn in the right order. No visible seams: the neck shape in `#head` overlaps into the body and has "
            "exactly the body's colour so the join is invisible."),
    },
    "cow_grazing": {
        "viewbox": (900, 600), "ground": (450, 580),
        "groups": {"head": True, "tail": True, "body": False}, "anchors": {},
        "min_fill": 0.75, "same_as": "cow",
        "brief": (
            "The SAME cow as the approved drawing given above as the reference (copy its colours, coat patches, "
            "proportions, horns, ear, hump, dewlap, legs, hooves, tail and outline weight exactly), in pure side profile "
            "facing RIGHT, but grazing: the neck lowered and stretched forward-down so the muzzle touches a few tufts of "
            "dry grass on the ground, ears relaxed, eyes half closed; the front legs planted, one slightly forward, the "
            "rump higher than the head. Draw a small patch of dry grass tufts under the muzzle (part of `#body`, not of "
            "`#head`). Groups: `#head` (head, ears, horns and the lowered neck as far as the shoulder; data-pivot at the "
            "neck base where it meets the shoulder), `#tail` (the whole tail; data-pivot at its root) and `#body` (torso, "
            "hump, dewlap, legs, udder, grass). `#head` and `#tail` are top-level siblings of `#body`. No visible seams or "
            "hard rectangular edges where the neck meets the shoulder: overlap the shapes and use exactly the body's "
            "colours so the join is invisible."),
    },
    "phone_torch": {
        "viewbox": (120, 220), "ground": (60, 220),
        "groups": {"glow": False}, "anchors": {
            "grip": "the point where the fingers wrap around the phone (middle of the body, slightly below centre)",
            "beam": "the flashlight lens at the top edge of the phone, where the light leaves it"},
        "min_fill": 0.8,
        "brief": (
            "A modern smartphone with its flashlight switched on, held upright and seen from the front-back at a slight "
            "angle so it reads as a phone: a slim rounded rectangle (about 1:2.0), dark slate body with a thin lighter "
            "edge, a screen showing a dim cold blue-grey lock screen, a small camera bump at the top with a very bright "
            "cold white-blue flash dot (the lens, in the accent colour #7fa8b8 turning white at its centre). The "
            "phone fills the canvas height from y≈10 to y=220, centred. Group `#glow`: a soft halo around the flash "
            "dot built from two or three translucent concentric circles/ellipses (radial gradient allowed) in cold "
            "white-blue, NOT a beam cone (the light cone is added in code). Root attributes: `data-grip` and "
            "`data-beam` as described."),
    },
    "village_torch": {
        "viewbox": (160, 520), "ground": (80, 520),
        "groups": {"flame": True, "glow": False}, "anchors": {
            "grip": "where a hand wraps around the stick, about 60% of the way down",
            "flame": "the centre of the flame's base, where it rises from the wrapped cloth"},
        "min_fill": 0.8,
        "brief": (
            "A traditional village torch (mashaal): a straight rough wooden stick (warm brown with a couple of knots "
            "and a slightly lighter grip area), its top third wrapped thickly with soaked rags bound by twine (dirty "
            "off-white and charred brown cloth, blackened at the top), a bright burning flame rising from the cloth: "
            "layered teardrop tongues, outer deep orange-red, middle amber, inner pale yellow, with one small side "
            "flicker; a few ember dots. The stick's bottom end is at y=520, centred on x=80, the flame reaches near "
            "the top. Groups: `#flame` (all the flame tongues; data-pivot at the flame base so code can sway it) and "
            "`#glow` (a soft warm amber halo around the flame from two or three translucent concentric circles, "
            "radial gradient allowed). The stick and cloth are not in either group. Root attributes: `data-grip` and "
            "`data-flame` as described."),
    },
    "water_bottle": {
        "viewbox": (120, 300), "ground": (60, 300),
        "groups": {}, "anchors": {"grip": "where fingers wrap around the middle of the bottle"},
        "min_fill": 0.75,
        "brief": (
            "A plastic mineral-water bottle, about half full, upright: translucent pale blue-grey plastic with a "
            "narrow neck, a white screw cap, two ribbed bands, a simple paper label in muted red and off-white (no "
            "text, just colour blocks), clear water in the lower half with a lighter wavy water line and a slight "
            "highlight, a flat base. The bottle stands on y=300, centred on x=60. Root attribute: `data-grip` as "
            "described."),
    },
}

STORY_EXTRAS = {
    "villager_1": {
        "name": "Villager (middle-aged man)", "role": "extra", "age": "about 45",
        "look": ("Round slightly broad face, short black hair with a little grey at the temples, a full neat black "
                 "moustache, kind tired eyes, simple soft features, medium build, slight stoop. A background cast "
                 "member: simple face, plain readable shapes. Holds nothing; hands relaxed at his sides."),
        "outfit": "Faded mustard-ochre kurta to the knees over loose dust-grey pajama trousers, worn brown leather sandals.",
        "accessories": ["moustache"],
        "palette": {"skin": "#9a6342", "hair": "#1c130e", "outfit": "#b98d4e", "outfit_accent": "#8a6a3a", "detail": "#2a1a12"},
        "personality": "Curious, wary, practical; a neighbour who comes when the shouting starts.",
        "acting_notes": "Stands with weight on one leg, looks around, points, steps back when frightened.",
    },
    "villager_2": {
        "name": "Villager (older man)", "role": "extra", "age": "about 65",
        "look": ("Narrow longer face, thinning grey hair, white stubble on cheeks and chin, deep wrinkles around the "
                 "eyes, heavy-lidded eyes, a slight hunch. A background cast member: simple face, plain readable "
                 "shapes. Holds nothing; hands relaxed or clasped low."),
        "outfit": ("A thick dark brown-grey woollen shawl draped over both shoulders, over a cream cotton kurta and "
                   "off-white dhoti-style pajama, worn flat chappals."),
        "accessories": ["shawl", "stubble"],
        "palette": {"skin": "#8f5d40", "hair": "#bdb6a8", "outfit": "#e6dcc6", "outfit_accent": "#5c4636", "detail": "#2a1a12"},
        "personality": "Weathered and quiet; has seen strange things and says little.",
        "acting_notes": "Stands very still, shakes his head slowly, mutters, grips the shawl at his chest.",
    },
}

STORY_ANGLES = {
    "wide": {
        "description": "Establishing wide at dusk: the dirt path running away between dry fields (left, distant cows, village roofs on the horizon) and the ragged dark forest edge on the right. For arrivals, running along the path, the cows.",
        "ground_y": 1500,
        "brief": (
            "Establishing wide shot at dusk, camera at adult eye height looking along the path: a dusty dirt path "
            "runs from the lower centre away to a vanishing point near the horizon between dry harvested fields on the "
            "left and a row of mango trees on the right; on the right side a dense forest edge: a ragged, organic tree "
            "line of many overlapping rounded canopies of different sizes and heights against the sky, with dark trunks "
            "visible beneath them and darker gaps between (never a straight slab, wall or geometric block, no hard "
            "diagonal edges); on the left the open fields with a few grazing cows far away and a low field edge; far off "
            "on the horizon a small cluster of village rooftops with one or two warm lit windows; hazy amber-to-brown sky "
            "glow low on the left with dust in the air."),
    },
    "bushes_low": {
        "description": "Low, inside the forest edge: dry thorny bushes and heaps of dead leaves under tall dark trunks, deep black forest behind. For searching the bushes, someone lying hidden in the leaves, close dread.",
        "ground_y": 1450,
        "brief": (
            "Low camera at knee height looking into the forest edge: dry thorny bushes, tangled twigs and heaps of "
            "dead leaves fill the middle ground, with a few pale gaps of path; dark tree trunks rise out of the top "
            "of the frame; a little dusk light low from the left catches the dry leaves; the forest behind is deep "
            "brown-black. A place where a person could lie hidden in the bushes."),
    },
    "reverse": {
        "description": "Looking back from the forest edge along the path to the distant village lights, open fields and mango-tree silhouettes either side; the forest is behind the camera. For leaving, villagers coming from the village, looking back at the village.",
        "ground_y": 1500,
        "brief": (
            "Reverse angle from the forest edge looking back along the path towards the village: the dirt path runs "
            "away from the lower centre towards distant village lights (a few small warm windows and a faint glow on "
            "the horizon), the sky is a deepening dusk blue-brown, silhouettes of mango trees and a field edge on "
            "either side; the dark forest edge is behind the camera, so only its shadow and a few branch tips frame "
            "the sides."),
    },
}

# --------------------------------------------------------------------------- small helpers


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")   # one per writer
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load(bible_path: Path) -> dict:
    return json.loads(Path(bible_path).read_text(encoding="utf-8"))


LOCK_FILE = ".kit.lock"


@contextmanager
def kit_lock(folder: Path):
    """Hold the design folder's lock: threads of this process (a thread lock) and other processes (an flock on
    <folder>/.kit.lock). Every read-modify-write of bible.json and the kit's plan files goes through it."""
    folder = Path(folder).resolve()
    held = _HELD.__dict__.setdefault("folders", set())
    with _BIBLE_LOCK:
        if folder in held:              # this thread holds it already: a second flock would wait on itself
            yield
            return
        folder.mkdir(parents=True, exist_ok=True)
        with _flock(folder / LOCK_FILE):
            held.add(folder)
            try:
                yield
            finally:
                held.discard(folder)


@contextmanager
def _flock(path: Path):
    with open(path, "a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


_SHEET_LOCK = threading.Lock()


def update_json(path: Path, fn: Callable[[dict], None], default: dict | None = None) -> dict:
    """Reload a JSON file of the design folder under kit_lock, apply fn, write it back atomically; returns it."""
    path = Path(path)
    with kit_lock(path.parent):
        data = _load(path) if path.is_file() else json.loads(json.dumps(default if default is not None else {}))
        fn(data)
        _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        return data


def _look_cfg(cfg: dict, bible_path) -> dict:
    """The config with the bible's look's drawing level (decision 0055): a rich look's prompt lines, reference frames,
    rig switch and SVG limits. A story's config already has them (stories.story_cfg); a flat look is unchanged."""
    if (cfg or {}).get(look_drawing.KEY):
        return cfg
    try:
        return look_drawing.apply_bible(cfg, _load(Path(bible_path)))
    except (OSError, ValueError):
        return cfg


def _update(bible_path: Path, fn: Callable[[dict], None]) -> None:
    """Reload bible.json, apply fn, write it back atomically. Safe when several steps or processes draw into the same
    kit at once, as long as fn changes only the entries its caller owns."""
    with kit_lock(Path(bible_path).parent):
        bible = _load(bible_path)
        fn(bible)
        _atomic_write(Path(bible_path), json.dumps(bible, ensure_ascii=False, indent=2))


def _pick(bible: dict, characters) -> list[dict]:
    if characters is None:
        return list(bible["characters"])
    have = {c["id"] for c in bible["characters"]}
    unknown = sorted(set(characters) - have)
    if unknown:
        raise ValueError(f"unknown character(s): {', '.join(unknown)}")
    return [c for c in bible["characters"] if c["id"] in set(characters)]


def _model(cfg: dict) -> str:
    return cfg.get("model_bible", cfg["model_compose"])


def _result() -> dict:
    return {"done": {}, "failed": {}, "skipped": []}


def _run(tasks: list, one: Callable) -> None:
    if tasks:
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(one, tasks))


DRAW_DEFAULTS = {"effort": "high", "max_tokens": 32000}
DRAW_MAX_TOKENS = {"s4_pose_svg": 64000}


def draw_call(cfg: dict, name: str) -> dict:
    """Model, effort and max_tokens of one kind of drawing call (prompt name, e.g. "s4_pose_svg"). Config, all
    optional: `draw_model` / `draw_effort` maps keyed by the prompt name without "s4_" ("pose_svg", "set_angle", ...)
    or "default". Nothing set: the model_bible model at high effort, as before."""
    short = name.removeprefix("s4_")

    def pick(key: str, fallback):
        m = cfg.get(key)
        if isinstance(m, dict):
            return m.get(short) or m.get(name) or m.get("default") or fallback
        return m or fallback

    return {"model": pick("draw_model", _model(cfg)), "effort": pick("draw_effort", DRAW_DEFAULTS["effort"]),
            "max_tokens": DRAW_MAX_TOKENS.get(name, DRAW_DEFAULTS["max_tokens"])}


# drawings of a whole figure: a missing data-hand is added in code (svgkit.add_missing_hands)
HAND_KINDS = ("s4_character_svg", "s4_view_svg", "s4_height_svg", "s4_rig_upgrade")


def _draw(llm, cfg: dict, name: str, variables: dict, check: Callable[[str], tuple]) -> tuple:
    """Ask for an SVG, validating with check(svg) -> (problems, extra) or (problems, extra, repaired_svg) when the
    check repaired the drawing in code. Returns (svg, attempts, extra, notes); raises StageError after the retries.
    The model, effort and length come from draw_call."""
    attempts = {"n": 0}
    last: dict = {}

    def validate(data):
        attempts["n"] += 1
        svg = data.get("svg")
        if not isinstance(svg, str) or not svg.strip():
            raise ValueError("the answer has no svg")
        fixes: list[str] = []
        if name in HAND_KINDS:
            svg, fixes = add_missing_hands(svg)
        if look_drawing.variant(cfg):          # a rich drawing's effects go in one root <defs> (decision 0055)
            svg, moved = hoist_defs(svg)
            fixes += moved
        out = check(svg)
        probs, extra = out[0], out[1]
        if len(out) > 2 and out[2]:
            svg = out[2]
        if len(out) > 3:
            fixes += list(out[3] or [])
        if probs:
            raise ValueError("; ".join(probs))
        if svg != data["svg"]:
            data["svg"] = svg
            Console().print(f"· {name}: repaired in code: {'; '.join(fixes) or 'yes'}", highlight=False)
        last["extra"] = extra

    call = draw_call(cfg, name)
    data = llm.ask(name, variables, schema=SVG_SCHEMA, model=call["model"], effort=call["effort"],
                   max_tokens=call["max_tokens"], validate=validate, retries=2)
    return data["svg"], attempts["n"], last.get("extra"), data.get("notes", "")


def _kb(svg: str) -> float:
    return len(svg.encode("utf-8")) / 1024


def _group_ids(svg: str) -> set[str]:
    import xml.etree.ElementTree as ET
    root = ET.fromstring(svg)
    return {el.get("id") for el in root.iter() if el.get("id") and el.tag.rsplit("}", 1)[-1] == "g"}


def char_rig(svg: str, m: dict) -> dict:
    """Rig entry for a character drawing: pivots, bbox, head_bbox, accessories, legs (hip pivots), hands."""
    info = parts_info(svg)
    anchors = rig_anchors(svg)
    return {"pivots": info.get("pivots"), "bbox": m.get("bbox"), "head_bbox": (m.get("parts") or {}).get("head"),
            "accessories": info.get("accessories"), "legs": anchors["legs"], "hands": anchors["hands"],
            "drag": drag_parts(svg)}


def anchor_problems(measure: dict, svg: str) -> list[str]:
    """Hips must sit inside the figure's bbox around mid-height, palms near their arm."""
    probs: list[str] = []
    bb = measure.get("bbox")
    a = rig_anchors(svg)
    if bb:
        x, y, w, h = bb
        for side, (px, py) in a["legs"].items():
            if not (x - 20 <= px <= x + w + 20 and y + 0.30 * h <= py <= y + 0.90 * h):
                probs.append(f"#leg-{side} hip pivot {px:.0f},{py:.0f} is not at the hips (the figure spans y={y:.0f}..{y + h:.0f}); "
                             "put the pivot at the hip joint where the leg meets the body")
    parts = measure.get("parts") or {}
    for side, (px, py) in a["hands"].items():
        pb = parts.get(f"arm-{side}")
        if pb and pb[2] > 0 and not (pb[0] - 50 <= px <= pb[0] + pb[2] + 50 and pb[1] - 50 <= py <= pb[1] + pb[3] + 50):
            probs.append(f"#arm-{side} data-hand {px:.0f},{py:.0f} is more than 50px from the arm's drawing; "
                         "put it at the centre of the palm")
    return probs


def prop_geometry_problems(measure: dict, spec: dict, svg: str) -> list[str]:
    vw, vh = spec["viewbox"]
    gx, gy = spec["ground"]
    probs: list[str] = []
    bb = measure.get("bbox")
    if not bb or bb[2] <= 0:
        return ["could not measure the prop's bounding box (nothing drawn?)"]
    x, y, w, h = bb
    if x < -2 or y < -2 or x + w > vw + 2 or y + h > vh + 2:
        probs.append(f"the prop extends outside the {vw}x{vh} canvas (bbox x={x:.0f}..{x + w:.0f}, y={y:.0f}..{y + h:.0f}); "
                     "redraw it inside the viewBox")
    need = float(spec.get("min_fill", 0.6))
    if max(w / vw, h / vh) < need:
        probs.append(f"the prop is too small: it spans {w:.0f}x{h:.0f} of the {vw}x{vh} canvas; fill at least "
                     f"{need * 100:.0f}% of the width or height")
    if y + h < gy - 60:
        probs.append(f"the prop ends at y={y + h:.0f}, far above its ground point y={gy}; it must rest on the ground point")
    groups = measure.get("groups") or {}
    pivots = prop_groups_info(svg, list(spec["groups"]))
    for g in spec["groups"]:
        gb = groups.get(g)
        if not gb or gb[2] <= 0 or gb[3] <= 0:
            probs.append(f"#{g} has an empty bounding box (nothing visible drawn in it)")
            continue
        pv = (pivots.get(g) or {}).get("pivot")
        if pv and spec["groups"][g] and not (gb[0] - 60 <= pv[0] <= gb[0] + gb[2] + 60 and gb[1] - 60 <= pv[1] <= gb[1] + gb[3] + 60):
            probs.append(f"#{g} data-pivot {pv[0]:.0f},{pv[1]:.0f} is more than 60 units from the group's drawing; "
                         "put the pivot at the joint/base it rotates around")
    return probs


# --------------------------------------------------------------------------- 1. rig upgrade
def ensure_rig_upgrade(bible_path, cfg: dict, characters=None, force: bool = False) -> dict:
    """Regroup each character's standing SVG (legs, hand anchors) without changing how it looks. The old drawing
    is kept as characters/<id>.v1.svg; the new one replaces it only when valid and pixel-identical (< 2 % mean
    difference). Also records characters[i].views.front."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    chars = _pick(bible, characters)
    res = _result()
    tasks = []
    for c in chars:
        cur = (bdir / c["svg"]).read_text(encoding="utf-8")
        upgraded = not validate_rig_extras(cur, CHAR_VB)
        if force or not upgraded:
            tasks.append(c)
        else:
            res["skipped"].append(c["id"])
    llm = LLM(cfg, bdir / "llm") if tasks else None

    def one(c):
        cid = c["id"]
        path = bdir / c["svg"]
        v1 = path.with_name(f"{cid}.v1.svg")
        old = (v1 if v1.exists() else path).read_text(encoding="utf-8")
        old_groups = _group_ids(old)
        old_pivots = parts_info(old)["pivots"]

        def check(svg):
            probs = validate_svg(svg, CHAR_VB, limits=look_drawing.limits(cfg)) + validate_rig_extras(svg, CHAR_VB)
            if probs:
                return probs, None
            lost = sorted(old_groups - _group_ids(svg))
            if lost:
                probs.append("these groups of the approved drawing are missing now: " + ", ".join(lost) + "; keep every existing id")
            newp = parts_info(svg)["pivots"]
            for k, v in old_pivots.items():
                nv = newp.get(k)
                if not nv or abs(nv[0] - v[0]) > 1 or abs(nv[1] - v[1]) > 1:
                    probs.append(f"#{k} data-pivot changed from {v[0]:g} {v[1]:g}; keep the existing pivots exactly")
            if probs:
                return probs, None
            m = measure_svgs(cfg, {cid: svg}, {cid: CHAR_VB})[cid]
            probs = geometry_problems(m, viewbox=CHAR_VB, min_fill=("h", 0.5)) + anchor_problems(m, svg)
            if probs:
                return probs, None
            d = image_diff(cfg, old, svg, CHAR_VB)
            if d["diff"] > IDENTITY_TOL:
                probs.append(f"the drawing no longer looks like the approved one (mean pixel difference {d['diff'] * 100:.1f}%, "
                             f"limit {IDENTITY_TOL * 100:.0f}%): you changed shapes, colours or drawing order. Reproduce the "
                             "original shapes exactly; only regroup them and add data-pivot/data-hand")
            return probs, (m, d["diff"])

        try:
            svg, n, extra, _ = _draw(llm, cfg, "s4_rig_upgrade", {"svg": old}, check)
        except StageError as e:
            say(f"[red]✗ rig {cid}[/red]  {e}", highlight=False)
            res["failed"][cid] = str(e)
            return
        m, diff = extra
        if not v1.exists():
            v1.write_text((path).read_text(encoding="utf-8"), encoding="utf-8")
        path.write_text(svg, encoding="utf-8")
        _set_front(bible_path, cid, svg, m)
        res["done"][cid] = {"attempts": n, "kb": round(_kb(svg), 1), "diff": round(diff, 4)}
        say(f"✓ rig {cid} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''} (pixel diff {diff * 100:.2f}%)", highlight=False)

    _run(tasks, one)
    # already-upgraded characters: make sure views.front exists
    need = [c for c in chars if c["id"] in res["skipped"] and not (c.get("views") or {}).get("front")]
    if need:
        txt = {c["id"]: (bdir / c["svg"]).read_text(encoding="utf-8") for c in need}
        meas = measure_svgs(cfg, txt, {k: CHAR_VB for k in txt})
        for c in need:
            _set_front(bible_path, c["id"], txt[c["id"]], meas[c["id"]])
    return res


def _set_front(bible_path: Path, cid: str, svg: str, m: dict) -> None:
    rig = char_rig(svg, m)

    def fn(b):
        c = next(x for x in b["characters"] if x["id"] == cid)
        entry = {"svg": c["svg"], "viewbox": list(CHAR_VB), "ground": list(CHAR_GROUND), "rig": rig}
        c["rig"] = {**(c.get("rig") or {}), **{k: v for k, v in rig.items() if k != "head_bbox"}}
        c.setdefault("poses", {})["standing"] = entry
        c.setdefault("views", {})["front"] = entry

    _update(bible_path, fn)


# --------------------------------------------------------------------------- 2. turnaround views (decision 0030)
def view_key(cid: str, view: str) -> str:
    """How ensure_views names one drawing in its result: "<character>/<view>"."""
    return f"{cid}/{view}"


def ensure_views(bible_path, cfg: dict, characters=None, force: bool = False, notes: dict | None = None,
                 views: tuple[str, ...] = ("three_quarter",)) -> dict:
    """Draw each character's other angles (reelgen/views.py: three_quarter, side, back) from its front drawing and keep
    one only when code finds it the same character. Results are keyed "<character>/<view>" (view_key).
    notes: {character id: the creator's change request for that redraw}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import views as vw
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    chars = _pick(bible, characters)
    res = _result()
    tasks = []
    for c in chars:
        for view in views:
            entry = (c.get("views") or {}).get(view)
            if not force and entry and (bdir / entry["svg"]).exists():
                res["skipped"].append(view_key(c["id"], view))
            else:
                tasks.append((c, view))
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "characters").mkdir(parents=True, exist_ok=True)
    fronts: dict[str, tuple[str, dict]] = {}
    lock = threading.Lock()

    def front_of(c) -> tuple[str, dict]:
        with lock:
            if c["id"] not in fronts:
                txt = (bdir / c["svg"]).read_text(encoding="utf-8")
                fronts[c["id"]] = (txt, measure_svgs(cfg, {c["id"]: txt}, {c["id"]: CHAR_VB})[c["id"]])
            return fronts[c["id"]]

    def one(task):
        c, view = task
        cid, key = c["id"], view_key(task[0]["id"], task[1])
        empty = set(vw.SPECS[view]["empty"])
        front, front_m = front_of(c)
        info = {k: v for k, v in c.items() if k not in ("svg", "rig", "poses", "views")}
        if (notes or {}).get(cid):
            info["change_request"] = notes[cid]

        def check(svg):
            probs = validate_svg(svg, CHAR_VB, empty_ok=empty, limits=look_drawing.limits(cfg)) + validate_rig_extras(svg, CHAR_VB) + drag_problems(svg, CHAR_VB)
            if probs:
                return probs, None
            m = measure_svgs(cfg, {cid: svg}, {cid: CHAR_VB})[cid]
            geo = [p for p in geometry_problems(m, viewbox=CHAR_VB, min_fill=("h", 0.7))
                   if not any(p.startswith(f"#{e} ") for e in empty)]
            probs = geo + anchor_problems(m, svg) + vw.match_problems(view, front_m, m, front, svg)
            return probs, m

        try:
            svg, n, m, _ = _draw(llm, cfg, "s4_view_svg",
                                 {"character": info, "front_svg": front, **vw.prompt_variables(view)}, check)
        except StageError as e:
            say(f"[red]✗ view {cid} {view}[/red]  {e}", highlight=False)
            res["failed"][key] = str(e)
            return
        rel = f"characters/{cid}_{view}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        entry = {"svg": rel, "viewbox": list(CHAR_VB), "ground": list(CHAR_GROUND), "rig": char_rig(svg, m)}

        def fn(b):
            x = next(x for x in b["characters"] if x["id"] == cid)
            x.setdefault("views", {})[view] = entry
            for hv in (x.get("heights") or {}).values():   # the drawings from other heights were made from the old one
                hv.pop(view, None)

        _update(bible_path, fn)
        res["done"][key] = {"attempts": n, "kb": round(_kb(svg), 1)}
        say(f"✓ view {cid} {view} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''}", highlight=False)

    _run(tasks, one)
    # angles that can carry joints get them (the side view: decision 0033), freshly drawn or drawn before this existed
    for c in chars:
        for view in views:
            if view in RIGGED_VIEWS and view_key(c["id"], view) in (*res["done"], *res["skipped"]):
                rig_view(bible_path, cfg, c["id"], view, force=view_key(c["id"], view) in res["done"])
    return res


RIGGED_VIEWS = ("side",)       # turned views reelgen/rig_convert.py can rig; three-quarter and back stay drawings


def rig_view(bible_path, cfg: dict, cid: str, view: str, force: bool = False) -> dict | None:
    """Give one turned view joints when its drawing converts cleanly (reelgen/rig_convert.py, no Claude call). The rig
    goes to characters/<id>_<view>_hose.json and the bible's views[view].hose; a drawing that does not convert stays a
    drawing and its views[view].hose_report says why. Without force, a view already rigged (or reported) is left as it
    is. Returns the report, or None when nothing was done."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import rig as rigmod, rig_convert
    bible_path = Path(bible_path).resolve()
    bible = _load(bible_path)
    c = next((x for x in bible.get("characters", []) if x["id"] == cid), None)
    entry = ((c or {}).get("views") or {}).get(view)
    if not entry or not entry.get("svg"):
        return None
    svg_path = bible_path.parent / entry["svg"]
    if not svg_path.is_file():
        return None
    svg = svg_path.read_text(encoding="utf-8")
    old = rigmod.load(bible_path.parent / rigmod.hose_file(entry)) if rigmod.hose_file(entry) else None
    if not force and ((old and rigmod.fits(old, svg)) or (entry.get("hose_report") and not old)):
        return None
    try:
        out = rig_convert.convert(svg, cfg, cid=cid, view=view)
    except Exception as e:   # noqa: BLE001 - joints are a bonus; they must never fail a drawing
        out = {"ok": False, "rig": None, "problems": [f"the drawing could not be measured: {e}"], "notes": []}
    rel = f"characters/{cid}_{view}_hose.json"
    hose = rigmod.stamp(out["rig"], svg) if out.get("ok") and out.get("rig") and out.get("legs") else None
    problems = list(out.get("problems") or [])
    if out.get("ok") and not out.get("legs"):
        problems.insert(0, "the legs could not be rigged, so it cannot walk with joints: " +
                        next((n for n in out.get("notes") or [] if n.startswith("legs")), "arms-only rig"))
    if hose:
        (bible_path.parent / rel).write_text(json.dumps(hose, ensure_ascii=False), encoding="utf-8")
    else:
        (bible_path.parent / rel).unlink(missing_ok=True)
    report = {"ok": bool(hose), "problems": problems[:3], "notes": list(out.get("notes") or [])[:4]}

    def fn(b):
        x = next(y for y in b["characters"] if y["id"] == cid)
        e = (x.get("views") or {}).get(view)
        if e is None:
            return
        e.pop("hose", None)
        e["hose_report"] = report
        if hose:
            e["hose"] = {"file": rel}

    _update(bible_path, fn)
    Console().print(f"{'✓' if hose else '·'} joints {cid} {view}: "
                    + ("rigged" if hose else (problems or ['not rigged'])[0]), highlight=False)
    return report


# --------------------------------------------------------------------------- 2a. poses of one character
def pose_key(cid: str, pose: str) -> str:
    """How ensure_pose_drawings names one pose in its failures: "<character> <pose>" (as the kit step shows it)."""
    return f"{cid} {pose}"


def ensure_pose_drawings(bible_path, cfg: dict, cid: str, briefs: dict[str, str], force: bool = False) -> dict:
    """Draw one character's poses ({pose: brief}; poses.POSES names) from its front drawing, all at once. Each pose is
    saved as characters/<id>_<pose>.svg and merged into bible.json on its own (only characters[cid].poses[pose]), so
    pieces drawing into the same kit at the same time lose nothing; then the character's pose sheet is rendered.
    Model and effort: draw_call(cfg, "s4_pose_svg"). Returns {"done": {pose: info}, "failed": {"<id> <pose>": error},
    "skipped": [pose]}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import poses as ps
    from reelgen.preview import render_pose_sheets
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    c = next((x for x in _load(bible_path)["characters"] if x["id"] == cid), None)
    if c is None:
        raise ValueError(f"unknown character {cid!r}")
    if not c.get("svg") or not (bdir / c["svg"]).is_file():
        raise ValueError(f"{cid} has no front drawing yet")
    for p in briefs:
        if p not in ps.POSES or p == "standing":
            raise ValueError(f"unknown pose {p!r}; choose from {', '.join(k for k in ps.POSES if k != 'standing')}")
    res = _result()
    have = c.get("poses") or {}
    tasks = []
    for p in briefs:
        if not force and (have.get(p) or {}).get("svg") and (bdir / have[p]["svg"]).is_file():
            res["skipped"].append(p)
        else:
            tasks.append(p)
    if not tasks:
        return res
    standing = (bdir / c["svg"]).read_text(encoding="utf-8")
    info = {k: v for k, v in c.items() if k not in ("svg", "rig", "poses")}
    llm = LLM(cfg, bdir / "llm")
    (bdir / "characters").mkdir(parents=True, exist_ok=True)

    def one(pose: str) -> None:
        spec = ps.POSES[pose]
        vb, gr = spec["viewbox"], spec["ground"]

        def check(svg):
            probs = validate_svg(svg, viewbox=vb, limits=look_drawing.limits(cfg)) + drag_problems(svg, vb)
            if probs:
                return probs, None
            m = measure_svgs(cfg, {cid: svg}, {cid: vb})[cid]
            return geometry_problems(m, viewbox=vb, min_fill=spec["min_fill"]), m

        variables = {"character": info, "standing_svg": standing, "pose": pose, "pose_brief": briefs[pose] or spec["brief"],
                     "viewbox": f"0 0 {vb[0]} {vb[1]}", "ground": f"{gr[0]} {gr[1]}"}
        try:
            svg, n, m, _ = _draw(llm, cfg, "s4_pose_svg", variables, check)
        except StageError as e:
            say(f"[red]✗ {cid} {pose}[/red]  {e}", highlight=False)
            res["failed"][pose_key(cid, pose)] = str(e)
            return
        rel = f"characters/{cid}_{pose}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        entry = {"svg": rel, "viewbox": list(vb), "ground": list(gr), "rig": ps._rig(svg, m),
                 "brief": briefs[pose] or spec["brief"]}   # the storyboard reads what the drawing shows

        def fn(b):
            x = next(y for y in b["characters"] if y["id"] == cid)
            got = {**(x.get("poses") or {}), pose: entry}
            x["poses"] = {k: got[k] for k in ps._pose_order(got)}

        _update(bible_path, fn)
        res["done"][pose] = {"attempts": n, "kb": round(_kb(svg), 1)}
        say(f"✓ {cid} {pose} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''}", highlight=False)

    _run(tasks, one)
    if res["done"]:
        _pose_sheet(bible_path, cfg, cid, render_pose_sheets)
    return res


def _pose_sheet(bible_path: Path, cfg: dict, cid: str, render_pose_sheets) -> None:
    """The character's pose sheet (a preview only: a failure is printed, never raised). One at a time per folder: the
    sheets share a scratch folder."""
    bdir = bible_path.parent
    try:
        with _SHEET_LOCK, _flock(bdir / ".sheet.lock"):
            bible = _load(bible_path)
            c = next(x for x in bible["characters"] if x["id"] == cid)
            draw = {cid: {k: ((bdir / v["svg"]).read_text(encoding="utf-8"), tuple(v["viewbox"]), tuple(v["ground"]))
                          for k, v in (c.get("poses") or {}).items() if v.get("svg") and (bdir / v["svg"]).is_file()}}
            if len(draw[cid]) < 2:
                return
            sheets = render_pose_sheets(cfg, bible, draw, bdir / "characters")
        _update(bible_path, lambda b: b.setdefault("previews", {}).update(
            {f"poses_{k}": f"characters/{Path(p).name}" for k, p in sheets.items()}))
    except Exception as e:   # noqa: BLE001 - the sheet is for people to look at; the poses are saved
        Console().print(f"[yellow]· pose sheet {cid}: {e}[/yellow]", highlight=False)


# --------------------------------------------------------------------------- 2b. floppy parts (animation principle: drag)
_DRAG_SKIP = ("svg", "rig", "poses", "views", "hose", "hose_report", "drag", "lineup", "library_id", "library_drawings")


def _drag_label(parts: list[dict]) -> str:
    return ", ".join(f"{p['id']} ({p['drag']:g})" for p in parts if p.get("id") and p.get("drag") is not None) or "none yet"


def _drag_redraw(llm, cfg: dict, cid: str, old: str, label: str, front_parts: str, info: dict, note: str | None,
                 empty: frozenset = frozenset(), viewbox: tuple = CHAR_VB, min_fill: tuple | None = None) -> tuple:
    """Ask for `old` with its floppy parts marked and accept only a drawing that looks the same. `viewbox` and `min_fill`
    are the drawing's own (a pose is 600x900 or 900x600). Returns (svg, attempts, measure, diff, notes); raises
    StageError when no answer passed."""
    viewbox = tuple(viewbox)
    old_groups, old_pivots = _group_ids(old), parts_info(old)["pivots"]
    old_hands = rig_anchors(old)["hands"]
    rigged = not validate_rig_extras(old, viewbox)
    tol = float(cfg.get("drag_identity_tol", IDENTITY_TOL))

    def check(svg):
        probs = validate_svg(svg, viewbox, empty_ok=empty, limits=look_drawing.limits(cfg)) + (validate_rig_extras(svg, viewbox) if rigged else [])
        if probs:
            return probs, None
        lost = sorted(old_groups - _group_ids(svg))
        if lost:
            probs.append("these groups of the approved drawing are missing now: " + ", ".join(lost) + "; keep every existing id")
        newp = parts_info(svg)["pivots"]
        for k, v in old_pivots.items():
            nv = newp.get(k)
            if not nv or abs(nv[0] - v[0]) > 1 or abs(nv[1] - v[1]) > 1:
                probs.append(f"#{k} data-pivot changed from {v[0]:g} {v[1]:g}; keep the existing pivots exactly")
        newh = rig_anchors(svg)["hands"]
        for k, v in old_hands.items():
            nv = newh.get(k)
            if not nv or abs(nv[0] - v[0]) > 1 or abs(nv[1] - v[1]) > 1:
                probs.append(f"#arm-{k} data-hand changed from {v[0]:g} {v[1]:g}; keep it exactly")
        probs += drag_problems(svg, viewbox)
        if probs:
            return probs, None
        m = measure_svgs(cfg, {cid: svg}, {cid: viewbox})[cid]
        probs = [p for p in geometry_problems(m, viewbox=viewbox, min_fill=min_fill or ("h", 0.5 if not empty else 0.35))
                 if not any(p.startswith(f"#{e} ") for e in empty)]
        if probs:
            return probs, None
        d = image_diff(cfg, old, svg, viewbox)
        if d["diff"] > tol:
            probs.append(f"the drawing no longer looks like the approved one (mean pixel difference {d['diff'] * 100:.1f}%, "
                         f"limit {tol * 100:.0f}%): you changed shapes, colours or drawing order. Reproduce the original "
                         "shapes exactly; only wrap the floppy shapes in groups (and split a shape along the line where the "
                         "floppy part begins)")
        return probs, (m, d["diff"])

    variables = {"svg": old, "view_label": label, "character": dict(info, change_request=note) if note else info,
                 "front_parts": front_parts}
    svg, n, extra, notes = _draw(llm, cfg, "s4_drag_parts", variables, check)
    return svg, n, extra[0], extra[1], notes


def ensure_drag_parts(bible_path, cfg: dict, cid: str, note: str | None = None,
                      rig_front: Callable[[str], None] | None = None, only: set[str] | None = None) -> dict:
    """Mark the floppy parts (hair, dupatta, strap, tail...) of an existing character's drawing, of its drawn angles and
    of its pose drawings (sitting, kneeling, lying) without changing how they look (checked against the original, like
    the rig upgrade). The front's old drawing is kept as characters/<id>.pre-drag.svg; `rig_front(new svg)` re-rigs the
    front; a rigged side view is re-rigged. A view or pose that fails keeps its old drawing and the bible's
    `drag.failed` says why; the front failing raises StageError. `only` ({"front", "views", "poses"}) chooses what is
    (re)marked (None = all); the rest keeps its drawing and its record."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import poses as ps
    from reelgen import views as vw
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    c = _pick(_load(bible_path), [cid])[0]
    info = {k: v for k, v in c.items() if k not in _DRAG_SKIP}
    llm = LLM(cfg, bdir / "llm")
    res = {"done": {}, "failed": {}}
    want = {"front", "views", "poses"} if only is None else set(only)
    prev = c.get("drag") if isinstance(c.get("drag"), dict) else {}
    record: dict = {"parts": [], "views": {}, "poses": {}, "failed": {}, "notes": []}
    if only is not None:      # a partial run keeps what it does not redo
        for k in ("parts", "views", "poses", "failed", "notes"):
            if k in prev:
                record[k] = json.loads(json.dumps(prev[k]))

    def finish():
        rec = dict(record)

        def fn(b):
            next(x for x in b["characters"] if x["id"] == cid)["drag"] = rec

        _update(bible_path, fn)

    path = bdir / c["svg"]
    old = path.read_text(encoding="utf-8")
    if "front" in want:
        record["failed"].pop("front", None)
        try:
            svg, n, m, diff, notes = _drag_redraw(llm, cfg, cid, old, "front view", "none yet", info, note)
        except StageError as e:
            say(f"[red]✗ floppy parts {cid}[/red]  {e}", highlight=False)
            record["failed"]["front"] = str(e)
            res["failed"]["front"] = str(e)
            finish()
            raise
        if svg != old:
            backup = path.with_name(f"{cid}.pre-drag.svg")
            if not backup.exists():
                backup.write_text(old, encoding="utf-8")
            path.write_text(svg, encoding="utf-8")
            _set_front(bible_path, cid, svg, m)
            if rig_front is not None:
                rig_front(svg)
        front = drag_parts(svg)
        record["parts"] = [p["id"] for p in front]
        record["notes"].append(notes)
        res["done"]["front"] = {"parts": record["parts"], "diff": round(diff, 4), "attempts": n}
        say(f"✓ floppy parts {cid} front: {', '.join(record['parts']) or 'none'}", highlight=False)
    else:
        front = drag_parts(old)

    lock = threading.Lock()
    todo = []       # (key, kind, label, svg path, viewbox, min_fill, empty)
    cur = _pick(_load(bible_path), [cid])[0]
    if "views" in want:
        for view in vw.VIEWS:
            entry = (cur.get("views") or {}).get(view)
            if entry and entry.get("svg") and (bdir / entry["svg"]).is_file():
                todo.append((view, "view", vw.SPECS[view]["label"], entry["svg"], CHAR_VB, None,
                             frozenset(vw.SPECS[view]["empty"])))
    if "poses" in want:
        for pose, entry in (cur.get("poses") or {}).items():
            if pose != "standing" and entry and entry.get("svg") and (bdir / entry["svg"]).is_file():
                spec = ps.POSES.get(pose) or {}
                vb = tuple(spec.get("viewbox") or entry.get("viewbox") or CHAR_VB)
                todo.append((pose, "pose", f"{pose} pose", entry["svg"], vb, spec.get("min_fill"), frozenset()))
    for key, *_ in todo:
        record["failed"].pop(key, None)

    def one(task):
        key, kind, label, rel, vb, min_fill, empty = task
        vold = (bdir / rel).read_text(encoding="utf-8")
        try:
            vsvg, vn, vm, vdiff, vnotes = _drag_redraw(llm, cfg, cid, vold, label, _drag_label(front), info, note,
                                                       empty=empty, viewbox=vb, min_fill=min_fill)
        except StageError as e:
            say(f"[red]✗ floppy parts {cid} {key}[/red]  {e}", highlight=False)
            with lock:
                record["failed"][key] = res["failed"][key] = str(e)
            return
        if vsvg != vold:
            (bdir / rel).write_text(vsvg, encoding="utf-8")
        ids = [p["id"] for p in drag_parts(vsvg)]

        def fn(b):
            x = next(y for y in b["characters"] if y["id"] == cid)
            if kind == "view":
                x["views"][key]["rig"] = char_rig(vsvg, vm)
            else:
                e = x["poses"][key]
                e["rig"] = dict(e.get("rig") or {}, drag=drag_parts(vsvg))

        if vsvg != vold or kind == "pose":
            _update(bible_path, fn)
        with lock:
            record["views" if kind == "view" else "poses"][key] = ids
            record["notes"].append(f"{key}: {vnotes}")
            res["done"][key] = {"parts": ids, "diff": round(vdiff, 4), "attempts": vn}
        say(f"✓ floppy parts {cid} {key}: {', '.join(ids) or 'none'}", highlight=False)

    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, todo))
    for key, kind, *_ in todo:
        if kind == "view" and key in RIGGED_VIEWS and key in res["done"]:
            rig_view(bible_path, cfg, cid, key, force=True)
    finish()
    return res


# --------------------------------------------------------------------------- 3b. prop angles (decision 0034)
PROP_SIDE_SCHEMA = {"type": "object", "additionalProperties": False,
                    "required": ["drawn_from", "drawn_facing", "same_all_round", "why"],
                    "properties": {"drawn_from": {"type": "string", "enum": ["front", "three_quarter", "side", "back", "top"]},
                                   "drawn_facing": {"type": "string", "enum": ["right", "left", "none"]},
                                   "same_all_round": {"type": "boolean"}, "why": {"type": "string"}}}
PROP_VIEW_LABELS = {
    "front": ("from the front", "its front faces the camera straight on (a car's bonnet and headlights, a phone's or a "
                                "TV's screen, a chair's seat edge); nothing of its sides shows but a sliver"),
    "three_quarter": ("three-quarter, facing right", "turned 45 degrees: its front points towards the viewer's right, "
                                                     "so the front and its left side both show, the far side shorter"),
    "side": ("from the side, facing right", "in profile: its front points to the viewer's right; a flat thing (a phone, "
                                            "a book, a laptop) shows its edge, as thick as it really is"),
    "back": ("from behind", "the side opposite its front (a car's boot and tail lights, the back of a phone or a TV)"),
}
PROP_HEIGHT_TOL = 0.22       # a prop's other side is about as tall as its own drawing


def _drawn_label(entry: dict) -> str:
    v, f = entry.get("drawn_from") or "front", entry.get("drawn_facing")
    if v == "top":
        return "from above"
    label = PROP_VIEW_LABELS.get(v, PROP_VIEW_LABELS["front"])[0].replace(", facing right", "")
    return label + (f", facing {f}" if v in ("three_quarter", "side") and f in ("right", "left") else "")


def classify_props(bible_path, cfg: dict, pids: list[str]) -> dict:
    """Look once at each prop's drawing (a small vision call): which side it shows, which way it faces, and whether it
    looks alike from every side. Saved on the bible's prop entry (drawn_from, drawn_facing, same_all_round)."""
    from reelgen.looktrace.render import svg_to_png
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    lib = _load(bible_path).get("props") or {}
    res = _result()
    todo = [pid for pid in pids if pid in lib and (bdir / lib[pid]["svg"]).is_file()]
    if not todo:
        return res
    llm = LLM(cfg, bdir / "llm")
    shots = bdir / "props" / "_looked_at"
    shots.mkdir(parents=True, exist_ok=True)

    def one(pid):
        e = lib[pid]
        vb = e.get("viewbox") or [300, 300]
        k = 600 / max(vb)
        png = svg_to_png((bdir / e["svg"]).read_text(encoding="utf-8"), shots / f"{pid}.png",
                         max(1, int(vb[0] * k)), max(1, int(vb[1] * k)), background="#f6efe0")
        try:
            data = llm.ask("s4_prop_side", {"prop_id": pid, "description": e.get("description") or pid.replace("_", " ")},
                           schema=PROP_SIDE_SCHEMA, model=cfg.get("model_default"), effort="low", max_tokens=2000,
                           images=[png])
        except Exception as ex:  # noqa: BLE001
            res["failed"][pid] = str(ex)
            return

        def fn(b):
            x = (b.get("props") or {}).get(pid)
            if x is None:
                return
            x["drawn_from"] = data["drawn_from"]
            x["drawn_facing"] = data["drawn_facing"] if data["drawn_from"] in ("three_quarter", "side") else "none"
            x["same_all_round"] = bool(data["same_all_round"])

        _update(bible_path, fn)
        res["done"][pid] = {k: data[k] for k in ("drawn_from", "drawn_facing", "same_all_round")}
        Console().print(f"✓ looked at prop {pid}: drawn {data['drawn_from']}"
                        + (f" facing {data['drawn_facing']}" if data["drawn_facing"] != "none" else "")
                        + (", the same all round" if data["same_all_round"] else ""), highlight=False)

    _run(todo, one)
    return res


def ensure_prop_views(bible_path, cfg: dict, need: dict[str, list[str]], force: bool = False,
                      notes: dict | None = None) -> dict:
    """Draw props from the other sides the storyboard shows them from ({prop: [view, ...]}, reelgen/prop_angles.py),
    each from the prop's own drawing, and keep one only when it is the same object: same canvas and ground, about as
    tall, the same colours, the same named groups and anchors. -> props/<id>_<view>.svg, props.<id>.views.<view>.
    Results are keyed "<prop>/<view>". notes: {"<prop>/<view>": the creator's change request}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import views as vw
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    lib = bible.get("props") or {}
    res = _result()
    tasks = []
    for pid, views in need.items():
        e = lib.get(pid)
        if not e or not (bdir / e["svg"]).is_file():
            for v in views:
                res["failed"][f"{pid}/{v}"] = "the prop has no drawing to turn"
            continue
        for v in views:
            if v not in PROP_VIEW_LABELS or v == e.get("drawn_from"):
                continue
            if not force and ((e.get("views") or {}).get(v) or {}).get("svg") and (bdir / e["views"][v]["svg"]).is_file():
                res["skipped"].append(f"{pid}/{v}")
            else:
                tasks.append((pid, v))
    if not tasks:
        return res
    llm = LLM(cfg, bdir / "llm")

    def one(task):
        pid, view = task
        key = f"{pid}/{view}"
        e = lib[pid]
        main = (bdir / e["svg"]).read_text(encoding="utf-8")
        vb, gr = tuple(e.get("viewbox") or [300, 300]), tuple(e.get("ground") or [150, 300])
        groups = {g: bool((gi or {}).get("pivot")) for g, gi in ((e.get("rig") or {}).get("groups") or {}).items()}
        anchors = [k for k, src in (("grip", "grip"), ("beam", "beam_origin"), ("flame", "flame")) if e.get(src)]
        main_m = measure_groups(cfg, {pid: (main, vb, list(groups))})[pid]
        spec = {"viewbox": vb, "ground": gr, "groups": groups, "min_fill": 0.45}

        def check(svg):
            probs = validate_prop_svg(svg, vb, groups, anchors, limits=look_drawing.limits(cfg))
            if probs:
                return probs, None
            m = measure_groups(cfg, {pid: (svg, vb, list(groups))})[pid]
            probs = prop_geometry_problems(m, spec, svg)
            a, b = main_m.get("bbox"), m.get("bbox")
            if a and b and a[3] > 0:
                if abs(b[3] - a[3]) / a[3] > PROP_HEIGHT_TOL:
                    probs.append(f"it is {b[3]:.0f} units tall but the prop's own drawing is {a[3]:.0f}: seen from "
                                 f"another side it keeps its height (within {PROP_HEIGHT_TOL:.0%})")
                tol = max(6.0, 0.03 * vb[1])
                if abs((b[1] + b[3]) - (a[1] + a[3])) > tol:
                    probs.append(f"its bottom is at y={b[1] + b[3]:.0f} but the prop's own drawing rests at "
                                 f"y={a[1] + a[3]:.0f}: keep it standing on the same ground")
            if vw.colour_share(main, svg) < vw.COLOUR_SHARE:
                probs.append("it uses colours the prop's own drawing does not have: reuse its exact colours")
            return probs, m

        label, brief = PROP_VIEW_LABELS[view]
        info = {"prop_id": pid, "description": e.get("description") or pid.replace("_", " "),
                "drawn_label": _drawn_label(e), "view_label": label, "view_brief": brief, "prop_svg": main,
                "viewbox": f"0 0 {vb[0]} {vb[1]}", "ground": f"{gr[0]} {gr[1]}",
                "groups": ", ".join(f"#{g}" + (" (with data-pivot)" if pv else "") for g, pv in groups.items()) or "none",
                "anchors": _anchor_text({k: f"where the {k} is seen from this side" for k in anchors}) or "",
                "style": bible.get("style") or "",
                "change_request": (notes or {}).get(key) or ""}
        try:
            svg, n, m, _ = _draw(llm, cfg, "s4_prop_view_svg", info, check)
        except StageError as ex:
            say(f"[red]✗ prop {pid} {view}[/red]  {ex}", highlight=False)
            res["failed"][key] = str(ex)
            return
        rel = f"props/{pid}_{view}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        a = prop_anchors(svg)
        pivots = prop_groups_info(svg, list(groups))
        entry = {"svg": rel, "viewbox": list(vb), "ground": list(gr),
                 "rig": {"bbox": m["bbox"], "groups": {g: {"pivot": (pivots.get(g) or {}).get("pivot"),
                                                           "bbox": (m.get("groups") or {}).get(g)} for g in groups}}}
        for k, dst in (("grip", "grip"), ("beam", "beam_origin"), ("flame", "flame")):
            if k in a:
                entry[dst] = a[k]

        def fn(b):
            x = (b.get("props") or {}).get(pid)
            if x is not None:
                x.setdefault("views", {})[view] = entry

        _update(bible_path, fn)
        res["done"][key] = {"attempts": n, "kb": round(_kb(svg), 1)}
        say(f"✓ prop {pid} {view} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''}", highlight=False)

    _run(tasks, one)
    return res


# --------------------------------------------------------------------------- 3. props
def _anchor_text(anchors: dict) -> str:
    if not anchors:
        return ""
    names = {"grip": "data-grip", "beam": "data-beam", "flame": "data-flame"}
    parts = [f'`{names[k]}="X Y"` = {v}' for k, v in anchors.items()]
    return "Required attributes on the root `<svg>` element (viewBox units): " + "; ".join(parts) + "."


NO_CHARACTER_YET = ("(No character of this story is drawn yet. Follow the house style above: flat shapes, soft shading, "
                    "minimal outlines; an adult is about 820 units tall on a 600x900 canvas.)")


def prop_reference(bible: dict, bdir: Path) -> str:
    """The character a prop is drawn next to for scale and style: the first one drawn, else a note in its place."""
    for c in bible.get("characters") or []:
        if c.get("svg") and (bdir / c["svg"]).is_file():
            return (bdir / c["svg"]).read_text(encoding="utf-8")
    return NO_CHARACTER_YET


def ensure_props(bible_path, cfg: dict, props: dict | None = None, force: bool = False) -> dict:
    """props: {id: {"brief", "viewbox": (w, h), "ground": (x, y), "groups": {gid: needs_pivot}, "anchors": {name: description},
    "min_fill"}} (defaults to STORY_PROPS) -> props/<id>.svg and bible["props"][id]."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    say = Console().print
    props = STORY_PROPS if props is None else props
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    have = bible.get("props") or {}
    res = _result()
    tasks = []
    for pid in props:
        if not force and pid in have and (bdir / have[pid]["svg"]).exists():
            res["skipped"].append(pid)
        else:
            tasks.append(pid)
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "props").mkdir(parents=True, exist_ok=True)
    ref = prop_reference(bible, bdir)

    def reference_for(pid):
        """A prop with "same_as": <id> is drawn from the approved drawing of that prop (same animal, same look)."""
        base = props[pid].get("same_as")
        if base:
            entry = (_load(bible_path).get("props") or {}).get(base)
            if entry and (bdir / entry["svg"]).exists():
                return (bdir / entry["svg"]).read_text(encoding="utf-8")
        return ref

    def one(pid):
        spec = props[pid]
        vb, gr = tuple(spec["viewbox"]), tuple(spec["ground"])
        gdict = dict(spec.get("groups") or {})
        anchors = dict(spec.get("anchors") or {})

        def check(svg):
            probs = validate_prop_svg(svg, vb, gdict, list(anchors), limits=look_drawing.limits(cfg))
            if probs:
                return probs, None
            m = measure_groups(cfg, {pid: (svg, vb, list(gdict))})[pid]
            return prop_geometry_problems(m, spec, svg), m

        variables = {"style": bible["style"], "reference_svg": reference_for(pid), "prop_id": pid, "brief": spec["brief"],
                     "viewbox": f"0 0 {vb[0]} {vb[1]}", "ground": f"{gr[0]} {gr[1]}", "anchors": _anchor_text(anchors)}
        try:
            svg, n, m, _ = _draw(llm, cfg, "s4_prop_svg", variables, check)
        except StageError as e:
            say(f"[red]✗ prop {pid}[/red]  {e}", highlight=False)
            res["failed"][pid] = str(e)
            return
        rel = f"props/{pid}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        a = prop_anchors(svg)
        pivots = prop_groups_info(svg, list(gdict))
        entry = {"svg": rel, "viewbox": list(vb), "ground": list(gr)}
        if "grip" in a:
            entry["grip"] = a["grip"]
        if "beam" in a:
            entry["beam_origin"] = a["beam"]
        if "flame" in a:
            entry["flame"] = a["flame"]
        entry["rig"] = {"bbox": m["bbox"], "groups": {g: {"pivot": (pivots.get(g) or {}).get("pivot"), "bbox": m["groups"].get(g)}
                                                      for g in gdict}}

        def fn(b):
            b.setdefault("props", {})[pid] = entry

        _update(bible_path, fn)
        res["done"][pid] = {"attempts": n, "kb": round(_kb(svg), 1)}
        say(f"✓ prop {pid} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''}", highlight=False)

    # props that copy another prop wait until that one is drawn
    first = [t for t in tasks if props[t].get("same_as") not in tasks]
    _run(first, one)
    _run([t for t in tasks if t not in first], one)
    return res


# --------------------------------------------------------------------------- 4. extras
_EXTRA_RIG_TEXT = (
    "Rig requirements (in addition to the structure described): inside `#body` add two groups for the legs, "
    '`<g id="leg-l" data-pivot="X Y">` (the viewer\'s left leg with its foot/shoe and trouser part below the hip) and '
    '`<g id="leg-r" data-pivot="X Y">`, pivot at the hip joint; if a long kurta hides the legs, group the visible '
    'lower legs and feet. Add `data-hand="X Y"` (the centre of the palm, in viewBox units) to both `#arm-l` and '
    "`#arm-r`. Keep a simple face: big simple eyes, a few lines only. Match the flat style, outline weight and "
    "proportions of the existing cast; keep the palette harmonised with them.")
# the same for a look drawn as a rich illustration (decision 0055): the face keeps the look's detail
_EXTRA_RIG_TEXT_RICH = _EXTRA_RIG_TEXT.replace(
    "Keep a simple face: big simple eyes, a few lines only. Match the flat style, outline weight and ",
    "Give the face the look's full detail (eyelids, a shaped nose, lips, age lines). Match the finish, outline weight and ")


def extra_rig_text(cfg: dict | None) -> str:
    """The rig requirements a new character's drawing is given, by the story's look."""
    return _EXTRA_RIG_TEXT_RICH if look_drawing.variant(cfg) else _EXTRA_RIG_TEXT


def ensure_extras(bible_path, cfg: dict, extras: dict | None = None, force: bool = False) -> dict:
    """Background villagers as normal characters (role "extra", scale 1.0), drawn with the leg/hand rig from the start."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    say = Console().print
    extras = STORY_EXTRAS if extras is None else extras
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    have = {c["id"]: c for c in bible["characters"]}
    res = _result()
    tasks = []
    for eid in extras:
        c = have.get(eid)
        if not force and c and (bdir / c["svg"]).exists():
            res["skipped"].append(eid)
        else:
            tasks.append(eid)
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "characters").mkdir(parents=True, exist_ok=True)
    cast = {c["id"]: c.get("palette") for c in bible["characters"] if c.get("role") != "extra"}

    def one(eid):
        spec = extras[eid]

        def check(svg):
            probs = validate_svg(svg, CHAR_VB, limits=look_drawing.limits(cfg)) + validate_rig_extras(svg, CHAR_VB)
            if probs:
                return probs, None
            m = measure_svgs(cfg, {eid: svg}, {eid: CHAR_VB})[eid]
            return geometry_problems(m, viewbox=CHAR_VB, min_fill=("h", 0.7)) + anchor_problems(m, svg), m

        character = {"id": eid, **spec, "scale": 1.0, "cast_palettes_for_harmony": cast,
                     "rig_requirements": extra_rig_text(cfg)}
        try:
            svg, n, m, notes = _draw(llm, cfg, "s4_character_svg",
                                     {"character": character, "style": bible["style"], "mood": bible["story"]["mood"]}, check)
        except StageError as e:
            say(f"[red]✗ extra {eid}[/red]  {e}", highlight=False)
            res["failed"][eid] = str(e)
            return
        rel = f"characters/{eid}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        rig = char_rig(svg, m)
        entry = {"svg": rel, "viewbox": list(CHAR_VB), "ground": list(CHAR_GROUND), "rig": rig}
        char = {"id": eid, "name": spec["name"], "role": "extra", "age": spec["age"], "look": spec["look"],
                "outfit": spec["outfit"], "accessories": spec.get("accessories", []), "palette": spec["palette"],
                "personality": spec["personality"], "acting_notes": spec["acting_notes"], "gestures": [], "scale": 1.0,
                "svg": rel, "rig": {k: v for k, v in rig.items() if k != "head_bbox"}, "design_notes": notes,
                "poses": {"standing": entry}, "views": {"front": entry}}

        def fn(b):
            for i, x in enumerate(b["characters"]):
                if x["id"] == eid:
                    b["characters"][i] = {**char, "views": {**(x.get("views") or {}), "front": entry}}
                    return
            b["characters"].append(char)

        _update(bible_path, fn)
        res["done"][eid] = {"attempts": n, "kb": round(_kb(svg), 1)}
        say(f"✓ extra {eid} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''}", highlight=False)

    _run(tasks, one)
    return res


# --------------------------------------------------------------------------- 5. set angles
def ensure_set_angles(bible_path, cfg: dict, setting_id: str, angles: dict | None = None, force: bool = False) -> dict:
    """angles: {name: {"brief", "ground_y"}} (defaults to STORY_ANGLES) -> sets/<setting>_<angle>.svg and
    settings[i].angles[name] = {svg, viewbox [1296, 2304], ground_y, layers}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    say = Console().print
    angles = STORY_ANGLES if angles is None else angles
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    setting = next((s for s in bible["settings"] if s["id"] == setting_id), None)
    if setting is None:
        raise ValueError(f"unknown setting {setting_id!r}")
    have = setting.get("angles") or {}
    res = _result()
    tasks = []
    for name in angles:
        if not force and name in have and (bdir / have[name]["svg"]).exists():
            res["skipped"].append(name)
        else:
            tasks.append(name)
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "sets").mkdir(parents=True, exist_ok=True)
    info = {k: v for k, v in setting.items() if k != "angles"}
    vb = SET_VIEWBOX

    dark_band = styles.render_tokens(bible)["caption_band_dark"]

    def one(name):
        spec = angles[name]
        gy = float(spec["ground_y"])

        def check(svg):
            probs = validate_set_svg(svg, vb, limits=look_drawing.limits(cfg))
            if probs:
                return probs, None
            got = set_ground_y(svg)
            if got is None or abs(got - gy) > 25:
                probs.append(f'#ground data-ground-y must be {gy:g} (got {got})')
            m = measure_groups(cfg, {name: (svg, vb, list(SET_GROUPS))})[name]
            svg, fg, fixes = fit_fg(svg, {g: m["groups"].get(g) for g in SET_FG_GROUPS}, width=vb[0])
            probs += fg_confinement_problems(fg, width=vb[0])
            luma = band_luma(cfg, svg, vb, (CAPTION_X[0], CAPTION_BAND[0], CAPTION_X[1], CAPTION_BAND[1]))
            if dark_band and luma >= CAPTION_MAX_LUMA:
                probs.append(f"the caption band (viewBox y {CAPTION_BAND[0]}-{CAPTION_BAND[1]}, centre of the frame) is too bright "
                             f"(mean luma {luma:.2f}, must be < {CAPTION_MAX_LUMA}): make it the darkest, plainest ground, no sky, "
                             "horizon, glow or pale path there; darken the ground towards the bottom")
            return probs, {"luma": luma}, svg, fixes

        variables = {"style": bible["style"], "setting": info, "angle": name, "brief": spec["brief"],
                     "ground_y": f"{gy:g}", "ground_y_frame": f"{gy - FRAME_Y0:g}",
                     "set_rules": styles.section(styles.direction(bible), "Sets")}
        try:
            svg, n, extra, _ = _draw(llm, cfg, "s4_set_angle", variables, check)
        except StageError as e:
            say(f"[red]✗ set {setting_id}/{name}[/red]  {e}", highlight=False)
            res["failed"][name] = str(e)
            return
        rel = f"sets/{setting_id}_{name}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        entry = {"svg": rel, "viewbox": list(vb), "ground_y": set_ground_y(svg), "layers": list(SET_GROUPS),
                 "description": spec.get("description") or spec["brief"].split(":")[0]}
        if spec.get("camera"):      # where this angle's camera stands round the place (camera_angles, decision 0031)
            entry["camera"] = spec["camera"]
        if isinstance(spec.get("heights"), list):   # the Sets step's suggestion: heights to draw when a shot needs them
            entry["heights_planned"] = list(spec["heights"])

        def fn(b):
            s = next(x for x in b["settings"] if x["id"] == setting_id)
            s.setdefault("angles", {})[name] = entry

        _update(bible_path, fn)
        res["done"][name] = {"attempts": n, "kb": round(_kb(svg), 1), "caption_luma": round(extra["luma"], 3)}
        say(f"✓ set {setting_id}/{name} {_kb(svg):.1f} KB {n} attempt{'s' if n != 1 else ''} (caption band luma {extra['luma']:.2f})",
            highlight=False)

    _run(tasks, one)
    return res


# --------------------------------------------------------------------------- 5. camera height (decision 0041)
HEIGHT_SET_BRIEFS = {
    "low": ("from a low camera, near the floor, looking up",
            "the camera is lowered to about knee height and tilts slightly up: the floor becomes a thin strip at the "
            "bottom, the walls (or trees) rise taller and their vertical edges lean in towards the top, much more of "
            "the ceiling (or the sky) shows, overhead things (a ceiling fan, a lamp, branches) loom; furniture is seen "
            "from below its tabletops"),
    "high": ("from a high camera, above the people's heads, looking down",
             "the camera is raised above head height and tilts down: much more of the floor shows, spreading out "
             "towards the camera, tabletops, beds and rugs are seen from above, the walls' tops (and the sky) leave the "
             "picture and the walls' vertical edges lean out towards the top; the place looks big around the small "
             "people in it"),
}
HEIGHT_VIEW_BRIEFS = {
    "low": ("seen from below",
            "the camera is near the floor looking up at them: the feet and legs are nearest and look a little longer "
            "and bigger, the body narrows as it rises, the head is furthest and looks smaller; we see the underside of "
            "the chin, the jaw and the nose, the underside of the arms and of any hat brim; the figure looks taller "
            "and imposing"),
    "high": ("seen from above",
             "the camera is above their head looking down at them: the top of the head and the shoulders are nearest "
             "and look bigger, we see the top of the head, the hair's parting and the tops of the shoulders, the face "
             "is foreshortened (the forehead bigger, the chin smaller and tucked in), the body tapers down to legs and "
             "feet that look shorter; the figure looks small and vulnerable"),
}
_CHANGE = "The creator's note on the previous version (change this, keep everything else): {}"


def _change_request(note) -> str:
    return _CHANGE.format(note) if note else ""


def ensure_set_heights(bible_path, cfg: dict, need: dict, force: bool = False, notes: dict | None = None) -> dict:
    """Draw set angles from a low or high camera (rule storyboard.camera-height). need: {(setting, angle): [height]}.
    Each is the same place as the angle's eye-level drawing, with the ground line and horizon the height asks for
    (camera_height.set_spec), kept at settings[i].angles[name].heights[height]. Results are keyed
    "<setting>/<angle>/<height>"; notes: {that key: the creator's change request}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    import hashlib
    from reelgen import camera_angles, camera_height as ch, views as vw
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    n = ch.numbers(cfg)
    res = _result()
    tasks = []
    for (sid, name), heights in need.items():
        setting = next((s for s in bible.get("settings") or [] if s["id"] == sid), None)
        angle = ((setting or {}).get("angles") or {}).get(name)
        for h in heights:
            if h not in ch.DRAWN:
                continue
            key = f"{sid}/{name}/{h}"
            if not angle or not angle.get("svg") or not (bdir / angle["svg"]).is_file():
                res["failed"][key] = "the angle has no drawing at eye level"
                continue
            e = ch.set_entry(angle, h)
            if not force and e and (bdir / e["svg"]).is_file():
                res["skipped"].append(key)
            else:
                tasks.append((setting, name, angle, h))
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "sets").mkdir(parents=True, exist_ok=True)
    vb = SET_VIEWBOX
    dark_band = styles.render_tokens(bible)["caption_band_dark"]

    def one(task):
        setting, name, angle, h = task
        sid = setting["id"]
        key = f"{sid}/{name}/{h}"
        eye_svg = (bdir / angle["svg"]).read_text(encoding="utf-8")
        spec = ch.set_spec(angle, h, n)
        gy, hy = spec["ground_y"], spec["horizon_y"]
        tol = n["camera_set_line_tol"]

        def check(svg):
            probs = validate_set_svg(svg, vb, limits=look_drawing.limits(cfg))
            if probs:
                return probs, None
            got = set_ground_y(svg)
            if got is None or abs(got - gy) > tol:
                probs.append(f'#ground data-ground-y must be {gy:g} (got {got})')
            gh = ch.set_horizon_y(svg)
            if gh is None or abs(gh - hy) > tol:
                probs.append(f'#ground data-horizon-y must be {hy:g} (got {gh})')
            mk = f"{sid}__{name}__{h}"          # the measuring page uses it in ids and selectors: no "/"
            m = measure_groups(cfg, {mk: (svg, vb, list(SET_GROUPS))})[mk]
            svg, fg, fixes = fit_fg(svg, {g: m["groups"].get(g) for g in SET_FG_GROUPS}, width=vb[0])
            probs += fg_confinement_problems(fg, width=vb[0])
            luma = band_luma(cfg, svg, vb, (CAPTION_X[0], CAPTION_BAND[0], CAPTION_X[1], CAPTION_BAND[1]))
            if dark_band and luma >= CAPTION_MAX_LUMA:
                probs.append(f"the caption band (viewBox y {CAPTION_BAND[0]}-{CAPTION_BAND[1]}, centre of the frame) is too bright "
                             f"(mean luma {luma:.2f}, must be < {CAPTION_MAX_LUMA}): make it the darkest, plainest ground, no sky, "
                             "horizon, glow or pale path there; darken the ground towards the bottom")
            share = vw.colour_share(eye_svg, svg)
            if share < n["camera_set_colour_share"]:
                probs.append(f"only {share:.0%} of the colours are the eye-level angle's: it is the same place, reuse its "
                             "exact palette")
            return probs, {"luma": luma}, svg, fixes

        label, brief = HEIGHT_SET_BRIEFS[h]
        horizon_note = ("The horizon lies above the top of the canvas: no sky and no top of the far wall show; the floor "
                        "or ground rises to the top edge, its lines converging upwards." if hy < 0 else
                        f"The horizon (where the floor meets the far wall or the sky, and where every receding line of the "
                        f"floor and the walls converges) sits at viewBox y {hy:g} (frame y {hy - FRAME_Y0:g}).")
        variables = {"style": bible["style"], "setting": {k: v for k, v in setting.items() if k != "angles"},
                     "angle": name, "description": angle.get("description") or "",
                     "camera": camera_angles.CAMERA_LABELS[camera_angles.camera_of(name, angle)],
                     "eye_svg": eye_svg, "height_label": label, "height_brief": brief,
                     "ground_y": f"{gy:g}", "ground_y_frame": f"{gy - FRAME_Y0:g}", "horizon_y": f"{hy:g}",
                     "horizon_note": horizon_note, "set_rules": styles.section(styles.direction(bible), "Sets"),
                     "change_request": _change_request((notes or {}).get(key))}
        try:
            svg, att, extra, _ = _draw(llm, cfg, "s4_set_height", variables, check)
        except StageError as e:
            say(f"[red]✗ set {key}[/red]  {e}", highlight=False)
            res["failed"][key] = str(e)
            return
        rel = f"sets/{sid}_{name}_{h}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        entry = {"svg": rel, "viewbox": list(vb), "ground_y": set_ground_y(svg), "horizon_y": ch.set_horizon_y(svg),
                 "layers": list(SET_GROUPS), "from": hashlib.sha1(eye_svg.encode("utf-8")).hexdigest()[:12]}

        def fn(b):
            s = next(x for x in b["settings"] if x["id"] == sid)
            s["angles"][name].setdefault("heights", {})[h] = entry

        _update(bible_path, fn)
        res["done"][key] = {"attempts": att, "kb": round(_kb(svg), 1), "caption_luma": round(extra["luma"], 3)}
        say(f"✓ set {key} {_kb(svg):.1f} KB {att} attempt{'s' if att != 1 else ''} (caption band luma {extra['luma']:.2f})",
            highlight=False)

    _run(tasks, one)
    return res


def rig_height(bible_path, cfg: dict, cid: str, view: str, height: str) -> dict | None:
    """Give a drawing from a low or high camera joints when its source view is rigged and it converts cleanly (like
    rig_view; no Claude call). The rig goes to characters/<id>_<view>_<height>_hose.json and heights[height][view].hose;
    heights[height][view].hose_report says why a drawing stayed a drawing. Never raises."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import rig as rigmod, rig_convert
    bible_path = Path(bible_path).resolve()
    bible = _load(bible_path)
    c = next((x for x in bible.get("characters", []) if x["id"] == cid), None)
    entry = (((c or {}).get("heights") or {}).get(height) or {}).get(view)
    if not entry or not entry.get("svg") or not (bible_path.parent / entry["svg"]).is_file():
        return None
    svg = (bible_path.parent / entry["svg"]).read_text(encoding="utf-8")
    try:
        out = rig_convert.convert(svg, cfg, cid=cid, view="side" if view == "side" else "front")
    except Exception as e:   # noqa: BLE001 - joints are a bonus; they must never fail a drawing
        out = {"ok": False, "rig": None, "problems": [f"the drawing could not be measured: {e}"], "notes": []}
    rel = f"characters/{cid}_{view}_{height}_hose.json"
    ok = bool(out.get("ok") and out.get("rig") and (view != "side" or out.get("legs")))
    problems = list(out.get("problems") or [])
    if out.get("ok") and view == "side" and not out.get("legs"):
        problems.insert(0, "the legs could not be rigged, so it cannot walk with joints")
    hose = rigmod.stamp(out["rig"], svg) if ok else None
    if hose:
        (bible_path.parent / rel).write_text(json.dumps(hose, ensure_ascii=False), encoding="utf-8")
    else:
        (bible_path.parent / rel).unlink(missing_ok=True)
    report = {"ok": bool(hose), "problems": problems[:3], "notes": list(out.get("notes") or [])[:4]}

    def fn(b):
        x = next(y for y in b["characters"] if y["id"] == cid)
        e = ((x.get("heights") or {}).get(height) or {}).get(view)
        if e is None:
            return
        e.pop("hose", None)
        e["hose_report"] = report
        if hose:
            e["hose"] = {"file": rel}

    _update(bible_path, fn)
    Console().print(f"{'✓' if hose else '·'} joints {cid} {view}@{height}: "
                    + ("rigged" if hose else (problems or ['not rigged'])[0]), highlight=False)
    return report


def ensure_height_views(bible_path, cfg: dict, need: dict, force: bool = False, notes: dict | None = None) -> dict:
    """Draw characters from a low or high camera (rule cast.height-views). need: {character: [(view, height)]}. Each is
    drawn from the character's eye-level drawing of that view and kept only when code finds it the same character
    seen from there (camera_height.view_problems); it is kept at characters[i].heights[height][view] and rigged when
    its source view is. Results are keyed "<character>/<view>@<height>"; notes: {that key: the creator's change request}."""
    cfg = _look_cfg(cfg, bible_path)   # a rich look's prompts, references and limits (0055)
    from reelgen import camera_height as ch, rig as rigmod, views as vw
    say = Console().print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    n = ch.numbers(cfg)
    chars = {c["id"]: c for c in bible.get("characters") or []}
    res = _result()
    tasks = []
    for cid, pairs in need.items():
        c = chars.get(cid)
        for view, h in pairs:
            key = f"{cid}/{view}@{h}"
            if c is None or h not in ch.DRAWN:
                continue
            src = ch.view_drawn(c, view)
            if not src or not (bdir / src).is_file():
                res["failed"][key] = f"no {view} drawing to draw it from"
                continue
            e = ch.char_entry(c, view, h)
            if not force and e and (bdir / e["svg"]).is_file():
                res["skipped"].append(key)
            else:
                tasks.append((c, view, h, src))
    llm = LLM(cfg, bdir / "llm") if tasks else None
    (bdir / "characters").mkdir(parents=True, exist_ok=True)
    sources: dict[tuple, tuple[str, dict]] = {}
    lock = threading.Lock()

    def source_of(c, view, src) -> tuple[str, dict]:
        with lock:
            k = (c["id"], view)
            if k not in sources:
                txt = (bdir / src).read_text(encoding="utf-8")
                sources[k] = (txt, measure_svgs(cfg, {c["id"]: txt}, {c["id"]: CHAR_VB})[c["id"]])
            return sources[k]

    def one(task):
        c, view, h, src = task
        cid, key = c["id"], f"{c['id']}/{view}@{h}"
        empty = set(vw.SPECS[view]["empty"]) if view in vw.SPECS else set()
        src_svg, src_m = source_of(c, view, src)
        info = {k: v for k, v in c.items() if k not in _DRAG_SKIP}

        def check(svg):
            probs = validate_svg(svg, CHAR_VB, empty_ok=empty, limits=look_drawing.limits(cfg)) + validate_rig_extras(svg, CHAR_VB) + drag_problems(svg, CHAR_VB)
            if probs:
                return probs, None
            m = measure_svgs(cfg, {cid: svg}, {cid: CHAR_VB})[cid]
            geo = [p for p in geometry_problems(m, viewbox=CHAR_VB, min_fill=("h", 0.7))
                   if not any(p.startswith(f"#{e} ") for e in empty)]
            probs = geo + anchor_problems(m, svg) + ch.view_problems(h, src_m, m, src_svg, svg, n)
            return probs, m

        label, brief = HEIGHT_VIEW_BRIEFS[h]
        if view == "front":
            structure = vw._STRUCTURE.format(legs="", arm_l="the arm on the viewer's left",
                                             arm_r="the arm on the viewer's right")
            faces, view_label = "All the face groups are drawn: both eyes, brows and the three mouths.", "front view"
        else:
            structure, faces, view_label = vw.SPECS[view]["structure"], vw.SPECS[view]["faces"], vw.SPECS[view]["label"]
        variables = {"character": info, "view_label": view_label, "height_label": label, "height_brief": brief,
                     "source_svg": src_svg, "structure": structure, "faces": faces,
                     "change_request": _change_request((notes or {}).get(key))}
        try:
            svg, att, m, _ = _draw(llm, cfg, "s4_height_svg", variables, check)
        except StageError as e:
            say(f"[red]✗ height view {key}[/red]  {e}", highlight=False)
            res["failed"][key] = str(e)
            return
        rel = f"characters/{cid}_{view}_{h}.svg"
        (bdir / rel).write_text(svg, encoding="utf-8")
        entry = {"svg": rel, "viewbox": list(CHAR_VB), "ground": list(CHAR_GROUND), "rig": char_rig(svg, m)}

        def fn(b):
            x = next(y for y in b["characters"] if y["id"] == cid)
            x.setdefault("heights", {}).setdefault(h, {})[view] = entry

        _update(bible_path, fn)
        res["done"][key] = {"attempts": att, "kb": round(_kb(svg), 1)}
        say(f"✓ height view {key} {_kb(svg):.1f} KB {att} attempt{'s' if att != 1 else ''}", highlight=False)

    _run(tasks, one)
    # joints for the ones whose source view is rigged (front: the character's hose; side: the side view's)
    bible = _load(bible_path)
    for key in res["done"]:
        cid, vh = key.split("/", 1)
        view, h = vh.split("@")
        c = next(x for x in bible["characters"] if x["id"] == cid)
        source = c if view == "front" else (c.get("views") or {}).get(view)
        if view in ("front", *RIGGED_VIEWS) and rigmod.hose_file(source):
            rig_height(bible_path, cfg, cid, view, h)
    return res


# --------------------------------------------------------------------------- 6. review sheets
_SHEET_CSS = """
.dot { position:absolute; width:14px; height:14px; border-radius:50%; border:2px solid #fff; box-sizing:border-box; z-index:5; }
.dot.hip { background:#ff3b30; } .dot.hand { background:#34e36b; } .dot.grip { background:#34e36b; }
.dot.beam { background:#35c6ff; } .dot.flame { background:#ffb020; } .dot.gnd { background:#ff3b30; width:10px; height:10px; }
.legend { position:absolute; left:0; width:1080px; text-align:center; font-size:22px; opacity:.7; }
.cap { position:absolute; text-align:center; font-size:26px; opacity:.85; }
.frame { position:absolute; overflow:hidden; background:#000; outline:2px solid #888; }
.layer { position:absolute; left:0; top:0; }
.band { position:absolute; left:0; width:1080px; border-top:3px dashed #ffe14d; border-bottom:3px dashed #ffe14d;
        background:rgba(255,225,77,.08); box-sizing:border-box; z-index:6; font-size:22px; color:#ffe14d; }
.safe { position:absolute; left:0; width:1080px; border-top:2px dotted rgba(255,255,255,.55); z-index:6; }
.gline { position:absolute; left:0; width:1080px; height:3px; background:#ff3b30; z-index:6; }
"""


def _dot(kind: str, x: float, y: float, s: float) -> str:
    r = 5 if kind == "gnd" else 7
    return f'<div class="dot {kind}" style="left:{x * s - r:.1f}px;top:{y * s - r:.1f}px"></div>'


def _cast_sheet(bdir: Path, c: dict) -> str | None:
    views = c.get("views") or {}
    cid = c["id"]
    s = 0.86
    w, h = CHAR_VB[0] * s, CHAR_VB[1] * s
    cells = []

    def cell(x, y, label, svg, anchors=None, mirror=False, tag="c"):
        inner = inline_svg(svg, f"{cid}-{tag}", width=f"{w:.0f}", height=f"{h:.0f}")
        dots = ""
        if anchors:
            for side, (px, py) in (anchors.get("legs") or {}).items():
                dots += _dot("hip", px, py, s)
            for side, (px, py) in (anchors.get("hands") or {}).items():
                dots += _dot("hand", px, py, s)
        dots += _dot("gnd", CHAR_GROUND[0], CHAR_GROUND[1], s)
        flip = "transform:scaleX(-1);" if mirror else ""
        cells.append(
            f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w:.0f}px;height:{h:.0f}px;{flip}">{inner}{dots}</div>'
            f'<div class="cap" style="left:{x}px;width:{w:.0f}px;top:{y + h + 6:.0f}px">{html.escape(label)}</div>')

    x0, x1, y0, y1 = 20, 544, 130, 130 + 900
    v1p = (bdir / c["svg"]).with_name(f"{cid}.v1.svg")
    cur = (bdir / c["svg"]).read_text(encoding="utf-8")
    if v1p.exists():
        cell(x0, y0, "front v1 (original)", v1p.read_text(encoding="utf-8"), tag="v1")
    cell(x1, y0, "front v2 (rig)", cur, rig_anchors(cur), tag="v2")
    tq = views.get("three_quarter")
    if tq:
        tsvg = (bdir / tq["svg"]).read_text(encoding="utf-8")
        a = rig_anchors(tsvg)
        cell(x0, y1, "three-quarter (faces right)", tsvg, a, tag="tq")
        cell(x1, y1, "three-quarter mirrored (faces left)", tsvg, a, mirror=True, tag="tqm")
    return (f'<div class="title">{html.escape(c.get("name", cid))}</div>'
            f'<div class="sub">red = hip pivots, green = palms (data-hand), small red = ground point</div>'
            + "".join(cells) + '<div class="vig"></div>')


def _props_sheet(bdir: Path, bible: dict, order: list[str]) -> str:
    s, gap, maxw, top0 = 0.58, 30.0, 1040.0, 150.0
    items = []  # (label, svg, vb, ground, anchors{kind: xy}, prefix)
    ref = next((c for c in bible["characters"] if c.get("views", {}).get("front")), bible["characters"][0])
    rtxt = (bdir / ref["svg"]).read_text(encoding="utf-8")
    ra = rig_anchors(rtxt)
    items.append((f"{ref['name']} (scale 1.0)", rtxt, CHAR_VB, CHAR_GROUND,
                  [("hand", *xy) for xy in ra["hands"].values()], "ref"))
    for pid in order:
        p = bible["props"][pid]
        pts = [(k, *p[v]) for k, v in (("grip", "grip"), ("beam", "beam_origin"), ("flame", "flame")) if v in p]
        items.append((pid, (bdir / p["svg"]).read_text(encoding="utf-8"), tuple(p["viewbox"]), tuple(p["ground"]), pts, f"p-{pid}"))
    rows: list[list] = [[]]
    used = 0.0
    for it in items:
        wd = it[2][0] * s
        if rows[-1] and used + gap + wd > maxw:
            rows.append([])
            used = 0.0
        used += (gap if rows[-1] else 0) + wd
        rows[-1].append(it)
    out, y = [], top0
    for row in rows:
        gmax = max(it[3][1] * s for it in row)
        floor = y + gmax
        total = sum(it[2][0] * s for it in row) + gap * (len(row) - 1)
        x = (1080 - total) / 2
        out.append(f'<div class="floor" style="top:{floor:.1f}px"></div>')
        for n_i, (label, svg, vb, gr, pts, pfx) in enumerate(row):
            wd, ht = vb[0] * s, vb[1] * s
            top = floor - gr[1] * s
            dots = "".join(_dot(k if k != "hand" else "hand", px, py, s) for k, px, py in pts) + _dot("gnd", gr[0], gr[1], s)
            out.append(f'<div style="position:absolute;left:{x:.1f}px;top:{top:.1f}px;width:{wd:.1f}px;height:{ht:.1f}px">'
                       f'{inline_svg(svg, pfx, width=f"{wd:.1f}", height=f"{ht:.1f}")}{dots}</div>'
                       f'<div class="cap" style="left:{x + wd / 2 - 130:.1f}px;width:260px;top:{floor + 12 + 30 * (n_i % 2):.1f}px;font-size:22px">{html.escape(label)}</div>')
            x += wd + gap
        y = floor + 90
    return ('<div class="title">Props</div><div class="sub">same pixel scale as the character; green = grip / palm, blue = beam, '
            'orange = flame, red = ground</div>' + "".join(out) + '<div class="vig"></div>')


def _frame_html(set_svg: str, ground_y: float, actor_svg: str | None, pfx: str, actor_gy: float | None = None) -> str:
    """A 1080x1920 frame: set layers behind, the actor (scale 1.0) on the ground line, #fg-* in front, plus the
    ground line, the caption band and the safe-zone lines."""
    def hide(txt, groups, p=pfx):
        for g in groups:
            txt = re.sub(rf"""(\sid=(["']){re.escape(p)}-{re.escape(g)}\2)""", r'\1 display="none"', txt)
        return txt

    base = inline_svg(set_svg, pfx, width=SET_VIEWBOX[0], height=SET_VIEWBOX[1])
    back = hide(base, SET_FG_GROUPS)
    front = inline_svg(set_svg, pfx + "f", width=SET_VIEWBOX[0], height=SET_VIEWBOX[1])
    front = hide(front, SET_BACK_GROUPS, pfx + "f")
    fy = ground_y - FRAME_Y0
    actor = ""
    if actor_svg:
        gx, gy = CHAR_GROUND
        actor = (f'<div class="layer" style="left:{540 - gx}px;top:{fy - gy:.1f}px;width:600px;height:900px">'
                 f'{inline_svg(actor_svg, pfx + "a", width=600, height=900)}</div>')
    pos = f"left:{-FRAME_X0}px;top:{-FRAME_Y0}px;width:{SET_VIEWBOX[0]}px;height:{SET_VIEWBOX[1]}px"
    cb0, cb1 = CAPTION_BAND[0] - FRAME_Y0, CAPTION_BAND[1] - FRAME_Y0
    return (f'<div class="layer" style="{pos}">{back}</div>{actor}<div class="layer" style="{pos}">{front}</div>'
            f'<div class="gline" style="top:{fy:.1f}px"></div>'
            f'<div class="band" style="top:{cb0}px;height:{cb1 - cb0}px"><span style="margin:6px 10px;display:block">caption band</span></div>'
            f'<div class="safe" style="top:154px"></div><div class="safe" style="top:1632px"></div>')


def render_review_sheets(bible_path, cfg: dict, characters=None, props_order=None, set_ids=None) -> dict:
    """design/cast_<id>.png, design/props.png, design/sets.png (+ design/set_<setting>_<angle>.png at full size) in one
    HyperFrames snapshot call. Returns {name: Path}."""
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = _load(bible_path)
    sheets: dict[str, str] = {}
    for c in _pick(bible, characters):
        if (c.get("views") or {}).get("three_quarter") or (bdir / c["svg"]).with_name(f"{c['id']}.v1.svg").exists() \
                or rig_anchors((bdir / c["svg"]).read_text(encoding="utf-8"))["legs"]:
            html_ = _cast_sheet(bdir, c)
            if html_:
                sheets[f"cast_{c['id']}"] = html_
    if bible.get("props"):
        sheets["props"] = _props_sheet(bdir, bible, props_order or list(bible["props"]))
    actor = None
    mohit = next((c for c in bible["characters"] if c["id"] == "mohit"), bible["characters"][0])
    actor = (bdir / mohit["svg"]).read_text(encoding="utf-8")
    cols, full = [], {}
    for st in bible["settings"]:
        if set_ids and st["id"] not in set_ids:
            continue
        for name, a in (st.get("angles") or {}).items():
            svg = (bdir / a["svg"]).read_text(encoding="utf-8")
            frame = _frame_html(svg, float(a["ground_y"]), actor, f"s{len(cols)}")
            cols.append((f"{st['id']} / {name}", frame))
            full[f"set_{st['id']}_{name}"] = (
                f'<div class="frame" style="left:0;top:0;width:1080px;height:1920px;outline:none">{frame}</div>')
    if cols:
        k = 330 / 1080
        cells = []
        for i, (label, frame) in enumerate(cols[:3]):
            left = 30 + i * 345
            cells.append(f'<div class="frame" style="left:{left}px;top:200px;width:330px;height:587px">'
                         f'<div style="position:absolute;left:0;top:0;width:1080px;height:1920px;transform:scale({k:.5f});transform-origin:0 0">{frame}</div></div>'
                         f'<div class="cap" style="left:{left}px;width:330px;top:800px;font-size:22px">{html.escape(label)}</div>')
        sheets["sets"] = ('<div class="title">Set angles</div><div class="sub">frame 1080x1920 · red = ground line · yellow = caption band · '
                          'dotted = platform safe zones · Mohit at scale 1.0</div>' + "".join(cells))
        sheets.update(full)
    if not sheets:
        return {}
    out = render_html_sheets(cfg, bible, sheets, bdir / "design", extra_css=_SHEET_CSS)

    def fn(b):
        pv = b.setdefault("previews", {})
        for n, p in out.items():
            pv[f"design_{n}"] = f"design/{Path(p).name}"

    _update(bible_path, fn)
    return out


# --------------------------------------------------------------------------- cost
def llm_cost(llm_dir: Path, since: float, names=("s4_rig_upgrade", "s4_view_svg", "s4_prop_svg", "s4_character_svg", "s4_set_angle",
                                                                        "s4_set_height", "s4_height_svg")) -> dict:
    """Sum the usage of this kit's LLM logs written since `since` (epoch seconds)."""
    from reelgen.costs import _price
    total, calls, tokens = 0.0, 0, [0, 0]
    unknown = False
    for p in sorted(Path(llm_dir).glob("*.json")):
        if p.stat().st_mtime < since:
            continue
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if rec.get("name") not in names or not rec.get("usage") or rec.get("backend") == "claude_code":
            continue
        u = rec["usage"]
        pr = _price(rec.get("served_by") or rec.get("model") or "")
        i, o, cr = (int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0), int(u.get("cache_read_input_tokens") or 0))
        calls += 1
        tokens[0] += i
        tokens[1] += o
        if pr is None:
            unknown = True
        else:
            total += (i * pr[0] + o * pr[1] + cr * pr[2]) / 1e6
    return {"calls": calls, "input_tokens": tokens[0], "output_tokens": tokens[1], "cost": round(total, 3), "unknown_price": unknown}
