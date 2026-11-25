"""A look's kit, measured from the artist's clean-redrawn characters, and a maker of new characters from it.

Nothing here uses traced outlines. `redraw.py` turns a character of a screenshot into clean shapes (circles, rounded
rectangles, few-point curves); `build_kit` reads those and writes down the artist's CONSTRUCTION as numbers in the
head's own frame: the head is a stadium this wide, the eyes are circles this big this far apart, the hair is a circle
standing this far off the head with a fringe cut along a big arc and a notch here, the blush is a soft pill at this
angle, a shade is this much darker. `head` rebuilds a head from those numbers with a small, bounded variation (what
made the earlier faces wrong was moving and resizing the features), `figure` stands it on a body drawn in the same
shapes (rounded rectangles, pills, circles) in the cast contract, and `make_character` asks Claude only for a recipe
of names and numbers.

    kit = build_kit(look_dir)                                   # kept in <look_dir>/trace/kit.json
    rec = reconstruct(kit, look_dir)                            # the artist's own character, rebuilt: overlap per part
    out = make_character(brief, look_dir, llm=llm, model=model, cfg=cfg, n=3)

Frame: origin on the middle line at the eye line, x to the right, y down, unit = the width of the head.
"""
from __future__ import annotations

import json
import math
import re
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from reelgen import svgkit
from reelgen.looktrace import adapt, body, fit
from reelgen.looktrace import svgpath as sp
from reelgen.looktrace.body import _line, _oval, _quarter, _rounded, _sub

KIT_FILE = "kit.json"
PROMPT = "studio_kit_character"
EFFORT = "medium"
X0, GY = adapt.GROUND
OVERLAP_MIN = 0.95                       # a rebuilt part must cover the artist's own this well (intersection / union)
GROUPS = ("head", "eyes", "brows", "cheeks", "mouth", "hair")


class KitError(ValueError):
    """The kit cannot be measured or the character cannot be drawn; the message says why."""


# ================================================================== shapes: plain numbers, drawn only at the end
def circ(cx, cy, r, fill, **kw) -> dict:
    return {"kind": "circle", "cx": float(cx), "cy": float(cy), "r": float(r), "fill": fill, **kw}


def rrect(cx, cy, w, h, r, fill, rot: float = 0.0, **kw) -> dict:
    return {"kind": "rect", "cx": float(cx), "cy": float(cy), "w": float(w), "h": float(h), "r": float(min(r, w / 2, h / 2)),
            "rot": float(rot), "fill": fill, **kw}


def oval(cx, cy, rx, ry, fill, rot: float = 0.0, **kw) -> dict:
    return {"kind": "ellipse", "cx": float(cx), "cy": float(cy), "rx": float(rx), "ry": float(ry), "rot": float(rot), "fill": fill, **kw}


def path(subs, fill, **kw) -> dict:
    return {"kind": "path", "subs": [np.asarray(s, dtype=np.float64) for s in subs], "fill": fill, **kw}


def _turn(deg: float):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([c, s]), np.array([-s, c])


def subs_of(shape: dict) -> list[np.ndarray]:
    """Any shape as closed cubic sub-paths (svgpath's arrays), in the shape's own coordinates."""
    k = shape["kind"]
    if k == "path":
        return shape["subs"]
    c = np.array([shape["cx"], shape["cy"]])
    if k == "circle":
        return [_oval(c, (shape["r"], 0), (0, shape["r"]))]
    ex, ey = _turn(shape.get("rot", 0.0))
    if k == "ellipse":
        return [_oval(c, ex * shape["rx"], ey * shape["ry"])]
    hw, hh = shape["w"] / 2, shape["h"] / 2
    pts = [c - ex * hw - ey * hh, c + ex * hw - ey * hh, c + ex * hw + ey * hh, c - ex * hw + ey * hh]
    return [_rounded(pts, [shape["r"]] * 4)]


def moved(shape: dict, k: float, dx: float, dy: float) -> dict:
    """The shape scaled by k and then shifted (frame units to canvas units, or to a picture's pixels)."""
    out = dict(shape)
    if shape["kind"] == "path":
        out["subs"] = [s * k + np.array([dx, dy]) for s in shape["subs"]]
        return out
    out["cx"], out["cy"] = shape["cx"] * k + dx, shape["cy"] * k + dy
    for key in ("r", "rx", "ry", "w", "h"):
        if key in shape:
            out[key] = shape[key] * k
    if "soft" in shape:
        out["soft"] = shape["soft"] * k
    return out


def mirrored(shape: dict) -> dict:
    """The shape reflected about the middle line x = 0."""
    out = dict(shape)
    if shape["kind"] == "path":
        out["subs"] = [np.column_stack([-s[::-1, 0], s[::-1, 1]]) for s in shape["subs"]]
        return out
    out["cx"] = -shape["cx"]
    if "rot" in shape:
        out["rot"] = -shape["rot"]
    return out


def _attrs(shape: dict) -> str:
    op = shape.get("opacity")
    return f' fill="{shape["fill"]}"' + (f' opacity="{adapt._fmt(op, 2)}"' if op is not None and op < 0.999 else "")


def _one_svg(shape: dict) -> str:
    f, k, tail = adapt._fmt, shape["kind"], _attrs(shape)
    if k == "circle":
        return f'<circle cx="{f(shape["cx"], 1)}" cy="{f(shape["cy"], 1)}" r="{f(shape["r"], 1)}"{tail}/>'
    if k == "ellipse" and abs(shape.get("rot", 0.0)) < 0.05:
        return f'<ellipse cx="{f(shape["cx"], 1)}" cy="{f(shape["cy"], 1)}" rx="{f(shape["rx"], 1)}" ry="{f(shape["ry"], 1)}"{tail}/>'
    if k == "rect" and abs(shape.get("rot", 0.0)) < 0.05:
        rx = f' rx="{f(shape["r"], 1)}"' if shape["r"] > 0.05 else ""
        return (f'<rect x="{f(shape["cx"] - shape["w"] / 2, 1)}" y="{f(shape["cy"] - shape["h"] / 2, 1)}" width="{f(shape["w"], 1)}" '
                f'height="{f(shape["h"], 1)}"{rx}{tail}/>')
    return f'<path d="{adapt._d(subs_of(shape), 1)}"{tail}/>'


def shape_svg(shape: dict) -> str:
    """One shape as SVG. A soft edge (`soft` = the width of the fade, in the shape's units) is drawn as four nested
    copies of the shape, each more opaque: the cast contract has no blur filter."""
    soft = float(shape.get("soft") or 0.0)
    if soft < 0.6 or shape["kind"] == "path":
        return _one_svg(shape)
    out = ""
    for grow, op in ((0.5, 0.3), (0.17, 0.45), (-0.17, 0.6), (-0.5, 1.0)):
        s = dict(shape, opacity=op)
        for key in ("r", "rx", "ry"):
            if key in s:
                s[key] = max(shape[key] + grow * soft, 0.1)
        for key in ("w", "h"):
            if key in s:
                s[key] = max(shape[key] + 2 * grow * soft, 0.2)
        out += _one_svg(s)
    return out


def _arc(c, r: float, a0: float, a1: float) -> list:
    """Cubic pieces of the circle round c from angle a0 to a1 (radians, y down: growing angles turn clockwise on
    screen), the short way round is NOT assumed: it goes from a0 to a1 as given."""
    c = np.asarray(c, dtype=np.float64)
    n = max(1, int(math.ceil(abs(a1 - a0) / (math.pi / 2) - 1e-9)))
    step = (a1 - a0) / n
    k = 4 / 3 * math.tan(step / 4)
    out = []
    for i in range(n):
        a, b = a0 + i * step, a0 + (i + 1) * step
        p0 = c + r * np.array([math.cos(a), math.sin(a)])
        p3 = c + r * np.array([math.cos(b), math.sin(b)])
        out.append([p0 + k * r * np.array([-math.sin(a), math.cos(a)]), p3 - k * r * np.array([-math.sin(b), math.cos(b)]), p3])
    return out


def _ang(c, p) -> float:
    return math.atan2(p[1] - c[1], p[0] - c[0])


def _mask(shapes, size, k: float, dx: float, dy: float) -> np.ndarray:
    """Where the shapes cover a picture of `size` px after scaling by k and shifting."""
    im = Image.new("L", (int(size[0]), int(size[1])), 0)
    d = ImageDraw.Draw(im)
    for sh in shapes:
        for s in subs_of(sh):
            p = sp.flatten(np.asarray(s) * k + np.array([dx, dy]), 12)
            if len(p) >= 3:
                d.polygon([tuple(q) for q in p], fill=255)
    return np.asarray(im) > 127


# ================================================================== reading a clean redraw
def clean_subject(folder) -> dict:
    """The clean redraw of a traced subject: its clean.json when the trace step has written one, else measured now
    (about 15 s, nothing is written)."""
    folder = Path(folder)
    f = folder / "clean.json"
    if f.is_file():
        return json.loads(f.read_text(encoding="utf-8"))
    from reelgen.looktrace import redraw
    return redraw.redraw_subject(folder, write=False)


def _fit_polys(shape: dict) -> list[np.ndarray]:
    """A fitted shape of the redraw (fit.py's dict) as polygons in picture pixels."""
    polys = fit._path_polys(shape["d"]) if shape["kind"] == "path" else fit._shape_polys(shape)
    out = []
    for q in polys:                                               # a straight side is two points: put one every 2 px
        q = np.asarray(q, dtype=np.float64)
        nxt = np.roll(q, -1, axis=0)
        n = np.maximum(1, np.ceil(np.hypot(*(nxt - q).T) / 2.0)).astype(int)
        out.append(np.vstack([q[i] + (nxt[i] - q[i]) * (np.arange(n[i])[:, None] / n[i]) for i in range(len(q))]))
    return out


def _rows(clean: dict, kind: str, role: str = "base") -> list[dict]:
    return [e for e in clean["shapes"] if e["kind_of_part"] == kind and e["role"] == role]


def _circle(pts: np.ndarray, rounds: int = 2):
    """A circle through edge points, refitted on the points that lie on it (a neighbour's edge drops out)."""
    c = fit.fit_circle(pts)
    for _ in range(rounds):
        if not np.isfinite(c.get("r", np.nan)):
            break
        d = np.abs(np.hypot(pts[:, 0] - c["cx"], pts[:, 1] - c["cy"]) - c["r"])
        keep = d < max(2.5 * float(np.median(d)), 0.006 * c["r"], 1.0)
        if keep.sum() < 12:
            break
        c = fit.fit_circle(pts[keep])
    return c


def _tint(colour: str, base: str) -> list[float]:
    """A colour as channel ratios of another (the look's rule for a shade of skin or hair)."""
    a, b = adapt._rgb(colour), np.maximum(adapt._rgb(base), 1.0)
    return [round(float(v), 3) for v in a / b]


def _sat(c) -> float:
    c = np.asarray(c, dtype=np.float64)
    return float((c.max() - c.min()) / max(c.max(), 1.0))


def tinted(base: str, ratios, ref: str | None = None) -> str:
    """`base` shaded by the look's channel ratios. The ratios were measured on `ref` (the artist's skin or hair); on a
    less saturated base (grey hair) the shift of hue shrinks with it, so a shade of grey stays grey."""
    r = np.asarray(ratios, dtype=np.float64)
    if ref:
        w = min(1.0, _sat(adapt._rgb(base)) / max(_sat(adapt._rgb(ref)), 0.05))
        r = r.mean() + (r - r.mean()) * w
    return sp.rgb_hex(np.clip(adapt._rgb(base) * r, 0, 255)).upper()


