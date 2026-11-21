"""Tests for reelgen.looktrace.fit on synthetic pictures made the way the real ones are: shape drawn supersampled with
Pillow, downscaled (antialiasing), saved as JPEG q80 at half size, reloaded and enlarged x2 with LANCZOS.

Truth is in final-picture coordinates (pixel (i, j) covers [i, i+1]); a half-size picture coordinate times 2 is the final
coordinate, so shapes are described directly in final coordinates and drawn at 2 * coordinate on the half-size grid.
"""
from __future__ import annotations

import io
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from reelgen.looktrace import fit as F

W, H = 800, 700           # final picture
SS = 16                   # supersampling of the half-size drawing (Pillow polygons are integer-snapped)
BG = (236, 226, 206)
FG = (190, 62, 52)
BLOB = (60, 90, 170)
RESULTS: dict[str, str] = {}


# ----------------------------------------------------------------------------------------------- synthetic pictures

def _poly_ellipse(cx, cy, rx, ry, rot=0.0, n=900):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    x, y = rx * np.cos(t), ry * np.sin(t)
    return np.column_stack([cx + c * x - s * y, cy + s * x + c * y])


def _poly_rect(cx, cy, w, h, r, rot=0.0, na=60):
    hx, hy = w / 2, h / 2
    parts = []
    for ox, oy, a0 in ((hx - r, -(hy - r), -90), (hx - r, hy - r, 0), (-(hx - r), hy - r, 90),
                       (-(hx - r), -(hy - r), 180)):
        th = np.radians(np.linspace(a0, a0 + 90, na))
        parts.append(np.column_stack([ox + r * np.cos(th), oy + r * np.sin(th)]))
    loc = np.vstack(parts)
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return np.column_stack([cx + c * loc[:, 0] - s * loc[:, 1], cy + s * loc[:, 0] + c * loc[:, 1]])


def _bez(c, n=60):
    u = np.linspace(0, 1, n)[:, None]
    v = 1 - u
    return v ** 3 * c[0] + 3 * u * v ** 2 * c[1] + 3 * u ** 2 * v * c[2] + u ** 3 * c[3]


def _draw(shapes, blur=0.0, seed=1):
    """shapes: list of (polygon in final coords, colour). Returns the final-size RGB uint8 picture."""
    hw, hh = W // 2, H // 2
    big = Image.new("RGB", (hw * SS, hh * SS), BG)
    d = ImageDraw.Draw(big)
    for poly, col in shapes:
        # final x -> half-size x/2 -> supersampled pixel centre convention: X * SS / 2 - 0.5
        pts = [(int(round(x * SS / 2 - 0.5)), int(round(y * SS / 2 - 0.5))) for x, y in poly]
        d.polygon(pts, fill=col)
    small = big.reduce(SS)
    if blur:
        small = small.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=80)
    buf.seek(0)
    img = Image.open(buf).convert("RGB").resize((W, H), Image.LANCZOS)
    return np.asarray(img)


def _class_mask(img, colours, which=0):
    """Pixels whose nearest colour is colours[which]."""
    d = np.stack([np.abs(img.astype(float) - np.array(c, float)).sum(-1) for c in colours])
    return d.argmin(0) == which


def _edge(img, mask, **kw):
    return F.edge_points(img, mask, **kw)


def _blob_hiding_right(cx, cy, r, frac=0.4):
    """A rectangle over the right side of a circle hiding `frac` of its outline, and its (dilated) mask."""
    x_cut = cx + r * math.cos(math.pi * frac / 2 * 2 / 2 * 1.0) if False else cx + r * math.cos(math.pi * frac)
    return np.array([[x_cut, cy - 250], [cx + 300, cy - 250], [cx + 300, cy + 250], [x_cut, cy + 250]]), x_cut


def _dilate(mask, n):
    out = mask.copy()
    for _ in range(n):
        o = out.copy()
        o[1:] |= out[:-1]
        o[:-1] |= out[1:]
        o[:, 1:] |= out[:, :-1]
        o[:, :-1] |= out[:, 1:]
        out = o
    return out


