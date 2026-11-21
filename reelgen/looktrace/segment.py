"""What is in a cleaned reference picture, and which pixels belong to which part (contract: docs/looktrace.md).

    find_subjects(clean, llm=, model=)              Claude lists the subjects and their parts; Jev tightens the boxes
                                                    (each with a short `name`, an `id` made from it, and `describe`)
    label_parts(clean, subject, out_dir, llm=, model=)   the subject's crop becomes a label map, one value per part

Why regions and numbers: Claude cannot paint a mask and Jev's boxes are only pointers (they fail on small and on
overlapping things), but flat-colour artwork falls apart into a few dozen regions of near-uniform colour by itself.
So the pixels are split by code (`split_regions`), the regions are numbered on a picture (`draw_sheets`) and Claude
only says which part each number belongs to. Jev's box per part goes into the prompt as a hint and is used afterwards
to catch answers that cannot be right (a region far outside its part's box); those are asked again once.

`labels.json` adds to the contract: `regions` (how many were numbered), `radius` (the palette that was used), `sheets`
(how many numbered pictures Claude read), `pixels` (per part id), `answers` (region number -> answer), `flagged` /
`changed` (answers that were asked again, and how many of them changed), `calls` and `seconds`. Its `unlabelled` is
the share of the crop's pixels that sat in regions too small to number and took the label of the numbered region
around them. Nothing here keeps state between calls: the studio labels several subjects at once on threads.

On the presenter of the presenter experiment (the only picture with a hand-made label map) this agrees with the
map on 95% of the figure's pixels, where the best possible labelling of the same regions reaches 96%
(experiments/looks_v3/segment/eval_presenter.py and oracle_presenter.py).
"""
from __future__ import annotations

import heapq
import json
import re
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from reelgen.looktrace import PART_KINDS, SUBJECT_KINDS, jev

# ---- knobs ---------------------------------------------------------------------------------------------------------
RADII = (15.0, 11.0, 8.5, 6.5)          # palette radius in Lab units, coarse to fine (see regions_of)
TARGET = (40, 150)                      # regions that cover COVER of the crop should number about this many
COVER = 0.97
MAX_NUMBERED = 170                      # more numbers than this cannot be read off the sheets
SPECK = 9                               # px at scale 1: smaller regions are merged into their most similar neighbour
SMALLEST = 22                           # px at scale 1: the smallest region that still gets a number
MARGIN = 0.06                           # of the subject's box, added on every side of the crop
SHEET_SIDE = 1568                       # a picture sent to Claude is at most this long ...
SHEET_PIXELS = 1_150_000                # ... and about this many pixels (above that the API scales it down)
FONT_PX = 15
JEV_SURE = 0.5                          # a Box under this confidence is not trusted
OVERLAP = 0.3                           # IoU from which Jev's box "overlaps" Claude's
SECOND_PIECE = 0.25                     # of a part's area near its box: that much far from it is a second piece, not a slip
NOT_PARTS = ("background", "other-subject")
OUTLINES = ((255, 0, 255), (0, 255, 255), (60, 255, 0), (255, 235, 0), (255, 40, 40))
_OUTLINE_NAMES = dict(zip(OUTLINES, ("magenta", "cyan", "bright green", "yellow", "red")))

_KEBAB = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    return _KEBAB.sub("-", str(text).lower()).strip("-")


def _label(text) -> str:
    """A short name as the review panel shows it: no leading article, first letter in upper case."""
    words = str(text).split()
    if len(words) > 1 and words[0].lower() in ("the", "a", "an"):
        words = words[1:]
    out = " ".join(words)
    return out[:1].upper() + out[1:]


def _unique(base: str, taken: set[str]) -> str:
    """`base`, or `base-2`, `base-3`... when it is taken already; the result is added to `taken`."""
    out, k = base, 2
    while out in taken:
        out, k = f"{base}-{k}", k + 1
    taken.add(out)
    return out


# ---- colour --------------------------------------------------------------------------------------------------------
_LIN = np.where(np.arange(256) / 255.0 <= 0.04045, np.arange(256) / 255.0 / 12.92,
                ((np.arange(256) / 255.0 + 0.055) / 1.055) ** 2.4).astype(np.float32)
_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
                 [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)
_WHITE = np.array([0.95047, 1.0, 1.08883], dtype=np.float32)


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """uint8 RGB (any shape ending in 3) -> float32 CIE Lab."""
    xyz = _LIN[rgb] @ _XYZ.T / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])],
                    axis=-1).astype(np.float32)


def colour_name(rgb) -> str:
    """A plain word for a colour, to go next to its hex in the prompt."""
    r, g, b = (int(v) for v in rgb)
    mx, mn = max(r, g, b), min(r, g, b)
    light = (mx + mn) / 510.0
    if mx - mn < 18 or (mx - mn) / max(mx, 1) < 0.12:
        return ("black" if light < 0.2 else "dark grey" if light < 0.4 else "grey" if light < 0.7
                else "light grey" if light < 0.9 else "white")
    if mx == r:
        hue = ((g - b) / (mx - mn)) % 6
    elif mx == g:
        hue = (b - r) / (mx - mn) + 2
    else:
        hue = (r - g) / (mx - mn) + 4
    hue *= 60
    sat = (mx - mn) / max(mx, 1)
    if hue < 12 or hue >= 345:
        base = "red" if light < 0.62 else "pink"
    elif hue < 50:                                       # oranges, browns, skin tones, creams
        base = "brown" if light < 0.42 else "cream" if light > 0.8 and sat < 0.3 else "tan" if sat < 0.5 else "orange"
    else:
        base = ("yellow" if hue < 70 else "green" if hue < 165 else "teal" if hue < 195 else "blue" if hue < 255
                else "purple" if hue < 295 else "pink")
    if base in ("brown", "cream", "tan"):
        return "dark brown" if light < 0.25 else base
    return f"dark {base}" if light < 0.3 else f"light {base}" if light > 0.72 else base


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