def _hexfill(e: dict) -> str:
    f = str(e.get("fill") or "")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", f):
        return f.upper()
    return str(e.get("flat") or "#808080").upper()


def _read_teeth(rel: np.ndarray) -> list[float]:
    """Edge points of the teeth, in the mouth's own units (its circle is the unit circle): where the band ends
    (chord), half the gap between the two teeth, how far up the inner corner starts to round."""
    chord = float(np.percentile(rel[:, 1], 97))
    inner = rel[np.abs(rel[:, 0]) < 0.3]
    gap = float(np.percentile(np.abs(inner[:, 0]), 12)) if len(inner) else 0.1
    edge = inner[np.abs(np.abs(inner[:, 0]) - gap) < 0.03]
    return [chord, gap, chord - float(edge[:, 1].max()) if len(edge) else 0.3]


def _read_tongue(rel: np.ndarray) -> list[float]:
    """Edge points of the tongue in the mouth's units: its top, how wide the top stays level, where its sides begin."""
    top = float(rel[:, 1].min())
    flat = rel[rel[:, 1] < top + 0.04]
    far = rel[np.abs(rel[:, 0]) > 0.8 * np.abs(rel[:, 0]).max()]
    return [top, float(np.abs(flat[:, 0]).max()), float(far[:, 1].min())]


def _tooth(chord: float, gap: float, corner: float) -> np.ndarray:
    """The right-hand tooth in the mouth's units: the circle's arc from the gap to the chord, the chord, a rounded
    inner corner, the gap's edge back up."""
    g, ch = min(max(gap, 0.01), 0.6), min(max(chord, -0.95), 0.95)
    a_pt, b_pt = np.array([g, -math.sqrt(1 - g * g)]), np.array([math.sqrt(1 - ch * ch), ch])
    rc = max(0.02, min(corner, b_pt[0] - g - 0.02, ch - a_pt[1] - 0.02))
    return _sub(a_pt, _arc((0, 0), 1.0, _ang((0, 0), a_pt), _ang((0, 0), b_pt)) + [_line(b_pt, (g + rc, ch))]
                + _arc((g + rc, ch - rc), rc, math.pi / 2, math.pi) + [_line((g, ch - rc), a_pt)])


def _tongue(top: float, flat: float, side: float) -> np.ndarray:
    """The tongue in the mouth's units: level across the top, curving down to the circle, then the circle's own arc."""
    side, flat = min(max(side, top + 0.02), 0.9), min(flat, 0.85)
    xl = math.sqrt(1 - side * side)
    flat = min(flat, xl - 0.03)
    lp, rp, tl, tr = np.array([-xl, side]), np.array([xl, side]), np.array([-flat, top]), np.array([flat, top])
    return _sub(lp, [[lp + np.array([0.02, 0.55 * (top - side)]), tl - np.array([0.55 * (xl - flat), 0.0]), tl], _line(tl, tr),
                     [tr + np.array([0.55 * (xl - flat), 0.0]), rp + np.array([-0.02, 0.55 * (top - side)]), rp]]
                + _arc((0, 0), 1.0, math.asin(side), math.pi - math.asin(side)))


def _best_cover(target: list[np.ndarray], draw, start: list[float], limits) -> list[float]:
    """Construction numbers whose drawing covers the artist's shape best (intersection over union), found by small
    steps from a first reading. `target`: the artist's shape as polygons in the mouth's own units; `draw(numbers)`:
    the maker's sub-paths for those numbers."""
    s, half = 110.0, 1.25
    size = (int(2 * half * s), int(2 * half * s))
    im = Image.new("L", size, 0)
    for q in target:
        ImageDraw.Draw(im).polygon([tuple(v) for v in (np.asarray(q) + half) * s], fill=255)
    want = np.asarray(im) > 127

    def score(v) -> float:
        got = _mask([path(draw(v), "#000000")], size, s, half * s, half * s)
        return float((got & want).sum()) / max(float((got | want).sum()), 1.0)
    best = [min(max(x, lo), hi) for x, (lo, hi) in zip(start, limits)]
    top = score(best)
    for step in (0.06, 0.03, 0.015, 0.007):
        moved_any = True
        while moved_any:
            moved_any = False
            for i in range(len(best)):
                for d in (-step, step):
                    trial = list(best)
                    trial[i] = min(max(trial[i] + d, limits[i][0]), limits[i][1])
                    sc = score(trial)
                    if sc > top + 1e-4:
                        best, top, moved_any = trial, sc, True
    return best


