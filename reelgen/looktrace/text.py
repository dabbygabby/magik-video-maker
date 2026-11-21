"""Lettering burned into a reference picture: find its pixels, repaint them, and record it as type set in a font.

    from reelgen.looktrace import text
    types = [s for s in subjects if s["kind"] == "type"]                 # from segment.find_subjects
    mask = text.text_mask(clean_png, types)                               # bool array, True = lettering
    text.remove_text(clean_png, mask, textfree_png)                       # characters and props are traced from this
    info = text.read_type(clean_png, types[0], out_dir, llm=llm, model=model)   # writes type.json and compare.png

Why: a tracer turns a headline lying over a character into black blobs inside the character, and small type into
garble. Lettering is not drawn, it is set: the picture keeps "these words, in this font, this colour, this outline".

How the letters are found (`find_ink`, no model):

1. The area around the subject's box is cut into regions of near-uniform colour. A region is glyph-like when it is
   thin for its size (its widest stroke is under 0.62 of its longer side) and does not run off the area.
2. A colour is the letters' FILL when its glyph-like regions are ringed by one other colour that ends a few pixels out
   (white letters in a black outline), or, for type without an outline, when it has the most glyph-like area in
   the box. More fill colours are accepted when their regions sit on the same lines (an accent word).
3. Starting from the regions in the box, regions of the same colours are followed outward (a subject's box is a
   pointer: it clips letters and can miss a whole line), a region at a time, never further than one letter height
   from what is already taken. Dots and commas, which are not thin, join when they sit on a line of the text.
4. The mask is the fill grown by the measured outline width and a little more for the soft edge and halo, plus the
   small holes inside (counters). It is not the box: what shows between the letters is kept.

`remove_text` repaints the mask from what is around it, by code (`fill_from_around`). Flat art is areas of one
colour, so each area around the hole grows into it: a hole pixel joins the area of the known pixel nearest to it,
and where a letter covered the edge between two areas the edge is carried on as a hard edge. Inside its area a pixel
takes the mean of what it sees of that area in eight directions, so a gradient stays a gradient. A thin line or a
texture that ran under the letters is not rebuilt.

`read_type` measures colour, outline, slant, sizes and alignment from the pixels; Claude only reads the words and
proposes candidate Google Fonts (prompts/studio_trace_type.md). The font is picked by code: every candidate sets
the same words at the same size and the one whose ink overlaps the picture's most wins (`pick_font`). Jev was tried
as the judge and is not used: shown the candidates as rows it picks the first row (7 of 7 when the best was first,
1 of 7 when it was last). Jev's one job here is `check_removed`: is lettering still visible after the repaint.

Measured on two looks (experiments/looks_v3/text/REPORT.md): all 16 type subjects found; a display face Google
Fonts does not have, and letters damaged by the cleaning step, come out with `"match": "poor"`.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from reelgen.looktrace import jev
from reelgen.looktrace.segment import components, quantise, rgb_to_lab

RADIUS = 13.0             # palette radius in Lab units when the area is cut into colours
THIN = 0.62               # a glyph's widest stroke is under this share of its longer side (a blob is near 1)
SAME = 16.0               # Lab distance under which two palette colours are the same ink
RING_SHARE = 0.55         # a ring colour is an outline when it takes this share of the pixels just outside the fill
OUTLINE_REACH = 45.0      # Lab distance past which a pixel is not the outline's colour any more
MAX_OUTLINE = 0.3         # an outline is at most this share of the letter height; wider is a background
PAD = 2                   # px grown past the fill / outline for the soft edge (at 740 px picture width)
MAX_ROUNDS = 5            # times the area is enlarged to follow letters past the box


# ---- small tools -----------------------------------------------------------------------------------------------------
def _as_rgb(picture) -> np.ndarray:
    if isinstance(picture, np.ndarray):
        return picture[..., :3]
    return np.asarray(Image.open(picture).convert("RGB"))


def _shift_or(m: np.ndarray, diagonal: bool) -> np.ndarray:
    out = m.copy()
    out[1:] |= m[:-1]
    out[:-1] |= m[1:]
    out[:, 1:] |= m[:, :-1]
    out[:, :-1] |= m[:, 1:]
    if diagonal:
        out[1:, 1:] |= m[:-1, :-1]
        out[1:, :-1] |= m[:-1, 1:]
        out[:-1, 1:] |= m[1:, :-1]
        out[:-1, :-1] |= m[1:, 1:]
    return out


def grow_distance(mask: np.ndarray, most: int) -> np.ndarray:
    """Steps from `mask` (0 on it), growing by turns in 4 and 8 directions (an octagon, close to a circle).
    Pixels further than `most` hold most + 1."""
    d = np.full(mask.shape, most + 1, dtype=np.int32)
    cur = mask.copy()
    d[cur] = 0
    for k in range(1, most + 1):
        nxt = _shift_or(cur, diagonal=(k % 2 == 0))
        new = nxt & ~cur
        if not new.any():
            break
        d[new] = k
        cur = nxt
    return d


def dilate(mask: np.ndarray, r: int) -> np.ndarray:
    return grow_distance(mask, r) <= r if r > 0 else mask.copy()


def _inner(ids: np.ndarray) -> np.ndarray:
    """City-block distance from each pixel to the nearest pixel of another region (1 on a region's rim)."""
    h, w = ids.shape
    edge = np.zeros((h, w), dtype=bool)
    d = ids[:, 1:] != ids[:, :-1]
    edge[:, 1:] |= d
    edge[:, :-1] |= d
    d = ids[1:] != ids[:-1]
    edge[1:] |= d
    edge[:-1] |= d
    f = np.where(edge, 1, h + w).astype(np.int32)
    for axis, n in ((0, h), (1, w)):
        idx = np.arange(n, dtype=np.int32).reshape((n, 1) if axis == 0 else (1, n))
        f = np.minimum.accumulate(f - idx, axis=axis) + idx
        f = np.flip(np.minimum.accumulate(np.flip(f + idx, axis=axis), axis=axis), axis=axis) - idx
    return f


def _fill_holes(mask: np.ndarray, biggest: int) -> np.ndarray:
    """`mask` plus the enclosed areas of at most `biggest` pixels."""
    ids = components(mask.astype(np.int32))
    n = int(ids.max()) + 1
    area = np.bincount(ids.ravel(), minlength=n)
    rim = np.zeros(n, dtype=bool)
    for line in (ids[0], ids[-1], ids[:, 0], ids[:, -1]):
        rim[line] = True
    inside = np.zeros(n, dtype=bool)
    inside[ids[~mask]] = True
    hole = inside & ~rim & (area <= biggest)
    return mask | hole[ids]


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(round(float(v))) for v in rgb)


# ---- finding the letters -------------------------------------------------------------------------------------------
def _regions(rgb: np.ndarray) -> dict:
    """Colour regions of an area with what `find_ink` needs to know about each."""
    soft = np.asarray(Image.fromarray(rgb).filter(ImageFilter.MedianFilter(3)))
    lab = rgb_to_lab(soft)
    q = quantise(lab, RADIUS, max_colours=48)
    n_col = int(q.max()) + 1
    flat = q.ravel()
    count = np.maximum(np.bincount(flat, minlength=n_col), 1)
    pal = np.stack([np.bincount(flat, weights=lab[..., c].ravel(), minlength=n_col) / count for c in range(3)], axis=1)
    ids = components(q)
    n = int(ids.max()) + 1
    h, w = ids.shape
    f = ids.ravel()
    yy, xx = np.divmod(np.arange(h * w, dtype=np.int64), w)
    area = np.bincount(f, minlength=n)
    x0, y0 = np.full(n, w), np.full(n, h)
    x1, y1 = np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.int64)
    np.minimum.at(x0, f, xx)
    np.minimum.at(y0, f, yy)
    np.maximum.at(x1, f, xx)
    np.maximum.at(y1, f, yy)
    deep = np.zeros(n, dtype=np.int64)
    np.maximum.at(deep, f, _inner(ids).ravel())
    colour = np.zeros(n, dtype=np.int64)
    colour[f] = flat
    cx = np.bincount(f, weights=xx, minlength=n) / np.maximum(area, 1)
    cy = np.bincount(f, weights=yy, minlength=n) / np.maximum(area, 1)
    rim = (x0 == 0) | (y0 == 0) | (x1 == w - 1) | (y1 == h - 1)
    return {"lab": lab, "q": q, "pal": pal, "ids": ids, "area": area, "x0": x0, "y0": y0, "x1": x1 + 1, "y1": y1 + 1,
            "stroke": 2 * deep, "colour": colour, "cx": cx, "cy": cy, "rim": rim, "w": w, "h": h}


