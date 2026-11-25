"""A full standing figure for a character built from traced parts: the artist's head on a body drawn by code.

adapt.py builds a new person out of an artist's traced parts, but looks are traced from busts: no legs, no hanging
arms, nothing a rubber-hose rig can bend. Here the head a recipe built (face, hair, hat: what carries the likeness)
and the pieces of clothing round the neck (collar, bib, scarf) stay the artist's own shapes. The rest is plain flat
shapes drawn by code in the outfit's colours: a torso, two arm tubes hanging clear of it with a hand on the end, two
leg tubes with shoes, a ground shadow. Proportions are numbers: the look's **body spec** (one Claude call that looks
at the look's frames, kept in <look>/trace/body.json), the character's age, and the recipe's own body handles. An
**outfit** (colours, lengths, which traced pieces to keep) comes from a second Claude call per character, or from
`default_outfit`. No image model anywhere: Claude answers with numbers and names, code draws.

The drawing keeps the cast contract (reelgen/svgkit.py) and is built the way reelgen/rig_convert.py reads a drawing:
ground ellipse first, #leg-l / #leg-r with hip pivots, one #torso group that covers the middle line, #arm-l / #arm-r
with the shoulder pivot in the centre of a round top and data-hand at the palm, limbs flat colour in stretches, then
#head. `check_figure` runs the kit's validator, the Cast step's geometry check and the rig converter on it.

    spec = body_spec(look_dir, llm=llm, model=model)
    bust = adapt.run_recipe(recipe, ds)
    fig = build_figure(bust, ds, spec, cfg, brief=brief)          # {"svg", "rig", "problems", "notes", "layout", ...}
    out = cast_character(brief, look_dir, llm=llm, model=model, cfg=cfg, n=3)   # recipes, busts, bodies, rigs, line-up
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from reelgen import svgkit
from reelgen.config import ROOT
from reelgen.looktrace import adapt, jev
from reelgen.looktrace import svgpath as sp

X0, GY = adapt.GROUND                    # the middle line and the floor of the cast canvas
TOP, SIDE = adapt.MARGIN[1], adapt.MARGIN[0]
SPEC_FILE = "body.json"
SPEC_PROMPT, OUTFIT_PROMPT = "studio_trace_body", "studio_trace_outfit"
EFFORT = "medium"
AGES = ("child", "adult", "elder")
LENGTHS = ("waist", "hip", "thigh", "knee", "ankle")
SLEEVES = ("none", "short", "long")
BOTTOMS = ("trousers", "shorts", "skirt", "none")
POSES = ("explain_r", "shrug", "hands_on_head", "phone_r")       # the gestures shown beside every figure
MIN_HEIGHT = 0.7 * adapt.CANVAS[1]       # the Cast step's rule: a figure fills 70 % of the canvas height
FACE_COVER_MAX = 0.25                    # share of the eyes and mouth an arm may cover in a gesture
HAND_MAX = 58.0                          # units; the rig's made hands (fist, point, open) stop at about 50 wide, see stand()
POCKET_MAX = 2.0                         # % of the figure: a smaller gap on a head tilt is hair closing on a shoulder
REACH_ACROSS = 0.42                      # a shoulder joint may sit this share of an arm's reach from the middle line

# Every length is in head sizes: the square root of (skull width x head height, crown to chin). A wide child's head
# and a long bearded one then get bodies of a like weight.
DEFAULT_SPEC = {
    "head_share": {"child": 0.44, "adult": 0.36, "elder": 0.38},   # crown to chin, as a share of crown to floor
    "shoulders": {"child": 0.62, "adult": 0.78, "elder": 0.80},    # width across the shoulders
    "hips": {"child": 0.66, "adult": 0.74, "elder": 0.84},         # width at the hips
    "torso_length": 0.46,                # shoulder line to hip line, as a share of shoulder line to floor
    "torso_round": 0.6,                  # 0 = boxy shoulders, 1 = round ones
    "neck": {"length": 0.0, "width": 0.30},                        # length 0: the head sits on the shoulders
    "arm": {"width": 0.15, "taper": 0.85, "angle": 8.0},           # angle: degrees the hanging arm leans outwards
    "leg": {"width": 0.19, "taper": 0.85, "gap": 0.04},
    "hand": {"style": "mitten", "size": 0.17},
    "shoe": {"length": 0.30, "height": 0.11},
    "shade": {"side": "right", "strength": 0.12},                  # one darker panel on the torso; strength 0 = none
}
LIMITS = {
    "head_share": (0.12, 0.55), "shoulders": (0.4, 2.2), "hips": (0.4, 2.2), "torso_length": (0.3, 0.6),
    "torso_round": (0.0, 1.0), "neck.length": (0.0, 0.5), "neck.width": (0.15, 0.7), "arm.width": (0.06, 0.4),
    "arm.taper": (0.6, 1.0), "arm.angle": (3.0, 20.0), "leg.width": (0.08, 0.5), "leg.taper": (0.6, 1.0),
    "leg.gap": (0.0, 0.3), "hand.size": (0.1, 0.45), "shoe.length": (0.15, 0.7), "shoe.height": (0.05, 0.3),
    "shade.strength": (0.0, 0.3),
}
_K4 = 0.5522847498


class BodyError(ValueError):
    """The figure cannot be drawn; the message says why."""


# ================================================================== the look's body spec
def _clamp(v, lo: float, hi: float, default: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float(default)
    return float(default) if not math.isfinite(v) else min(max(v, lo), hi)


def normalise_spec(spec: dict | None) -> dict:
    """A body spec with every number present and inside LIMITS (what is missing or unreadable is the default)."""
    spec = spec if isinstance(spec, dict) else {}
    out: dict = {}
    for key, default in DEFAULT_SPEC.items():
        got = spec.get(key)
        if key in ("head_share", "shoulders", "hips"):
            lo, hi = LIMITS[key]
            got = got if isinstance(got, dict) else {a: got for a in AGES} if isinstance(got, (int, float)) else {}
            out[key] = {a: _clamp(got.get(a), lo, hi, default[a]) for a in AGES}
        elif isinstance(default, dict):
            got = got if isinstance(got, dict) else {}
            out[key] = {}
            for k, d in default.items():
                if isinstance(d, str):
                    v = str(got.get(k) or d).lower()
                    allowed = {"style": ("mitten", "traced"), "side": ("left", "right", "none")}[k]
                    out[key][k] = v if v in allowed else d
                else:
                    out[key][k] = _clamp(got.get(k), *LIMITS[f"{key}.{k}"], d)
        else:
            out[key] = _clamp(got, *LIMITS[key], default)
    return out


def spec_problems(spec: dict) -> list[str]:
    """What is missing from, or out of range in, a body spec as Claude returned it."""
    probs = []
    if not isinstance(spec, dict):
        return ["the spec must be an object"]
    for key, default in DEFAULT_SPEC.items():
        got = spec.get(key)
        rows = [(f"{key}.{a}", (got or {}).get(a) if isinstance(got, dict) else None, LIMITS[key]) for a in AGES] \
            if key in ("head_share", "shoulders", "hips") else \
            [(f"{key}.{k}", (got or {}).get(k) if isinstance(got, dict) else None, LIMITS[f"{key}.{k}"])
             for k, d in default.items() if not isinstance(d, str)] if isinstance(default, dict) else [(key, got, LIMITS[key])]
        for name, v, (lo, hi) in rows:
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                probs.append(f"{name} must be a number")
            elif not lo <= v <= hi:
                probs.append(f"{name} is {v:g}, allowed {lo:g} to {hi:g}")
    hs = spec.get("head_share")
    if isinstance(hs, dict) and all(isinstance(hs.get(a), (int, float)) for a in AGES) and hs["child"] < hs["adult"]:
        probs.append("head_share.child must not be smaller than head_share.adult: a child's head is bigger for its height")
    return probs


_NUM, _STR = {"type": "number"}, {"type": "string"}
_BY_AGE = adapt._obj({a: _NUM for a in AGES})
SPEC_SCHEMA = adapt._obj({
    "why": _STR, "head_share": _BY_AGE, "shoulders": _BY_AGE, "hips": _BY_AGE, "torso_length": _NUM, "torso_round": _NUM,
    "neck": adapt._obj({"length": _NUM, "width": _NUM}), "arm": adapt._obj({"width": _NUM, "taper": _NUM, "angle": _NUM}),
    "leg": adapt._obj({"width": _NUM, "taper": _NUM, "gap": _NUM}),
    "hand": adapt._obj({"style": {"type": "string", "enum": ["mitten", "traced"]}, "size": _NUM}),
    "shoe": adapt._obj({"length": _NUM, "height": _NUM}),
    "shade": adapt._obj({"side": {"type": "string", "enum": ["left", "right", "none"]}, "strength": _NUM})})


def _look_frames(look_dir: Path) -> list[Path]:
    refs = sorted((look_dir / "refs").glob("ref_*.*")) if (look_dir / "refs").is_dir() else []
    refs = [p for p in refs if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    return refs or sorted((look_dir / "trace" / "refs").glob("*_clean.png"))


def body_spec(look_dir, *, llm=None, model: str | None = None, force: bool = False) -> dict:
    """The look's body numbers (see DEFAULT_SPEC). Read from <look_dir>/trace/body.json when it is there; otherwise
    Claude looks at the look's frames once and the answer is kept there. Without `llm` (and with nothing kept) the
    defaults come back and nothing is written."""
    look_dir = Path(look_dir)
    path = look_dir / "trace" / SPEC_FILE
    if path.is_file() and not force:
        try:
            return normalise_spec(json.loads(path.read_text(encoding="utf-8")).get("spec"))
        except (OSError, ValueError):
            pass
    if llm is None:
        return normalise_spec(None)
    frames = _look_frames(look_dir)[:6]
    if not frames:
        return normalise_spec(None)
    house = ""
    md = look_dir / "look.md"
    if md.is_file():
        m = re.search(r"## House style\n(.*?)(?=\n## |\Z)", md.read_text(encoding="utf-8"), re.S)
        house = (m.group(1).strip() if m else "")[:3500]

    def validate(data) -> None:
        probs = spec_problems(data)
        if probs:
            raise ValueError("; ".join(probs[:12]))

    limits = "\n".join(f"- `{k}`: {lo:g} to {hi:g}" for k, (lo, hi) in LIMITS.items())
    with tempfile.TemporaryDirectory() as tmp:
        images = [adapt._for_claude(p, Path(tmp) / f"{i}.png") for i, p in enumerate(frames)]
        data = llm.ask(SPEC_PROMPT, {"house": house or "(no notes)", "n": len(images), "limits": limits,
                                     "shape": json.dumps({"why": "one sentence", **DEFAULT_SPEC}, indent=1)},
                       schema=SPEC_SCHEMA, images=images, model=model, effort=EFFORT, max_tokens=6000,
                       validate=validate, retries=1)
    spec = normalise_spec(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"spec": spec, "why": str(data.get("why") or ""), "model": model,
                                "made_by": "reelgen/looktrace/body.py"}, indent=1), encoding="utf-8")
    return spec


def _age(brief: dict | None) -> float:
    m = re.search(r"\d+(?:\.\d+)?", str((brief or {}).get("age") or ""))
    return float(m.group(0)) if m else 30.0


def _by_age(table: dict, age: float) -> float:
    """A spec number for an age: a child's up to 12, an adult's from 18 to 50, an elder's from 60, sliding between."""
    c, a, e = table["child"], table["adult"], table["elder"]
    if age <= 12:
        return c
    if age < 18:
        return c + (a - c) * (age - 12) / 6
    if age <= 50:
        return a
    if age < 60:
        return a + (e - a) * (age - 50) / 10
    return e


