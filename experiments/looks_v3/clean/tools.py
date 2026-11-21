"""Plumbing for the clean-redraw experiment: traced characters as masks, and comparison pictures.

Run from the repo root (`.venv/bin/python -m experiments.looks_v3.clean.tools <trace folder>` prints a shape table).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reelgen.looktrace import svgpath as sp  # noqa: E402
from reelgen.looktrace.render import svg_to_png  # noqa: E402
from reelgen.looktrace.tidy import compose_svg, _defs  # noqa: E402,F401


# ------------------------------------------------------------------ loading
def load_subject(folder) -> dict:
    """A traced character as arrays: crop, per-shape masks (same order as model["shapes"]), label map.
    label_ids maps label value v (1..n) to labels.json parts[v-1]["id"]; 0 is background/unlabelled. Verified for
    r2-girl: the pixel counts of values 1..15 equal labels.json["pixels"] of its parts in order."""
    folder = Path(folder)
    model = json.loads((folder / "model.json").read_text())
    rgb = np.asarray(Image.open(folder / "crop.png").convert("RGB"))
    h, w = rgb.shape[:2]
    kinds = {p["id"]: p.get("kind") for p in model["parts"]}
    shapes = []
    for i, s in enumerate(model["shapes"]):
        mask = sp.raster({"d": s["d"]}, (w, h))
        ys, xs = np.nonzero(mask)
        if len(xs):
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
            centre = (float(xs.mean()), float(ys.mean()))
        else:
            box, centre = (0, 0, 0, 0), (0.0, 0.0)
        shapes.append({"i": i, "part": s["part"], "kind": kinds.get(s["part"]), "role": s.get("role"),
                       "fill": s["fill"], "d": s["d"], "side": s.get("side"), "mask": mask,
                       "area": int(mask.sum()), "box": box, "centre": centre})
    labels = np.asarray(Image.open(folder / "labels.png").convert("L"))
    label_ids = {}
    lj = folder / "labels.json"
    if lj.is_file():
        parts = json.loads(lj.read_text()).get("parts", [])
        label_ids = {k + 1: p["id"] for k, p in enumerate(parts)}
    return {"rgb": rgb, "size": (w, h), "paper": model.get("paper", "#ffffff"), "parts": model["parts"],
            "gradients": model.get("gradients", {}), "shapes": shapes, "labels": labels, "label_ids": label_ids,
            "model": model}


def _stack_rank(subject: dict) -> list[tuple]:
    """Real paint order, as compose_svg draws it: part z, then unsided, then side l, then r, then index."""
    z = {p["id"]: p["z"] for p in subject["parts"]}
    side = {None: 0, "": 0, "l": 1, "r": 2}
    return [(z[s["part"]], side.get(s["side"], 0), s["i"]) for s in subject["shapes"]]


def over_masks(subject) -> list[np.ndarray]:
    """Per shape i: True where a shape painted later covers the picture. Later shapes of the same part count only when
    they are a tone or feature (an overlay); a later base of the same part (e.g. the other side) does not hide it."""
    sh = subject["shapes"]
    h, w = subject["size"][1], subject["size"][0]
    rank = _stack_rank(subject)
    out = []
    for a in sh:
        m = np.zeros((h, w), bool)
        x0, y0, x1, y1 = a["box"]
        for b in sh:
            if rank[b["i"]] <= rank[a["i"]] or b["area"] == 0:
                continue
            if b["part"] == a["part"] and b["role"] not in ("tone", "feature"):
                continue
            bx0, by0, bx1, by1 = b["box"]
            if bx1 <= x0 or bx0 >= x1 or by1 <= y0 or by0 >= y1:
                continue
            m[by0:by1, bx0:bx1] |= b["mask"][by0:by1, bx0:bx1]
        out.append(m)
    return out


# ------------------------------------------------------------------ svg
def wrap_svg(inner: str, size, *, defs: str = "", background: str | None = None) -> str:
    w, h = size
    d = f"<defs>{defs}</defs>" if defs and not defs.lstrip().startswith("<defs") else defs
    bg = f'<rect x="0" y="0" width="{w}" height="{h}" fill="{background}"/>' if background else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'{d}{bg}{inner}</svg>')


def render_svg(svg_text, size, dest, *, background) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    svg_to_png(svg_text, dest, int(size[0]), int(size[1]), background)
    im = Image.open(dest)
    if im.size != tuple(size):                      # never hand back a different size
        im.crop((0, 0, size[0], size[1])).save(dest)
    return dest


# ------------------------------------------------------------------ measuring
def _rgb(p) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.int16)


def diff_stats(a_png, b_png, *, mask=None) -> dict:
    a, b = _rgb(a_png), _rgb(b_png)
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    d = np.abs(a[:h, :w] - b[:h, :w])
    if mask is not None:
        m = np.asarray(mask, bool)[:h, :w]
        d = d[m]
    else:
        d = d.reshape(-1, 3)
    if len(d) == 0:
        return {"mean": 0.0, "changed": 0.0}
    return {"mean": float(d.mean() / 255.0), "changed": float((d.max(axis=1) > 24).mean())}


def edge_wobble(png, box) -> float:
    """Mean absolute second difference (radians) of the edge direction between neighbouring strong-edge pixels in the
    box (Sobel on a lightly blurred grey image; direction folded to 0..pi, differences wrapped, taken per pixel against
    its 4 neighbours): ~0 on a smooth circle, larger on lumpy or jagged outlines. Scale-free but resolution-bound."""
    from PIL import ImageFilter
    x0, y0, x1, y1 = box
    g = Image.open(png).convert("L").crop(box).filter(ImageFilter.GaussianBlur(1.2))
    a = np.asarray(g, dtype=np.float64)
    gx = np.zeros_like(a); gy = np.zeros_like(a)
    gx[:, 1:-1] = (a[:, 2:] - a[:, :-2]) / 2
    gy[1:-1, :] = (a[2:, :] - a[:-2, :]) / 2
    mag = np.hypot(gx, gy)
    strong = mag > max(8.0, 0.35 * mag.max()) if mag.max() > 0 else mag > 1
    theta = np.mod(np.arctan2(gy, gx), np.pi)
    vals = []
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        h, w = a.shape
        ys, xs = slice(max(0, -dy), h - max(0, dy)), slice(max(0, -dx), w - max(0, dx))
        ys2, xs2 = slice(max(0, dy), h - max(0, -dy) if dy < 0 else h), slice(max(0, dx), w - max(0, -dx) if dx < 0 else w)
        s1, s2 = strong[ys, xs], strong[ys2, xs2]
        t1, t2 = theta[ys, xs], theta[ys2, xs2]
        n = min(s1.shape[0], s2.shape[0]), min(s1.shape[1], s2.shape[1])
        s1, s2, t1, t2 = (v[:n[0], :n[1]] for v in (s1, s2, t1, t2))
        both = s1 & s2
        dd = np.abs(t1 - t2)[both]
        vals.append(np.minimum(dd, np.pi - dd))
    v = np.concatenate(vals) if vals else np.zeros(1)
    return float(v.mean()) if len(v) else 0.0


# ------------------------------------------------------------------ sheet
def _font(size: int):
    for name in ("Poppins-ExtraBold.ttf", "BricolageGrotesque.ttf"):
        try:
            return ImageFont.truetype(str(ROOT / "assets/fonts" / name), size)
        except OSError:
            pass
    return ImageFont.load_default()


def compare_sheet(crop_png, columns, zooms, dest, *, zoom=3, full_height=900) -> Path:
    """Row 0: the whole figure per column at full_height, zoom boxes numbered on the first. Then one row per zoom box:
    that box cut from every column, enlarged `zoom` times (LANCZOS). Dark neutral background, labelled cells."""
    bg, pad, lab_h = (34, 34, 36), 14, 34
    imgs = [Image.open(p).convert("RGB") for _, p in columns]
    labels = [l for l, _ in columns]
    W, H = imgs[0].size
    full_w = round(W * full_height / H)
    zbox_w = [b[2] - b[0] for _, b in zooms]
    ncol = len(imgs)
    # lower zoom so the widest row stays under 7000 px
    widest = lambda z: max([ncol * full_w] + [ncol * w * z for w in zbox_w]) + (ncol + 1) * pad  # noqa: E731
    z = float(zoom)
    while z > 0.25 and widest(z) > 7000:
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


if __name__ == "__main__":
    s = load_subject(sys.argv[1])
    ov = over_masks(s)
    for sh, o in zip(s["shapes"], ov):
        share = float((sh["mask"] & o).sum() / sh["area"]) if sh["area"] else 0.0
        print(sh["i"], sh["part"], sh["role"], sh["fill"], sh["area"], sh["box"], f"{share:.2f}")