def _glyph_like(r: dict, smallest: int) -> np.ndarray:
    hh, ww = r["y1"] - r["y0"], r["x1"] - r["x0"]
    return (~r["rim"]) & (r["area"] >= smallest) & (np.maximum(hh, ww) >= 5) & (r["stroke"] <= THIN * np.maximum(hh, ww) + 1)


def _wmedian(values, weights) -> float:
    """The value at which half of the weight lies above: a median that small specks cannot pull down."""
    v, w = np.asarray(values, dtype=np.float64), np.asarray(weights, dtype=np.float64)
    order = np.argsort(v)
    acc = np.cumsum(w[order])
    return float(v[order][min(len(v) - 1, int(np.searchsorted(acc, 0.5 * acc[-1])))])


def _d2(lab: np.ndarray, colour) -> np.ndarray:
    return ((lab - np.asarray(colour, dtype=np.float32)) ** 2).sum(axis=-1)


def _outline_like(lab: np.ndarray, ring: dict) -> np.ndarray:
    """Pixels that take the outline's side: nearer its colour than the fill's or the ground's (a soft dark edge of
    a white letter on a mid ground is outline, not ground), and not far from it."""
    d_ring = _d2(lab, ring["lab"])
    like = (d_ring < _d2(lab, ring["fill"])) & (d_ring <= OUTLINE_REACH ** 2)
    if ring.get("ground") is not None:
        like &= d_ring < _d2(lab, ring["ground"])
    return like


def _ring(r: dict, fill: np.ndarray, reach: int, box=None) -> dict | None:
    """The outline around `fill`, or None: {"lab", "fill", "ground" (Lab colours), "width": px, "share", "cover"}.

    An outline is one colour that takes most of the pixels 2-3 steps outside the fill, ENDS within `reach` (a ring
    that goes on is the ground the letters sit on), and lies around the fill only: when most pixels of that colour
    in the box are nowhere near the fill, the "fill" is a letter's counter and the "outline" is the letter."""
    most = reach + 6
    d = grow_distance(fill, most)
    near = (d >= 2) & (d <= 3)
    if int(near.sum()) < 12:
        return None
    lab, pal = r["lab"], r["pal"]
    fill_lab = np.median(lab[fill], axis=0)
    q = r["q"][near]
    votes = np.bincount(q, minlength=len(pal)).astype(np.float64)
    votes[_d2(pal, fill_lab) <= SAME ** 2] = 0                      # the fill's own soft edge
    if votes.sum() <= 0:
        return None
    group = _d2(pal, pal[int(votes.argmax())]) <= (1.6 * SAME) ** 2
    ring_lab = np.median(lab[near][group[q]], axis=0)
    far = (d >= reach + 3) & (d <= most)
    ground = np.median(lab[far], axis=0) if int(far.sum()) >= 8 else None
    if _d2(ring_lab, fill_lab) < 30 ** 2 or (ground is not None and _d2(ring_lab, ground) < 22 ** 2):
        return None
    ring = {"lab": ring_lab, "fill": fill_lab, "ground": ground}
    like = _outline_like(lab, ring)
    share = float(like[near].mean())
    if share < RING_SHARE:
        return None
    width = 1
    for k in range(2, most + 1):
        at = d == k
        if int(at.sum()) < 8 or like[at].mean() < 0.5:
            break
        width = k
    if width > reach:
        return None
    zone = np.ones(fill.shape, dtype=bool)
    if box is not None:
        x0, y0, x1, y1 = box
        zone[:] = False
        zone[max(0, y0 - reach):y1 + reach, max(0, x0 - reach):x1 + reach] = True
    there = like & zone & (d >= 1)
    cover = float((there & (d <= width + 1)).sum() / max(1, int(there.sum())))
    if cover < 0.6:
        return None
    ring.update(width=int(width), share=round(share, 3), cover=round(cover, 3))
    return ring


def _in_box(r: dict, box) -> np.ndarray:
    x0, y0, x1, y1 = box
    return (r["cx"] >= x0) & (r["cx"] < x1) & (r["cy"] >= y0) & (r["cy"] < y1)


def _pick_fills(r: dict, box, glyph: np.ndarray, most: int) -> tuple[list[int], dict | None]:
    """Palette colours that are the letters' fill, the main one first, and the outline around them (or None)."""
    seeds = glyph & _in_box(r, box)
    pal, n_col = r["pal"], len(r["pal"])
    hh = r["y1"] - r["y0"]
    area = np.bincount(r["colour"][seeds], weights=r["area"][seeds], minlength=n_col)
    count = np.bincount(r["colour"][seeds], minlength=n_col)
    order = [int(c) for c in np.argsort(-area) if area[c] > 0][:10]
    if not order:
        return [], None
    masks = {c: (seeds & (r["colour"] == c))[r["ids"]] for c in order}
    tall = {c: _wmedian(hh[seeds & (r["colour"] == c)], r["area"][seeds & (r["colour"] == c)]) for c in order}
    rings = {}
    for c in order:
        ring = _ring(r, masks[c], max(3, int(round(MAX_OUTLINE * max(tall[c], 8.0)))), box)
        if ring is not None:
            rings[c] = ring
    if rings:
        main = max(rings, key=lambda c: area[c])
        ring = rings[main]
        fills = [c for c in rings if area[c] >= 0.04 * area[main] and _d2(rings[c]["lab"], ring["lab"]) <= (2 * SAME) ** 2]
        return sorted(fills, key=lambda c: -area[c])[:max(1, most)], ring
    # no outline: the ink is the colour with the most glyph-like area that stands out from the ground it is on.
    # The ground is what lies a few pixels around the colour's regions AND every colour that fills a good part
    # of the area in big regions (a letter's counter stands out from the letter around it, not from the paper).
    big = ~glyph & (r["area"] >= 0.02 * r["w"] * r["h"])
    spread = np.bincount(r["colour"][big], weights=r["area"][big], minlength=n_col)
    grounds = [pal[c] for c in np.flatnonzero(spread >= 0.06 * r["w"] * r["h"])]
    contrast = {}
    for c in order:
        d = grow_distance(masks[c], 8)
        far = (d >= 5) & (d <= 8)
        around = [np.median(r["lab"][far], axis=0)] if far.any() else []
        contrast[c] = math.sqrt(min(float(_d2(pal[c], g)) for g in [*around, *grounds])) if around or grounds else 0.0
    score = {c: area[c] * min(1.0, count[c] / 3.0) * min(1.0, contrast[c] / 30.0) ** 2 for c in order}
    main = max(order, key=lambda c: score[c])
    if contrast[main] < 12:
        return [], None
    fills = [main]
    main_seeds = seeds & (r["colour"] == main)
    top, bottom = float(r["y0"][main_seeds].min()), float(r["y1"][main_seeds].max())
    edge = dilate(masks[main], 2)
    for c in order:
        if c == main:
            continue
        if min(_d2(pal[c], pal[f]) for f in fills) <= SAME ** 2 and contrast[c] >= 0.6 * contrast[main]:
            fills.append(c)                                         # another shade of an ink already taken
            continue
        if len([f for f in fills if _d2(pal[f], pal[main]) > SAME ** 2]) + 1 >= max(1, most):
            continue
        mine = seeds & (r["colour"] == c)
        hugging = float((masks[c] & edge).sum() / max(1, masks[c].sum()))   # a soft edge of the main ink, not a word
        on_lines = (r["y0"][mine] >= top - 0.25 * tall[main]) & (r["y1"][mine] <= bottom + 0.25 * tall[main])
        alike = (0.5 if count[c] >= 2 else 0.7) * tall[main] <= tall[c] <= (1.8 if count[c] >= 2 else 1.35) * tall[main]
        if (area[c] >= (0.06 if count[c] >= 2 else 0.02) * area[main] and hugging < 0.3 and contrast[c] >= 18 and alike
                and np.average(on_lines, weights=r["area"][mine]) >= 0.8):
            fills.append(c)
    return fills, None


