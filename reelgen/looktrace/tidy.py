"""Tidy a traced subject without redrawing it: every part becomes one base shape plus a few tone shapes.

Input is what `segment.label_parts` writes (docs/looktrace.md): the subject's enlarged crop, a label map (which pixel
belongs to which part), the figure mask and the parts list, back to front. Output is the model the studio keeps as
`model.json`: named, ordered shapes whose outlines are traced from the picture's own pixels.

    model = build_model(crop, labels, figure, parts)
    svg = compose_svg(model)
    parts_sheet(model, dest)

What happens to a part is decided by its `kind`, its `thin` flag, its size and by measuring its pixels; nothing is
keyed on a part's name:

- **base**: the part's whole silhouette, also where parts drawn over it hide it (thin occluders are bridged, parts
  that sit on it are included, whatever it surrounds on three sides or more is filled, and it runs a margin under
  its other neighbours), so it can move without leaving a hole.
- **tones**: the part's own colours clustered into a few tones (k-means, close tones merged); each tone's mask is
  traced. Hidden pixels take the nearest visible tone close by and the base tone further in.
- **gradient**: a part whose colour is a smooth ramp in one direction (a plane fits it) gets a two-stop
  `linearGradient` base; only what is clearly darker or lighter than the ramp becomes a shape.
- **fine**: thin and very small parts (eyes, a mouth, glasses) are traced from a further x3 enlargement, after their
  outline has been snapped to the picture's colours.
- **halftone**: a part whose pixels are a regular dot grid (period and phase measured by autocorrelation) becomes its
  region filled with a dot `<pattern>`, larger dots near the figure when the picture has them.
- **sides**: paired kinds (eyes, brows, ears, arm, hand, legs, feet) made of two separate pieces get side "l" / "r".

Lengths: `u` is the subject's size relative to the subject the constants were tuned on (a figure of 870 x 870 px of
area); structural radii scale with it. Smoothing constants are in crop pixels and assume the crop was enlarged x2, as
label_parts does.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import vtracer
from PIL import Image, ImageFilter

from . import svgpath as sp

PAIRED = {"eyes", "brows", "ears", "arm", "hand", "legs", "feet"}
FACE_FEATURES = {"eyes", "brows", "nose", "mouth", "facial-hair", "glasses"}     # sit on the head / skin under them
CARRIERS = {"head", "skin"}
MAX_TONES = {"skin": 4, "head": 4, "hair": 4, "facial-hair": 4, "eyes": 5, "mouth": 4, "glasses": 3, "prop": 6,
             "accessory": 6, "text": 2, "shadow": 2, "brows": 2, "nose": 3, "ears": 3}
DEFAULT_TONES = 3
SMALL_SHARE = 0.005         # a part under 0.5 % of the figure is "very small": traced in fine mode
GRADIENT_RESIDUAL = 9.0     # lightness levels (0-255) a pixel may differ from the fitted ramp and still belong to it
SHEET_TILE = "#D6D2CB"


# ================================================================== masks
def _box_count(m: np.ndarray, r: int) -> np.ndarray:
    """How many True pixels each pixel has in its (2r + 1) square; the picture's edge pixels repeat outward."""
    k = 2 * r + 1
    p = np.pad(m.astype(np.int32), r, mode="edge")
    c = np.pad(p, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
    h, w = m.shape
    return c[k:k + h, k:k + w] - c[0:h, k:k + w] - c[k:k + h, 0:w] + c[0:h, 0:w]


def _dil(m: np.ndarray, r: int) -> np.ndarray:
    return m.copy() if r <= 0 else _box_count(m, r) > 0


def _ero(m: np.ndarray, r: int) -> np.ndarray:
    return m.copy() if r <= 0 else _box_count(m, r) == (2 * r + 1) ** 2


def _close(m: np.ndarray, r: int) -> np.ndarray:
    return _ero(_dil(m, r), r) | m


def _open(m: np.ndarray, r: int) -> np.ndarray:
    return _dil(_ero(m, r), r) & m


def _bbox(m: np.ndarray, pad: int = 0) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(m)
    return (max(0, int(xs.min()) - pad), max(0, int(ys.min()) - pad),
            min(m.shape[1], int(xs.max()) + pad + 1), min(m.shape[0], int(ys.max()) + pad + 1))


def _grow_once(reach: np.ndarray) -> np.ndarray:
    g = reach.copy()
    g[1:] |= reach[:-1]
    g[:-1] |= reach[1:]
    g[:, 1:] |= reach[:, :-1]
    g[:, :-1] |= reach[:, 1:]
    return g


def _flood(passable: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """The pixels of `passable` connected (4-neighbour) to `seeds`."""
    reach = seeds & passable
    n = int(reach.sum())
    while True:
        reach = _grow_once(reach) & passable
        k = int(reach.sum())
        if k == n:
            return reach
        n = k


def _fill_holes(m: np.ndarray) -> np.ndarray:
    """`m` with its enclosed holes filled (the flood runs at half size for big masks)."""
    if not m.any():
        return m.copy()
    x0, y0, x1, y1 = _bbox(m)
    c = m[y0:y1, x0:x1]
    f = 2 if c.size > 60000 else 1
    small = c if f == 1 else np.asarray(Image.fromarray((c * 255).astype(np.uint8)).resize(
        (max(1, c.shape[1] // 2), max(1, c.shape[0] // 2)), Image.BOX)) > 100
    p = np.pad(~small, 1, constant_values=True)
    seeds = np.zeros_like(p)
    seeds[0, :] = seeds[-1, :] = seeds[:, 0] = seeds[:, -1] = True
    holes = ~_flood(p, seeds)[1:-1, 1:-1] & ~small
    if f == 2:
        holes = np.asarray(Image.fromarray((holes * 255).astype(np.uint8)).resize((c.shape[1], c.shape[0]), Image.NEAREST)) > 127
        holes = _dil(holes, 1) & ~c
    out = m.copy()
    out[y0:y1, x0:x1] |= holes
    return out


def _enclosed(m: np.ndarray) -> np.ndarray:
    """Pixels that see the mask in at least three of the four axis directions (left, right, up, down): the inside
    of a U as well as of an O. What an upper part hides there almost surely belongs to the lower part."""
    left = np.maximum.accumulate(m, axis=1)
    right = np.maximum.accumulate(m[:, ::-1], axis=1)[:, ::-1]
    up = np.maximum.accumulate(m, axis=0)
    down = np.maximum.accumulate(m[::-1], axis=0)[::-1]
    return (left.astype(np.int8) + right + up + down) >= 3


def _propagate(lab: np.ndarray, target: np.ndarray, iters: int) -> np.ndarray:
    """Spread known labels (>= 0) into the unknown (-1) pixels of `target`, nearest first."""
    lab = lab.copy()
    for _ in range(iters):
        unk = (lab < 0) & target
        if not unk.any():
            break
        new = lab.copy()
        for src, dst in (((slice(None), slice(0, -1)), (slice(None), slice(1, None))),
                         ((slice(None), slice(1, None)), (slice(None), slice(0, -1))),
                         ((slice(0, -1), slice(None)), (slice(1, None), slice(None))),
                         ((slice(1, None), slice(None)), (slice(0, -1), slice(None)))):
            take = unk[dst] & (new[dst] < 0) & (lab[src] >= 0)
            new[dst][take] = lab[src][take]
        if (new == lab).all():
            break
        lab = new
    return lab


def _mode_filter(lab: np.ndarray, size: int) -> np.ndarray:
    return np.asarray(Image.fromarray(lab.astype(np.uint8)).filter(ImageFilter.ModeFilter(size))).astype(np.int16)


def _components(m: np.ndarray, limit: int = 12) -> list[np.ndarray]:
    """Connected pieces of a mask, largest first (at most `limit`; found at reduced size for big masks)."""
    if not m.any():
        return []
    x0, y0, x1, y1 = _bbox(m)
    c = m[y0:y1, x0:x1]
    f = max(1, int(math.ceil(max(c.shape) / 320)))
    small = c if f == 1 else np.asarray(Image.fromarray((c * 255).astype(np.uint8)).resize(
        (max(1, c.shape[1] // f), max(1, c.shape[0] // f)), Image.BOX)) > 60
    left = small.copy()
    out = []
    while left.any() and len(out) < limit:
        ys, xs = np.nonzero(left)
        seed = np.zeros_like(left)
        seed[ys[0], xs[0]] = True
        piece = _flood(left, seed)
        left &= ~piece
        if f > 1:
            piece = np.asarray(Image.fromarray((piece * 255).astype(np.uint8)).resize((c.shape[1], c.shape[0]), Image.NEAREST)) > 127
            piece = _dil(piece, f) & c
        full = np.zeros_like(m)
        full[y0:y1, x0:x1] = piece
        if full.any():
            out.append(full)
    out.sort(key=lambda p: -int(p.sum()))
    return out


def _split_sides(m: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Two separate pieces side by side -> (left half-plane, right half-plane) as masks of the whole picture."""
    pieces = _components(m)
    if len(pieces) < 2:
        return None
    big = [p for p in pieces if p.sum() >= 0.2 * pieces[0].sum()]
    if len(big) != 2:
        return None
    boxes = sorted((_bbox(p) for p in big), key=lambda b: b[0] + b[2])
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = boxes
    dx = (bx0 + bx1 - ax0 - ax1) / 2
    dy = abs(by0 + by1 - ay0 - ay1) / 2
    if dx < 2 or dy > dx:                                    # one above the other is not a left / right pair
        return None
    cut = int(round((ax1 + bx0) / 2))
    left = np.zeros_like(m)
    left[:, :cut] = True
    return left, ~left


# ================================================================== colours
def _kmeans(px: np.ndarray, k: int, rounds: int = 14) -> np.ndarray:
    px = px.astype(np.float32)
    if len(px) > 30000:
        px = px[::len(px) // 30000]
    order = np.argsort(px.mean(axis=1))
    centres = np.stack([px[order[int((i + 0.5) / k * (len(px) - 1))]] for i in range(k)])
    for _ in range(rounds):
        a = ((px[:, None, :] - centres[None]) ** 2).sum(axis=2).argmin(axis=1)
        for i in range(k):
            if (a == i).any():
                centres[i] = px[a == i].mean(axis=0)
    return centres


def _merge_close(centres: np.ndarray, min_dist: float = 9.0) -> np.ndarray:
    keep: list[np.ndarray] = []
    for c in centres:
        if all(np.linalg.norm(c - o) >= min_dist for o in keep):
            keep.append(c)
    return np.stack(keep)


def _nearest(px: np.ndarray, centres: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    d = ((px.astype(np.float32)[:, None, :] - centres[None].astype(np.float32)) ** 2).sum(axis=2)
    return d.argmin(axis=1), np.sqrt(d.min(axis=1))


def _dominant_colour(px: np.ndarray) -> str:
    """The dominant colour of some pixels: the fullest colour bucket (16 levels a channel) together with its
    neighbouring buckets, then the median of those pixels. A softly shaded or textured paper spreads over neighbouring
    buckets; taking the fullest one alone would return its lightest end."""
    q = (px.astype(np.int32) >> 4)
    key = (q[:, 0] << 8) | (q[:, 1] << 4) | q[:, 2]
    best = int(np.bincount(key).argmax())
    b = np.array([best >> 8, (best >> 4) & 15, best & 15])
    near = (np.abs(q - b[None, :]) <= 1).all(axis=1)
    return sp.rgb_hex(np.median(px[near], axis=0))


# ================================================================== tracing a mask
def _trace_mask(mask: np.ndarray, ox: float, oy: float, speck: int, simplify: float, blur: float = 2.0,
                unit: float = 1.0) -> list[np.ndarray]:
    """A mask as closed cubic sub-paths (holes included). The mask is doubled in size and blurred first, so the
    pixel grid's stair-steps do not end up as wobble; coordinates come back as  mask px * unit + (ox, oy)."""
    if not mask.any():
        return []
    m = np.pad(mask, 4)
    im = Image.fromarray(np.where(m, 0, 255).astype(np.uint8))
    im = im.resize((im.width * 2, im.height * 2), Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur))
    im = im.point(lambda v: 255 if v > 127 else 0).convert("RGBA")
    cfg = vtracer.Config(clustering="binary", mode="spline", filter_speckle=max(1, int(speck * 2)), corner_threshold=60,
                         length_threshold=4.0, splice_threshold=45, path_precision=2)
    cfg.simplify = float(simplify * 2)
    svg = cfg.convert_pixels(im.tobytes(), im.width, im.height)
    subs: list[np.ndarray] = []
    for d in re.findall(r'<path d="([^"]*)"', svg):
        subs += sp.parse_d(d)
    return [(s / 2 - 4) * unit + np.array([ox, oy]) for s in subs]


def _shape(part: str, role: str, side: str | None, subs: list[np.ndarray], fill: str, area: float) -> dict | None:
    if not subs:
        return None
    return {"part": part, "role": role, "side": side, "d": sp.to_d(subs, 1), "fill": fill, "area": float(area)}


# ================================================================== what a part gets, from kind / thin / size
def _settings(kind: str, thin: bool, area: float) -> dict:
    """Tone count, speckle side (px), simplify tolerance (px), core erosion and blur for a part of this kind and
    size. Tones: the kind's ceiling, fewer for small parts. Speckle and tolerance grow with the part; thin parts keep
    fine detail. Big parts get a wider blur before tracing (their wobble is pixel noise, not drawing)."""
    root = math.sqrt(max(area, 1.0))
    big = root >= 200 and not thin
    return {"tones": int(min(MAX_TONES.get(kind, DEFAULT_TONES), 1 + area // 500)),
            "speck": int(min(5 if thin else 10, max(3, round(0.035 * root)))),
            "simplify": 0.5 if thin else float(min(1.6, max(0.5, 0.0042 * root))),
            "erode": 2 if big else 1,
            "blur": 3.2 if big else 2.0}


# ================================================================== halftone
def _acf_period(d: np.ndarray, reg: np.ndarray, axis: int, max_lag: int) -> float | None:
    """The dot grid's period along one axis: the first clear peak of the dark mask's autocorrelation."""
    mu = float(d[reg].mean())
    var = mu * (1 - mu)
    if var < 1e-4:
        return None
    corr = [1.0, 1.0]
    for lag in range(2, max_lag + 1):
        if axis == 1:
            both = reg[:, lag:] & reg[:, :-lag]
            a, b = d[:, lag:][both], d[:, :-lag][both]
        else:
            both = reg[lag:] & reg[:-lag]
            a, b = d[lag:][both], d[:-lag][both]
        if len(a) < 200:
            break
        corr.append(float(((a & b).mean() - a.mean() * b.mean()) / var))
    for lag in range(3, len(corr) - 1):
        if (corr[lag] >= 0.3 and corr[lag] >= corr[lag - 1] and corr[lag] > corr[lag + 1]
                and corr[lag] - min(corr[2:lag]) >= 0.15):  # a peak that stands out: dots growing across a band lift every lag
            a, b, c = corr[lag - 1], corr[lag], corr[lag + 1]
            off = 0.5 * (a - c) / (a - 2 * b + c) if abs(a - 2 * b + c) > 1e-9 else 0.0
            return lag + float(np.clip(off, -0.5, 0.5))
    return None


def _measure_dots(img: np.ndarray, mask: np.ndarray) -> dict | None:
    """Is this part a regular grid of dark dots on a lighter ground? -> {"period", "x", "y", "fill", "dark"} or None.
    `x`, `y` are the position of one dot centre; `dark` is the dot mask (picture size)."""
    if mask.sum() < 1200:
        return None
    x0, y0, x1, y1 = _bbox(mask, 3)
    reg = _dil(mask[y0:y1, x0:x1], 2)
    rgb = img[y0:y1, x0:x1]
    lum = rgb.astype(np.float32).mean(axis=2)
    lo, hi = np.percentile(lum[reg], [8, 92])
    if hi - lo < 70:
        return None
    d = (lum < (lo + hi) / 2) & reg
    share = d.sum() / reg.sum()
    if not 0.06 <= share <= 0.9:
        return None
    max_lag = int(min(64, max(8, min(reg.shape) // 3)))
    px, py = _acf_period(d, reg, 1, max_lag), _acf_period(d, reg, 0, max_lag)
    if px is None or py is None or abs(px - py) > 0.2 * max(px, py):
        return None
    period = (px + py) / 2
    if reg.sum() < 12 * period * period:                     # fewer than a dozen dots is not a screen
        return None
    ys, xs = np.nonzero(d)
    phase = []
    for v in (xs + x0, ys + y0):
        a = (v + 0.5) / period * 2 * np.pi
        phase.append(float((np.arctan2(np.sin(a).mean(), np.cos(a).mean()) / (2 * np.pi) * period) % period))
    dark = np.zeros(mask.shape, dtype=bool)
    dark[y0:y1, x0:x1] = d
    return {"period": round(float(period), 2), "x": round(phase[0], 2), "y": round(phase[1], 2),
            "fill": sp.rgb_hex(np.median(rgb[d], axis=0)), "dark": dark}


def _dot_radius(dark: np.ndarray, zone: np.ndarray, period: float) -> float:
    share = float(dark[zone].mean()) if zone.any() else 0.0
    return float(min(0.49 * period, period * math.sqrt(max(share, 0.0) / math.pi)))


def _half_thickness(region: np.ndarray) -> int:
    """About a quarter of a band's thickness: the erosion that halves its area."""
    x0, y0, x1, y1 = _bbox(region, 1)
    c = np.pad(region[y0:y1, x0:x1], 1)                      # the picture's edge does not count as more band
    total = int(c.sum())
    for r in range(1, 80):
        if _ero(c, r).sum() < 0.5 * total:
            return r
    return 80


# ================================================================== one part
def _fit_ramp(im: np.ndarray, core: np.ndarray) -> dict | None:
    """Fit colour = a + bx * x + by * y to the core pixels (robustly). None when the part is too small to tell."""
    ys, xs = np.nonzero(core)
    if len(xs) < 1500:
        return None
    step = max(1, len(xs) // 40000)
    ys, xs = ys[::step], xs[::step]
    px = im[ys, xs].astype(np.float32)
    A = np.stack([np.ones(len(xs)), xs, ys], axis=1).astype(np.float32)
    keep = np.ones(len(xs), dtype=bool)
    coef = None
    for _ in range(3):
        if keep.sum() < 200:
            return None
        coef, *_ = np.linalg.lstsq(A[keep], px[keep], rcond=None)
        res = (px - A @ coef).mean(axis=1)
        keep = np.abs(res) < GRADIENT_RESIDUAL * 0.8
    res = (px - A @ coef).mean(axis=1)
    inliers = float((np.abs(res) < GRADIENT_RESIDUAL).mean())
    g = np.array([coef[1].mean(), coef[2].mean()], dtype=np.float64)          # lightness change per px along x, y
    n = float(np.hypot(*g))
    span = 0.0
    if n > 1e-9:
        t = (xs * g[0] + ys * g[1]) / n
        span = n * float(np.percentile(t, 98) - np.percentile(t, 2))
    return {"coef": coef, "inliers": inliers, "span": span, "flat": sp.rgb_hex(np.median(px[keep], axis=0))}


def _build_ramp(pid: str, side: str | None, cfg: dict, v: np.ndarray, s: np.ndarray, im: np.ndarray, ox: int, oy: int,
                fit: dict, grads: dict) -> list[dict]:
    """Base = silhouette filled with the fitted two-stop gradient; shapes only for what is off the ramp."""
    coef = fit["coef"]
    yy, xx = np.mgrid[0:v.shape[0], 0:v.shape[1]]
    ramp = coef[0][None, None, :] + xx[..., None] * coef[1][None, None, :] + yy[..., None] * coef[2][None, None, :]
    resid = im.astype(np.float32).mean(axis=2) - ramp.mean(axis=2)
    g = np.array([coef[1].mean(), coef[2].mean()], dtype=np.float64)
    unit = g / np.hypot(*g)
    sy, sx = np.nonzero(s)
    t = sx * unit[0] + sy * unit[1]
    p0, p1 = unit * t.min(), unit * t.max()
    c0 = coef[0] + p0[0] * coef[1] + p0[1] * coef[2]
    c1 = coef[0] + p1[0] * coef[1] + p1[1] * coef[2]
    gid = f"grad-{pid}" + (f"-{side}" if side else "")
    grads[gid] = {"x1": round(float(p0[0] + ox), 1), "y1": round(float(p0[1] + oy), 1), "x2": round(float(p1[0] + ox), 1),
                  "y2": round(float(p1[1] + oy), 1), "stops": [sp.rgb_hex(c0), sp.rgb_hex(c1)]}
    out = [_shape(pid, "base", side, _trace_mask(s, ox, oy, cfg["speck"], cfg["simplify"], cfg["blur"]), f"url(#{gid})", s.sum())]
    for m in (v & (resid < -GRADIENT_RESIDUAL), v & (resid > GRADIENT_RESIDUAL)):
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.ModeFilter(5))) > 127
        if m.sum() < 4 * cfg["speck"] ** 2:
            continue
        subs = _trace_mask(m, ox, oy, max(3, cfg["speck"] // 2), cfg["simplify"] * 0.7, 1.2)
        out.append(_shape(pid, "tone", side, subs, sp.rgb_hex(np.median(im[m], axis=0)), m.sum()))
    return [o for o in out if o]


def _tone_map(im: np.ndarray, core: np.ndarray, spread: np.ndarray, target: np.ndarray, k: int,
              reach: int) -> tuple[np.ndarray, np.ndarray]:
    """Cluster the core pixels into at most k tones; every pixel of `target` gets a tone: its own colour's in the
    core, the nearest core tone within `reach` inside `spread`, the commonest tone everywhere else.
    -> (tone index map, tone colours)."""
    px = im[core]
    centres = _merge_close(_kmeans(px, k)) if k > 1 and len(px) >= k else px.astype(np.float32).mean(axis=0, keepdims=True)
    lab = np.full(core.shape, -1, dtype=np.int16)
    lab[core] = _nearest(px, centres)[0]
    lab = _propagate(lab, spread & target, reach)
    known = lab[lab >= 0]
    lab[(lab < 0) & target] = np.bincount(known, minlength=len(centres)).argmax()
    return lab, centres


def _build_tones(pid: str, side: str | None, cfg: dict, v: np.ndarray, s: np.ndarray, im: np.ndarray, ox: int, oy: int,
                 ignore: np.ndarray | None, bridge: np.ndarray | None) -> list[dict]:
    """Base = silhouette in the commonest tone; one shape per other tone. A tone continues under a thin part drawn
    over it (`bridge`: a shade plane passes under a glasses frame); under anything bigger the part is its base tone,
    so the edge colours of the visible part do not smear into what is hidden."""
    core = _ero(v, cfg["erode"])
    if ignore is not None:
        core &= ~ignore
    if core.sum() < max(30, 0.25 * v.sum()):
        core = v & ~ignore if ignore is not None and (v & ~ignore).sum() >= 30 else v
    lab, centres = _tone_map(im, core, v if bridge is None else v | bridge, s, cfg["tones"], 12)
    sm = _mode_filter(lab + 1, 5) - 1
    lab = np.where(s & (sm >= 0), sm, lab)
    counts = sorted(((int((lab == i).sum()), i) for i in range(len(centres))), reverse=True)
    out = [_shape(pid, "base", side, _trace_mask(s, ox, oy, cfg["speck"], cfg["simplify"], cfg["blur"]),
                  sp.rgb_hex(centres[counts[0][1]]), s.sum())]
    for n, i in counts[1:]:
        if n < cfg["speck"] ** 2:
            continue
        subs = _trace_mask(lab == i, ox, oy, cfg["speck"], cfg["simplify"])
        out.append(_shape(pid, "tone", side, subs, sp.rgb_hex(centres[i]), n))
    return [o for o in out if o]


def _build_fine(pid: str, side: str | None, cfg: dict, vis: np.ndarray, free: np.ndarray, img: np.ndarray, u: float) -> list[dict]:
    """A thin or very small part, traced from a x3 enlargement of the picture. Its outline is first snapped to the
    picture: pixels just outside the label that have one of the part's own colours (and not the surroundings')
    join it, as long as they are `free` (not another part drawn above it, not another small part)."""
    pad = int(round(6 * u)) + 6
    x0, y0, x1, y1 = _bbox(vis, pad)
    w, h = x1 - x0, y1 - y0
    f = 3 if max(w, h) * 3 <= 2400 else max(1, 2400 // max(w, h))
    size = (w * f, h * f)
    a = np.asarray(Image.fromarray(img[y0:y1, x0:x1]).resize(size, Image.LANCZOS))

    def up(m: np.ndarray) -> np.ndarray:
        return np.asarray(Image.fromarray((m[y0:y1, x0:x1] * 255).astype(np.uint8)).resize(size, Image.BILINEAR)) > 127

    m, ok = up(vis), up(free)
    core = _ero(m, max(1, f // 2))
    if core.sum() < max(30, 0.25 * m.sum()):
        core = m
    centres = _merge_close(_kmeans(a[core], cfg["tones"])) if core.sum() >= cfg["tones"] else a[core].astype(np.float32).mean(axis=0, keepdims=True)
    band = _dil(m, 3 * f) & ~m & ok
    ring = _dil(m, 7 * f) & ~_dil(m, 4 * f) & ok
    if band.any() and ring.sum() >= 60:
        around = _merge_close(_kmeans(a[ring], 2), 14.0)                   # the colours it lies on
        own = [c for c in centres if min(np.linalg.norm(c - s) for s in around) >= 26]   # its colours that are not those
        if own:
            grow = np.zeros_like(m)
            grow[band] = _nearest(a[band], np.stack(own))[1] + 12 < _nearest(a[band], around)[1]
            m = m | (_open(m | grow, 1) & grow)
    sil = m.copy()
    for hole in _components(_fill_holes(m) & ~m):            # small holes belong to the part (a glint), big ones do not
        if hole.sum() < 0.15 * m.sum():                      # (the lenses inside a glasses frame)
            sil |= hole
    lab = np.full(m.shape, -1, dtype=np.int16)
    lab[sil] = _nearest(a[sil], centres)[0]
    # antialiased rims between two tones land on a third: a tone keeps only what survives a small opening
    solid = np.zeros_like(m)
    for i in range(len(centres)):
        solid |= _open(lab == i, f)                          # a rim is about one source pixel = 2 f enlarged pixels wide
    lab = _propagate(np.where(solid, lab, -1).astype(np.int16), sil, 4 * f)
    lab[(lab < 0) & sil] = np.bincount(lab[lab >= 0], minlength=len(centres)).argmax() if (lab >= 0).any() else 0
    counts = sorted(((int((lab == i).sum()), i) for i in range(len(centres))), reverse=True)
    speck = max(2, int(round(2.4 * f)))                      # a feature under about 6 crop px of area is noise

    tolerance = float(min(0.8, max(0.3, 0.006 * math.sqrt(float(vis.sum())))))   # crop px: tight for an eye, looser for a frame

    def trace(mask: np.ndarray, sp_: int) -> list[np.ndarray]:
        return _trace_mask(mask, x0, y0, sp_, tolerance * f, 1.6, unit=1.0 / f)

    out = [_shape(pid, "base", side, trace(sil, speck), sp.rgb_hex(centres[counts[0][1]]), sil.sum() / f / f)]
    for n, i in counts[1:]:
        if n < speck ** 2:
            continue
        out.append(_shape(pid, "feature", side, trace(lab == i, speck), sp.rgb_hex(centres[i]), n / f / f))
    return [o for o in out if o]


# ================================================================== the model
def build_model(crop: Path, labels: Path, figure: Path, parts: list[dict], *, paper: str | None = None,
                extend: Path | None = None) -> dict:
    """The tidy model of one subject (see the module text and docs/looktrace.md for the shape of the result).

    `extend` (optional, used by complete.py): a label map like `labels` of pixels that are NOT seen in the crop but
    where a part carries on behind something that is not this subject (a coat behind a held balloon). Part i's base
    silhouette also covers the pixels valued i + 1, exactly as it covers what the subject's own upper parts hide;
    no colour is read there. Thin and halftone parts ignore it."""
    img = np.asarray(Image.open(crop).convert("RGB"))
    h, w = img.shape[:2]

    def load(p: Path, resample) -> np.ndarray:
        im = Image.open(p).convert("L")
        return np.asarray(im if im.size == (w, h) else im.resize((w, h), resample))

    n = len(parts)
    lab = load(labels, Image.NEAREST).astype(np.int16)
    lab[lab > n] = 0
    ext = load(extend, Image.NEAREST) if extend is not None else None
    fig = (load(figure, Image.BICUBIC) > 127) | (lab > 0)
    u = max(0.25, math.sqrt(max(int(fig.sum()), 1)) / 870.0)
    outside = img[~fig]
    paper_hex = paper or (_dominant_colour(outside) if len(outside) >= 20 else "#FFFFFF")
    kinds = [p.get("kind", "other") for p in parts]
    ids = [p["id"] for p in parts]

    # ---- halftone parts: measured, not assumed from the kind
    dots = None
    dotted: dict[int, np.ndarray] = {}
    for i in range(n):
        m = lab == i + 1
        found = _measure_dots(img, m) if m.any() else None
        if not found:
            continue
        region = _close(m, int(math.ceil(0.75 * found["period"]))) & ((lab == 0) | m)
        lab[region] = i + 1
        fig |= region
        dotted[i] = found.pop("dark")
        if dots is None:
            dots = found
    solid = fig.copy()
    for i in dotted:
        solid &= lab != i + 1

    # ---- every figure pixel belongs to a part; slivers between big parts are smoothed away
    work = np.where(fig & (lab == 0), -1, lab).astype(np.int16)
    work = _propagate(work, fig, int(80 * u) + 20)
    work[work < 0] = 0
    lab = work
    fig &= lab > 0
    areas = [int((lab == i + 1).sum()) for i in range(n)]
    fig_area = max(int(solid.sum()), 1)
    fine = [bool(parts[i].get("thin")) or (0 < areas[i] < SMALL_SHARE * fig_area) for i in range(n)]
    keep_exact = np.array([False] + [fine[i] or i in dotted for i in range(n)], dtype=bool)
    sm = _mode_filter(lab, 7)
    ok = ~keep_exact[lab] & ~keep_exact[sm] & (sm > 0) & fig
    lab = np.where(ok, sm, lab).astype(np.int16)
    M = [lab == i + 1 for i in range(n)]
    areas = [int(m.sum()) for m in M]

    # ---- which part sits on which (a patch on a hat, facial hair on a face): the carrier's base includes it
    carrier: list[int | None] = [None] * n
    rr = max(2, int(round(3 * u)))
    for p in range(n):
        if not areas[p] or p in dotted:
            continue
        x0, y0, x1, y1 = _bbox(M[p], rr + 1)
        ring = _dil(M[p][y0:y1, x0:x1], rr) & ~M[p][y0:y1, x0:x1]
        counts = np.bincount(lab[y0:y1, x0:x1][ring], minlength=n + 1)
        base = int(ring.sum() - counts[p + 2:].sum())
        if base <= 0:
            continue
        shares = [(counts[i + 1] / base, i) for i in range(p) if i not in dotted and areas[i]]
        if not shares:
            continue
        best, bi = max(shares)
        if best >= 0.6 and areas[p] <= areas[bi]:
            carrier[p] = bi
        elif kinds[p] in FACE_FEATURES:
            faces = [(s, i) for s, i in shares if kinds[i] in CARRIERS]
            if faces and max(faces)[0] >= 0.15:
                carrier[p] = max(faces)[1]

    def riders(i: int) -> list[int]:
        out, todo = [], [i]
        while todo:
            t = todo.pop()
            for p in range(n):
                if carrier[p] == t and p not in out:
                    out.append(p)
                    todo.append(p)
        return out

    # ---- silhouettes: the part itself plus what hides under the parts drawn over it
    sil: list[np.ndarray] = []
    above_thin: list[np.ndarray] = []
    screens = np.zeros((h, w), dtype=bool)                   # pixels beside a halftone screen carry its dots' edges
    for i in dotted:
        screens |= M[i]
    for i in range(n):
        above = np.zeros((h, w), dtype=bool)
        thin_above = screens.copy()
        for q in range(i + 1, n):
            if q not in dotted:
                above |= M[q]
                if fine[q]:
                    thin_above |= M[q]
        above_thin.append(thin_above)
        if not areas[i]:
            sil.append(M[i])
            continue
        if i in dotted:                                      # the screen runs a little under the figure: no paper seam
            sil.append(M[i] | (_dil(M[i], int(round(12 * u))) & solid))
            continue
        body = M[i].copy()
        for p in riders(i):
            if not fine[p]:
                body |= M[p]
        body |= _close(body, max(2, int(round(11 * u)))) & above           # thin occluders (a glasses frame) bridged
        body |= _enclosed(body) & above                                     # what it surrounds on three sides or more
        margin = int(round(min(30 * u, max(3 * u, 0.06 * math.sqrt(areas[i])))))
        body |= _dil(M[i], max(1, margin)) & above                          # and a margin under every neighbour above
        if ext is not None and not fine[i]:
            body |= ext == i + 1                                            # and where it is known to carry on unseen
        sil.append(body)

    shapes: list[dict] = []
    grads: dict[str, dict] = {}
    small_free = np.ones((h, w), dtype=bool)
    for q in range(n):
        if fine[q]:
            small_free &= ~M[q]
    for i in range(n):
        if not areas[i]:
            continue
        pid = ids[i]
        cfg = _settings(kinds[i], fine[i], areas[i])
        if i in dotted and dots is not None:
            region = sil[i]
            k = _half_thickness(M[i])
            touches = (_dil(solid, 3) & M[i]).sum() > 0.02 * areas[i]
            near = (M[i] & _dil(solid, 2 * k)) if touches else _ero(M[i], k)
            far = M[i] & ~near
            if "r_far" not in dots:
                r_near, r_far = _dot_radius(dotted[i], near, dots["period"]), _dot_radius(dotted[i], far, dots["period"])
                if r_far <= 0:
                    r_far = r_near
                dots.update(r_near=round(max(r_near, r_far), 2), r_far=round(min(r_near, r_far), 2))
            shapes.append(_shape(pid, "base", None, _trace_mask(region, 0, 0, 12, 1.5), "url(#dots-far)", region.sum()))
            if dots["r_near"] > dots["r_far"] * 1.08 and near.any():
                near_region = near | (_dil(near, int(round(12 * u))) & solid & region)
                shapes.append(_shape(pid, "tone", None, _trace_mask(near_region, 0, 0, 12, 1.5), "url(#dots-near)", near.sum()))
            continue
        halves: list[tuple[str | None, np.ndarray]] = [(None, np.ones((h, w), dtype=bool))]
        if kinds[i] in PAIRED:
            split = _split_sides(M[i])
            if split:
                halves = [("l", split[0]), ("r", split[1])]
        for side, half in halves:
            vis = M[i] & half
            if not vis.any():
                continue
            if fine[i]:
                free = (lab <= i + 1) & (small_free | M[i]) & half
                shapes += _build_fine(pid, side, cfg, vis, free, img, u)
                continue
            s_full = sil[i] & half
            x0, y0, x1, y1 = _bbox(s_full, 6)
            v, s, im = vis[y0:y1, x0:x1], s_full[y0:y1, x0:x1], img[y0:y1, x0:x1]
            bridge = above_thin[i][y0:y1, x0:x1] if above_thin[i][y0:y1, x0:x1].any() else None
            ignore = _dil(bridge, max(2, int(round(8 * u)))) if bridge is not None else None
            core = _ero(v, cfg["erode"])
            if ignore is not None:
                core &= ~ignore
            fit = _fit_ramp(im, core)
            if fit and fit["inliers"] >= 0.8 and fit["span"] >= 8:
                shapes += _build_ramp(pid, side, cfg, v, s, im, x0, y0, fit, grads)
            else:
                shapes += _build_tones(pid, side, cfg, v, s, im, x0, y0, ignore, bridge)
    shapes = [s for s in shapes if s]
    if dots is not None and "r_far" not in dots:
        dots = None
    pts = sum(sp.points({"d": s["d"]}) for s in shapes)
    return {"viewBox": [0, 0, w, h], "paper": paper_hex,
            "parts": [{"id": ids[i], "name": parts[i].get("name", ids[i]), "kind": kinds[i], "z": i} for i in range(n)],
            "shapes": shapes, "gradients": grads, "dots": dots, "stats": {"paths": len(shapes), "points": int(pts)}}


# ================================================================== drawing the model
def _defs(model: dict) -> str:
    out = ""
    d = model.get("dots")
    if d:
        p = d["period"]
        for name, r in (("dots-near", d["r_near"]), ("dots-far", d["r_far"])):
            out += (f'<pattern id="{name}" width="{p}" height="{p}" patternUnits="userSpaceOnUse" x="{round(d["x"] - p / 2, 2)}" '
                    f'y="{round(d["y"] - p / 2, 2)}"><circle cx="{p / 2}" cy="{p / 2}" r="{r}" fill="{d["fill"]}"/></pattern>')
    for gid, g in model.get("gradients", {}).items():
        out += (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{g["x1"]}" y1="{g["y1"]}" x2="{g["x2"]}" '
                f'y2="{g["y2"]}"><stop offset="0" stop-color="{g["stops"][0]}"/><stop offset="1" stop-color="{g["stops"][1]}"/>'
                f'</linearGradient>')
    return f"<defs>{out}</defs>" if out else ""


def _part_group(model: dict, pid: str) -> str:
    mine = [s for s in model["shapes"] if s["part"] == pid]
    tag = lambda s: f'<path d="{s["d"]}" fill="{s["fill"]}"/>'      # noqa: E731
    inner = "".join(tag(s) for s in mine if not s.get("side"))
    for side in ("l", "r"):
        sided = [s for s in mine if s.get("side") == side]
        if sided:
            inner += f'<g id="part-{pid}-{side}">' + "".join(tag(s) for s in sided) + "</g>"
    return f'<g id="part-{pid}">{inner}</g>'


def compose_svg(model: dict, *, only: list[str] | None = None, paper: bool = True) -> str:
    """The model as SVG text: one `<g id="part-<id>">` per part, back to front; sided shapes sit in
    `<g id="part-<id>-l">` / `-r` inside it. `only` keeps just those part ids; `paper` paints the paper behind."""
    x, y, w, h = model["viewBox"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" width="{w}" height="{h}">', _defs(model)]
    if paper:
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{model["paper"]}"/>')
    for part in sorted(model["parts"], key=lambda p: p["z"]):
        if only is None or part["id"] in only:
            out.append(_part_group(model, part["id"]))
    out.append("</svg>")
    return "\n".join(o for o in out if o)


def parts_sheet(model: dict, dest: Path) -> None:
    """A contact sheet: every part alone on a tinted tile, named, with its shape count. Needs the browser."""
    from .render import svg_to_png
    x, y, w, h = model["viewBox"]
    parts = sorted(model["parts"], key=lambda p: p["z"])
    cols = min(6, max(1, len(parts)))
    tw = 285
    th = int(round(tw * h / w))
    rows = -(-len(parts) // cols)
    tiles = []
    for i, part in enumerate(parts):
        tx, ty = (i % cols) * tw, (i // cols) * (th + 26)
        count = sum(1 for s in model["shapes"] if s["part"] == part["id"])
        tiles.append(f'<rect x="{tx}" y="{ty}" width="{tw - 4}" height="{th + 22}" fill="{SHEET_TILE}"/>'
                     f'<svg x="{tx}" y="{ty + 22}" width="{tw - 4}" height="{th}" viewBox="{x} {y} {w} {h}">{_part_group(model, part["id"])}</svg>'
                     f'<text x="{tx + 8}" y="{ty + 16}" font-family="ReelGrotesk, sans-serif" font-size="14" fill="#1A1714">'
                     f'{part["id"]} · {part["kind"]} · {count}</text>')
    sw, sh = cols * tw, rows * (th + 26)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {sw} {sh}">{_defs(model)}'
           f'<rect width="100%" height="100%" fill="#FFFFFF"/>{"".join(tiles)}</svg>')
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    svg_to_png(svg, dest, sw, sh, background="white")
