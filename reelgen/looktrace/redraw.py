"""Redraw a traced character with CLEAN shapes: the screenshot is only measured, nothing is traced.

    from reelgen.looktrace.redraw import redraw_subject, clean_svg, compare_picture
    data = redraw_subject("library/looks/in_a_nutshell/trace/r2-girl")     # also writes clean.json / clean.svg / clean.png

For every shape the tracer found (its mask says roughly where it is), find the real edge in the screenshot to a
fraction of a pixel and put the simplest clean shape through it: a circle, an oval, a rounded rectangle, or a smooth
curve with a few points (reelgen/looktrace/fit.py). Edges that lie under something drawn on top are left out, so a
face hidden under a fringe is still one whole clean shape. Left / right pairs are made exact mirror images when they
already nearly are. Soft edges (a blush) stay soft. A piece with a hole in it (a star drawn as an outline, the
letter 8, glasses) keeps the hole: the hole's edge is measured and fitted the same way and the piece is drawn as one
compound path with fill-rule evenodd.

The file contract of the result is the docstring of `redraw_subject`.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from reelgen.config import ROOT
from reelgen.looktrace import fit, tidy
from reelgen.looktrace import svgpath as sp
from reelgen.looktrace.render import svg_to_png

SPECK = 80            # px: smaller pieces are tracer noise, not shapes
SPECK_OVERLAY = 450   # a tone or feature smaller than this is a scrap of antialiasing along an edge, not a drawn shape
LONG_GAP = 60.0       # px: a stretch of edge this long with nothing found is really hidden; shorter gaps are curved through
FAINT = 0.35          # share of the outline with no edge although nothing covers it: the shape is too faint to measure
MIN_POINTS = 14       # edge points needed before a fit is trusted
SOFT = 5.0            # px of 10-90 % transition above which an edge is deliberately soft
PAIR_SHIFT = 5.0      # px: two shapes this close to being mirror images become exact mirror images
PAIR_SIZE = 0.08      # and this close in size
HOLE_LEAST = 60       # px: a smaller hole is noise
HOLE_FILLED = 0.5     # a hole that something painted later covers this much is not a hole: that thing fills it
SIDE = {None: 0, "": 0, "l": 1, "r": 2}


# ------------------------------------------------------------------ loading
def _load_subject(folder) -> dict:
    """A traced character as arrays: crop, per-shape masks (same order as model["shapes"]), label map."""
    folder = Path(folder)
    model = json.loads((folder / "model.json").read_text())
    rgb = np.asarray(Image.open(folder / "crop.png").convert("RGB"))
    h, w = rgb.shape[:2]
    kinds = {p["id"]: p.get("kind") for p in model["parts"]}
    shapes = []
    for i, s in enumerate(model["shapes"]):
        mask = sp.raster({"d": s["d"]}, (w, h))
        ys, xs = np.nonzero(mask)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else (0, 0, 0, 0)
        shapes.append({"i": i, "part": s["part"], "kind": kinds.get(s["part"]), "role": s.get("role"),
                       "fill": s["fill"], "d": s["d"], "side": s.get("side"), "mask": mask,
                       "area": int(mask.sum()), "box": box})
    labels_png = folder / "labels.png"
    labels = np.asarray(Image.open(labels_png).convert("L")) if labels_png.is_file() else np.zeros((h, w), np.uint8)
    return {"rgb": rgb, "size": (w, h), "paper": model.get("paper", "#ffffff"), "parts": model["parts"],
            "gradients": model.get("gradients", {}), "shapes": shapes, "labels": labels, "model": model}


def _stack_rank(sub: dict) -> list[tuple]:
    """Real paint order, as compose_svg draws it: part z, then unsided, then side l, then r, then index."""
    z = {p["id"]: p["z"] for p in sub["parts"]}
    return [(z[s["part"]], SIDE.get(s["side"], 0), s["i"]) for s in sub["shapes"]]


def _render_svg(svg_text, size, dest, *, background) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    svg_to_png(svg_text, dest, int(size[0]), int(size[1]), background)
    im = Image.open(dest)
    if im.size != tuple(size):                      # never hand back a different size
        im.crop((0, 0, size[0], size[1])).save(dest)
    return dest


def _rgb16(p) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.int16)


def _diff_stats(a_png, b_png, *, mask=None) -> dict:
    a, b = _rgb16(a_png), _rgb16(b_png)
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    d = np.abs(a[:h, :w] - b[:h, :w])
    d = d[np.asarray(mask, bool)[:h, :w]] if mask is not None else d.reshape(-1, 3)
    if len(d) == 0:
        return {"mean": 0.0, "changed": 0.0}
    return {"mean": float(d.mean() / 255.0), "changed": float((d.max(axis=1) > 24).mean())}


# ------------------------------------------------------------------ pieces and what covers them
def pieces(mask: np.ndarray, least: int = SPECK) -> list[np.ndarray]:
    """The connected pieces of a mask, biggest first, specks dropped."""
    out = [m for m in tidy._components(mask, limit=24) if int(m.sum()) >= least]
    return sorted(out, key=lambda m: -int(m.sum()))


def in_front(sub: dict) -> list[np.ndarray]:
    """Per shape: where a shape of ANOTHER part, painted later, covers the picture. A tone or feature of the same part
    does not hide the part's edge (the edge is still there, in the tone's colour), and the tracer's scraps along an
    outline would otherwise knock the outline out."""
    sh, (w, h) = sub["shapes"], sub["size"]
    rank = _stack_rank(sub)
    out = []
    for a in sh:
        m = np.zeros((h, w), bool)
        for b in sh:
            if b["part"] != a["part"] and rank[b["i"]] > rank[a["i"]]:
                x0, y0, x1, y1 = b["box"]
                m[y0:y1, x0:x1] |= b["mask"][y0:y1, x0:x1]
        out.append(m)
    return out


def _later(sub: dict, a: dict) -> np.ndarray:
    """Where ANY shape painted after `a` covers the picture (what could fill a hole of `a`)."""
    w, h = sub["size"]
    rank = _stack_rank(sub)
    m = np.zeros((h, w), bool)
    for b in sub["shapes"]:
        if rank[b["i"]] > rank[a["i"]]:
            x0, y0, x1, y1 = b["box"]
            m[y0:y1, x0:x1] |= b["mask"][y0:y1, x0:x1]
    return m


def holes_of(piece: np.ndarray, least: int = HOLE_LEAST) -> list[np.ndarray]:
    """The holes of a piece: connected regions of not-piece fully enclosed by it, at least `least` px, biggest first."""
    if not piece.any():
        return []
    enclosed = tidy._fill_holes(piece) & ~piece
    if int(enclosed.sum()) < least:
        return []
    return [h for h in tidy._components(enclosed, limit=12) if int(h.sum()) >= least]


# ------------------------------------------------------------------ measuring
def _thin(mask: np.ndarray, pts: np.ndarray, normals: np.ndarray, reach: float) -> np.ndarray:
    """Per outline point: True where the shape is so thin there (the tip of a spike) that a look across the edge also
    sees the opposite edge, so nothing measured there can be trusted."""
    h, w = mask.shape
    out = np.zeros(len(pts), bool)
    for i, ((x, y), (nx, ny)) in enumerate(zip(pts, normals)):
        for d in (0.6 * reach, 1.2 * reach, 1.8 * reach):
            xi, yi = int(round(x - nx * d)), int(round(y - ny * d))
            if not (0 <= xi < w and 0 <= yi < h) or not mask[yi, xi]:
                out[i] = True
                break
    return out


def found_edge(edge: dict, hidden: np.ndarray, mask: np.ndarray | None = None, reach: float = 7.0,
               across: np.ndarray | None = None) -> tuple[dict, float]:
    """The edge ready for fitting. A clean primitive is fitted only to the points that were really measured; a free
    curve runs through every point of the outline. Where nothing could be measured (under something drawn in front,
    where the colours on both sides are too close, or at the tip of a thin spike) the curve follows the tracer's own
    outline, shifted so that it meets the measured stretches on both sides without a step: a step is what made small
    faint shapes ragged. Also returns the share of the outline that is faint: not measured although nothing covers it.
    `across` (for a hole: the piece around it) is a second mask that must be thick on the far side of the edge."""
    raw, found = np.asarray(edge["pts"], float), np.asarray(edge["ok"], bool).copy()
    n = len(raw)
    h, w = hidden.shape
    lines = fit.outline(mask) if mask is not None else []
    base = np.asarray(lines[0], float) if lines else None      # the tracer's outline
    near = raw.copy()
    if base is not None and n:
        idx = np.linspace(0, len(base) - 1, n).round().astype(int)
        for i in range(n):
            seg = base[max(0, idx[i] - 8):min(len(base), idx[i] + 9)]
            near[i] = seg[int(np.argmin(((seg - raw[i]) ** 2).sum(axis=1)))]
        # the real edge is never far from where the tracer put it: a point further away found a NEIGHBOUR's edge
        found &= np.hypot(*(raw - near).T) <= max(4.0, 0.75 * reach)
    if mask is not None and n:
        found &= ~_thin(mask, raw, np.asarray(edge["normals"], float), reach)
        if across is not None:
            found &= ~_thin(across, raw, -np.asarray(edge["normals"], float), reach)
    # a few measured points alone in an unmeasured stretch are noise, not an edge
    if n >= 12 and found.any() and not found.all():
        i = 0
        while i < n:
            if found[i]:
                j = i
                while j < n and found[j]:
                    j += 1
                if j - i < 4 and not (i == 0 and found[-1]) and not (j == n and found[0]):
                    found[i:j] = False
                i = j
            else:
                i += 1
    faint = 0
    for (x, y), good in zip(raw, found):
        if good:
            continue
        xi, yi = int(np.clip(round(x), 3, w - 4)), int(np.clip(round(y), 3, h - 4))
        if not hidden[yi - 3:yi + 4, xi - 3:xi + 4].any():
            faint += 1
    pts = np.where(found[:, None], raw, near)
    if n >= 9 and found.any() and not found.all() and base is not None:
        shift = np.where(found[:, None], raw - near, 0.0)        # how far the real edge is from the tracer's, where known
        good = np.nonzero(found)[0]
        for i in np.nonzero(~found)[0]:
            before = good[good < i]
            after = good[good > i]
            a = before[-1] if len(before) else good[-1] - n       # wrap around
            b = after[0] if len(after) else good[0] + n
            u = (i - a) / max(b - a, 1)
            pts[i] = near[i] + (1 - u) * shift[a % n] + u * shift[b % n]
    return {**edge, "pts": pts, "ok": found, "runs": [(0, n)], "closed": True}, faint / max(n, 1)


def _close(a, b, limit: float) -> bool:
    try:
        ca = [int(str(a)[i:i + 2], 16) for i in (1, 3, 5)]
        cb = [int(str(b)[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, TypeError):
        return False
    return float(np.linalg.norm(np.subtract(ca, cb))) < limit


def inside_colour(rgb: np.ndarray, m: np.ndarray) -> str:
    px = rgb[m]
    r, g, b = (int(v) for v in np.median(px, axis=0)) if len(px) else (128, 128, 128)
    return f"#{r:02x}{g:02x}{b:02x}"


def size_of(s: dict) -> float:
    if s["kind"] == "circle":
        return 2 * s["r"]
    if s["kind"] == "ellipse":
        return s["rx"] + s["ry"]
    if s["kind"] == "rect":
        return (s["w"] + s["h"]) / 2
    return 0.0


def _fit_edge(rgb, m, ov, tol, *, across=None, hole: bool = False) -> tuple[dict | None, dict]:
    """The clean shape of one region's edge. Returns (shape or None, info). A hole is the region of not-piece: the
    same measuring works, its inside and outside are just swapped (the edge sits where the profile crosses half-way,
    whichever side is which); the look across the edge is shortened for a small hole so it does not reach the far side."""
    reach = 7.0
    if hole:
        reach = float(np.clip(0.8 * math.sqrt(float(m.sum()) / math.pi), 3.0, 7.0))
    raw = fit.edge_points(rgb, m, exclude=ov, reach=reach)
    if np.count_nonzero(raw["ok"]) and float(np.nanmedian(np.asarray(raw["soft"], float)[np.asarray(raw["ok"], bool)])) >= 3.5 and not hole:
        raw, reach = fit.edge_points(rgb, m, exclude=ov, reach=30.0), 12.0   # a soft edge needs a longer look across it
    edge, faint = found_edge(raw, ov, m, reach, across=across)
    measured = int(np.count_nonzero(edge["ok"]))
    info = {"edge_points": measured, "faint": round(faint, 2)}
    area = int(m.sum())
    if measured >= MIN_POINTS and faint <= FAINT:
        shape = fit.best_shape(edge, tol=tol)
        if shape["kind"] == "path" and shape.get("anchors", 0) > 10 and area < 30000:
            looser = fit.best_shape(edge, tol=2.2 * tol)
            if looser["kind"] != "path":
                shape = looser
        info["how"] = "measured"
        return shape, info
    # too faint against what is around it to measure (a shade only slightly darker than its base): keep the
    # tracer's region, but as one smooth curve instead of its wobbly outline
    lines = fit.outline(m)
    if not lines or len(lines[0]) < (8 if hole else MIN_POINTS):
        return None, {**info, "why": "too small and too faint to draw"}
    shape = fit.fit_path(lines[0], tol=1.6)
    shape["fill"], shape["soft"] = inside_colour(rgb, m), 0.0
    info["how"] = "smoothed"
    return shape, info


def _hole_shapes(sub: dict, s: dict, piece: np.ndarray, ov: np.ndarray, tol: float) -> list[dict]:
    """The clean outline of each real hole of a piece. A hole that shapes painted later cover is not a hole (a face
    has eye-shaped gaps because the eyes are another part): it is left filled."""
    holes = holes_of(piece)
    if not holes:
        return []
    later = _later(sub, s)
    out = []
    for hm in holes:
        if float((hm & later).sum()) >= HOLE_FILLED * float(hm.sum()):
            continue
        shape, info = _fit_edge(sub["rgb"], hm, ov, tol, across=piece, hole=True)
        if shape is None or (shape["kind"] == "path" and not shape.get("d")):
            continue
        shape.pop("fill", None)
        out.append({"shape": shape, "how": info["how"], "area": int(hm.sum())})
    return out


def fit_shapes(sub: dict, tol: float) -> list[dict]:
    rgb, over = sub["rgb"], in_front(sub)
    z = {p["id"]: p["z"] for p in sub["parts"]}
    out = []
    for s, ov in zip(sub["shapes"], over):
        least = SPECK if s["role"] == "base" else SPECK_OVERLAY
        base_fill = next((b["fill"] for b in sub["shapes"] if b["part"] == s["part"] and b["role"] == "base"), None)
        rim = None
        if s["role"] != "base":
            whole = np.zeros_like(s["mask"])
            for b in sub["shapes"]:
                if b["part"] == s["part"] and b["role"] == "base":
                    whole |= b["mask"]
            rim = whole & ~tidy._ero(whole, 7) if whole.any() else None
        for n, m in enumerate(pieces(s["mask"], least)):
            if s["role"] != "base":
                if not tidy._ero(m, 3).any():
                    continue                                  # a sliver along an edge: antialiasing, not a drawn shape
                if _close(s["fill"], base_fill, 14):
                    continue                                  # the same colour as its base to the eye: JPEG noise
                thin = float(tidy._ero(m, 5).sum()) < 0.15 * float(m.sum())
                if thin and rim is not None and float((m & rim).sum()) >= 0.6 * float(m.sum()):
                    continue                                  # a thin scrap hugging its base's outline: the antialiased rim
            row = {"src": s["i"], "piece": n, "part": s["part"], "kind_of_part": s["kind"], "role": s["role"],
                   "side": s.get("side"), "order": (z.get(s["part"], 0), SIDE.get(s.get("side"), 0), s["i"], n),
                   "traced_fill": s["fill"], "area": int(m.sum()), "size": sub["size"], "paired": False}
            shape, info = _fit_edge(rgb, m, ov, tol)
            row.update(info)
            if shape is None:
                row["shape"] = None
                out.append(row)
                continue
            shape["fill"] = s["fill"]                        # the colour (or gradient) measured over the whole region
            row["shape"] = shape
            row["_holes"] = _hole_shapes(sub, s, m, ov, tol)
            out.append(row)
    return out


# ------------------------------------------------------------------ symmetry
def axis_of(rows: list[dict], width: int) -> float:
    """The figure's middle line: half-way between the two eyes, else the middle of the face, else of the picture."""
    eyes = [r["shape"] for r in rows if r["shape"] and r["kind_of_part"] == "eyes" and r["role"] == "base" and r["shape"]["kind"] != "path"]
    if len(eyes) >= 2:
        xs = sorted(e["cx"] for e in eyes)
        return (xs[0] + xs[-1]) / 2
    face = [r["shape"] for r in rows if r["shape"] and r["kind_of_part"] == "skin" and r["role"] == "base" and r["shape"]["kind"] != "path"]
    return face[0]["cx"] if face else width / 2


