"""New cast characters made by adapting an artist's traced parts (looks v3, the step after tidy).

    ds = donors("library/looks/in_a_nutshell")                      # every traced character and prop of the look
    recipes = write_recipes(brief, ds, llm=llm, model="claude-opus-5-5", n=3)
    built = run_recipe(recipes[0], ds)                              # {"svg", "rig", "parts", "changes", "notes", ...}
    problems = check_character(built["svg"], changes=built["changes"])
    acting_sheet(built["svg"], "acting.png")
    lineup([{"name": "a", "svg": built["svg"]}], ds[0]["crop"], "lineup.png")

Nothing here draws: every outline is a traced path that was picked, recoloured, moved, scaled, turned, mirrored or
cut. Claude only writes the recipe (JSON), Jev only scores the line-up. The output is a cast drawing on the kit's
600 x 900 canvas with the ids `reelgen.svgkit.validate_svg` asks for (#body, #head, #brows, #eyes > #eye-l / #eye-r,
three mouths, #arm-l / #arm-r), plus what a rubber-hose rig reads when the donor has it: `#face`, `#hand-l/-r`,
`#leg-l/-r`, `#shoe-l/-r` and `data-shoulder / -elbow / -wrist / -hand / -ankle` points.

A recipe (all keys but `base` optional):

    {"id": "a", "idea": "one sentence",
     "base": "<donor id>",                              # the character whose construction is kept
     "drop": ["glasses", "cap-badge"],                  # parts of the base to leave out
     "use": [{"from": "<donor>/<part>" | "<donor>/<part>#<piece>" | "<prop donor>",
              "as": "moustache", "kind": "facial-hair", "replace": "<part>" | "", "on": "" | "head" | "body" | "arm-l" | "arm-r",
              "over": "<part>" | "", "under": "<part>" | "", "keep": [] | [x0, y0, x1, y1],
              "scale": 1, "rotate": 0, "move_x": 0, "move_y": 0, "mirror": false}],
     "mouths": {"closed": "<donor>/<part>" | "", "half": "", "open": ""},
     "edits": [{"part": "<part>" | "<part>:l", "scale_x": 1, "scale_y": 1, "rotate": 0, "move_x": 0, "move_y": 0, "mirror": false}],
     "handles": {"head_size": 1, "head_width": 1, "head_height": 1, "hair_volume": 1, "eye_distance": 1, "eye_size": 1,
                 "body_width": 1, "limb_length": 1},
     "recolour": [{"part": "<part>" | "<kind>" | "skin", "to": "#rrggbb"}],
     "shadow": true}

Distances (`move_x`, `move_y`) are in percent of the base head's width; angles in degrees, clockwise on screen.
`keep` cuts an oval out of the source part (fractions of its own box): a moustache out of a full beard.
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from reelgen import svgkit
from reelgen.config import ROOT
from reelgen.looktrace import jev
from reelgen.looktrace import svgpath as sp

CANVAS = (600, 900)                    # reelgen.design.CHAR_VB
GROUND = (300, 880)                    # reelgen.design.CHAR_GROUND: the body's pivot
MARGIN = (26, 30)                      # room left at the sides and the top of the canvas
MAX_BYTES = svgkit.MAX_BYTES - 1500    # the validator's limit, with room for a prefix on every id
SKULL = ("skin", "head")
FEATURES = ("eyes", "brows", "nose", "mouth")
HEAD_KINDS = ("head", "skin", "hair", "headwear", "eyes", "brows", "nose", "mouth", "facial-hair", "ears", "glasses")
ARM_KINDS = ("arm", "hand")
LEG_KINDS = ("legs", "feet")
PAIRED = ("eyes", "brows", "ears", "arm", "hand", "legs", "feet")
RIDERS = ("accessory", "prop", "other", "text", "surface")
# where a part with no place of its own is layered (back to front)
RANK = {"shadow": 0, "legs": 1, "feet": 2, "neck": 3, "torso": 4, "clothing": 5, "arm": 6, "hand": 7, "ears": 10,
        "head": 11, "skin": 11, "facial-hair": 12, "mouth": 13, "nose": 14, "eyes": 15, "brows": 16, "hair": 17,
        "glasses": 18, "headwear": 19, "accessory": 20, "prop": 21, "other": 21, "surface": 21, "text": 21}
HANDLES = {"head_size": (0.7, 1.5), "head_width": (0.75, 1.35), "head_height": (0.75, 1.35), "hair_volume": (0.6, 1.6),
           "eye_distance": (0.8, 1.3), "eye_size": (0.7, 1.5), "body_width": (0.7, 1.4), "limb_length": (0.7, 1.4)}
# what must not be the donor's own for the result to be another person: any of these the donor has
PERSON = {"hair": ("hair", "facial-hair"), "headwear": ("headwear",), "glasses": ("glasses",), "clothes": ("clothing", "torso")}
RESERVED = {"body", "head", "face", "brows", "eyes", "eye-l", "eye-r", "mouth-closed", "mouth-half", "mouth-open", "arm-l",
            "arm-r", "leg-l", "leg-r", "hand-l", "hand-r", "shoe-l", "shoe-r", "shadow"}
MOUTH_STATES = ("closed", "half", "open")
# vertical squash or stretch that turns one mouth state into another: _MOUTH_FROM[wanted][have]
_MOUTH_FROM = {"closed": {"half": 0.45, "open": 0.28}, "half": {"closed": 1.6, "open": 0.6}, "open": {"closed": 2.4, "half": 1.7}}
# (fit tolerance, smoothing, decimals) tried in turn until the drawing fits the validator's size limit; units = canvas
SIZE_STEPS = ((0.4, 3.0, 1), (0.5, 4.0, 1), (0.6, 5.0, 1), (0.8, 6.0, 1), (1.0, 7.0, 1), (1.3, 8.0, 1), (1.6, 8.0, 0))
PROMPT = "studio_trace_adapt"
EFFORT = "medium"


class RecipeError(ValueError):
    """A recipe that cannot be run; the message lists every problem."""


# ================================================================== small geometry
def _box(shapes) -> tuple | None:
    pts = [sp.flatten(s, 3) for sh in shapes for s in sh["subs"] if len(s) >= 4]
    if not pts:
        return None
    p = np.vstack(pts)
    return float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())


def _union(boxes) -> tuple | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _mid(b) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _poly_area(p: np.ndarray) -> float:
    x, y = p[:, 0], p[:, 1]
    return float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum()) / 2


def _inside(poly: np.ndarray, pt) -> bool:
    x, y = float(pt[0]), float(pt[1])
    x0, y0 = poly[:, 0], poly[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    cross = (y0 > y) != (y1 > y)
    xi = x0 + (y - y0) * (x1 - x0) / np.where(y1 == y0, 1e-12, y1 - y0)
    return bool((cross & (x < xi)).sum() % 2)


def _copy(shape: dict) -> dict:
    g = shape.get("grad")
    return {**shape, "subs": [s.copy() for s in shape["subs"]],
            "grad": {"p": g["p"].copy(), "stops": list(g["stops"])} if g else None}


def _mv(shape: dict, fn) -> dict:
    g = shape.get("grad")
    return {**shape, "subs": [np.asarray(fn(s.copy()), dtype=np.float64) for s in shape["subs"]],
            "grad": {"p": np.asarray(fn(g["p"].copy()), dtype=np.float64), "stops": list(g["stops"])} if g else None}


def _mask(shapes, size, scale: float) -> np.ndarray:
    out = np.zeros((size[1], size[0]), dtype=bool)
    for sh in shapes:
        if sh["subs"]:
            out |= sp.raster(sh, size, scale, steps=4)
    return out


# ================================================================== colours
def _rgb(h: str) -> np.ndarray:
    return np.array(sp.hex_rgb(h), dtype=np.float64)


def _lum(c) -> float:
    return float(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])


def _relit(base: np.ndarray, lum_f: float) -> np.ndarray:
    """`base` darkened or lightened to the lightness `lum_f`: multiplied down, or mixed towards white."""
    lb = max(_lum(base), 1.0)
    if lum_f <= lb:
        return base * (lum_f / lb)
    return base + (255.0 - base) * ((lum_f - lb) / max(255.0 - lb, 1.0))


def _family(f: np.ndarray, base: np.ndarray) -> bool:
    """Is `f` a shade of `base` (the same paint, lighter or darker), not another colour in the same part?"""
    return float(np.linalg.norm(f - _relit(base, _lum(f)))) < 58.0


def _shape_rgb(shape: dict) -> np.ndarray:
    if shape.get("grad"):
        return np.mean([_rgb(s) for s in shape["grad"]["stops"]], axis=0)
    return _rgb(shape["fill"])


def _part_rgb(shapes) -> np.ndarray:
    base = [s for s in shapes if s["role"] == "base"] or list(shapes)
    if not base:
        return np.array([128.0, 128.0, 128.0])
    big = max(base, key=lambda s: abs(sum(_poly_area(sp.flatten(q, 2)) for q in s["subs"])))
    return _shape_rgb(big)


def _recolour(shapes, target: np.ndarray) -> list[dict]:
    """The part repainted so its base colour is `target`; shades of the base keep their step, other colours stay."""
    base = _part_rgb(shapes)
    out = []
    for s in shapes:
        s = _copy(s)
        if s.get("grad"):
            stops = [_rgb(c) for c in s["grad"]["stops"]]
            if all(_family(c, base) for c in stops):
                s["grad"]["stops"] = [sp.rgb_hex(_relit(target, _lum(target) + _lum(c) - _lum(base))) for c in stops]
                s["fill"] = s["grad"]["stops"][0]
        elif _family(_rgb(s["fill"]), base):
            s["fill"] = sp.rgb_hex(_relit(target, _lum(target) + _lum(_rgb(s["fill"])) - _lum(base)))
        out.append(s)
    return out


# ================================================================== donors
def _load_shapes(model: dict) -> dict[str, list[dict]]:
    grads, dots = model.get("gradients") or {}, model.get("dots")
    out: dict[str, list[dict]] = {}
    for s in model.get("shapes", []):
        fill, grad, dot = str(s.get("fill") or "#808080"), None, None
        m = re.fullmatch(r"url\(#([^)]+)\)", fill.strip())
        if m:
            gid = m.group(1)
            if gid in grads:
                g = grads[gid]
                grad = {"p": np.array([[g["x1"], g["y1"]], [g["x2"], g["y2"]]], dtype=np.float64), "stops": list(g["stops"])}
                fill = g["stops"][0]
            elif gid.startswith("dots") and dots:
                dot, fill = gid.rsplit("-", 1)[-1], dots["fill"]
            else:
                fill = "#808080"
        subs = [q for q in sp.parse_d(s.get("d", "")) if len(q) >= 4]
        if subs:
            out.setdefault(s["part"], []).append({"subs": subs, "fill": fill.upper(), "grad": grad, "dots": dot,
                                                  "role": s.get("role", "tone"), "side": s.get("side")})
    return out


def _pieces(shapes, min_area: float) -> list[dict]:
    """The closed shapes a part is made of, each with its holes, biggest first: what a recipe names as `part#n`."""
    out = []
    for k, sh in enumerate(shapes):
        polys = [sp.flatten(s, 3) for s in sh["subs"]]
        areas = [abs(_poly_area(p)) for p in polys]
        order = sorted((i for i in range(len(polys)) if areas[i] >= min_area / 8), key=lambda i: -areas[i])[:60]
        depth, parent = {}, {}
        for pos, i in enumerate(order):
            holders = [j for j in order[:pos] if _inside(polys[j], polys[i][0])]
            depth[i], parent[i] = len(holders), (holders[-1] if holders else None)
        for i in order:
            if depth[i] % 2 or areas[i] < min_area:
                continue
            holes = [j for j in order if parent[j] == i and depth[j] % 2]
            p = polys[i]
            out.append({"shape": k, "subs": [i, *holes], "fill": sh["fill"], "role": sh["role"], "side": sh["side"],
                        "area": areas[i] - sum(areas[j] for j in holes),
                        "box": (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))})
    out.sort(key=lambda q: -q["area"])
    for n, q in enumerate(out, 1):
        q["n"] = n
    return out


def _frames(parts, view) -> dict:
    """The boxes other donors' parts are placed by: the head (its skull part), the body, the whole figure."""
    solid = [p for p in parts if p["kind"] != "shadow"]
    figure = _union(p["box"] for p in solid) or (0.0, 0.0, float(view[2]), float(view[3]))
    skulls = [p for p in solid if p["kind"] in SKULL]
    if skulls:
        head = max(skulls, key=lambda p: (p["box"][2] - p["box"][0]) * (p["box"][3] - p["box"][1]))["box"]
    else:
        head = _union(p["box"] for p in solid if p["kind"] in HEAD_KINDS) or (
            figure[0], figure[1], figure[2], figure[1] + 0.4 * (figure[3] - figure[1]))
    body = _union(p["box"] for p in solid if p["kind"] not in HEAD_KINDS + ARM_KINDS + RIDERS) or figure
    eyes = _union(p["box"] for p in solid if p["kind"] == "eyes")
    return {"figure": figure, "head": head, "body": body, "hw": max(head[2] - head[0], 1.0),
            "eyes": _mid(eyes) if eyes else None}


def _shadow_offset(parts, frames) -> dict | None:
    """How far the artist's shadow is the figure's own outline shifted: the shift that covers the shadow best."""
    shadow = [s for p in parts if p["kind"] == "shadow" for s in p["shapes"]]
    solid = [s for p in parts if p["kind"] != "shadow" for s in p["shapes"] if s["role"] == "base"]
    if not shadow or not solid:
        return None
    b = _union([_box(shadow), _box(solid)])
    k = 0.125
    pad = int(frames["hw"] * 0.3 * k) + 2
    size = (int((b[2] - b[0]) * k) + 2 * pad + 2, int((b[3] - b[1]) * k) + 2 * pad + 2)
    to = sp.affine(k, 0, 0, k, pad - b[0] * k, pad - b[1] * k)
    fig, sha = _mask([_mv(s, to) for s in solid], size, 1.0), _mask([_mv(s, to) for s in shadow], size, 1.0)
    ring = sha & ~fig
    if ring.sum() < 4:
        return None
    best, at = None, (0, 0)
    for dy in range(-pad + 1, pad):
        for dx in range(-pad + 1, pad):
            moved = np.roll(fig, (dy, dx), axis=(0, 1))
            score = int((moved & ring).sum()) - 2 * int((moved & ~sha & ~fig).sum())
            if best is None or score > best:
                best, at = score, (dx, dy)
    return {"dx": at[0] / k, "dy": at[1] / k}