# ================================================================== the outfit
def _hex(c) -> str:
    return sp.rgb_hex(c).upper()


def _is_hex(v) -> bool:
    return isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v.strip()) is not None


def _area(shapes) -> float:
    return sum(abs(adapt._poly_area(sp.flatten(q, 2))) for s in shapes if s["role"] == "base" for q in s["subs"])


def _body_parts(parts: list[dict]) -> list[dict]:
    return [p for p in parts if p["slot"] == "body" and p["kind"] in ("clothing", "torso", "accessory", "other")]


def _rows(shapes, ks: float = 0.25):
    """A part row by row, top to bottom: (y of the first row, px per unit, [(left, right) or None per row])."""
    b = adapt._box(shapes)
    size = (int((b[2] - b[0]) * ks) + 3, int((b[3] - b[1]) * ks) + 3)
    m = adapt._mask([adapt._mv(s, sp.affine(ks, 0, 0, ks, 1 - b[0] * ks, 1 - b[1] * ks)) for s in shapes], size, 1.0)
    rows = []
    for r in m:
        xs = np.nonzero(r)[0]
        rows.append(((xs[0] - 1) / ks + b[0], (xs[-1]) / ks + b[0]) if len(xs) else None)
    return b[1] - 1 / ks, ks, rows, m, b


def _over_middle(shapes, x: float, depth: float) -> bool:
    """Does the part cover the middle line for most of its first `depth` units (a bib does, the two halves of a
    waistcoat do not)?"""
    y0, ks, rows, m, b = _rows(shapes)
    col = int((x - b[0]) * ks) + 1
    if not 0 <= col < m.shape[1]:
        return False
    top = [r for r in range(m.shape[0]) if rows[r]][:1]
    if not top:
        return False
    span = m[top[0]:top[0] + max(2, int(depth * ks)), col]
    return bool(span.mean() >= 0.6)


def _narrowing(shapes, least: float) -> float | None:
    """Where a part that runs off the picture stops being one object: the first row below its widest where it is
    less than 55 % as wide (a bib ends, the lap under it begins). None when it only widens, or ends within `least`."""
    y0, ks, rows, _, _ = _rows(shapes)
    widths = np.array([(r[1] - r[0]) if r else 0.0 for r in rows])
    if len(widths) < 8 or widths.max() <= 0:
        return None
    kern = np.ones(3) / 3
    smooth = np.convolve(widths, kern, mode="same")
    peak = int(np.argmax(smooth))
    for r in range(peak + 1, len(smooth)):
        if smooth[r] < 0.55 * smooth[peak]:
            y = y0 + r / ks
            return y if (r - next(i for i, w in enumerate(widths) if w > 0)) / ks >= least else None
    return None


def neckline(parts: list[dict], base: dict, anchor: tuple[float, float], hw: float) -> list[str]:
    """The traced pieces of clothing that sit round the neck and are worth keeping on a new body: a part that is a
    whole object in the donor's picture (it does not run off the picture's edge) and no wider than a pair of
    shoulders, or one that hangs down the middle of the chest (a bib, a shirt front)."""
    w, h = base["size"]
    edge = 0.012 * max(w, h)
    out = []
    for p in _body_parts(parts):
        b = adapt._box(p["shapes"])
        if not b or b[1] > anchor[1] + 0.5 * hw:
            continue
        whole = b[0] > edge and b[2] < w - edge and b[3] < h - edge
        central = abs((b[0] + b[2]) / 2 - anchor[0]) < 0.15 * hw and b[2] - b[0] < 1.1 * hw and _over_middle(p["shapes"], anchor[0], 0.3 * hw)
        if (whole and b[2] - b[0] < 2.2 * hw) or central:
            out.append(p["id"])
    return out


def default_outfit(parts: list[dict], base: dict, brief: dict | None = None) -> dict:
    """An outfit read off the bust without Claude: the top in the colour of the bust's biggest garment, long
    sleeves, hip length, trousers and shoes in the darkest colours the brief's palette offers."""
    cloth = sorted(_body_parts(parts), key=lambda p: -_area(p["shapes"]))
    top = adapt._part_rgb(cloth[0]["shapes"]) if cloth else np.array([120.0, 110.0, 100.0])
    pal = [adapt._rgb(c) for c in ((brief or {}).get("palette") or []) if _is_hex(c)]
    far = [c for c in pal if np.linalg.norm(c - top) > 70]
    bottom = min(far, key=adapt._lum) if far else top * 0.55
    shoes = min(pal, key=adapt._lum) if pal and min(adapt._lum(c) for c in pal) < 90 else np.array([43.0, 36.0, 34.0])
    if np.linalg.norm(shoes - bottom) < 40:
        shoes = shoes * 0.6 if adapt._lum(shoes) > 60 else adapt._relit(shoes, adapt._lum(shoes) + 60)
    skull = next((p for p in parts if p["kind"] in adapt.SKULL), None)
    sb = adapt._box(skull["shapes"]) if skull else base["frames"]["head"]
    return {"top": {"colour": _hex(top), "length": "hip", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""},
            "bottom": {"kind": "trousers", "colour": _hex(bottom)}, "shoes": {"colour": _hex(shoes)},
            "keep": neckline(parts, base, ((sb[0] + sb[2]) / 2, sb[3]), sb[2] - sb[0])}


def normalise_outfit(outfit: dict | None, fallback: dict) -> dict:
    """An outfit with every key present: what is missing or unusable comes from `fallback` (a default_outfit)."""
    o = outfit if isinstance(outfit, dict) else {}
    top, bottom, shoes = (o.get(k) if isinstance(o.get(k), dict) else {} for k in ("top", "bottom", "shoes"))

    def col(v, d):
        return v.strip().upper() if _is_hex(v) else d

    def pick(v, allowed, d):
        return v if v in allowed else d
    f = fallback
    keep = o.get("keep") if isinstance(o.get("keep"), list) else f["keep"]
    return {"top": {"colour": col(top.get("colour"), f["top"]["colour"]), "length": pick(top.get("length"), LENGTHS, f["top"]["length"]),
                    "sleeves": pick(top.get("sleeves"), SLEEVES, f["top"]["sleeves"]),
                    "sleeve_colour": col(top.get("sleeve_colour"), ""), "cuff_colour": col(top.get("cuff_colour"), "")},
            "bottom": {"kind": pick(bottom.get("kind"), BOTTOMS, f["bottom"]["kind"]), "colour": col(bottom.get("colour"), f["bottom"]["colour"])},
            "shoes": {"colour": col(shoes.get("colour"), f["shoes"]["colour"])},
            "keep": [str(k) for k in keep]}