def _free_leaf():
    """6 cubic Beziers, two sharp corners A and B. Returns (polygon, corner A, corner B)."""
    c = np.array([400.0, 350.0])
    A = c + (-170, 30)
    P1, P2 = c + (-80, -95), c + (40, -112)
    B = c + (170, -30)
    P3, P4 = c + (60, 100), c + (-60, 122)
    # (point, incoming direction, outgoing direction); smooth points share one direction
    nodes = [(A, (-1.0, -0.8), (0.7, -1.0)), (P1, (1, -0.05), (1, -0.05)), (P2, (1, 0.1), (1, 0.1)),
             (B, (1.0, 0.6), (-0.6, 1.0)), (P3, (-1, 0.1), (-1, 0.1)), (P4, (-1, -0.12), (-1, -0.12))]
    poly = []
    for i in range(6):
        p0, _, d0 = nodes[i]
        p1, d1, _ = nodes[(i + 1) % 6]
        chord = float(np.hypot(*(p1 - p0)))
        d0 = np.array(d0, float) / np.hypot(*d0)
        d1 = np.array(d1, float) / np.hypot(*d1)
        ctrl = np.array([p0, p0 + d0 * chord / 3, p1 - d1 * chord / 3, p1])
        poly.append(_bez(ctrl)[:-1])
    return np.vstack(poly), A, B


def _report(name, **vals):
    RESULTS[name] = "  ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in vals.items())


def teardown_module(module):
    print("\nMEASURED:")
    for k, v in RESULTS.items():
        print(f"  {k}: {v}")


# ----------------------------------------------------------------------------------------------- 1. circle

CIRCLE = (401.3, 337.8, 120.0)


def _circle_picture(blur=0.0):
    cx, cy, r = CIRCLE
    return _draw([(_poly_ellipse(cx, cy, r, r), FG)], blur=blur)


def test_circle():
    img = _circle_picture()
    mask = _class_mask(img, [FG, BG])
    e = _edge(img, mask)
    assert e["closed"]
    assert 0.5 < np.nanmedian(e["soft"][e["ok"]]) < 4.0
    c = F.fit_circle(e["pts"])
    cx, cy, r = CIRCLE
    err = max(abs(c["cx"] - cx), abs(c["cy"] - cy))
    _report("1 circle", centre_err=err, r_err=abs(c["r"] - r), rms=c["rms"], max=c["max"], cover=c["cover"])
    assert err < 0.5 and abs(c["r"] - r) < 0.5
    b = F.best_shape(e)
    assert b["kind"] == "circle"
    assert b["fill"] == "#%02x%02x%02x" % tuple(int(round(v)) for v in e["inside"])
    assert abs(int(b["fill"][1:3], 16) - FG[0]) < 6


# ----------------------------------------------------------------------------------------------- 2. hidden 40 %

def test_circle_partly_hidden():
    cx, cy, r = CIRCLE
    blob, x_cut = _blob_hiding_right(cx, cy, r, 0.4)
    img = _draw([(_poly_ellipse(cx, cy, r, r), FG), (blob, BLOB)])
    cls = [FG, BG, BLOB]
    mask = _class_mask(img, cls, 0)
    excl = _dilate(_class_mask(img, cls, 2), 3)
    e = _edge(img, mask, exclude=excl)
    assert not e["closed"] and 0.3 < e["ok"].mean() < 0.8
    c = F.fit_circle(e["pts"][e["ok"]])
    err = max(abs(c["cx"] - cx), abs(c["cy"] - cy))
    _report("2 circle 40% hidden", centre_err=err, r_err=abs(c["r"] - r), rms=c["rms"], cover=c["cover"])
    assert err < 1.0 and abs(c["r"] - r) < 1.0
    assert 0.5 < c["cover"] < 0.7
    assert F.best_shape(e)["kind"] == "circle"


