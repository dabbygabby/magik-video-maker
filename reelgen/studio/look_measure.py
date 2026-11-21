"""Measuring helpers for the look-recreation loop: pure PIL + numpy, no LLM.

Coordinates are "canvas units": the recreation's SVG viewBox is `0 0 1080 <canvas_h>` and the reference is scaled to
exactly that size, so one unit is one pixel of the fitted reference.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from reelgen.config import ROOT

CANVAS_W = 1080
FONT_PATH = ROOT / "assets" / "fonts" / "Poppins-ExtraBold.ttf"
MAX_DIST = 441.67295593   # sqrt(3 * 255^2)
GRID_COLS, GRID_ROWS = 6, 10


def canvas_height(ref_w: int, ref_h: int) -> int:
    return max(1200, min(2600, round(CANVAS_W * ref_h / ref_w)))


def fit_reference(src: Path, dest: Path, canvas_h: int) -> None:
    im = Image.open(src).convert("RGB").resize((CANVAS_W, canvas_h), Image.LANCZOS)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "PNG")


def uncontain(sheet_png: Path, canvas_h: int, dest: Path) -> None:
    """The sheet shows the SVG letterboxed (`meet`, centred); crop the drawn area back out at 1080 x canvas_h."""
    sheet = Image.open(sheet_png).convert("RGB")
    sw, sh = sheet.size
    s = min(sw / CANVAS_W, sh / canvas_h)
    dw, dh = CANVAS_W * s, canvas_h * s
    ox, oy = (sw - dw) / 2, (sh - dh) / 2
    out = sheet.resize((CANVAS_W, canvas_h), Image.LANCZOS, box=(ox, oy, ox + dw, oy + dh))
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    out.save(dest, "PNG")


@lru_cache(maxsize=4)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(FONT_PATH), size)
    except OSError:
        return ImageFont.load_default()


def _frange(lo: float, hi: float, step: int) -> list[int]:
    first = int(-(-lo // step)) * step
    return list(range(first, int(hi) + 1, step))


def with_grid(img: Image.Image, origin: tuple[float, float] = (0.0, 0.0), scale: float = 1.0, step: int = 100) -> Image.Image:
    """A copy with grid lines at every multiple of `step` canvas units and coordinate labels on the top and left edges.
    `origin`: canvas coordinate of the image's top-left pixel; `scale`: image pixels per canvas unit."""
    base = img.convert("RGBA")
    w, h = base.size
    ox, oy = origin
    if max(w / scale, h / scale) < 400:
        step = 50
    xs = [v for v in _frange(ox, ox + w / scale, step)]
    ys = [v for v in _frange(oy, oy + h / scale, step)]
    lines = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lines)
    dark, light = (0, 0, 0, 51), (255, 255, 255, 89)   # ~20% and ~35%
    for v in xs:
        px = round((v - ox) * scale)
        d.line([(px, 0), (px, h)], fill=dark, width=3)
        d.line([(px, 0), (px, h)], fill=light, width=1)
    for v in ys:
        py = round((v - oy) * scale)
        d.line([(0, py), (w, py)], fill=dark, width=3)
        d.line([(0, py), (w, py)], fill=light, width=1)
    out = Image.alpha_composite(base, lines)
    d = ImageDraw.Draw(out)
    font = _font(22)

    def chip(x: float, y: float, text: str, anchor_right: bool = False) -> None:
        l, t, r, b = d.textbbox((0, 0), text, font=font)
        tw, th = r - l, b - t
        x0 = x - tw - 12 if anchor_right else x
        d.rounded_rectangle((x0, y, x0 + tw + 12, y + th + 10), radius=6, fill=(15, 15, 15, 215))
        d.text((x0 + 6 - l, y + 5 - t), text, font=font, fill=(255, 255, 255, 255))

    for v in xs:
        chip(round((v - ox) * scale) + 3, 2, str(v))
    for v in ys:
        chip(2, round((v - oy) * scale) + 3, str(v))
    return out.convert("RGB")