def measure_face(clean: dict) -> dict:
    """The artist's construction of one clean-redrawn character's head, as numbers in the head's own frame. Raises
    KitError when the character is not built the way this maker can rebuild (eyes that are not two circles, a jaw
    that is not an arc): such a character adds nothing to the kit's face."""
    eyes = [e for e in _rows(clean, "eyes") if e["shape"]["kind"] in ("circle", "ellipse")]
    if len(eyes) < 2:
        raise KitError("no two round eyes")
    eyes = sorted(eyes, key=lambda e: e["shape"]["cx"])
    el, er = eyes[0]["shape"], eyes[-1]["shape"]
    if el["kind"] != "circle" or er["kind"] != "circle":
        raise KitError("the eyes are not circles")
    axis, eye_y = (el["cx"] + er["cx"]) / 2, (el["cy"] + er["cy"]) / 2
    skin = [e for e in _rows(clean, "skin") if e["shape"]["kind"] == "path"]
    if not skin:
        raise KitError("no face shape")
    face = max(skin, key=lambda e: e["area"])
    fp = np.vstack(_fit_polys(face["shape"])[:1])
    span = er["cx"] - el["cx"]
    jaw = fp[(fp[:, 1] > eye_y + 0.45 * span) & (np.abs(fp[:, 0] - axis) < 1.6 * span)]
    if len(jaw) < 20:
        raise KitError("no jaw line to measure")
    chin = _circle(jaw)
    if not np.isfinite(chin["r"]) or chin["rms"] > 0.012 * chin["r"] or abs(chin["cx"] - axis) > 0.03 * chin["r"]:
        raise KitError("the jaw is not an arc centred on the face")
    W = 2 * chin["r"]

    def u(p):                                                      # picture pixels -> frame units
        return (np.asarray(p, dtype=np.float64) - np.array([axis, eye_y])) / W

    out = {"subject": clean.get("subject"), "unit_px": round(W, 2), "axis_px": round(axis, 2), "eye_line_px": round(eye_y, 2),
           "usual_edge": round(float(clean.get("usual_edge_px") or 0) / W, 5)}
    skin_fill = _hexfill(face)
    out["skin"] = skin_fill
    out["eye"] = {"dx": round(span / 2 / W, 4), "r": round((el["r"] + er["r"]) / 2 / W, 4), "fill": _hexfill(eyes[0])}
    out["face"] = {"cy": round((chin["cy"] - eye_y) / W, 4)}

    # ---- ears: a circle half behind the side of the face
    ears = _rows(clean, "ears")
    if ears:
        pts = np.vstack([np.vstack(_fit_polys(e["shape"])[:1]) for e in ears])
        left = pts[pts[:, 0] < axis - 0.5 * W - 0.004 * W]
        right = pts[pts[:, 0] > axis + 0.5 * W + 0.004 * W]
        side, sign = (left, -1) if len(left) >= len(right) else (right, 1)
        if len(side) >= 16:
            c = _circle(side)
            if np.isfinite(c["r"]) and 0.05 * W < c["r"] < 0.3 * W:
                e0 = min(ears, key=lambda e: abs(np.vstack(_fit_polys(e["shape"])[:1])[:, 0].mean() - c["cx"]))
                out["ear"] = {"dx": round(abs(c["cx"] - axis) / W, 4), "dy": round((c["cy"] - eye_y) / W, 4), "r": round(c["r"] / W, 4),
                              "shade_side": "left" if sign < 0 else "right", "tint": _tint(_hexfill(e0), skin_fill)}

    # ---- blush: a mirrored pair of pills on the cheeks
    pills = sorted((e for e in _rows(clean, "skin") if e["shape"]["kind"] == "rect" and e["shape"]["cy"] > eye_y), key=lambda e: e["shape"]["cx"])
    if len(pills) >= 2:
        a, b = pills[0]["shape"], pills[-1]["shape"]
        usual = float(clean.get("usual_edge_px") or 0)
        soft = (float(a.get("soft") or 0) + float(b.get("soft") or 0)) / 2
        out["cheek"] = {"dx": round((b["cx"] - a["cx"]) / 2 / W, 4), "dy": round(((a["cy"] + b["cy"]) / 2 - eye_y) / W, 4),
                        "w": round((a["w"] + b["w"]) / 2 / W, 4), "h": round((a["h"] + b["h"]) / 2 / W, 4), "r": round((a["r"] + b["r"]) / 2 / W, 4),
                        "rot": round((a["rot"] - b["rot"]) / 2, 2), "tint": _tint(_hexfill(pills[0]), skin_fill),
                        "soft": round(soft / W, 5) if usual and soft >= 1.25 * usual else 0.0}

    # ---- mouth: a circle, a band of teeth across its top split by a gap, a tongue rising from its bottom
    mouths = _rows(clean, "mouth")
    circle = next((e for e in mouths if e["shape"]["kind"] == "circle"), None)
    if circle is None:
        raise KitError("the mouth is not a circle")
    m = circle["shape"]
    mo = {"dx": round((m["cx"] - axis) / W, 4), "dy": round((m["cy"] - eye_y) / W, 4), "r": round(m["r"] / W, 4), "fill": _hexfill(circle)}
    teeth = [e for e in mouths if e is not circle and adapt._lum(adapt._rgb(_hexfill(e))) > 200]
    if teeth:
        polys = [(np.vstack(_fit_polys(e["shape"])[:1]) - np.array([m["cx"], m["cy"]])) / m["r"] for e in teeth]
        got = _best_cover(polys, lambda v: [_tooth(*v), _tooth(*v) * np.array([-1, 1])], _read_teeth(np.vstack(polys)),
                          ((-0.9, 0.9), (0.02, 0.4), (0.03, 0.7)))
        mo["teeth"] = {"chord": round(got[0], 3), "gap": round(got[1], 3), "corner": round(got[2], 3), "fill": _hexfill(teeth[0])}
    tongue = [e for e in clean["shapes"] if e["kind_of_part"] == "mouth" and e["role"] != "base"]
    if tongue:
        t = max(tongue, key=lambda e: e["area"])
        poly = (np.vstack(_fit_polys(t["shape"])[:1]) - np.array([m["cx"], m["cy"]])) / m["r"]
        got = _best_cover([poly], lambda v: [_tongue(*v)], _read_tongue(poly), ((-0.5, 0.8), (0.05, 0.85), (-0.3, 0.9)))
        mo["tongue"] = {"top": round(got[0], 3), "flat": round(got[1], 3), "side": round(got[2], 3), "fill": _hexfill(t)}
    out["mouth"] = mo

    # ---- brows and nose: the artist's own few-point curves, kept as they are (left one, mirrored for the right)
    def curve(e):
        return [np.round((s - np.array([axis, eye_y])) / W, 5).tolist() for s in sp.parse_d(e["shape"]["d"])]

    brows = [e for e in _rows(clean, "brows") if e["shape"]["kind"] == "path"]
    if len(brows) >= 2:
        left = min(brows, key=lambda e: np.vstack(_fit_polys(e["shape"])[:1])[:, 0].mean())
        right = max(brows, key=lambda e: np.vstack(_fit_polys(e["shape"])[:1])[:, 0].mean())
        # "subs" is the brow every new face gets (mirrored for the right side); "subs_r" is this character's own right
        # brow as measured, kept only so that she can be rebuilt exactly (the artist did not place hers as mirror images)
        out["brow"] = {"subs": curve(left), "subs_r": curve(right), "tint_of_hair": None, "fill": _hexfill(left)}
    nose = [e for e in clean["shapes"] if e["kind_of_part"] == "nose" and e["shape"]["kind"] == "path"]
    if nose:
        out["nose"] = [{"subs": curve(e), "tint": _tint(_hexfill(e), skin_fill)} for e in nose]

    # ---- hair: a circle standing off the head, a fringe cut along a big arc, sometimes a notch, ends that meet the ears
    hairs = sorted(_rows(clean, "hair"), key=lambda e: -e["area"])
    order = {id(e): i for i, e in enumerate(clean["shapes"])}
    top = [e for e in hairs if order[id(e)] > order[id(face)] and e["shape"]["kind"] == "path"]
    if top:
        h = top[0]
        hp = u(np.vstack(_fit_polys(h["shape"])[:1]))
        far = hp[np.hypot(hp[:, 0], hp[:, 1] + 0.25) > 0.6]
        dome = _circle(far) if len(far) >= 30 else {"r": np.nan}
        if np.isfinite(dome["r"]) and abs(dome["cx"]) < 0.03:
            hair = {"fill": _hexfill(h), "dome": {"cy": round(dome["cy"], 4), "r": round(dome["r"], 4)}}
            inside = hp[(np.abs(hp[:, 0]) < 0.485) & (np.hypot(hp[:, 0] - dome["cx"], hp[:, 1] - dome["cy"]) < dome["r"] - 0.05) & (hp[:, 1] < 0.05)]
            bins = np.round(inside[:, 0] / 0.01).astype(int)
            low = {b: float(inside[bins == b][:, 1].max()) for b in np.unique(bins)}
            xs, ys = np.array(sorted(low)) * 0.01, np.array([low[b] for b in sorted(low)])
            if len(xs) >= 12:
                keep = np.ones(len(xs), bool)
                for _ in range(4):
                    co = np.polyfit(xs[keep], ys[keep], 2)
                    res = ys - np.polyval(co, xs)
                    keep = np.abs(res) < max(0.012, 2.5 * float(np.std(res[keep])))
                c2, c1, c0 = (float(v) for v in co)
                x0 = -c1 / (2 * c2) if abs(c2) > 1e-6 else 0.0
                hair["fringe"] = {"x0": round(x0, 4), "y0": round(float(np.polyval(co, x0)), 4),
                                  "r": round(min(-1 / (2 * c2), 60.0) if c2 < -1e-4 else 60.0, 3)}
                out_x = xs[~keep & (res < 0)]
                if len(out_x) >= 2 and out_x.max() - out_x.min() >= 0.02:
                    seg = hp[(hp[:, 0] >= out_x.min() - 0.012) & (hp[:, 0] <= out_x.max() + 0.012) & (np.abs(hp[:, 0]) < 0.485) & (hp[:, 1] < 0.05)
                             & (np.hypot(hp[:, 0] - dome["cx"], hp[:, 1] - dome["cy"]) < dome["r"] - 0.05)]
                    apex = seg[int(np.argmin(seg[:, 1]))]
                    hair["notch"] = {"xa": round(float(out_x.min()) - 0.008, 4), "xb": round(float(out_x.max()) + 0.006, 4),
                                     "x": round(float(apex[0]), 4), "y": round(float(apex[1]), 4)}
            ends = hp[np.abs(hp[:, 0]) > 0.52]
            hair["end_y"] = round(float(ends[:, 1].max()), 4) if len(ends) else 0.0
            out["hair"] = hair
            if "brow" in out:
                out["brow"]["tint_of_hair"] = _tint(out["brow"]["fill"], hair["fill"])
    # ---- pigtails: two teardrops behind the ears (a big circle joined to a small one at the ear)
    back = [e for e in hairs if order[id(e)] < order[id(face)] and e["shape"]["kind"] == "path"]
    if len(back) >= 2 and "ear" in out and "hair" in out:
        lobes = []
        for e in back[:2]:
            p = u(np.vstack(_fit_polys(e["shape"])[:1]))
            sgn = -1.0 if p[:, 0].mean() < 0 else 1.0
            ear_c = np.array([sgn * out["ear"]["dx"], out["ear"]["dy"]])
            d = np.hypot(*(p - ear_c).T)
            outer = p[(d > 0.62 * d.max()) & (np.abs(p[:, 0]) > 0.5)]
            if len(outer) >= 16:
                c = _circle(outer)
                if np.isfinite(c["r"]):
                    lobes.append((abs(c["cx"]), c["cy"], c["r"]))
        if len(lobes) == 2:
            lob = np.mean(lobes, axis=0)
            ear = out["ear"]
            # what shows of the pigtails beside the head, as a picture: the teardrop is tuned to cover it
            s = 160.0
            size = (int(2.4 * s), int(1.4 * s))
            want = np.zeros((size[1], size[0]), bool)
            for e in back[:2]:
                im = Image.new("L", size, 0)
                q = u(np.vstack(_fit_polys(e["shape"])[:1])) * s + np.array([1.2 * s, 0.3 * s])
                ImageDraw.Draw(im).polygon([tuple(v) for v in q], fill=255)
                want |= np.asarray(im) > 127
            yy, xx = np.mgrid[0:size[1], 0:size[0]]
            fx, fy_ = (xx - 1.2 * s) / s, (yy - 0.3 * s) / s
            clear = (np.abs(fx) > 0.5) & (np.hypot(np.abs(fx) - ear["dx"], fy_ - ear["dy"]) > ear["r"])
            best = [float(lob[0]), float(lob[1]), float(lob[2]), 0.62 * ear["r"]]

            def score(v) -> float:
                shapes = [path([_teardrop((sg * ear["dx"], ear["dy"]), v[3], (sg * v[0], v[1]), v[2])], "#000000") for sg in (-1, 1)]
                got = _mask(shapes, size, s, 1.2 * s, 0.3 * s)
                return float((got & want & clear).sum()) / max(float(((got | want) & clear).sum()), 1.0)
            top_score = score(best)
            for step in (0.02, 0.01, 0.005):
                moved_any = True
                while moved_any:
                    moved_any = False
                    for i in range(4):
                        for d in (-step, step):
                            trial = list(best)
                            trial[i] = max(trial[i] + d, 0.02)
                            sc = score(trial)
                            if sc > top_score + 1e-4:
                                best, top_score, moved_any = trial, sc, True
            out["pigtail"] = {"dx": round(best[0], 4), "dy": round(best[1], 4), "r": round(best[2], 4), "root": round(best[3], 4),
                              "tint_of_hair": _tint(_hexfill(back[0]), out["hair"]["fill"])}
            # the same lobes as one leaning oval (an egg): kept when it covers what shows better than the teardrop

            def egg_score(v) -> float:
                got = _mask([oval(sg * v[0], v[1], v[2], v[3], "#000000", rot=sg * v[4]) for sg in (-1, 1)], size, s, 1.2 * s, 0.3 * s)
                return float((got & want & clear).sum()) / max(float(((got | want) & clear).sum()), 1.0)
            egg = [best[0], best[1], 1.3 * best[2], best[2], 45.0]
            egg_top = egg_score(egg)
            for step in (0.04, 0.02, 0.01, 0.005):
                moved_any = True
                while moved_any:
                    moved_any = False
                    for i in range(5):
                        for d in (-step, step):
                            trial = list(egg)
                            trial[i] = trial[i] + d * 200 if i == 4 else max(trial[i] + d, 0.02)
                            sc = egg_score(trial)
                            if sc > egg_top + 1e-4:
                                egg, egg_top, moved_any = trial, sc, True
            if egg_top > top_score:
                out["pigtail"].update(egg={"dx": round(egg[0], 4), "dy": round(egg[1], 4), "rx": round(egg[2], 4), "ry": round(egg[3], 4),
                                           "rot": round(egg[4], 1)})
    return out


# ================================================================== a head, built from the measured construction
TOPS, FRINGES, SIDES = ("dome", "horseshoe", "bald"), ("arc", "notch", "high"), ("ear", "short", "long")
EXTRAS = ("pigtails", "bun", "braid", "side_buns")
FACIAL = ("none", "moustache", "beard", "both")
MOUTHS = ("closed", "half", "open")
LIMITS = {"eye_size": (0.9, 1.1), "eye_gap": (0.95, 1.05), "brow_tilt": (-8.0, 8.0), "brow_lift": (-0.02, 0.02), "mouth_size": (0.85, 1.1),
          "volume": (0.94, 1.06), "notch_at": (-0.3, 0.3)}
STYLE = {"skin": "", "hair": "", "eyes": "", "top": "dome", "fringe": "arc", "notch_at": -0.19, "sides": "ear", "volume": 1.0, "extras": [],
         "eye_size": 1.0, "eye_gap": 1.0, "brow_tilt": 0.0, "brow_lift": 0.0, "mouth_size": 1.0, "mouth_dx": 0.0,
         "facial_hair": "none", "facial_hair_colour": "", "glasses": False, "bindi": "", "cap": ""}


def own_style(face: dict) -> dict:
    """The style that rebuilds the measured character herself."""
    hair = face.get("hair") or {}
    return {**STYLE, "skin": face["skin"], "hair": hair.get("fill") or "#3A2A20", "eyes": face["eye"]["fill"],
            "top": "dome" if hair else "bald", "fringe": "notch" if hair.get("notch") else "arc", "notch_at": (hair.get("notch") or {}).get("x", -0.19),
            "sides": "ear", "extras": ["pigtails"] if face.get("pigtail") else [], "mouth_dx": face["mouth"]["dx"], "own": True}


def normalise_style(style: dict | None, face: dict) -> dict:
    """A head style with every key present, every word one the maker knows and every number inside LIMITS."""
    s = style if isinstance(style, dict) else {}
    base = own_style(face)
    out = dict(base, own=bool(s.get("own")))
    for key in ("skin", "hair", "eyes", "facial_hair_colour", "bindi", "cap"):
        v = s.get(key)
        out[key] = v.strip().upper() if body._is_hex(v) else (base[key] if key in ("skin", "hair", "eyes") else "")
    for key, allowed in (("top", TOPS), ("fringe", FRINGES), ("sides", SIDES), ("facial_hair", FACIAL)):
        out[key] = s.get(key) if s.get(key) in allowed else STYLE[key] if key != "top" else base["top"]
    out["extras"] = [e for e in (s.get("extras") if isinstance(s.get("extras"), list) else []) if e in EXTRAS][:2]
    for key, (lo, hi) in LIMITS.items():
        out[key] = body._clamp(s.get(key), lo, hi, STYLE[key])
    out["mouth_dx"] = body._clamp(s.get("mouth_dx"), -0.03, 0.03, 0.0)
    out["glasses"] = bool(s.get("glasses"))
    if out["top"] != "dome" and "hair" not in face:
        out["top"] = "bald"
    return out