# ----------------------------------------------------------------------------------------------- 3. ellipse

def test_ellipse():
    cx, cy, rx, ry, rot = 399.4, 351.1, 90.0, 55.0, 20.0
    img = _draw([(_poly_ellipse(cx, cy, rx, ry, rot), FG)])
    e = _edge(img, _class_mask(img, [FG, BG]))
    s = F.fit_ellipse(e["pts"])
    b = F.best_shape(e)
    _report("3 ellipse", rx_err=abs(s["rx"] - rx), ry_err=abs(s["ry"] - ry), rot_err=abs(s["rot"] - rot),
            centre_err=max(abs(s["cx"] - cx), abs(s["cy"] - cy)), rms=s["rms"], max=s["max"])
    assert abs(s["rx"] - rx) < 0.7 and abs(s["ry"] - ry) < 0.7 and abs(s["rot"] - rot) < 0.7
    assert b["kind"] == "ellipse"


# ----------------------------------------------------------------------------------------------- 4. rounded rects

@pytest.mark.parametrize("rot", [0.0, 10.0])
def test_roundrect(rot):
    cx, cy, w, h, r = 398.7, 349.2, 300.0, 180.0, 40.0
    img = _draw([(_poly_rect(cx, cy, w, h, r, rot), FG)])
    e = _edge(img, _class_mask(img, [FG, BG]))
    s = F.fit_roundrect(e["pts"])
    b = F.best_shape(e)
    _report(f"4 rect rot={rot:g}", w_err=abs(s["w"] - w), h_err=abs(s["h"] - h), r_err=abs(s["r"] - r),
            rot_err=abs(s["rot"] - rot), centre_err=max(abs(s["cx"] - cx), abs(s["cy"] - cy)), rms=s["rms"],
            max=s["max"])
    assert abs(s["w"] - w) < 1 and abs(s["h"] - h) < 1 and abs(s["r"] - r) < 2 and abs(s["rot"] - rot) < 0.5
    assert b["kind"] == "rect"
    if rot == 0.0:
        assert b["rot"] == 0.0


# ----------------------------------------------------------------------------------------------- 5. pill

def test_pill():
    cx, cy, w, h = 400.6, 350.3, 260.0, 90.0
    img = _draw([(_poly_rect(cx, cy, w, h, h / 2), FG)])
    e = _edge(img, _class_mask(img, [FG, BG]))
    b = F.best_shape(e)
    _report("5 pill", h_err=abs(b["h"] - h), w_err=abs(b["w"] - w), r_minus_h2=abs(b["r"] - b["h"] / 2))
    assert b["kind"] == "rect"
    assert b["r"] == pytest.approx(min(b["w"], b["h"]) / 2, abs=1e-9)
    assert abs(b["h"] - h) < 1 and abs(b["w"] - w) < 1


# ----------------------------------------------------------------------------------------------- 6. blurred disc

def test_blurred_disc():
    cx, cy, r = CIRCLE
    # sigma 6 px in final-picture pixels = 3 px on the half-size grid where the blur is applied
    img = _circle_picture(blur=3.0)
    mask = _class_mask(img, [FG, BG])
    e = _edge(img, mask, reach=30.0)
    c = F.fit_circle(e["pts"][e["ok"]])
    soft = float(np.nanmedian(e["soft"][e["ok"]]))
    b = F.best_shape(e)
    err = max(abs(c["cx"] - cx), abs(c["cy"] - cy))
    _report("6 blurred disc", centre_err=err, r_err=abs(c["r"] - r), soft=soft, rms=c["rms"], kind=b["kind"])
    assert err < 1.0 and abs(c["r"] - r) < 1.0
    assert 10 <= soft <= 22
    assert 10 <= b["soft"] <= 22


# ----------------------------------------------------------------------------------------------- 7. free shape

def _anchors(d):
    toks = F._parse_d(d)
    pts = []
    for cmd, v in toks:
        if cmd in ("M", "L"):
            pts.append(v[:2])
        elif cmd == "C":
            pts.append(v[4:6])
    return np.array(pts)


