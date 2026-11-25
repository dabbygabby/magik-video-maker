"""Appeal (animation principle 12): two characters of one cast must not look alike.

Each character's front drawing is rendered twice with the headless Chrome the project already uses (twice, not per pair):
once without its arms and ground shadow, once as the head alone. Every pair is then compared in numpy on what makes two
people look alike at rest:

* body    the figure without arms, both scaled to one height, bottoms aligned, centred: the mean of the outline's
          intersection over union and of how well the inner lines (collars, folds, buttons) match;
* head    the same for the head-and-hair alone (hair, glasses, moustache, eyes show up as inner lines);
* build   proportions (head height / figure height, figure width / height, head width / height), each a similarity
          in 0..1 that falls to 0 when the two differ by `cast_alike_build_tol` (a fraction), averaged;
* palette area-weighted histogram of coarse colours, compared by histogram intersection (0..1).

shape = (body*w_body + head*w_head + build*w_build) / sum(w);  score = shape * (1 - w_pal + w_pal * palette).
The shape dominates; a different palette can only lower the score by `cast_alike_palette` (a recoloured copy stays
flagged, a same-coloured pair with another head and build stays quiet). The limit is `cast_silhouette_max`.
"""
from __future__ import annotations

import tempfile
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

import numpy as np
from PIL import Image

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")

APPEAL_DEFAULTS = {
    "cast_silhouette_max": 0.80,   # look-alike score over this flags a pair (rulebook setting)
    "cast_alike_body": 0.40,       # weight of the armless body shape (IoU) in the shape score
    "cast_alike_head": 0.35,       # weight of the head-and-hair shape (IoU)
    "cast_alike_build": 0.25,      # weight of the proportions
    "cast_alike_palette": 0.10,    # how much a different palette can lower the score (0 = ignore colours)
    "cast_alike_detail": 0.50,     # share of body and head parts that is inner-line match rather than outline IoU
    "cast_alike_build_tol": 0.30,  # relative difference in a proportion at which its similarity reaches 0
}
SILHOUETTE_MAX = APPEAL_DEFAULTS["cast_silhouette_max"]
MASK_H = 256
_RENDER = (400, 600)  # the viewBox 0 0 600 900 at two thirds
_KEEP_TAGS = {"defs", "style", "title", "desc", "lineargradient", "radialgradient", "clippath", "mask", "filter",
              "pattern", "symbol", "marker"}


def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""


def _strip_shadow_root(root) -> None:
    for g in root.iter(f"{{{NS}}}g"):
        if g.get("id") == "body":
            kids = list(g)
            if kids and kids[0].tag == f"{{{NS}}}ellipse" and float(kids[0].get("cy") or 0) > 850:
                g.remove(kids[0])
            break


def _drop_ids(root, ids: set[str]) -> None:
    for parent in list(root.iter()):
        for k in list(parent):
            if k.get("id") in ids:
                parent.remove(k)


def _strip_shadow(svg_text: str) -> str:
    """The drawing without its ground shadow (first child of the body, an ellipse low in the frame)."""
    root = ET.fromstring(svg_text)
    _strip_shadow_root(root)
    return ET.tostring(root, encoding="unicode")


def _armless(svg_text: str) -> str:
    root = ET.fromstring(svg_text)
    _strip_shadow_root(root)
    _drop_ids(root, {"arm-l", "arm-r"})
    return ET.tostring(root, encoding="unicode")


def _head_only(svg_text: str) -> str | None:
    """Only #head (with its ancestors' transforms and every gradient/def); None when the drawing has no #head."""
    root = ET.fromstring(svg_text)
    head = next((e for e in root.iter() if e.get("id") == "head"), None)
    if head is None:
        return None
    parents = {c: p for p in root.iter() for c in p}
    keep = {head}
    n = head
    while n in parents:
        n = parents[n]
        keep.add(n)
    for p in list(keep - {head}):
        for k in list(p):
            if k not in keep and _tag(k) not in _KEEP_TAGS:
                p.remove(k)
    return ET.tostring(root, encoding="unicode")


def _render(svg_text: str) -> np.ndarray:
    from reelgen.looktrace.render import svg_to_png
    with tempfile.TemporaryDirectory() as tmp:
        png = svg_to_png(svg_text, Path(tmp) / "s.png", *_RENDER)
        return np.array(Image.open(png).convert("RGBA"))


