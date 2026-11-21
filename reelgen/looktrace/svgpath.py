"""SVG path data as numbers: parse, measure, move, rasterise and write back.

Traced drawings are adapted by moving the tracer's own points, never by writing new outlines, so everything here works
on control points. A **sub-path** is a float array of shape (1 + 3n, 2): its start point followed by n cubic Béziers
(handle, handle, end). Lines and quadratic curves are stored as the equivalent cubics. Every sub-path is treated as
closed: tracers only emit filled shapes. A **shape** is a dict with "subs" (list of sub-paths) and usually "fill" and
"d"; functions that take a shape also accept one that carries only "d".

    shapes = read_shapes(svg_text)
    wider = move(shapes[0], about(cx, cy, sx=1.2))
    mask = raster(wider, (w, h))
    text = to_d(wider["subs"])

Commands understood: M L H V C S Q T Z in both cases. Elliptical arcs (A) raise ValueError: no tracer writes them.
"""
from __future__ import annotations

import math
import re
from typing import Callable, Sequence

import numpy as np

_TOKEN = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])|([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)")
_PATH_TAG = re.compile(r"<path\b([^>]*?)/?>", re.S)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')
_TRANSLATE = re.compile(r"translate\(\s*([-+.\deE]+)[\s,]*([-+.\deE]+)?\s*\)")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "Z": 0}

PointFn = Callable[[np.ndarray], np.ndarray]


# ------------------------------------------------------------------ read
def parse_d(d: str) -> list[np.ndarray]:
    """The sub-paths of a path's `d`, in absolute coordinates. Sub-paths without a segment are dropped."""
    subs: list[list[tuple[float, float]]] = []
    cur = start = (0.0, 0.0)
    prev_handle: tuple[float, float] | None = None       # last cubic handle (for S) or quadratic control (for T)
    prev_kind = ""
    cmd = ""
    nums: list[float] = []

    def line_to(p: tuple[float, float]) -> None:
        a = cur
        subs[-1].extend([(a[0] + (p[0] - a[0]) / 3, a[1] + (p[1] - a[1]) / 3),
                         (a[0] + 2 * (p[0] - a[0]) / 3, a[1] + 2 * (p[1] - a[1]) / 3), p])

    def run() -> None:
        nonlocal cur, start, prev_handle, prev_kind, nums
        if not cmd:
            nums = []
            return
        up = cmd.upper()
        rel = cmd != up
        n = _ARGS[up]
        if n == 0 or len(nums) < n:
            nums = []
            return
        first = True
        for i in range(0, len(nums) - n + 1, n):
            a = nums[i:i + n]
            ox, oy = cur if rel else (0.0, 0.0)
            if up == "M":
                p = (a[0] + ox, a[1] + oy)
                if first:
                    subs.append([p])
                    start = p
                else:                                     # further pairs after a moveto are linetos
                    line_to(p)
                cur = p
                prev_kind = "M"
            elif up in ("L", "H", "V"):
                if up == "L":
                    p = (a[0] + ox, a[1] + oy)
                elif up == "H":
                    p = (a[0] + ox, cur[1])
                else:
                    p = (cur[0], a[0] + oy)
                line_to(p)
                cur = p
                prev_kind = "L"
            elif up in ("C", "S"):
                if up == "C":
                    c1 = (a[0] + ox, a[1] + oy)
                    c2 = (a[2] + ox, a[3] + oy)
                    p = (a[4] + ox, a[5] + oy)
                else:
                    c1 = (2 * cur[0] - prev_handle[0], 2 * cur[1] - prev_handle[1]) if prev_kind == "C" and prev_handle else cur
                    c2 = (a[0] + ox, a[1] + oy)
                    p = (a[2] + ox, a[3] + oy)
                subs[-1].extend([c1, c2, p])
                cur, prev_handle, prev_kind = p, c2, "C"
            else:                                         # Q, T
                if up == "Q":
                    q = (a[0] + ox, a[1] + oy)
                    p = (a[2] + ox, a[3] + oy)
                else:
                    q = (2 * cur[0] - prev_handle[0], 2 * cur[1] - prev_handle[1]) if prev_kind == "Q" and prev_handle else cur
                    p = (a[0] + ox, a[1] + oy)
                subs[-1].extend([(cur[0] + 2 * (q[0] - cur[0]) / 3, cur[1] + 2 * (q[1] - cur[1]) / 3),
                                 (p[0] + 2 * (q[0] - p[0]) / 3, p[1] + 2 * (q[1] - p[1]) / 3), p])
                cur, prev_handle, prev_kind = p, q, "Q"
            first = False
        nums = []

    for m in _TOKEN.finditer(d or ""):
        letter = m.group(1)
        if letter is None:
            nums.append(float(m.group(2)))
            continue
        run()
        if letter in "Aa":
            raise ValueError("elliptical arcs (A) are not supported")
        if letter in "Zz":
            cur = start
            prev_kind = "Z"
            cmd = ""
            continue
        cmd = letter
        if not subs and letter not in "Mm":
            subs.append([cur])
    run()
    return [np.array(s, dtype=np.float64) for s in subs if len(s) >= 4]


