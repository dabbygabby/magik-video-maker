"""trace_image: settings, SVG shape (viewBox, paths, colours), modes, levels and argument checks."""
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

pytest.importorskip("vtracer")

from reelgen.looktrace import trace  # noqa: E402
from reelgen.looktrace.trace import LEVELS, count_paths, trace_image  # noqa: E402

BG, DISC, RECT, TRI = (230, 225, 210), (200, 40, 40), (30, 90, 200), (40, 160, 60)


def shapes_png(path: Path, colours=(BG, DISC, RECT, TRI)) -> Path:
    """200 x 150: a flat background with a disc, a rectangle and a triangle, each well over 300 px²."""
    bg, disc, rect, tri = colours
    im = Image.new("RGB", (200, 150), bg)
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 80, 80), fill=disc)
    d.rectangle((110, 20, 170, 70), fill=rect)
    d.polygon([(40, 140), (100, 90), (160, 140)], fill=tri)
    im.save(path)
    return path


def fills(text: str) -> list[tuple[int, int, int]]:
    return [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) for h in re.findall(r'fill="#([0-9A-Fa-f]{6})"', text)]


def has_colour(found, want, tol=6) -> bool:
    return any(all(abs(a - b) <= tol for a, b in zip(f, want)) for f in found)


def test_default_trace_describes_the_picture(tmp_path):
    svg = tmp_path / "out" / "a.svg"           # parent folder is created
    r = trace_image(shapes_png(tmp_path / "a.png"), svg)
    text = svg.read_text(encoding="utf-8")
    assert r["bytes"] == svg.stat().st_size
    assert r["paths"] == count_paths(text) == text.count("<path")
    assert 4 <= r["paths"] <= 40
    root = re.search(r"<svg\b[^>]*>", text).group(0)
    assert 'viewBox="0 0 200 150"' in root and 'width="200"' in root
    assert (r["width"], r["height"]) == (200, 150)
    found = fills(text)
    for want in (BG, DISC, RECT, TRI):
        assert has_colour(found, want), want


@pytest.mark.parametrize("mode", ["stacked", "cutout"])
def test_both_modes_trace_the_shapes(tmp_path, mode):
    svg = tmp_path / f"{mode}.svg"
    r = trace_image(shapes_png(tmp_path / "a.png"), svg, mode=mode)
    assert r["paths"] >= 4
    assert 'viewBox="0 0 200 150"' in svg.read_text(encoding="utf-8")


def test_cutout_punches_holes_in_the_background_but_stacked_does_not(tmp_path):
    def background_path(mode):
        text = (tmp_path / f"{mode}.svg").read_text(encoding="utf-8") if trace_image(
            shapes_png(tmp_path / "a.png"), tmp_path / f"{mode}.svg", mode=mode) else ""
        for m in re.finditer(r'<path d="([^"]*)" fill="#([0-9A-Fa-f]{6})"', text):
            if has_colour([tuple(int(m.group(2)[i:i + 2], 16) for i in (0, 2, 4))], BG):
                return m.group(1)
        raise AssertionError("no background path")

    stacked, cutout = background_path("stacked"), background_path("cutout")
    assert stacked.count("M") == 1          # one outline: the shapes are drawn on top of it
    assert cutout.count("M") >= 2           # the background has the shapes cut out as sub-paths


def test_scale_enlarges_the_viewbox(tmp_path):
    svg = tmp_path / "a.svg"
    r = trace_image(shapes_png(tmp_path / "a.png"), svg, scale=2)
    text = svg.read_text(encoding="utf-8")
    assert 'viewBox="0 0 400 300"' in text
    assert (r["width"], r["height"]) == (400, 300)


def test_levels_are_fine_medium_coarse_with_full_colour_precision():
    assert set(LEVELS) == {"fine", "medium", "coarse"}
    assert all(cfg["color_precision"] == 8 for cfg in LEVELS.values())


def test_fine_keeps_more_paths_than_coarse(tmp_path):
    rng = np.random.default_rng(7)
    xx = np.broadcast_to(np.linspace(40, 215, 200)[None, :], (150, 200))
    x = np.stack([xx, xx * 0.8 + 20, 200 - xx * 0.5], axis=-1)
    for _ in range(200):                      # 5 px random speckles: kept by fine (min patch 4), dropped by coarse
        by, bx = rng.integers(0, 145), rng.integers(0, 195)
        x[by:by + 5, bx:bx + 5] = rng.integers(0, 256, 3)
    png = tmp_path / "g.png"
    Image.fromarray(x.clip(0, 255).astype(np.uint8)).save(png)
    fine = trace_image(png, tmp_path / "f.svg", level="fine")["paths"]
    coarse = trace_image(png, tmp_path / "c.svg", level="coarse")["paths"]
    assert fine > coarse


def test_dark_picture_keeps_its_shapes(tmp_path):
    png = shapes_png(tmp_path / "d.png", ((8, 12, 30), (30, 20, 40), (60, 30, 20), (20, 40, 80)))
    assert trace_image(png, tmp_path / "d.svg", level="medium")["paths"] >= 4


def test_bad_arguments_raise(tmp_path):
    png = shapes_png(tmp_path / "a.png")
    with pytest.raises(ValueError):
        trace_image(png, tmp_path / "x.svg", level="ultra")
    with pytest.raises(ValueError):
        trace_image(png, tmp_path / "x.svg", mode="layered")
    with pytest.raises(ValueError):
        trace_image(png, tmp_path / "x.svg", scale=0)


def test_cli_without_arguments_prints_usage():
    assert trace.main([]) == 2