def _mass_of(shape: dict, size) -> tuple[float, float]:
    cover = fit.rasterise(shape, size, scale=1) > 0.5
    ys, xs = np.nonzero(cover)
    return (float(xs.mean()), float(ys.mean())) if len(xs) else (0.0, 0.0)


def _mirror_holes(a: dict, b: dict, axis: float, size) -> None:
    """Both rows have the same number of holes: pair them up (a hole of one nearly where the other's mirror is) and make
    primitives of the same kind exact mirror images."""
    free = list(b["_holes"])
    for ha in a["_holes"]:
        ax, ay = _mass_of(ha["shape"], size)
        best = None
        for hb in free:
            bx, by = _mass_of(hb["shape"], size)
            d = math.hypot(2 * axis - bx - ax, by - ay)
            if best is None or d < best[0]:
                best = (d, hb)
        if best is None or best[0] > 10:
            continue
        hb = best[1]
        sa, sb = ha["shape"], hb["shape"]
        if sa["kind"] == sb["kind"] and sa["kind"] != "path":
            mb = fit.mirror(sb, axis)
            if math.hypot(mb["cx"] - sa["cx"], mb["cy"] - sa["cy"]) <= PAIR_SHIFT and abs(size_of(mb) - size_of(sa)) / max(size_of(sa), 1.0) <= PAIR_SIZE:
                avg = fit.average(sa, mb)
                ha["shape"] = {**avg, **{k: sa[k] for k in ("soft",) if k in sa}}
                hb["shape"] = {**fit.mirror(avg, axis), **{k: sb[k] for k in ("soft",) if k in sb}}
                free.remove(hb)