def outfit_problems(outfit: dict, parts: list[dict]) -> list[str]:
    """What an outfit as Claude wrote it gets wrong, in words Claude can act on."""
    probs = []
    top, bottom, shoes = (outfit.get(k) if isinstance(outfit.get(k), dict) else {} for k in ("top", "bottom", "shoes"))
    for name, v in (("top.colour", top.get("colour")), ("bottom.colour", bottom.get("colour")), ("shoes.colour", shoes.get("colour"))):
        if not _is_hex(v):
            probs.append(f"{name} must be a colour like #A1B2C3")
    for name in ("sleeve_colour", "cuff_colour"):
        if top.get(name) not in (None, "") and not _is_hex(top.get(name)):
            probs.append(f'top.{name} must be a colour like #A1B2C3 or ""')
    if top.get("length") not in LENGTHS:
        probs.append("top.length must be one of " + ", ".join(LENGTHS))
    if top.get("sleeves") not in SLEEVES:
        probs.append("top.sleeves must be one of " + ", ".join(SLEEVES))
    if bottom.get("kind") not in BOTTOMS:
        probs.append("bottom.kind must be one of " + ", ".join(BOTTOMS))
    have = {p["id"] for p in _body_parts(parts)}
    for k in outfit.get("keep") or []:
        if k not in have:
            probs.append(f'keep: "{k}" is not a clothing part of this bust (parts: {", ".join(sorted(have)) or "none"})')
    if _is_hex(top.get("colour")) and _is_hex(bottom.get("colour")) and bottom.get("kind") in ("trousers", "shorts", "skirt") \
            and top.get("length") in ("waist", "hip") and np.linalg.norm(adapt._rgb(top["colour"]) - adapt._rgb(bottom["colour"])) < 30:
        probs.append("top.colour and bottom.colour are nearly the same: with flat shapes the two would read as one block")
    return probs


OUTFIT_SCHEMA = adapt._obj({
    "id": _STR,
    "top": adapt._obj({"colour": _STR, "length": {"type": "string", "enum": list(LENGTHS)}, "sleeves": {"type": "string", "enum": list(SLEEVES)},
                       "sleeve_colour": _STR, "cuff_colour": _STR}),
    "bottom": adapt._obj({"kind": {"type": "string", "enum": list(BOTTOMS)}, "colour": _STR}),
    "shoes": adapt._obj({"colour": _STR}), "keep": {"type": "array", "items": _STR}})
OUTFITS_SCHEMA = adapt._obj({"outfits": {"type": "array", "items": OUTFIT_SCHEMA}})


def write_outfits(brief: dict, busts: list[dict], ds: list[dict], *, llm, model: str) -> list[dict]:
    """One Claude call for all of a character's busts: what each wears below the neck, as colours, lengths and the
    traced pieces to keep. Returns one normalised outfit per bust, in order (a bust Claude skipped gets the default)."""
    from reelgen.looktrace.render import svg_to_png
    built = [adapt.build_parts(b["recipe"], ds) for b in busts]
    fallbacks = [default_outfit(parts, base, brief) for parts, _, base, _ in built]
    ids = [str(b["recipe"].get("id") or chr(97 + i)) for i, b in enumerate(busts)]
    lines = []
    for cid, b, (parts, _, base, _), fb in zip(ids, busts, built, fallbacks):
        w, h = base["size"]
        hw = base["frames"]["hw"]
        rows = []
        for p in sorted(_body_parts(parts), key=lambda p: p["z"]):
            bx = adapt._box(p["shapes"])
            edge = 0.012 * max(w, h)
            cut = "runs off the picture's edge" if not (bx[0] > edge and bx[2] < w - edge and bx[3] < h - edge) else "a whole object"
            rows.append(f'  - `{p["id"]}` ({p["kind"]}, {_hex(adapt._part_rgb(p["shapes"]))}, {(bx[2] - bx[0]) / hw:.1f} head widths wide, {cut})')
        lines.append(f'### Candidate `{cid}` (built on `{b["base"]}`)\n{b["recipe"].get("idea") or ""}\nClothing parts of the bust:\n'
                     + ("\n".join(rows) or "  (none)") + f'\nCode would keep by itself: {json.dumps(fb["keep"])}')

    def validate(data) -> None:
        outs = data.get("outfits") if isinstance(data, dict) else None
        if not isinstance(outs, list):
            raise ValueError('return {"outfits": [...]}')
        by = {str(o.get("id")): o for o in outs if isinstance(o, dict)}
        bad = [f'no outfit for candidate "{cid}"' for cid in ids if cid not in by]
        for cid, (parts, _, _, _) in zip(ids, built):
            if cid in by:
                bad += [f'outfit "{cid}": {p}' for p in outfit_problems(by[cid], parts)]
        if bad:
            raise ValueError("\n".join(bad[:14]))

    with tempfile.TemporaryDirectory() as tmp:
        images = []
        for i, b in enumerate(busts):
            framed, aspect = adapt._framed(b["svg"])
            images.append(svg_to_png(framed, Path(tmp) / f"{i}.png", int(700 * aspect), 700, background=b.get("paper") or "#FFFFFF"))
        data = llm.ask(OUTFIT_PROMPT, {"brief": json.dumps(brief, ensure_ascii=False, indent=1), "candidates": "\n\n".join(lines),
                                       "pictures": "\n".join(f"{i + 1}. candidate `{cid}`" for i, cid in enumerate(ids)),
                                       "n": len(ids)},
                       schema=OUTFITS_SCHEMA, images=images, model=model, effort=EFFORT, max_tokens=6000, validate=validate, retries=1)
    by = {str(o.get("id")): o for o in data.get("outfits", [])}
    return [normalise_outfit(by.get(cid), fb) for cid, fb in zip(ids, fallbacks)]


# ================================================================== shapes drawn by code
def _shape(sub: np.ndarray, fill: str) -> dict:
    return {"subs": [np.asarray(sub, dtype=np.float64)], "fill": fill.upper(), "grad": None, "dots": None, "role": "base", "side": None}


def _sub(start, pieces) -> np.ndarray:
    return np.array([np.asarray(start, dtype=np.float64), *[np.asarray(p, dtype=np.float64) for piece in pieces for p in piece]])


def _line(a, b) -> list:
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    return [a + (b - a) / 3, a + (b - a) * 2 / 3, b]


def _quarter(c, u, v) -> list:
    """A quarter turn about c, from c + u to c + v (the two half-axes of a circle or an oval)."""
    c, u, v = (np.asarray(q, dtype=np.float64) for q in (c, u, v))
    return [c + u + _K4 * v, c + v + _K4 * u, c + v]


def _oval(c, u, v) -> np.ndarray:
    c, u, v = (np.asarray(q, dtype=np.float64) for q in (c, u, v))
    return _sub(c + u, [_quarter(c, u, v), _quarter(c, v, -u), _quarter(c, -u, -v), _quarter(c, -v, u)])


def _rounded(points, radii) -> np.ndarray:
    """A polygon with rounded corners (each radius is cut to what its two sides allow)."""
    pts = [np.asarray(p, dtype=np.float64) for p in points]
    n = len(pts)
    ins, outs = [], []
    for i in range(n):
        p, a, b = pts[i], pts[i - 1], pts[(i + 1) % n]
        la, lb = float(np.linalg.norm(a - p)), float(np.linalg.norm(b - p))
        r = max(0.0, min(float(radii[i]), 0.48 * la, 0.48 * lb))
        ins.append(p + (a - p) / max(la, 1e-9) * r)
        outs.append(p + (b - p) / max(lb, 1e-9) * r)
    pieces = []
    for i in range(n):
        j = (i + 1) % n
        pieces.append(_line(outs[i], ins[j]))
        if np.linalg.norm(ins[j] - outs[j]) > 1e-6:
            pieces.append([ins[j] + _K4 * (pts[j] - ins[j]), outs[j] + _K4 * (pts[j] - outs[j]), outs[j]])
    return _sub(outs[0], pieces)


def _tube(p0, d, length: float, w0: float, w1: float, runs: list[tuple]) -> list[dict]:
    """A limb as the rig wants it: a straight tube from p0 along the unit vector d with a round top centred on p0 and
    a flat end, `w0` wide at the top and `w1` at the end, in flat colour stretches `runs` = [(u0, u1, fill)] (u is a
    share of the length)."""
    p0, d = np.asarray(p0, dtype=np.float64), np.asarray(d, dtype=np.float64)
    n = np.array([d[1], -d[0]])

    def at(u: float, side: float) -> np.ndarray:
        return p0 + d * (length * u) + side * n * 0.5 * (w0 + (w1 - w0) * u)

    out = []
    for i, (u0, u1, fill) in enumerate(runs):
        u0 = u0 if i == 0 else u0 - 0.6 / max(length, 1.0)       # a hair of overlap, so no seam shows between stretches
        a, b, c, e = at(u0, 1), at(u1, 1), at(u1, -1), at(u0, -1)
        pieces = [_line(a, b), _line(b, c), _line(c, e)]
        if i == 0:
            r = 0.5 * w0
            pieces += [_quarter(p0, -n * r, -d * r), _quarter(p0, -d * r, n * r)]
        else:
            pieces.append(_line(e, a))
        out.append(_shape(_sub(a, pieces), fill))
    return out


def _raw(shapes) -> dict:
    """Code-drawn shapes as they are (no refit): one <path> each."""
    return {"raw": "".join(f'<path d="{adapt._d(s["subs"], 1)}" fill="{s["fill"]}"/>' for s in shapes)}


def _clip(shapes, sil: np.ndarray, s: int) -> list[dict]:
    """Shapes cut to a mask of the canvas drawn at `s` px per unit (the cast contract has no clipPath)."""
    from reelgen.looktrace import tidy
    ys, xs = np.nonzero(sil)
    if not len(xs):
        return []
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    win, size = sil[y0:y1, x0:x1], (x1 - x0, y1 - y0)
    to = sp.affine(s, 0, 0, s, -x0, -y0)
    out = []
    for sh in shapes:
        m = adapt._mask([adapt._mv(sh, to)], size, 1.0) & win
        if m.sum() < 14 * s * s:
            continue
        subs = tidy._trace_mask(m, x0 / s, y0 / s, 3, 1.0, 2.0, 1 / s)
        if subs:
            out.append({**adapt._copy(sh), "subs": subs})
    return out


