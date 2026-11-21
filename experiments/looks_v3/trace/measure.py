"""Measure the STYLE of each traced picture from its shapes: a first version of a measured "style profile".

Run from the repo root:   .venv/bin/python experiments/looks_v3/trace/measure.py [cutout] [stacked]     (default: both)
Reads:   HERE/<name>_parts<suffix>.svg (one <g id="part-NAME"> per part; suffix "_cutout" or ""), per-part renders
         HERE/parts<suffix>/<name>/<part>.png when they are newer than the svg (else renders them into
         HERE/measure_tmp<suffix>/<name>/, the whole picture as ALL.png).
Writes:  HERE/<name>_style<suffix>.json (every measure, full palettes) and prints one table per picture.
The cutout trace is the one to read: its shapes do not overlap, so a shape's area is what you see and a facet is one
shape. In the stacked trace big shapes continue underneath smaller ones, which inflates areas and hides facets.

Measures, for the whole picture (row ALL) and every part:
  shapes          number of <path>s.
  area_share      visible pixels (alpha > 127 in the render) / canvas pixels.
  palette         k-means (k=6, <=60,000 sampled visible pixels, fixed seed, 10 iterations) on rendered pixels: [#rrggbb, share],
                  biggest first, clusters under 2 % dropped.
  tones           distinct flat FILL colours: greedy merge, heaviest path first (weight = path area), a fill joins a tone when its
                  RGB distance to the tone's first colour is < 28; counts tones holding >= 1 % of the part's total fill area.
  area_median/p10/p90/spread   path area in px² (holes subtracted); spread = p90 / p10.
  sharp_share     share of joints (incl. closing one) whose turn between incoming and outgoing direction is > 30 degrees;
                  joints next to a segment shorter than 1.5 px are skipped.
  straight_share  share of outline LENGTH (chord lengths) made of straight segments: an L, or a C whose both control points are
                  within 3 % of the chord length from the chord, chord > 3 px.
  tri/quad/tri_quad_share  share of shapes (area >= 40 px²) whose outer polygon, Douglas-Peucker simplified with tolerance
                  max(1.5 px, 8 % of sqrt(area)), has 3 / 4 corners AND an area within 15 % of the original outline's.
  facet_median_area / facet_median_edge   median area of those near-triangles/quads, and its square root.
  half_area_size  area-weighted median: half of the summed shape area lies in shapes at least this big (px²). The plain
                  median is dominated by specks (snow, sparks, slivers between colour bands); this one is not.
  speck_share     share of shapes under 150 px² (about 12 x 12 px).
  tri_quad_area_share   near-triangles/quads as a share of summed shape AREA instead of shape count.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time

import numpy as np
from PIL import Image

from common import HERE, PICS, svg_paths, parse_d, path_geometry, poly_area_centroid, svg_to_png

TMP = HERE / "measure_tmp"
K, SUBSAMPLE, KMEANS_ITERS, MIN_CLUSTER = 6, 60000, 10, 0.02
TONE_DIST, TONE_MIN = 28.0, 0.01
SHARP_DEG, MIN_SEG, STRAIGHT_TOL, MIN_CHORD = 30.0, 1.5, 0.03, 3.0
MIN_FACET_AREA, DP_FRAC, DP_MIN, AREA_TOL = 40.0, 0.08, 1.5, 0.15
EPS = 1e-6


def split_groups(svg: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in re.finditer(r'<g id="part-([^"]+)">(.*?)</g>', svg, re.S)}


# ------------------------------------------------------------------------------------------------ geometry per path
def _dir(a, b, *fallbacks):
    for p, q in ((a, b),) + fallbacks:
        dx, dy = q[0] - p[0], q[1] - p[1]
        if math.hypot(dx, dy) >= EPS:
            return dx, dy
    return None


def seg_in(s):
    if s["k"] == "L":
        return _dir(s["p0"], s["p3"])
    return _dir(s["c2"], s["p3"], (s["c1"], s["p3"]), (s["p0"], s["p3"]))


def seg_out(s):
    if s["k"] == "L":
        return _dir(s["p0"], s["p3"])
    return _dir(s["p0"], s["c1"], (s["p0"], s["c2"]), (s["p0"], s["p3"]))


def chord(s):
    return math.hypot(s["p3"][0] - s["p0"][0], s["p3"][1] - s["p0"][1])


def is_straight(s):
    if s["k"] == "L":
        return True
    ch = chord(s)
    if ch <= MIN_CHORD:
        return False
    (x0, y0), (x3, y3) = s["p0"], s["p3"]
    tol = STRAIGHT_TOL * ch
    for c in (s["c1"], s["c2"]):
        if abs((x3 - x0) * (y0 - c[1]) - (x0 - c[0]) * (y3 - y0)) / ch > tol:
            return False
    return True


def corners(subs):
    """(joints counted, sharp joints, straight length, total length) for the sub-paths of one path."""
    joints = sharp = 0
    slen = tlen = 0.0
    for sub in subs:
        for s in sub:
            ch = chord(s)
            tlen += ch
            if is_straight(s):
                slen += ch
        n = len(sub)
        if n < 2:
            continue
        for i in range(n):
            a, b = sub[i], sub[(i + 1) % n]
            if chord(a) < MIN_SEG or chord(b) < MIN_SEG:
                continue
            u, v = seg_in(a), seg_out(b)
            if u is None or v is None:
                continue
            ang = abs(math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])))
            joints += 1
            sharp += ang > SHARP_DEG
    return joints, sharp, slen, tlen


def dp_simplify(pts: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker on a closed polygon (no repeated end point): split at point 0 and the point farthest from it."""
    n = len(pts)
    if n <= 3:
        return pts
    far = int(np.argmax(np.hypot(*(pts - pts[0]).T)))
    keep = {0, far}

    def rec(i, j):                              # open chain pts[i..j] (indices may wrap past n via modulo)
        if j - i < 2:
            return
        idx = np.arange(i + 1, j) % n
        a, b = pts[i % n], pts[j % n]
        d = b - a
        ln = math.hypot(*d)
        q = pts[idx] - a
        dist = np.hypot(*q.T) if ln < EPS else np.abs(d[0] * q[:, 1] - d[1] * q[:, 0]) / ln
        k = int(np.argmax(dist))
        if dist[k] > tol:
            m = i + 1 + k
            keep.add(m % n)
            rec(i, m)
            rec(m, j)

    rec(0, far)
    rec(far, n)
    return pts[sorted(keep)]