def test_free_shape_path_keeps_corners():
    poly, A, B = _free_leaf()
    img = _draw([(poly, FG)])
    e = _edge(img, _class_mask(img, [FG, BG]))
    assert e["closed"]
    b = F.best_shape(e)
    assert b["kind"] == "path"
    anc = _anchors(b["d"])
    dA = float(np.hypot(*(anc - A).T).min())
    dB = float(np.hypot(*(anc - B).T).min())
    _report("7 free shape", anchors=b["anchors"], max=b["max"], rms=b["rms"], cornerA=dA, cornerB=dB)
    assert b["anchors"] <= 12
    assert b["max"] < 1.8
    assert dA < 2.0 and dB < 2.0
    # and it is close to the artist's curve, not just to the noisy points
    dd = np.abs(F.distance(b, poly[::7]))
    assert dd.max() < 2.5


# ----------------------------------------------------------------------------------------------- 8. bridged path

def test_path_with_hidden_stretch():
    poly, A, B = _free_leaf()
    # hide a stretch of the top edge with a blob, away from both corners
    blob = np.array([[360, 200], [470, 200], [470, 262], [360, 262]], float)
    img = _draw([(poly, FG), (blob, BLOB)])
    cls = [FG, BG, BLOB]
    mask = _class_mask(img, cls, 0)
    excl = _dilate(_class_mask(img, cls, 2), 3)
    e = _edge(img, mask, exclude=excl)
    assert not e["closed"]
    tol = 1.2
    p = F.fit_path(e["pts"], e["runs"], tol=tol)
    visible = e["pts"][e["ok"]]
    dd = np.abs(F.distance(p, visible))
    _report("8 bridged path", bridged=p["bridged"], rms=p["rms"], max=p["max"], anchors=p["anchors"],
            visible_max=float(dd.max()))
    assert p["bridged"] == 1
    assert p["rms"] <= tol and p["max"] <= 1.5 * tol
    assert dd.max() <= 1.5 * tol


# ----------------------------------------------------------------------------------------------- 9. svg round trip

def _browser_ok():
    try:
        from reelgen.looktrace import render
        render._browser()
        return True
    except Exception:
        return False


def _centroid(cov):
    ys, xs = np.mgrid[0:cov.shape[0], 0:cov.shape[1]]
    s = cov.sum()
    return (cov * (xs + 0.5)).sum() / s, (cov * (ys + 0.5)).sum() / s, s


@pytest.mark.skipif(not _browser_ok(), reason="no headless browser")
def test_shape_svg_matches_rasterise(tmp_path):
    from reelgen.looktrace.render import svg_to_png
    poly, A, B = _free_leaf()
    path = F.fit_path(poly[::3])
    shapes = [
        {"kind": "circle", "cx": 301.3, "cy": 270.7, "r": 120.4},
        {"kind": "ellipse", "cx": 380.2, "cy": 300.9, "rx": 150.5, "ry": 70.2, "rot": 23.0},
        {"kind": "rect", "cx": 350.5, "cy": 280.1, "w": 330.0, "h": 190.0, "r": 45.0, "rot": 8.0},
        {"kind": "rect", "cx": 350.5, "cy": 280.1, "w": 300.0, "h": 120.0, "r": 0.0, "rot": 0.0},
        path,
    ]
    w, h = 800, 700
    for sh in shapes:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
               f'{F.shape_svg(sh, "#000000")}</svg>')
        out = svg_to_png(svg, tmp_path / "s.png", w, h)
        im = Image.open(out).convert("RGBA")
        assert im.size == (w, h)
        chrome = np.asarray(im)[..., 3].astype(float) / 255.0
        mine = F.rasterise(sh, (w, h), scale=8)
        bad = (np.abs(chrome - mine) > 0.3).mean()
        cx1, cy1, a1 = _centroid(chrome)
        cx2, cy2, a2 = _centroid(mine)
        _report(f"9 svg {sh['kind']}", differ=float(bad), centroid_shift=float(math.hypot(cx1 - cx2, cy1 - cy2)),
                area_rel=float(abs(a1 - a2) / a2))
        assert bad < 0.005
        assert math.hypot(cx1 - cx2, cy1 - cy2) < 0.1
        assert abs(a1 - a2) / a2 < 0.003