def _clean_box(box: Sequence[float], w: int, h: int) -> list[int]:
    x0, y0, x1, y1 = (float(v) for v in box)
    x0, x1 = sorted((max(0.0, min(w, x0)), max(0.0, min(w, x1))))
    y0, y1 = sorted((max(0.0, min(h, y0)), max(0.0, min(h, y1))))
    return [int(x0), int(y0), int(-(-x1 // 1)), int(-(-y1 // 1))]


def crop_region(src: Path, box: Sequence[float], dest: Path, long_side: int = 1400, pad: int = 40,
                grid: bool = True) -> list[int]:
    """Crop `box` (canvas units, plus `pad`, clipped) out of a 1080 x canvas_h image, upscale so the long side is
    `long_side`, draw the grid with the true origin and scale. Returns the padded box used."""
    im = Image.open(src).convert("RGB")
    w, h = im.size
    x0, y0, x1, y1 = _clean_box([box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad], w, h)
    if x1 - x0 < 2 or y1 - y0 < 2:
        x0, y0, x1, y1 = 0, 0, w, h
    crop = im.crop((x0, y0, x1, y1))
    k = long_side / max(crop.size)
    crop = crop.resize((max(1, round(crop.width * k)), max(1, round(crop.height * k))), Image.LANCZOS)
    if grid:
        crop = with_grid(crop, (x0, y0), k)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    crop.save(dest, "PNG")
    return [x0, y0, x1, y1]


def _load(path: Path, canvas_h: int | None = None) -> Image.Image:
    im = Image.open(path).convert("RGB")
    if canvas_h is not None and im.size != (CANVAS_W, canvas_h):
        im = im.resize((CANVAS_W, canvas_h), Image.LANCZOS)
    return im


def _keep_mask(shape: tuple[int, int], overlays: Sequence[Sequence[float]], factor: int, canvas_w: int = CANVAS_W) -> np.ndarray:
    """Boolean (rows, cols) array, False inside the overlay boxes (canvas units), at 1/`factor` scale."""
    keep = np.ones(shape, dtype=bool)
    for box in overlays or []:
        x0, y0, x1, y1 = (float(v) / factor for v in box)
        keep[max(0, int(y0)):min(shape[0], int(-(-y1 // 1))), max(0, int(x0)):min(shape[1], int(-(-x1 // 1)))] = False
    return keep


def diff_map(ref: Path, ours: Path, overlays: Sequence[Sequence[float]], dest: Path) -> dict:
    """Where our picture differs from the reference. Writes `dest` (ours + red heat + grid) and returns
    {"mean": 0-1, "hot": [{"box", "amount"}...]} (5 most different cells of a 6 x 10 grid, >= 0.08)."""
    r_im = _load(ref)
    o_im = _load(ours, r_im.height)
    w, h = r_im.size
    f = 8
    sw, sh = max(1, w // f), max(1, h // f)
    small = [np.asarray(i.resize((sw, sh), Image.BOX).filter(ImageFilter.GaussianBlur(1)), dtype=np.float32)
             for i in (r_im, o_im)]
    dist = np.sqrt(((small[0] - small[1]) ** 2).sum(axis=2)) / MAX_DIST
    keep = _keep_mask((sh, sw), overlays, f)
    dist = np.where(keep, dist, 0.0)
    mean = float(dist[keep].mean()) if keep.any() else 0.0
    cells = []
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            ys, ye = r * sh // GRID_ROWS, (r + 1) * sh // GRID_ROWS
            xs, xe = c * sw // GRID_COLS, (c + 1) * sw // GRID_COLS
            k = keep[ys:ye, xs:xe]
            amount = float(dist[ys:ye, xs:xe][k].mean()) if k.any() else 0.0
            if amount >= 0.08:
                cells.append({"box": [round(c * w / GRID_COLS), round(r * h / GRID_ROWS),
                                      round((c + 1) * w / GRID_COLS), round((r + 1) * h / GRID_ROWS)],
                              "amount": round(amount, 4)})
    cells.sort(key=lambda x: -x["amount"])
    alpha = np.clip((dist - 0.08) / 0.4, 0, 1) * 0.7
    a_img = Image.fromarray((alpha * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
    heat = Image.new("RGBA", (w, h), (255, 30, 30, 0))
    heat.putalpha(a_img)
    out = Image.alpha_composite(o_im.convert("RGBA"), heat).convert("RGB")
    out = with_grid(out)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    out.save(dest, "PNG")
    return {"mean": mean, "hot": cells[:5]}


def _rgb(hex6: str) -> tuple[int, int, int]:
    h = hex6.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def colour_masses(ref: Path, ours: Path, palette: Sequence[str], overlays: Sequence[Sequence[float]]) -> list[dict]:
    """Share of the picture nearest to each palette colour, in the reference and in ours, biggest difference first."""
    if not palette:
        return []
    r_im = _load(ref)
    o_im = _load(ours, r_im.height)
    f = 4
    size = (max(1, r_im.width // f), max(1, r_im.height // f))
    pal = np.array([_rgb(c) for c in palette], dtype=np.float32)
    keep = _keep_mask((size[1], size[0]), overlays, f)
    shares = []
    for im in (r_im, o_im):
        a = np.asarray(im.resize(size, Image.BOX), dtype=np.float32)
        idx = np.argmin(((a[:, :, None, :] - pal[None, None, :, :]) ** 2).sum(axis=3), axis=2)
        idx = idx[keep]
        total = max(1, idx.size)
        shares.append(np.bincount(idx, minlength=len(palette)) / total)
    out = [{"hex": palette[i], "reference": float(shares[0][i]), "ours": float(shares[1][i])} for i in range(len(palette))]
    out.sort(key=lambda m: -abs(m["reference"] - m["ours"]))
    return out


def _ratio_phrase(ref: float, ours: float) -> str:
    if ref < 0.005:
        return "the reference has almost none"
    r = ours / ref
    if 1.8 <= r < 2.3:
        return "ours has almost twice as much"
    if r >= 1.25:
        return f"ours has {r:.1f}x as much"
    if r <= 0.8:
        if ours < 0.005:
            return "ours has almost none"
        return "ours has about half as much" if r <= 0.55 else f"ours has {r:.1f}x as much"
    return "close"


def measured_text(diff: dict, masses: list[dict]) -> str:
    lines = []
    notable = [m for m in masses if abs(m["reference"] - m["ours"]) >= 0.02][:5]
    if notable:
        parts = [f"{m['hex'].upper()} {m['reference'] * 100:.0f}% → {m['ours'] * 100:.0f}% "
                 f"({_ratio_phrase(m['reference'], m['ours'])})" for m in notable]
        lines.append("Colour shares (reference → ours): " + "; ".join(parts) + ".")
    hot = diff.get("hot") or []
    if hot:
        cells = []
        for c in hot:
            x0, y0, x1, y1 = c["box"]
            word = "strong" if c["amount"] >= 0.25 else ("clear" if c["amount"] >= 0.15 else "mild")
            cells.append(f"x {x0}-{x1}, y {y0}-{y1} ({word})")
        lines.append("Biggest differences on the grid: " + "; ".join(cells) + ".")
    if not lines:
        return "Nothing notable: the colour shares and the picture match closely everywhere that was measured."
    return "\n".join(lines)


def compare_image(reference: Path, ours: Path, dest: Path) -> None:
    """Reference left, 24 px dark gap, ours right, scaled to 1280 px high."""
    ref, ren = Image.open(reference).convert("RGB"), Image.open(ours).convert("RGB")
    h = ren.height
    ref = ref.resize((max(1, round(ref.width * h / ref.height)), h), Image.LANCZOS)
    gap = 24
    sheet = Image.new("RGB", (ref.width + gap + ren.width, h), (20, 20, 20))
    sheet.paste(ref, (0, 0))
    sheet.paste(ren, (ref.width + gap, 0))
    k = 1280 / sheet.height
    sheet = sheet.resize((max(1, round(sheet.width * k)), 1280), Image.LANCZOS)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, "PNG")