# ================================================================== the look's own hand
def _hull_area(pts: np.ndarray) -> float:
    p = sorted(map(tuple, np.round(pts, 2)))
    if len(p) < 3:
        return 0.0

    def half(seq):
        out: list = []
        for q in seq:
            while len(out) >= 2 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(q)
        return out
    hull = half(p)[:-1] + half(reversed(p))[:-1]
    return abs(adapt._poly_area(np.array(hull))) if len(hull) >= 3 else 0.0


def traced_hand(ds: list[dict]) -> dict | None:
    """The look's most hand-like traced hand, ready to hang on an arm: one whole piece of a `hand` part that does not
    run off its picture, the one with the most fingers showing (the least solid outline). Returned in a hand's own
    frame: {"shapes" (wrist at 0,0, fingers towards +y, 1 unit wide), "length", "palm" (wrist to the middle of the
    hand), "from"}. None when the look has no such piece: the body then gets plain mittens."""
    best = None
    for d in ds:
        if d["kind"] != "character":
            continue
        w, h = d["size"]
        edge = 0.012 * max(w, h)
        chest = np.array(adapt._mid(d["frames"]["body"]))
        for p in d["parts"]:
            if p["kind"] != "hand":
                continue
            for pc in p.get("pieces") or []:
                b = pc["box"]
                if pc["role"] != "base" or b[0] <= edge or b[1] <= edge or b[2] >= w - edge or b[3] >= h - edge:
                    continue
                if min(b[2] - b[0], b[3] - b[1]) < 0.22 * d["frames"]["hw"]:
                    continue                                          # a sliver of rim light, not a hand
                sh = p["shapes"][pc["shape"]]
                subs = [sh["subs"][i] for i in pc["subs"]]
                outline = sp.flatten(subs[0], 4)
                solid = pc["area"] / max(_hull_area(outline), 1.0)
                if not 0.5 <= solid <= 0.93 or (best is not None and solid >= best[0]):
                    continue
                tones = []
                for q in p["pieces"]:
                    c = adapt._mid(q["box"])
                    if q is not pc and q["role"] != "base" and b[0] <= c[0] <= b[2] and b[1] <= c[1] <= b[3]:
                        qs = p["shapes"][q["shape"]]
                        tones.append({**adapt._copy(qs), "subs": [qs["subs"][i].copy() for i in q["subs"]], "side": None})
                shapes = [{**adapt._copy(sh), "subs": [s.copy() for s in subs], "role": "base", "side": None, "dots": None}] + tones
                pts = adapt._points_of(shapes[:1])
                if pts is None:
                    continue
                wrist = adapt._nearest(pts, chest, 0.12)
                mid = pts.mean(axis=0)
                v = mid - wrist
                if np.linalg.norm(v) < 2:
                    continue
                v = v / np.linalg.norm(v)
                ang = math.degrees(math.atan2(v[0], v[1]))               # turn that takes v to +y
                turn = sp.chain(sp.affine(1, 0, 0, 1, -wrist[0], -wrist[1]), sp.about(0, 0, 1, 1, ang))
                turned = [adapt._mv(s, turn) for s in shapes]
                tb = adapt._box(turned[:1])
                width = max(tb[2] - tb[0], 1.0)
                unit = sp.affine(1 / width, 0, 0, 1 / width, 0, 0)
                shapes = [adapt._mv(s, unit) for s in turned]
                nb = adapt._box(shapes[:1])
                best = (solid, {"shapes": shapes, "length": nb[3] - min(nb[1], 0.0), "palm": float((turn(np.array([mid]))[0] / width)[1]),
                                "from": f'{d["id"]}/{p["id"]}#{pc["n"]}', "solid": round(solid, 2)})
    return best[1] if best else None


