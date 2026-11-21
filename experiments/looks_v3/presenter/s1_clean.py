"""Step 1: a clean presenter without the phone app's icons over him.

The three screenshots are three FRAMES of an animated presenter (head, eyes and mouth move) under the same static app
interface. So: interface = pixels that are white in all three frames (the art's whites move, the icons do not);
repair = align the head of frames 2 and 3 to frame 1 and copy what the icons hide in frame 1 from a frame where that
spot is visible; whatever is hidden in every frame (and everything on the body, which flexes and does not align) is
copied from the nearest visible pixel a whole number of dot-grid periods (6 px) away.

    .venv/bin/python experiments/looks_v3/presenter/s1_clean.py
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
INPUTS = HERE.parent / "inputs"
WORK = HERE / "work"
BOX = (600, 1600, 1170, 2277)          # presenter with margin, in screenshot pixels; 2277 = last row of the video
HEAD = (120, 40, 500, 432)             # in crop pixels: everything that moves with the head (and its shadow)
BODY = (40, 432, 570, 677)


def load(i: int) -> Image.Image:
    return Image.open(INPUTS / f"paper_editorial_{i}.png").convert("RGB").crop(BOX)


def ui_mask(frames: list[np.ndarray]) -> np.ndarray:
    """True where the app interface sits: white in all three frames, grown to cover the soft edge and shadow."""
    white = np.minimum.reduce([f.min(axis=2) for f in frames]) > 240
    # the grey "..." after the caption and the Follow button's thin translucent border are not white: add by hand
    extra = np.zeros_like(white)
    extra[590:606, 200:240] = True                      # "..."
    m = Image.fromarray(((white | extra) * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MaxFilter(13))             # 6 px: antialias + drop shadow
    out = np.asarray(m) > 0
    out[440:520, 0:100] = True                          # Follow button with its border
    return out


def warp(im: Image.Image, angle: float, scale: float, tx: float, ty: float, centre, resample=Image.BICUBIC) -> Image.Image:
    """Rotate by `angle` degrees and scale about `centre`, then shift by (tx, ty). Output has the input's size."""
    cx, cy = centre
    a = math.radians(angle)
    ca, sa = math.cos(a) / scale, math.sin(a) / scale
    # inverse map: src = R^-1 (dst - centre - t) / scale + centre
    return im.transform(im.size, Image.AFFINE,
                        (ca, sa, cx - ca * (cx + tx) - sa * (cy + ty), -sa, ca, cy + sa * (cx + tx) - ca * (cy + ty)),
                        resample=resample)