def find_ink(picture, subject: dict, *, pad: int | None = None) -> dict | None:
    """The lettering of one `type` subject, found from its box. Returns None when nothing letter-like is there.

    {"origin": [x, y] of the masks in picture px, "fill": bool array (the letters' own pixels),
     "mask": bool array (fill + outline + soft edge + counters: what to repaint),
     "fills": [{"rgb", "hex", "share"}] main first, "outline": {"rgb", "hex", "width"} | None,
     "halo": px the mask reaches past the outline, "glyph_height": px, "stroke": px,
     "box": [x0, y0, x1, y1] tight around the mask in picture px, "rounds": int}
    """
    rgb = _as_rgb(picture)
    H, W = rgb.shape[:2]
    bx0, by0, bx1, by1 = [int(round(float(v))) for v in subject["box"]]
    bx0, by0, bx1, by1 = max(0, bx0), max(0, by0), min(W, bx1), min(H, by1)
    if bx1 - bx0 < 4 or by1 - by0 < 4:
        return None
    n_parts = len([p for p in subject.get("parts") or [] if isinstance(p, dict)]) or 2
    unit = W / 740.0
    pad = max(1, int(round(PAD * unit))) if pad is None else pad
    smallest = max(6, int(round(8 * unit * unit)))
    slack = int(round(0.012 * W))            # a box comes in steps of 1 % of the picture
    grow_by = max(int(round(14 * unit)), int(round(0.3 * min(by1 - by0, bx1 - bx0))))
    win = [max(0, bx0 - grow_by), max(0, by0 - grow_by), min(W, bx1 + grow_by), min(H, by1 + grow_by)]
    inks: np.ndarray | None = None            # Lab colours of the fill, kept across rounds (palettes change)
    ring = None
    found = None
    for rounds in range(1, MAX_ROUNDS + 1):
        wx0, wy0, wx1, wy1 = win
        r = _regions(np.ascontiguousarray(rgb[wy0:wy1, wx0:wx1]))
        glyph = _glyph_like(r, smallest)
        box = (bx0 - wx0 - slack, by0 - wy0 - slack, bx1 - wx0 + slack, by1 - wy0 + slack)
        if inks is None:
            fills, ring = _pick_fills(r, box, glyph, n_parts)
            if not fills:
                return None
            inks = r["pal"][fills].copy()
        ours = (_d2(r["pal"][:, None, :], inks[None]) <= (0.75 * SAME) ** 2).any(axis=1)[r["colour"]]
        hh, ww = r["y1"] - r["y0"], r["x1"] - r["x0"]
        taken = ours & glyph & _in_box(r, box)
        if not taken.any():
            return None
        tall = _wmedian(hh[taken], r["area"][taken])
        stroke = _wmedian(r["stroke"][taken], r["area"][taken])
        small = max(3, smallest // 3)
        if ring is not None:                   # outlined type: a letter is a fill region wrapped in the outline colour
            cand = ours & ~r["rim"] & (r["area"] >= small)
            cmask = cand[r["ids"]]
            d = grow_distance(cmask, 3)
            wrap = (d >= 2) & (d <= 3)
            owner = _nearest_region(r["ids"], cand, 3)
            like = _outline_like(r["lab"], ring)
            tot = np.bincount(owner[wrap], minlength=len(cand))
            hit = np.bincount(owner[wrap & like], minlength=len(cand))
            letter = cand & (hit >= 0.5 * np.maximum(tot, 1)) & (tot > 0) & (hh <= 2.2 * tall) & (r["stroke"] <= 2.2 * stroke + 2)
        else:
            body = ours & glyph & (hh >= 0.3 * tall) & (hh <= 1.9 * tall) & (r["stroke"] <= 1.8 * stroke + 2)
            dot = ours & ~r["rim"] & (r["area"] >= small) & (hh <= 0.75 * tall) & (ww <= 1.2 * tall) \
                & (r["stroke"] <= 1.8 * stroke + 2)
            letter = body | dot
        taken = taken & letter
        if not taken.any():
            return None
        gap = max(4.0, 0.9 * tall)
        while True:                            # follow the text outward, a region at a time
            tx0, ty0, tx1, ty1 = r["x0"][taken], r["y0"][taken], r["x1"][taken], r["y1"][taken]
            more = np.zeros_like(taken)
            for i in np.flatnonzero(letter & ~taken):
                dx = np.maximum(0, np.maximum(tx0 - r["x1"][i], r["x0"][i] - tx1))
                dy = np.maximum(0, np.maximum(ty0 - r["y1"][i], r["y0"][i] - ty1))
                if (np.maximum(dx, dy) <= gap).any():
                    more[i] = True
            if not more.any():
                break
            taken |= more
        fill = taken[r["ids"]]
        ys, xs = np.nonzero(fill)
        found = (r, fill, tall, stroke)
        fx0, fy0, fx1, fy1 = int(xs.min()) + wx0, int(ys.min()) + wy0, int(xs.max()) + 1 + wx0, int(ys.max()) + 1 + wy0
        room = int(round(1.4 * tall)) + 6
        want = [max(0, min(win[0], fx0 - room)), max(0, min(win[1], fy0 - room)),
                min(W, max(win[2], fx1 + room)), min(H, max(win[3], fy1 + room))]
        if want == win:
            break
        win = want
    r, fill, tall, stroke = found
    wx0, wy0 = win[0], win[1]
    view = rgb[wy0:wy0 + r["h"], wx0:wx0 + r["w"]]
    width = 0
    if ring is not None:
        again = _ring(r, fill, max(3, int(round(MAX_OUTLINE * max(tall, 8.0)))))
        width = (again or ring)["width"]
    halo = _halo(r["lab"], fill, width, pad)
    mask = _fill_holes(dilate(fill, width + halo), int(max(30, (0.9 * tall) ** 2)))
    core = fill & (_inner(fill.astype(np.int32)) >= 2) if stroke >= 5 else fill   # away from the soft edge
    groups: list[list[int]] = []
    for i in range(len(inks)):
        for g in groups:
            if _d2(inks[i], inks[g[0]]) <= (1.5 * SAME) ** 2:
                g.append(i)
                break
        else:
            groups.append([i])
    nearest = np.stack([_d2(r["lab"], ink) for ink in inks]).argmin(axis=0)
    fills = []
    for g in groups:
        mine = np.isin(nearest, g) & fill
        px = mine & core if int((mine & core).sum()) >= 4 else mine
        if px.any():
            col = [int(v) for v in np.median(view[px], axis=0)]
            fills.append({"rgb": col, "hex": _hex(col), "share": round(float(mine.sum() / max(1, fill.sum())), 3)})
    fills.sort(key=lambda f: -f["share"])
    outline = None
    if ring is not None:
        band = (grow_distance(fill, width) <= width) & ~fill & _outline_like(r["lab"], ring)
        col = [int(v) for v in np.median(view[band], axis=0)] if band.any() else [0, 0, 0]
        outline = {"rgb": col, "hex": _hex(col), "width": int(width)}
    ys, xs = np.nonzero(mask)
    return {"origin": [wx0, wy0], "fill": fill, "mask": mask, "fills": fills, "outline": outline, "halo": int(halo),
            "glyph_height": round(tall, 1), "stroke": round(stroke, 1),
            "box": [int(xs.min()) + wx0, int(ys.min()) + wy0, int(xs.max()) + 1 + wx0, int(ys.max()) + 1 + wy0],
            "rounds": rounds}


def _nearest_region(ids: np.ndarray, keep: np.ndarray, reach: int) -> np.ndarray:
    """For pixels within `reach` steps of a kept region: that region's id (the first to arrive); elsewhere 0."""
    cur = np.where(keep[ids], ids, -1)
    for k in range(reach):
        nxt = cur.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)) + (((1, 1), (1, -1), (-1, 1), (-1, -1)) if k % 2 else ()):
            src = np.roll(cur, (dy, dx), axis=(0, 1))
            if dy == 1:
                src[0] = -1
            if dy == -1:
                src[-1] = -1
            if dx == 1:
                src[:, 0] = -1
            if dx == -1:
                src[:, -1] = -1
            take = (nxt < 0) & (src >= 0)
            nxt[take] = src[take]
        cur = nxt
    return np.where(cur < 0, 0, cur)


def _halo(lab: np.ndarray, fill: np.ndarray, width: int, pad: int) -> int:
    """Pixels to take past the outline: at least `pad` for the soft edge, more while one ring still differs from
    the next (a glow or a blurred edge), at most pad + 4."""
    most = width + pad + 5
    d = grow_distance(fill, most + 1)
    mean = [lab[d == k].mean(axis=0) if (d == k).any() else None for k in range(most + 2)]
    for k in range(width + pad, most + 1):
        a, b = mean[k], mean[k + 1]
        if a is None or b is None or float(((a - b) ** 2).sum()) < 1.5 ** 2:
            return k - width
    return most - width