def _mask_of(alpha: np.ndarray) -> np.ndarray:
    ys, xs = np.where(alpha)
    if not len(ys):
        return np.zeros((MASK_H, 1), dtype=bool)
    crop = Image.fromarray((alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255).astype(np.uint8))
    w = max(1, round(crop.width * MASK_H / crop.height))
    return np.array(crop.resize((w, MASK_H), Image.BILINEAR)) > 127


def silhouette(svg_text: str) -> np.ndarray:
    """The figure's filled shape (shadow removed) as a boolean mask MASK_H tall, cropped and scaled (aspect kept)."""
    return _mask_of(_render(_strip_shadow(svg_text))[:, :, 3] > 127)


def _palette(rgba: np.ndarray) -> np.ndarray:
    """Area-weighted histogram of coarse colours (4 levels a channel), summing to 1."""
    px = rgba[rgba[:, :, 3] > 127][:, :3].astype(int)
    if not len(px):
        return np.zeros(64)
    q = px // 64
    h = np.bincount(q[:, 0] * 16 + q[:, 1] * 4 + q[:, 2], minlength=64).astype(float)
    return h / h.sum()


def _box(alpha: np.ndarray) -> tuple[float, float, float, float]:
    ys, xs = np.where(alpha)
    if not len(ys):
        return (0.0, 0.0, 0.0, 0.0)
    return (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))


_EDGE_T, _DILATE = 60, 7  # colour step (L1, 0-765) that makes an inner line; match tolerance in px (at MASK_H)


def _edges(rgba: np.ndarray) -> np.ndarray:
    """Inner lines of a render: where the colour jumps between neighbours, away from the outline; scaled to MASK_H tall."""
    from PIL import ImageFilter
    alpha = rgba[:, :, 3] > 127
    ys, xs = np.where(alpha)
    if not len(ys):
        return np.zeros((MASK_H, 1), dtype=bool)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    im = Image.fromarray(np.dstack([rgba[:, :, :3], alpha.astype(np.uint8) * 255])).crop(box)
    w = max(1, round(im.width * MASK_H / im.height))
    im = im.resize((w, MASK_H), Image.BILINEAR)
    a = np.array(im).astype(int)
    inner = np.array(Image.fromarray((a[:, :, 3] > 127).astype(np.uint8) * 255).filter(ImageFilter.MinFilter(9))) > 127
    rgb = a[:, :, :3]
    gx = np.abs(np.diff(rgb, axis=1)).sum(axis=2)
    gy = np.abs(np.diff(rgb, axis=0)).sum(axis=2)
    e = np.zeros(inner.shape, dtype=bool)
    e[:, 1:] |= gx > _EDGE_T
    e[1:, :] |= gy > _EDGE_T
    return e & inner


def _chamfer(a: np.ndarray, b: np.ndarray) -> float:
    """How well two inner-line maps coincide (0..1, bottoms aligned, centred): each one's lines near the other's."""
    from PIL import ImageFilter
    width = max(a.shape[1], b.shape[1]) + 2
    cv = []
    for m in (a, b):
        c = np.zeros((MASK_H, width), dtype=bool)
        x0 = (width - m.shape[1]) // 2
        c[MASK_H - m.shape[0]:, x0:x0 + m.shape[1]] = m
        cv.append(c)
    na, nb = cv[0].sum(), cv[1].sum()
    if na < 30 and nb < 30:
        return 1.0  # neither has inner lines: nothing tells them apart
    if min(na, nb) < 30:
        return 0.0

    def grow(m):
        return np.array(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(_DILATE))) > 127

    return float((((cv[0] & grow(cv[1])).sum() / na) + ((cv[1] & grow(cv[0])).sum() / nb)) / 2)