def facet_kind(outer, area):
    """'tri' | 'quad' | None, plus the original outline area."""
    if len(outer) < 3 or area < MIN_FACET_AREA:
        return None, 0.0
    pts = np.array(outer, float)
    if np.hypot(*(pts[0] - pts[-1])) < EPS:
        pts = pts[:-1]
    if len(pts) < 3:
        return None, 0.0
    oa = abs(poly_area_centroid([tuple(p) for p in pts])[0])
    if oa < EPS:
        return None, 0.0
    s = dp_simplify(pts, max(DP_MIN, DP_FRAC * math.sqrt(oa)))
    if len(s) not in (3, 4):
        return None, oa
    sa = abs(poly_area_centroid([tuple(p) for p in s])[0])
    if abs(sa - oa) / oa > AREA_TOL:
        return None, oa
    return ("tri" if len(s) == 3 else "quad"), oa


def path_record(d, fill):
    g = path_geometry(d)
    joints, sharp, slen, tlen = corners(g["subs"])
    kind, oa = facet_kind(g["outer"], g["area"])
    return {"fill": fill, "area": g["area"], "joints": joints, "sharp": sharp, "slen": slen, "tlen": tlen,
            "kind": kind, "facet_area": oa}


# ------------------------------------------------------------------------------------------------ aggregation
def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def tones(recs):
    total = sum(r["area"] for r in recs)
    if total <= 0:
        return 0
    groups = []                                  # [first rgb, weight]
    for r in sorted(recs, key=lambda r: -r["area"]):
        c = hex2rgb(r["fill"])
        for g in groups:
            if math.dist(g[0], c) < TONE_DIST:
                g[1] += r["area"]
                break
        else:
            groups.append([c, r["area"]])
    return sum(1 for g in groups if g[1] >= TONE_MIN * total)