def _top_edge(skull_shapes, over_shapes, k: float = 0.25):
    """(points of the skull's upper edge over the middle of its width, share of them with `over_shapes` right above,
    how far the skull runs on under those shapes as a share of its height). Coordinates are the shapes' own."""
    b = _union([_box(skull_shapes), _box(over_shapes)])
    sb = _box(skull_shapes)
    if not b or not sb:
        return [], 0.0, 1.0
    size = (int((b[2] - b[0]) * k) + 3, int((b[3] - b[1]) * k) + 3)
    to = sp.affine(k, 0, 0, k, 1 - b[0] * k, 1 - b[1] * k)
    s = _mask([_mv(q, to) for q in skull_shapes], size, 1.0)
    o = _mask([_mv(q, to) for q in over_shapes], size, 1.0) if over_shapes else np.zeros_like(s)
    cols = np.nonzero(s.any(axis=0))[0]
    if len(cols) < 8:
        return [], 0.0, 1.0
    mid = cols[int(0.2 * len(cols)):len(cols) - int(0.2 * len(cols))]
    top = s.argmax(axis=0)
    reach = max(2, int(0.03 * (sb[3] - sb[1]) * k))
    above = sum(bool(o[max(0, top[c] - reach):top[c] + 1, c].any()) for c in mid)
    depth = float(np.median([(s[:, c] & o[:, c]).sum() for c in mid])) / max((sb[3] - sb[1]) * k, 1.0)
    pts = [((c - 1 + 0.5) / k + b[0], (top[c] - 1 + 0.5) / k + b[1]) for c in mid]
    return pts, above / len(mid), depth


def _donor(did: str, kind: str, name: str, model: dict, folder: Path | None) -> dict:
    loaded = _load_shapes(model)
    parts = []
    for z, p in enumerate(model.get("parts", [])):
        shapes = loaded.get(p["id"]) or []
        box = _box(shapes)
        if box:
            parts.append({"id": p["id"], "name": p.get("name") or p["id"], "kind": p.get("kind") or "other", "z": float(z),
                          "shapes": shapes, "box": box, "colour": sp.rgb_hex(_part_rgb(shapes))})
    view = model.get("viewBox") or [0, 0, 1000, 1000]
    frames = _frames(parts, view)
    for p in parts:
        p["pieces"] = _pieces(p["shapes"], (0.035 * frames["hw"]) ** 2)
    skull = next((p for p in parts if p["kind"] in SKULL and p["box"] == frames["head"]), None)
    if skull:                                                    # a hat or hair the skull stops at hides a head nobody drew
        bases = [s for s in skull["shapes"] if s["role"] == "base"]
        covers = [p for p in parts if p["kind"] in ("headwear", "hair") and p["z"] > skull["z"]]
        _, above, depth = _top_edge(bases, [s for p in covers for s in p["shapes"]])
        if covers and above >= 0.7 and depth < 0.1:
            skull["cut_top"] = True
            for p in covers:
                if _top_edge(bases, p["shapes"])[1] >= 0.3:
                    p["hides_head"] = True
    return {"id": did, "kind": kind, "name": name, "dir": folder, "crop": folder / "crop.png" if folder else None,
            "picture": folder / "tidy.png" if folder else None, "size": (float(view[2]), float(view[3])),
            "paper": model.get("paper") or "#FFFFFF", "parts": parts, "frames": frames, "dots": model.get("dots"),
            "shadow": _shadow_offset(parts, frames) if kind == "character" else None,
            "bust": not any(p["kind"] in LEG_KINDS for p in parts)}