def read_shapes(svg_text: str) -> list[dict]:
    """Every `<path>` of an SVG text, in document order: {"d", "fill", "subs"} plus "id" when the tag has one.
    A `transform="translate(x, y)"` on the tag (older vtracer versions write one per path) is applied to the points;
    "d" is rewritten to match in that case. `fill` is upper-cased when it is a hex colour."""
    out = []
    for tag in _PATH_TAG.findall(svg_text):
        attrs = dict(_ATTR.findall(tag))
        if "d" not in attrs:
            continue
        subs = parse_d(attrs["d"])
        d = attrs["d"]
        t = _TRANSLATE.search(attrs.get("transform", ""))
        if t:
            shift = np.array([float(t.group(1)), float(t.group(2) or 0.0)])
            subs = [s + shift for s in subs]
            d = to_d(subs, 2)
        fill = attrs.get("fill", "#000000")
        shape = {"d": d, "fill": fill.upper() if fill.startswith("#") else fill, "subs": subs}
        if "id" in attrs:
            shape["id"] = attrs["id"]
        out.append(shape)
    return out


def _subs(shape: dict) -> list[np.ndarray]:
    return shape["subs"] if "subs" in shape else parse_d(shape.get("d", ""))


# ------------------------------------------------------------------ write
def _num(v: float, precision: int) -> str:
    s = f"{v:.{precision}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def to_d(subs: Sequence[np.ndarray], precision: int = 1) -> str:
    """Path data for the sub-paths: absolute M / C / Z, numbers rounded to `precision` decimals."""
    out = []
    for s in subs:
        if len(s) < 4:
            continue
        out.append(f"M{_num(s[0, 0], precision)},{_num(s[0, 1], precision)}")
        for i in range(1, len(s) - 2, 3):
            out.append("C" + " ".join(f"{_num(x, precision)},{_num(y, precision)}" for x, y in s[i:i + 3]))
        out.append("Z")
    return "".join(out)


def path_tag(shape: dict, precision: int = 1, extra: str = "") -> str:
    """`<path d fill/>` for a shape; `extra` is appended inside the tag (start it with a space)."""
    return f'<path d="{to_d(_subs(shape), precision)}" fill="{shape.get("fill", "#000000")}"{extra}/>'


# ------------------------------------------------------------------ measure
def flatten(sub: np.ndarray, steps: int = 4) -> np.ndarray:
    """Polygon points along a sub-path: every cubic sampled `steps` times from its start. The last end point is
    added when the sub-path does not already return to its start, so the polygon closes with a straight edge."""
    if len(sub) < 4:
        return np.asarray(sub, dtype=np.float64).reshape(-1, 2)
    p0 = sub[0:-3:3]
    c1, c2, p1 = sub[1::3], sub[2::3], sub[3::3]
    t = (np.arange(steps) / steps)[:, None, None]
    pts = ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * c1 + 3 * (1 - t) * t ** 2 * c2 + t ** 3 * p1
    pts = pts.transpose(1, 0, 2).reshape(-1, 2)
    if not np.allclose(sub[-1], sub[0], atol=1e-9):
        pts = np.vstack([pts, sub[-1][None, :]])
    return pts


def points(shape: dict) -> int:
    """How many control points (anchors and handles) a shape has."""
    return int(sum(len(s) for s in _subs(shape)))