def palette(rgb: np.ndarray):
    if len(rgb) == 0:
        return []
    rng = np.random.default_rng(0)
    if len(rgb) > SUBSAMPLE:
        rgb = rgb[rng.choice(len(rgb), SUBSAMPLE, replace=False)]
    x = rgb.astype(np.float64)
    lum = x @ np.array([0.299, 0.587, 0.114])
    order = np.argsort(lum, kind="stable")
    cen = x[order[((np.arange(K) + 0.5) / K * len(x)).astype(int)]].copy()
    for _ in range(KMEANS_ITERS):
        lab = np.argmin(((x[:, None, :] - cen[None]) ** 2).sum(2), axis=1)
        for k in range(K):
            m = lab == k
            if m.any():
                cen[k] = x[m].mean(0)
    lab = np.argmin(((x[:, None, :] - cen[None]) ** 2).sum(2), axis=1)
    share = np.bincount(lab, minlength=K) / len(x)
    out = [["#%02x%02x%02x" % tuple(int(round(v)) for v in cen[k]), round(float(share[k]), 4)]
           for k in np.argsort(-share) if share[k] >= MIN_CLUSTER]
    return out


def part_png(name, part, svg_text, svg_file, group_body=None, suffix=""):
    """Existing per-part render if it is newer than the parts.svg, else render it to measure_tmp."""
    f = HERE / f"parts{suffix}" / name / f"{part}.png"
    if part != "ALL" and f.is_file() and f.stat().st_mtime >= svg_file.stat().st_mtime:
        return f
    out = HERE / f"measure_tmp{suffix}" / name / f"{part}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.is_file() and out.stat().st_mtime >= svg_file.stat().st_mtime:
        return out
    if group_body is None:
        text = svg_text
    else:
        head = re.match(r"<svg[^>]*>", svg_text).group(0)
        text = f"{head}\n{group_body}\n</svg>"
    w = int(re.search(r'width="(\d+)"', svg_text).group(1))
    h = int(re.search(r'height="(\d+)"', svg_text).group(1))
    svg_to_png(text, out, w, h)
    return out


def summarise(recs, png):
    img = np.array(Image.open(png).convert("RGBA"))
    vis = img[..., 3] > 127
    n = len(recs)
    areas = np.array([r["area"] for r in recs]) if n else np.zeros(1)
    p10, p50, p90 = (float(np.percentile(areas, q)) for q in (10, 50, 90))
    joints = sum(r["joints"] for r in recs)
    tlen = sum(r["tlen"] for r in recs)
    big = [r for r in recs if r["area"] >= MIN_FACET_AREA]
    tri = sum(r["kind"] == "tri" for r in big)
    quad = sum(r["kind"] == "quad" for r in big)
    fa = [r["facet_area"] for r in big if r["kind"]]
    fmed = float(np.median(fa)) if fa else 0.0
    srt = np.sort(areas)[::-1]
    half = float(srt[np.searchsorted(np.cumsum(srt), srt.sum() / 2)]) if n and srt.sum() > 0 else 0.0
    big_area = sum(r["area"] for r in big)
    return {
        "shapes": n,
        "area_share": round(float(vis.mean()), 4),
        "palette": palette(img[vis][:, :3]),
        "tones": tones(recs),
        "area_median": round(p50, 1), "area_p10": round(p10, 1), "area_p90": round(p90, 1),
        "area_spread": round(p90 / p10, 1) if p10 > 0 else None,
        "half_area_size": round(half, 0), "speck_share": round(float((areas < 150).mean()), 4) if n else 0.0,
        "tri_quad_area_share": round(sum(r["area"] for r in big if r["kind"]) / big_area, 4) if big_area else 0.0,
        "joints": joints,
        "sharp_share": round(sum(r["sharp"] for r in recs) / joints, 4) if joints else 0.0,
        "straight_share": round(sum(r["slen"] for r in recs) / tlen, 4) if tlen else 0.0,
        "facet_shapes": len(big),
        "tri_share": round(tri / len(big), 4) if big else 0.0,
        "quad_share": round(quad / len(big), 4) if big else 0.0,
        "tri_quad_share": round((tri + quad) / len(big), 4) if big else 0.0,
        "facet_median_area": round(fmed, 1), "facet_median_edge": round(math.sqrt(fmed), 1),
    }