class Look:
    """What is measured once per character: body and head masks, proportions, palette."""

    def __init__(self, svg_text: str):
        body = _render(_armless(svg_text))
        ba = body[:, :, 3] > 127
        self.body = _mask_of(ba)
        self.body_lines = _edges(body)
        self.palette = _palette(body)
        hs = _head_only(svg_text)
        head = _render(hs) if hs else None
        self.head = _mask_of(head[:, :, 3] > 127) if hs else None
        self.head_lines = _edges(head) if hs else None
        bx0, by0, bx1, by1 = _box(ba)
        H, W = max(by1 - by0, 1.0), max(bx1 - bx0, 1.0)
        if hs:
            hx0, hy0, hx1, hy1 = _box(head[:, :, 3] > 127)
            hh, hw = hy1 - hy0, hx1 - hx0
        else:
            hh = hw = 0.0
        self.ratios = np.array([hh / H, W / H, hw / H]) if hs else None


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """Intersection over union (0..1) of two silhouettes on one canvas: each centred on its own box, bottoms aligned."""
    width = max(a.shape[1], b.shape[1]) + 2
    canvas = []
    for m in (a, b):
        c = np.zeros((MASK_H, width), dtype=bool)
        x0 = (width - m.shape[1]) // 2
        c[MASK_H - m.shape[0]:, x0:x0 + m.shape[1]] = m
        canvas.append(c)
    union = np.logical_or(*canvas).sum()
    return float(np.logical_and(*canvas).sum() / union) if union else 0.0


def _build(a: Look, b: Look, tol: float) -> float:
    if a.ratios is None or b.ratios is None:
        return float(1 - min(abs(a.body.shape[1] / MASK_H - b.body.shape[1] / MASK_H) / tol, 1))
    rel = np.abs(a.ratios - b.ratios) / np.maximum(np.maximum(a.ratios, b.ratios), 1e-6)
    return float(np.clip(1 - rel / tol, 0, 1).mean())


def compare(a: Look, b: Look, cfg: dict | None = None) -> dict:
    """The look-alike score (0..1) of two characters and its parts."""
    c = {**APPEAL_DEFAULTS, **(cfg or {})}
    d = float(c["cast_alike_detail"])
    body = (1 - d) * overlap(a.body, b.body) + d * _chamfer(a.body_lines, b.body_lines)
    if a.head is not None and b.head is not None:
        head = (1 - d) * overlap(a.head, b.head) + d * _chamfer(a.head_lines, b.head_lines)
    else:
        head = body
    build = _build(a, b, float(c["cast_alike_build_tol"]))
    pal = float(np.minimum(a.palette, b.palette).sum())
    wb, wh, wr = float(c["cast_alike_body"]), float(c["cast_alike_head"]), float(c["cast_alike_build"])
    shape = (body * wb + head * wh + build * wr) / (wb + wh + wr)
    wp = float(c["cast_alike_palette"])
    score = shape * (1 - wp + wp * pal)
    return {"score": score, "parts": {"body": round(body, 3), "head": round(head, 3), "build": round(build, 3),
                                      "palette": round(pal, 3)}}


def limit(cfg: dict | None) -> float:
    return float((cfg or {}).get("cast_silhouette_max", SILHOUETTE_MAX))


_WORDS = {"body": "body shape", "head": "head shape", "build": "build", "palette": "colours"}


def _because(parts: dict, high: float = 0.8) -> str:
    hot = [k for k in ("build", "head", "body", "palette") if parts[k] >= high]
    if not hot:
        return "close on every part"
    if hot == ["palette"]:
        return "the same colours"
    names = [_WORDS[k] for k in hot]
    return "the same " + (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0])


def cast_overlaps(svgs: dict[str, str], cfg: dict | None = None, names: dict[str, str] | None = None) -> dict:
    """Every pair's look-alike score, and the pairs over the limit with a sentence saying which two look alike."""
    lim, names = limit(cfg), names or {}
    looks = {i: Look(s) for i, s in svgs.items()}
    pairs = []
    for a, b in combinations(looks, 2):
        r = compare(looks[a], looks[b], cfg)
        pairs.append({"a": a, "b": b, "overlap": round(r["score"], 3), "parts": r["parts"]})
    pairs.sort(key=lambda p: -p["overlap"])
    alike = [dict(p, text=f"{names.get(p['a'], p['a'])} and {names.get(p['b'], p['b'])} look alike "
                          f"({round(p['overlap'] * 100)} % alike: {_because(p['parts'])}; "
                          f"keep it under {round(lim * 100)} %)")
             for p in pairs if p["overlap"] > lim]
    return {"limit": lim, "pairs": pairs, "alike": alike}