def _two_circles(c0, r0: float, c1, r1: float):
    """The two points where circles meet (None when they do not)."""
    c0, c1 = np.asarray(c0, dtype=np.float64), np.asarray(c1, dtype=np.float64)
    d = float(np.linalg.norm(c1 - c0))
    if d < 1e-9 or d > r0 + r1 or d < abs(r0 - r1):
        return None
    a = (r0 * r0 - r1 * r1 + d * d) / (2 * d)
    h = math.sqrt(max(r0 * r0 - a * a, 0.0))
    m = c0 + a * (c1 - c0) / d
    n = np.array([-(c1 - c0)[1], (c1 - c0)[0]]) / d
    return m + h * n, m - h * n


def _teardrop(c0, r0: float, c1, r1: float) -> np.ndarray:
    """The outline round two circles and their outer tangents (a pigtail, a tapering lock)."""
    c0, c1 = np.asarray(c0, dtype=np.float64), np.asarray(c1, dtype=np.float64)
    d = float(np.linalg.norm(c1 - c0))
    if d <= abs(r1 - r0) + 1e-9:
        c, r = (c1, r1) if r1 >= r0 else (c0, r0)
        return _oval(c, (r, 0), (0, r))
    base = math.atan2(c1[1] - c0[1], c1[0] - c0[0])
    lean = math.asin(max(-1.0, min(1.0, (r0 - r1) / d)))
    a, b = base + math.pi / 2 - lean, base - math.pi / 2 + lean          # tangent points' directions on both circles

    def pt(c, r, ang):
        return c + r * np.array([math.cos(ang), math.sin(ang)])
    start = pt(c0, r0, a)
    return _sub(start, _arc(c0, r0, a, b + 2 * math.pi) + [_line(pt(c0, r0, b), pt(c1, r1, b))] + _arc(c1, r1, b, a)
                + [_line(pt(c1, r1, a), start)])


def _mouth(face: dict, style: dict, state: str) -> list[dict]:
    """One state of the look's mouth. Open is the measured construction: a circle, a band of teeth across its top
    split by a gap, a tongue rising from the bottom. Half is the same construction at a smaller size; closed is the
    circle's own width as a flat pill. Nothing is a squashed copy."""
    m = face["mouth"]
    c = np.array([m["dx"] if style.get("own") else style["mouth_dx"], m["dy"]])
    r = m["r"] * style["mouth_size"]
    if state == "closed":
        return [rrect(c[0], c[1] - 0.35 * r, 1.25 * r, 0.26 * r, 0.13 * r, m["fill"])]
    if state == "half":
        r, c = 0.62 * r, c - np.array([0.0, 0.2 * r])
    out = [circ(c[0], c[1], r, m["fill"])]
    tg = m.get("tongue")
    if tg:
        out.append(path([_tongue(tg["top"], tg["flat"], tg["side"]) * r + c], tg["fill"]))
    th = m.get("teeth")
    if th:
        right = _tooth(th["chord"], th["gap"], th["corner"])
        out += [path([np.column_stack([-(right[::-1, 0]), right[::-1, 1]]) * r + c], th["fill"]), path([right * r + c], th["fill"])]
    return out


def _hair_top(face: dict, style: dict) -> list[np.ndarray]:
    """The hair that lies over the head: the dome circle, cut along the fringe, down the sides of the face to where
    its ends meet the ears (or stop short, or hang long)."""
    hk = face["hair"]
    dc, R = np.array([0.0, hk["dome"]["cy"]]), hk["dome"]["r"] * style["volume"]
    dc = dc + np.array([0.0, hk["dome"]["r"] * (style["volume"] - 1.0)])          # volume grows upwards and sideways, not into the face
    ear = face.get("ear")
    fr = hk.get("fringe") or {"x0": 0.0, "y0": -0.2, "r": 2.3}
    x0, y0, fR = fr["x0"], fr["y0"], fr["r"]
    high = style["fringe"] == "high"
    if high:                                                     # a hairline: an arc over a bare forehead, down to the temples
        top, sag = dc[1] - R + 0.34 * R, 0.15
        x0, fR = 0.0, (0.25 + sag * sag) / (2 * sag)
        fc = np.array([0.0, top + fR])
    else:
        fc = np.array([x0, y0 - fR])

    def fy(x: float) -> float:
        return float(fc[1] + (-1 if high else 1) * math.sqrt(max(fR * fR - (x - x0) ** 2, 0.0)))

    def dome_x(y: float) -> float:
        return math.sqrt(max(R * R - (y - dc[1]) ** 2, 0.0))

    sides = style["sides"]
    if sides == "ear" and ear:
        ec, er = np.array([ear["dx"], ear["dy"]]), ear["r"]
        hit = _two_circles(dc, R, ec, er)
        if hit is None or abs(0.5 - ec[0]) >= er:
            sides = "short"
    if sides == "ear" and ear:
        p1 = max(hit, key=lambda q: q[0])                          # outer end, right side
        p2 = np.array([0.5, ec[1] - math.sqrt(er * er - (0.5 - ec[0]) ** 2)])
        end_r = _arc(ec, er, _ang(ec, p1), _ang(ec, p2))
        el_c = ec * np.array([-1, 1])
        p3, p0 = p2 * np.array([-1, 1]), p1 * np.array([-1, 1])
        end_l = _arc(el_c, er, _ang(el_c, p3), _ang(el_c, p0) - (2 * math.pi if _ang(el_c, p0) > _ang(el_c, p3) else 0))
    else:
        y_end = (ear["dy"] - ear["r"] - 0.012 if ear else -0.1) if sides == "short" else face["face"]["cy"] + 0.3
        y_end = min(y_end, dc[1] + 0.92 * R)
        p1, p2 = np.array([dome_x(y_end), y_end]), np.array([0.5, y_end])
        p3, p0 = p2 * np.array([-1, 1]), p1 * np.array([-1, 1])
        end_r, end_l = [_line(p1, p2)], [_line(p3, p0)]
    f_r, f_l = np.array([0.5, fy(0.5)]), np.array([-0.5, fy(-0.5)])
    pieces = _arc(dc, R, _ang(dc, p0) - (2 * math.pi if _ang(dc, p0) > 0 else 0), _ang(dc, p1)) + end_r + [_line(p2, f_r)]
    notch = hk.get("notch") if style["fringe"] == "notch" else None
    if notch:
        shift = style["notch_at"] - notch["x"]
        xa, xb, nx = notch["xa"] + shift, notch["xb"] + shift, notch["x"] + shift
        a_pt, b_pt = np.array([xa, fy(xa)]), np.array([xb, fy(xb)])
        pieces += _arc(fc, fR, _ang(fc, f_r), _ang(fc, b_pt)) + [_line(b_pt, (nx, notch["y"])), _line((nx, notch["y"]), a_pt)]
        pieces += _arc(fc, fR, _ang(fc, a_pt), _ang(fc, f_l))
    else:
        pieces += _arc(fc, fR, _ang(fc, f_r), _ang(fc, f_l))
    pieces += [_line(f_l, p3)] + end_l
    return [_sub(p0, pieces)]


def _egg_root(egg: dict) -> tuple[float, float]:
    """The end of an egg-shaped pigtail's long axis that is nearest the head's centre (frame units): where it hangs."""
    ex, ey = _turn(egg.get("rot", 0.0))
    c = np.array([egg["cx"], egg["cy"]])
    major = ex * egg["rx"] if egg["rx"] >= egg["ry"] else ey * egg["ry"]
    end = min((c + major, c - major), key=lambda v: float(np.hypot(*v)))
    return float(end[0]), float(end[1])