def measure(shape: dict) -> dict:
    """{"bbox": (x0, y0, x1, y1), "area", "centre": (x, y), "points"}. Area and centre follow the non-zero fill
    rule as tracers use it: a sub-path wound the other way is a hole and subtracts. An empty shape measures zero."""
    area = cx = cy = 0.0
    xs: list[float] = []
    ys: list[float] = []
    for s in _subs(shape):
        p = flatten(s, 16)                                # 4 steps would read a circle 2.5 % small
        x, y = p[:, 0], p[:, 1]
        xn, yn = np.roll(x, -1), np.roll(y, -1)
        cross = x * yn - xn * y
        area += float(cross.sum()) / 2
        cx += float(((x + xn) * cross).sum()) / 6
        cy += float(((y + yn) * cross).sum()) / 6
        xs += [float(x.min()), float(x.max())]
        ys += [float(y.min()), float(y.max())]
    if not xs:
        return {"bbox": (0.0, 0.0, 0.0, 0.0), "area": 0.0, "centre": (0.0, 0.0), "points": 0}
    bbox = (min(xs), min(ys), max(xs), max(ys))
    centre = (cx / area, cy / area) if abs(area) > 1e-6 else ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    return {"bbox": bbox, "area": abs(area), "centre": centre, "points": points(shape)}


# ------------------------------------------------------------------ move
def move(shape: dict, fn: PointFn) -> dict:
    """A copy of the shape with every control point passed through `fn` ((n, 2) array in, (n, 2) array out).
    "d" is rewritten when the shape had one."""
    subs = [np.asarray(fn(s.copy()), dtype=np.float64) for s in _subs(shape)]
    out = {**shape, "subs": subs}
    if "d" in shape:
        out["d"] = to_d(subs, 2)
    return out


def affine(a: float = 1, b: float = 0, c: float = 0, d: float = 1, e: float = 0, f: float = 0) -> PointFn:
    """x' = a x + c y + e,  y' = b x + d y + f  (the order of SVG's matrix(a b c d e f))."""
    def fn(p: np.ndarray) -> np.ndarray:
        return np.stack([a * p[:, 0] + c * p[:, 1] + e, b * p[:, 0] + d * p[:, 1] + f], axis=1)
    return fn


def about(cx: float, cy: float, sx: float = 1, sy: float = 1, deg: float = 0, dx: float = 0, dy: float = 0) -> PointFn:
    """Scale by (sx, sy) and then rotate by `deg` (clockwise on screen) about (cx, cy), then shift by (dx, dy)."""
    co, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))

    def fn(p: np.ndarray) -> np.ndarray:
        x, y = (p[:, 0] - cx) * sx, (p[:, 1] - cy) * sy
        return np.stack([cx + co * x - si * y + dx, cy + si * x + co * y + dy], axis=1)
    return fn


def chain(*fns: PointFn) -> PointFn:
    """Apply point functions one after the other."""
    def fn(p: np.ndarray) -> np.ndarray:
        for f in fns:
            p = f(p)
        return p
    return fn


# ------------------------------------------------------------------ raster
def raster(shape: dict, size: tuple[int, int], scale: float = 1.0, steps: int = 6) -> np.ndarray:
    """Boolean array (h, w) of the pixels the shape covers; `size` = (w, h), coordinates multiplied by `scale` first.
    Sub-paths combine by even-odd, which equals the tracer's non-zero result for outlines with holes."""
    from PIL import Image, ImageChops, ImageDraw
    out = Image.new("1", size, 0)
    for s in _subs(shape):
        pts = flatten(s, steps) * scale
        if len(pts) < 3:
            continue
        m = Image.new("1", size, 0)
        ImageDraw.Draw(m).polygon([(float(x), float(y)) for x, y in pts], fill=1)
        out = ImageChops.logical_xor(out, m)
    return np.asarray(out, dtype=bool)


# ------------------------------------------------------------------ colours
def hex_rgb(h: str) -> tuple[int, int, int]:
    """"#RRGGBB" or "#RGB" -> (r, g, b)."""
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(c) -> str:
    """(r, g, b) numbers -> "#RRGGBB", rounded and clamped to 0-255."""
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, round(float(v))))) for v in list(c)[:3])