def donors(look_dir) -> list[dict]:
    """Every traced character and prop of a look (`library/looks/<id>`), ready to be picked from: characters first.
    Each: {"id", "kind": "character" | "prop", "name", "crop", "picture", "paper", "size", "frames" (head, body and
    figure boxes, head width "hw", the point between the "eyes"), "bust", "shadow",
    "dots", "diff" (how far the traced drawing is from the picture, when the studio recorded it), "parts": [{"id",
    "name", "kind", "z", "box", "colour", "shapes", "pieces", "hides_head"?}]} (boxes in crop px)."""
    trace = Path(look_dir) / "trace"
    listed = {}
    try:
        listed = {s["id"]: s for s in json.loads((trace / "subjects.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    out = []
    for folder in sorted(p for p in trace.iterdir() if p.is_dir()) if trace.is_dir() else []:
        try:
            model = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sub = listed.get(folder.name, {})
        kind = sub.get("kind") or "character"
        if kind not in ("character", "prop"):
            continue
        d = _donor(folder.name, kind, sub.get("name") or folder.name, model, folder)
        d["diff"] = sub.get("diff") if isinstance(sub.get("diff"), (int, float)) else None   # tidy drawing against the crop
        if d["parts"]:
            out.append(d)
    out.sort(key=lambda d: (d["kind"] != "character", d["id"]))
    return out


def catalogue(ds: list[dict]) -> str:
    """The donors as text for the recipe prompt: every part with its kind, colour and place, and its pieces."""
    lines = []
    for d in ds:
        f = d["frames"]["figure"]
        fw, fh = max(f[2] - f[0], 1.0), max(f[3] - f[1], 1.0)

        def place(b) -> str:
            return (f"x {100 * (b[0] - f[0]) / fw:.0f}-{100 * (b[2] - f[0]) / fw:.0f}, "
                    f"y {100 * (b[1] - f[1]) / fh:.0f}-{100 * (b[3] - f[1]) / fh:.0f}")

        if d["kind"] == "prop":
            lines.append(f"### `{d['id']}` (prop): {d['name']}. {fw:.0f} x {fh:.0f} px.")
            lines.append("parts: " + ", ".join(f"`{p['id']}` {p['colour']}" for p in d["parts"]))
            lines.append("")
            continue
        framing = "a bust (no legs)" if d["bust"] else "a full figure"
        diff = d.get("diff")
        traced = "" if diff is None else " Traced cleanly." if diff < 0.07 else " Traced with some gaps." if diff < 0.12 else \
            " BADLY TRACED (large holes where something stood in front of it): a poor base, take single parts from it at most."
        lines.append(f"### `{d['id']}` (character): {d['name']}. {framing}; its head is {d['frames']['hw']:.0f} px wide, "
                     f"the figure {fw:.0f} x {fh:.0f} px.{traced}")
        lines.append("parts, back to front (place = left-right and top-bottom in percent of the figure):")
        for p in d["parts"]:
            sides = " (left and right)" if {s["side"] for s in p["shapes"]} >= {"l", "r"} else ""
            hides = " THE HEAD IS NOT DRAWN UNDER IT: if you drop it, cover the top of the head with something else" \
                if p.get("hides_head") else ""
            lines.append(f"- `{p['id']}` [{p['kind']}] {p['name']}{sides}; {p['colour']}; {place(p['box'])}.{hides}")
            if p["kind"] not in ("eyes", "shadow") and len(p["pieces"]) > 1:
                bits = [f"#{q['n']} {q['fill']} at {place(q['box'])}" for q in p["pieces"][:6]]
                lines.append("    pieces: " + "; ".join(bits))
        lines.append("")
    return "\n".join(lines).strip()


# ================================================================== recipes: reading and checking
_REF = re.compile(r"^([A-Za-z0-9_-]+)(?:/([A-Za-z0-9_-]+))?(?:#(\d+))?$")


def _ref(text: str, by: dict):
    """"donor/part#n" -> (donor, part | None, piece number | None); raises RecipeError with what is wrong."""
    m = _REF.match(str(text or "").strip())
    if not m or m.group(1) not in by:
        raise RecipeError(f'"{text}" names no donor (donors: {", ".join(by)})')
    d = by[m.group(1)]
    if m.group(2) is None:
        if d["kind"] != "prop":
            raise RecipeError(f'"{text}": name a part of the character, as "{d["id"]}/<part>"')
        return d, None, None
    part = next((p for p in d["parts"] if p["id"] == m.group(2)), None)
    if part is None:
        raise RecipeError(f'"{text}": {d["id"]} has no part "{m.group(2)}" (it has: {", ".join(p["id"] for p in d["parts"])})')
    n = int(m.group(3)) if m.group(3) else None
    if n is not None and not any(q["n"] == n for q in part["pieces"]):
        raise RecipeError(f'"{text}": {d["id"]}/{part["id"]} has pieces 1 to {len(part["pieces"])}')
    return d, part, n


def _num(v, default: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def normalise(recipe: dict) -> dict:
    """A recipe with every optional key present and every number a number."""
    r = dict(recipe or {})
    out = {"id": str(r.get("id") or "a"), "idea": str(r.get("idea") or ""), "base": str(r.get("base") or ""),
           "drop": [str(x) for x in r.get("drop") or []], "use": [], "edits": [], "recolour": [],
           "mouths": {s: str((r.get("mouths") or {}).get(s) or "") for s in MOUTH_STATES},
           "handles": {h: _num((r.get("handles") or {}).get(h), 1.0) for h in HANDLES},
           "shadow": bool(r.get("shadow", True))}
    for u in r.get("use") or []:
        out["use"].append({"from": str(u.get("from") or ""), "as": str(u.get("as") or ""), "kind": str(u.get("kind") or ""),
                           "replace": str(u.get("replace") or ""), "on": str(u.get("on") or ""),
                           "over": str(u.get("over") or ""), "under": str(u.get("under") or ""),
                           "keep": [_num(v, -1.0) for v in (u.get("keep") or [])],
                           "scale": _num(u.get("scale"), 1.0), "rotate": _num(u.get("rotate"), 0.0),
                           "move_x": _num(u.get("move_x"), 0.0), "move_y": _num(u.get("move_y"), 0.0),
                           "mirror": bool(u.get("mirror", False))})
    for e in r.get("edits") or []:
        out["edits"].append({"part": str(e.get("part") or ""), "scale_x": _num(e.get("scale_x"), 1.0),
                             "scale_y": _num(e.get("scale_y"), 1.0), "rotate": _num(e.get("rotate"), 0.0),
                             "move_x": _num(e.get("move_x"), 0.0), "move_y": _num(e.get("move_y"), 0.0),
                             "mirror": bool(e.get("mirror", False))})
    for c in r.get("recolour") or []:
        out["recolour"].append({"part": str(c.get("part") or ""), "to": str(c.get("to") or "")})
    return out


def recipe_problems(recipe: dict, ds: list[dict]) -> list[str]:
    """What stops a recipe from running ([] = it can run). Names are checked against the donors; numbers against
    their ranges."""
    from reelgen.looktrace import PART_KINDS
    r = normalise(recipe)
    by = {d["id"]: d for d in ds}
    probs: list[str] = []
    base = by.get(r["base"])
    if base is None or base["kind"] != "character":
        return [f'"base" must be one of the character donors: {", ".join(d["id"] for d in ds if d["kind"] == "character")}']
    names = {p["id"] for p in base["parts"]}
    for x in r["drop"]:
        if x not in names:
            probs.append(f'drop: {base["id"]} has no part "{x}" (it has: {", ".join(sorted(names))})')
    names -= set(r["drop"])
    kinds = {p["kind"] for p in base["parts"] if p["id"] in names}
    for i, u in enumerate(r["use"]):
        try:
            d, part, _ = _ref(u["from"], by)
        except RecipeError as e:
            probs.append(f"use[{i}]: {e}")
            continue
        if u["kind"] and u["kind"] not in PART_KINDS:
            probs.append(f'use[{i}]: kind "{u["kind"]}" is not one of {", ".join(PART_KINDS)}')
        if u["on"] not in ("", "head", "body", "arm-l", "arm-r"):
            probs.append(f'use[{i}]: "on" is "", "head", "body", "arm-l" or "arm-r"')
        for key in ("replace", "over", "under"):
            if u[key] and u[key] not in names:
                probs.append(f'use[{i}]: {key} "{u[key]}" is not a part of the character so far ({", ".join(sorted(names))})')
        if not 0.05 <= u["scale"] <= 4:
            probs.append(f"use[{i}]: scale {u['scale']:g} is outside 0.05 to 4")
        kp = u["keep"]
        if kp and not (len(kp) == 4 and 0 <= kp[0] < kp[2] <= 1 and 0 <= kp[1] < kp[3] <= 1):
            probs.append(f"use[{i}]: keep is [] or [x0, y0, x1, y1] as fractions of the part's box, 0 to 1, x0 < x1, y0 < y1")
        if u["replace"]:
            names.discard(u["replace"])
        new = u["as"] or (part["id"] if part else d["id"])
        if new in names:
            probs.append(f'use[{i}]: the character already has a part "{new}"; give this one another "as" name, or "replace" it')
        names.add(new)
        kinds.add(u["kind"] or (part["kind"] if part else "prop"))
    for s in MOUTH_STATES:
        if r["mouths"][s]:
            try:
                d, part, _ = _ref(r["mouths"][s], by)
                if part is None or d["kind"] != "character":
                    probs.append(f'mouths.{s}: name a mouth part of a character, as "<donor>/<part>"')
            except RecipeError as e:
                probs.append(f"mouths.{s}: {e}")
    if "eyes" not in kinds:
        probs.append("the character has no eyes: keep the base's, or use the eyes of another donor")
    targets = names | {p["kind"] for p in base["parts"]} | {u["kind"] for u in r["use"] if u["kind"]} | {"skin"}
    for i, e in enumerate(r["edits"]):
        name = e["part"][:-2] if e["part"].endswith((":l", ":r")) else e["part"]
        if name not in names:
            probs.append(f'edits[{i}]: "{e["part"]}" is not a part of the character ({", ".join(sorted(names))})')
        if not (0.2 <= e["scale_x"] <= 4 and 0.2 <= e["scale_y"] <= 4):
            probs.append(f"edits[{i}]: scales must be 0.2 to 4")
    for i, c in enumerate(r["recolour"]):
        if c["part"] not in targets:
            probs.append(f'recolour[{i}]: "{c["part"]}" is neither a part of the character nor a kind')
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", c["to"]):
            probs.append(f'recolour[{i}]: "to" must be a colour as #rrggbb')
    for h, (lo, hi) in HANDLES.items():
        if not lo <= r["handles"][h] <= hi:
            probs.append(f"handles.{h} = {r['handles'][h]:g} is outside {lo:g} to {hi:g}")
    return probs


# ================================================================== running a recipe: picking and placing
def _take(donor: dict, part: dict, piece: int | None = None) -> dict:
    shapes, src = part["shapes"], f'{donor["id"]}/{part["id"]}'
    if piece is not None:
        pc = next(q for q in part["pieces"] if q["n"] == piece)
        sh = shapes[pc["shape"]]
        shapes = [{**sh, "subs": [sh["subs"][i] for i in pc["subs"]], "role": "base", "side": None, "dots": None}]
        src += f"#{piece}"
    return {"id": part["id"], "group": part["id"], "kind": part["kind"], "name": part["name"], "src": src, "z": part["z"],
            "shapes": [_copy(s) for s in shapes], "on": "", "state": None, "slot": "",
            "cut_top": bool(part.get("cut_top")) and piece is None}


def _apply(part: dict, fn, side: str | None = None) -> None:
    part["shapes"] = [_mv(s, fn) if side in (None, s["side"]) else s for s in part["shapes"]]


def _frame_map(src: dict, base: dict, kind: str):
    """Where a part of another donor sits on the base: the same place on the head (or under the shoulders), at the
    scale that makes the two heads equally wide. On the head, "the same place" is measured from between the eyes:
    the skin part's box depends on how much of the face a beard or hat left in view, the eyes do not."""
    if src["id"] == base["id"]:
        return lambda p: p
    fs, fb = src["frames"], base["frames"]
    k = fb["hw"] / fs["hw"]
    if kind in HEAD_KINDS:
        a, b = (fs["eyes"], fb["eyes"]) if fs.get("eyes") and fb.get("eyes") else (_mid(fs["head"]), _mid(fb["head"]))
    else:
        a, b = ((fs["body"][0] + fs["body"][2]) / 2, fs["body"][1]), ((fb["body"][0] + fb["body"][2]) / 2, fb["body"][1])
    return sp.affine(k, 0, 0, k, b[0] - a[0] * k, b[1] - a[1] * k)


def _renumber(parts: list[dict]) -> None:
    parts.sort(key=lambda p: p["z"])
    for i, p in enumerate(parts):
        p["z"] = float(i)


def _layer(parts: list[dict], new: dict) -> float:
    """Where a part with no place of its own goes: above the last part of its own region that ranks no higher."""
    heady = new["kind"] in HEAD_KINDS or new["on"] == "head"
    if new["kind"] in RIDERS:
        same = [p["z"] for p in parts if (p["kind"] in HEAD_KINDS) == heady]
        return (max(same) if same else len(parts)) + 0.5
    rank = RANK.get(new["kind"], 21)
    below = [p["z"] for p in parts if (p["kind"] in HEAD_KINDS) == heady and RANK.get(p["kind"], 21) <= rank]
    if below:
        return max(below) + 0.5
    same = [p["z"] for p in parts if (p["kind"] in HEAD_KINDS) == heady]
    return (min(same) if same else 0.0) - 0.5


def _hand_point(parts: list[dict], side: str, frames: dict) -> tuple[float, float]:
    body = frames["body"]
    cx = (body[0] + body[2]) / 2
    for kind in ("hand", "arm"):
        boxes = []
        for p in parts:
            if p["kind"] != kind:
                continue
            for s in p["shapes"]:
                b = _box([s])
                if b and (s["side"] == side or (s["side"] is None and (_mid(b)[0] < cx) == (side == "l"))):
                    boxes.append(b)
        if boxes:
            b = _union(boxes)
            return _mid(b) if kind == "hand" else (_mid(b)[0], b[3] - 0.1 * (b[3] - b[1]))
    w, h = body[2] - body[0], body[3] - body[1]
    return (body[0] + 0.14 * w if side == "l" else body[2] - 0.14 * w), body[3] - 0.25 * h


def _cut(shapes, keep, hw: float) -> list[dict]:
    """The part of some shapes inside an oval: `keep` = [x0, y0, x1, y1] as fractions of the shapes' own box. The
    outline inside the oval is the traced one; where the oval cuts through, the edge is the oval's."""
    from reelgen.looktrace import tidy
    b = _box(shapes)
    if not b or not keep:
        return shapes
    w, h, k = b[2] - b[0], b[3] - b[1], min(1.0, 700.0 / max(b[2] - b[0], b[3] - b[1], 1.0))
    size = (int(w * k) + 5, int(h * k) + 5)
    to = sp.affine(k, 0, 0, k, 2 - b[0] * k, 2 - b[1] * k)
    yy, xx = np.mgrid[0:size[1], 0:size[0]]
    cx, cy = 2 + (keep[0] + keep[2]) / 2 * w * k, 2 + (keep[1] + keep[3]) / 2 * h * k
    rx, ry = max((keep[2] - keep[0]) / 2 * w * k, 1.0), max((keep[3] - keep[1]) / 2 * h * k, 1.0)
    oval = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0
    out = []
    for s in shapes:
        m = _mask([_mv(s, to)], size, 1.0) & oval
        if m.sum() < (0.02 * hw * k) ** 2:
            continue
        subs = tidy._trace_mask(m, b[0] - 2 / k, b[1] - 2 / k, 2, 0.8, 2.0, 1 / k)
        if subs:
            out.append({**_copy(s), "subs": subs, "side": None, "dots": None})
    if out and not any(s["role"] == "base" for s in out):
        out[0]["role"] = "base"
    return out


def _scrub(parts: list[dict], gone: list[dict], base: dict) -> None:
    """A part that is taken away leaves marks in the parts under it: the shading the tracer saw along its edge and
    guessed beneath it. Those tone shapes (the ones lying mostly under the removed part) go with it."""
    from reelgen.looktrace import tidy
    hw = base["frames"]["hw"]
    for g in gone:
        b = g["box"]
        pad = 0.03 * hw
        k = min(1.0, 600.0 / max(b[2] - b[0], b[3] - b[1], 1.0))
        size = (int((b[2] - b[0] + 2 * pad) * k) + 2, int((b[3] - b[1] + 2 * pad) * k) + 2)
        to = sp.affine(k, 0, 0, k, (pad - b[0]) * k, (pad - b[1]) * k)
        under = tidy._dil(_mask([_mv(s, to) for s in g["shapes"]], size, 1.0), max(1, int(round(0.012 * hw * k))))
        for p in parts:
            if p["z"] >= g["z"] or not p["src"].startswith(base["id"] + "/"):
                continue
            for s in p["shapes"]:
                if s["role"] == "base":
                    continue
                sb = _box([s])
                if not sb or sb[2] < b[0] - pad or sb[0] > b[2] + pad or sb[3] < b[1] - pad or sb[1] > b[3] + pad:
                    continue
                kept = []
                for pc in _pieces([s], 2.0):
                    subs = [s["subs"][i] for i in pc["subs"]]
                    m = _mask([{"subs": [np.asarray(to(q.copy())) for q in subs]}], size, 1.0)
                    box = pc["box"]
                    whole = box[0] >= b[0] - pad and box[2] <= b[2] + pad and box[1] >= b[1] - pad and box[3] <= b[3] + pad
                    if not (whole and m.sum() and (m & under).sum() / m.sum() >= 0.55):
                        kept += subs
                s["subs"] = kept
            p["shapes"] = [s for s in p["shapes"] if s["subs"]]


def _use(parts: list[dict], u: dict, by: dict, base: dict) -> None:
    d, part, n = _ref(u["from"], by)
    frames = base["frames"]
    hw = frames["hw"]
    if part is None:                                             # a whole traced prop
        shapes = [_copy(s) for p in d["parts"] if p["kind"] not in ("shadow", "text") for s in p["shapes"]]
        new = {"id": d["id"], "group": d["id"], "kind": "prop", "name": d["name"], "src": d["id"], "z": 0.0,
               "shapes": [{**s, "side": None, "dots": None} for s in shapes], "on": "", "state": None, "slot": ""}
    else:
        new = _take(d, part, n)
    if u["keep"]:
        new["shapes"] = _cut(new["shapes"], u["keep"], d["frames"]["hw"])
        if not new["shapes"]:
            raise RecipeError(f'use: nothing of {u["from"]} lies inside keep {u["keep"]}')
    was = new["kind"]
    new["kind"] = u["kind"] or was
    new["id"] = new["group"] = u["as"] or new["id"]
    new["on"] = u["on"]
    if u["kind"] and u["kind"] != was:                           # a part put to another use loses its left / right
        for s in new["shapes"]:
            s["side"] = None
    old = next((p for p in parts if p["id"] == u["replace"]), None) if u["replace"] else None
    if d["kind"] == "character":
        fn = _frame_map(d, base, was)
        new["shapes"] = [_mv(s, fn) for s in new["shapes"]]
        if old is not None and new["kind"] in ("eyes", "brows", "nose", "mouth", "glasses"):
            a, b = _mid(_box(new["shapes"])), _mid(_box(old["shapes"]))
            _apply(new, sp.affine(1, 0, 0, 1, b[0] - a[0], b[1] - a[1]))
    else:                                                        # a prop: natural size, at most 1.2 heads, on its carrier
        b = _box(new["shapes"])
        k = min(1.0, 1.2 * hw / max(b[2] - b[0], b[3] - b[1], 1.0))
        on = u["on"] or "body"
        new["on"] = on
        if on == "head":
            at = ((frames["head"][0] + frames["head"][2]) / 2, frames["head"][1])
        elif on == "body":
            at = _mid(frames["body"])
        else:
            at = _hand_point(parts, on[-1], frames)
        c = _mid(b)
        _apply(new, sp.affine(k, 0, 0, k, at[0] - c[0] * k, at[1] - c[1] * k))
    c = _mid(_box(new["shapes"]))
    _apply(new, sp.about(c[0], c[1], -u["scale"] if u["mirror"] else u["scale"], u["scale"], u["rotate"],
                         u["move_x"] * hw / 100, u["move_y"] * hw / 100))
    ref = next((p for p in parts if p["id"] == (u["over"] or u["under"])), None)
    if old is not None:
        new["z"] = old["z"]
        parts.remove(old)
        was_base = next((p for p in base["parts"] if old["src"] == f'{base["id"]}/{p["id"]}'), None)
        if was_base is not None and u["from"] != old["src"]:
            _scrub(parts, [was_base], base)
    elif ref is not None:
        new["z"] = ref["z"] + (0.5 if u["over"] else -0.5)
    else:
        new["z"] = _layer(parts, new)
    parts.append(new)
    _renumber(parts)


def _mouth_states(parts: list[dict], r: dict, by: dict, base: dict, notes: list[str]) -> None:
    """Three mouths in the same place. Each is a traced mouth where the recipe (or the base) has one for that state;
    a state nobody drew is the nearest one squashed or stretched from its top edge."""
    frames = base["frames"]
    cur = [p for p in parts if p["kind"] == "mouth" and p["on"] in ("", "head")]
    have: dict[str, list[dict]] = {}
    anchor, z, group = None, None, "mouth"
    if cur:
        m = cur[0]
        for extra in cur[1:]:
            m["shapes"] += extra["shapes"]
            parts.remove(extra)
        b = _box(m["shapes"])
        anchor, z, group = ((b[0] + b[2]) / 2, b[1]), m["z"], m["id"]
        ratio = (b[3] - b[1]) / max(b[2] - b[0], 1.0)
        own = "closed" if ratio < 0.3 else "half" if ratio < 0.58 else "open"
    for st in MOUTH_STATES:
        if not r["mouths"][st]:
            continue
        d, part, n = _ref(r["mouths"][st], by)
        q = _take(d, part, n)
        q["shapes"] = [_mv(s, _frame_map(d, base, "mouth")) for s in q["shapes"]]
        b = _box(q["shapes"])
        if anchor is None:
            anchor = ((b[0] + b[2]) / 2, b[1])
        _apply(q, sp.affine(1, 0, 0, 1, anchor[0] - (b[0] + b[2]) / 2, anchor[1] - b[1]))
        have[st] = q["shapes"]
    if cur and own not in have:
        have[own] = m["shapes"]
    if cur:
        parts.remove(m)
    if not have:                                                 # nobody in the look has a mouth: a squashed eye
        eye = next((p for p in parts if p["kind"] == "eyes"), None)
        if eye is None:
            raise RecipeError("the character has neither a mouth nor eyes to make one from")
        b = _box(eye["shapes"][:1])
        hb = frames["head"]
        at = ((hb[0] + hb[2]) / 2, hb[1] + 0.74 * (hb[3] - hb[1]))
        c = _mid(b)
        have["closed"] = [_mv(_copy(eye["shapes"][0]), sp.about(c[0], c[1], 0.7, 0.22, 0, at[0] - c[0], at[1] - c[1]))]
        have["closed"][0]["side"] = None
        anchor = (at[0], _box(have["closed"])[1])
        notes.append("no donor part is a mouth: the mouth is an eye shape, flattened")
    order = {"closed": ("half", "open"), "half": ("open", "closed"), "open": ("half", "closed")}
    drawn = dict(have)
    for st in MOUTH_STATES:
        if st in have:
            continue
        src = next(s for s in order[st] if s in drawn)
        k = _MOUTH_FROM[st][src]
        b = _box(drawn[src])
        fn = sp.about((b[0] + b[2]) / 2, b[1], 1.04 if k < 1 else 0.95, k)
        have[st] = [_mv(_copy(s), fn) for s in drawn[src]]
        notes.append(f"mouth-{st} is the {src} mouth {'squashed' if k < 1 else 'stretched'} to {k:g} of its height")
    if z is None:
        z = _layer(parts, {"kind": "mouth", "on": ""})
    for i, st in enumerate(MOUTH_STATES):
        parts.append({"id": f"mouth-{st}", "group": group, "kind": "mouth", "name": f"the {st} mouth", "src": "mouth",
                      "z": z + 0.01 * i, "shapes": [{**s, "side": None} for s in have[st]], "on": "", "state": st, "slot": ""})
    _renumber(parts)


def _ensure_sides(part: dict, frames: dict) -> None:
    """Paired parts need a left and a right: shapes the trace did not mark are split by where their outlines lie."""
    if part["kind"] not in PAIRED or all(s["side"] for s in part["shapes"]):
        return
    xs = sorted(_mid(_box([{"subs": [q]}]))[0] for s in part["shapes"] for q in s["subs"]
                if abs(_poly_area(sp.flatten(q, 2))) > 4)
    cut = _mid(frames["head" if part["kind"] in HEAD_KINDS else "body"])[0]
    if len(xs) >= 2:
        gaps = [(xs[i + 1] - xs[i], (xs[i + 1] + xs[i]) / 2) for i in range(len(xs) - 1)]
        wide = max(gaps)
        if wide[0] > 0.25 * (xs[-1] - xs[0]):
            cut = wide[1]
    out = []
    for s in part["shapes"]:
        if s["side"]:
            out.append(s)
            continue
        left = [q for q in s["subs"] if _mid(_box([{"subs": [q]}]))[0] < cut]
        right = [q for q in s["subs"] if not _mid(_box([{"subs": [q]}]))[0] < cut]
        for side, subs in (("l", left), ("r", right)):
            if subs:
                out.append({**s, "subs": subs, "side": side})
    part["shapes"] = out


def _slots(parts: list[dict], frames: dict) -> None:
    """Which kit group each part moves with: head, body, arm or leg. Accessories go with what they sit on."""
    body_cx = _mid(frames["body"])[0]
    carriers = []
    for q in parts:
        if q["kind"] in RIDERS or q["kind"] == "shadow":
            continue
        for side in sorted({s["side"] for s in q["shapes"]}, key=str):
            b = _box([s for s in q["shapes"] if s["side"] == side])
            if b:
                carriers.append((q, side, b))
    for p in parts:
        if p["on"]:
            p["slot"] = p["on"]
        elif p["kind"] in HEAD_KINDS:
            p["slot"] = "head"
        elif p["kind"] in ARM_KINDS:
            p["slot"] = "arm"
        elif p["kind"] in LEG_KINDS:
            p["slot"] = "leg"
        elif p["kind"] in RIDERS:
            b = _box(p["shapes"])
            own = max((b[2] - b[0]) * (b[3] - b[1]), 1.0)
            best = None
            for q, side, qb in carriers:
                if q["z"] > p["z"]:
                    continue
                w, h = min(b[2], qb[2]) - max(b[0], qb[0]), min(b[3], qb[3]) - max(b[1], qb[1])
                if w > 0 and h > 0 and w * h / own >= 0.5:
                    size = (qb[2] - qb[0]) * (qb[3] - qb[1])
                    if best is None or size < best[0]:
                        best = (size, q, side, qb)
            if best is None:
                hb = frames["head"]
                c = _mid(b)
                p["slot"] = "head" if hb[0] <= c[0] <= hb[2] and hb[1] <= c[1] <= hb[3] else "body"
            elif best[1]["kind"] in HEAD_KINDS:
                p["slot"] = "head"
            elif best[1]["kind"] in ARM_KINDS:
                p["slot"] = "arm-" + (best[2] or ("l" if _mid(best[3])[0] < body_cx else "r"))
            else:
                p["slot"] = "body"
        else:
            p["slot"] = "body"


def _named(parts: list[dict], name: str) -> list[dict]:
    return [p for p in parts if p["id"] == name or p["group"] == name]


def _edit(parts: list[dict], e: dict, hw: float) -> None:
    name, side = (e["part"][:-2], e["part"][-1]) if e["part"].endswith((":l", ":r")) else (e["part"], None)
    for p in _named(parts, name):
        b = _box([s for s in p["shapes"] if side in (None, s["side"])])
        if not b:
            continue
        c = _mid(b)
        _apply(p, sp.about(c[0], c[1], -e["scale_x"] if e["mirror"] else e["scale_x"], e["scale_y"], e["rotate"],
                           e["move_x"] * hw / 100, e["move_y"] * hw / 100), side)


def _each_side(part: dict):
    """(side, shapes) groups of a part: left and right apart when it has both."""
    sides = sorted({s["side"] for s in part["shapes"]}, key=str)
    return [(side, [s for s in part["shapes"] if s["side"] == side]) for side in sides]


def _handles(parts: list[dict], h: dict, frames: dict) -> None:
    hb, bb = frames["head"], frames["body"]
    hcx, hcy = _mid(hb)
    head = [p for p in parts if p["slot"] == "head"]
    kx, ky = h["head_size"] * h["head_width"], h["head_size"] * h["head_height"]
    if abs(kx - 1) > 1e-6 or abs(ky - 1) > 1e-6:                 # from the chin: the skull stretches, features ride along
        whole = sp.about(hcx, hb[3], kx, ky)
        ku = math.sqrt(kx * ky)
        for p in head:
            if p["kind"] in FEATURES or p["kind"] in RIDERS:
                for side, shapes in _each_side(p):
                    c = _mid(_box(shapes))
                    to = whole(np.array([c]))[0]
                    _apply(p, sp.about(c[0], c[1], ku, ku, 0, to[0] - c[0], to[1] - c[1]), side)
            else:
                _apply(p, whole)
        hcy = hb[3] + (hcy - hb[3]) * ky
    if abs(h["hair_volume"] - 1) > 1e-6:
        for p in head:
            if p["kind"] == "hair":
                _apply(p, sp.about(hcx, hcy, h["hair_volume"], h["hair_volume"]))
    eyes = [p for p in head if p["kind"] == "eyes"]
    if eyes and abs(h["eye_distance"] - 1) > 1e-6:
        mid = _mid(_box(eyes[0]["shapes"]))[0]
        for p in head:
            if p["kind"] in ("eyes", "brows"):
                for side, shapes in _each_side(p):
                    if side:
                        c = _mid(_box(shapes))
                        _apply(p, sp.affine(1, 0, 0, 1, (c[0] - mid) * (h["eye_distance"] - 1), 0), side)
    if abs(h["eye_size"] - 1) > 1e-6:
        for p in eyes:
            for side, shapes in _each_side(p):
                c = _mid(_box(shapes))
                _apply(p, sp.about(c[0], c[1], h["eye_size"], h["eye_size"]), side)
    bcx = (bb[0] + bb[2]) / 2
    if abs(h["body_width"] - 1) > 1e-6:
        k = h["body_width"]
        for p in parts:
            if p["slot"] in ("body", "leg") and p["kind"] not in ("neck", "shadow"):
                _apply(p, sp.about(bcx, 0, k, 1))
            elif p["slot"].startswith("arm"):                    # arms keep their width and follow the shoulders
                for side, shapes in _each_side(p):
                    b = _box(shapes)
                    inner = b[2] if _mid(b)[0] < bcx else b[0]
                    _apply(p, sp.affine(1, 0, 0, 1, (inner - bcx) * (k - 1), 0), side)
    if abs(h["limb_length"] - 1) > 1e-6:
        k = h["limb_length"]
        for p in parts:
            if p["slot"].startswith(("arm", "leg")) and p["kind"] in ARM_KINDS + LEG_KINDS:
                for side, shapes in _each_side(p):
                    b = _box(shapes)
                    if b[3] - b[1] >= b[2] - b[0] or p["kind"] in LEG_KINDS:
                        _apply(p, sp.about(0, b[1], 1, k), side)                 # hanging: longer downwards
                    else:
                        _apply(p, sp.about(b[2] if _mid(b)[0] < bcx else b[0], 0, k, 1), side)   # held out: longer outwards


def _paint(parts: list[dict], c: dict, base: dict) -> None:
    target = _rgb(c["to"])
    if c["part"] == "skin":
        skull = next((p for p in base["parts"] if p["kind"] in SKULL), None)
        if skull is None:
            return
        skin = _rgb(skull["colour"])
        tones = []
        for p in parts:
            if p["kind"] in ("skin", "head", "ears", "neck", "nose", "hand", "arm", "legs") and \
                    np.linalg.norm(_part_rgb(p["shapes"]) - skin) < 62:
                tones += [_shape_rgb(s) for s in p["shapes"] if _family(_shape_rgb(s), _part_rgb(p["shapes"]))]
                p["shapes"] = _recolour(p["shapes"], _relit(target, _lum(target) + _lum(_part_rgb(p["shapes"])) - _lum(skin)))
                p["painted"] = True
        for p in parts:                                          # skin seen inside other parts: lips, behind lenses
            if p.get("painted") or not tones or p["kind"] not in FEATURES + ("glasses",):
                continue
            for s in p["shapes"]:
                if not s.get("grad") and min(np.linalg.norm(_rgb(s["fill"]) - t) for t in tones) < 26:
                    s["fill"] = sp.rgb_hex(_relit(target, _lum(target) + _lum(_rgb(s["fill"])) - _lum(skin)))
        return
    named = _named(parts, c["part"])                             # a name that is also a kind paints both
    named += [p for p in parts if p["kind"] == c["part"] and p not in named and not p.get("painted")]
    for p in named:
        p["shapes"] = _recolour(p["shapes"], target)
        p["painted"] = True


# ================================================================== fewer points, shorter path data
_COS_CORNER = math.cos(math.radians(42))


def _unit(v):
    n = math.hypot(float(v[0]), float(v[1]))
    return np.asarray(v, dtype=np.float64) / n if n > 1e-9 else None


def _bez(c: np.ndarray, u: np.ndarray) -> np.ndarray:
    v = 1 - u
    return ((v ** 3)[:, None] * c[0] + (3 * v * v * u)[:, None] * c[1] + (3 * v * u * u)[:, None] * c[2]
            + (u ** 3)[:, None] * c[3])


def _one_cubic(pts: np.ndarray, u: np.ndarray, t0: np.ndarray, t1: np.ndarray) -> np.ndarray:
    """The cubic from pts[0] to pts[-1] leaving along t0 and arriving against t1 that is nearest the points
    (least squares on the two handle lengths; Schneider, Graphics Gems 1990)."""
    p0, p3 = pts[0], pts[-1]
    v = 1 - u
    b1, b2 = 3 * u * v * v, 3 * u * u * v
    a1, a2 = b1[:, None] * t0, b2[:, None] * t1
    c00, c01, c11 = float((a1 * a1).sum()), float((a1 * a2).sum()), float((a2 * a2).sum())
    rest = pts - ((v ** 3 + b1)[:, None] * p0 + (b2 + u ** 3)[:, None] * p3)
    x0, x1 = float((a1 * rest).sum()), float((a2 * rest).sum())
    det = c00 * c11 - c01 * c01
    chord = float(np.linalg.norm(p3 - p0))
    al = ar = 0.0
    if abs(det) > 1e-12:
        al, ar = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
    if al < 1e-6 * chord or ar < 1e-6 * chord or max(al, ar) > 3 * chord + 1e-9:
        al = ar = chord / 3
    return np.array([p0, p0 + t0 * al, p3 + t1 * ar, p3])


def _fit(pts: np.ndarray, t0: np.ndarray, t1: np.ndarray, tol2: float) -> list[tuple]:
    """Cubic segments through the points within the tolerance: one if it fits, else split at the worst point."""
    n = len(pts)
    if n < 2:
        return []
    if n == 2:
        d = float(np.linalg.norm(pts[1] - pts[0])) / 3
        return [(pts[0] + t0 * d, pts[1] + t1 * d, pts[1])]
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    total = float(seg.sum())
    if total < 1e-9:
        return [(pts[0], pts[-1], pts[-1])]
    u = np.concatenate([[0.0], np.cumsum(seg) / total])
    k = n // 2
    for _ in range(3):
        c = _one_cubic(pts, u, t0, t1)
        d2 = ((_bez(c, u) - pts) ** 2).sum(axis=1)
        k = int(d2.argmax())
        if d2[k] <= tol2:
            return [(c[1], c[2], c[3])]
        if d2[k] > 16 * tol2:
            break
        d1 = 3 * (c[1:] - c[:-1])                                # one Newton step on each point's parameter
        dd = 2 * (d1[1:] - d1[:-1])
        v = 1 - u
        q1 = (v * v)[:, None] * d1[0] + (2 * u * v)[:, None] * d1[1] + (u * u)[:, None] * d1[2]
        q2 = v[:, None] * dd[0] + u[:, None] * dd[1]
        off = _bez(c, u) - pts
        den = (q1 * q1).sum(axis=1) + (off * q2).sum(axis=1)
        u = np.clip(u - np.where(np.abs(den) > 1e-12, (off * q1).sum(axis=1) / np.where(den == 0, 1, den), 0.0), 0.0, 1.0)
    k = min(max(k, 1), n - 2)
    mid = _unit(pts[k - 1] - pts[k + 1])
    if mid is None:
        mid = _unit(pts[0] - pts[-1])
    if mid is None:
        mid = np.array([1.0, 0.0])
    return _fit(pts[:k + 1], t0, mid, tol2) + _fit(pts[k:], -mid, t1, tol2)


def _soften(run: np.ndarray, sigma: float, closed: bool) -> np.ndarray:
    """A run of evenly spaced points with wobble finer than `sigma` samples averaged away. An open run keeps its two
    ends where they are (they are corners); a closed one is smoothed all the way round."""
    r = int(3 * sigma)
    if r < 1 or len(run) < 5:
        return run
    kern = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    kern /= kern.sum()
    if closed:
        idx = (np.arange(-r, len(run) + r)) % len(run)
        ext = run[idx]
    else:
        m = min(r, len(run) - 1)
        head = 2 * run[0] - run[m:0:-1]
        tail = 2 * run[-1] - run[-2:-m - 2:-1]
        ext = np.vstack([head, run, tail])
        if m < r:                                                # a run shorter than the kernel: a narrower kernel
            kern = np.exp(-0.5 * (np.arange(-m, m + 1) / max(m / 3, 0.5)) ** 2)
            kern /= kern.sum()
    return np.stack([np.convolve(ext[:, 0], kern, mode="valid"), np.convolve(ext[:, 1], kern, mode="valid")], axis=1)


def _refit(sub: np.ndarray, tol: float, smooth: float = 1.0) -> np.ndarray:
    """A closed sub-path redrawn with fewer cubic segments, about `tol` away at most. The outline is walked as a
    fine polyline, so the tracer's own segment ends do not matter; wobble finer than `smooth` units (the pixel grid
    of a small source, not the drawing) is averaged away, less on small shapes; real corners (a turn of more than
    ~40 degrees within a few units) stay corners."""
    s = np.asarray(sub, dtype=np.float64)
    if tol <= 0 or len(s) < 10:
        return s
    poly = sp.flatten(s, 5)
    if np.linalg.norm(poly[0] - poly[-1]) < 1e-6:
        poly = poly[:-1]
    seg = np.linalg.norm(np.roll(poly, -1, axis=0) - poly, axis=1)
    total = float(seg.sum())
    if total < 8 * tol or len(poly) < 8:
        return s
    step = max(0.25, 0.6 * tol)                                  # the same outline at an even spacing
    n = max(12, int(total / step))
    at = np.concatenate([[0.0], np.cumsum(seg)])
    want = np.arange(n) * (total / n)
    loop = np.vstack([poly, poly[:1]])
    pts = np.stack([np.interp(want, at, loop[:, 0]), np.interp(want, at, loop[:, 1])], axis=1)
    h = total / n
    sigma = min(smooth, 0.02 * total) / h
    w = max(1, int(round(min(5.0, 0.06 * total) / h)))           # how far to look each way for a turn
    calm = _soften(pts, max(min(1.0, 0.012 * total) / h, 0.5), True)   # corners are judged on a cleaned outline
    ahead, behind = np.roll(calm, -w, axis=0) - calm, calm - np.roll(calm, w, axis=0)
    la, lb = np.linalg.norm(ahead, axis=1), np.linalg.norm(behind, axis=1)
    turn = np.where((la > 1e-9) & (lb > 1e-9), (ahead * behind).sum(axis=1) / np.maximum(la * lb, 1e-12), 1.0)
    kept: list[int] = []
    for i in np.nonzero(turn < _COS_CORNER)[0]:
        if turn[i] <= min(turn[(i + j) % n] for j in range(-w, w + 1)) and (not kept or i - kept[-1] > w):
            kept.append(int(i))
    if len(kept) > 1 and kept[0] + n - kept[-1] <= w:
        kept.pop()
    near = max(1, int(round(1.2 / h)))
    if not kept:                                                 # no corner anywhere: the seam must be smooth too
        run = _soften(pts, sigma, True)
        run = np.vstack([run, run[:1]])
        t0 = _unit(run[near] - run[-1 - near])
        t0 = t0 if t0 is not None else np.array([1.0, 0.0])
        runs = [(run, t0, -t0)]
    else:
        runs = []
        for j, a in enumerate(kept):
            b = kept[(j + 1) % len(kept)]
            idx = np.arange(a, b + 1) if b > a else np.concatenate([np.arange(a, n), np.arange(0, b + 1)])
            run = _soften(pts[idx], sigma, False)
            if len(run) < 2:
                continue
            m = min(near, len(run) - 1)
            t0, t1 = _unit(run[m] - run[0]), _unit(run[-1 - m] - run[-1])
            t0 = t0 if t0 is not None else np.array([1.0, 0.0])
            runs.append((run, t0, t1 if t1 is not None else -t0))
    if not runs:
        return s
    out = [runs[0][0][0]]
    for run, t0, t1 in runs:
        for h1, h2, end in _fit(run, t0, t1, tol * tol):
            out += [h1, h2, end]
    res = np.array(out)
    return res if len(res) < len(s) else s


def _fmt(v: float, prec: int) -> str:
    t = f"{v:.{prec}f}"
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    if t in ("-0", ""):
        return "0"
    return t[1:] if t.startswith("0.") else "-" + t[2:] if t.startswith("-0.") else t


def _join(nums, prec: int) -> str:
    out = ""
    for v in nums:
        t = _fmt(float(v), prec)
        out += t if not out or t.startswith("-") else " " + t
    return out


def _d(subs, prec: int = 1) -> str:
    """Path data with relative cubics (`M x y c ... z`), rounded to `prec` decimals without drift."""
    q = 10 ** prec
    out = []
    for s in subs:
        if len(s) < 4:
            continue
        r = np.round(np.asarray(s, dtype=np.float64) * q) / q
        cur, nums = r[0], []
        for i in range(1, len(r) - 2, 3):
            rel = (r[i:i + 3] - cur).reshape(-1)
            if not np.any(np.abs(rel) > 1e-9):
                continue
            nums += list(rel)
            cur = r[i + 2]
        if nums:
            out.append(f"M{_join(r[0], prec)}c{_join(nums, prec)}z")
    return "".join(out)


# ================================================================== joints
def _points_of(shapes, k: float = 0.25) -> np.ndarray | None:
    """The pixels a group of shapes covers, as points in the shapes' own coordinates."""
    b = _box(shapes)
    if not b:
        return None
    size = (int((b[2] - b[0]) * k) + 3, int((b[3] - b[1]) * k) + 3)
    m = _mask([_mv(s, sp.affine(k, 0, 0, k, 1 - b[0] * k, 1 - b[1] * k)) for s in shapes], size, 1.0)
    ys, xs = np.nonzero(m)
    if len(xs) < 3:
        return None
    return np.stack([(xs - 0.5) / k + b[0], (ys - 0.5) / k + b[1]], axis=1)


def _nearest(pts: np.ndarray, to, share: float, far: bool = False) -> np.ndarray:
    d = np.linalg.norm(pts - np.asarray(to), axis=1)
    n = max(3, int(share * len(pts)))
    return pts[np.argsort(-d if far else d)[:n]].mean(axis=0)


def _arm_rig(group: list[dict], frames: dict) -> dict | None:
    """Shoulder, elbow, wrist and palm of one arm, measured on its shapes. With hands only, the joint is the wrist."""
    stub = next((p["stub"] for p in group if p.get("stub")), None)
    if stub:
        return {"joint": "shoulder", "pivot": stub["shoulder"], "shoulder": stub["shoulder"], "hand": stub["hand"]}
    arm = _points_of([s for p in group if p["kind"] == "arm" for s in p["shapes"]])
    hand = _points_of([s for p in group if p["kind"] == "hand" for s in p["shapes"]])
    body = frames["body"]
    if arm is not None:
        chest = ((body[0] + body[2]) / 2, body[1] + 0.08 * (body[3] - body[1]))
        shoulder = _nearest(arm, chest, 0.06)
        wrist = _nearest(arm, shoulder, 0.06, far=True)
        length = float(np.linalg.norm(wrist - shoulder))
        band = np.abs(np.linalg.norm(arm - shoulder, axis=1) - np.linalg.norm(arm - wrist, axis=1)) < 0.12 * length
        elbow = arm[band].mean(axis=0) if band.sum() >= 3 else (shoulder + wrist) / 2
        return {"joint": "shoulder", "pivot": shoulder, "shoulder": shoulder, "elbow": elbow, "wrist": wrist,
                "hand": hand.mean(axis=0) if hand is not None else wrist}
    if hand is not None:
        wrist = _nearest(hand, _mid(body), 0.15)
        return {"joint": "wrist", "pivot": wrist, "wrist": wrist, "hand": hand.mean(axis=0)}
    anything = _points_of([s for p in group for s in p["shapes"]])
    if anything is None:
        return None
    c = anything.mean(axis=0)
    return {"joint": "shoulder", "pivot": c, "shoulder": c, "hand": c}


def _leg_rig(group: list[dict]) -> dict | None:
    leg = _points_of([s for p in group if p["kind"] == "legs" for s in p["shapes"]])
    foot = _points_of([s for p in group if p["kind"] == "feet" for s in p["shapes"]])
    pts = leg if leg is not None else foot
    if pts is None:
        return None
    y0, y1 = float(pts[:, 1].min()), float(pts[:, 1].max())
    hip = pts[pts[:, 1] <= y0 + 0.08 * (y1 - y0)].mean(axis=0)
    ankle = pts[pts[:, 1] >= y1 - 0.08 * (y1 - y0)].mean(axis=0)
    return {"pivot": hip, "hip": hip, "ankle": ankle if leg is not None else hip,
            "foot": foot.mean(axis=0) if foot is not None else ankle}


def _stub(parts: list[dict], side: str, hw: float) -> dict | None:
    """A donor drawn as a bust has no arms: the kit's arm group is then the shoulder and sleeve, cut from the torso's
    own shapes (the torso stays whole underneath, so the piece can turn without leaving a hole)."""
    from reelgen.looktrace import tidy
    src = sorted((p for p in parts if p["slot"] == "body" and p["kind"] in ("clothing", "torso")), key=lambda p: p["z"])
    src = src or sorted((p for p in parts if p["slot"] == "body" and p["kind"] != "shadow"), key=lambda p: p["z"])
    bb = _union(_box(p["shapes"]) for p in src)
    if not bb:
        return None
    w, h, k = bb[2] - bb[0], bb[3] - bb[1], 0.5
    size = (int(w * k) + 5, int(h * k) + 5)
    to = sp.affine(k, 0, 0, k, 2 - bb[0] * k, 2 - bb[1] * k)
    col = int(0.25 * w * k) + 2 if side == "l" else size[0] - int(0.25 * w * k) - 2
    keep = np.zeros((size[1], size[0]), dtype=bool)
    if side == "l":
        keep[:, :col] = True
    else:
        keep[:, col:] = True
    shapes, whole = [], np.zeros_like(keep)
    for p in src:
        for s in p["shapes"]:
            m = _mask([_mv(s, to)], size, 1.0) & keep
            if m.sum() < (0.04 * hw * k) ** 2:
                continue
            subs = tidy._trace_mask(m, bb[0] - 2 / k, bb[1] - 2 / k, 3, 1.0, 2.0, 1 / k)
            if subs:
                shapes.append({**_copy(s), "subs": subs, "side": side, "dots": None})
                whole |= m
    if not shapes:
        return None
    ys, xs = np.nonzero(whole)
    edge = col - 3 if side == "l" else col + 3
    near = ys[np.abs(xs - edge) <= 2]
    top = float(near.min()) if len(near) else float(ys.min())
    inner = (edge + (-0.03 * w * k if side == "l" else 0.03 * w * k))
    shoulder = np.array([(inner - 2) / k + bb[0], (top - 2) / k + bb[1] + 0.07 * h])
    hand = np.array([(float(xs.mean()) - 2) / k + bb[0], (float(ys.max()) - 2) / k + bb[1] - 0.06 * h])
    return {"id": f"sleeve-{side}", "group": f"sleeve-{side}", "kind": "arm", "name": "the shoulder and sleeve, cut from the torso",
            "src": "cut from " + ", ".join(p["src"] for p in src), "z": max(p["z"] for p in src) + 0.5, "shapes": shapes,
            "on": "", "state": None, "slot": f"arm-{side}", "stub": {"shoulder": shoulder, "hand": hand}}


# ================================================================== the shadow, drawn again for the new outline
def _shift(m: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(m)
    h, w = m.shape
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    out[yd, xd] = m[ys, xs]
    return out


def _shadow(shapes, base: dict, k: float) -> str:
    """The artist's shadow is the figure's outline shifted aside. For a new figure it is made the same way from the
    new outline: as rows of round dots when the look prints it as a halftone (a dashed stroke, no <pattern>), else as
    one flat shape."""
    from reelgen.looktrace import tidy
    off, dots = base.get("shadow"), base.get("dots")
    part = next((p for p in base["parts"] if p["kind"] == "shadow"), None)
    if not off or part is None:
        return ""
    s = 2
    size = (CANVAS[0] * s, CANVAS[1] * s)
    fig = _mask(shapes, size, s)
    moved = _shift(fig, int(round(off["dx"] * k * s)), int(round(off["dy"] * k * s)))
    if not dots:
        subs = tidy._trace_mask(moved & ~tidy._ero(fig, 3), 0.0, 0.0, 6, 1.2, 2.0, 1 / s)
        d = _d([_refit(q, 0.5) for q in subs], 1)
        return f'<g id="shadow"><path d="{d}" fill="{part["colour"]}"/></g>' if d else ""
    period = dots["period"] * k
    show = moved & ~tidy._ero(fig, max(1, int(round(0.8 * period * s))))
    near = tidy._dil(fig, max(1, int(round(1.6 * period * s))))
    rows = {"near": [], "far": []}
    y = period / 2
    while y < CANVAS[1]:
        xs = np.arange(period / 2, CANVAS[0], period)
        iy = min(size[1] - 1, int(y * s))
        ix = np.minimum(size[0] - 1, (xs * s).astype(int))
        on = show[iy, ix]
        cls = np.where(near[iy, ix], 1, 2) * on                  # 0 = no dot, 1 = near the figure, 2 = far
        j = 0
        while j < len(xs):
            if cls[j] == 0:
                j += 1
                continue
            e = j
            while e + 1 < len(xs) and cls[e + 1] == cls[j]:
                e += 1
            rows["near" if cls[j] == 1 else "far"].append(f"M{_fmt(xs[j], 1)} {_fmt(y, 1)}h{_fmt(xs[e] - xs[j] + 0.01, 2)}")
            j = e + 1
        y += period
    out = ""
    for name, r in (("near", dots["r_near"]), ("far", dots["r_far"])):
        if rows[name]:
            out += (f'<path d="{"".join(rows[name])}" fill="none" stroke="{dots["fill"]}" stroke-width="{_fmt(2 * r * k, 2)}" '
                    f'stroke-linecap="round" stroke-dasharray="0 {_fmt(period, 2)}"/>')
    return f'<g id="shadow">{out}</g>' if out else ""


# ================================================================== the kit's groups
def _gid(name: str, used: set) -> str:
    g = re.sub(r"[^a-z0-9-]+", "-", str(name).lower()).strip("-") or "part"
    if g in RESERVED or g[0].isdigit():
        g = "p-" + g
    n, out = 2, g
    while out in used:
        out, n = f"{g}-{n}", n + 1
    used.add(out)
    return out


def _xy(p) -> str:
    return f"{_fmt(min(max(float(p[0]), 0.0), CANVAS[0]), 1)} {_fmt(min(max(float(p[1]), 0.0), CANVAS[1]), 1)}"


def _emit(node: dict, grads: list, tol: float, prec: int, count: list, smooth: float = 1.0) -> str:
    if "raw" in node:
        return node["raw"]
    if "shapes" in node:
        out = ""
        for s in node["shapes"]:
            subs = [_refit(q, tol, smooth) for q in s["subs"]]
            d = _d(subs, prec)
            if not d:
                continue
            fill = s["fill"]
            if s.get("grad"):
                grads.append(s["grad"])
                fill = f"url(#g{len(grads)})"
            count[0] += 1
            count[1] += sum(len(q) for q in subs)
            out += f'<path d="{d}" fill="{fill}"/>'
        return out
    inner = "".join(_emit(kid, grads, tol, prec, count, smooth) for kid in node["kids"])
    attrs = "".join(f' {a}="{v}"' for a, v in node["attrs"].items() if v is not None)
    return f"<g{attrs}>{inner}</g>" if inner or node.get("keep") else ""


def _g(gid: str, kids: list, **attrs) -> dict:
    return {"attrs": {"id": gid, **{a.replace("_", "-"): v for a, v in attrs.items()}}, "kids": kids}


def _changes(parts: list[dict], base: dict) -> dict:
    """For hair, headwear, glasses and clothes: is it still the donor's own? "same" means a donor part of that group
    was kept in place with its colour and size; anything else is "changed", "removed", "added" or "none". Also
    "skin" (changed | kept), "hidden" (eyes or mouth covered by another part) and "head_top" (drawn | covered | cut:
    a skull that ends where the donor's hat began, with nothing over the cut)."""
    out = {}
    theirs_all = {p["id"]: p for p in base["parts"]}
    for label, kinds in PERSON.items():
        theirs = [p for p in base["parts"] if p["kind"] in kinds]
        ours = [p for p in parts if p["kind"] in kinds]
        if not theirs:
            out[label] = "added" if ours else "none"
            continue
        if not ours:
            out[label] = "removed"
            continue
        same = []
        for o in ours:
            t = theirs_all.get(o["src"].split("/", 1)[-1]) if o["src"].startswith(base["id"] + "/") and "#" not in o["src"] else None
            if t is None or t["kind"] not in kinds:
                continue
            b = _box(o["shapes"])
            tw, th = t["box"][2] - t["box"][0], t["box"][3] - t["box"][1]
            reshaped = abs((b[2] - b[0]) / max(tw, 1) - 1) > 0.12 or abs((b[3] - b[1]) / max(th, 1) - 1) > 0.12
            repainted = float(np.linalg.norm(_part_rgb(o["shapes"]) - _rgb(t["colour"]))) >= 45
            if not (reshaped or repainted):
                same.append(o["id"])
        out[label] = "same: " + ", ".join(same) if same else "changed"
    skull_t = next((p for p in base["parts"] if p["kind"] in SKULL), None)
    skull_o = next((p for p in parts if p["kind"] in SKULL), None)
    if skull_t and skull_o:
        out["skin"] = "changed" if np.linalg.norm(_part_rgb(skull_o["shapes"]) - _rgb(skull_t["colour"])) >= 25 else "kept"
    hidden = []
    for kind in ("eyes", "mouth"):                               # a face needs its eyes and mouth in view
        mine = [p for p in parts if p["kind"] == kind and p.get("state") in (None, "closed")]
        shapes = [s for p in mine for s in p["shapes"]]
        b = _box(shapes)
        if not b:
            continue
        over = [(p, s) for p in parts if p["z"] > max(q["z"] for q in mine) and p["kind"] not in (kind, "glasses")
                for s in p["shapes"]]                              # glasses sit over eyes by design
        k = min(1.0, 240.0 / max(b[2] - b[0], b[3] - b[1], 1.0))
        size = (int((b[2] - b[0]) * k) + 3, int((b[3] - b[1]) * k) + 3)
        to = sp.affine(k, 0, 0, k, 1 - b[0] * k, 1 - b[1] * k)
        m = _mask([_mv(s, to) for s in shapes], size, 1.0)
        near = [(p, s) for p, s in over if (ob := _box([s])) and ob[2] > b[0] and ob[0] < b[2] and ob[3] > b[1] and ob[1] < b[3]]
        cover = _mask([_mv(s, to) for _, s in near], size, 1.0) if near else np.zeros_like(m)
        if m.sum() and (m & cover).sum() / m.sum() > 0.6:
            hidden.append(f"the {kind} {'are' if kind == 'eyes' else 'is'} behind "
                          + ", ".join(sorted({p["id"] for p, _ in near})[:3]))
    if hidden:
        out["hidden"] = hidden
    if skull_o:
        out["head_top"] = "drawn"
        if skull_o.get("cut_top"):
            over = [s for p in parts if p is not skull_o and p["z"] > skull_o["z"] and p["kind"] in HEAD_KINDS + RIDERS
                    for s in p["shapes"]]
            _, above, _ = _top_edge([s for s in skull_o["shapes"] if s["role"] == "base"], over)
            out["head_top"] = "covered" if above >= 0.8 else "cut"
    return out


def _head_setup(parts: list[dict], notes: list[str]) -> tuple:
    """The head's parts back to front, its skull and the skull's box. Brows are made when nobody drew any (they are
    added to `parts`)."""
    head = sorted((p for p in parts if p["slot"] == "head"), key=lambda p: p["z"])
    if not head:
        raise RecipeError("the character has no head parts")
    skulls = [p for p in head if p["kind"] in SKULL]
    skull = max(skulls, key=lambda p: sum(abs(_poly_area(sp.flatten(q, 2))) for s in p["shapes"] for q in s["subs"])) if skulls else None
    sb = _box(skull["shapes"]) if skull else _union(_box(p["shapes"]) for p in head)
    eyes = [p for p in head if p["kind"] == "eyes"]
    if not eyes:
        raise RecipeError("the character has no eyes")
    if not any(p["kind"] == "brows" for p in head):
        made = []
        dark = min((_shape_rgb(s) for p in head if p["kind"] in ("eyes", "hair", "facial-hair") for s in p["shapes"]), key=_lum)
        for side, shapes in _each_side(eyes[0]):
            b = _box(shapes)
            c = _mid(b)
            made.append({**_mv(_copy(shapes[0]), sp.about(c[0], c[1], 1.15, 0.26, 0, 0, -0.95 * (b[3] - b[1]))),
                         "fill": sp.rgb_hex(dark), "grad": None, "role": "base"})
        brow = {"id": "brows", "group": "brows", "kind": "brows", "name": "brows", "src": eyes[0]["src"] + " (flattened)",
                "z": max(p["z"] for p in eyes) + 0.5, "shapes": made, "on": "", "state": None, "slot": "head"}
        parts.append(brow)
        head.append(brow)
        head.sort(key=lambda p: p["z"])
        notes.append("no donor part is a brow: the brows are the eye shapes, flattened and raised")
    return head, skull, sb


def _head_node(front: list[dict], part_node, listing: list, pivot: str) -> dict:
    """The kit's #head group from head parts in back-to-front order: what lies between the first and the last
    feature goes into #face, with #brows, #eyes > #eye-l, #eye-r and one group per mouth state."""
    feat = [i for i, p in enumerate(front) if p["kind"] in FEATURES]
    lo, hi = min(feat), max(feat)
    brows_node, eyes_node = _g("brows", [{"shapes": []}]), None
    eye = {"l": [], "r": []}
    face_kids: list[dict] = []
    for p in front[lo:hi + 1]:
        if p["kind"] == "brows":
            if not brows_node["kids"][0]["shapes"]:
                face_kids.append(brows_node)
            brows_node["kids"][0]["shapes"] += p["shapes"]
            listing.append({"id": "brows", "kind": "brows", "slot": "head", "from": p["src"]})
        elif p["kind"] == "eyes":
            if eyes_node is None:
                eyes_node = _g("eyes", [_g("eye-l", [{"shapes": eye["l"]}]), _g("eye-r", [{"shapes": eye["r"]}])])
                face_kids.append(eyes_node)
            mid = _mid(_box(p["shapes"]))[0]
            for s in p["shapes"]:
                eye[s["side"] or ("l" if _mid(_box([s]))[0] < mid else "r")].append(s)
            listing.append({"id": "eyes", "kind": "eyes", "slot": "head", "from": p["src"]})
        elif p["state"]:
            face_kids.append(part_node(p, f'mouth-{p["state"]}', opacity=None if p["state"] == "closed" else "0"))
        else:
            face_kids.append(part_node(p))
    for a, b in (("l", "r"), ("r", "l")):
        if not eye[a]:                                           # one eye drawn: both groups hold it, so a blink still reads
            eye[a] += [_copy(s) for s in eye[b]]
    return _g("head", [part_node(p) for p in front[:lo]] + [_g("face", face_kids)] + [part_node(p) for p in front[hi + 1:]],
              data_pivot=pivot)


def _assemble(parts: list[dict], r: dict, base: dict, notes: list[str], max_bytes: int) -> dict:
    frames = base["frames"]
    hw = frames["hw"]
    body_cx = _mid(frames["body"])[0]
    changes = _changes(parts, base)

    # ---- limbs: one working part per side; legs only when every leg part has a left and a right
    legs_ok = all({s for s, _ in _each_side(p)} == {"l", "r"} for p in parts if p["slot"] == "leg") and \
        any(p["slot"] == "leg" for p in parts)
    work: list[dict] = []
    for p in parts:
        if p["slot"] == "leg" and not legs_ok:
            p["slot"] = "body"
        if p["slot"] in ("arm", "leg"):
            for side, shapes in _each_side(p):
                side = side or ("l" if _mid(_box(shapes))[0] < body_cx else "r")
                work.append({**p, "id": f'{p["id"]}-{side}', "shapes": shapes, "slot": f'{p["slot"]}-{side}'})
        else:
            work.append(p)
    parts = work
    for side in "lr":
        if not any(p["slot"] == f"arm-{side}" and p["kind"] in ARM_KINDS for p in parts):
            stub = _stub(parts, side, hw)
            if stub is None:
                raise RecipeError("the character has no arm and no torso to cut a shoulder from")
            parts.append(stub)
            notes.append(f"arm-{side} is the shoulder and sleeve cut from the torso: the donor has no arm on that side")

    # ---- head: its skull, a hidden run of neck under it, brows if nobody drew any
    head, skull, sb = _head_setup(parts, notes)
    necks = [p for p in parts if p["kind"] == "neck" and p["slot"] == "body"]
    for nk in necks:
        first = next((s for s in nk["shapes"] if s["role"] == "base"), nk["shapes"][0])
        nk["shapes"].insert(0, _mv(_copy(first), sp.affine(1, 0, 0, 1, 0, -0.2 * (sb[3] - sb[1]))))
    nb = _union(_box(p["shapes"]) for p in necks)
    pivot_head = np.array([(_mid(sb)[0] + _mid(nb)[0]) / 2 if nb else _mid(sb)[0], sb[3] - (0.1 if nb else 0.04) * (sb[3] - sb[1])])

    # ---- joints, measured before the drawing is scaled onto the canvas
    arms = {side: sorted((p for p in parts if p["slot"] == f"arm-{side}"), key=lambda p: p["z"]) for side in "lr"}
    legs = {side: sorted((p for p in parts if p["slot"] == f"leg-{side}"), key=lambda p: p["z"]) for side in "lr"}
    arm_rig = {side: _arm_rig(arms[side], frames) for side in "lr"}
    leg_rig = {side: _leg_rig(legs[side]) for side in "lr"} if legs_ok else {}

    # ---- onto the canvas: centred, standing on the ground line
    solid = [s for p in parts for s in p["shapes"]]
    bb = _box(solid)
    shadow_on = bool(r["shadow"] and base.get("shadow") and any(p["kind"] == "shadow" for p in base["parts"]))
    parts = [p for p in parts if p["kind"] != "shadow"]
    solid = [s for p in parts for s in p["shapes"]]
    bb = _box(solid)
    full = bb
    if shadow_on:
        o = base["shadow"]
        full = _union([bb, (bb[0] + o["dx"], bb[1] + o["dy"], bb[2] + o["dx"], bb[3] + o["dy"])])
    k = min((CANVAS[0] - 2 * MARGIN[0]) / (full[2] - full[0]), (GROUND[1] - MARGIN[1]) / (full[3] - full[1]))
    tx, ty = GROUND[0] - k * (full[0] + full[2]) / 2, GROUND[1] - k * full[3]
    fit = sp.affine(k, 0, 0, k, tx, ty)
    for p in parts:
        _apply(p, fit)

    def pt(v):
        return fit(np.array([v], dtype=np.float64))[0]

    # ---- groups, back to front
    used: set = set()
    listing = []

    def part_node(p: dict, gid: str | None = None, **attrs) -> dict:
        g = _gid(gid or p["id"], used) if gid is None else gid
        listing.append({"id": g, "kind": p["kind"], "slot": p["slot"], "from": p["src"]})
        return _g(g, [{"shapes": p["shapes"]}], **attrs)

    skull_z = skull["z"] if skull else head[0]["z"]
    bodies = [p for p in parts if p["slot"] == "body"]
    back = [p for p in head if p["z"] < skull_z and any(p["z"] < q["z"] < skull_z for q in bodies)]
    front = [p for p in head if p not in back]
    head_node = _head_node(front, part_node, listing, _xy(pt(pivot_head)))

    seq: list[tuple[float, dict]] = [(p["z"], part_node(p)) for p in bodies + back]
    seq.append((skull_z, head_node))
    rig = {"viewbox": list(CANVAS), "ground": list(GROUND), "scale": round(k, 4), "bust": not legs_ok,
           "pivots": {"body": list(GROUND), "head": [round(float(v), 1) for v in pt(pivot_head)]}, "arms": {}, "legs": {}}
    for side in "lr":
        ar = arm_rig[side] or {}
        pts = {name: pt(v) for name, v in ar.items() if name != "joint"}
        kids, hand_shapes = [], []
        for p in arms[side]:
            if p["kind"] == "hand":
                hand_shapes += p["shapes"]
                listing.append({"id": f"hand-{side}", "kind": "hand", "slot": p["slot"], "from": p["src"]})
                if not any(kid.get("attrs", {}).get("id") == f"hand-{side}" for kid in kids):
                    kids.append(_g(f"hand-{side}", [{"shapes": hand_shapes}]))
            else:
                kids.append(part_node(p))
        attrs = {"data_pivot": _xy(pts["pivot"]), "data_joint": ar.get("joint")}
        for name in ("shoulder", "elbow", "wrist", "hand"):
            if name in pts:
                attrs[f"data_{name}"] = _xy(pts[name])
        seq.append((max(p["z"] for p in arms[side]), _g(f"arm-{side}", kids, **attrs)))
        rig["pivots"][f"arm-{side}"] = [round(float(v), 1) for v in pts["pivot"]]
        rig["arms"][side] = {"joint": ar.get("joint"), **{n: [round(float(v), 1) for v in q] for n, q in pts.items() if n != "pivot"}}
    for side in "lr" if legs_ok else "":
        lr = leg_rig.get(side)
        if not lr:
            continue
        pts = {name: pt(v) for name, v in lr.items()}
        kids, shoe = [], []
        for p in legs[side]:
            if p["kind"] == "feet":
                shoe += p["shapes"]
                listing.append({"id": f"shoe-{side}", "kind": "feet", "slot": p["slot"], "from": p["src"]})
                if not any(kid.get("attrs", {}).get("id") == f"shoe-{side}" for kid in kids):
                    kids.append(_g(f"shoe-{side}", [{"shapes": shoe}]))
            else:
                kids.append(part_node(p))
        seq.append((min(p["z"] for p in legs[side]), _g(f"leg-{side}", kids, data_pivot=_xy(pts["pivot"]), data_ankle=_xy(pts["ankle"]))))
        rig["legs"][side] = {n: [round(float(v), 1) for v in q] for n, q in pts.items() if n != "pivot"}
    seq.sort(key=lambda t: t[0])
    waist = None
    if legs_ok:
        waist = round(float(min(_box(p["shapes"])[1] for side in "lr" for p in legs[side] if p["kind"] == "legs" or True)), 1)
        rig["waist"] = waist
    shadow = _shadow([s for p in parts for s in p["shapes"] if s["role"] == "base"], base, k) if shadow_on else ""
    body_node = _g("body", ([{"raw": shadow}] if shadow else []) + [node for _, node in seq],
                   data_pivot=f"{GROUND[0]} {GROUND[1]}", data_waist=_fmt(waist, 1) if waist is not None else None)

    svg, stats = "", {}
    for tol, smooth, prec in SIZE_STEPS:
        grads: list = []
        count = [0, 0]
        inner = _emit(body_node, grads, tol, prec, count, smooth)
        defs = "".join(
            f'<linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x1="{_fmt(g["p"][0][0], 1)}" y1="{_fmt(g["p"][0][1], 1)}" '
            f'x2="{_fmt(g["p"][1][0], 1)}" y2="{_fmt(g["p"][1][1], 1)}"><stop offset="0" stop-color="{g["stops"][0]}"/>'
            f'<stop offset="1" stop-color="{g["stops"][1]}"/></linearGradient>' for i, g in enumerate(grads, 1))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CANVAS[0]} {CANVAS[1]}">'
               f'{"<defs>" + defs + "</defs>" if defs else ""}{inner}</svg>')
        stats = {"bytes": len(svg.encode("utf-8")), "paths": count[0], "points": count[1], "tolerance": tol,
                 "smooth": smooth, "decimals": prec}
        if stats["bytes"] <= max_bytes:
            break
    if stats["tolerance"] > SIZE_STEPS[min(2, len(SIZE_STEPS) - 1)][0]:
        notes.append(f"outlines were simplified to within {stats['tolerance']:g} units to fit {max_bytes} bytes")
    return {"svg": svg, "recipe": r, "base": base["id"], "paper": base["paper"], "rig": rig, "parts": listing,
            "changes": changes, "notes": notes, "stats": stats}


def run_recipe(recipe: dict, ds: list[dict], *, max_bytes: int = MAX_BYTES) -> dict:
    """Build the character a recipe describes. Returns {"svg" (kit contract, 600 x 900), "rig" (pivots and joints),
    "parts" (each group and the traced part it came from), "changes" (see _changes), "notes" (what code had to
    derive), "stats", "paper", "base", "recipe" (normalised)}. Raises RecipeError when the recipe cannot run."""
    parts, r, base, notes = build_parts(recipe, ds)
    return _assemble(parts, r, base, notes, max_bytes)


def build_parts(recipe: dict, ds: list[dict]) -> tuple:
    """A recipe carried out on the traced parts, before anything is laid out on the kit's canvas: (parts, the
    normalised recipe, the base donor, notes). The parts are in the base donor's own coordinates; each has "id",
    "kind", "slot" (head | body | arm | leg | arm-l ...), "z", "src" and "shapes". `run_recipe` turns them into the
    bust; `body.stand` into a full standing figure."""
    probs = recipe_problems(recipe, ds)
    if probs:
        raise RecipeError("; ".join(probs))
    r = normalise(recipe)
    by = {d["id"]: d for d in ds}
    base = by[r["base"]]
    frames, notes = base["frames"], []
    parts = [_take(base, p) for p in base["parts"] if p["id"] not in r["drop"] and p["kind"] != "text"]
    _scrub(parts, [p for p in base["parts"] if p["id"] in r["drop"] or p["kind"] == "text"], base)
    for u in r["use"]:
        _use(parts, u, by, base)
    parts = [p for p in parts if p["kind"] != "text"]
    _mouth_states(parts, r, by, base, notes)
    for p in parts:
        _ensure_sides(p, frames)
    _slots(parts, frames)
    for e in r["edits"]:
        _edit(parts, e, frames["hw"])
    _handles(parts, r["handles"], frames)
    for c in r["recolour"]:
        _paint(parts, c, base)
    return parts, r, base, notes


# ================================================================== reading a character drawing back
_KAPPA = 0.5522847498


def _poly_sub(pts) -> np.ndarray:
    pts = [np.asarray(p, dtype=np.float64) for p in pts]
    out = [pts[0]]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        out += [a + (b - a) / 3, a + 2 * (b - a) / 3, b]
    return np.array(out)


def _el_subs(el) -> list[np.ndarray]:
    tag = el.tag.rsplit("}", 1)[-1]

    def f(name: str, default: float = 0.0) -> float:
        return _num(el.get(name), default)

    try:
        if tag == "path":
            return [q for q in sp.parse_d(el.get("d", "")) if len(q) >= 4]
        if tag in ("circle", "ellipse"):
            cx, cy = f("cx"), f("cy")
            rx, ry = (f("r"), f("r")) if tag == "circle" else (f("rx"), f("ry"))
            kx, ky = rx * _KAPPA, ry * _KAPPA
            return [np.array([[cx + rx, cy], [cx + rx, cy + ky], [cx + kx, cy + ry], [cx, cy + ry], [cx - kx, cy + ry],
                              [cx - rx, cy + ky], [cx - rx, cy], [cx - rx, cy - ky], [cx - kx, cy - ry], [cx, cy - ry],
                              [cx + kx, cy - ry], [cx + rx, cy - ky], [cx + rx, cy]])] if rx > 0 and ry > 0 else []
        if tag == "rect":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            return [_poly_sub([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])] if w > 0 and h > 0 else []
        if tag in ("polygon", "polyline"):
            nums = [float(v) for v in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", el.get("points", ""))]
            pts = list(zip(nums[0::2], nums[1::2]))
            return [_poly_sub(pts)] if len(pts) >= 3 else []
    except ValueError:
        pass
    return []


def _leaves(svg: str):
    """(filled shapes with the ids of the groups they sit in, groups {id: {"pivot"}}) of a character drawing."""
    root = ET.fromstring(svg)
    leaves, groups = [], {}

    def walk(el, chain, hidden):
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if tag == "defs":
            return
        if svgkit._hidden(el):
            hidden = el.get("id") or hidden or "?"
        if tag in ("g", "svg"):
            gid = el.get("id")
            if gid:
                chain = chain + [gid]
                groups[gid] = {"pivot": svgkit.parse_xy(el.get("data-pivot"))}
            for kid in el:
                walk(kid, chain, hidden)
        elif tag in svgkit.SHAPES and el.get("fill") != "none":
            subs = _el_subs(el)
            if subs:
                leaves.append({"subs": subs, "chain": chain, "hidden": hidden})

    walk(root, [], None)
    return leaves, groups


def _group_box(leaves, gid: str) -> tuple | None:
    return _box([leaf for leaf in leaves if gid in leaf["chain"]])


def _acts(leaves, groups) -> list[tuple[str, dict]]:
    """The acting the kit does to a cast drawing, as (name, pose). A pose: {"move": {group: point function},
    "show": [groups], "hide": [groups], "svg": {group: transform attribute}}."""
    def pivot(g):
        return (groups.get(g) or {}).get("pivot") or _mid(_group_box(leaves, g) or (0, 0, 0, 0))

    def turn(g, deg):
        x, y = pivot(g)
        return {"move": {g: sp.about(x, y, 1, 1, deg)}, "svg": {g: f"rotate({deg} {_fmt(x, 1)} {_fmt(y, 1)})"}}

    blink = {"move": {}, "svg": {}}
    for g in ("eye-l", "eye-r"):
        b = _group_box(leaves, g)
        if b:
            x, y = _mid(b)
            blink["move"][g] = sp.about(x, y, 1, 0.1)
            blink["svg"][g] = f"translate({_fmt(x, 1)} {_fmt(y, 1)}) scale(1 .1) translate({_fmt(-x, 1)} {_fmt(-y, 1)})"
    return [("rest", {}), ("blink", blink),
            ("brows up", {"move": {"brows": sp.affine(1, 0, 0, 1, 0, -14)}, "svg": {"brows": "translate(0 -14)"}}),
            ("mouth half", {"show": ["mouth-half"], "hide": ["mouth-closed"]}),
            ("mouth open", {"show": ["mouth-open"], "hide": ["mouth-closed"]}),
            ("arm raise left", turn("arm-l", 70)), ("arm raise right", turn("arm-r", -70)),
            ("head tilt", turn("head", 8))]


def _posed_mask(leaves, pose: dict, scale: float = 1.0) -> np.ndarray:
    size = (int(CANVAS[0] * scale), int(CANVAS[1] * scale))
    out = np.zeros((size[1], size[0]), dtype=bool)
    show, hide, move = pose.get("show", ()), pose.get("hide", ()), pose.get("move", {})
    for leaf in leaves:
        if (leaf["hidden"] and leaf["hidden"] not in show) or any(g in hide for g in leaf["chain"]):
            continue
        subs = leaf["subs"]
        for g in reversed(leaf["chain"]):
            if g in move:
                subs = [np.asarray(move[g](q.copy())) for q in subs]
        out |= sp.raster({"subs": subs}, size, scale, steps=4)
    return out


def check_character(svg: str, *, changes: dict | None = None) -> list[str]:
    """Problems of a built character ([] = fit for the cast). The kit's own validator (ids, structure, size), nothing
    outside the canvas, pivots on their parts, the three mouths in one place, and the acting sheet's poses with no
    tearing: no gap opening inside the figure and no part coming loose. With `changes` (from run_recipe) it also
    insists that the hair, headwear, glasses and clothes are not the donor's own."""
    from reelgen.looktrace import tidy
    probs = list(svgkit.validate_svg(svg, CANVAS))
    try:
        leaves, groups = _leaves(svg)
    except ET.ParseError:
        return probs
    seen = [leaf for leaf in leaves if not leaf["hidden"]]
    box = _box(seen)
    if box is None:
        return probs + ["nothing is drawn"]
    if box[0] < -0.5 or box[1] < -0.5 or box[2] > CANVAS[0] + 0.5 or box[3] > CANVAS[1] + 0.5:
        probs.append(f"the drawing reaches outside the canvas (x {box[0]:.0f} to {box[2]:.0f}, y {box[1]:.0f} to {box[3]:.0f})")
    for g in ("arm-l", "arm-r", "head"):
        b, pv = _group_box(leaves, g), (groups.get(g) or {}).get("pivot")
        if b and pv and not (b[0] - 40 <= pv[0] <= b[2] + 40 and b[1] - 40 <= pv[1] <= b[3] + 40):
            probs.append(f"#{g} data-pivot {pv[0]:.0f},{pv[1]:.0f} is more than 40 units from its drawing")
    hb = _group_box(leaves, "head")
    tops = [(_group_box(leaves, f"mouth-{s}"), s) for s in MOUTH_STATES]
    if hb and all(b for b, _ in tops):
        hw, ref = hb[2] - hb[0], tops[0][0]
        for b, s in tops[1:]:
            if abs(_mid(b)[0] - _mid(ref)[0]) > 0.12 * hw or abs(b[1] - ref[1]) > 0.12 * hw:
                probs.append(f"#mouth-{s} is not where #mouth-closed is")
    el, er = _group_box(leaves, "eye-l"), _group_box(leaves, "eye-r")
    if el and er and _mid(el)[0] > _mid(er)[0] + 1:
        probs.append("#eye-l is to the right of #eye-r (l is the viewer's left)")
    if any(g not in groups for g in svgkit.REQUIRED_PARTS):
        return probs
    rest = _posed_mask(leaves, {})
    area = max(int(rest.sum()), 1)
    pieces = sum(1 for c in tidy._components(rest) if c.sum() >= 0.004 * area)
    if pieces > 1:
        probs.append(f"at rest the figure is in {pieces} separate pieces: something floats free of the body")
    for name, pose in _acts(leaves, groups)[1:]:
        m = _posed_mask(leaves, pose)
        torn = rest & ~m & tidy._fill_holes(m)
        if torn.sum() > 0.0015 * area:
            probs.append(f"{name}: a gap opens inside the figure ({100 * torn.sum() / area:.1f}% of it)")
        if sum(1 for c in tidy._components(m) if c.sum() >= 0.004 * area) > pieces:
            probs.append(f"{name}: a part comes loose from the figure")
    for h in (changes or {}).get("hidden") or []:
        probs.append(f"{h}: move that part, layer it under the face, or drop it")
    if (changes or {}).get("head_top") == "cut":
        probs.append("the top of the head is a straight cut: the donor's head was never drawn under its hat. Cover it "
                     "with hair or headwear that sits down on the head")
    for label in PERSON:
        if str((changes or {}).get(label, "")).startswith("same"):
            probs.append(f"the {label} are the donor's own ({changes[label][6:]}): replace, restyle or drop them, "
                         "the result must be another person")
    return probs


# ================================================================== pictures: acting sheet and line-up
def _posed_svg(svg: str, pose: dict) -> str:
    out = svg
    for g, tr in (pose.get("svg") or {}).items():
        out = re.sub(rf'<g id="{re.escape(g)}"', f'<g id="{g}" transform="{tr}"', out, count=1)
    for g in pose.get("show", ()):
        out = re.sub(rf'(<g id="{re.escape(g)}"[^>]*?) opacity="0"', r"\1", out, count=1)
    for g in pose.get("hide", ()):
        out = re.sub(rf'<g id="{re.escape(g)}"', f'<g id="{g}" opacity="0"', out, count=1)
    return out


def acting_sheet(svg: str, dest, *, paper: str = "#FFFFFF", tile: int = 360) -> Path:
    """One picture of the character doing what the kit will ask of it: rest, blink, brows up, the three mouths, each
    arm raised 70 degrees, the head tilted 8. Rendered by the browser, exactly as a reel would show it."""
    from reelgen.looktrace.render import svg_to_png
    leaves, groups = _leaves(svg)
    acts = _acts(leaves, groups)
    cols = 4
    rows = math.ceil(len(acts) / cols)
    b = _box([leaf for leaf in leaves if not leaf["hidden"]]) or (0.0, 0.0, float(CANVAS[0]), float(CANVAS[1]))
    pad = 0.16 * max(b[2] - b[0], b[3] - b[1])                   # room for a raised arm; a bust fills only the canvas foot
    view = (b[0] - pad, b[1] - pad, b[2] - b[0] + 2 * pad, b[3] - b[1] + 2 * pad)
    tw, th, label = tile, int(tile * view[3] / view[2]), 34
    w, h = cols * tw, rows * (th + label)
    lum = _lum(_rgb(paper))
    ink = "#1A1714" if lum > 140 else "#F4EFE8"
    body = ""
    for i, (name, pose) in enumerate(acts):
        x, y = (i % cols) * tw, (i // cols) * (th + label)
        one = svgkit.prefix_ids(_posed_svg(svg, pose), f"t{i}")
        one = re.sub(r"<svg\b[^>]*>", f'<svg x="{x}" y="{y + label}" width="{tw}" height="{th}" '
                     f'viewBox="{view[0]:.1f} {view[1]:.1f} {view[2]:.1f} {view[3]:.1f}">', one, count=1)
        body += f'<text x="{x + 12}" y="{y + 24}" font-family="ReelGrotesk, sans-serif" font-size="19" fill="{ink}">{name}</text>{one}'
    sheet = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">{body}</svg>'
    return svg_to_png(sheet, dest, w, h, background=paper)


def _font(size: int):
    for f in ("assets/fonts/BricolageGrotesque.ttf", "assets/fonts/Poppins-ExtraBold.ttf"):
        if (ROOT / f).is_file():
            return ImageFont.truetype(str(ROOT / f), size)
    return ImageFont.load_default()


SAME_ARTIST = ("`a` is an illustrator's drawing. `b` is a drawing of a different character. Ignore who is shown, the "
               "clothes, the hair and the colours. Judging only how it is drawn (how the head and body are built, the "
               "proportions, how shapes are shaded, the quality of the edges), `b` could have been drawn by the same "
               "illustrator as `a`.")
SAME_PERSON = "`a` and `b` show the same person or character (the same individual, not merely the same style)."
HAS_LOGO = "`b` shows a logo, a brand name or readable lettering."


def _framed(svg: str, margin: float = 0.06) -> tuple[str, float]:
    """(the drawing with its viewBox drawn in around the figure, that frame's width / height): a bust fills only
    the foot of the cast canvas, and a line-up should show the figure, not the canvas."""
    try:
        leaves, _ = _leaves(svg)
    except ET.ParseError:
        return svg, CANVAS[0] / CANVAS[1]
    b = _box([leaf for leaf in leaves if not leaf["hidden"]])
    if not b:
        return svg, CANVAS[0] / CANVAS[1]
    w, h = (b[2] - b[0]) * (1 + 2 * margin), (b[3] - b[1]) * (1 + 2 * margin)
    aspect = min(1.5, max(0.5, w / h))
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    x, y = (b[0] + b[2]) / 2 - w / 2, (b[1] + b[3]) / 2 - h / 2
    return re.sub(r'viewBox="[^"]*"', f'viewBox="{x:.1f} {y:.1f} {w:.1f} {h:.1f}"', svg, count=1), aspect


def lineup(candidates: list[dict], donor_crop, dest, *, ask=jev.ask, paper: str | None = None, height: int = 720) -> list[dict]:
    """The artist's original beside each candidate, as one picture for the creator to judge, each candidate with Jev's
    answers written under it: "same artist" (higher is better) and "same person" (lower is better: a candidate must
    be somebody else). `candidates`: [{"name", "svg", "paper"?, "note"?, "crop"? (the donor it is compared with;
    default the first original)}]; `donor_crop`: one picture or several. Returns one dict per candidate:
    {"name", "same_artist", "same_person", "logo"} (None where Jev could not be reached; `ask=None` skips Jev)."""
    from reelgen.looktrace.render import svg_to_png
    import tempfile
    dest = Path(dest)
    crops = list(donor_crop) if isinstance(donor_crop, (list, tuple)) else [donor_crop]
    refs = [Image.open(c).convert("RGB") for c in crops]
    tiles, scores = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for i, c in enumerate(candidates):
            bg = c.get("paper") or paper or "#FFFFFF"
            framed, aspect = _framed(c["svg"])
            tw = int(height * aspect)
            png = svg_to_png(framed, Path(tmp) / f"c{i}.png", tw * 2, height * 2, background=bg)
            im = Image.open(png).convert("RGB")
            tiles.append(im.resize((tw, height), Image.LANCZOS))
            s = {"name": c.get("name") or f"candidate {i + 1}", "same_artist": None, "same_person": None, "logo": None}
            if ask is not None:
                try:
                    ref = Image.open(c["crop"]).convert("RGB") if c.get("crop") else refs[0]
                    r = ask({"a": jev.IMG(ref, 1024), "b": jev.IMG(im, 1024)},
                            {"artist": jev.noul(SAME_ARTIST), "person": jev.noul(SAME_PERSON), "logo": jev.noul(HAS_LOGO)})
                    a = r.get("answers") or {}
                    for key, name in (("artist", "same_artist"), ("person", "same_person"), ("logo", "logo")):
                        v = a.get(key)
                        v = v.get("noul") if isinstance(v, dict) else v
                        s[name] = round(float(v), 2) if isinstance(v, (int, float)) else None
                except Exception as e:  # noqa: BLE001 - the picture is still worth having without the scores
                    s["error"] = str(e)[:200]
            scores.append(s)
    gap, top, foot = 16, 46, 64
    widths = [int(r.width * height / r.height) for r in refs]
    rw = sum(widths) + gap * (len(refs) - 1)
    out = Image.new("RGB", (gap + rw + gap + sum(im.width + gap for im in tiles), top + height + foot), (255, 255, 255))
    d = ImageDraw.Draw(out)
    big, small = _font(24), _font(19)
    x = gap
    for r, w in zip(refs, widths):
        out.paste(r.resize((w, height), Image.LANCZOS), (x, top))
        x += w + gap
    d.text((gap + 2, 10), "the artist's original" + ("s" if len(refs) > 1 else ""), fill=(26, 23, 20), font=big)
    x = rw + gap
    for im, s, c in zip(tiles, scores, candidates):
        x += gap
        out.paste(im, (x, top))
        d.text((x + 2, 10), s["name"], fill=(26, 23, 20), font=big)
        if s["same_artist"] is not None:
            line = f"same artist {s['same_artist']:.2f}   same person {s['same_person']:.2f}"
            if (s["logo"] or 0) >= 0.5:
                line += "   LOGO?"
        else:
            line = "not scored"
        d.text((x + 2, top + height + 6), line, fill=(26, 23, 20), font=small)
        if c.get("note"):
            d.text((x + 2, top + height + 32), str(c["note"])[:60], fill=(110, 104, 98), font=small)
        x += im.width
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.save(dest)
    return scores


# ================================================================== Claude writes the recipes
def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_STR, _NUMBER, _BOOL = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
RECIPE_SCHEMA = _obj({
    "id": _STR, "idea": _STR, "base": _STR, "drop": {"type": "array", "items": _STR},
    "use": {"type": "array", "items": _obj({
        "from": _STR, "as": _STR, "kind": _STR, "replace": _STR, "on": {"type": "string", "enum": ["", "head", "body", "arm-l", "arm-r"]},
        "over": _STR, "under": _STR, "keep": {"type": "array", "items": _NUMBER}, "scale": _NUMBER, "rotate": _NUMBER, "move_x": _NUMBER, "move_y": _NUMBER, "mirror": _BOOL})},
    "mouths": _obj({"closed": _STR, "half": _STR, "open": _STR}),
    "edits": {"type": "array", "items": _obj({"part": _STR, "scale_x": _NUMBER, "scale_y": _NUMBER, "rotate": _NUMBER,
                                             "move_x": _NUMBER, "move_y": _NUMBER, "mirror": _BOOL})},
    "handles": _obj({h: _NUMBER for h in HANDLES}),
    "recolour": {"type": "array", "items": _obj({"part": _STR, "to": _STR})},
    "shadow": _BOOL})
RECIPES_SCHEMA = _obj({"recipes": {"type": "array", "items": RECIPE_SCHEMA}})


def _for_claude(src: Path, dest: Path, side: int = 900) -> Path:
    im = Image.open(src).convert("RGB")
    k = min(1.0, side / max(im.size))
    if k < 1.0:
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    im.save(dest, "PNG")
    return dest


def write_recipes(brief: dict, ds: list[dict], *, llm, model: str, n: int = 3) -> list[dict]:
    """Ask Claude for `n` different edit recipes that turn the look's traced donors into the character of `brief`
    (a story bible character: id, name, role, age, look, palette, personality). Every recipe that comes back runs
    and passes check_character; what does not is sent back once with its problems. Returns normalised recipes."""
    import tempfile
    from reelgen.looktrace import PART_KINDS
    from reelgen.llm import LLMError
    chars = [d for d in ds if d["kind"] == "character"]
    if not chars:
        raise RecipeError("the look has no traced character to adapt")
    last: dict = {}
    inherent: dict[str, set] = {}

    def own_problems(base_id: str) -> set:
        """What the untouched donor already fails (a bust's arms, a loose hand): no recipe can mend that."""
        if base_id not in inherent:
            try:
                inherent[base_id] = set(check_character(run_recipe({"base": base_id}, ds)["svg"]))
            except RecipeError:
                inherent[base_id] = set()
        return inherent[base_id]

    def validate(data) -> None:
        recipes = data.get("recipes") if isinstance(data, dict) else None
        if not isinstance(recipes, list) or len(recipes) < n:
            raise ValueError(f"return {n} recipes")
        last["recipes"] = recipes
        ids = [str(r.get("id")) for r in recipes]
        if len(set(ids)) != len(ids):
            raise ValueError("give every recipe its own id")
        bad = []
        for r in recipes:
            try:
                built = run_recipe(r, ds)
            except RecipeError as e:
                bad.append(f'recipe "{r.get("id")}": {e}')
                continue
            for p in check_character(built["svg"], changes=built["changes"]):
                if "bytes" not in p and p not in own_problems(built["base"]):   # size is the runner's job
                    bad.append(f'recipe "{r.get("id")}": {p}')
        if bad:
            raise ValueError("\n".join(bad[:14]))

    with tempfile.TemporaryDirectory() as tmp:
        images = [_for_claude(d["picture"], Path(tmp) / f"{i}.png") for i, d in enumerate(chars[:8])
                  if d["picture"] and Path(d["picture"]).is_file()]
        variables = {
            "n": n, "brief": json.dumps(brief, ensure_ascii=False, indent=1), "catalogue": catalogue(ds),
            "pictures": "\n".join(f"{i + 1}. `{d['id']}`" for i, d in enumerate(chars[:8])),
            "part_kinds": ", ".join(PART_KINDS),
            "handles": "\n".join(f"- `{h}`: {lo:g} to {hi:g}" for h, (lo, hi) in HANDLES.items()),
        }
        try:
            data = llm.ask(PROMPT, variables, schema=RECIPES_SCHEMA, images=images, model=model, effort=EFFORT,
                           max_tokens=16000, validate=validate, retries=1)
        except LLMError:
            if not last.get("recipes"):
                raise
            data = {"recipes": [r for r in last["recipes"] if not recipe_problems(r, ds)]}   # what runs is still worth a look
            if not data["recipes"]:
                raise
    return [normalise(r) for r in data["recipes"][:max(n, 1)]]