def row(part, s):
    pal = " ".join(f"{c} {sh * 100:.0f}%" for c, sh in s["palette"][:3])
    return (f"{part:<14}|{s['shapes']:>7} |{s['area_share'] * 100:>7.1f} |{s['tones']:>6} |{s['area_median']:>10.0f} |"
            f"{s['area_p10']:>7.0f}-{s['area_p90']:<8.0f}|{s['half_area_size']:>10.0f} |{s['speck_share'] * 100:>7.0f} |"
            f"{s['sharp_share'] * 100:>7.1f} |{s['straight_share'] * 100:>9.1f} |"
            f"{s['tri_quad_share'] * 100:>10.1f} |{s['tri_quad_area_share'] * 100:>9.1f} |{s['facet_median_edge']:>9.1f} | {pal}")


HEADER = (f"{'part':<14}|{'shapes':>8}|{'area %':>8}|{'tones':>7}|{'median px²':>11}|{'p10-p90':>16}|{'half-area':>11}|"
          f"{'specks %':>8}|{'sharp %':>8}|{'straight %':>10}|{'tri+quad %':>11}|{'by area %':>10}|{'facet px':>10}| palette (top 3)")


def main():
    modes = [a for a in sys.argv[1:] if a in ("cutout", "stacked")] or ["cutout", "stacked"]
    for mode in modes:
        measure(mode)


def measure(mode):
    t0 = time.time()
    suffix = "_cutout" if mode == "cutout" else ""
    alls = {}
    print(f"\n################ {mode} trace, medium level ################")
    for name in PICS:
        svg_file = HERE / f"{name}_parts{suffix}.svg"
        svg = svg_file.read_text()
        groups = split_groups(svg)
        cache, all_recs, parts = {}, [], {}
        for part, body in groups.items():
            recs = []
            for d, fill in svg_paths(body):
                key = (d, fill)
                if key not in cache:
                    cache[key] = path_record(d, fill)
                recs.append(cache[key])
            parts[part] = (recs, body)
            all_recs += recs
        result = {"ALL": summarise(all_recs, part_png(name, "ALL", svg, svg_file, suffix=suffix))}
        for part, (recs, body) in parts.items():
            result[part] = summarise(recs, part_png(name, part, svg, svg_file, f'<g id="part-{part}">{body}</g>', suffix))
        (HERE / f"{name}_style{suffix}.json").write_text(json.dumps(result, indent=1))
        alls[name] = result["ALL"]
        print(f"\n== {name} ({len(groups)} parts, {len(all_recs)} shapes) ==")
        print(HEADER)
        print("-" * len(HEADER))
        print(row("ALL", result["ALL"]))
        for part in sorted(parts, key=lambda p: -result[p]["area_share"]):
            print(row(part, result[part]))
    print("\nALL rows compared (sharp %, straight %, tri+quad % by count, by area, tones, median area px², half-area size px²):")
    for name, s in alls.items():
        print(f"  {name:<20} {s['sharp_share'] * 100:5.1f}  {s['straight_share'] * 100:5.1f}  {s['tri_quad_share'] * 100:5.1f}  "
              f"{s['tri_quad_area_share'] * 100:5.1f}  {s['tones']:4d}  {s['area_median']:8.0f}  {s['half_area_size']:9.0f}")
    print(f"\nrun time {time.time() - t0:.1f} s")


if __name__ == "__main__":
    sys.exit(main())