def head(face: dict, style: dict | None = None) -> dict:
    """A head in the frame's units from a measured face and a style. Returns {"parts": [{"id", "group", "shapes"}] in
    paint order, "crown" (y of the top of the skull or hair), "chin", "top" (y of the highest shape), "half" (the
    widest half-width), "style"}. Groups: back, ears, skull, cheeks, beard, mouth-closed | mouth-half | mouth-open,
    moustache, nose, eye-l, eye-r, glasses, brows, hair, bindi, cap."""
    s = normalise_style(style, face)
    skin, hair_c = s["skin"], s["hair"]
    hk = face.get("hair")
    dome = hk["dome"] if hk else {"cy": -0.27, "r": 0.67}
    crown_hair = dome["cy"] - dome["r"] * s["volume"] - dome["r"] * (s["volume"] - 1.0) if False else dome["cy"] - dome["r"] * (2 * s["volume"] - 1.0)
    skull_top = (dome["cy"] - dome["r"]) + 0.07
    t_cy, b_cy = skull_top + 0.5, face["face"]["cy"]
    skull = _sub((-0.5, b_cy), [_line((-0.5, b_cy), (-0.5, t_cy))] + _arc((0, t_cy), 0.5, math.pi, 2 * math.pi)
                 + [_line((0.5, t_cy), (0.5, b_cy))] + _arc((0, b_cy), 0.5, 0.0, math.pi))
    parts: list[dict] = []

    def add(pid: str, group: str, shapes: list[dict], **extra) -> None:
        if shapes:
            parts.append({"id": pid, "group": group, "shapes": shapes, **extra})

    ear, tails = face.get("ear"), face.get("pigtail")
    ref_hair, ref_skin = (hk or {}).get("fill"), face["skin"]
    tail_c = tinted(hair_c, tails["tint_of_hair"] if tails else (0.83, 0.81, 0.72), ref_hair)
    # ---- behind the head
    if s["top"] == "horseshoe":
        y = (ear["dy"] - ear["r"] if ear else -0.1) - 0.1
        add("hair-sides", "back", [oval(sg * 0.47, y, 0.13 * s["volume"], 0.24, hair_c, rot=sg * 8) for sg in (-1, 1)])
    if "bun" in s["extras"]:
        add("bun", "back", [circ(0, crown_hair - 0.02, 0.2, tail_c)])
    if "side_buns" in s["extras"]:
        add("side-buns", "back", [circ(sg * 0.5, dome["cy"] - 0.45, 0.19, tail_c) for sg in (-1, 1)])
    if "pigtails" in s["extras"] and ear:
        tk = tails or {"dx": 0.65, "dy": 0.33, "r": 0.158, "root": 0.62 * ear["r"]}
        eg = tk.get("egg")
        add("pigtails", "back", [oval(sg * eg["dx"], eg["dy"], eg["rx"], eg["ry"], tail_c, rot=sg * eg["rot"]) if eg else
                                 path([_teardrop((sg * ear["dx"], ear["dy"]), tk["root"], (sg * tk["dx"], tk["dy"]), tk["r"])], tail_c) for sg in (-1, 1)],
            # floppy parts (decision 0040): one per tail, viewer's left then right, each hanging from where it meets the head
            floppy=[{"id": f"pigtail-{side}", "drag": 0.7, "shape": n, "root": _egg_root(oval(sg * eg["dx"], eg["dy"], eg["rx"], eg["ry"], tail_c, rot=sg * eg["rot"]))
                     if eg else (sg * ear["dx"], ear["dy"])} for n, (side, sg) in enumerate((("l", -1), ("r", 1)))])
    if "braid" in s["extras"]:
        x, y, r = (ear["dx"] if ear else 0.48) - 0.02, (ear["dy"] if ear else 0.0) + 0.12, 0.085
        links = []
        for i in range(6):
            links.append(oval(x + 0.012 * i, y + i * 1.25 * r, r * (1.0 - 0.06 * i), 0.8 * r, tail_c if i % 2 else hair_c, rot=18 if i % 2 else -18))
        links.append(path([_teardrop((x + 0.07, y + 6 * 1.25 * r), 0.05, (x + 0.08, y + 7.6 * 1.25 * r), 0.018)], tail_c))
        add("braid", "back", links, floppy=[{"id": "braid", "drag": 0.5, "shape": None, "root": (x, y - 0.8 * r)}])   # top of the first link
    # ---- the head itself
    if ear:
        shade = tinted(skin, ear["tint"], ref_skin)
        add("ears", "ears", [circ(-ear["dx"], ear["dy"], ear["r"], shade if ear["shade_side"] == "left" else skin),
                             circ(ear["dx"], ear["dy"], ear["r"], shade if ear["shade_side"] == "right" else skin)])
    add("skull", "skull", [path([skull], skin)])
    ck = face.get("cheek")
    if ck:
        blush = tinted(skin, ck["tint"], ref_skin)
        add("cheeks", "cheeks", [rrect(sg * ck["dx"], ck["dy"], ck["w"], ck["h"], ck["r"], blush, rot=-sg * ck["rot"], soft=ck.get("soft") or 0.0)
                                 for sg in (-1, 1)])
    fh_c = s["facial_hair_colour"] or hair_c
    mo = face["mouth"]
    if s["facial_hair"] in ("beard", "both"):
        top_y = mo["dy"] - 0.9 * mo["r"]
        a0 = math.asin(max(-1.0, min(1.0, (top_y - b_cy) / 0.52)))
        left_pt, right_pt = np.array([-0.52 * math.cos(a0), top_y]), np.array([0.52 * math.cos(a0), top_y])
        beard = _sub(right_pt, _arc((0, b_cy + 0.03), 0.52, a0, math.pi - a0)
                     + [[left_pt + np.array([0.16, 0.0]), np.array([-0.2, top_y + 0.02]), np.array([0.0, top_y + 0.02])],
                        [np.array([0.2, top_y + 0.02]), right_pt - np.array([0.16, 0.0]), right_pt]])
        add("beard", "beard", [path([beard], fh_c)])
    for state in MOUTHS:
        add(f"mouth-{state}", f"mouth-{state}", _mouth(face, s, state))
    if s["facial_hair"] in ("moustache", "both"):
        y = mo["dy"] - 1.0 * mo["r"] * (0.62 if True else 1) - 0.035
        add("moustache", "moustache", [rrect(sg * 0.085, y, 0.19, 0.062, 0.031, fh_c, rot=sg * 14) for sg in (-1, 1)])
    for n, piece in enumerate(face.get("nose") or []):
        add("nose" if n == 0 else f"nose-{n + 1}", "nose", [path([np.asarray(q) for q in piece["subs"]], tinted(skin, piece["tint"], ref_skin))])
    ey = face["eye"]
    for sg, side in ((-1, "l"), (1, "r")):
        add(f"eye-{side}", f"eye-{side}", [circ(sg * ey["dx"] * s["eye_gap"], 0.0, ey["r"] * s["eye_size"], s["eyes"])])
    if s["glasses"]:
        rim, w = ey["r"] * 1.32, 0.022
        rings = []
        for sg in (-1, 1):
            c = (sg * ey["dx"] * s["eye_gap"], 0.0)
            inner = _oval(c, (rim - w, 0), (0, rim - w))
            rings.append(path([_oval(c, (rim, 0), (0, rim)), inner[::-1]], "#2B2422"))
        rings.append(rrect(0, -0.01, 2 * (ey["dx"] * s["eye_gap"] - rim) + 0.02, w, w / 2, "#2B2422"))
        add("glasses", "glasses", rings)
    bk = face.get("brow")
    if bk:
        b_fill = bk["fill"] if s.get("own") else tinted(hair_c, bk["tint_of_hair"] or (0.88, 0.86, 0.66), ref_hair)
        left = [np.asarray(q, dtype=np.float64) for q in bk["subs"]]
        mid = np.vstack(left).mean(axis=0)
        ex, ey_ = _turn(s["brow_tilt"])
        left = [np.column_stack([(q - mid) @ np.array([ex[0], ey_[0]]), (q - mid) @ np.array([ex[1], ey_[1]])]) + mid + np.array([0.0, -s["brow_lift"]]) for q in left]
        right = mirrored(path(left, b_fill))
        if s.get("own") and bk.get("subs_r") and not s["brow_tilt"] and not s["brow_lift"]:
            right = path([np.asarray(q, dtype=np.float64) for q in bk["subs_r"]], b_fill)
        add("brows", "brows", [path(left, b_fill), right])
    if s["top"] == "dome" and hk:
        add("hair", "hair", [path(_hair_top(face, s), hair_c)])
    if s["bindi"]:
        add("bindi", "bindi", [circ(0, -0.105, 0.022, s["bindi"])])
    if s["cap"]:
        R, cy = dome["r"] * 1.02, dome["cy"]
        y_cut = cy - 0.42 * R
        a = math.asin((y_cut - cy) / R)
        cap = _sub((-R * math.cos(a), y_cut), _arc((0, cy), R, math.pi - a, 2 * math.pi + a) + [_line((R * math.cos(a), y_cut), (-R * math.cos(a), y_cut))])
        add("cap", "cap", [path([cap], s["cap"]), rrect(0.1, y_cut + 0.02, 1.25, 0.075, 0.037, tinted(s["cap"], (0.8, 0.8, 0.8)))])
    every = np.vstack([q for p in parts if not p["group"].startswith("mouth-") or p["group"] == "mouth-open" for sh in p["shapes"] for q in subs_of(sh)])
    hairs = [q for p in parts if p["group"] in ("hair", "skull") for sh in p["shapes"] for q in subs_of(sh)]
    return {"parts": parts, "crown": float(min(sp.flatten(q, 6)[:, 1].min() for q in hairs)), "chin": b_cy + 0.5, "top": float(every[:, 1].min()),
            "half": float(np.abs(every[:, 0]).max()), "style": s}


# ================================================================== proof: the artist's own character, rebuilt
_LABEL = {"back": "pigtails", "ears": "head", "skull": "head", "cheeks": "cheeks", "mouth-open": "mouth", "nose": "nose", "eye-l": "eyes",
          "eye-r": "eyes", "brows": "brows", "hair": "hair"}


def _clean_group(e: dict, face_id: int, order: dict) -> str | None:
    kind = e["kind_of_part"]
    if kind == "skin":
        return "head" if id(e) == face_id or e["role"] != "base" else "cheeks"
    if kind == "hair":
        return "hair" if order[id(e)] > order[face_id] else "pigtails"
    return {"ears": "head", "eyes": "eyes", "brows": "brows", "mouth": "mouth", "nose": "nose"}.get(kind, "other")


def reconstruct(kit: dict, look_dir, subject: str | None = None, *, scale: float = 0.5) -> dict:
    """Rebuild a measured character from her own numbers and compare with her clean redraw, part by part: what each
    part shows in the finished picture (after everything painted over it), intersection over union. Returns
    {"subject", "overlap": {group: 0..1}, "ok" (every group of GROUPS at least OVERLAP_MIN), "shapes" (the rebuilt
    head in picture pixels, paint order)}."""
    sid = subject or kit["base"]
    face = kit["faces"][sid]
    clean = clean_subject(Path(look_dir) / "trace" / sid)
    w, h = clean["size"]
    size = (int(w * scale), int(h * scale))
    names = ["head", "eyes", "brows", "cheeks", "mouth", "hair", "nose", "pigtails", "other"]
    skin = [e for e in _rows(clean, "skin") if e["shape"]["kind"] == "path"]
    face_e = max(skin, key=lambda e: e["area"])
    order = {id(e): i for i, e in enumerate(clean["shapes"])}
    theirs = np.zeros((size[1], size[0]), np.uint8)
    for e in clean["shapes"]:
        g = _clean_group(e, id(face_e), order)
        im = Image.new("L", size, 0)
        for q in _fit_polys(e["shape"])[:1]:
            ImageDraw.Draw(im).polygon([tuple(v) for v in q * scale], fill=255)
        theirs[np.asarray(im) > 127] = names.index(g) + 1
    built = head(face, own_style(face))
    k, dx, dy = face["unit_px"] * scale, face["axis_px"] * scale, face["eye_line_px"] * scale
    ours = np.zeros_like(theirs)
    shapes = []
    for p in built["parts"]:
        g = _LABEL.get(p["group"])
        if g is None:
            continue
        ours[_mask(p["shapes"], size, k, dx, dy)] = names.index(g) + 1
        shapes += [dict(moved(sh, face["unit_px"], face["axis_px"], face["eye_line_px"]), part=p["id"]) for sh in p["shapes"]]
    overlap = {}
    for n, g in enumerate(names[:-1], 1):
        a, b = theirs == n, ours == n
        if a.any() or b.any():
            overlap[g] = round(float((a & b).sum()) / max(float((a | b).sum()), 1.0), 4)
    return {"subject": sid, "overlap": overlap, "ok": all(overlap.get(g, 0.0) >= OVERLAP_MIN for g in GROUPS), "shapes": shapes,
            "theirs": theirs, "ours": ours}


# ================================================================== the kit of a look
def build_kit(look_dir, *, force: bool = False) -> dict:
    """The look's kit: every character of the look whose head this maker can rebuild, measured (see `measure_face`),
    with the look's body numbers. Read from <look_dir>/trace/kit.json when it is there. Returns {"look", "base" (the
    face new characters are built on), "faces": {subject: face}, "skipped": {subject: why}, "tones", "made_by"}."""
    look_dir = Path(look_dir)
    dest = look_dir / "trace" / KIT_FILE
    if dest.is_file() and not force:
        return json.loads(dest.read_text(encoding="utf-8"))
    subjects = json.loads((look_dir / "trace" / "subjects.json").read_text(encoding="utf-8"))
    faces, skipped = {}, {}
    for s in subjects:
        folder = look_dir / "trace" / s["id"]
        if s.get("kind") != "character" or not (folder / "model.json").is_file():
            continue
        try:
            faces[s["id"]] = measure_face(clean_subject(folder))
        except KitError as e:
            skipped[s["id"]] = str(e)
        except Exception as e:  # noqa: BLE001 - one subject that cannot be redrawn must not cost the look its kit
            skipped[s["id"]] = f"could not be redrawn: {e}"[:200]
    if not faces:
        raise KitError("no character of this look has a head this maker can rebuild: " + "; ".join(f"{k}: {v}" for k, v in skipped.items()))
    whole = [k for k, f in faces.items() if all(key in f for key in ("ear", "cheek", "brow", "nose", "hair"))]
    base = (whole or list(faces))[0]
    f = faces[base]
    tones = {"skin_shade": (f.get("ear") or {}).get("tint"), "blush": (f.get("cheek") or {}).get("tint"),
             "hair_shade": (f.get("pigtail") or {}).get("tint_of_hair"), "brow": (f.get("brow") or {}).get("tint_of_hair"),
             "shade_side": (f.get("ear") or {}).get("shade_side"), "soft_blush": bool((f.get("cheek") or {}).get("soft"))}
    kit = {"look": look_dir.name, "base": base, "faces": faces, "skipped": skipped, "tones": tones, "made_by": "reelgen/looktrace/kit.py"}
    dest.write_text(json.dumps(kit, indent=1), encoding="utf-8")
    return kit