def text_mask(picture, type_subjects: list[dict], *, ask=None, report: list | None = None) -> np.ndarray:
    """True on every pixel of the lettering of `type_subjects` (letters, outline, soft edge, counters), in the
    picture's own pixels. A subject where nothing letter-like is found adds nothing. `report`, when given, is
    filled with one row per subject: {"id", "found", "box", "pixels", "fills", "outline"}.

    `ask` is not used: the letters are found by code alone (kept so a caller can pass the same arguments as to the
    other steps)."""
    rgb = _as_rgb(picture)
    out = np.zeros(rgb.shape[:2], dtype=bool)
    for s in type_subjects:
        ink = find_ink(rgb, s)
        if ink is not None:
            x, y = ink["origin"]
            m = ink["mask"]
            out[y:y + m.shape[0], x:x + m.shape[1]] |= m
        if report is not None:
            report.append({"id": s.get("id"), "found": ink is not None, "box": ink and ink["box"],
                           "pixels": int(ink["mask"].sum()) if ink else 0, "fills": ink and [f["hex"] for f in ink["fills"]],
                           "outline": ink and ink["outline"] and {k: ink["outline"][k] for k in ("hex", "width")}})
    return out


# ---- repainting ------------------------------------------------------------------------------------------------------
def _known_mean(a: np.ndarray, known: np.ndarray, r: int = 2) -> np.ndarray:
    """Each pixel as the mean of the KNOWN pixels in the (2r+1)^2 window around it (its own value where none is):
    compression noise is averaged away and nothing of the letters leaks in."""
    h, w = known.shape
    k = 2 * r + 1

    def box(v):
        c = np.pad(v, ((r + 1, r), (r + 1, r))).cumsum(axis=0).cumsum(axis=1)
        return c[k:k + h, k:k + w] - c[:h, k:k + w] - c[k:k + h, :w] + c[:h, :w]
    n = box(known.astype(np.float64))
    out = a.astype(np.float64).copy()
    for c in range(a.shape[2]):
        s = box(np.where(known, a[..., c], 0).astype(np.float64))
        out[..., c] = np.where(n > 0, s / np.maximum(n, 1), out[..., c])
    return out.astype(np.float32)