def test_rasterise_convention():
    # a rectangle whose edges fall on known fractions of pixels
    sh = {"kind": "rect", "cx": 10.0, "cy": 8.0, "w": 6.5, "h": 4.0, "r": 0.0, "rot": 0.0}
    cov = F.rasterise(sh, (20, 16), scale=4)
    assert cov.shape == (16, 20)
    assert cov[8, 10] == pytest.approx(1.0)
    assert cov[8, 6] == pytest.approx(0.25, abs=1e-6)   # x from 6.75
    assert cov[8, 13] == pytest.approx(0.25, abs=1e-6)  # to 13.25
    assert cov[5, 10] == pytest.approx(0.0)
    assert cov.sum() == pytest.approx(26.0, abs=0.01)


# ----------------------------------------------------------------------------------------------- 10. algebra

def test_distance_signs_and_values():
    c = {"kind": "circle", "cx": 10.0, "cy": 10.0, "r": 5.0}
    d = F.distance(c, [(10, 10), (15, 10), (20, 10), (10, 4)])
    assert d == pytest.approx([-5, 0, 5, 1])
    e = {"kind": "ellipse", "cx": 0.0, "cy": 0.0, "rx": 10.0, "ry": 5.0, "rot": 0.0}
    d = F.distance(e, [(0, 0), (10, 0), (13, 0), (0, 5), (0, 9), (0, -9), (-13, 0)])
    assert d == pytest.approx([-5, 0, 3, 0, 4, 4, 3], abs=1e-6)
    # rotated 90 degrees equals the swapped radii
    e90 = dict(e, rot=90.0)
    assert F.distance(e90, [(0, 13)])[0] == pytest.approx(3.0, abs=1e-6)
    # a general point against brute force
    t = np.linspace(0, 2 * np.pi, 20000)
    curve = np.column_stack([10 * np.cos(t), 5 * np.sin(t)])
    p = np.array([[4.0, 6.0], [-3.0, 1.0], [15.0, 7.0]])
    brute = np.sqrt(((p[:, None] - curve[None]) ** 2).sum(-1)).min(1)
    assert np.abs(F.distance(e, p)) == pytest.approx(brute, abs=2e-3)
    r = {"kind": "rect", "cx": 0.0, "cy": 0.0, "w": 20.0, "h": 10.0, "r": 4.0, "rot": 0.0}
    d = F.distance(r, [(0, 0), (10, 0), (12, 0), (0, 5), (0, 8), (9, 4), (14, 9)])
    # (9, 4): corner arc centred (6, 1), r = 4 -> hypot(3, 3) - 4
    assert d == pytest.approx([-5, 0, 2, 0, 3, math.hypot(3, 3) - 4, math.hypot(8, 8) - 4], abs=1e-9)