# ================================================================== the whole figure, in the cast contract
COLLARS = ("none", "round", "v")
DEFAULT_OUTFIT = {"top": {"colour": "#C2764C", "length": "hip", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""},
                  "bottom": {"kind": "trousers", "colour": "#3F3A52"}, "shoes": {"colour": "#2B2422"}, "keep": [],
                  "collar": {"style": "none", "colour": ""}}


def normalise_outfit(outfit: dict | None) -> dict:
    o = body.normalise_outfit(outfit, DEFAULT_OUTFIT)
    c = (outfit or {}).get("collar") if isinstance((outfit or {}).get("collar"), dict) else {}
    o["collar"] = {"style": c.get("style") if c.get("style") in COLLARS else "none",
                   "colour": c["colour"].strip().upper() if body._is_hex(c.get("colour")) else ""}
    o.pop("keep", None)
    return o


def _g(gid: str | None, inner: str, **attrs) -> str:
    if not inner:
        return ""
    a = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items() if v is not None)
    return f'<g id="{gid}"{a}>{inner}</g>' if gid else inner


def _paths(shapes) -> str:
    return "".join(f'<path d="{adapt._d(s["subs"], 1)}" fill="{s["fill"]}"/>' for s in shapes)


def figure(face: dict, style: dict | None, spec: dict | None, outfit: dict | None = None, *, age: float = 30.0, body_width: float = 1.0,
           limb_length: float = 1.0, arm_extra: float = 0.0, shoulders: float = 1.0, paper: str = "#EDE6DA") -> dict:
    """A full standing character: a head from `head`, on a body of rounded rectangles, pills and circles, with the
    groups, pivots and limb tubes the cast contract and the rig converter want (see body.py). Returns {"svg",
    "layout", "outfit", "style", "notes", "colours", "face_box" (the features' box on the canvas)}."""
    spec, outfit = body.normalise_spec(spec), normalise_outfit(outfit)
    hd = head(face, style)
    s, notes = hd["style"], []
    skin = adapt._rgb(s["skin"])
    bw, ll = min(max(float(body_width), 0.75), 1.35), min(max(float(limb_length), 0.8), 1.25)
    share = body._by_age(spec["head_share"], age)
    hh, extra = hd["chin"] - hd["crown"], hd["crown"] - hd["top"]
    k = min((GY - body.TOP) / (extra + hh / share), (adapt.CANVAS[0] / 2 - body.SIDE) / max(hd["half"], 0.5))
    unit, full = k * math.sqrt(hh), k * hh / share
    chin_y = GY - full * (1 - share)
    ox, oy = X0, chin_y - k * hd["chin"]                          # frame -> canvas

    def lay(narrow: float) -> dict:
        neck_len = spec["neck"]["length"] * unit
        sh_y = chin_y + neck_len if neck_len >= 0.03 * unit else chin_y - 0.07 * unit
        below = GY - sh_y
        leg_len = min(max((1 - spec["torso_length"]) * below * ll, 0.36 * below), 0.7 * below)
        hip_y = GY - leg_len
        arm_w, leg_w = spec["arm"]["width"] * unit * math.sqrt(bw), spec["leg"]["width"] * unit * math.sqrt(bw)
        gap = spec["leg"]["gap"] * unit
        a = 0.5 * body._by_age(spec["shoulders"], age) * unit * bw * narrow
        b = max(0.5 * body._by_age(spec["hips"], age) * unit * bw * min(1.0, 0.5 + 0.5 * narrow), leg_w + gap / 2 + 2)
        a = max(a, 0.6 * arm_w + 0.3 * spec["neck"]["width"] * unit)
        hand_w = min(spec["hand"]["size"] * unit, body.HAND_MAX)
        s_y, s_dx = sh_y + 0.5 * arm_w, a - 0.35 * arm_w
        angle = min(max(spec["arm"]["angle"], math.degrees(math.atan2(b - s_dx + 0.4 * arm_w, max(hip_y - s_y, 1.0)))), 24.0)
        return {"sh_y": sh_y, "hip_y": hip_y, "leg_len": leg_len, "arm_w": arm_w, "leg_w": leg_w, "gap": gap, "a": a, "b": b, "hand_w": hand_w,
                "shoe_h": min(spec["shoe"]["height"] * unit, 0.22 * leg_len), "shoe_len": max(spec["shoe"]["length"] * unit, 1.5 * leg_w * spec["leg"]["taper"] + 4),
                "s_y": s_y, "s_dx": s_dx, "angle": angle, "neck": neck_len >= 0.03 * unit}

    L = lay(shoulders)
    span = (L["hip_y"] - L["s_y"]) + 0.1 * L["leg_len"] + 0.55 * L["hand_w"]
    if L["s_dx"] > body.REACH_ACROSS * span:
        want = (body.REACH_ACROSS * span + 0.35 * L["arm_w"]) / L["a"]
        notes.append(f"the shoulders are drawn {2 * L['a'] * want:.0f} units wide, not {2 * L['a']:.0f}: one hand must reach the other across the chest")
        L = lay(shoulders * want)
    ear = face.get("ear")
    eye_y = oy
    ear_half = 0.86 * k * max((ear["dx"] + ear["r"]) if ear else 0.6, 0.6)
    reach = 1.05 * math.hypot(max(ear_half - L["s_dx"], 0.0), L["s_y"] - (eye_y + 6))
    natural = (L["hip_y"] - L["s_y"]) + 0.1 * L["leg_len"]
    palm = 0.5 * L["hand_w"]
    arm_len = max(natural * math.sqrt(ll), reach - palm, 64.0) + arm_extra
    arm_len = min(arm_len, (GY - 0.45 * L["shoe_h"] - 2 * palm - L["s_y"]) / math.cos(math.radians(L["angle"])))
    if arm_len - natural > 0.12 * natural:
        notes.append(f"the arms hang {arm_len - natural:.0f} units lower than the look would draw them, so that the hands reach the head")
    if L["s_dx"] + (arm_len + 2 * palm) * math.sin(math.radians(L["angle"])) + palm > adapt.CANVAS[0] / 2 - 6:
        raise KitError("the arms do not fit the canvas")

    # ---- colours: the outfit's, each with the look's shade (so much darker, on the look's shade side)
    strength = spec["shade"]["strength"]
    side = 0 if spec["shade"]["side"] == "none" or strength < 0.02 else (1 if spec["shade"]["side"] == "right" else -1)

    def dark(c: str, f: float = 1.0) -> str:
        return body._hex(adapt._rgb(c) * (1 - f * strength))
    top_c = outfit["top"]["colour"]
    sleeve_c = outfit["top"]["sleeve_colour"] or dark(top_c, 0.6)
    skin_c = body._hex(np.minimum(skin, 251.0))                   # the rig takes a hand at full brightness for a glove
    kind, length, sleeves = outfit["bottom"]["kind"], outfit["top"]["length"], outfit["top"]["sleeves"]
    if kind == "none" and length in ("waist", "hip"):
        kind = "shorts"
    bottom_c, shoe_c = outfit["bottom"]["colour"], outfit["shoes"]["colour"]
    leg_c = bottom_c if kind == "trousers" else skin_c
    a, b, hip_y, sh_y, leg_w, arm_w = L["a"], L["b"], L["hip_y"], L["sh_y"], L["leg_w"], L["arm_w"]
    f1 = adapt._fmt

    # ---- legs: a tube from the hip, a shoe as half an oval with a darker sole
    legs, pivots = "", {"body": [X0, GY]}
    tube_len = L["leg_len"] - 0.45 * L["shoe_h"]
    ankle_u = (L["leg_len"] - L["shoe_h"]) / tube_len
    for sd, sg in (("l", -1), ("r", 1)):
        hx = X0 + sg * (L["gap"] / 2 + leg_w / 2)
        runs = [(0.0, 1.0, leg_c)] if kind != "shorts" else [(0.0, 0.38 * ankle_u, bottom_c), (0.38 * ankle_u, 1.0, skin_c)]
        tube = body._tube((hx, hip_y), np.array([0.0, 1.0]), tube_len, leg_w, leg_w * spec["leg"]["taper"], runs)
        sx, sl, shh = hx + sg * 0.16 * L["shoe_len"], L["shoe_len"], L["shoe_h"]
        shoe = _sub((sx - sl / 2, GY), [_quarter((sx, GY), (-sl / 2, 0), (0, -shh)), _quarter((sx, GY), (0, -shh), (sl / 2, 0)),
                                        _line((sx + sl / 2, GY), (sx - sl / 2, GY))])
        sole = rrect(sx, GY - 0.11 * shh, sl, 0.22 * shh, 0.1 * shh, dark(shoe_c, 1.4))
        legs += _g(f"leg-{sd}", _paths(tube) + _g(f"shoe-{sd}", _paths([body._shape(shoe, shoe_c)]) + shape_svg(sole)),
                   data_pivot=adapt._xy((hx, hip_y)), data_ankle=adapt._xy((hx, GY - shh)))
        pivots[f"leg-{sd}"] = [round(hx, 1), round(hip_y, 1)]

    # ---- torso: what is worn below, the top as a rounded block, its darker panel, a collar
    waist_y = L["s_y"] + 0.66 * (hip_y - L["s_y"])
    hem_y = {"waist": waist_y + 3, "hip": hip_y + max(0.05 * L["leg_len"], 0.3 * leg_w + 3), "thigh": hip_y + 0.28 * L["leg_len"],
             "knee": hip_y + 0.5 * L["leg_len"], "ankle": GY - L["shoe_h"] - 0.06 * L["leg_len"]}[length]
    rt = spec["torso_round"] * min(a, 0.9 * arm_w) + 2
    at_waist = a + (b - a) * (waist_y - sh_y) / max(hip_y - sh_y, 1.0)

    def block(x_in: float | None) -> np.ndarray:
        """The top's outline; with x_in, only its part beyond that share of the half-width on the shade side."""
        if hem_y <= hip_y + 1:
            bh = a + (b - a) * (hem_y - sh_y) / max(hip_y - sh_y, 1.0)
            pts, rad = [(-a, sh_y), (a, sh_y), (bh, hem_y), (-bh, hem_y)], [rt, rt, 0.45 * rt + 3, 0.45 * rt + 3]
        else:
            fl = b * (1 + 0.12 * (hem_y - hip_y) / max(L["leg_len"], 1.0))
            pts, rad = [(-a, sh_y), (a, sh_y), (b, hip_y), (fl, hem_y), (-fl, hem_y), (-b, hip_y)], [rt, rt, 0.6 * b, 0.4 * rt + 3, 0.4 * rt + 3, 0.6 * b]
        if x_in is not None:                                      # the right-hand strip, mirrored afterwards for a left-hand one
            right = [(x, y) for x, y in pts if x > 0]
            keep_r = [r for (x, y), r in zip(pts, rad) if x > 0]
            pts = [(x_in * a, sh_y)] + right + [(x_in * a, hem_y)]
            rad = [0.0] + keep_r + [0.0]
        return _rounded([(X0 + x, y) for x, y in pts], rad)

    torso = ""
    if L["neck"]:
        nw = 0.5 * spec["neck"]["width"] * unit
        torso += _g("neck", shape_svg(rrect(X0, (chin_y - 0.15 * k + sh_y + 0.08 * unit) / 2, 2 * nw, sh_y + 0.08 * unit - (chin_y - 0.15 * k), 4, dark(skin_c, 0.7))))
    if kind in ("trousers", "shorts"):
        low = hip_y + 0.3 * leg_w
        torso += _g("bottom", _paths([body._shape(_rounded([(X0 - at_waist, waist_y - 4), (X0 + at_waist, waist_y - 4), (X0 + b, low), (X0 - b, low)],
                                                           [0, 0, 0.45 * leg_w, 0.45 * leg_w]), bottom_c)]))
    elif kind == "skirt":
        low = max(hip_y + 0.42 * L["leg_len"], hem_y + 0.12 * L["leg_len"])
        torso += _g("bottom", _paths([body._shape(_rounded([(X0 - at_waist, waist_y - 4), (X0 + at_waist, waist_y - 4), (X0 + 1.25 * b, low),
                                                            (X0 - 1.25 * b, low)], [0, 0, 6, 6]), bottom_c)]))
    panel = ""
    if side:
        strip = block(0.42)
        if side < 0:
            strip = np.column_stack([2 * X0 - strip[::-1, 0], strip[::-1, 1]])
        panel = _paths([body._shape(strip, dark(top_c))])
    torso += _g("top", _paths([body._shape(block(None), top_c)]) + panel)
    col = outfit["collar"]
    if col["style"] == "round":
        torso += _g("collar", shape_svg(oval(X0, sh_y + 0.02 * unit, min(0.62 * a, 0.5 * unit), 0.2 * unit, col["colour"] or dark(top_c, 1.6))))
    elif col["style"] == "v":
        v = _rounded([(X0 - 0.3 * a, sh_y - 1), (X0 + 0.3 * a, sh_y - 1), (X0, sh_y + 0.26 * unit)], [0, 0, 5])
        torso += _g("collar", _paths([body._shape(v, col["colour"] or dark(skin_c, 0.7))]))

    # ---- arms: a tube in stretches (sleeve, cuff, skin), a round hand with a darker thumb
    arms, hands = "", {}
    for sd, sg in (("l", -1), ("r", 1)):
        ang = math.radians(L["angle"])
        d = np.array([sg * math.sin(ang), math.cos(ang)])
        n = np.array([d[1], -d[0]])
        n = n if n[0] * sg < 0 else -n
        s0 = np.array([X0 + sg * L["s_dx"], L["s_y"]])
        if sleeves == "long":
            cuff = outfit["top"]["cuff_colour"]
            runs = [(0.0, 0.88, sleeve_c), (0.88, 1.0, cuff)] if cuff else [(0.0, 1.0, sleeve_c)]
        else:
            runs = [(0.0, 0.5, sleeve_c), (0.5, 1.0, skin_c)] if sleeves == "short" else [(0.0, 1.0, skin_c)]
        whole = arm_len + 0.5 * palm
        tube = body._tube(s0, d, whole, arm_w, arm_w * spec["arm"]["taper"], [(u0 * arm_len / whole, 1.0 if u1 >= 1 else u1 * arm_len / whole, c) for u0, u1, c in runs])
        pp = s0 + d * (arm_len + palm)
        thumb = pp + n * 0.8 * palm - d * 0.15 * palm
        hand = shape_svg(circ(pp[0], pp[1], palm, skin_c)) + shape_svg(circ(thumb[0], thumb[1], 0.36 * palm, dark(skin_c, 0.5)))
        arms += _g(f"arm-{sd}", _paths(tube) + _g(f"mitt-{sd}", hand), data_pivot=adapt._xy(s0), data_hand=adapt._xy(pp))
        pivots[f"arm-{sd}"] = [round(float(s0[0]), 1), round(float(s0[1]), 1)]
        hands[sd] = [round(float(pp[0]), 1), round(float(pp[1]), 1)]

    # ---- head: the kit's groups inside the cast's #head and #face
    def draw_part(p) -> str:
        pid = p["id"] if p["group"] not in ("eye-l", "eye-r", "brows") and not p["group"].startswith("mouth-") else None
        if not p.get("floppy"):
            return _g(pid, "".join(shape_svg(moved(sh, k, ox, oy)) for sh in p["shapes"]))
        # floppy parts (braid, each pigtail) are groups of their own that the kit swings from their root (decision 0040)
        out = ""
        for f in p["floppy"]:
            shapes = p["shapes"] if f["shape"] is None else [p["shapes"][f["shape"]]]
            rx_, ry_ = f["root"][0] * k + ox, f["root"][1] * k + oy
            out += _g(f["id"], "".join(shape_svg(moved(sh, k, ox, oy)) for sh in shapes),
                      data_drag=f["drag"], data_pivot=f"{f1(rx_, 1)} {f1(ry_, 1)}")
        return out

    def draw(groups) -> str:
        return "".join(draw_part(p) for p in hd["parts"] if p["group"] in groups)

    def one(group: str, **attrs) -> str:
        inner = "".join(shape_svg(moved(sh, k, ox, oy)) for p in hd["parts"] if p["group"] == group for sh in p["shapes"])
        return _g(group, inner, **attrs)
    face_g = (draw(("cheeks", "beard")) + one("mouth-closed") + one("mouth-half", opacity="0") + one("mouth-open", opacity="0") + draw(("moustache", "nose"))
              + _g("eyes", one("eye-l") + one("eye-r")) + draw(("glasses",)) + one("brows") + draw(("bindi",)))
    pivot_head = (X0, chin_y - (0.1 if L["neck"] else 0.04) * k)
    head_g = _g("head", draw(("back", "ears", "skull")) + _g("face", face_g) + draw(("hair", "cap")), data_pivot=adapt._xy(pivot_head))
    pivots["head"] = [round(pivot_head[0], 1), round(pivot_head[1], 1)]
    pap = adapt._rgb(paper) if body._is_hex(paper) else np.array([237.0, 230.0, 218.0])
    ground = body._hex(pap * 0.82 if adapt._lum(pap) > 60 else adapt._relit(pap, adapt._lum(pap) + 34))
    feet = L["gap"] / 2 + leg_w / 2 + 0.66 * L["shoe_len"]
    shadow = f'<ellipse cx="{X0}" cy="{GY}" rx="{f1(max(feet, a) + 0.12 * unit, 1)}" ry="{f1(min(max(0.04 * unit, 7), 16), 1)}" fill="{ground}"/>'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {adapt.CANVAS[0]} {adapt.CANVAS[1]}">'
           + _g("body", shadow + legs + _g("torso", torso) + arms + head_g, data_pivot=f"{X0} {GY}") + "</svg>")
    layout = {"scale": round(k, 4), "unit": round(unit, 2), "head_share": share, "height": round(full + k * extra, 1), "chin_y": round(chin_y, 1),
              "shoulder_half": round(a, 1), "s_dx": round(L["s_dx"], 1), "arm_len": round(arm_len, 1), "arm_natural": round(natural, 1),
              "hip_y": round(hip_y, 1), "pivots": pivots, "hands": hands, "age": age}
    return {"svg": svg, "layout": layout, "outfit": outfit, "style": s, "notes": notes, "bytes": len(svg.encode("utf-8")),
            "colours": {"sleeve": sleeve_c if sleeves != "none" else skin_c, "hand": skin_c, "leg": leg_c, "shoe": shoe_c, "top": top_c},
            "face_box": [round(ox - 0.44 * k, 1), round(oy - 0.3 * k, 1), round(0.88 * k, 1), round(0.7 * k, 1)]}