def make_symmetric(rows: list[dict], axis: float) -> int:
    """Pairs that are nearly mirror images become exact ones; a single shape sitting on the middle line is centred."""
    prim = [r for r in rows if r["shape"] and r["shape"]["kind"] != "path"]
    used, pairs = set(), 0
    size = rows[0]["size"] if rows else (0, 0)
    for a in prim:
        if id(a) in used:
            continue
        sa = a["shape"]
        best = None
        for b in prim:
            if b is a or id(b) in used or b["part"] != a["part"] or b["role"] != a["role"] or b["shape"]["kind"] != sa["kind"]:
                continue
            if len(b.get("_holes", [])) != len(a.get("_holes", [])):
                continue
            mb = fit.mirror(b["shape"], axis)
            shift = float(np.hypot(mb["cx"] - sa["cx"], mb["cy"] - sa["cy"]))
            big = max(size_of(sa), 1.0)
            if shift <= PAIR_SHIFT and abs(size_of(mb) - size_of(sa)) / big <= PAIR_SIZE and abs(sa["cx"] - axis) > PAIR_SHIFT:
                if best is None or shift < best[0]:
                    best = (shift, b, mb)
        if best:
            _, b, mb = best
            avg = fit.average(sa, mb)
            keep_a = {k: sa[k] for k in ("fill", "soft") if k in sa}
            keep_b = {k: b["shape"][k] for k in ("fill", "soft") if k in b["shape"]}
            a["shape"] = {**avg, **keep_a}
            b["shape"] = {**fit.mirror(avg, axis), **keep_b}
            a["paired"] = b["paired"] = True
            used.update((id(a), id(b)))
            pairs += 1
            if a.get("_holes"):
                _mirror_holes(a, b, axis, size)
        else:
            fixed = fit.symmetrise(sa, axis)
            if fixed is not sa and (fixed.get("cx") != sa.get("cx") or fixed.get("rot") != sa.get("rot")):
                a["centred"] = True
            a["shape"] = {**fixed, **{k: sa[k] for k in ("fill", "soft") if k in sa}}
    return pairs + mirror_paths(rows, axis)