# ---- regions of near-uniform colour --------------------------------------------------------------------------------
def quantise(lab: np.ndarray, radius: float, max_colours: int = 96) -> np.ndarray:
    """Palette index per pixel. The palette is found on a histogram: the fullest bins lead, a bin starts a new
    colour when it is further than `radius` from every colour so far, then two rounds of k-means on the bins."""
    h, w, _ = lab.shape
    q = np.round(lab.reshape(-1, 3) / 2.0).astype(np.int32)
    key = (q[:, 0] << 16) | ((q[:, 1] + 128) << 8) | (q[:, 2] + 128)
    bins, inverse, counts = np.unique(key, return_inverse=True, return_counts=True)
    centre = np.stack([(bins >> 16), ((bins >> 8) & 255) - 128, (bins & 255) - 128], axis=1).astype(np.float32) * 2.0
    order = np.lexsort((bins, -counts))               # fullest first, ties by colour: deterministic
    r2 = radius * radius
    near = np.full(len(bins), np.inf, dtype=np.float32)
    leaders: list[int] = []
    for i in order:
        if near[i] > r2:
            leaders.append(int(i))
            near = np.minimum(near, ((centre - centre[i]) ** 2).sum(axis=1))
            if len(leaders) >= max_colours:
                break
    pal = centre[leaders].copy()
    weight = counts.astype(np.float64)
    assign = np.zeros(len(bins), dtype=np.int64)
    for _ in range(3):
        d = ((centre[:, None, :] - pal[None, :, :]) ** 2).sum(axis=2)
        assign = d.argmin(axis=1)
        total = np.bincount(assign, weights=weight, minlength=len(pal))
        for c in range(3):
            s = np.bincount(assign, weights=weight * centre[:, c], minlength=len(pal))
            pal[:, c] = np.where(total > 0, s / np.maximum(total, 1), pal[:, c])
    return assign[inverse].reshape(h, w).astype(np.int32)


def components(q: np.ndarray) -> np.ndarray:
    """4-connected components of equal values: int32 ids 0..n-1 in reading order of their first pixel."""
    h, w = q.shape
    start = np.ones((h, w), dtype=bool)
    start[:, 1:] = q[:, 1:] != q[:, :-1]
    run = (np.cumsum(start.ravel()) - 1).reshape(h, w)            # one id per horizontal run
    n = int(run[-1, -1]) + 1
    same = q[1:] == q[:-1]
    pairs = np.unique(run[:-1][same].astype(np.int64) * n + run[1:][same])
    a, b = pairs // n, pairs % n
    lab = np.arange(n, dtype=np.int64)
    while True:                                                    # min-label propagation with pointer jumping
        m = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, a, m)
        np.minimum.at(new, b, m)
        while True:
            jump = new[new]
            if np.array_equal(jump, new):
                break
            new = jump
        if np.array_equal(new, lab):
            break
        lab = new
    _, ids = np.unique(lab, return_inverse=True)
    return ids[run].astype(np.int32)