def _first_known(known: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Along each row, left to right: the column of the last known pixel at or before each pixel (-1 = none yet)."""
    h, w = known.shape
    idx = np.where(known, np.arange(w, dtype=np.int32)[None, :], -1)
    return np.maximum.accumulate(idx, axis=1), np.arange(w, dtype=np.int32)[None, :]


def _rays(known: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """For eight directions: (y, x) of the first known pixel seen from each pixel, and how far it is (0 = none)."""
    h, w = known.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.int32)
    out = []

    def rows(k, flip):
        kk = k[:, ::-1] if flip else k
        src, col = _first_known(kk)
        dist = np.where(src >= 0, col - src, 0)
        if flip:
            src, dist = np.where(src >= 0, kk.shape[1] - 1 - src, -1)[:, ::-1], dist[:, ::-1]
        return src, dist
    for flip in (False, True):                                       # left, right
        src, dist = rows(known, flip)
        out.append((yy, np.maximum(src, 0), dist))
    for flip in (False, True):                                       # up, down
        src, dist = rows(known.T, flip)
        out.append((np.maximum(src.T, 0), xx, dist.T))
    for sign in (1, -1):                                             # the two diagonals, both ways
        # shear: pixel (y, x) goes to row x - sign*y (shifted to be >= 0), column y; a diagonal becomes a row
        key = xx - sign * yy
        key = key - key.min()
        sheet = np.zeros((int(key.max()) + 1, h), dtype=bool)
        sheet[key, yy] = known
        for flip in (False, True):
            src, dist = rows(sheet, flip)                            # src = the y of the known pixel on that diagonal
            sy = src[key, yy]
            d = dist[key, yy]
            sx = xx + sign * (sy - yy)
            ok = (sy >= 0) & (d > 0)
            out.append((np.where(ok, sy, 0), np.where(ok, sx, 0), np.where(ok, d, 0)))
    return out


def _shifted(a: np.ndarray, dy: int, dx: int, empty) -> np.ndarray:
    out = np.full_like(a, empty)
    h, w = a.shape
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = a[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def nearest_seed(seed: np.ndarray) -> np.ndarray:
    """For every pixel the flat index of the seed pixel that reaches it first, growing by turns in 4 and 8
    directions (about the nearest one); -1 where no seed can reach."""
    h, w = seed.shape
    idx = np.where(seed, np.arange(h * w, dtype=np.int64).reshape(h, w), -1)
    k = 0
    while (idx < 0).any():
        k += 1
        steps = ((1, 0), (-1, 0), (0, 1), (0, -1)) + (((1, 1), (1, -1), (-1, 1), (-1, -1)) if k % 2 == 0 else ())
        new = idx.copy()
        for dy, dx in steps:
            src = _shifted(idx, dy, dx, -1)
            take = (new < 0) & (src >= 0)
            new[take] = src[take]
        if np.array_equal(new, idx):
            break
        idx = new
    return idx


def fill_from_around(a: np.ndarray, hole: np.ndarray, *, agree: float = 14.0) -> np.ndarray:
    """`a` (H x W x 3, uint8) with the `hole` pixels repainted from the known pixels around them.

    Flat art is made of areas of one colour, so each area around the hole grows into it: a hole pixel belongs to
    the area of the known pixel nearest to it, and where a letter covered the edge between two areas the edge is
    carried on as a hard edge between them. Its colour is the mean of what it sees of that area in eight directions
    (the first known pixel left, right, up, down and along the diagonals, nearer ones counting more, only those
    within `agree` Lab units of its area), so a gradient stays a gradient. Seams between areas of nearly the same
    colour are then softened; seams between different colours stay hard."""
    if not hole.any():
        return a.copy()
    ys, xs = np.nonzero(hole)
    m = 48
    y0, y1 = max(0, int(ys.min()) - m), min(a.shape[0], int(ys.max()) + m + 1)
    x0, x1 = max(0, int(xs.min()) - m), min(a.shape[1], int(xs.max()) + m + 1)
    sub, h = a[y0:y1, x0:x1], hole[y0:y1, x0:x1]
    seed = ~dilate(h, 2)                        # the two pixels next to a letter still carry its soft edge
    if not seed.any():
        seed = ~h
        if not seed.any():
            return a.copy()
    smooth = _known_mean(sub, seed)
    lab = rgb_to_lab(np.clip(smooth, 0, 255).astype(np.uint8))
    hy, hx = np.nonzero(h)
    home = nearest_seed(seed)[hy, hx]
    width = sub.shape[1]
    own_rgb, own_lab = smooth[home // width, home % width], lab[home // width, home % width]
    total = np.zeros(len(hy), dtype=np.float32)
    value = np.zeros((len(hy), 3), dtype=np.float32)
    for sy, sx, dist in _rays(seed):
        d = dist[hy, hx].astype(np.float32)
        py, px = sy[hy, hx], sx[hy, hx]
        w = np.where((d > 0) & (((lab[py, px] - own_lab) ** 2).sum(axis=1) <= agree ** 2), 1.0 / np.maximum(d, 1.0) ** 2, 0.0)
        total += w
        value += smooth[py, px] * w[:, None]
    value = np.where(total[:, None] > 0, value / np.maximum(total[:, None], 1e-9), own_rgb)
    out = smooth.copy()
    out[~h] = sub[~h]
    out[hy, hx] = value
    crisp = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5))
    # where everything within reach is nearly one colour the seam is a step in a gradient: blur it away
    spread = sum((np.asarray(crisp.filter(ImageFilter.MaxFilter(9)), dtype=np.float32)[..., c]
                  - np.asarray(crisp.filter(ImageFilter.MinFilter(9)), dtype=np.float32)[..., c]) ** 2 for c in range(3))
    soft = np.asarray(crisp.filter(ImageFilter.GaussianBlur(3)))
    block = np.asarray(crisp).copy()
    calm = h & (spread <= 40.0 ** 2)
    block[calm] = soft[calm]
    res = a.copy()
    sub_out = sub.copy()
    sub_out[h] = block[h]
    res[y0:y1, x0:x1] = sub_out
    return res


def remove_text(clean, mask, dest: Path, *, fill=None) -> dict:
    """Write `clean` with the `mask` pixels (True, or white in a picture file) repainted from what is around them.
    Returns {"picture": Path, "repainted": share of the picture's pixels}. Characters and props are traced from this.

    `fill(rgb, hole) -> rgb` is the repaint; the default is `fill_from_around` (flat areas with hard edges).
    `clean.directional_fill` is the other one that exists: a blend along rows and columns, a little closer to the
    truth on average and a smear where two colours meet (numbers in experiments/looks_v3/text/REPORT.md)."""
    rgb = _as_rgb(clean)
    hole = mask if isinstance(mask, np.ndarray) else np.asarray(Image.open(mask).convert("L")) > 127
    hole = hole.astype(bool)
    if hole.shape != rgb.shape[:2]:
        raise ValueError(f"the mask is {hole.shape[1]} x {hole.shape[0]}, the picture {rgb.shape[1]} x {rgb.shape[0]}")
    out = (fill or fill_from_around)(np.ascontiguousarray(rgb), hole)
    out = np.clip(np.asarray(out), 0, 255).astype(np.uint8)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out).save(dest, "PNG")
    return {"picture": dest, "repainted": round(float(hole.mean()), 5)}


def check_removed(textfree, type_subjects: list[dict], *, ask=jev.ask, picture=None) -> list[dict]:
    """Ask Jev whether lettering can still be seen where each type subject was, in the text-free picture: one
    request per subject on a close crop. Returns [{"id", "left": 0-1 (Jev's yes), "box"}]; a subject whose box holds
    no lettering in `picture` (the picture before removal; default: not looked at) is still asked about.
    A ghost of the letters in a textured ground counts as left."""
    rgb = _as_rgb(textfree)
    before = None if picture is None else _as_rgb(picture)
    H, W = rgb.shape[:2]
    out = []
    for s in type_subjects:
        box = [int(round(float(v))) for v in s["box"]]
        if before is not None:
            ink = find_ink(before, s)
            box = ink["box"] if ink else box
        x0, y0, x1, y1 = box
        m = max(12, int(0.3 * (y1 - y0)))
        x0, y0, x1, y1 = max(0, x0 - m), max(0, y0 - m), min(W, x1 + m), min(H, y1 + m)
        if (x1 - x0) > 4 * (y1 - y0):               # Jev takes pictures up to 4 : 1
            grow = ((x1 - x0) // 4 - (y1 - y0)) // 2 + 1
            y0, y1 = max(0, y0 - grow), min(H, y1 + grow)
        crop = Image.fromarray(np.ascontiguousarray(rgb[y0:y1, x0:x1]))
        reply = ask({"pic": jev.IMG(crop)}, {"left": jev.noul("Are there letters, words or digits written in `pic`, or a clear ghost of them?")})
        out.append({"id": s.get("id"), "left": round(float(reply["answers"]["left"]["noul"]), 3), "box": [x0, y0, x1, y1]})
    return out


# ---- the type as a record: words, colours, sizes, font ----------------------------------------------------------------
TRYOUTS = Path(__file__).resolve().parents[2] / "work" / "font_tryouts"      # candidate fonts that were only tried
MAX_FONTS = 5                                                                 # candidates per style
EFFORT_TYPE = "low"


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TYPE_SCHEMA = _obj({
    "lines": {"type": "array", "items": {"type": "string"}},
    "styles": {"type": "array", "items": _obj({
        "look": {"type": "string"},
        "fonts": {"type": "array", "items": _obj({"family": {"type": "string"}, "weight": {"type": "integer"},
                                                    "italic": {"type": "boolean"}})}})},
    "runs": {"type": "array", "items": _obj({"text": {"type": "string"}, "style": {"type": "integer"}})},
})


def _squeeze(text: str) -> str:
    return "".join(str(text).split())


def check_type(data) -> None:
    """Raises ValueError listing what is wrong with Claude's reading (the message is shown back to Claude)."""
    from reelgen import fonts
    bad = []
    lines = data.get("lines") or []
    if not 1 <= len(lines) <= 8 or any(not str(t).strip() for t in lines):
        bad.append("`lines` must hold 1 to 8 non-empty lines")
    styles = data.get("styles") or []
    if not 1 <= len(styles) <= 4:
        bad.append("`styles` must hold 1 to 4 styles")
    for i, s in enumerate(styles):
        fs = s.get("fonts") or []
        if not 2 <= len(fs) <= MAX_FONTS + 1:
            bad.append(f"style {i}: give 3 to {MAX_FONTS} fonts")
        for f in fs:
            if not fonts.FAMILY.match(" ".join(str(f.get("family") or "").split())):
                bad.append(f"style {i}: {f.get('family')!r} is not a Google Fonts family name")
            if not 100 <= int(f.get("weight") or 0) <= 900:
                bad.append(f"style {i}: weight {f.get('weight')!r} must be 100 to 900")
    runs = data.get("runs") or []
    if not runs:
        bad.append("`runs` is empty")
    for r in runs:
        if not 0 <= int(r.get("style", -1)) < max(1, len(styles)):
            bad.append(f"run {r.get('text')!r}: style {r.get('style')!r} is not an index into `styles`")
    if _squeeze("".join(str(r.get("text", "")) for r in runs)) != _squeeze("".join(str(t) for t in lines)):
        bad.append("the runs, joined in order, must spell exactly the text of `lines` (spaces aside)")
    if bad:
        raise ValueError("; ".join(bad))


def tryout_font(family: str, weight=400, italic: bool = False, fetch=None) -> Path | None:
    """A file of one Google Fonts style to TRY a candidate with: the installed file when the style is installed,
    else a copy kept in work/font_tryouts (fetched once). None when Google Fonts has no such style. Trying a font
    does not add it to assets/fonts/google: only the font that wins is installed."""
    import urllib.error
    import urllib.parse

    from reelgen import fonts
    from reelgen.config import ROOT
    family = " ".join(str(family or "").split())
    if not fonts.FAMILY.match(family):
        return None
    w, i = fonts.clean_weight(weight), bool(italic)
    have = fonts.installed(family, w, i)
    if have:
        return ROOT / have["file"]
    path = TRYOUTS / fonts.file_name(family, w, i)
    if path.is_file():
        return path
    if path.with_suffix(".none").is_file():
        return None
    fetch = fetch or fonts._fetch
    url = f"{fonts.CSS_API}?family={urllib.parse.quote_plus(family)}:ital,wght@{1 if i else 0},{w}"
    try:
        found = fonts._SRC.search(fetch(url).decode("utf-8", "replace"))
        data = fetch(found.group(1)) if found else b""
    except (urllib.error.URLError, OSError, ValueError):
        return None                             # offline or refused: try again next time
    TRYOUTS.mkdir(parents=True, exist_ok=True)
    if not data.startswith(fonts._MAGIC):
        path.with_suffix(".none").write_text("no such style on Google Fonts")
        return None
    path.write_bytes(data)
    return path


def _font(path: Path, size: float, weight: int | None = None):
    from PIL import ImageFont
    f = ImageFont.truetype(str(path), max(4, int(round(size))))
    try:
        axes = f.get_variation_axes()
    except (OSError, AttributeError):
        return f
    values = []
    for a in axes:
        name = a["name"].decode() if isinstance(a["name"], bytes) else str(a["name"])
        lo, hi = a.get("minimum", a["default"]), a.get("maximum", a["default"])
        values.append(min(hi, max(lo, weight)) if weight and name.lower() == "weight" else a["default"])
    f.set_variation_by_axes(values)
    return f


def set_text(font, text: str, tracking: float = 0.0) -> tuple[np.ndarray, int, int]:
    """`text` drawn with `font`, `tracking` px added after every character. Returns the ink as a bool array cut to
    its box, and where that box's left / top edge is from the pen (the start of the baseline): (mask, dx, dy)."""
    from PIL import ImageDraw
    size = font.size
    xs = [font.getlength(text[:i]) + i * tracking for i in range(len(text))]
    width = int(xs[-1] + font.getlength(text[-1]) + 4 * size) if text else 4 * size
    im = Image.new("L", (max(8, width), 4 * size), 0)
    d = ImageDraw.Draw(im)
    ox, oy = 2 * size, int(2.5 * size)
    for ch, x in zip(text, xs):
        if not ch.isspace():
            d.text((ox + x, oy), ch, font=font, fill=255, anchor="ls")
    a = np.asarray(im) > 110
    ys, xx = np.nonzero(a)
    if len(ys) == 0:
        return np.zeros((1, 1), dtype=bool), 0, 0
    return a[ys.min():ys.max() + 1, xx.min():xx.max() + 1], int(xx.min()) - ox, int(ys.min()) - oy


def _stroke_of(mask: np.ndarray) -> float:
    """Mean stroke width of a lettering mask: area over half its outline length."""
    if not mask.any():
        return 0.0
    m = np.pad(mask, 1)
    rim = m & ~_all_neighbours(m)
    return float(2.0 * m.sum() / max(1, rim.sum()))


def _all_neighbours(m: np.ndarray) -> np.ndarray:
    out = m.copy()
    out[1:] &= m[:-1]
    out[:-1] &= m[1:]
    out[:, 1:] &= m[:, :-1]
    out[:, :-1] &= m[:, 1:]
    return out


def fit_run(mask: np.ndarray, text: str, path: Path, weight: int | None = None) -> dict | None:
    """Set `text` in the font at `path` so its ink is as tall and as wide as `mask` (the letters' pixels cut to their
    box), and say how well the shapes agree: {"size": font px, "tracking": px per character, "iou": 0-1,
    "stroke": rendered stroke px, "dx", "dy": ink box from the pen}. None when the font cannot draw the text."""
    h, w = mask.shape
    if h < 4 or w < 4 or not text.strip():
        return None
    try:
        ref, _, _ = set_text(_font(path, 200, weight), text)
    except (OSError, ValueError):
        return None
    if ref.shape[0] < 8:
        return None
    size = 200.0 * h / ref.shape[0]
    tracking = 0.0
    for _ in range(3):                         # size from the height, then tracking from the width
        got, _, _ = set_text(_font(path, size, weight), text, tracking)
        size *= h / max(1, got.shape[0]) if abs(got.shape[0] - h) > 1 else 1.0
        tracking += (w - got.shape[1]) / max(1, len(text) - 1)
        tracking = float(np.clip(tracking, -0.12 * size, 0.2 * size))
    font = _font(path, size, weight)
    got, dx, dy = set_text(font, text, tracking)
    fitted = np.asarray(Image.fromarray(got.astype(np.uint8) * 255).resize((w, h), Image.BILINEAR)) > 127
    iou = float((fitted & mask).sum() / max(1, (fitted | mask).sum()))
    return {"size": round(float(font.size), 1), "tracking": round(tracking, 2), "iou": round(iou, 4),
            "stroke": round(_stroke_of(got), 2), "dx": dx, "dy": dy, "ink": [int(got.shape[1]), int(got.shape[0])]}


def pick_font(samples: list[tuple[np.ndarray, str]], candidates: list[dict], *, load=tryout_font) -> list[dict]:
    """Rank candidate fonts for one style. `samples` are (letters' mask cut to its box, the text it spells);
    `candidates` are {"family", "weight", "italic"}. Each candidate sets every sample's text at the sample's size and
    is scored by how much of the ink overlaps (intersection over union, weighted by sample area), less a little for
    letter-spacing far from the font's own. Returns the candidates best first, each with "score", "iou", "tracking"
    (em), "stroke_ratio" (picture's stroke over the font's: above 1 = the picture is bolder), "file", or "error"."""
    from reelgen import fonts
    out = []
    seen = set()
    for c in candidates:
        fam = " ".join(str(c.get("family") or "").split())
        key = (fam.lower(), fonts.clean_weight(c.get("weight")), bool(c.get("italic")))
        if key in seen:
            continue
        seen.add(key)
        row = {"family": fam, "weight": key[1], "italic": key[2]}
        path = load(fam, key[1], key[2])
        if path is None:
            out.append({**row, "score": 0.0, "error": "not available from Google Fonts"})
            continue
        fits = [(m, fit_run(m, t, Path(path), key[1])) for m, t in samples]
        fits = [(m, f) for m, f in fits if f is not None]
        if not fits:
            out.append({**row, "score": 0.0, "error": "could not set the text"})
            continue
        area = np.array([m.sum() for m, _ in fits], dtype=np.float64)
        iou = float(np.average([f["iou"] for _, f in fits], weights=area))
        track = float(np.average([f["tracking"] / f["size"] for _, f in fits], weights=area))
        ratio = float(np.average([_stroke_of(m) / max(0.5, f["stroke"]) for m, f in fits], weights=area))
        out.append({**row, "score": round(iou - 0.6 * max(0.0, abs(track) - 0.02), 4), "iou": round(iou, 4),
                    "tracking": round(track, 4), "stroke_ratio": round(ratio, 3), "file": str(path)})
    return sorted(out, key=lambda r: -r["score"])


def _line_bands(fill: np.ndarray, n: int) -> list[tuple[int, int]]:
    """Rows of each of `n` text lines: the block is cut at the emptiest rows near where equal lines would part."""
    rows = fill.sum(axis=1).astype(np.float64)
    ys = np.flatnonzero(rows)
    top, bottom = int(ys.min()), int(ys.max()) + 1
    cuts = [top]
    step = (bottom - top) / n
    for i in range(1, n):
        mid = top + i * step
        lo, hi = int(max(cuts[-1] + 2, mid - 0.4 * step)), int(min(bottom - 2, mid + 0.4 * step))
        if hi <= lo:
            cuts.append(int(mid))
            continue
        seg = rows[lo:hi]
        low = np.flatnonzero(seg <= seg.min() + 1e-9)
        cuts.append(lo + int(low[len(low) // 2]))
    cuts.append(bottom)
    bands = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        inside = np.flatnonzero(rows[a:b])
        bands.append((a + int(inside.min()), a + int(inside.max()) + 1) if len(inside) else (a, b))
    return bands


def _slant(mask: np.ndarray) -> float:
    """Degrees the letters lean to the right (0 = upright): the shear that makes their columns sharpest."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 40 or mask.shape[0] < 10:
        return 0.0
    yc = ys.mean()

    def sharp(deg: float) -> float:
        x = np.round(xs + (ys - yc) * math.tan(math.radians(deg))).astype(np.int64)
        hist = np.bincount(x - x.min())
        return float((hist.astype(np.float64) ** 2).sum())
    coarse = max(range(-24, 25, 3), key=sharp)
    best = max((coarse + d for d in (-2, -1, 0, 1, 2)), key=sharp)
    return 0.0 if abs(best) < 3 or sharp(best) < 1.04 * sharp(0) else float(best)


def _case(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    words = [w for w in text.split() if any(c.isalpha() for c in w)]
    if not letters:
        return "none"
    if all(c.isupper() for c in letters):
        return "upper"
    if all(c.islower() for c in letters):
        return "lower"
    first = [next(c for c in w if c.isalpha()) for w in words]
    rest_lower = all(c.islower() for w in words for c in [x for x in w if x.isalpha()][1:])
    if rest_lower and all(c.isupper() for c in first):
        return "title" if len(words) > 1 else "sentence"
    if rest_lower and first[0].isupper():
        return "sentence"
    return "mixed"


def _align(boxes: list[list[int]], picture_w: int) -> str:
    lefts, rights = [b[0] for b in boxes], [b[2] for b in boxes]
    mids = [(b[0] + b[2]) / 2 for b in boxes]
    span = max(rights) - min(lefts)
    if len(boxes) > 1:
        spread = {"left": max(lefts) - min(lefts), "center": max(mids) - min(mids), "right": max(rights) - min(rights)}
        best = min(spread, key=spread.get)
        if spread[best] <= 0.08 * span:
            return best
    mid = (min(lefts) + max(rights)) / 2
    if abs(mid - picture_w / 2) <= 0.04 * picture_w:
        return "center"
    return "left" if mid < picture_w / 2 else "right"


def _split_runs(lines: list[str], runs: list[dict]) -> list[list[tuple[int, str]]]:
    """Claude's runs laid onto the lines: per line, [(style, text)] in reading order."""
    styles = [int(r["style"]) for r in runs for ch in str(r["text"]) if not ch.isspace()]
    out, pos = [], 0
    for line in lines:
        cur: list[list] = []
        for ch in str(line):
            if ch.isspace():
                if cur:
                    cur[-1][1] += ch
                continue
            st = styles[pos] if pos < len(styles) else (cur[-1][0] if cur else 0)
            pos += 1
            if cur and cur[-1][0] == st:
                cur[-1][1] += ch
            else:
                cur.append([st, ch])
        out.append([(st, t.strip()) for st, t in cur if t.strip()])
    return out


def _run_boxes(fill: np.ndarray, band: tuple[int, int], texts: list[str], tall: float) -> list[tuple[int, int]]:
    """Columns of each run in a line: the line's ink is shared out by the runs' lengths, each border moved to the
    nearest column without ink."""
    strip = fill[band[0]:band[1]]
    cols = strip.any(axis=0)
    xs = np.flatnonzero(cols)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    if len(texts) == 1:
        return [(x0, x1)]
    weight = np.array([max(1, len(_squeeze(t))) + 0.35 * t.count(" ") for t in texts], dtype=np.float64)
    marks = x0 + (x1 - x0) * np.cumsum(weight)[:-1] / weight.sum()
    empty = np.flatnonzero(~cols[x0:x1]) + x0
    borders = [x0]
    for mk in marks:
        near = empty[np.abs(empty - mk) <= max(6.0, 1.5 * tall)] if len(empty) else empty
        if len(near):
            # the widest gap near the mark: its middle column
            runs_ = np.split(near, np.flatnonzero(np.diff(near) > 1) + 1)
            gap = max(runs_, key=lambda g: len(g) - 0.15 * abs(g.mean() - mk))
            borders.append(int(gap[len(gap) // 2]))
        else:
            borders.append(int(round(mk)))
    borders.append(x1)
    borders = sorted(borders)
    return [(a, max(a + 1, b)) for a, b in zip(borders[:-1], borders[1:])]


def _text_svg(runs: list[dict], styles: list[dict], outline: dict | None, origin=(0, 0), scale: float = 1.0) -> str:
    """The runs as SVG <text> elements (picture px, moved by -origin and enlarged by scale)."""
    from xml.sax.saxutils import escape
    parts = []
    for r in runs:
        st = styles[r["style"]]
        f = st["font"]
        if not f:
            continue
        stroke = ""
        if outline:
            stroke = (f' stroke="{outline["color"]}" stroke-width="{2 * outline["width"] * scale:.1f}" stroke-linejoin="round"'
                      ' paint-order="stroke"')
        parts.append(
            f'<text x="{(r["x"] - origin[0]) * scale:.1f}" y="{(r["baseline"] - origin[1]) * scale:.1f}" '
            f'font-family="&apos;{escape(f["family"])}&apos;" font-weight="{f["weight"]}" font-style="{"italic" if f["italic"] else "normal"}" '
            f'font-size="{r["size"] * scale:.1f}" letter-spacing="{r["tracking"] * scale:.2f}" fill="{r["fill"]}"{stroke} '
            f'xml:space="preserve">{escape(r["text"])}</text>')
    return "\n".join(parts)


def _draw_runs(base: Image.Image, runs: list[dict], styles: list[dict], outline: dict | None, origin, scale: float) -> Image.Image:
    """The runs drawn on `base` with Pillow (used when no browser renders the SVG)."""
    from PIL import ImageDraw
    im = base.copy()
    d = ImageDraw.Draw(im)
    for r in runs:
        f = styles[r["style"]]["font"]
        if not f or not f.get("path"):
            continue
        font = _font(Path(f["path"]), r["size"] * scale, f["weight"])
        x, y = (r["x"] - origin[0]) * scale, (r["baseline"] - origin[1]) * scale
        for i, ch in enumerate(r["text"]):
            if ch.isspace():
                continue
            at = (x + font.getlength(r["text"][:i]) + i * r["tracking"] * scale, y)
            kw = {"stroke_width": int(round(outline["width"] * scale)), "stroke_fill": outline["color"]} if outline else {}
            d.text(at, ch, font=font, fill=r["fill"], anchor="ls", **kw)
    if outline:                                 # fills again, so a neighbour's outline never covers a letter
        for r in runs:
            f = styles[r["style"]]["font"]
            if not f or not f.get("path"):
                continue
            font = _font(Path(f["path"]), r["size"] * scale, f["weight"])
            x, y = (r["x"] - origin[0]) * scale, (r["baseline"] - origin[1]) * scale
            for i, ch in enumerate(r["text"]):
                if not ch.isspace():
                    d.text((x + font.getlength(r["text"][:i]) + i * r["tracking"] * scale, y), ch, font=font, fill=r["fill"], anchor="ls")
    return im


def grade(score: float, margin: float) -> str:
    """How far a picked font can be trusted: "good" (the shapes agree and it beat the next candidate clearly),
    "poor" (under half of the ink overlaps: Google Fonts likely has no such face, or the letters were damaged),
    else "fair" (a face of the right kind; a sibling may be the true one)."""
    return "poor" if score < 0.5 else "good" if score >= 0.7 and margin >= 0.04 else "fair"


def read_type(clean, subject: dict, out_dir: Path, *, llm=None, model: str | None = None, ask=None, load=tryout_font,
              install=None, browser: bool = True, reading: dict | None = None, more_fonts: list[dict] | None = None) -> dict:
    """One `type` subject as a record, written to out_dir/type.json, with out_dir/compare.png (the picture's crop |
    the same words set in the chosen font over the repainted ground) and out_dir/type_crop.png (what Claude was
    shown; not crop.png, which the studio writes itself for every subject).

    Measured from the pixels: fill colour per style, outline colour and width, soft edge, slant, letter heights,
    line height, alignment, box. Read by Claude (one call, the crop attached): the words line by line, the runs that
    look different, and up to five candidate Google Fonts per style. The font is then PICKED by code: every candidate
    sets the same words at the same size (`pick_font`), the best overlap wins, and its weight is moved a step when the
    picture's strokes are clearly bolder or lighter. Only the winner is installed (`install`, default
    `reelgen.fonts.install`); the others are tried from work/font_tryouts (`load`).

    `reading` is a previous record's "reading" (Claude's answer): with it Claude is not called again. `more_fonts`
    are candidates added to every style, e.g. the fonts picked for the look's other lettering: three letters of a
    headline cannot tell two grotesques apart, a whole look can.

    Returns type.json's content plus {"json": Path, "compare": Path}. When no lettering is found in the box the
    record is {"id", "found": False} and Claude is not called. `ask` (Jev) is not used."""
    from reelgen import fonts
    t0 = time.time()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rgb = _as_rgb(clean)
    H, W = rgb.shape[:2]
    install = install or fonts.install
    ink = find_ink(rgb, subject)
    if ink is None:
        record = {"id": subject.get("id"), "found": False}
        (out_dir / "type.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        return {**record, "json": out_dir / "type.json", "compare": None}
    ox, oy = ink["origin"]
    fill = ink["fill"]
    bx0, by0, bx1, by1 = ink["box"]
    m = max(8, int(round(0.35 * ink["glyph_height"])))
    cx0, cy0, cx1, cy1 = max(0, bx0 - m), max(0, by0 - m), min(W, bx1 + m), min(H, by1 + m)
    crop = Image.fromarray(np.ascontiguousarray(rgb[cy0:cy1, cx0:cx1]))
    scale = max(1.0, min(4.0, 900.0 / max(crop.size)))
    big = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.LANCZOS)
    big.save(out_dir / "type_crop.png")

    colours = ", ".join(f["hex"] for f in ink["fills"])
    if reading is not None:
        check_type(reading)
    data = reading if reading is not None else llm.ask("studio_trace_type",
                   {"fill_colours": colours, "outline": (f'{ink["outline"]["hex"]}, about {ink["outline"]["width"]} px wide'
                                                         if ink["outline"] else "none"),
                    "max_fonts": str(MAX_FONTS)},
                   schema=TYPE_SCHEMA, images=[out_dir / "type_crop.png"], model=model, effort=EFFORT_TYPE, max_tokens=4000,
                   validate=check_type, retries=1)
    lines = [" ".join(str(t).split()) for t in data["lines"]]
    per_line = _split_runs(lines, data["runs"])
    bands = _line_bands(fill, len(lines))
    view = rgb[oy:oy + fill.shape[0], ox:ox + fill.shape[1]]
    core = fill & (_inner(fill.astype(np.int32)) >= 2) if ink["stroke"] >= 5 else fill

    runs, line_boxes = [], []
    for li, (band, parts) in enumerate(zip(bands, per_line)):
        if not parts:
            continue
        spans = _run_boxes(fill, band, [t for _, t in parts], ink["glyph_height"])
        strip_cols = np.flatnonzero(fill[band[0]:band[1]].any(axis=0))
        line_boxes.append([int(strip_cols.min()) + ox, band[0] + oy, int(strip_cols.max()) + 1 + ox, band[1] + oy])
        for (style, text_), (xa, xb) in zip(parts, spans):
            piece = fill[band[0]:band[1], xa:xb]
            ys, xs = np.nonzero(piece)
            if len(ys) < 6:
                continue
            ya, yb, xa2, xb2 = band[0] + int(ys.min()), band[0] + int(ys.max()) + 1, xa + int(xs.min()), xa + int(xs.max()) + 1
            px = (core if core[ya:yb, xa2:xb2].sum() >= 6 else fill)[ya:yb, xa2:xb2]
            col = [int(v) for v in np.median(view[ya:yb, xa2:xb2][px], axis=0)]
            runs.append({"line": li, "style": style, "text": text_, "fill": _hex(col),
                         "box": [xa2 + ox, ya + oy, xb2 + ox, yb + oy], "_mask": fill[ya:yb, xa2:xb2]})
    if not runs:
        raise ValueError("the words Claude read could not be laid onto the letters that were found")

    styles = []
    for si, st in enumerate(data["styles"]):
        mine = sorted([r for r in runs if r["style"] == si], key=lambda r: -int(r["_mask"].sum()))
        if not mine:
            styles.append({"look": st["look"], "text": "", "fill": None, "font": None, "candidates": []})
            continue
        samples = [(r["_mask"], r["text"]) for r in mine[:3]]
        ranked = pick_font(samples, [*st["fonts"][:MAX_FONTS], *(more_fonts or [])], load=load)
        best = ranked[0] if ranked and not ranked[0].get("error") else None
        if best:                                # the weight: a step when the picture's strokes are bolder / lighter
            for _ in range(2):
                step = 100 if best["stroke_ratio"] > 1.12 else -100 if best["stroke_ratio"] < 0.89 else 0
                w2 = best["weight"] + step
                if not step or not 100 <= w2 <= 900 or any(c["family"] == best["family"] and c["weight"] == w2 and c["italic"] == best["italic"] for c in ranked):
                    break
                more = pick_font(samples, [{"family": best["family"], "weight": w2, "italic": best["italic"]}], load=load)
                ranked = sorted([*ranked, *more], key=lambda r: -r["score"])
                if more[0].get("error") or more[0]["score"] <= best["score"]:
                    break
                best = more[0]
        font = None
        if best:
            got = install(best["family"], best["weight"], best["italic"])
            font = {"family": best["family"], "weight": best["weight"], "italic": best["italic"], "path": best["file"],
                    "file": got["file"] if got else None, "source": got["source"] if got else None,
                    "score": best["score"],
                    "margin": round(best["score"] - max([c["score"] for c in ranked if c["family"] != best["family"]] or [0.0]), 4)}
            font["match"] = grade(font["score"], font["margin"])
        px = np.concatenate([view[r["box"][1] - oy:r["box"][3] - oy, r["box"][0] - ox:r["box"][2] - ox][r["_mask"]] for r in mine])
        col = [int(v) for v in np.median(px, axis=0)]
        styles.append({"look": st["look"], "text": " ".join(r["text"] for r in sorted(mine, key=lambda r: (r["line"], r["box"][0]))),
                       "fill": _hex(col), "font": font,
                       "candidates": [{k: v for k, v in c.items() if k != "file"} for c in ranked]})

    # every run set in its style's font: one size per style, tracking and place per run
    for si, st in enumerate(styles):
        mine = [r for r in runs if r["style"] == si]
        if not st["font"] or not mine:
            continue
        path, weight = Path(st["font"]["path"]), st["font"]["weight"]
        fits = {id(r): fit_run(r["_mask"], r["text"], path, weight) for r in mine}
        ok = [r for r in mine if fits[id(r)]]
        if not ok:
            continue
        size = _wmedian([fits[id(r)]["size"] for r in ok], [r["_mask"].sum() for r in ok])
        font = _font(path, size, weight)
        cap, _, _ = set_text(font, "H")
        xh, _, _ = set_text(font, "x")
        st.update(size=round(float(font.size), 1), cap_height=int(cap.shape[0]), x_height=int(xh.shape[0]))
        for r in ok:
            w = r["box"][2] - r["box"][0]
            track = 0.0
            for _ in range(3):
                got, dx, dy = set_text(font, r["text"], track)
                track = float(np.clip(track + (w - got.shape[1]) / max(1, len(r["text"]) - 1), -0.12 * size, 0.2 * size))
            got, dx, dy = set_text(font, r["text"], track)
            # the ink boxes share their left edge and their vertical middle
            x_pen = r["box"][0] - dx
            base = (r["box"][1] + r["box"][3]) / 2 - (dy + got.shape[0] / 2)
            r.update(size=float(font.size), tracking=round(track, 2), x=round(float(x_pen), 1), baseline=round(float(base), 1))
    runs = [r for r in runs if "size" in r]

    main = max(range(len(styles)), key=lambda i: sum(int(r["_mask"].sum()) for r in runs if r["style"] == i)) if runs else 0
    outline = {"color": ink["outline"]["hex"], "width": ink["outline"]["width"]} if ink["outline"] else None
    tops = [b[1] for b in line_boxes]
    slant = _slant(fill)
    record = {
        "id": subject.get("id"), "found": True, "text": "\n".join(lines), "lines": lines, "case": _case(" ".join(lines)),
        "box": ink["box"], "align": _align(line_boxes, W) if line_boxes else "center", "slant": slant,
        "letter_height": styles[main].get("cap_height"), "x_height": styles[main].get("x_height"),
        "glyph_height": ink["glyph_height"], "stroke": ink["stroke"],
        "line_height": round(float(np.median(np.diff(tops))), 1) if len(tops) > 1 else None,
        "fill": styles[main]["fill"], "outline": outline, "soft_edge": ink["halo"], "shadow": None,
        "font": styles[main]["font"] and {k: v for k, v in styles[main]["font"].items() if k != "path"},
        "match": styles[main]["font"]["match"] if styles[main]["font"] else None,
        "styles": [{**{k: v for k, v in s.items() if k != "font"},
                    "font": s["font"] and {k: v for k, v in s["font"].items() if k != "path"}} for s in styles],
        "runs": [{k: v for k, v in r.items() if not k.startswith("_")} for r in runs],
        "picture": [W, H], "reading": data,
    }
    record["svg"] = _text_svg(runs, styles, outline)

    # compare.png: the crop | the words set in the chosen fonts over the repainted ground
    local = np.zeros((cy1 - cy0, cx1 - cx0), dtype=bool)
    mk = ink["mask"]
    my0, mx0 = oy - cy0, ox - cx0
    ys, xs = np.nonzero(mk)
    keep = (ys + my0 >= 0) & (ys + my0 < local.shape[0]) & (xs + mx0 >= 0) & (xs + mx0 < local.shape[1])
    local[ys[keep] + my0, xs[keep] + mx0] = True
    ground = Image.fromarray(fill_from_around(np.ascontiguousarray(np.asarray(crop)), local))
    ground_big = ground.resize(big.size, Image.LANCZOS)
    reset = None
    if browser and all(s["font"] and s["font"].get("file") for s in styles if s["font"]):
        try:
            import base64
            import io

            from reelgen.looktrace import render
            buf = io.BytesIO()
            ground_big.save(buf, "PNG")
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {big.width} {big.height}">'
                   f'<image href="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}" width="{big.width}" height="{big.height}"/>'
                   f'{_text_svg(runs, styles, outline, (cx0, cy0), scale)}</svg>')
            render.svg_to_png(svg, out_dir / "_reset.png", big.width, big.height)
            reset = Image.open(out_dir / "_reset.png").convert("RGB")
            (out_dir / "_reset.png").unlink(missing_ok=True)
            record["drawn_by"] = "browser"
        except Exception:                       # noqa: BLE001 - no browser here: draw with Pillow instead
            reset = None
    if reset is None:
        reset = _draw_runs(ground_big, runs, styles, outline, (cx0, cy0), scale)
        record["drawn_by"] = "pillow"
    sheet = Image.new("RGB", (big.width * 2 + 12, big.height), (255, 255, 255))
    sheet.paste(big, (0, 0))
    sheet.paste(reset, (big.width + 12, 0))
    sheet.save(out_dir / "compare.png")
    diff = np.abs(np.asarray(big, dtype=np.float32) - np.asarray(reset, dtype=np.float32)).mean(axis=2) / 255.0
    record["diff"] = round(float(diff.mean()), 4)
    record["seconds"] = round(time.time() - t0, 1)
    (out_dir / "type.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return {**record, "json": out_dir / "type.json", "compare": out_dir / "compare.png"}
