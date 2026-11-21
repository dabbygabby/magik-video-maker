"""Finishing layers, simulated with numpy. Each one has a plain HTML/CSS equivalent (named in the docstrings), so the
page can do them on top of the flat polygons without any image model or 3D engine."""
from __future__ import annotations

import numpy as np

from render import LAYERS, hex_rgb, sky_image


def _box(a, w, axis):
    if w <= 1:
        return a
    pad = w // 2
    ap = np.pad(a, [(pad + 1, w - 1 - pad) if i == axis else (0, 0) for i in range(a.ndim)], mode="edge")
    c = np.cumsum(ap, axis=axis)
    n = a.shape[axis]
    return (np.take(c, np.arange(w, w + n), axis=axis) - np.take(c, np.arange(0, n), axis=axis)) / w


def blur(a, sigma):
    """Gaussian blur (three box passes). CSS: filter: blur(<sigma>px)."""
    if sigma <= 0:
        return a
    w = max(1, int(round(np.sqrt(4 * sigma * sigma + 1))))
    for _ in range(3):
        a = _box(_box(a, w, 0), w, 1)
    return a


def screen(img, add):
    """CSS: mix-blend-mode: screen."""
    return 1 - (1 - img) * (1 - np.clip(add, 0, 1))


def radial(W, H, x, y, radius):
    yy, xx = np.mgrid[0:H, 0:W]
    return np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (radius * radius)))


def snow(img, seed, warm_xy=None):
    """Falling snow: many small sharp flakes, some soft ones, a few big bokeh discs (seeded).
    CSS: absolutely placed <div>s with border-radius: 50%, opacity and filter: blur(); GSAP moves them down."""
    H, W = img.shape[:2]
    rng = np.random.default_rng(seed)
    cool, warm = hex_rgb("#e9edff"), hex_rgb("#ffd2a0")
    flakes = []
    #        count  r_min r_max  soft  alpha
    for count, r0, r1, soft, alpha in [(95, 1.6, 3.8, 1.0, 0.85), (30, 3.8, 7.0, 2.4, 0.62), (10, 10.0, 19.0, 6.5, 0.40)]:
        for _ in range(count):
            x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(r0, r1)
            a = alpha * rng.uniform(0.55, 1.0)
            flakes.append((x, y, r, soft, a))
            m = int(r + 3 * soft) + 2
            x0, x1, y0, y1 = max(0, int(x) - m), min(W, int(x) + m + 1), max(0, int(y) - m), min(H, int(y) + m + 1)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            d = np.sqrt((xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2)
            cov = np.clip((r - d) / (2 * soft) + 0.5, 0, 1)
            cov = cov * cov * (3 - 2 * cov) * a
            k = 0.0
            if warm_xy is not None:
                k = float(np.exp(-(((x - warm_xy[0]) ** 2 + (y - warm_xy[1]) ** 2) / 520.0 ** 2)))
            tint = cool + (warm - cool) * k
            img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - cov[:, :, None]) + tint * cov[:, :, None]
    return img, flakes


def vignette(img, strength=0.55):
    """CSS: a full-frame div with radial-gradient(transparent 45%, rgba(2, 4, 16, .55))."""
    H, W = img.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / np.sqrt(2)
    t = np.clip((d - 0.42) / 0.55, 0, 1)
    t = t * t * (3 - 2 * t)
    return img * (1 - strength * t[:, :, None]) + hex_rgb("#02040f") * (strength * t[:, :, None]) * 0.25


def grade(img, contrast=1.02, saturate=1.10):
    """CSS: filter: contrast(1.02) saturate(1.1) on the whole stage."""
    img = (img - 0.5) * contrast + 0.5
    grey = (img * np.array([0.2126, 0.7152, 0.0722])).sum(axis=2, keepdims=True)
    return np.clip(grey + (img - grey) * saturate, 0, 1)


def finish(scene, out, seed=11, far_blur=6.0, front_blur=7.0, do_snow=True, do_vignette=True, do_glow=True):
    """Sky -> far layer (blurred) -> subject layer (sharp) -> front layer (blurred) -> glow -> light washes -> snow
    -> vignette. Returns (H, W, 3) 0..1."""
    cam = scene.camera
    W, H = cam.width, cam.height
    sig = {"far": far_blur, "mid": 0.0, "front": front_blur}
    img = sky_image(scene)
    glow = np.zeros((H, W, 3))
    for layer in LAYERS:
        la = blur(out["layers"][layer], sig[layer])
        img = la[:, :, :3] + img * (1 - la[:, :, 3:4])
        g = blur(out["glow"][layer], sig[layer])
        glow = g + glow * (1 - la[:, :, 3:4]) if layer != "far" else g
        if layer == "far":                      # the moon's halo sits behind the subject
            for pos, col, radius, strength in scene.fx.get("halos", []):
                x, y, z = cam.project(np.asarray(pos, dtype=np.float64))
                img = screen(img, radial(W, H, x, y, radius)[:, :, None] * np.asarray(col) * strength)
    if do_glow:
        # CSS: a copy of the glowing polygons with filter: blur(16px) / blur(48px) and mix-blend-mode: screen
        img = screen(img, blur(glow, 16) * 0.55 + blur(glow, 48) * 0.60)
        # CSS: radial-gradient discs at the lights' screen positions, mix-blend-mode: screen
        for pos, col, radius, strength in scene.fx.get("washes", []):
            x, y, z = cam.project(np.asarray(pos, dtype=np.float64))
            img = screen(img, radial(W, H, x, y, radius)[:, :, None] * np.asarray(col) * strength)
    if do_snow:
        fire = scene.fx.get("fire")
        warm = None
        if fire is not None:
            x, y, z = cam.project(np.asarray(fire, dtype=np.float64))
            warm = (float(x), float(y))
        img, _ = snow(img, seed, warm)
    if do_vignette:
        img = vignette(img)
    return grade(np.clip(img, 0, 1))