def build(face: dict, recipe: dict, spec: dict | None, cfg: dict | None = None, *, brief: dict | None = None, paper: str = "#EDE6DA",
          browser: bool = True, tries: int = 3) -> dict:
    """`figure` for a recipe plus every check a cast drawing must pass (body.check_figure: the kit's validator and
    acting, the Cast geometry check, rig_convert and its poses). When a rig pose cannot reach, the shoulders are drawn
    narrower or the arms longer and it is checked again. Returns figure's dict plus {"problems", "rig", "rest_diff",
    "checks_notes", "tries"}."""
    r = normalise_recipe(recipe, face)
    age = body._age(brief) if brief else float(r.get("age") or 30.0)
    extra, narrow, fig, res, n = 0.0, 1.0, None, None, 0
    for n in range(max(1, tries)):
        fig = figure(face, r, spec, r["outfit"], age=age, body_width=r["build"]["body_width"], limb_length=r["build"]["limb_length"],
                     arm_extra=extra, shoulders=narrow, paper=paper)
        res = body.check_figure(fig["svg"], cfg, colours=fig["colours"], cid=str((brief or {}).get("id") or "character"), browser=browser)
        missed = [p for p in res["problems"] if p.startswith("rig: pose ") and "units from its target" in p]
        if not missed or res["reach"] <= 3.0 or n == tries - 1:
            break
        if any(p.startswith("rig: pose count") for p in missed):
            narrow *= max(0.8, 1 - (res["reach"] + 6.0) / max(2 * fig["layout"]["s_dx"], 1.0))
        else:
            extra += res["reach"] + 6.0
    return {**fig, "problems": res["problems"], "rig": res["rig"], "rest_diff": res["rest_diff"], "checks_notes": res["notes"], "tries": n + 1,
            "recipe": r}


# ================================================================== recipes: Claude chooses names and numbers
def normalise_recipe(recipe: dict | None, face: dict) -> dict:
    """A recipe with every key present: the head style (`normalise_style`), an outfit and a build."""
    r = recipe if isinstance(recipe, dict) else {}
    out = normalise_style(r, face)
    out["id"], out["idea"] = str(r.get("id") or "a"), str(r.get("idea") or "")
    out["outfit"] = normalise_outfit(r.get("outfit"))
    b = r.get("build") if isinstance(r.get("build"), dict) else {}
    out["build"] = {"body_width": body._clamp(b.get("body_width"), 0.8, 1.3, 1.0), "limb_length": body._clamp(b.get("limb_length"), 0.85, 1.15, 1.0)}
    return out


def recipe_problems(recipe: dict) -> list[str]:
    """What a recipe as Claude wrote it gets wrong, in words Claude can act on."""
    probs = []
    for key in ("skin", "hair", "eyes"):
        if not body._is_hex(recipe.get(key)):
            probs.append(f"{key} must be a colour like #A1B2C3")
    for key in ("facial_hair_colour", "bindi", "cap"):
        if recipe.get(key) not in (None, "") and not body._is_hex(recipe.get(key)):
            probs.append(f'{key} must be a colour like #A1B2C3 or ""')
    for key, allowed in (("top", TOPS), ("fringe", FRINGES), ("sides", SIDES), ("facial_hair", FACIAL)):
        if recipe.get(key) not in allowed:
            probs.append(f"{key} must be one of " + ", ".join(allowed))
    for e in recipe.get("extras") or []:
        if e not in EXTRAS:
            probs.append(f'extras: "{e}" is not one of ' + ", ".join(EXTRAS))
    for key, (lo, hi) in LIMITS.items():
        v = recipe.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            probs.append(f"{key} must be a number from {lo:g} to {hi:g}")
    if body._is_hex(recipe.get("skin")) and body._is_hex(recipe.get("hair")) and recipe.get("top") != "bald" \
            and np.linalg.norm(adapt._rgb(recipe["skin"]) - adapt._rgb(recipe["hair"])) < 60:
        probs.append("hair and skin are nearly the same colour: with flat shapes the hair would not read")
    if body._is_hex(recipe.get("skin")) and body._is_hex(recipe.get("eyes")) and np.linalg.norm(adapt._rgb(recipe["skin"]) - adapt._rgb(recipe["eyes"])) < 70:
        probs.append("eyes and skin are nearly the same colour")
    o = recipe.get("outfit") if isinstance(recipe.get("outfit"), dict) else {}
    probs += [p for p in body.outfit_problems({**o, "keep": []}, [])]
    c = o.get("collar") if isinstance(o.get("collar"), dict) else {}
    if c.get("style") not in COLLARS:
        probs.append("outfit.collar.style must be one of " + ", ".join(COLLARS))
    return probs


