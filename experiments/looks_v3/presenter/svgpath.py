"""A tiny path toolkit for vtracer's output (commands M m C c Z only): parse to absolute cubic Béziers, measure,
move points, write back. No dependencies beyond numpy.

A Shape is {"subs": [np.ndarray (1+3n, 2)], "fill": "#RRGGBB"}; each sub-path is its start point followed by n cubic
segments (c1, c2, end), always closed.
"""
from __future__ import annotations

import re
from typing import Callable

import numpy as np

_TOK = re.compile(r"([MmCcZzLl])|([-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?)")
_PATH = re.compile(r'<path d="([^"]*)" fill="(#[0-9A-Fa-f]{6})"\s*/>')


def parse_d(d: str) -> list[np.ndarray]:
    subs: list[list[tuple[float, float]]] = []
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    cmd = None
    nums: list[float] = []

    def flush() -> None:
        nonlocal cur, start, nums
        if cmd in ("M", "m"):
            for i in range(0, len(nums) - 1, 2):
                x, y = nums[i], nums[i + 1]
                if cmd == "m":
                    x, y = cur[0] + x, cur[1] + y
                cur = start = (x, y)
                subs.append([cur])
        elif cmd in ("C", "c"):
            for i in range(0, len(nums) - 5, 6):
                p = nums[i:i + 6]
                if cmd == "c":
                    p = [p[0] + cur[0], p[1] + cur[1], p[2] + cur[0], p[3] + cur[1], p[4] + cur[0], p[5] + cur[1]]
                subs[-1] += [(p[0], p[1]), (p[2], p[3]), (p[4], p[5])]
                cur = (p[4], p[5])
        elif cmd in ("L", "l"):
            for i in range(0, len(nums) - 1, 2):
                x, y = nums[i], nums[i + 1]
                if cmd == "l":
                    x, y = cur[0] + x, cur[1] + y
                a = cur
                subs[-1] += [(a[0] + (x - a[0]) / 3, a[1] + (y - a[1]) / 3), (a[0] + 2 * (x - a[0]) / 3, a[1] + 2 * (y - a[1]) / 3), (x, y)]
                cur = (x, y)
        nums = []

    for m in _TOK.finditer(d):
        if m.group(1):
            flush()
            cmd = m.group(1)
            if cmd in ("Z", "z"):
                cur = start
                cmd = None
        else:
            nums.append(float(m.group(2)))
    flush()
    return [np.array(s, dtype=np.float64) for s in subs if len(s) >= 4]


def read_shapes(svg_text: str) -> list[dict]:
    return [{"subs": parse_d(d), "fill": fill.upper()} for d, fill in _PATH.findall(svg_text)]


def to_d(subs: list[np.ndarray], precision: int = 1) -> str:
    def f(v: float) -> str:
        s = f"{v:.{precision}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s if s not in ("-0", "") else "0"

    out = []
    for s in subs:
        out.append(f"M{f(s[0, 0])},{f(s[0, 1])}")
        for i in range(1, len(s) - 2, 3):
            out.append("C" + " ".join(f"{f(x)},{f(y)}" for x, y in s[i:i + 3]))
        out.append("Z")
    return "".join(out)


def flatten(sub: np.ndarray, steps: int = 4) -> np.ndarray:
    """Polygon points along a sub-path (each cubic sampled `steps` times)."""
    p0 = sub[0:-3:3]
    c1, c2, p1 = sub[1::3], sub[2::3], sub[3::3]
    ts = (np.arange(steps) / steps)[:, None, None]
    pts = ((1 - ts) ** 3) * p0 + 3 * ((1 - ts) ** 2) * ts * c1 + 3 * (1 - ts) * ts ** 2 * c2 + ts ** 3 * p1
    return pts.transpose(1, 0, 2).reshape(-1, 2)


def measure(shape: dict) -> dict:
    """bbox, signed-area-weighted centre and area of a shape (holes subtract)."""
    area = 0.0
    cx = cy = 0.0
    xs, ys = [], []
    for s in shape["subs"]:
        p = flatten(s)
        x, y = p[:, 0], p[:, 1]
        xn, yn = np.roll(x, -1), np.roll(y, -1)
        cross = x * yn - xn * y
        a = cross.sum() / 2
        area += a
        cx += ((x + xn) * cross).sum() / 6
        cy += ((y + yn) * cross).sum() / 6
        xs += [x.min(), x.max()]
        ys += [y.min(), y.max()]
    box = (min(xs), min(ys), max(xs), max(ys))
    if abs(area) < 1e-6:
        centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    else:
        centre = (cx / area, cy / area)
    return {"box": box, "centre": centre, "area": abs(area)}


def points(shape: dict) -> int:
    return sum(len(s) for s in shape["subs"])


def move(shape: dict, fn: Callable[[np.ndarray], np.ndarray]) -> dict:
    """A copy of `shape` with every point (anchors and handles) passed through fn((n,2) array) -> (n,2) array."""
    return {**shape, "subs": [fn(s.copy()) for s in shape["subs"]]}


def affine(a: float = 1, b: float = 0, c: float = 0, d: float = 1, e: float = 0, f: float = 0):
    """x' = a x + c y + e ; y' = b x + d y + f (the SVG matrix order)."""
    def fn(p: np.ndarray) -> np.ndarray:
        return np.stack([a * p[:, 0] + c * p[:, 1] + e, b * p[:, 0] + d * p[:, 1] + f], axis=1)
    return fn


def about(cx: float, cy: float, sx: float = 1, sy: float = 1, deg: float = 0, dx: float = 0, dy: float = 0):
    """Scale (sx, sy) then rotate `deg` about (cx, cy), then shift."""
    r = np.radians(deg)
    co, si = np.cos(r), np.sin(r)

    def fn(p: np.ndarray) -> np.ndarray:
        x, y = (p[:, 0] - cx) * sx, (p[:, 1] - cy) * sy
        return np.stack([cx + co * x - si * y + dx, cy + si * x + co * y + dy], axis=1)
    return fn


def path_tag(shape: dict, precision: int = 1, extra: str = "") -> str:
    return f'<path d="{to_d(shape["subs"], precision)}" fill="{shape["fill"]}"{extra}/>'


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(c) -> str:
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, round(v)))) for v in c)


def raster(shape: dict, size: tuple[int, int], scale: float = 1.0, steps: int = 6):
    """A PIL '1' mask of the shape (even-odd over its sub-paths), `size` = (w, h), coordinates multiplied by `scale`."""
    from PIL import Image, ImageChops, ImageDraw
    out = Image.new("1", size, 0)
    for s in shape["subs"]:
        m = Image.new("1", size, 0)
        ImageDraw.Draw(m).polygon([(float(x) * scale, float(y) * scale) for x, y in flatten(s, steps)], fill=1)
        out = ImageChops.logical_xor(out, m)
    return out