def _edges(rmap: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pairs of touching regions (a < b) and the length of the border they share, in pixel sides."""
    n = int(rmap.max()) + 1
    keys = []
    for x, y in ((rmap[:, :-1], rmap[:, 1:]), (rmap[:-1], rmap[1:])):
        diff = x != y
        lo, hi = np.minimum(x[diff], y[diff]).astype(np.int64), np.maximum(x[diff], y[diff]).astype(np.int64)
        keys.append(lo * n + hi)
    pairs, length = np.unique(np.concatenate(keys), return_counts=True)
    return pairs // n, pairs % n, length


class _Graph:
    """Regions with their size, colour sum and neighbours, for merging."""

    def __init__(self, rmap: np.ndarray, lab: np.ndarray):
        flat = rmap.ravel()
        self.n = int(flat.max()) + 1
        self.area = np.bincount(flat, minlength=self.n).astype(np.float64)
        self.sum = np.stack([np.bincount(flat, weights=lab[..., c].ravel(), minlength=self.n) for c in range(3)], axis=1)
        self.parent = list(range(self.n))
        self.adj: list[dict[int, int]] = [dict() for _ in range(self.n)]
        a, b, length = _edges(rmap)
        for i, j, k in zip(a.tolist(), b.tolist(), length.tolist()):
            self.adj[i][j] = k
            self.adj[j][i] = k

    def find(self, i: int) -> int:
        p = self.parent
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def colour(self, i: int) -> np.ndarray:
        return self.sum[i] / self.area[i]

    def closest(self, i: int, among=None) -> int | None:
        """The neighbour of `i` with the most similar colour (ties: the longer shared border, then the lower id)."""
        best, key = None, None
        mine = self.colour(i)
        for j, length in self.adj[i].items():
            if among is not None and j not in among:
                continue
            d = float(((self.colour(j) - mine) ** 2).sum())
            k = (round(d, 4), -length, j)
            if key is None or k < key:
                best, key = j, k
        return best

    def merge(self, src: int, into: int) -> None:
        self.area[into] += self.area[src]
        self.sum[into] += self.sum[src]
        self.parent[src] = into
        mine = self.adj[into]
        mine.pop(src, None)
        for j, length in self.adj[src].items():
            if j == into:
                continue
            other = self.adj[j]
            other.pop(src, None)
            mine[j] = mine.get(j, 0) + length
            other[into] = mine[j]
        self.adj[src] = {}


def _settle(g: _Graph, pick, queue: list[int]) -> None:
    """Merge every queued region for which `pick(i)` names a neighbour, smallest first, until nothing is left."""
    heap = [(float(g.area[i]), i) for i in queue]
    heapq.heapify(heap)
    while heap:
        area, i = heapq.heappop(heap)
        if g.parent[i] != i or g.area[i] != area:
            continue                                               # merged away, or grown since it was queued
        j = pick(i)
        if j is None:
            continue
        g.merge(i, j)
        heapq.heappush(heap, (float(g.area[j]), j))


def _renumber(g: _Graph, raw: np.ndarray) -> np.ndarray:
    root = np.fromiter((g.find(i) for i in range(g.n)), dtype=np.int64, count=g.n)
    roots, compact = np.unique(root, return_inverse=True)
    order = np.lexsort((roots, -g.area[roots]))                    # largest first, ties by first pixel
    rank = np.empty(len(roots), dtype=np.int32)
    rank[order] = np.arange(len(roots), dtype=np.int32)
    return rank[compact][raw]


def _box_sum(a: np.ndarray, r: int, edge: bool = False) -> np.ndarray:
    """The sum over the (2r+1) x (2r+1) window around each pixel; outside the picture counts as 0, or as the
    nearest pixel when `edge`."""
    h, w = a.shape
    a = a.astype(np.int32) if a.dtype == bool else a
    c = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge" if edge else "constant").cumsum(axis=0).cumsum(axis=1)
    k = 2 * r + 1
    return c[k:k + h, k:k + w] - c[:h, k:k + w] - c[k:k + h, :w] + c[:h, :w]


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    return _box_sum(mask, r) > 0


def _erode(mask: np.ndarray, r: int) -> np.ndarray:
    return ~_dilate(~mask, r)


def texture_zones(lab: np.ndarray, *, window: int = 6, contrast: float = 12.0, smallest: int = 1440,
                  blobs: int = 5, two_tone: float = 6.0) -> np.ndarray:
    """Where the picture is a field of small marks in one ink on one ground (halftone shading, a line of small
    type, hatching): int32 map, 0 = no zone, k = zone k. Without this a halftone shadow or a caption costs dozens
    of numbered regions; with it each field is one region.

    A field is busy all over: the lightness varies by more than `contrast` inside every (2 x window + 1) square,
    and it is thicker than the band of busy pixels a single edge or line leaves (an opening removes those). It is
    kept when it has at least `smallest` pixels, four fifths of them lie on one line in Lab (within 1.5 x `two_tone`
    of it: a small face is busy too, but in many colours) and one of its two tones forms at least `blobs` separate
    marks. Pixels off that line are not part of the field: the busy band reaches a few pixels into whatever the
    marks touch, and those pixels stay with their own region.
    """
    light = lab[..., 0].astype(np.float64)
    n = float((2 * window + 1) ** 2)
    mean = _box_sum(light, window, edge=True) / n
    busy = (_box_sum(light * light, window, edge=True) / n - mean * mean) > contrast * contrast
    r = window + max(1, window // 3)
    field = _dilate(_erode(busy, r), r) & busy
    zones = np.zeros(light.shape, dtype=np.int32)
    if not field.any():
        return zones
    comp = components(field.astype(np.int32))
    size = np.bincount(comp.ravel())
    found = 0
    for k in np.unique(comp[field]):
        if size[k] < smallest:
            continue
        ys, xs = np.nonzero(comp == k)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        inside = comp[y0:y1, x0:x1] == k
        centre = lab[y0:y1, x0:x1][inside].astype(np.float64).mean(axis=0)
        d = lab[y0:y1, x0:x1].astype(np.float64) - centre
        _, vectors = np.linalg.eigh(np.cov(d[inside].T))
        along = d @ vectors[:, 2]
        on_line = (d * d).sum(axis=2) - along * along <= (1.5 * two_tone) ** 2
        if int((inside & on_line).sum()) < 0.8 * size[k]:
            continue
        inside &= on_line                                           # a neighbour's edge inside the busy band is let go
        lo, hi = np.percentile(along[inside], [5, 95])
        tone = np.where(inside, (along > (lo + hi) / 2).astype(np.int32), 2)
        marks = components(tone)
        ids = np.unique(marks[inside])
        kinds = tone.ravel()[np.unique(marks.ravel(), return_index=True)[1]][ids]
        if max(int((kinds == 0).sum()), int((kinds == 1).sum())) < blobs:
            continue
        found += 1
        zones[y0:y1, x0:x1][inside] = found
    return zones


def split_regions(rgb: np.ndarray, *, radius: float = 11.0, speck: int = 36, sliver: float = 5.0,
                  smooth: int = 5, texture: int = 6) -> np.ndarray:
    """Split a picture into regions of near-uniform colour: int32 map, ids 0..n-1 with 0 the largest.

    Median filter (kills dot grids and JPEG noise, keeps edges), a palette of colours `radius` apart in Lab,
    4-connected components; a field of dots or small type becomes one region (`texture_zones`; `texture` is its
    window, 0 switches it off). Then, smallest first: a region under `speck` pixels joins its most similar
    neighbour, and so does a strip thinner than `sliver` pixels whose colour is a blend of the two regions it runs
    between (the anti-aliasing along an edge; a drawn line is darker or lighter than both sides and stays).
    """
    im = Image.fromarray(np.ascontiguousarray(rgb))
    lab = rgb_to_lab(np.asarray(im.filter(ImageFilter.MedianFilter(smooth | 1)) if smooth >= 3 else im))
    q = quantise(lab, radius)
    if texture > 0:
        zones = texture_zones(rgb_to_lab(np.asarray(im)), window=texture, smallest=40 * speck)
        if zones.any():
            q = np.where(zones > 0, int(q.max()) + zones, q)
    raw = components(q)
    g = _Graph(raw, lab)

    def speck_into(i: int) -> int | None:
        return g.closest(i) if g.area[i] < speck else None

    def sliver_into(i: int) -> int | None:
        if g.area[i] < speck:
            return g.closest(i)
        near = g.adj[i]
        if len(near) < 2:
            return None
        if 2.0 * g.area[i] / sum(near.values()) >= sliver:
            return None
        a, b = sorted(near, key=lambda j: (-near[j], j))[:2]
        ca, cb, c = g.colour(a), g.colour(b), g.colour(i)
        ab = cb - ca
        span = float((ab ** 2).sum())
        if span < 16.0:
            return None                                            # the same colour on both sides: a drawn line
        t = float(((c - ca) * ab).sum()) / span
        off = float((((ca + t * ab) - c) ** 2).sum()) ** 0.5
        if not 0.05 < t < 0.95 or off > max(4.0, 0.25 * span ** 0.5):
            return None
        return a if t < 0.5 else b

    _settle(g, speck_into, [i for i in range(g.n) if g.area[i] < speck])
    if sliver > 0:
        _settle(g, sliver_into, [i for i in range(g.n) if g.parent[i] == i])
    return _renumber(g, raw)


def inner_distance(rmap: np.ndarray) -> np.ndarray:
    """City-block distance from every pixel to the nearest pixel that touches another region or the picture's edge
    (0 on those pixels). The deepest pixel of a region is where its number goes."""
    h, w = rmap.shape
    edge = np.zeros((h, w), dtype=bool)
    d = rmap[:, 1:] != rmap[:, :-1]
    edge[:, 1:] |= d
    edge[:, :-1] |= d
    d = rmap[1:] != rmap[:-1]
    edge[1:] |= d
    edge[:-1] |= d
    edge[0] = edge[-1] = True
    edge[:, 0] = edge[:, -1] = True
    f = np.where(edge, 0, h + w).astype(np.int32)
    for axis, n in ((0, h), (1, w)):
        idx = np.arange(n, dtype=np.int32).reshape((n, 1) if axis == 0 else (1, n))
        f = np.minimum.accumulate(f - idx, axis=axis) + idx
        f = np.flip(np.minimum.accumulate(np.flip(f + idx, axis=axis), axis=axis), axis=axis) - idx
    return f


def number_regions(rmap: np.ndarray, rgb: np.ndarray, *, smallest: int = 88, most: int = MAX_NUMBERED) -> tuple[np.ndarray, list[dict], float]:
    """Choose the regions that get a number and fold every other region into the numbered one around it.

    Returns (numbered map: int32, 1..n with 1 the largest, no zeros; the regions; the share of pixels that sat in a
    region too small to number). A region is `{"n", "area", "share", "rgb", "box", "centre", "pole", "touches"}`:
    box / centre / pole in pixels of the map, `pole` the pixel deepest inside it, `touches` its neighbours by the
    length of the shared border (longest first).
    """
    lab = rgb_to_lab(rgb)
    g = _Graph(rmap, lab)
    area = g.area.copy()
    order = np.lexsort((np.arange(g.n), -area))
    keep = [int(i) for i in order[:most] if area[i] >= smallest] or [int(order[0])]
    kept = set(keep)
    folded = float(sum(area[i] for i in range(g.n) if i not in kept) / area.sum())
    pending = [int(i) for i in order if int(i) not in kept]
    while pending:                                                 # largest first; a region with no numbered neighbour waits
        rest = []
        for i in pending:
            j = g.closest(i, among=kept)
            if j is None:
                rest.append(i)
            else:
                g.merge(i, j)
        if len(rest) == len(pending):
            for i in rest:                                         # an island of small regions: whatever touches it
                j = g.closest(i)
                if j is not None:
                    g.merge(i, g.find(j))
            break
        pending = rest
    root = np.fromiter((g.find(i) for i in range(g.n)), dtype=np.int64, count=g.n)
    roots = sorted(set(root.tolist()), key=lambda i: (-g.area[i], i))
    number = np.zeros(g.n, dtype=np.int32)
    for k, i in enumerate(roots, 1):
        number[i] = k
    nmap = number[root][rmap]
    return nmap, describe_regions(nmap, rgb), folded


def describe_regions(nmap: np.ndarray, rgb: np.ndarray) -> list[dict]:
    h, w = nmap.shape
    flat = nmap.ravel()
    n = int(flat.max())
    area = np.bincount(flat, minlength=n + 1)
    ys, xs = np.divmod(np.arange(h * w), w)
    colour = np.stack([np.bincount(flat, weights=rgb[..., c].ravel(), minlength=n + 1) for c in range(3)], axis=1)
    cx, cy = np.bincount(flat, weights=xs, minlength=n + 1), np.bincount(flat, weights=ys, minlength=n + 1)
    order = np.argsort(flat, kind="stable")
    ends = np.cumsum(area)
    dist = inner_distance(nmap).ravel()
    deep = np.lexsort((np.arange(h * w)[::-1], dist, flat))        # per region: deepest pixel last (ties: first in reading order)
    a, b, length = _edges(nmap)
    touches: dict[int, list[tuple[int, int]]] = {}
    for i, j, k in zip(a.tolist(), b.tolist(), length.tolist()):
        touches.setdefault(i, []).append((k, j))
        touches.setdefault(j, []).append((k, i))
    out = []
    for k in range(1, n + 1):
        if not area[k]:
            continue
        idx = order[ends[k - 1]:ends[k]]
        px, py = xs[idx], ys[idx]
        pole = int(deep[ends[k] - 1])
        out.append({"n": k, "area": int(area[k]), "share": float(area[k] / (h * w)),
                    "rgb": [int(round(v / area[k])) for v in colour[k]],
                    "box": [int(px.min()), int(py.min()), int(px.max()) + 1, int(py.max()) + 1],
                    "centre": [float(cx[k] / area[k]), float(cy[k] / area[k])],
                    "pole": [pole % w, pole // w], "depth": int(dist[pole]),
                    "touches": [j for _, j in sorted(touches.get(k, []), key=lambda t: (-t[0], t[1]))]})
    return out


def regions_of(rgb: np.ndarray, *, scale: int = 2) -> tuple[np.ndarray, list[dict], float, float]:
    """The numbered regions of a crop. Palettes are tried from coarse to fine and the finest one is kept whose
    regions covering COVER of the crop still number at most TARGET[1] (finer keeps subtle planes apart: a nose
    from a cheek; coarser is only for noisy pictures). Returns (numbered map, regions, share folded in, radius)."""
    k = scale * scale
    best = None
    for radius in RADII:
        rmap = split_regions(rgb, radius=radius, speck=SPECK * k, sliver=2.5 * scale, smooth=2 * scale + 1,
                             texture=3 * scale)
        area = np.bincount(rmap.ravel())
        cover = int(np.searchsorted(np.cumsum(area) / area.sum(), COVER)) + 1
        if best is not None and cover > TARGET[1]:
            break
        best = (rmap, radius)
    rmap, radius = best
    nmap, regions, folded = number_regions(rmap, rgb, smallest=SMALLEST * k)
    return nmap, regions, folded, radius


# ---- the numbered sheet --------------------------------------------------------------------------------------------
def _outline_colour(regions: list[dict]) -> tuple[int, int, int]:
    """The marker colour that stands out most against the crop's own colours (weighted by area)."""
    cols = rgb_to_lab(np.array([r["rgb"] for r in regions], dtype=np.uint8))
    share = np.array([r["share"] for r in regions])
    best, top = OUTLINES[0], -1.0
    for c in OUTLINES:
        d = np.sqrt(((cols - rgb_to_lab(np.array(c, dtype=np.uint8))) ** 2).sum(axis=1))
        score = float((share * np.minimum(d, 60.0)).sum())
        if score > top + 1e-9:
            best, top = c, score
    return best


def _font(px: int):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:                                              # an old Pillow: the bitmap font
        return ImageFont.load_default()


def _tiles(w: int, h: int, grid: int) -> list[tuple[int, int, int, int]]:
    """`grid` x `grid` tiles of a w x h picture in reading order, each widened by 6% so they overlap."""
    out = []
    for r in range(grid):
        for c in range(grid):
            x0, x1, y0, y1 = w * c / grid, w * (c + 1) / grid, h * r / grid, h * (r + 1) / grid
            mx, my = (0.06 * w / grid if grid > 1 else 0), (0.06 * h / grid if grid > 1 else 0)
            out.append((max(0, int(x0 - mx)), max(0, int(y0 - my)), min(w, int(round(x1 + mx))), min(h, int(round(y1 + my)))))
    return out


def tile_name(grid: int, index: int) -> str:
    if grid == 1:
        return "the whole crop"
    if grid == 2:
        return ("the top-left", "the top-right", "the bottom-left", "the bottom-right")[index] + " quarter"
    return f"row {index // grid + 1}, column {index % grid + 1} of a {grid} x {grid} grid"


def _draw_tile(rgb, nmap, dist, regions, box, colour, font) -> tuple[Image.Image, list[dict], int]:
    """One sheet: the tile enlarged, regions outlined, a number tag inside every region that shows in it."""
    x0, y0, x1, y1 = box
    tw, th = x1 - x0, y1 - y0
    zoom = min(SHEET_SIDE / max(tw, th), (SHEET_PIXELS / (tw * th)) ** 0.5, 4.0)
    size = (max(1, round(tw * zoom)), max(1, round(th * zoom)))
    pic = Image.fromarray(np.ascontiguousarray(rgb[y0:y1, x0:x1])).resize(size, Image.BICUBIC)
    sub = nmap[y0:y1, x0:x1]
    big = np.asarray(Image.fromarray(sub.astype(np.int32)).resize(size, Image.NEAREST))
    line = np.zeros(big.shape, dtype=bool)
    line[:, 1:] |= big[:, 1:] != big[:, :-1]
    line[1:] |= big[1:] != big[:-1]
    arr = np.asarray(pic).copy()
    arr[line] = colour
    pic = Image.fromarray(arr)
    draw = ImageDraw.Draw(pic)
    # how deep each pixel sits inside its region and inside this tile
    yy, xx = np.mgrid[0:th, 0:tw]
    depth = np.minimum(dist[y0:y1, x0:x1], np.minimum(np.minimum(xx, tw - 1 - xx), np.minimum(yy, th - 1 - yy)))
    flat = sub.ravel()
    inside = np.bincount(flat, minlength=len(regions) + 1)
    order = np.lexsort((np.arange(flat.size)[::-1], depth.ravel(), flat))
    ends = np.cumsum(inside)
    placed: list[tuple[float, float, float, float]] = []
    tags, crowded = [], 0
    shown = [r for r in regions if inside[r["n"]] and (inside[r["n"]] >= 0.3 * r["area"] or inside[r["n"]] >= 0.004 * tw * th)]
    for r in sorted(shown, key=lambda r: (inside[r["n"]], r["n"])):          # small regions first: they have no choice
        n = r["n"]
        idx = order[ends[n - 1]:ends[n]][::-1]                                  # deepest first
        text = str(n)
        l, t, rr, b = draw.textbbox((0, 0), text, font=font)
        bw, bh = (rr - l) + 6, (b - t) + 6
        step = max(1, len(idx) // 60)
        choice, fits = None, False
        for p in idx[::step][:60]:
            px, py = int(p % tw), int(p // tw)
            cx, cy = (px + 0.5) * zoom, (py + 0.5) * zoom
            rect = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
            if choice is None:
                choice = (px, py, rect)
            if all(rect[2] <= q[0] or rect[0] >= q[2] or rect[3] <= q[1] or rect[1] >= q[3] for q in placed):
                choice, fits = (px, py, rect), True
                break
        px, py, rect = choice
        roomy = depth[py, px] * zoom * 2 >= bh * 0.8
        if not fits or not roomy:
            crowded += 1
        placed.append(rect)
        rx0, ry0 = round(rect[0]), round(rect[1])
        draw.rectangle([rx0, ry0, rx0 + bw, ry0 + bh], fill=(0, 0, 0), outline=(255, 255, 255))
        draw.text((rx0 + 3 - l, ry0 + 3 - t), text, font=font, fill=(255, 255, 255))
        tags.append({"n": n, "at": [x0 + px, y0 + py]})
    return pic, tags, crowded


def draw_sheets(rgb: np.ndarray, nmap: np.ndarray, regions: list[dict]) -> dict:
    """The numbered pictures Claude reads: the crop whole, or cut into enlarged tiles when the numbers would collide.

    Returns {"grid": 1 | 2 | 3, "pictures": [PIL image per tile, reading order], "tags": [{"n", "sheet", "at": [x, y]
    crop px}], "outline": (r, g, b), "crowded": how many tags still overlap another or their region's edge}.
    """
    h, w = nmap.shape
    dist = inner_distance(nmap)
    colour = _outline_colour(regions)
    font = _font(FONT_PX)
    result = None
    for grid in (1, 2, 3):
        pictures, tags, crowded = [], [], 0
        for i, box in enumerate(_tiles(w, h, grid)):
            pic, found, bad = _draw_tile(rgb, nmap, dist, regions, box, colour, font)
            pictures.append(pic)
            tags += [{**t, "sheet": i} for t in found]
            crowded += bad
        missing = {r["n"] for r in regions} - {t["n"] for t in tags}
        assert not missing, f"regions without a tag: {sorted(missing)}"
        result = {"grid": grid, "pictures": pictures, "tags": tags, "outline": colour, "crowded": crowded}
        if crowded <= max(2, 0.06 * len(regions)):
            break
    return result


def contact_sheet(pictures: list[Image.Image], grid: int) -> Image.Image:
    """All tiles in one picture (the contract's sheet.png, for people)."""
    if len(pictures) == 1:
        return pictures[0]
    cw, ch = max(p.width for p in pictures), max(p.height for p in pictures)
    out = Image.new("RGB", (grid * cw + (grid - 1) * 8, grid * ch + (grid - 1) * 8), (255, 255, 255))
    for i, p in enumerate(pictures):
        out.paste(p, ((i % grid) * (cw + 8), (i // grid) * (ch + 8)))
    return out


# ---- what Claude and Jev are asked ---------------------------------------------------------------------------------
def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S, _N = {"type": "string"}, {"type": "number"}
SUBJECTS_SCHEMA = _obj({"subjects": {"type": "array", "items": _obj({
    "name": _S, "describe": _S, "kind": {"type": "string", "enum": list(SUBJECT_KINDS)},
    "box": _obj({"x0": _N, "y0": _N, "x1": _N, "y1": _N}),
    "parts": {"type": "array", "items": _obj({"name": _S, "describe": _S,
                                              "kind": {"type": "string", "enum": list(PART_KINDS)},
                                              "thin": {"type": "boolean"}})}})}})
MAX_SUBJECTS, MAX_PARTS = 14, 20
MAX_NAME_WORDS = 3                      # a name is a label on a card; a longer one is sent back to Claude once
UNTRACED = ("photo",)                   # subject kinds that are kept as a picture: no parts
EFFORT_SUBJECTS, EFFORT_LABELS = "medium", "medium"


def labels_schema(part_ids: list[str]) -> dict:
    return _obj({"regions": {"type": "array", "items": _obj({
        "n": {"type": "integer"}, "part": {"type": "string", "enum": [*part_ids, *NOT_PARTS]}})}})


def _for_claude(im: Image.Image, dest: Path) -> Path:
    """A copy of a picture small enough to be read at full resolution."""
    k = min(1.0, SHEET_SIDE / max(im.size), (SHEET_PIXELS / (im.width * im.height)) ** 0.5)
    if k < 1.0:
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    im.save(dest, "PNG")
    return dest


def _jev_boxes(ask, picture: Image.Image, wanted: dict[str, str]) -> dict[str, dict]:
    """One Jev request, a Box per entry of `wanted` (key -> what to find). Returns key -> {"box": [x0, y0, x1, y1]
    as fractions of the picture, "confidence"}; nothing at all when Jev cannot be reached or refuses the picture."""
    if not wanted:
        return {}
    keys = {f"q{i}": k for i, k in enumerate(wanted)}
    try:
        reply = ask({"pic": jev.IMG(picture)}, {q: jev.box(f"{wanted[k]} in `pic`") for q, k in keys.items()})
    except Exception:  # noqa: BLE001 - the boxes are a help, never a requirement
        return {}
    out = {}
    for q, k in keys.items():
        a = (reply.get("answers") or {}).get(q)
        if not isinstance(a, dict):
            continue
        b = a.get("box") if isinstance(a.get("box"), dict) else a
        try:
            box = [float(b["left"]), float(b["top"]), float(b["right"]), float(b["bottom"])]
            conf = float(a.get("confidence", b.get("confidence", 0.0)) or 0.0)
        except (KeyError, TypeError, ValueError):
            continue
        box = [min(1.0, max(0.0, v)) for v in box]
        if box[2] > box[0] and box[3] > box[1]:
            out[k] = {"box": box, "confidence": conf}
    return out


def _iou(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    inter = max(0.0, w) * max(0.0, h)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


# ---- find_subjects -------------------------------------------------------------------------------------------------
def check_subjects(data) -> None:
    """Raises ValueError with everything that is wrong with Claude's list of subjects."""
    problems = []
    subjects = data.get("subjects") if isinstance(data, dict) else None
    if not isinstance(subjects, list) or not subjects:
        raise ValueError("`subjects` must be a list with at least one subject")
    if len(subjects) > MAX_SUBJECTS:
        problems.append(f"{len(subjects)} subjects: keep the {MAX_SUBJECTS} that matter most")

    def named(item, where: str) -> None:
        name = _label(item.get("name", ""))
        if not _slug(name):
            problems.append(f"{where}: needs a name")
        elif len(name.split()) > MAX_NAME_WORDS:
            problems.append(f"{where}: the name is a short label of 1 to 3 words; the long phrase goes into `describe`")
        if not str(item.get("describe") or "").strip():
            problems.append(f"{where}: `describe` is empty")

    for s in subjects:
        where = f"subject `{s.get('name')}`"
        named(s, where)
        if s.get("kind") not in SUBJECT_KINDS:
            problems.append(f"{where}: kind must be one of {', '.join(SUBJECT_KINDS)}")
        b = s.get("box") or {}
        try:
            x0, y0, x1, y1 = (float(b[k]) for k in ("x0", "y0", "x1", "y1"))
            if not (-0.01 <= x0 < x1 <= 1.01 and -0.01 <= y0 < y1 <= 1.01):
                problems.append(f"{where}: the box must be fractions of the picture with x0 < x1 and y0 < y1")
        except (KeyError, TypeError, ValueError):
            problems.append(f"{where}: the box needs x0, y0, x1, y1")
        if s.get("kind") in UNTRACED:
            continue                                               # kept as a picture: its parts are not read
        parts = s.get("parts")
        if not isinstance(parts, list) or not parts:
            problems.append(f"{where}: needs at least one part")
            continue
        if len(parts) > MAX_PARTS:
            problems.append(f"{where}: {len(parts)} parts, at most {MAX_PARTS}")
        for p in parts:
            named(p, f"{where}, part `{p.get('name')}`")
            if p.get("kind") not in PART_KINDS:
                problems.append(f"{where}, part `{p.get('name')}`: kind must be one of {', '.join(PART_KINDS)}")
    if problems:
        raise ValueError("; ".join(problems))


def find_subjects(clean: Path, *, llm, model: str, ask=jev.ask) -> list[dict]:
    """What is worth keeping from a cleaned reference, each with its parts back to front (see docs/looktrace.md).

    Claude lists the subjects with rough boxes; one Jev request then boxes every subject except the background.
    A subject takes Jev's box when Jev is sure (confidence >= JEV_SURE) and the box overlaps Claude's (IoU >=
    OVERLAP), with Jev's confidence; otherwise Claude's box, with a confidence under 0.5.

    Beyond the contract, every subject and every part carries `describe`: the phrase that picks it out in the
    picture ("the bearded man in a cream cap"), which is what Jev is asked to find and what the labelling prompt
    shows. `name` is a short label for people to read ("Presenter", "Cap badge") and `id` is that name in
    kebab-case, numbered when two share it. A subject of kind `photo` (a photograph or video frame) has no parts:
    it is kept as a picture and never traced.
    """
    im = Image.open(clean).convert("RGB")
    w, h = im.size
    with tempfile.TemporaryDirectory(prefix="reelgen-trace-") as tmp:
        data = llm.ask("studio_trace_subjects",
                       {"width": str(w), "height": str(h), "subject_kinds": ", ".join(f"`{k}`" for k in SUBJECT_KINDS),
                        "part_kinds": ", ".join(f"`{k}`" for k in PART_KINDS), "max_subjects": str(MAX_SUBJECTS),
                        "max_parts": str(MAX_PARTS)},
                       schema=SUBJECTS_SCHEMA, images=[_for_claude(im, Path(tmp) / "picture.png")], model=model,
                       effort=EFFORT_SUBJECTS, max_tokens=12000, validate=check_subjects, retries=1)
    subjects, taken = [], set()
    for s in data["subjects"]:
        b = s["box"]
        name = _label(s["name"])
        used = set(NOT_PARTS)                                      # a part called "Background" becomes background-2
        parts = [] if s["kind"] in UNTRACED else [
            {"id": _unique(_slug(_label(p["name"])), used), "name": _label(p["name"]),
             "describe": str(p["describe"]).strip(), "kind": p["kind"], "thin": bool(p.get("thin"))} for p in s["parts"]]
        subjects.append({"id": _unique(_slug(name), taken), "name": name, "describe": str(s["describe"]).strip(),
                         "kind": s["kind"], "claude": [min(1.0, max(0.0, float(b[k]))) for k in ("x0", "y0", "x1", "y1")],
                         "parts": parts})
    found = _jev_boxes(ask, im, {s["id"]: s["describe"] for s in subjects if s["kind"] != "background"})
    out = []
    for s in subjects:
        box, mine, theirs = s["claude"], s.pop("claude"), found.get(s["id"])
        if theirs is None:
            confidence = 0.4                                       # Claude alone
        elif theirs["confidence"] >= JEV_SURE and _iou(theirs["box"], mine) >= OVERLAP:
            box, confidence = theirs["box"], theirs["confidence"]
        else:                                                      # Jev unsure, or sure about something else
            confidence = min(0.49, theirs["confidence"]) if _iou(theirs["box"], mine) >= OVERLAP else 0.25
        x0, y0 = max(0, min(w - 2, round(box[0] * w))), max(0, min(h - 2, round(box[1] * h)))
        x1, y1 = max(x0 + 1, min(w, round(box[2] * w))), max(y0 + 1, min(h, round(box[3] * h)))
        out.append({"id": s["id"], "name": s["name"], "describe": s["describe"], "kind": s["kind"], "ref": None,
                    "box": [x0, y0, x1, y1], "confidence": round(float(confidence), 3), "parts": s["parts"]})
    return out


# ---- label_parts ---------------------------------------------------------------------------------------------------
def _pct(v: float) -> str:
    return f"{round(100 * v)}%"


def _span(box, w: int, h: int) -> str:
    return f"x {round(100 * box[0] / w)}-{round(100 * box[2] / w)}%, y {round(100 * box[1] / h)}-{round(100 * box[3] / h)}%"


def parts_text(parts: list[dict], hints: dict[str, dict]) -> str:
    lines = []
    for p in parts:
        hint = hints.get(p["id"])
        where = "no guess" if hint is None else (
            f"x {_pct(hint['box'][0])}-{_pct(hint['box'][2])}, y {_pct(hint['box'][1])}-{_pct(hint['box'][3])}"
            + ("" if hint["confidence"] >= JEV_SURE else " (unsure)"))
        lines.append(f"- `{p['id']}`: {p.get('describe') or p['name']} ({p['kind']}{', thin' if p.get('thin') else ''}). "
                     f"Detector's guess: {where}")
    return "\n".join(lines)


def regions_text(regions: list[dict], size: tuple[int, int], tags: list[dict], grid: int) -> str:
    w, h = size
    on = {}
    for t in tags:
        on.setdefault(t["n"], []).append(t["sheet"] + 2)           # picture 1 is the plain crop
    lines = []
    for r in regions:
        share = 100 * r["share"]
        size_text = "<0.1%" if share < 0.1 else f"{share:.1f}%" if share < 10 else f"{share:.0f}%"
        line = (f"{r['n']} | {colour_name(r['rgb'])} {_hex(r['rgb'])} | {size_text} | centre {round(100 * r['centre'][0] / w)}%, "
                f"{round(100 * r['centre'][1] / h)}% | box {_span(r['box'], w, h)} | touches {', '.join(str(n) for n in r['touches'][:4]) or '-'}")
        if grid > 1:
            line += " | picture " + ", ".join(str(p) for p in sorted(on.get(r["n"], [])))
        lines.append(line)
    return "\n".join(lines)


def pictures_text(grid: int, count: int, outline: tuple[int, int, int]) -> str:
    how = (f"every region outlined in {_OUTLINE_NAMES.get(tuple(outline), colour_name(outline))} and its number in a small black tag placed inside the region "
           "(on a small region the tag is bigger than the region: the tag's middle is on it)")
    if grid == 1:
        return f"Picture 2 is the same crop with {how}."
    names = "; ".join(f"picture {i + 2} is {tile_name(grid, i)}" for i in range(grid * grid))
    return (f"Pictures 2-{grid * grid + 1} are the crop cut into {grid} x {grid} overlapping tiles, each enlarged, with {how}: "
            f"{names}. A region that runs through several tiles carries its number in each of them.")


def check_labels(numbers: list[int], part_ids: list[str]):
    """A validator for Claude's answer: every number in `numbers` exactly once, each with a known part."""
    allowed, wanted = {*part_ids, *NOT_PARTS}, set(numbers)

    def check(data) -> None:
        rows = data.get("regions") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError("`regions` must be a list")
        problems, seen = [], set()
        for row in rows:
            n, part = row.get("n"), row.get("part")
            if n not in wanted:
                continue                                           # an answer nobody asked for is ignored
            if n in seen:
                problems.append(f"region {n} is answered twice")
            seen.add(n)
            if part not in allowed:
                problems.append(f"region {n}: `{part}` is not a part id, `background` or `other-subject`")
        missing = sorted(wanted - seen)
        if missing:
            problems.append("no answer for region" + ("s " if len(missing) > 1 else " ") + ", ".join(str(n) for n in missing))
        if problems:
            raise ValueError("; ".join(problems[:40]))
    return check


def impossible(regions: list[dict], answer: dict[int, str], parts: list[dict], hints: dict[str, dict],
               size: tuple[int, int]) -> list[dict]:
    """Answers that cannot be right: a region given to a part whose centre lies far outside the box Jev is sure
    of for that part (further than a third of the box plus 4% of the crop).

    Jev boxes one thing per question, so a part made of several pieces (two eyes, the buttons on both sides of a
    phone) always has regions far from its box. Those are not slips: when the far regions of a part add up to
    SECOND_PIECE of what it has near the box, none of them is flagged. When nothing at all lies near the box,
    every region of the part is.
    """
    w, h = size
    ids = {p["id"] for p in parts}
    near: dict[str, int] = {}
    far: dict[str, list[dict]] = {}
    for r in regions:
        part = answer.get(r["n"])
        hint = hints.get(part)
        if part not in ids or hint is None or hint["confidence"] < JEV_SURE:
            continue
        x0, y0, x1, y1 = hint["box"][0] * w, hint["box"][1] * h, hint["box"][2] * w, hint["box"][3] * h
        slack = 0.35 * max(x1 - x0, y1 - y0) + 0.04 * max(w, h)
        cx, cy = r["centre"]
        dx, dy = max(x0 - cx, 0.0, cx - x1), max(y0 - cy, 0.0, cy - y1)
        if (dx * dx + dy * dy) ** 0.5 > slack:
            far.setdefault(part, []).append({"n": r["n"], "part": part, "hint": hint["box"], "area": r["area"]})
        else:
            near[part] = near.get(part, 0) + r["area"]
    out = []
    for part, rows in far.items():
        if near.get(part) and sum(f["area"] for f in rows) >= SECOND_PIECE * near[part]:
            continue
        out += [{k: f[k] for k in ("n", "part", "hint")} for f in rows]
    return sorted(out, key=lambda f: f["n"])


def review_text(flags: list[dict], regions: list[dict], size: tuple[int, int]) -> str:
    w, h = size
    by_n = {r["n"]: r for r in regions}
    lines = ["## Second look", "",
             "A first pass has already answered every region. The answers below cannot be right as they stand: the "
             "region's centre lies far outside where a detector found that part. The detector can be wrong too (it "
             "misses small things and finds only one of a pair), so look at each of these regions again in the "
             "pictures and decide.", ""]
    for f in flags:
        r, b = by_n[f["n"]], f["hint"]
        lines.append(f"- region {f['n']} ({colour_name(r['rgb'])}, centre {round(100 * r['centre'][0] / w)}%, "
                     f"{round(100 * r['centre'][1] / h)}%) was answered `{f['part']}`; the detector has `{f['part']}` at "
                     f"x {_pct(b[0])}-{_pct(b[2])}, y {_pct(b[1])}-{_pct(b[3])}")
    lines += ["", "Return answers for these regions only (" + ", ".join(str(f["n"]) for f in flags) + "), in the same "
              "format. Repeat the first answer where it was right after all."]
    return "\n".join(lines)


def smooth_labels(labels: np.ndarray, thin: set[int], r: int) -> np.ndarray:
    """Remove slivers: every pixel takes the label most common in the (2r+1) x (2r+1) window around it. Pixels of
    `thin` labels are left alone and do not vote (a brow or a glasses frame is hardly wider than the window)."""
    if r < 1:
        return labels
    free = ~np.isin(labels, sorted(thin)) if thin else np.ones(labels.shape, dtype=bool)
    most = np.zeros(labels.shape, dtype=np.int32)
    winner = labels.copy()
    for v in np.unique(labels[free]):
        count = _box_sum(labels == v, r)
        better = free & (count > most)
        winner[better] = v
        most[better] = count[better]
    return winner


def crop_box(box, size: tuple[int, int], margin: float = MARGIN) -> tuple[int, int, int, int]:
    """The subject's box with a margin on every side, inside the picture."""
    w, h = size
    x0, y0, x1, y1 = (float(v) for v in box)
    mx, my = max(4.0, margin * (x1 - x0)), max(4.0, margin * (y1 - y0))
    x0, y0 = max(0, int(x0 - mx)), max(0, int(y0 - my))
    x1, y1 = min(w, int(round(x1 + mx))), min(h, int(round(y1 + my)))
    return x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)


def label_parts(clean: Path, subject: dict, out_dir: Path, *, llm, model: str, ask=jev.ask, scale: int = 2) -> dict:
    """Cut `subject` out of the cleaned picture and say which of its pixels belong to which part.

    Writes crop.png, labels.png (0 = not this subject, i + 1 = subject["parts"][i]), figure.png, other.png (white =
    the pixels answered `other-subject`: something else inside the crop, which complete.py reads), sheet.png (plus
    sheet_<k>.png when the sheet was cut into tiles) and labels.json into `out_dir`; returns labels.json's content
    plus the paths {"crop", "labels", "figure"}. One Jev request (a Box per part) and one Claude call, two when
    some answers were impossible.

    Jev and Claude are shown each part's `describe` (and the subject's), the phrase find_subjects wrote for that;
    a subject or part without one (an older subjects.json) is described by its name. The returned parts carry
    `describe` too.
    """
    started = time.time()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = [{"id": p["id"], "name": p.get("name") or p["id"], "describe": p.get("describe") or p.get("name") or p["id"],
              "kind": p.get("kind") or "other", "thin": bool(p.get("thin"))} for p in subject.get("parts") or []]
    if not parts:
        raise ValueError(f"{subject.get('id')}: a subject needs parts to be cut into")
    if len(parts) > 254:
        raise ValueError("too many parts for one label map")
    im = Image.open(clean).convert("RGB")
    x0, y0, x1, y1 = crop_box(subject["box"], im.size)
    crop = im.crop((x0, y0, x1, y1))
    crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS) if scale != 1 else crop
    crop.save(out_dir / "crop.png")
    rgb = np.asarray(crop)
    size = crop.size

    nmap, regions, folded, radius = regions_of(rgb, scale=scale)
    sheets = draw_sheets(rgb, nmap, regions)
    for old in out_dir.glob("sheet_*.png"):
        old.unlink()
    contact_sheet(sheets["pictures"], sheets["grid"]).save(out_dir / "sheet.png")

    hints = _jev_boxes(ask, crop, {p["id"]: p["describe"] for p in parts})
    ids = [p["id"] for p in parts]
    numbers = [r["n"] for r in regions]
    variables = {"subject_name": subject.get("describe") or subject.get("name") or subject["id"],
                 "subject_kind": subject.get("kind") or "prop",
                 "width": str(size[0]), "height": str(size[1]), "count": str(len(regions)),
                 "pictures": pictures_text(sheets["grid"], len(regions), sheets["outline"]),
                 "parts": parts_text(parts, hints), "regions": regions_text(regions, size, sheets["tags"], sheets["grid"]),
                 "review": ""}
    with tempfile.TemporaryDirectory(prefix="reelgen-trace-") as tmp:
        images = [_for_claude(crop, Path(tmp) / "crop.png")]
        for i, pic in enumerate(sheets["pictures"]):
            dest = out_dir / ("sheet.png" if sheets["grid"] == 1 else f"sheet_{i + 1}.png")
            pic.save(dest)
            images.append(dest)
        data = llm.ask("studio_trace_labels", variables, schema=labels_schema(ids), images=images, model=model,
                       effort=EFFORT_LABELS, max_tokens=32000, validate=check_labels(numbers, ids), retries=1)
        answer = {int(row["n"]): row["part"] for row in data["regions"] if row.get("n") in set(numbers)}
        calls = 1
        flags = impossible(regions, answer, parts, hints, size)
        changed = 0
        if flags:
            asked = [f["n"] for f in flags]
            again = llm.ask("studio_trace_labels", {**variables, "review": review_text(flags, regions, size)},
                            schema=labels_schema(ids), images=images, model=model, effort=EFFORT_LABELS,
                            max_tokens=16000, validate=check_labels(asked, ids), retries=1)
            calls += 1
            for row in again["regions"]:
                n = int(row["n"])
                if n in set(asked) and answer[n] != row["part"]:
                    answer[n] = row["part"]
                    changed += 1

    index = {pid: i + 1 for i, pid in enumerate(ids)}
    lut = np.zeros(len(regions) + 1, dtype=np.uint8)
    for n, part in answer.items():
        lut[n] = index.get(part, 0)                                # background and other-subject: not this subject
    labels = smooth_labels(lut[nmap], {index[p["id"]] for p in parts if p["thin"]}, scale)
    figure = labels > 0
    Image.fromarray(labels.astype(np.uint8)).save(out_dir / "labels.png")
    Image.fromarray(np.where(figure, 255, 0).astype(np.uint8)).save(out_dir / "figure.png")
    elsewhere = np.zeros(len(regions) + 1, dtype=bool)
    for n, part in answer.items():
        elsewhere[n] = part == "other-subject"
    Image.fromarray(np.where(elsewhere[nmap], 255, 0).astype(np.uint8)).save(out_dir / "other.png")
    count = np.bincount(labels.ravel(), minlength=len(parts) + 1)
    meta = {"origin": [x0, y0], "scale": scale, "parts": parts, "unlabelled": round(float(folded), 4),
            "regions": len(regions), "radius": radius, "sheets": sheets["grid"] ** 2,
            "pixels": {pid: int(count[index[pid]]) for pid in ids},
            "answers": {str(n): answer[n] for n in numbers},
            "flagged": [f["n"] for f in flags], "changed": changed,
            "calls": {"claude": calls, "jev": 1}, "seconds": round(time.time() - started, 1)}
    (out_dir / "labels.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return {**meta, "crop": out_dir / "crop.png", "labels": out_dir / "labels.png", "figure": out_dir / "figure.png"}