def _mass(shape: dict, size) -> tuple[np.ndarray, float, float, float]:
    cover = fit.rasterise(shape, size, scale=1) > 0.5
    ys, xs = np.nonzero(cover)
    return cover, float(cover.sum()), (float(xs.mean()) if len(xs) else 0.0), (float(ys.mean()) if len(ys) else 0.0)


def mirror_paths(rows: list[dict], axis: float) -> int:
    """Two free curves of one part that are nearly mirror images (the brows, the pigtails) become exact ones: the one
    that fitted its edge better is mirrored onto the other."""
    size = rows[0]["size"] if rows else (0, 0)
    simple = {"circle": 0, "ellipse": 1, "rect": 2, "path": 3}
    paths = [r for r in rows if r["shape"] and not r.get("paired") and r.get("how") == "measured"
             and not r["shape"].get("bridged")]
    info = {id(r): _mass(r["shape"], size) for r in paths}
    used, pairs = set(), 0
    for a in paths:
        if id(a) in used:
            continue
        ca, aa, ax, ay = info[id(a)]
        if abs(ax - axis) < 12:
            continue
        for b in paths:
            if b is a or id(b) in used or b["part"] != a["part"] or b["role"] != a["role"]:
                continue
            if len(b.get("_holes", [])) != len(a.get("_holes", [])):
                continue
            cb, ab, bx, by = info[id(b)]
            if abs((2 * axis - bx) - ax) > 10 or abs(by - ay) > 10 or abs(ab - aa) > 0.12 * max(aa, 1):
                continue
            ka, kb = simple[a["shape"]["kind"]], simple[b["shape"]["kind"]]
            good, other = (a, b) if (ka, a["shape"]["rms"]) <= (kb, b["shape"]["rms"]) else (b, a)
            mirrored = fit.mirror(good["shape"], axis)
            mc = fit.rasterise(mirrored, size, scale=1) > 0.5
            oc = info[id(other)][0]
            iou = float((mc & oc).sum()) / max(float((mc | oc).sum()), 1.0)
            if iou >= 0.88:
                other["shape"] = {**mirrored, **{k: other["shape"][k] for k in ("fill", "soft") if k in other["shape"]}}
                if good.get("_holes"):
                    other["_holes"] = [{**h, "shape": fit.mirror(h["shape"], axis)} for h in good["_holes"]]
                a["paired"] = b["paired"] = True
                used.update((id(a), id(b)))
                pairs += 1
                break
    return pairs