# ================================================================== the standing figure
def stand(bust: dict, ds: list[dict], spec: dict | None = None, *, brief: dict | None = None, outfit: dict | None = None,
          arm_extra: float = 0.0, shoulders: float = 1.0, max_bytes: int = adapt.MAX_BYTES) -> dict:
    """The full standing drawing for a bust `adapt.run_recipe` built (or for a recipe): its head and neckline, on a
    body drawn from `spec` (a body spec), the brief's age and `outfit`. `arm_extra` lengthens both arms by that many
    units and `shoulders` scales the shoulder width (the rig check asks for one or the other when a hand cannot
    reach the head, or the other hand).

    Returns {"svg" (cast contract, 600 x 900), "layout" (every number the body was drawn from, with the pivots),
    "outfit" (as used), "skin", "parts" (each group and where it came from), "changes" (adapt's verdict on hair,
    headwear, glasses, clothes), "notes", "stats", "paper", "base", "recipe"}. Raises BodyError / adapt.RecipeError."""
    recipe = bust.get("recipe", bust) if isinstance(bust, dict) else bust
    parts, r, base, notes = adapt.build_parts(recipe, ds)
    spec = normalise_spec(spec)
    changes = adapt._changes(parts, base)
    head, skull, sb = adapt._head_setup(parts, notes)
    fallback = default_outfit(parts, base, brief)
    outfit = normalise_outfit(outfit, fallback)
    skin = adapt._part_rgb(skull["shapes"]) if skull else np.array([201.0, 139.0, 94.0])
    age = _age(brief)
    handles = r["handles"]
    bw = min(max(float(handles.get("body_width", 1.0)), 0.75), 1.35)
    ll = min(max(float(handles.get("limb_length", 1.0)), 0.8), 1.25)

    # ---- the head in the donor's own coordinates: chin, crown, size
    cx, chin = adapt._mid(sb)[0], sb[3]
    hb = adapt._union(adapt._box(p["shapes"]) for p in head)
    core = [adapt._box(p["shapes"]) for p in head if p["kind"] in ("skin", "head", "hair")]
    core_top = min(b[1] for b in core if b) if any(core) else hb[1]
    crown = max(hb[1], core_top - 0.3 * (chin - core_top))       # a hat counts for up to 30 % more head; the rest stands above
    hh_px, hw_px, extra_px = chin - crown, sb[2] - sb[0], crown - hb[1]
    if hh_px < 4 or hw_px < 4:
        raise BodyError("the head is too small to measure")
    share = _by_age(spec["head_share"], age)
    k = min((GY - TOP) / (extra_px + hh_px / share), (adapt.CANVAS[0] / 2 - SIDE) / max(cx - hb[0], hb[2] - cx, 1.0))

    necks_src = [p for p in parts if p["slot"] == "body" and p["kind"] == "neck"]
    keep_src = [p for p in _body_parts(parts) if p["id"] in outfit["keep"]]
    own_hand = traced_hand(ds) if spec["hand"]["style"] == "traced" else None
    if spec["hand"]["style"] == "traced" and own_hand is None:
        notes.append("the look has no whole traced hand: the hands are plain mittens")

    def layout(k: float, narrow: float = 1.0) -> dict:
        unit = k * math.sqrt(hw_px * hh_px)
        full = k * hh_px / share                                  # crown to floor
        chin_y = GY - full * (1 - share)
        neck_len = spec["neck"]["length"] * unit
        nb = adapt._union(adapt._box(p["shapes"]) for p in necks_src)
        if nb:                                                    # a traced neck keeps the head's scale; shoulders start on it
            shoulder_y = chin_y + min(max(neck_len, 0.06 * unit), max(k * (nb[3] - chin) - 0.05 * unit, 0.02 * unit))
        elif neck_len >= 0.03 * unit:
            shoulder_y = chin_y + neck_len
        else:
            shoulder_y = chin_y - 0.07 * unit                     # no neck: the chin overlaps the shoulder line
        below = GY - shoulder_y
        leg_len = min(max((1 - spec["torso_length"]) * below * ll, 0.36 * below), 0.7 * below)
        hip_y = GY - leg_len
        arm_w = spec["arm"]["width"] * unit * math.sqrt(bw)
        leg_w = spec["leg"]["width"] * unit * math.sqrt(bw)
        gap = spec["leg"]["gap"] * unit
        a = 0.5 * _by_age(spec["shoulders"], age) * unit * bw * narrow
        b = max(0.5 * _by_age(spec["hips"], age) * unit * bw * min(1.0, 0.5 + 0.5 * narrow), leg_w + gap / 2 + 2)
        a = max(a, 0.6 * arm_w + 0.3 * spec["neck"]["width"] * unit)
        shoe_h = min(spec["shoe"]["height"] * unit, 0.22 * leg_len)
        shoe_len = max(spec["shoe"]["length"] * unit, 1.5 * leg_w * spec["leg"]["taper"] + 4)
        hand_w = min(spec["hand"]["size"] * unit, HAND_MAX)
        hand_len = (own_hand["length"] if own_hand else 1.1) * hand_w
        s_y = shoulder_y + 0.5 * arm_w
        s_dx = a - 0.35 * arm_w                                   # the shoulder joint sits just inside the torso's corner
        need = math.degrees(math.atan2(b - s_dx + 0.4 * arm_w, max(hip_y - s_y, 1.0)))   # clear of the hips
        angle = min(max(spec["arm"]["angle"], need), 24.0)
        return {"scale": k, "unit": unit, "head_share": share, "height": full + k * extra_px, "chin_y": chin_y, "shoulder_y": shoulder_y,
                "hip_y": hip_y, "leg_len": leg_len, "arm_w": arm_w, "leg_w": leg_w, "gap": gap, "shoulder_half": a, "hip_half": b,
                "shoe_h": shoe_h, "shoe_len": shoe_len, "hand_w": hand_w, "hand_len": hand_len, "s_y": s_y, "s_dx": s_dx,
                "angle": angle, "neck_traced": bool(nb)}

    L = layout(k, shoulders)
    # one hand must reach the other across the chest (the rig's "count" gesture): shoulders no wider than that allows
    span = (L["hip_y"] - L["s_y"]) + 0.1 * L["leg_len"] + 0.55 * L["hand_w"]
    if L["s_dx"] > REACH_ACROSS * span:
        want = (REACH_ACROSS * span + 0.35 * L["arm_w"]) / L["shoulder_half"]
        notes.append(f"the look's shoulders would be {2 * L['shoulder_half']:.0f} units wide; they are drawn {2 * L['shoulder_half'] * want:.0f} wide, "
                     "because one hand must be able to reach the other across the chest")
        L = layout(k, shoulders * want)
    # ---- arms: as long as the look hangs them, and long enough to reach the ear (the rig's poses need that)
    to_canvas = sp.affine(k, 0, 0, k, X0 - k * cx, L["chin_y"] - k * chin)
    head_mask = adapt._mask([adapt._mv(s, to_canvas) for p in head for s in p["shapes"]], adapt.CANVAS, 1.0)
    eb = adapt._union(adapt._box(p["shapes"]) for p in head if p["kind"] == "eyes")
    eye_y = L["chin_y"] - k * (chin - adapt._mid(eb)[1])
    row = np.nonzero(head_mask[int(min(max(eye_y + 6, 0), adapt.CANVAS[1] - 1))])[0]
    left, right = (float(row.min()), float(row.max())) if len(row) else (X0 - 60.0, X0 + 60.0)
    ear = 0.5 * (right - left) * 0.86
    reach = 1.05 * math.hypot(max(ear - L["s_dx"], 0.0), L["s_y"] - (eye_y + 6))
    natural = (L["hip_y"] - L["s_y"]) + 0.1 * L["leg_len"]
    palm = own_hand["palm"] * L["hand_w"] if own_hand else 0.5 * L["hand_len"]
    arm_len = max(natural * math.sqrt(ll), reach - palm, 64.0) + arm_extra
    floor = GY - 0.45 * L["shoe_h"] - palm - 0.5 * L["hand_len"]                  # the hand stays off the floor
    arm_len = min(arm_len, (floor - L["s_y"]) / math.cos(math.radians(L["angle"])))
    if arm_len - natural > 0.12 * natural:
        notes.append(f"the arms hang {arm_len - natural:.0f} units lower than the look would draw them: any shorter and the hands "
                     "could not reach the head in the rig's gestures")
    L.update(arm_len=arm_len, arm_natural=natural, arm_reach=reach, palm=palm, ear_half=ear, eye_y=eye_y)
    if spec["hand"]["size"] * L["unit"] > HAND_MAX + 4:
        notes.append(f"the look's hands would be {spec['hand']['size'] * L['unit']:.0f} units wide; they are drawn {HAND_MAX:.0f} wide, because the rig's "
                     "own hand shapes (fist, point, open) stop at about 50 and a bigger resting hand would shrink whenever it gestures")
    half_span = L["s_dx"] + (arm_len + L["hand_len"]) * math.sin(math.radians(L["angle"])) + 0.5 * L["hand_w"]
    if half_span > adapt.CANVAS[0] / 2 - 6:
        raise BodyError(f"the arms do not fit the canvas: the figure would be {2 * half_span:.0f} units wide")
    if L["height"] < MIN_HEIGHT + 4:
        notes.append(f"the head with its hair is so wide that the figure is only {L['height']:.0f} units tall")

    # ---- colours
    top_c = outfit["top"]["colour"]
    sleeve_c = outfit["top"]["sleeve_colour"] or _hex(adapt._rgb(top_c) * (1 - 0.6 * spec["shade"]["strength"]))
    skin_c = _hex(skin)
    kind, length = outfit["bottom"]["kind"], outfit["top"]["length"]
    if kind == "none" and length in ("waist", "hip"):
        kind = "shorts"
        notes.append("the outfit had nothing below a short top: shorts were added")
    bottom_c = outfit["bottom"]["colour"] if outfit["bottom"]["kind"] != "none" else _hex(adapt._rgb(top_c) * 0.7)
    shoe_c = outfit["shoes"]["colour"]
    leg_c = bottom_c if kind == "trousers" else skin_c
    for name, c1, c2 in (("the shoes", shoe_c, leg_c), ("the hands", skin_c, sleeve_c if outfit["top"]["sleeves"] == "long" else "")):
        if c2 and np.linalg.norm(adapt._rgb(c1) - adapt._rgb(c2)) < 26:
            notes.append(f"{name} are nearly the colour of the limb they end: they will read as one shape")

    # ---- legs and shoes
    a, b, hip_y, sh_y = L["shoulder_half"], L["hip_half"], L["hip_y"], L["shoulder_y"]
    leg_w, arm_w, taper_l, taper_a = L["leg_w"], L["arm_w"], spec["leg"]["taper"], spec["arm"]["taper"]
    down = np.array([0.0, 1.0])
    tube_len = L["leg_len"] - 0.45 * L["shoe_h"]
    ankle_u = (L["leg_len"] - L["shoe_h"]) / tube_len
    legs, pivots = {}, {"body": [X0, GY]}
    for side, sg in (("l", -1), ("r", 1)):
        hx = X0 + sg * (L["gap"] / 2 + leg_w / 2)
        runs = [(0.0, 1.0, leg_c)] if kind != "shorts" else [(0.0, 0.38 * ankle_u, bottom_c), (0.38 * ankle_u, 1.0, skin_c)]
        tube = _tube((hx, hip_y), down, tube_len, leg_w, leg_w * taper_l, runs)
        sx = hx + sg * 0.16 * L["shoe_len"]
        shoe = _shape(_sub((sx - L["shoe_len"] / 2, GY), [_quarter((sx, GY), (-L["shoe_len"] / 2, 0), (0, -L["shoe_h"])),
                                                          _quarter((sx, GY), (0, -L["shoe_h"]), (L["shoe_len"] / 2, 0)),
                                                          _line((sx + L["shoe_len"] / 2, GY), (sx - L["shoe_len"] / 2, GY))]), shoe_c)
        legs[side] = adapt._g(f"leg-{side}", [_raw(tube), adapt._g(f"shoe-{side}", [_raw([shoe])])],
                              data_pivot=adapt._xy((hx, hip_y)), data_ankle=adapt._xy((hx, GY - L["shoe_h"])))
        pivots[f"leg-{side}"] = [round(hx, 1), round(hip_y, 1)]

    # ---- torso: what is worn below the waist, the top, a darker panel, then the artist's own neckline pieces
    waist_y = L["s_y"] + 0.66 * (hip_y - L["s_y"])
    hem_y = {"waist": waist_y + 3, "hip": hip_y + max(0.05 * L["leg_len"], 0.3 * leg_w + 3), "thigh": hip_y + 0.28 * L["leg_len"],
             "knee": hip_y + 0.5 * L["leg_len"], "ankle": GY - L["shoe_h"] - 0.06 * L["leg_len"]}[length]
    rt = spec["torso_round"] * min(a, 0.9 * arm_w) + 2
    at_waist = a + (b - a) * (waist_y - sh_y) / max(hip_y - sh_y, 1.0)
    if hem_y <= hip_y + 1:
        bh = a + (b - a) * (hem_y - sh_y) / max(hip_y - sh_y, 1.0)
        top_sub = _rounded([(X0 - a, sh_y), (X0 + a, sh_y), (X0 + bh, hem_y), (X0 - bh, hem_y)], [rt, rt, 0.45 * rt + 3, 0.45 * rt + 3])
    else:
        flare = b * (1 + 0.12 * (hem_y - hip_y) / max(L["leg_len"], 1.0))
        top_sub = _rounded([(X0 - a, sh_y), (X0 + a, sh_y), (X0 + b, hip_y), (X0 + flare, hem_y), (X0 - flare, hem_y), (X0 - b, hip_y)],
                           [rt, rt, 0.6 * b, 0.4 * rt + 3, 0.4 * rt + 3, 0.6 * b])
    top_shape = _shape(top_sub, top_c)
    under = []
    if kind in ("trousers", "shorts"):
        low = hip_y + 0.3 * leg_w
        under.append(_shape(_rounded([(X0 - at_waist, waist_y - 4), (X0 + at_waist, waist_y - 4), (X0 + b, low), (X0 - b, low)],
                                     [0, 0, 0.45 * leg_w, 0.45 * leg_w]), bottom_c))
    elif kind == "skirt":
        low = max(hip_y + 0.42 * L["leg_len"], hem_y + 0.12 * L["leg_len"])
        under.append(_shape(_rounded([(X0 - at_waist, waist_y - 4), (X0 + at_waist, waist_y - 4), (X0 + 1.25 * b, low), (X0 - 1.25 * b, low)],
                                     [0, 0, 6, 6]), bottom_c))
    s = 2
    size = (adapt.CANVAS[0] * s, adapt.CANVAS[1] * s)
    sil = adapt._mask([top_shape], size, s)
    shade = []
    if spec["shade"]["strength"] >= 0.02 and spec["shade"]["side"] != "none":
        sg = 1 if spec["shade"]["side"] == "right" else -1
        cols = np.arange(size[0])[None, :] / s
        panel = sil & ((cols - X0) * sg > 0.42 * a)
        shade = _clip([_shape(top_sub, _hex(adapt._rgb(top_c) * (1 - spec["shade"]["strength"])))], panel, s)

    listing: list[dict] = []
    used: set = {"torso", "shadow", "neck", "mitt-l", "mitt-r", "hand-l", "hand-r", "shoe-l", "shoe-r", "leg-l", "leg-r", "top", "bottom"}

    def part_node(p: dict, gid: str | None = None, **attrs) -> dict:
        g = adapt._gid(gid or p["id"], used) if gid is None else gid
        listing.append({"id": g, "kind": p["kind"], "slot": p["slot"], "from": p["src"]})
        return adapt._g(g, [{"shapes": p["shapes"]}], **attrs)

    torso_kids: list[dict] = []
    if necks_src:
        for p in necks_src:
            adapt._apply(p, to_canvas)
            torso_kids.append(part_node(p))
    elif spec["neck"]["length"] * L["unit"] >= 0.03 * L["unit"]:
        nw = 0.5 * spec["neck"]["width"] * L["unit"]
        neck = _shape(_rounded([(X0 - nw, L["chin_y"] - 0.2 * k * hh_px), (X0 + nw, L["chin_y"] - 0.2 * k * hh_px),
                                (X0 + nw, sh_y + 0.08 * L["unit"]), (X0 - nw, sh_y + 0.08 * L["unit"])], [0, 0, 4, 4]),
                      _hex(skin * 0.92))
        torso_kids.append(adapt._g("neck", [_raw([neck])]))
        listing.append({"id": "neck", "kind": "neck", "slot": "body", "from": "drawn by code"})
    if under:
        torso_kids.append(adapt._g("bottom", [_raw(under)]))
        listing.append({"id": "bottom", "kind": "clothing", "slot": "body", "from": "drawn by code"})
    torso_kids.append(adapt._g("top", [_raw([top_shape]), {"shapes": shade}]))
    listing.append({"id": "top", "kind": "clothing", "slot": "body", "from": "drawn by code"})
    if keep_src:
        kb = adapt._union(adapt._box(p["shapes"]) for p in keep_src)
        fit = min(1.0, 0.94 * 2 * a / max(k * (kb[2] - kb[0]), 1.0))    # shrunk until the widest piece fits the new shoulders
        edge = 0.012 * max(base["size"])
        for p in sorted(keep_src, key=lambda p: p["z"]):
            pb = adapt._box(p["shapes"])
            sy = fit
            if pb[3] >= base["size"][1] - edge and pb[3] > chin:      # the picture cut it off
                end = _narrowing(p["shapes"], 0.12 * hw_px)
                if end is not None:                                   # ... below where the object itself ends: keep the object
                    ks = 0.5
                    keep_rows = np.zeros((int(base["size"][1] * ks) + 2, int(base["size"][0] * ks) + 2), dtype=bool)
                    keep_rows[:int(end * ks)] = True
                    cut = _clip(p["shapes"], keep_rows, ks)
                    sizes = [sum(abs(adapt._poly_area(sp.flatten(q, 2))) for q in sh["subs"]) for sh in cut]
                    p["shapes"] = [sh for sh, a_ in zip(cut, sizes) if a_ >= 0.03 * max(sizes)]     # crumbs of what lay below
                    notes.append(f"{p['id']} runs off the donor's picture: only the piece above where it narrows was kept")
                else:                                                 # ... mid-garment: it runs on down to the hem
                    sy = min(max(fit, (hem_y + 6 - L["chin_y"]) / max(k * fit * (pb[3] - chin), 1.0) * fit), 2.5 * fit)
                if not p["shapes"]:
                    continue
            adapt._apply(p, sp.chain(sp.about(cx, chin, fit, sy), to_canvas))
            cut = _clip(p["shapes"], sil, s)
            if cut:
                torso_kids.append(part_node({**p, "shapes": cut}))
        if fit < 0.97:
            notes.append(f"the kept neckline pieces ({', '.join(p['id'] for p in keep_src)}) were shrunk to {100 * fit:.0f} % to fit the new shoulders")
    torso = adapt._g("torso", torso_kids)

    # ---- arms: sleeve, then skin, then a hand
    sleeves = outfit["top"]["sleeves"]
    arms, hands = {}, {}
    for side, sg in (("l", -1), ("r", 1)):
        ang = math.radians(L["angle"])
        d = np.array([sg * math.sin(ang), math.cos(ang)])
        n = np.array([d[1], -d[0]])                              # across the arm, towards the body
        n = n if n[0] * sg < 0 else -n
        s0 = np.array([X0 + sg * L["s_dx"], L["s_y"]])
        if sleeves == "long":
            cuff = outfit["top"]["cuff_colour"]
            runs = [(0.0, 0.88, sleeve_c), (0.88, 1.0, cuff)] if cuff else [(0.0, 1.0, sleeve_c)]
        elif sleeves == "short":
            runs = [(0.0, 0.5, sleeve_c), (0.5, 1.0, skin_c)]
        else:
            runs = [(0.0, 1.0, skin_c)]
        full = arm_len + (0.12 if own_hand else 0.25) * L["hand_len"]   # the tube runs on a little under the hand
        tube = _tube(s0, d, full, arm_w, arm_w * taper_a,
                     [(u0 * arm_len / full, 1.0 if u1 >= 1 else u1 * arm_len / full, c) for u0, u1, c in runs])
        palm_pt = s0 + d * (arm_len + palm)
        mitten = [_shape(_oval(palm_pt, n * 0.5 * L["hand_w"], d * 0.5 * L["hand_len"]), skin_c),
                  _shape(_oval(palm_pt + n * 0.40 * L["hand_w"] - d * 0.10 * L["hand_len"], n * 0.16 * L["hand_w"], d * 0.27 * L["hand_len"]),
                         _hex(skin * 0.93))]
        hand_node = _raw(mitten)
        if own_hand:                                              # the artist's hand, in this skin, hung from the wrist
            wrist = s0 + d * arm_len
            turn = sp.chain(sp.affine(-sg * L["hand_w"], 0, 0, L["hand_w"], 0, 0),
                            sp.about(0, 0, 1, 1, -math.degrees(math.atan2(d[0], d[1]))), sp.affine(1, 0, 0, 1, wrist[0], wrist[1]))
            hand_node = {"shapes": [adapt._mv(sh, turn) for sh in adapt._recolour(own_hand["shapes"], skin)]}
        arms[side] = adapt._g(f"arm-{side}", [_raw(tube), adapt._g(f"mitt-{side}", [hand_node])],
                              data_pivot=adapt._xy(s0), data_hand=adapt._xy(palm_pt))
        pivots[f"arm-{side}"] = [round(float(s0[0]), 1), round(float(s0[1]), 1)]
        hands[side] = [round(float(palm_pt[0]), 1), round(float(palm_pt[1]), 1)]
    for name in ("leg-l", "leg-r", "arm-l", "arm-r", "mitt-l", "mitt-r", "shoe-l", "shoe-r"):
        listing.append({"id": name, "kind": {"mitt": "hand", "shoe": "feet"}.get(name.split("-")[0], name.split("-")[0]), "slot": "body",
                        "from": own_hand["from"] if own_hand and name.startswith("mitt") else "drawn by code"})

    # ---- head: every head part of the recipe, also hair that hung behind the bust's shoulders
    for p in head:
        adapt._apply(p, to_canvas)
    pivot_head = (X0, L["chin_y"] - (0.1 if necks_src else 0.04) * k * (sb[3] - sb[1]))
    head_node = adapt._head_node(head, part_node, listing, adapt._xy(pivot_head))
    pivots["head"] = [round(pivot_head[0], 1), round(pivot_head[1], 1)]

    feet = L["gap"] / 2 + leg_w / 2 + 0.66 * L["shoe_len"]
    paper = adapt._rgb(base["paper"]) if _is_hex(base.get("paper")) else np.array([240.0, 236.0, 228.0])
    ground = _hex(paper * 0.82 if adapt._lum(paper) > 60 else adapt._relit(paper, adapt._lum(paper) + 34))
    shadow = (f'<ellipse cx="{X0}" cy="{GY}" rx="{adapt._fmt(max(feet, a) + 0.12 * L["unit"], 1)}" '
              f'ry="{adapt._fmt(min(max(0.04 * L["unit"], 7), 16), 1)}" fill="{ground}"/>')
    body_node = adapt._g("body", [{"raw": shadow}, legs["l"], legs["r"], torso, arms["l"], arms["r"], head_node],
                         data_pivot=f"{X0} {GY}")

    svg, stats = "", {}
    for tol, smooth, prec in adapt.SIZE_STEPS:
        grads: list = []
        count = [0, 0]
        inner = adapt._emit(body_node, grads, tol, prec, count, smooth)
        defs = "".join(
            f'<linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x1="{adapt._fmt(g["p"][0][0], 1)}" y1="{adapt._fmt(g["p"][0][1], 1)}" '
            f'x2="{adapt._fmt(g["p"][1][0], 1)}" y2="{adapt._fmt(g["p"][1][1], 1)}"><stop offset="0" stop-color="{g["stops"][0]}"/>'
            f'<stop offset="1" stop-color="{g["stops"][1]}"/></linearGradient>' for i, g in enumerate(grads, 1))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {adapt.CANVAS[0]} {adapt.CANVAS[1]}">'
               f'{"<defs>" + defs + "</defs>" if defs else ""}{inner}</svg>')
        stats = {"bytes": len(svg.encode("utf-8")), "paths": count[0], "points": count[1], "tolerance": tol, "smooth": smooth, "decimals": prec}
        if stats["bytes"] <= max_bytes:
            break
    L = {key: (round(v, 2) if isinstance(v, float) else v) for key, v in L.items()}
    L.update(pivots=pivots, hands=hands, waist_y=round(waist_y, 1), hem_y=round(hem_y, 1), age=age, body_width=bw, limb_length=ll)
    return {"svg": svg, "layout": L, "outfit": outfit, "skin": skin_c, "parts": listing, "changes": changes, "notes": notes,
            "stats": stats, "paper": base["paper"], "base": base["id"], "recipe": r,
            "colours": {"sleeve": sleeve_c if sleeves != "none" else skin_c, "hand": skin_c, "leg": leg_c,
                        "shoe": shoe_c, "top": top_c}}


