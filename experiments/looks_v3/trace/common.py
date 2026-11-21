"""Shared bits for the trace experiment: paths, the two pictures, a cached + logged Jev call, an SVG path reader.

Everything is written next to this file. Run the steps from the repo root:

    .venv/bin/python experiments/looks_v3/trace/s1_ui.py
    .venv/bin/python experiments/looks_v3/trace/s2_trace.py
    .venv/bin/python experiments/looks_v3/trace/s3_parts.py
    .venv/bin/python experiments/looks_v3/trace/measure.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INPUTS = HERE.parent / "inputs"
CACHE = HERE / "jev_cache"
LOG = HERE / "jev_log.jsonl"
JEV_CAP = 58                      # hard stop: the experiment may spend about 60 requests

for p in (str(HERE.parent), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import jev  # noqa: E402
from render_svg import svg_to_png  # noqa: E402,F401

# art = (left, top, right, bottom) pixels of the picture that are the reel itself (the phone's comment bar is cut off)
PICS = {
    "lowpoly_scene_art": {"src": INPUTS / "lowpoly_scene_art.png", "art": (0, 0, 1170, 2280)},
    "paper_editorial_1": {"src": INPUTS / "paper_editorial_1.png", "art": (0, 0, 1170, 2276)},
}
FONT = ROOT / "assets" / "fonts" / "Poppins-ExtraBold.ttf"

# vtracer 1.0.0-alpha.4 settings. color_precision must stay 8: at the default 6 the dark low-poly scene collapses into
# one muddy background (mean error 11.5 % instead of 1.7 %). Detail is steered by filter_speckle (smallest patch kept,
# px) and layer_difference (colour step between stacked layers).
LEVELS = {
    "fine": dict(hierarchical="stacked", mode="spline", color_precision=8, filter_speckle=4, layer_difference=8),
    "medium": dict(hierarchical="stacked", mode="spline", color_precision=8, filter_speckle=8, layer_difference=24),
    "coarse": dict(hierarchical="stacked", mode="spline", color_precision=8, filter_speckle=16, layer_difference=48),
}
# extra runs for the numbers table only (same detail as medium unless said)
VARIANTS = {
    "vtracer_defaults": dict(),
    "medium_simplified": dict(LEVELS["medium"], simplify=1.0, path_precision=1),
    "medium_polygon": dict(LEVELS["medium"], mode="polygon"),
    "medium_cutout": dict(LEVELS["medium"], hierarchical="cutout"),
    "medium_24_colours": dict(LEVELS["medium"], max_colors=24),
}
# 3x zoom crops of the hardest areas: (left, top, right, bottom) in art pixels
ZOOMS = {
    "lowpoly_scene_art": {"face": (250, 900, 610, 1180), "moon_glow": (760, 580, 1120, 860),
                          "fire_sparks": (0, 1640, 360, 1920)},
    "paper_editorial_1": {"face": (760, 1800, 1080, 2060), "phone_glow": (540, 600, 900, 880),
                          "text_halftone": (660, 1340, 1020, 1580)},
}


def art_image(name: str):
    from PIL import Image
    pic = PICS[name]
    return Image.open(pic["src"]).convert("RGB").crop(pic["art"])


def font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def jev_requests_spent() -> int:
    if not LOG.is_file():
        return 0
    return sum(1 for line in LOG.read_text().splitlines() if line.strip())


def jev_ask(tag: str, image, questions: dict, note: str = "") -> dict:
    """One Jev request on one PIL image, cached on (image, questions). Returns
    {"answers": {...}, "latency_s", "usage", "image_size", "cached"} and appends real requests to jev_log.jsonl."""
    img = jev.IMG(image)
    key = hashlib.sha1((hashlib.sha1(img.data.encode()).hexdigest() + json.dumps(questions, sort_keys=True)).encode()).hexdigest()[:16]
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{tag}_{key}.json"
    if f.is_file():
        out = json.loads(f.read_text())
        out["cached"] = True
        return out
    if jev_requests_spent() >= JEV_CAP:
        raise RuntimeError(f"Jev budget reached ({JEV_CAP} requests): not sending '{tag}'")
    state = {"pic": img}
    if note:
        state["note"] = note
    t0 = time.time()
    raw = jev.ask(state, questions)
    dt = round(time.time() - t0, 2)
    out = {"tag": tag, "answers": raw.get("answers", {}), "latency_s": dt, "usage": raw.get("usage"),
           "image_size": list(img.size), "questions": len(questions),
           "raw_keys": sorted(k for k in raw if k != "answers")}
    f.write_text(json.dumps(out, indent=1))
    with LOG.open("a") as fh:
        fh.write(json.dumps({k: out[k] for k in ("tag", "latency_s", "usage", "image_size", "questions")}) + "\n")
    out["cached"] = False
    return out


# ---------------------------------------------------------------------------------------------- SVG paths (vtracer)
_PATH = re.compile(r'<path d="([^"]+)" fill="(#[0-9A-Fa-f]{6})"(?: [^>]*)?/>')
_TOK = re.compile(r"[MmLlHhVvCcSsQqZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "Z": 0}


def svg_paths(svg_text: str) -> list[tuple[str, str]]:
    """[(d, fill)] in document (stacking) order: first = bottom."""
    return _PATH.findall(svg_text)


def parse_d(d: str) -> list[list[dict]]:
    """A path's sub-paths as lists of segments, all absolute:
    {"k": "L" | "C", "p0": (x, y), "p3": (x, y), "c1": ..., "c2": ...} (c1/c2 only for C). The closing edge is added
    as an L when the sub-path does not end on its start."""
    toks = _TOK.findall(d)
    subs: list[list[dict]] = []
    cur: list[dict] = []
    x = y = sx = sy = 0.0
    last_c2 = None
    i, cmd = 0, None

    def close():
        nonlocal cur, x, y
        if cur:
            if abs(x - sx) > 1e-6 or abs(y - sy) > 1e-6:
                cur.append({"k": "L", "p0": (x, y), "p3": (sx, sy)})
            subs.append(cur)
        cur = []
        x, y = sx, sy

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                close()
                continue
        up = cmd.upper()
        n = _ARGS[up]
        a = [float(v) for v in toks[i:i + n]]
        i += n
        rel = cmd.islower()
        if up == "M":
            if cur:
                subs.append(cur)
                cur = []
            x, y = (x + a[0], y + a[1]) if rel else (a[0], a[1])
            sx, sy = x, y
            cmd = "l" if rel else "L"          # further pairs after M are line-tos
            last_c2 = None
            continue
        if up == "H":
            nx, ny = (x + a[0] if rel else a[0]), y
        elif up == "V":
            nx, ny = x, (y + a[0] if rel else a[0])
        elif up == "L":
            nx, ny = (x + a[0], y + a[1]) if rel else (a[0], a[1])
        if up in "HVL":
            cur.append({"k": "L", "p0": (x, y), "p3": (nx, ny)})
            last_c2 = None
        elif up == "C":
            ox, oy = (x, y) if rel else (0.0, 0.0)
            c1, c2, p3 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3]), (ox + a[4], oy + a[5])
            cur.append({"k": "C", "p0": (x, y), "c1": c1, "c2": c2, "p3": p3})
            last_c2, (nx, ny) = c2, p3
        elif up == "S":
            ox, oy = (x, y) if rel else (0.0, 0.0)
            c1 = (2 * x - last_c2[0], 2 * y - last_c2[1]) if last_c2 else (x, y)
            c2, p3 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3])
            cur.append({"k": "C", "p0": (x, y), "c1": c1, "c2": c2, "p3": p3})
            last_c2, (nx, ny) = c2, p3
        elif up == "Q":
            ox, oy = (x, y) if rel else (0.0, 0.0)
            q, p3 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3])
            c1 = (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y))
            c2 = (p3[0] + 2 / 3 * (q[0] - p3[0]), p3[1] + 2 / 3 * (q[1] - p3[1]))
            cur.append({"k": "C", "p0": (x, y), "c1": c1, "c2": c2, "p3": p3})
            last_c2, (nx, ny) = None, p3
        x, y = nx, ny
    if cur:
        subs.append(cur)
    return subs


def flatten(sub: list[dict], steps: int = 6) -> list[tuple[float, float]]:
    """A sub-path as a closed polygon (curves sampled `steps` times)."""
    pts = [sub[0]["p0"]]
    for s in sub:
        if s["k"] == "L":
            pts.append(s["p3"])
        else:
            p0, c1, c2, p3 = s["p0"], s["c1"], s["c2"], s["p3"]
            for j in range(1, steps + 1):
                t = j / steps
                u = 1 - t
                pts.append((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p3[0],
                            u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p3[1]))
    return pts


def poly_area_centroid(pts: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Signed area and centroid of a polygon (falls back to the mean point for degenerate ones)."""
    a = cx = cy = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    a *= 0.5
    if abs(a) < 1e-9:
        return 0.0, sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    return a, cx / (6 * a), cy / (6 * a)


def path_geometry(d: str) -> dict:
    """Outline (largest sub-path) polygon, total filled area (holes subtracted), centroid and bounding box."""
    subs = parse_d(d)
    polys = [flatten(s) for s in subs if s]
    if not polys:
        return {"area": 0.0, "centroid": (0.0, 0.0), "bbox": (0, 0, 0, 0), "outer": [], "subs": subs, "outer_index": -1}
    stats = [poly_area_centroid(p) for p in polys]
    k = max(range(len(polys)), key=lambda i: abs(stats[i][0]))
    outer = polys[k]
    area = abs(stats[k][0]) - sum(abs(s[0]) for i, s in enumerate(stats) if i != k)
    xs, ys = [p[0] for p in outer], [p[1] for p in outer]
    return {"area": max(area, 0.0), "centroid": (stats[k][1], stats[k][2]), "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "outer": outer, "subs": subs, "outer_index": k}
