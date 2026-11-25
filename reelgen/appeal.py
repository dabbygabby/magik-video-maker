"""Appeal (animation principle 12): two characters of one cast must not look alike in silhouette.

Each character's front drawing is rendered with the headless Chrome the project already uses (ground shadow removed),
its filled shape cropped and scaled to one height, and every pair is compared as intersection over union with both
standing on one line and centred. A high overlap means a viewer sees the same shape in a shot of two of them.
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

# Calibrated on the 53 library characters: different people have median overlap 0.63, p95 0.80, p99 0.89; near-twins (same
# template, head moved 15 units) sit at 0.86-0.96, so 0.85 flags those while ordinary pairs pass. A rulebook setting
# `cast_silhouette_max` overrides.
SILHOUETTE_MAX = 0.85
MASK_H = 256
_RENDER = (400, 600)  # the viewBox 0 0 600 900 at two thirds


def _strip_shadow(svg_text: str) -> str:
    """The drawing without its ground shadow (first child of the body, an ellipse low in the frame)."""
    root = ET.fromstring(svg_text)
    for g in root.iter(f"{{{NS}}}g"):
        if g.get("id") == "body":
            kids = list(g)
            if kids and kids[0].tag == f"{{{NS}}}ellipse" and float(kids[0].get("cy") or 0) > 850:
                g.remove(kids[0])
            break
    return ET.tostring(root, encoding="unicode")


def silhouette(svg_text: str) -> np.ndarray:
    """The figure's filled shape as a boolean mask MASK_H tall, cropped to the figure and scaled (aspect kept)."""
    from reelgen.looktrace.render import svg_to_png
    with tempfile.TemporaryDirectory() as tmp:
        png = svg_to_png(_strip_shadow(svg_text), Path(tmp) / "s.png", *_RENDER)
        alpha = np.array(Image.open(png).convert("RGBA"))[:, :, 3] > 127
    ys, xs = np.where(alpha)
    if not len(ys):
        return np.zeros((MASK_H, 1), dtype=bool)
    crop = Image.fromarray((alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255).astype(np.uint8))
    w = max(1, round(crop.width * MASK_H / crop.height))
    return np.array(crop.resize((w, MASK_H), Image.BILINEAR)) > 127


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


def limit(cfg: dict | None) -> float:
    return float((cfg or {}).get("cast_silhouette_max", SILHOUETTE_MAX))


def cast_overlaps(svgs: dict[str, str], cfg: dict | None = None, names: dict[str, str] | None = None) -> dict:
    """Every pair's overlap, and the pairs over the limit with a sentence saying which two look alike."""
    lim, names = limit(cfg), names or {}
    masks = {i: silhouette(s) for i, s in svgs.items()}
    pairs = [{"a": a, "b": b, "overlap": round(overlap(masks[a], masks[b]), 3)} for a, b in combinations(masks, 2)]
    pairs.sort(key=lambda p: -p["overlap"])
    alike = [dict(p, text=f"{names.get(p['a'], p['a'])} and {names.get(p['b'], p['b'])} look alike in silhouette "
                          f"({round(p['overlap'] * 100)} % the same shape; keep it under {round(lim * 100)} %)")
             for p in pairs if p["overlap"] > lim]
    return {"limit": lim, "pairs": pairs, "alike": alike}