# ================================================================== checks: the kit, the Cast step, the rig
_NODE = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = {};
job.names.forEach((name, i) => {
  const r = Hose.create(job.rig, job.poses); r.prefix = "p" + i + "-";
  r.pose(name);
  out[name] = r.markup(job.faces ? { face: (job.poses[name] || {}).face } : {});
});
process.stdout.write(JSON.stringify(out));
"""


def pose_markup(rig: dict, names=POSES, *, faces: bool = True) -> dict[str, str]:
    """The rig drawn in each named pose of the kit's library by the real runtime (assets/kit/hose.js): inner SVG
    markup per pose, in the 600 x 900 canvas. `faces=False` leaves the face as at rest."""
    from reelgen import rig as R
    poses = R.poses_for(rig)
    names = [n for n in names if n in poses]
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job.json"
        job.write_text(json.dumps({"rig": rig, "poses": poses, "names": names, "faces": faces}), encoding="utf-8")
        p = subprocess.run(["node", "-e", _NODE, str(ROOT / "assets/kit/hose.js"), str(job)], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise BodyError("hose.js could not draw the poses: " + ((p.stderr or p.stdout).strip().splitlines() or ["?"])[-1][:200])
    return json.loads(p.stdout)


def _without(markup: str, test) -> str:
    """Pose markup with the children of every element whose id passes `test` removed."""
    root = ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">{markup}</svg>')
    for el in root.iter():
        i = el.get("id") or ""
        if test(i):
            for kid in list(el):
                el.remove(kid)
            for a in ("d", "points"):
                el.attrib.pop(a, None)
    text = ET.tostring(root, encoding="unicode")
    text = re.sub(r"</?(?:\w+:)?svg[^>]*>", "", text)
    return re.sub(r"\bns\d+:|\bsvg:", "", re.sub(r'\s+xmlns(:\w+)?="[^"]+"', "", text))


def face_cover(rig: dict, names=None) -> dict[str, float]:
    """For each pose, the share of the eyes and mouth hidden behind an arm or a hand (0 = the face is clear)."""
    from reelgen import rig as R, rig_convert
    names = list(names or [n for n in R.poses_for(rig) if n not in ("rest", "standing")])
    marks = pose_markup(rig, names, faces=False)
    tiles = {}
    for i, n in enumerate(names):
        full = marks[n]
        bare = _without(full, lambda i_: i_.endswith("slot-arm-top"))
        blank = _without(bare, lambda i_: re.search(r"(?:^|-)(?:eye-l|eye-r|mouth-closed)$", i_) is not None)
        tiles[f"{i}a"], tiles[f"{i}b"], tiles[f"{i}c"] = full, bare, blank
    px = rig_convert._sprite(tiles, "", scale=1, background="#f6efe0")
    out = {}
    for i, n in enumerate(names):
        a, b, c = (px[f"{i}{q}"][..., :3].astype(int) for q in "abc")
        feature = np.abs(b - c).max(axis=2) > 24
        arm = np.abs(a - b).max(axis=2) > 24
        out[n] = round(float((feature & arm).sum() / max(1, feature.sum())), 3)
    return out


def check_figure(svg: str, cfg: dict | None = None, *, changes: dict | None = None, colours: dict | None = None,
                 cid: str = "character", browser: bool = True) -> dict:
    """Everything a full figure must pass before it joins the cast, in order: the kit's validator and acting checks
    (`adapt.check_character`), the rig additions (`svgkit.validate_rig_extras`), then with a browser the Cast step's
    geometry check (as reelgen/studio/drawing.py `_checker` runs it), `rig_convert.convert`, and on the rig's own
    poses: no arm or hand over the face, limbs in the colours they were drawn in.

    Returns {"problems", "notes", "rig" (None unless the converter accepted the drawing), "rest_diff", "legs",
    "reach" (the farthest a hand ended from its target, units), "cover" {pose: share of the face hidden}, "measure"}."""
    out = {"problems": [], "notes": [], "rig": None, "rest_diff": None, "legs": False, "reach": 0.0, "cover": {}, "measure": None}
    for p in dict.fromkeys(adapt.check_character(svg, changes=changes) + svgkit.validate_rig_extras(svg, adapt.CANVAS)):
        m = re.fullmatch(r"head tilt: a gap opens inside the figure \(([\d.]+)% of it\)", p)
        if m and float(m.group(1)) < POCKET_MAX:                  # hair that hangs by the neck closes a pocket: not a tear
            out["notes"].append(f"when the head tilts, a pocket of background shows between the hair and the shoulders ({m.group(1)} % of the figure)")
        else:
            out["problems"].append(p)
    if not browser or svgkit.validate_svg(svg, adapt.CANVAS) or svgkit.validate_rig_extras(svg, adapt.CANVAS):
        return out
    from reelgen import design, rig_convert
    if cfg is None:
        from reelgen.config import load_config
        cfg = load_config()
    m = design.measure_svgs(cfg, {cid: svg}, {cid: design.CHAR_VB})[cid]
    out["measure"] = m
    out["problems"] += design.geometry_problems(m, viewbox=design.CHAR_VB, min_fill=("h", 0.7)) + design.anchor_problems(m, svg)
    res = rig_convert.convert(svg, cfg, cid=cid)
    out["notes"] += res["notes"]
    out["rest_diff"], out["legs"] = res["rest_diff"], res["legs"]
    misses = [v for p in (res.get("poses") or {}).values() for v in (p.get("miss") or {}).values()]
    out["reach"] = round(max(misses, default=0.0), 1)
    out["problems"] += [f"rig: {p}" for p in res["problems"]]
    if not res["ok"]:
        return out
    rig = res["rig"]
    if not res["legs"]:
        out["problems"].append("rig: the legs were not rigged (arms only): " + "; ".join(n for n in res["notes"] if "leg" in n)[:200])
    cover = face_cover(rig)
    out["cover"] = cover
    from reelgen import rig as R
    for name, share in cover.items():
        # a facepalm, a hand over the mouth or "shh" covers the face on purpose (decision 0038)
        if share > FACE_COVER_MAX and not R.covers_face(name.split(R.CYCLE)[0]):
            out["problems"].append(f"rig: in the pose {name} an arm or a hand covers {100 * share:.0f} % of the eyes and mouth")
    for side in "lr":
        arm = rig["arms"][side]
        want = {"sleeve": arm["runs"][0]["color"], "leg": (rig.get("legs") or {}).get(side, {}).get("color")}
        for name, got in want.items():
            exp = (colours or {}).get(name)
            if exp and got and _is_hex(got) and np.linalg.norm(adapt._rgb(exp) - adapt._rgb(got)) > 40:
                out["problems"].append(f"rig: the {name} on side {side} was measured as {got}, it was drawn {exp}")
    if any("kept in every gesture" in n for n in res["notes"]):
        out["notes"].append("a hand keeps its drawn shape in every gesture (no fist, point or open hand)")
    out["rig"] = rig
    return out


def build_figure(bust: dict, ds: list[dict], spec: dict | None, cfg: dict | None = None, *, brief: dict | None = None,
                 outfit: dict | None = None, cid: str | None = None, browser: bool = True, tries: int = 3) -> dict:
    """`stand` and `check_figure` together. When the rig's gestures cannot reach (a hand ends short of the head), the
    arms are drawn longer and the figure is checked again, up to `tries` times.

    Returns stand's dict plus {"problems", "rig", "rest_diff", "reach", "cover", "checks_notes", "tries"}."""
    extra, narrow, fig, res = 0.0, 1.0, None, None
    cid = cid or str((brief or {}).get("id") or "character")
    for n in range(max(1, tries)):
        fig = stand(bust, ds, spec, brief=brief, outfit=outfit, arm_extra=extra, shoulders=narrow)
        res = check_figure(fig["svg"], cfg, changes=fig["changes"], colours=fig["colours"], cid=cid, browser=browser)
        missed = [p for p in res["problems"] if p.startswith("rig: pose ") and "units from its target" in p]
        if not missed or res["reach"] <= 3.0 or n == tries - 1:
            break
        if any(p.startswith("rig: pose count") for p in missed):       # one hand cannot reach the other: the body is too wide
            narrow *= max(0.8, 1 - (res["reach"] + 6.0) / max(2 * fig["layout"]["s_dx"], 1.0))
        else:                                                          # a hand cannot reach the head: the arms are too short
            extra += res["reach"] + 6.0
    return {**fig, "problems": res["problems"], "rig": res["rig"], "rest_diff": res["rest_diff"], "reach": res["reach"],
            "cover": res["cover"], "checks_notes": res["notes"], "tries": n + 1, "arm_extra": extra, "shoulders": narrow}


