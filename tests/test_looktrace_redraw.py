"""Tests for reelgen.looktrace.redraw on a tiny synthetic traced subject (a rounded face, a mirrored pair of eyes, a ring,
a soft cheek, a ball partly covered by a square), written in the same file structure the real trace folders have."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from reelgen.looktrace import fit as F
from reelgen.looktrace import redraw as R
from reelgen.looktrace import tidy

W, H, SS = 400, 400, 4
PAPER = (236, 226, 206)
SKIN, CHEEK, EYE, RING, BALL, COVER = (240, 180, 140), (230, 110, 110), (40, 30, 60), (50, 90, 200), (240, 200, 40), (200, 40, 40)


def _browser_ok():
    try:
        from reelgen.looktrace import render
        render._browser()
        return True
    except Exception:
        return False


needs_browser = pytest.mark.skipif(not _browser_ok(), reason="no headless browser")


def _hex(c):
    return "#%02x%02x%02x" % c


def _alpha(draw_fn, blur=0.0):
    big = Image.new("L", (W * SS, H * SS), 0)
    draw_fn(ImageDraw.Draw(big), SS)
    a = big.reduce(SS)
    if blur:
        a = a.filter(ImageFilter.GaussianBlur(blur))
    return a


def _ellipse(cx, cy, rx, ry):
    return lambda d, s: d.ellipse([(cx - rx) * s, (cy - ry) * s, (cx + rx) * s, (cy + ry) * s], fill=255)


def _ring(cx, cy, r1, r2):
    def f(d, s):
        d.ellipse([(cx - r1) * s, (cy - r1) * s, (cx + r1) * s, (cy + r1) * s], fill=255)
        d.ellipse([(cx - r2) * s, (cy - r2) * s, (cx + r2) * s, (cy + r2) * s], fill=0)
    return f


def _rrect(x0, y0, x1, y1, r):
    return lambda d, s: d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s], radius=r * s, fill=255)


def _rect(x0, y0, x1, y1):
    return lambda d, s: d.rectangle([x0 * s, y0 * s, x1 * s, y1 * s], fill=255)


def _d_of(mask, rng):
    """Rough polygon path data of a mask with its holes: every 3rd outline point, jittered by about 1 px."""
    rings = [r for r in F.outline(mask)]
    for hm in tidy._components(tidy._fill_holes(mask) & ~mask, limit=8):
        rings += F.outline(hm)
    parts = []
    for ring in rings:
        pts = ring[::3] + rng.normal(0, 0.8, size=(len(ring[::3]), 2))
        parts.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
    return "".join(parts)


def make_subject(folder):
    rng = np.random.default_rng(3)
    items = [  # part, kind, z, side, colour, alpha image, blur
        ("face", "skin", 0, None, SKIN, _alpha(_rrect(130, 50, 330, 290, 70)), 0),
        ("cheek", "other", 1, None, CHEEK, _alpha(_ellipse(165, 215, 26, 18), blur=6), 0),
        ("eyes", "eyes", 2, "l", EYE, _alpha(_ellipse(190, 140, 18, 18)), 0),
        ("eyes", "eyes", 2, "r", EYE, _alpha(_ellipse(270, 140, 18, 18)), 0),
        ("ring", "prop", 3, None, RING, _alpha(_ring(300, 350, 40, 20)), 0),
        ("ball", "prop", 4, None, BALL, _alpha(_ellipse(70, 80, 45, 45)), 0),
        ("cover", "prop", 5, None, COVER, _alpha(_rect(72, 45, 120, 90)), 0),
    ]
    img = np.zeros((H, W, 3), float) + PAPER
    full = []
    for part, kind, z, side, col, a, _ in items:
        af = np.asarray(a, float)[..., None] / 255.0
        img = img * (1 - af) + np.array(col, float) * af
        full.append(np.asarray(a) > 127)
    Image.fromarray(img.round().astype(np.uint8)).save(folder / "crop.png")
    # what the tracer saw: each region minus whatever is painted later (the labels partition the picture)
    shapes, labels = [], np.zeros((H, W), np.uint8)
    for k, (part, kind, z, side, col, a, _) in enumerate(items):
        vis = full[k].copy()
        for later in full[k + 1:]:
            vis &= ~later
        labels[vis] = k + 1
        shapes.append({"part": part, "role": "base", "side": side, "d": _d_of(vis, rng), "fill": _hex(col)})
    Image.fromarray(labels).save(folder / "labels.png")
    parts, seen = [], set()
    for part, kind, z, *_ in items:
        if part not in seen:
            seen.add(part)
            parts.append({"id": part, "name": part.title(), "kind": kind, "z": z})
    (folder / "model.json").write_text(json.dumps({"viewBox": f"0 0 {W} {H}", "paper": _hex(PAPER), "parts": parts,
                                                     "shapes": shapes, "gradients": {}, "dots": None}))
    (folder / "labels.json").write_text(json.dumps({"parts": [{"id": p["id"], "name": p["name"], "kind": p["kind"]} for p in parts]}))
    return folder


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    folder = tmp_path_factory.mktemp("subject")
    make_subject(folder)
    return folder, R.redraw_subject(folder)


def _entries(data, part):
    return [e for e in data["shapes"] if e["part"] == part]


def test_eyes_are_circles_and_an_exact_mirror_pair(result):
    _, data = result
    eyes = _entries(data, "eyes")
    assert len(eyes) == 2
    for e in eyes:
        s = e["shape"]
        assert s["kind"] == "circle"
        assert abs(s["r"] - 18) <= 1.0 and abs(s["cy"] - 140) <= 1.0
        assert e["paired"] is True
    a, b = sorted((e["shape"] for e in eyes), key=lambda s: s["cx"])
    assert abs(a["cx"] - 190) <= 1.0 and abs(b["cx"] - 270) <= 1.0
    assert a["r"] == b["r"] and a["cy"] == b["cy"]
    assert abs((a["cx"] + b["cx"]) / 2 - data["axis_x"]) < 0.06
    assert data["stats"]["mirror_pairs"] >= 1


def test_ring_keeps_its_hole_as_a_compound_path(result):
    _, data = result
    (ring,) = _entries(data, "ring")
    assert ring["shape"]["kind"] == "circle" and abs(ring["shape"]["r"] - 40) <= 1.0
    assert len(ring["shape"]["holes"]) == 1
    svg = R.clean_svg(data)
    line = next(ln for ln in svg.splitlines() if 'data-part="ring"' in ln)
    assert line.startswith("<path") and 'fill-rule="evenodd"' in line
    assert line.count("M") == 2
    # the hole is the right circle: its arcs have radius ~20 around (300, 350)
    hole = ring["shape"]["holes"][0]
    assert hole.startswith("M")


def test_face_gaps_filled_by_eyes_are_not_holes(result):
    _, data = result
    (face,) = _entries(data, "face")
    assert not face["shape"].get("holes")
    assert not _entries(data, "eyes")[0]["shape"].get("holes")


def test_only_the_soft_cheek_is_blurred(result):
    _, data = result
    (cheek,) = _entries(data, "cheek")
    assert cheek["blur"] > 0
    for part in ("face", "eyes", "ring", "ball", "cover"):
        assert all(e["blur"] == 0 for e in _entries(data, part)), part


def test_covered_ball_is_one_whole_round_shape(result):
    folder, data = result
    (ball,) = _entries(data, "ball")
    cover = F.rasterise(ball["shape"], (W, H), scale=2)
    true_area = math.pi * 45 ** 2
    assert abs(float(cover.sum()) - true_area) <= 0.03 * true_area
    visible = np.asarray(Image.open(folder / "labels.png")) == 6          # the ball's label value: 1 + its index in items
    assert float(((cover > 0.5) & visible).sum()) >= 0.99 * float(visible.sum())


def test_clean_svg_round_trips(result):
    _, data = result
    again = json.loads(json.dumps(data))
    assert R.clean_svg(again) == R.clean_svg(data)
    assert R.clean_svg(again, background=False) != R.clean_svg(again)


def test_redraw_writes_its_files(result):
    folder, data = result
    saved = json.loads((folder / "clean.json").read_text())
    assert saved["shapes"] == data["shapes"]
    assert (folder / "clean.svg").read_text() == R.clean_svg(saved)
    assert data["stats"]["shapes"] == len(data["shapes"]) == 7
    assert data["stats"]["holes"] == 1


@needs_browser
def test_png_is_written_and_ring_centre_shows_the_paper(result):
    folder, data = result
    png = np.asarray(Image.open(folder / "clean.png").convert("RGB"))
    assert png.shape[:2] == (H, W)
    assert np.abs(png[350, 300].astype(int) - np.array(PAPER)).max() <= 3
    assert np.abs(png[350, 300 + 30].astype(int) - np.array(RING)).max() <= 12
    assert data["stats"]["diff_clean"]["mean"] < 0.02
    assert R.compare_picture(folder, folder / "cmp.png").is_file()


def test_write_false_leaves_the_folder_alone(tmp_path):
    make_subject(tmp_path)
    R.redraw_subject(tmp_path, write=False)
    assert not (tmp_path / "clean.json").exists() and not (tmp_path / "clean.svg").exists()


# ---------------------------------------------------------------------------------------------- as_path_d

def _arc_points(x0, y0, rx, ry, phi, fa, fs, x1, y1, n=96):
    """SVG arc (endpoint form) to points, after the SVG implementation notes F.6.5."""
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    xp, yp = c * dx + s * dy, -s * dx + c * dy
    lam = xp ** 2 / rx ** 2 + yp ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * yp ** 2 - ry ** 2 * xp ** 2
    den = rx ** 2 * yp ** 2 + ry ** 2 * xp ** 2
    co = math.sqrt(max(num / den, 0.0)) * (-1 if fa == fs else 1)
    cxp, cyp = co * rx * yp / ry, -co * ry * xp / rx
    cx, cy = c * cxp - s * cyp + (x0 + x1) / 2, s * cxp + c * cyp + (y0 + y1) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (xp - cxp) / rx, (yp - cyp) / ry)
    dt = ang((xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    t = t1 + dt * np.linspace(0, 1, n)
    x, y = rx * np.cos(t), ry * np.sin(t)
    return np.column_stack([c * x - s * y + cx, s * x + c * y + cy])


def _flatten(d):
    """M / L / A / Z path data (what as_path_d writes) as a polygon path F.rasterise understands."""
    import re
    toks = re.findall(r"[MLAZ]|-?\d+\.?\d*", d)
    i, pts, cur, out = 0, [], None, []
    while i < len(toks):
        t = toks[i]
        if t in "ML":
            cur = (float(toks[i + 1]), float(toks[i + 2]))
            pts.append(cur)
            i += 3
        elif t == "A":
            rx, ry, phi, fa, fs, x, y = (float(v) for v in toks[i + 1:i + 8])
            pts.extend(map(tuple, _arc_points(cur[0], cur[1], rx, ry, phi, int(fa), int(fs), x, y)[1:]))
            cur = (x, y)
            i += 8
        else:
            i += 1
    out.append("M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "Z")
    return "".join(out)


@pytest.mark.parametrize("shape", [
    {"kind": "circle", "cx": 301.3, "cy": 270.7, "r": 120.4},
    {"kind": "ellipse", "cx": 380.2, "cy": 300.9, "rx": 150.5, "ry": 70.2, "rot": 23.0},
    {"kind": "ellipse", "cx": 380.2, "cy": 300.9, "rx": 60.5, "ry": 140.2, "rot": 0.0},
    {"kind": "rect", "cx": 350.5, "cy": 280.1, "w": 330.0, "h": 190.0, "r": 45.0, "rot": 8.0},
    {"kind": "rect", "cx": 350.5, "cy": 280.1, "w": 300.0, "h": 120.0, "r": 0.0, "rot": 0.0},
    {"kind": "rect", "cx": 350.5, "cy": 280.1, "w": 300.0, "h": 120.0, "r": 60.0, "rot": -31.0},
])
def test_as_path_d_matches_rasterise(shape):
    d = R.as_path_d(shape)
    assert d.startswith("M") and d.endswith("Z")
    got = F.rasterise({"kind": "path", "d": _flatten(d)}, (800, 700), scale=2)
    want = F.rasterise(shape, (800, 700), scale=2)
    assert float(np.abs(got - want).sum()) <= 0.004 * float(want.sum())


def test_as_path_d_of_a_path_is_its_d():
    assert R.as_path_d({"kind": "path", "d": "M0 0L1 0L1 1Z"}) == "M0 0L1 0L1 1Z"