def test_mirror_average_symmetrise():
    c = {"kind": "circle", "cx": 10.0, "cy": 4.0, "r": 3.0, "rms": 0.1}
    m = F.mirror(c, 50.0)
    assert m["cx"] == 90.0 and m["cy"] == 4.0 and m["r"] == 3.0 and c["cx"] == 10.0
    e = {"kind": "ellipse", "cx": 10.0, "cy": 4.0, "rx": 6.0, "ry": 3.0, "rot": 20.0}
    me = F.mirror(e, 0.0)
    assert me["cx"] == -10.0 and me["rot"] == -20.0
    # the mirror image of a shape is the shape drawn mirrored
    p = np.array([[13.0, 9.0], [2.0, 4.0]])
    assert F.distance(me, p * [-1, 1]) == pytest.approx(F.distance(e, p), abs=1e-9)
    path = F.fit_path(_poly_rect(100, 50, 60, 30, 5)[::2])
    pm = F.mirror(path, 100.0)
    pts = _poly_rect(100, 50, 60, 30, 5)[::5]
    assert F.distance(pm, pts * [-1, 1] + [200, 0]) == pytest.approx(F.distance(path, pts), abs=0.02)
    mm = F.mirror(pm, 100.0)
    assert np.allclose(_anchors(mm["d"]), _anchors(path["d"]), atol=0.011)
    a = F.average({"kind": "circle", "cx": 10.0, "cy": 20.0, "r": 4.0}, {"kind": "circle", "cx": 12.0, "cy": 22.0, "r": 6.0})
    assert (a["cx"], a["cy"], a["r"]) == (11.0, 21.0, 5.0)
    with pytest.raises(ValueError):
        F.average(c, e)
    with pytest.raises(ValueError):
        F.average(path, path)
    s = F.symmetrise({"kind": "ellipse", "cx": 51.5, "cy": 4.0, "rx": 6.0, "ry": 3.0, "rot": 1.0}, 50.0)
    assert s["cx"] == 50.0 and s["rot"] == 0.0
    far = F.symmetrise({"kind": "ellipse", "cx": 56.0, "cy": 4.0, "rx": 6.0, "ry": 3.0, "rot": 1.0}, 50.0)
    assert far["cx"] == 56.0 and far["rot"] == 1.0
    assert F.symmetrise(c, 11.0)["cx"] == 11.0


def test_shape_svg_text():
    s = F.shape_svg({"kind": "ellipse", "cx": 10.0, "cy": 20.0, "rx": 5.0, "ry": 3.0, "rot": 15.0, "fill": "#112233"},
                    blur=2.5, attrs='id="x"')
    assert 'transform="rotate(15.00 10.00 20.00)"' in s and "fill=\"#112233\"" in s
    assert "filter:blur(2.50px)" in s and 'id="x"' in s and s.startswith("<ellipse")
    r = F.shape_svg({"kind": "rect", "cx": 10.0, "cy": 20.0, "w": 8.0, "h": 4.0, "r": 2.0, "rot": 0.0}, "#fff")
    assert r.startswith('<rect x="6.00" y="18.00" width="8.00" height="4.00" rx="2.00"') and "transform" not in r


def test_outline_basics():
    m = np.zeros((40, 60), bool)
    m[10:30, 10:30] = True
    m[18:22, 18:22] = False          # a hole: ignored
    m[5:8, 45:55] = True             # second, smaller piece
    o = F.outline(m)
    assert len(o) == 2
    assert len(o[0]) > len(o[1])
    assert np.allclose(o[0].min(0), [10, 10], atol=1.0) and np.allclose(o[0].max(0), [30, 30], atol=1.0)
    seg = np.hypot(*(np.roll(o[0], -1, 0) - o[0]).T)
    assert 0.5 < seg.mean() < 1.5
    assert F.outline(np.zeros((5, 5), bool)) == []


def test_failed_fits_are_inf():
    for fn in (F.fit_circle, F.fit_ellipse, F.fit_roundrect):
        r = fn(np.array([[0.0, 0.0], [1.0, 1.0]]))
        assert r["rms"] == float("inf")
    assert F.fit_path(np.zeros((1, 2)))["rms"] == float("inf")


def test_robust_to_strays():
    cx, cy, r = 100.0, 80.0, 40.0
    rng = np.random.default_rng(3)
    t = np.linspace(0, 2 * np.pi, 120, endpoint=False)
    pts = np.column_stack([cx + r * np.cos(t), cy + r * np.sin(t)]) + rng.normal(0, 0.2, (120, 2))
    pts[[5, 40, 77]] += [[9, 0], [0, -11], [8, 8]]
    c = F.fit_circle(pts)
    assert abs(c["cx"] - cx) < 0.3 and abs(c["cy"] - cy) < 0.3 and abs(c["r"] - r) < 0.3