# ================================================================== pictures: one row per character
SAME_PERSON = adapt.SAME_PERSON


def _tile(inner: str, x: float, y: float, w: float, h: float, prefix: str, view=(0, 0, *adapt.CANVAS)) -> str:
    one = svgkit.prefix_ids(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {adapt.CANVAS[0]} {adapt.CANVAS[1]}">{inner}</svg>', prefix)
    return re.sub(r"<svg\b[^>]*>", f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                  f'viewBox="{view[0]:.1f} {view[1]:.1f} {view[2]:.1f} {view[3]:.1f}">', one, count=1)


def _inner(svg: str) -> str:
    return re.sub(r"^\s*<svg\b[^>]*>|</svg>\s*$", "", svg.strip())


def rows_picture(rows: list[dict], dest, *, height: int = 420, poses=POSES, title: str = "") -> Path:
    """One row per character: the artist's original, the bust, the full figure, then the rig in `poses`.
    rows: [{"name", "crop" (Path), "bust_svg", "svg", "rig" (or None), "paper"?, "note"?}]."""
    from reelgen.looktrace.render import svg_to_png
    dest = Path(dest)
    label, gap, head = 30, 10, 44 if title else 0
    tw = int(height * adapt.CANVAS[0] / adapt.CANVAS[1])
    strips = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, row in enumerate(rows):
            paper = row.get("paper") or "#FFFFFF"
            tiles, names = [], []
            framed, aspect = adapt._framed(row["bust_svg"])
            vb = [float(v) for v in re.search(r'viewBox="([^"]*)"', framed).group(1).split()]
            bw_ = int(height * aspect)
            tiles.append((_inner(row["bust_svg"]), bw_, vb))
            names.append("bust")
            tiles.append((_inner(row["svg"]), tw, (0, 0, *adapt.CANVAS)))
            names.append("full figure")
            if row.get("rig"):
                try:
                    marks = pose_markup(row["rig"], poses)
                    wide = (-110, 0, adapt.CANVAS[0] + 220, adapt.CANVAS[1])     # room for an arm held out past the canvas
                    for name in poses:
                        if name in marks:
                            tiles.append((marks[name], int(height * wide[2] / wide[3]), wide))
                            names.append(name)
                except BodyError:
                    pass
            w = sum(t[1] for t in tiles) + gap * (len(tiles) - 1)
            body, x = "", 0
            for i, (inner, wid, vb_) in enumerate(tiles):
                body += _tile(inner, x, 0, wid, height, f"r{n}t{i}", vb_)
                x += wid + gap
            sheet = f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {w} {height}">{body}</svg>'
            png = svg_to_png(sheet, Path(tmp) / f"row{n}.png", w, height, background=paper)
            strips.append((Image.open(png).convert("RGB").copy(), [t[1] for t in tiles], names))
    crops = [Image.open(r["crop"]).convert("RGB") if r.get("crop") and Path(r["crop"]).is_file() else None for r in rows]
    cw = max([int(c.width * height / c.height) for c in crops if c] or [0])
    width = gap + cw + gap + max(s[0].width for s in strips) + gap
    out = Image.new("RGB", (width, head + len(rows) * (height + label + 34 + gap) + gap), (255, 255, 255))
    d = ImageDraw.Draw(out)
    big, small = adapt._font(22), adapt._font(17)
    if title:
        d.text((gap, 10), title, fill=(26, 23, 20), font=big)
    y = head + gap
    for row, crop, (strip, widths, names) in zip(rows, crops, strips):
        name = str(row.get("name") or "")
        d.text((gap, y), name, fill=(26, 23, 20), font=big)
        if row.get("note"):
            d.text((gap + int(d.textlength(name, font=big)) + 18, y + 4), str(row["note"])[:150], fill=(110, 104, 98), font=small)
        y += label
        if crop:
            c = crop.resize((int(crop.width * height / crop.height), height), Image.LANCZOS)
            out.paste(c, (gap, y))
        out.paste(strip, (gap + cw + gap, y))
        x = gap + cw + gap
        d.text((gap, y + height + 4), "the artist's original", fill=(110, 104, 98), font=small)
        for wid, name in zip(widths, names):
            d.text((x + 2, y + height + 4), name, fill=(110, 104, 98), font=small)
            x += wid + gap
        y += height + 34 + gap
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.save(dest)
    return dest


def score(fig_svg: str, bust_svg: str, crop, *, paper: str = "#FFFFFF", ask=jev.ask) -> dict:
    """Jev's reading of a full figure: "same_artist" against the artist's original (higher is better), "same_person"
    against that original (lower is better) and "same_as_bust" against the bust it grew from (higher is better: the
    head must still be that head). None where Jev could not be reached; `ask=None` skips it."""
    from reelgen.looktrace.render import svg_to_png
    out = {"same_artist": None, "same_person": None, "same_as_bust": None}
    if ask is None:
        return out
    try:
        with tempfile.TemporaryDirectory() as tmp:
            full = Image.open(svg_to_png(fig_svg, Path(tmp) / "f.png", 600, 900, background=paper)).convert("RGB").copy()
            framed, aspect = adapt._framed(bust_svg)
            bust = Image.open(svg_to_png(framed, Path(tmp) / "b.png", int(900 * aspect), 900, background=paper)).convert("RGB").copy()
        ref = Image.open(crop).convert("RGB")
        a = (ask({"a": jev.IMG(ref, 1024), "b": jev.IMG(full, 1024)},
                 {"artist": jev.noul(adapt.SAME_ARTIST), "person": jev.noul(SAME_PERSON)}).get("answers") or {})
        b = (ask({"a": jev.IMG(bust, 1024), "b": jev.IMG(full, 1024)}, {"bust": jev.noul(SAME_PERSON)}).get("answers") or {})
        for key, name, src in (("artist", "same_artist", a), ("person", "same_person", a), ("bust", "same_as_bust", b)):
            v = src.get(key)
            v = v.get("noul") if isinstance(v, dict) else v
            out[name] = round(float(v), 2) if isinstance(v, (int, float)) else None
    except Exception as e:  # noqa: BLE001 - a figure is still worth having without the scores
        out["error"] = str(e)[:200]
    return out


# ================================================================== one call for the Cast step
def cast_character(brief: dict, look_dir, *, llm, model: str, cfg: dict | None = None, n: int = 3, ask=jev.ask,
                   dest=None, recipes: list[dict] | None = None, outfits: list[dict] | None = None, browser: bool = True) -> dict:
    """A brief and a traced look in, full standing rigged candidates out: the look's body spec (kept after the first
    time), `n` recipes (Claude), their busts, an outfit each (Claude), the bodies, every check, the rigs, and one
    picture with a row per candidate for the creator to choose from. `recipes` / `outfits` skip the Claude calls.

    Returns {"candidates": [{"id", "svg", "rig" (None when the figure failed a check), "bust_svg", "problems",
    "scores", "notes", "outfit", "layout", "recipe", "base", "paper", "rest_diff", "bytes"}], "lineup": Path, "spec": dict}.
    A candidate is fit for the cast when its "problems" is empty."""
    look_dir = Path(look_dir)
    ds = adapt.donors(look_dir)
    by = {d["id"]: d for d in ds}
    spec = body_spec(look_dir, llm=llm, model=model)
    recipes = recipes if recipes is not None else adapt.write_recipes(brief, ds, llm=llm, model=model, n=n)
    busts, failed = [], []
    for r in recipes:
        try:
            busts.append(adapt.run_recipe(r, ds))
        except adapt.RecipeError as e:
            failed.append({"id": str(r.get("id")), "svg": None, "rig": None, "bust_svg": None, "problems": [f"the recipe does not run: {e}"],
                           "scores": {}, "notes": [], "outfit": None, "layout": None, "recipe": r, "base": r.get("base"), "paper": None})
    if outfits is None:
        outfits = write_outfits(brief, busts, ds, llm=llm, model=model) if busts and llm is not None else [None] * len(busts)
    cands, rows = [], []
    for i, (bust, outfit) in enumerate(zip(busts, outfits)):
        cid = str(bust["recipe"].get("id") or chr(97 + i))
        try:
            fig = build_figure(bust, ds, spec, cfg, brief=brief, outfit=outfit, browser=browser)
        except (BodyError, adapt.RecipeError) as e:
            failed.append({"id": cid, "svg": None, "rig": None, "bust_svg": bust["svg"], "problems": [f"no body could be drawn: {e}"],
                           "scores": {}, "notes": [], "outfit": outfit, "layout": None, "recipe": bust["recipe"], "base": bust["base"],
                           "paper": bust["paper"]})
            continue
        crop = by[bust["base"]]["crop"]
        scores = score(fig["svg"], bust["svg"], crop, paper=bust["paper"], ask=ask) if browser else {}
        cands.append({"id": cid, "svg": fig["svg"], "rig": fig["rig"], "bust_svg": bust["svg"], "problems": fig["problems"],
                      "scores": scores, "notes": fig["notes"] + fig["checks_notes"], "outfit": fig["outfit"], "layout": fig["layout"],
                      "recipe": bust["recipe"], "base": bust["base"], "paper": bust["paper"], "rest_diff": fig["rest_diff"],
                      "bytes": fig["stats"]["bytes"]})
        bits = [f"{len(fig['problems'])} problem(s)"]
        if scores.get("same_artist") is not None:
            bits.append(f"same artist {scores['same_artist']:.2f}, same head as the bust {scores.get('same_as_bust') or 0:.2f}")
        rows.append({"name": f"{cid} (from {bust['base']})", "crop": crop, "bust_svg": bust["svg"], "svg": fig["svg"], "rig": fig["rig"],
                     "paper": bust["paper"], "note": ", ".join(bits)})
    lineup = None
    if rows and browser:
        dest = Path(dest) if dest else Path(tempfile.mkdtemp(prefix="reelgen-cast-"))
        lineup = rows_picture(rows, dest / "lineup.png" if dest.suffix == "" else dest,
                              title=f"{brief.get('name') or brief.get('id') or 'character'}: pick one")
    return {"candidates": cands + failed, "lineup": lineup, "spec": spec}