def soft_limit(rows: list[dict]) -> float:
    """The edge width above which a shape is soft on purpose: well above this picture's usual edge."""
    widths = [float(r["shape"]["soft"]) for r in rows if r["shape"] and r.get("how") == "measured"
              and np.isfinite(float(r["shape"].get("soft") or np.nan)) and r["area"] > 1500]
    usual = float(np.median(widths)) if widths else 2.0
    return max(SOFT, 1.8 * usual)


# ------------------------------------------------------------------ path data of primitives
def _rot_pt(cx: float, cy: float, x: float, y: float, rot: float) -> tuple[float, float]:
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return cx + c * x - s * y, cy + s * x + c * y


def as_path_d(shape: dict) -> str:
    """Path data for a circle (two arcs), an ellipse (two arcs, rotated) or a rounded rectangle (lines and arcs,
    rotated); a path's own `d` is returned as it is. Drawn clockwise on screen, so it can sit in one compound path
    with other outlines under fill-rule evenodd."""
    k = shape["kind"]
    f = fit._fmt
    if k == "path":
        return shape["d"]
    if k in ("circle", "ellipse"):
        cx, cy = shape["cx"], shape["cy"]
        rx, ry, rot = (shape["r"], shape["r"], 0.0) if k == "circle" else (abs(shape["rx"]), abs(shape["ry"]), shape.get("rot", 0.0))
        x0, y0 = _rot_pt(cx, cy, -rx, 0, rot)
        x1, y1 = _rot_pt(cx, cy, rx, 0, rot)
        arc = f"A{f(rx)} {f(ry)} {f(rot)} 0 1 "
        return f"M{f(x0)} {f(y0)}{arc}{f(x1)} {f(y1)}{arc}{f(x0)} {f(y0)}Z"
    if k == "rect":
        cx, cy, rot = shape["cx"], shape["cy"], shape.get("rot", 0.0)
        hx, hy = abs(shape["w"]) / 2, abs(shape["h"]) / 2
        r = min(max(float(shape["r"]), 0.0), min(hx, hy))
        P = lambda x, y: tuple(f(v) for v in _rot_pt(cx, cy, x, y, rot))  # noqa: E731
        if r < 1e-6:
            pts = [P(-hx, -hy), P(hx, -hy), P(hx, hy), P(-hx, hy)]
            return "M" + "L".join(f"{x} {y}" for x, y in pts) + "Z"
        arc = f"A{f(r)} {f(r)} 0 0 1 "
        # (line end, arc end) of each side, clockwise on screen, starting on the top edge
        legs = [((hx - r, -hy), (hx, -hy + r)), ((hx, hy - r), (hx - r, hy)),
                ((-hx + r, hy), (-hx, hy - r)), ((-hx, -hy + r), (-hx + r, -hy))]
        sx, sy = P(-hx + r, -hy)
        d = f"M{sx} {sy}"
        for (lx, ly), (ax, ay) in legs:
            lp, ap = P(lx, ly), P(ax, ay)
            d += f"L{lp[0]} {lp[1]}{arc}{ap[0]} {ap[1]}"
        return d + "Z"
    raise ValueError(f"unknown shape kind {k!r}")