_S, _N, _B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
RECIPE_SCHEMA = adapt._obj({
    "id": _S, "idea": _S, "skin": _S, "hair": _S, "eyes": _S,
    "top": {"type": "string", "enum": list(TOPS)}, "fringe": {"type": "string", "enum": list(FRINGES)}, "notch_at": _N,
    "sides": {"type": "string", "enum": list(SIDES)}, "volume": _N, "extras": {"type": "array", "items": {"type": "string", "enum": list(EXTRAS)}},
    "eye_size": _N, "eye_gap": _N, "brow_tilt": _N, "brow_lift": _N, "mouth_size": _N,
    "facial_hair": {"type": "string", "enum": list(FACIAL)}, "facial_hair_colour": _S, "glasses": _B, "bindi": _S, "cap": _S,
    "outfit": adapt._obj({
        "top": adapt._obj({"colour": _S, "length": {"type": "string", "enum": list(body.LENGTHS)}, "sleeves": {"type": "string", "enum": list(body.SLEEVES)},
                           "sleeve_colour": _S, "cuff_colour": _S}),
        "bottom": adapt._obj({"kind": {"type": "string", "enum": list(body.BOTTOMS)}, "colour": _S}), "shoes": adapt._obj({"colour": _S}),
        "collar": adapt._obj({"style": {"type": "string", "enum": list(COLLARS)}, "colour": _S})}),
    "build": adapt._obj({"body_width": _N, "limb_length": _N})})
RECIPES_SCHEMA = adapt._obj({"recipes": {"type": "array", "items": RECIPE_SCHEMA}})


def write_recipes(brief: dict, kit: dict, *, llm, model: str, n: int = 3) -> list[dict]:
    """Ask Claude for `n` different recipes (names and numbers only) for the character of `brief` in this look."""
    face = kit["faces"][kit["base"]]

    def validate(data) -> None:
        recs = data.get("recipes") if isinstance(data, dict) else None
        if not isinstance(recs, list) or len(recs) < n:
            raise ValueError(f"return {n} recipes")
        ids = [str(r.get("id")) for r in recs]
        bad = ["give every recipe its own id"] if len(set(ids)) != len(ids) else []
        for r in recs:
            bad += [f'recipe "{r.get("id")}": {p}' for p in recipe_problems(r)]
        if bad:
            raise ValueError("\n".join(bad[:14]))

    measured = {"skin": face["skin"], "hair": (face.get("hair") or {}).get("fill"), "eyes": face["eye"]["fill"],
                "has": [key for key in ("ear", "cheek", "brow", "nose", "hair", "pigtail") if key in face]}
    data = llm.ask(PROMPT, {"n": n, "brief": json.dumps(brief, ensure_ascii=False, indent=1), "measured": json.dumps(measured),
                            "limits": "\n".join(f"- `{k}`: {lo:g} to {hi:g}" for k, (lo, hi) in LIMITS.items()),
                            "tones": json.dumps(kit.get("tones") or {})},
                   schema=RECIPES_SCHEMA, model=model, effort=EFFORT, max_tokens=8000, validate=validate, retries=1)
    return [normalise_recipe(r, face) for r in data["recipes"][:n]]


# ================================================================== pictures and the one call
FACE_BOX = (-0.44, -0.3, 0.88, 0.7)                             # the features' box in the head's frame: x, y, width, height
GESTURES = ("explain_r", "shrug", "phone_r")


def artist_face(kit: dict, look_dir, dest, *, height: int = 420) -> Path | None:
    """The artist's own character (her clean redraw), cut to the features' box: what every new face is held against."""
    from reelgen.looktrace import redraw
    from reelgen.looktrace.render import svg_to_png
    face = kit["faces"][kit["base"]]
    clean = clean_subject(Path(look_dir) / "trace" / kit["base"])
    W = face["unit_px"]
    box = (face["axis_px"] + FACE_BOX[0] * W, face["eye_line_px"] + FACE_BOX[1] * W, FACE_BOX[2] * W, FACE_BOX[3] * W)
    svg = re.sub(r'viewBox="[^"]*"', f'viewBox="{box[0]:.1f} {box[1]:.1f} {box[2]:.1f} {box[3]:.1f}"', redraw.clean_svg(clean), count=1)
    svg = re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*"', r"\1", re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*"', r"\1", svg, count=1), count=1)
    return svg_to_png(svg, dest, int(height * FACE_BOX[2] / FACE_BOX[3]), height, background=clean.get("paper") or "#FFFFFF")


def rows_picture(rows: list[dict], dest, *, artist: Path | None = None, height: int = 400, title: str = "") -> Path:
    """One row per candidate: the artist's own face, the candidate's face at the same zoom, the full figure, three
    gestures of its rig. rows: [{"name", "svg", "face_box", "rig" (or None), "paper"?, "note"?}]."""
    from reelgen.looktrace.render import svg_to_png
    dest = Path(dest)
    gap, label, headroom = 10, 30, 44 if title else 0
    fw, tw, pw = int(height * FACE_BOX[2] / FACE_BOX[3]), int(height * 2 / 3), int(height * (adapt.CANVAS[0] + 220) / adapt.CANVAS[1])
    strips = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, row in enumerate(rows):
            inner = body._inner(row["svg"])
            tiles = [(inner, fw, tuple(row["face_box"]), "its face, same zoom"), (inner, tw, (0, 0, *adapt.CANVAS), "full figure")]
            if row.get("rig"):
                try:
                    marks = body.pose_markup(row["rig"], GESTURES)
                    tiles += [(marks[g], pw, (-110, 0, adapt.CANVAS[0] + 220, adapt.CANVAS[1]), g) for g in GESTURES if g in marks]
                except body.BodyError:
                    pass
            w = sum(t[1] for t in tiles) + gap * (len(tiles) - 1)
            sheet, x = "", 0
            for i, (markup, wid, view, _) in enumerate(tiles):
                sheet += body._tile(markup, x, 0, wid, height, f"k{n}t{i}", view)
                x += wid + gap
            png = svg_to_png(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {w} {height}">{sheet}</svg>',
                             Path(tmp) / f"r{n}.png", w, height, background=row.get("paper") or "#EDE6DA")
            strips.append((Image.open(png).convert("RGB").copy(), [(t[1], t[3]) for t in tiles]))
    art = Image.open(artist).convert("RGB") if artist and Path(artist).is_file() else None
    aw = int(art.width * height / art.height) if art else 0
    out = Image.new("RGB", (gap + aw + gap + max(s[0].width for s in strips) + gap, headroom + len(rows) * (height + label + 34 + gap) + gap), (255, 255, 255))
    d = ImageDraw.Draw(out)
    big, small = adapt._font(22), adapt._font(17)
    if title:
        d.text((gap, 10), title, fill=(26, 23, 20), font=big)
    y = headroom + gap
    for row, (strip, tiles) in zip(rows, strips):
        name = str(row.get("name") or "")
        d.text((gap, y), name, fill=(26, 23, 20), font=big)
        if row.get("note"):
            d.text((gap + int(d.textlength(name, font=big)) + 18, y + 4), str(row["note"])[:170], fill=(110, 104, 98), font=small)
        y += label
        if art:
            out.paste(art.resize((aw, height), Image.LANCZOS), (gap, y))
            d.text((gap, y + height + 4), "the artist's own face (clean)", fill=(110, 104, 98), font=small)
        out.paste(strip, (gap + aw + gap, y))
        x = gap + aw + gap
        for wid, what in tiles:
            d.text((x + 2, y + height + 4), what, fill=(110, 104, 98), font=small)
            x += wid + gap
        y += height + 34 + gap
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.save(dest)
    return dest


def make_character(brief: dict, look_dir, *, llm, model: str, cfg: dict | None = None, n: int = 3, recipes: list[dict] | None = None,
                   dest=None, browser: bool = True) -> dict:
    """A brief and a look in, `n` full standing rigged candidates out, every shape a clean primitive or a few-point
    curve built from the look's kit. Claude writes the recipes (one call; `recipes` skips it).

    Returns {"candidates": [{"id", "svg", "rig" (None when a check failed), "problems", "notes", "recipe", "layout",
    "face_box", "bytes", "rest_diff"}], "lineup": Path | None, "kit": the kit}. A candidate is fit for the cast when
    its "problems" is empty."""
    look_dir = Path(look_dir)
    kit = build_kit(look_dir)
    face = kit["faces"][kit["base"]]
    spec = body.body_spec(look_dir)
    paper = "#EDE6DA"
    model_file = look_dir / "trace" / kit["base"] / "model.json"
    if model_file.is_file():
        paper = json.loads(model_file.read_text(encoding="utf-8")).get("paper") or paper
    recipes = recipes if recipes is not None else write_recipes(brief, kit, llm=llm, model=model, n=n)
    cands, rows = [], []
    for i, r in enumerate(recipes):
        cid = str(r.get("id") or chr(97 + i))
        try:
            fig = build(face, r, spec, cfg, brief=brief, paper=paper, browser=browser)
        except (KitError, body.BodyError) as e:
            cands.append({"id": cid, "svg": None, "rig": None, "problems": [f"it could not be drawn: {e}"], "notes": [], "recipe": r,
                          "layout": None, "face_box": None, "bytes": 0, "rest_diff": None})
            continue
        cands.append({"id": cid, "svg": fig["svg"], "rig": fig["rig"], "problems": fig["problems"], "notes": fig["notes"] + fig["checks_notes"],
                      "recipe": fig["recipe"], "layout": fig["layout"], "face_box": fig["face_box"], "bytes": fig["bytes"], "rest_diff": fig["rest_diff"]})
        rows.append({"name": f"{brief.get('name') or brief.get('id') or 'character'} / {cid}", "svg": fig["svg"], "face_box": fig["face_box"],
                     "rig": fig["rig"], "paper": paper,
                     "note": (f"{len(fig['problems'])} problem(s)" if fig["problems"] else "passes every check") + (": " + fig["recipe"]["idea"] if fig["recipe"]["idea"] else "")})
    lineup = None
    if rows and browser:
        dest = Path(dest) if dest else Path(tempfile.mkdtemp(prefix="reelgen-kit-")) / "lineup.png"
        dest = dest / "lineup.png" if dest.suffix == "" else dest
        art = artist_face(kit, look_dir, dest.with_name("artist_face.png"))
        lineup = rows_picture(rows, dest, artist=art, title=f"{brief.get('name') or brief.get('id') or 'character'}: pick one")
    return {"candidates": cands, "lineup": lineup, "kit": kit}