def align(ref: Image.Image, mov: Image.Image, mask: np.ndarray, box, rotate: bool) -> tuple[tuple, float]:
    """Similarity transform that lays `mov` over `ref` inside `box`, by coarse-to-fine search on the masked mean
    absolute difference. Returns ((angle, scale, tx, ty), cost)."""
    x0, y0, x1, y1 = box
    centre = ((x0 + x1) / 2, (y0 + y1) / 2)
    keep_full = ~mask
    best = (0.0, 1.0, 0.0, 0.0)
    best_cost = 1e9
    plans = [   # (downscale, angle half-range, angle step, scale half-range, scale step, shift half-range, shift step)
        (4, 14 if rotate else 0, 2, 0.04 if rotate else 0, 0.02, 32, 4),
        (2, 2 if rotate else 0, 0.5, 0.02 if rotate else 0, 0.01, 6, 2),
        (1, 0.5 if rotate else 0, 0.25, 0.01 if rotate else 0, 0.005, 2, 1),
        (1, 0.25 if rotate else 0, 0.125, 0.004 if rotate else 0, 0.002, 1, 0.5),
    ]
    mask_im = Image.fromarray((mask * 255).astype(np.uint8))
    for f, ar, astep, sr, sstep, tr, tstep in plans:
        size = (ref.width // f, ref.height // f)
        r = np.asarray(ref.resize(size, Image.BOX), dtype=np.float32)
        m_small = mov.resize(size, Image.BOX)
        k_ref = np.asarray(Image.fromarray((keep_full * 255).astype(np.uint8)).resize(size, Image.BOX)) > 250
        mk_small = mask_im.resize(size, Image.BOX)
        bx = (x0 // f, y0 // f, x1 // f, y1 // f)
        c = (centre[0] / f, centre[1] / f)
        a0, s0, tx0, ty0 = best
        angles = np.arange(a0 - ar, a0 + ar + 1e-6, astep) if ar else [a0]
        scales = np.arange(s0 - sr, s0 + sr + 1e-6, sstep) if sr else [s0]
        shifts_x = np.arange(tx0 - tr, tx0 + tr + 1e-6, tstep)
        shifts_y = np.arange(ty0 - tr, ty0 + tr + 1e-6, tstep)
        rr = r[bx[1]:bx[3], bx[0]:bx[2]]
        kr = k_ref[bx[1]:bx[3], bx[0]:bx[2]]
        best_cost = 1e9
        for a in angles:
            for s in scales:
                for tx in shifts_x:
                    for ty in shifts_y:
                        w = np.asarray(warp(m_small, a, s, tx / f, ty / f, c, Image.BILINEAR), dtype=np.float32)
                        wm = np.asarray(warp(mk_small, a, s, tx / f, ty / f, c, Image.BILINEAR)) < 10
                        k = kr & wm[bx[1]:bx[3], bx[0]:bx[2]]
                        if k.sum() < 0.5 * kr.size:
                            continue
                        cost = float(np.abs(rr - w[bx[1]:bx[3], bx[0]:bx[2]]).sum(axis=2)[k].mean())
                        if cost < best_cost:
                            best_cost, best = cost, (float(a), float(s), float(tx), float(ty))
    return best, best_cost


def grid_copy_fill(img: np.ndarray, hole: np.ndarray, period: int = 6, reach: int = 16) -> np.ndarray:
    """Fill `hole` by copying, for each pixel, the nearest known pixel a whole number of dot-grid periods away
    (up, down, left, right). The paper's dot grid and the halftone shadow both repeat every 6 px, so the texture
    survives; flat colour and near-vertical or near-horizontal edges survive too."""
    out = img.copy()
    todo = hole.copy()
    h, w = hole.shape
    ys, xs = np.mgrid[0:h, 0:w]
    for k in range(1, reach + 1):
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sy, sx = ys + dy * k * period, xs + dx * k * period
            ok = todo & (sy >= 0) & (sy < h) & (sx >= 0) & (sx < w)
            ok[ok] = ~hole[sy[ok], sx[ok]]
            out[ok] = img[sy[ok], sx[ok]]
            todo &= ~ok
    if todo.any():                                     # anything further than `reach` periods from known pixels
        out[todo] = np.median(img[~hole], axis=0)
    return out


def main() -> None:
    t0 = time.time()
    WORK.mkdir(exist_ok=True)
    ims = [load(i) for i in (1, 2, 3)]
    frames = [np.asarray(im) for im in ims]
    mask = ui_mask(frames)
    Image.fromarray((mask * 255).astype(np.uint8)).save(HERE / "presenter_ui_mask.png")

    base = frames[0].copy()
    hole = mask.copy()
    report = {"crop_box_in_screenshot": BOX, "ui_pixels": int(mask.sum()), "ui_share": round(float(mask.mean()), 4)}
    filled_from = np.zeros(mask.shape, dtype=np.uint8)       # 0 none, 2 / 3 = frame, 9 = neighbours
    # the body flexes between frames (shoulders move) and does not align rigidly: only the head is filled from frames
    for name, box, rotate in (("head", HEAD, True),):
        x0, y0, x1, y1 = box
        region = np.zeros_like(mask)
        region[y0:y1, x0:x1] = True
        for idx in (2, 1):                                   # frame 3 first (closer pose), then frame 2
            (a, s, tx, ty), cost = align(ims[0], ims[idx], mask, box, rotate)
            centre = ((x0 + x1) / 2, (y0 + y1) / 2)
            w = np.asarray(warp(ims[idx], a, s, tx, ty, centre))
            wm = np.asarray(warp(Image.fromarray((mask * 255).astype(np.uint8)), a, s, tx, ty, centre, Image.BILINEAR)) > 5
            take = hole & region & ~wm
            base[take] = w[take]
            filled_from[take] = idx + 1
            hole &= ~take
            report[f"{name}_frame{idx + 1}"] = {"angle": round(a, 3), "scale": round(s, 4), "tx": tx, "ty": ty,
                                               "mean_abs_diff": round(cost, 2), "pixels_taken": int(take.sum())}
            Image.fromarray(w).save(WORK / f"aligned_{name}_{idx + 1}.png")
    report["left_for_neighbour_fill"] = int(hole.sum())
    out = grid_copy_fill(base, hole)
    # two spots where a filled edge came out blocky (brim tip under "1,960", jacket edge under the caption): a 5 px
    # median over the filled pixels only
    med = np.asarray(Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5)))
    for bx0, by0, bx1, by1 in ((425, 212, 472, 256), (60, 500, 112, 604)):
        sel = np.zeros_like(mask)
        sel[by0:by1, bx0:bx1] = True
        sel &= mask
        out[sel] = med[sel]
    filled_from[hole] = 9
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(HERE / "presenter_clean.png")
    Image.fromarray(frames[0]).save(WORK / "presenter_frame1.png")
    vis = np.zeros(mask.shape + (3,), dtype=np.uint8)
    vis[filled_from == 3] = (60, 200, 90)
    vis[filled_from == 2] = (60, 120, 230)
    vis[filled_from == 9] = (230, 70, 60)
    Image.fromarray(vis).save(WORK / "fill_sources.png")     # green = frame 3, blue = frame 2, red = neighbours
    report["seconds"] = round(time.time() - t0, 1)
    (WORK / "s1_report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