def _compound_d(shape: dict) -> str:
    return " ".join([as_path_d(shape), *shape.get("holes", [])])


# ------------------------------------------------------------------ output
def _plain(v):
    """JSON-safe: numpy numbers become Python ones, tuples lists, nan / inf null."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (np.integer, int)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        v = float(v)
        return v if math.isfinite(v) else None
    return v


def numbers_in(s: dict) -> int:
    return {"circle": 3, "ellipse": 5, "rect": 6}.get(s["kind"], 0) or 2 * 3 * int(s.get("anchors") or 0)


def _entry(r: dict, limit: float) -> dict:
    s = dict(r["shape"])
    fill = s.pop("fill", None)
    soft = float(s.get("soft") or 0)
    blur = round(soft / 2.56, 2) if soft >= limit else 0.0
    holes = [as_path_d(h["shape"]) for h in r.get("_holes", [])]
    if holes:
        s["holes"] = holes
    return {"part": r["part"], "kind_of_part": r["kind_of_part"], "role": r["role"], "side": r["side"],
            "how": r.get("how"), "paired": bool(r.get("paired")), "area": int(r["area"]), "fill": fill, "blur": blur,
            "shape": s}


def clean_svg(data: dict, *, background: bool = True) -> str:
    """The SVG for a `redraw_subject` result (reads only `data`, so a saved clean.json gives the same picture)."""
    w, h = data["size"]
    parts = []
    for e in data["shapes"]:
        s = e["shape"]
        blur = float(e.get("blur") or 0)
        attrs = f'data-part="{e["part"]}" data-role="{e["role"]}"'
        if s.get("holes"):
            flat = {"kind": "path", "d": _compound_d(s)}
            parts.append(fit.shape_svg(flat, e["fill"], blur=blur, attrs=attrs + ' fill-rule="evenodd"'))
        else:
            parts.append(fit.shape_svg(s, e["fill"], blur=blur, attrs=attrs))
    defs = tidy._defs({"gradients": data.get("gradients") or {}, "dots": data.get("dots")})
    bg = f'<rect x="0" y="0" width="{w}" height="{h}" fill="{data["paper"]}"/>' if background else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'{defs}{bg}{"".join(chr(10) + p for p in parts)}</svg>')


def redraw_subject(folder, *, tol: float = 1.2, write: bool = True) -> dict:
    """Redraw a traced subject folder (crop.png, labels.png, labels.json, model.json) with clean shapes.

    Returns, and when `write` also saves as <folder>/clean.json (plus clean.svg and clean.png):
      {"subject", "size": [w, h], "paper", "axis_x", "usual_edge_px", "parts", "gradients",
       "shapes": [in paint order: {"part", "kind_of_part", "role", "side", "how": "measured" | "smoothed", "paired",
                  "area", "fill", "blur", "shape": {"kind": circle | ellipse | rect | path, the fit's numbers, "d" for a
                  path, "holes": [path d, ...] when the piece has holes (drawn as one evenodd compound path)}}],
       "stats": {...}}
    The picture is rendered with headless Chrome; without one the png and "diff_clean" are left out.
    """
    folder = Path(folder)
    sub = _load_subject(folder)
    rows = fit_shapes(sub, tol)
    axis = axis_of(rows, sub["size"][0])
    pairs = make_symmetric(rows, axis)
    done = sorted((r for r in rows if r["shape"]), key=lambda r: r["order"])
    limit = soft_limit(rows)
    entries = [_entry(r, limit) for r in done]
    model = sub["model"]
    data = {"subject": folder.name, "size": list(sub["size"]), "paper": sub["paper"], "axis_x": round(axis, 1),
            "usual_edge_px": round(limit / 1.8, 1), "parts": model["parts"], "gradients": model.get("gradients", {}),
            "shapes": entries}
    if model.get("dots"):
        data["dots"] = model["dots"]
    kinds = Counter(r["shape"]["kind"] for r in done)
    hole_rows = [h for r in done for h in r.get("_holes", [])]
    stats = {
        "shapes": len(done), "skipped": len(rows) - len(done), "kinds": dict(kinds), "mirror_pairs": pairs,
        "numbers": sum(numbers_in(r["shape"]) for r in done) + sum(numbers_in(h["shape"]) for h in hole_rows),
        "traced_points": (model.get("stats") or {}).get("points"),
        "anchors_in_paths": sum(int(r["shape"].get("anchors") or 0) for r in done if r["shape"]["kind"] == "path")
        + sum(int(h["shape"].get("anchors") or 0) for h in hole_rows if h["shape"]["kind"] == "path"),
        "soft_shapes": sum(1 for r in done if float(r["shape"].get("soft") or 0) >= limit),
        "holes": len(hole_rows), "shapes_with_holes": sum(1 for r in done if r.get("_holes")),
        "diff_traced": None, "diff_clean": None,
    }
    data["stats"] = stats
    data = _plain(data)
    svg = clean_svg(data)
    figure = sub["labels"] > 0
    try:
        png = _render_svg(svg, sub["size"], folder / "clean.png" if write else _scratch(folder), background=sub["paper"])
        data["stats"]["diff_clean"] = _plain(_diff_stats(folder / "crop.png", png, mask=figure))
        if not write:
            png.unlink(missing_ok=True)
    except Exception:                                   # no headless browser: the picture is optional
        pass
    if (folder / "tidy.png").is_file():
        data["stats"]["diff_traced"] = _plain(_diff_stats(folder / "crop.png", folder / "tidy.png", mask=figure))
    if write:
        (folder / "clean.svg").write_text(svg, encoding="utf-8")
        (folder / "clean.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def _scratch(folder: Path) -> Path:
    import tempfile
    return Path(tempfile.mkdtemp()) / "clean.png"


# ------------------------------------------------------------------ comparison picture
def _font(size: int):
    for name in ("Poppins-ExtraBold.ttf", "BricolageGrotesque.ttf"):
        try:
            return ImageFont.truetype(str(ROOT / "assets/fonts" / name), size)
        except OSError:
            pass
    return ImageFont.load_default()


def _sheet(columns, zooms, dest, *, zoom=3, full_height=900) -> Path:
    """Row 0: the whole figure per column at full_height, zoom boxes numbered on the first. Then one row per zoom box:
    that box cut from every column, enlarged `zoom` times (LANCZOS). Dark neutral background, labelled cells."""
    bg, pad, lab_h = (34, 34, 36), 14, 34
    imgs = [Image.open(p).convert("RGB") for _, p in columns]
    labels = [lab for lab, _ in columns]
    W, H = imgs[0].size
    full_w = round(W * full_height / H)
    zbox_w = [b[2] - b[0] for _, b in zooms]
    ncol = len(imgs)
    widest = lambda z: max([ncol * full_w] + [ncol * w * z for w in zbox_w]) + (ncol + 1) * pad  # noqa: E731
    z = float(zoom)
    while z > 0.25 and widest(z) > 7000:                 # lower the zoom so the widest row stays under 7000 px
        z -= 0.25
    f, fs = _font(22), _font(20)
    colw = max([full_w] + [round(w * z) for w in zbox_w])
    row_h = [full_height + lab_h] + [round((b[3] - b[1]) * z) + lab_h for _, b in zooms]
    sheet = Image.new("RGB", (ncol * colw + (ncol + 1) * pad, sum(row_h) + (len(row_h) + 1) * pad), bg)
    dr = ImageDraw.Draw(sheet)
    y = pad
    for c, (im, lab) in enumerate(zip(imgs, labels)):
        x = pad + c * (colw + pad)
        dr.text((x, y + 4), lab, fill=(235, 235, 235), font=f)
        small = im.resize((full_w, full_height), Image.LANCZOS)
        if c == 0:
            sd = ImageDraw.Draw(small)
            sx, sy = full_w / W, full_height / H
            for n, (_, b) in enumerate(zooms, 1):
                sd.rectangle([b[0] * sx, b[1] * sy, b[2] * sx, b[3] * sy], outline=(255, 60, 60), width=2)
                sd.text((b[0] * sx + 4, b[1] * sy + 2), str(n), fill=(255, 60, 60), font=fs)
        sheet.paste(small, (x, y + lab_h))
    y += row_h[0] + pad
    for n, ((name, b), rh) in enumerate(zip(zooms, row_h[1:]), 1):
        for c, (im, lab) in enumerate(zip(imgs, labels)):
            x = pad + c * (colw + pad)
            dr.text((x, y + 4), f"{n} {name} - {lab}", fill=(235, 235, 235), font=f)
            cut = im.crop(b)
            cut = cut.resize((round(cut.width * z), round(cut.height * z)), Image.LANCZOS)
            sheet.paste(cut, (x, y + lab_h))
        y += rh + pad
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return dest


def compare_picture(folder, dest, zooms=None, *, clean_png=None) -> Path:
    """Screenshot | traced | clean side by side: the whole figure, then one enlarged row per zoom box.
    `zooms` is [(name, (x0, y0, x1, y1))]; by default the upper and the lower half of the figure. The clean picture is
    <folder>/clean.png (made first when missing) unless `clean_png` names another."""
    folder = Path(folder)
    clean_png = Path(clean_png) if clean_png else folder / "clean.png"
    if not clean_png.is_file():
        redraw_subject(folder)
        clean_png = folder / "clean.png"
    crop = folder / "crop.png"
    if zooms is None:
        zj = folder / "zooms.json"
        if zj.is_file():
            zooms = json.loads(zj.read_text())
        else:
            lab = np.asarray(Image.open(folder / "labels.png").convert("L")) > 0
            ys, xs = np.nonzero(lab)
            if len(xs):
                x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
                ym = (y0 + y1) // 2
                zooms = [("upper half", (x0, y0, x1, ym)), ("lower half", (x0, ym, x1, y1))]
            else:
                zooms = []
    cols = [("the artist's drawing (screenshot)", crop)]
    if (folder / "tidy.png").is_file():
        cols.append(("traced (what we had)", folder / "tidy.png"))
    cols.append(("clean shapes (new)", clean_png))
    return _sheet(cols, [(n, tuple(b)) for n, b in zooms], dest)
