"""look_measure: canvas sizing, un-letterboxing, grids, crops, diff map, colour shares, measured text."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from reelgen.studio import look_measure as lm


def save(path: Path, img: Image.Image) -> Path:
    img.save(path, "PNG")
    return path


def rect_img(w: int, h: int, rects: list, bg=(30, 30, 30)) -> Image.Image:
    im = Image.new("RGB", (w, h), bg)
    for (x0, y0, x1, y1), col in rects:
        im.paste(Image.new("RGB", (x1 - x0, y1 - y0), col), (x0, y0))
    return im


def test_canvas_height_clamps() -> None:
    assert lm.canvas_height(1080, 1920) == 1920
    assert lm.canvas_height(1000, 1000) == 1200
    assert lm.canvas_height(500, 4000) == 2600
    assert lm.canvas_height(900, 1700) == 2040


def test_fit_reference(tmp_path: Path) -> None:
    src = save(tmp_path / "a.png", Image.new("RGBA", (500, 900), (10, 20, 30, 255)))
    lm.fit_reference(src, tmp_path / "out" / "fit.png", 1944)
    im = Image.open(tmp_path / "out" / "fit.png")
    assert im.size == (1080, 1944) and im.mode == "RGB"


def _find(im: Image.Image, col, tol=40) -> tuple[int, int, int, int]:
    a = np.asarray(im).astype(int)
    m = (np.abs(a - np.array(col)).sum(axis=2) < tol)
    ys, xs = np.where(m)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def test_uncontain_taller_and_shorter(tmp_path: Path) -> None:
    red = (220, 20, 20)
    # taller canvas (2400): drawn at 0.8, pillarboxed with a 108 px margin each side
    s = 1920 / 2400
    off = (1080 - 1080 * s) / 2
    sheet = Image.new("RGB", (1080, 1920), (0, 0, 0))
    sheet.paste(Image.new("RGB", (1080, 1920), (50, 50, 50)).crop((0, 0, int(1080 * s), 1920)), (round(off), 0))
    sheet.paste(Image.new("RGB", (round(200 * s), round(200 * s)), red), (round(off + 100 * s), round(200 * s)))
    sp = save(tmp_path / "s1.png", sheet)
    lm.uncontain(sp, 2400, tmp_path / "u1.png")
    out = Image.open(tmp_path / "u1.png")
    assert out.size == (1080, 2400)
    x0, y0, x1, y1 = _find(out, red)
    assert abs(x0 - 100) <= 3 and abs(y0 - 200) <= 3 and abs(x1 - 300) <= 3 and abs(y1 - 400) <= 3
    # shorter canvas (1400): drawn 1:1, letterboxed with a 260 px margin top and bottom
    off_y = (1920 - 1400) // 2
    sheet = Image.new("RGB", (1080, 1920), (0, 0, 0))
    sheet.paste(Image.new("RGB", (1080, 1400), (50, 50, 50)), (0, off_y))
    sheet.paste(Image.new("RGB", (200, 200), red), (500, off_y + 300))
    lm.uncontain(save(tmp_path / "s2.png", sheet), 1400, tmp_path / "u2.png")
    out = Image.open(tmp_path / "u2.png")
    assert out.size == (1080, 1400)
    assert _find(out, red) == (500, 300, 700, 500)
    assert tuple(out.getpixel((5, 5))) == (50, 50, 50)   # the black margin is gone


def test_grid_lines_land_on_the_right_column() -> None:
    im = Image.new("RGB", (800, 600), (128, 128, 128))
    g = lm.with_grid(im, origin=(100.0, 0.0), scale=2.0, step=100)
    assert g.size == im.size and im is not g
    # canvas x=200 -> pixel (200-100)*2 = 200; x=300 -> 400, and nothing at the neighbours
    assert g.getpixel((200, 300))[0] > 128 and g.getpixel((400, 300))[0] > 128
    assert g.getpixel((250, 300)) == (128, 128, 128)
    # horizontal line at canvas y=100 -> pixel 200
    assert g.getpixel((600, 200))[0] > 128
    # span is 400 wide x 300 high -> 400 is not under 400, so the step stays 100: no line at x=150
    assert g.getpixel((100, 450)) == (128, 128, 128)
    # labels draw dark chips near the top-left
    assert min(g.getpixel((x, 8))[0] for x in range(204, 230)) < 100


def test_grid_step_50_when_zoomed() -> None:
    im = Image.new("RGB", (700, 700), (128, 128, 128))
    g = lm.with_grid(im, origin=(0.0, 0.0), scale=2.0)   # 350 units visible -> step 50 -> line at pixel 100
    assert g.getpixel((100, 450))[0] > 128
    assert g.getpixel((60, 450)) == (128, 128, 128)


def test_crop_region_box_and_size(tmp_path: Path) -> None:
    src = save(tmp_path / "f.png", Image.new("RGB", (1080, 1920), (90, 90, 90)))
    box = lm.crop_region(src, [100, 200, 300, 500], tmp_path / "c.png")
    assert box == [60, 160, 340, 540]
    im = Image.open(tmp_path / "c.png")
    assert max(im.size) == 1400 and im.size[1] == 1400 and im.size[0] == round(280 * 1400 / 380)
    edge = lm.crop_region(src, [0, 0, 120, 120], tmp_path / "e.png", long_side=800, pad=40)
    assert edge == [0, 0, 160, 160] and Image.open(tmp_path / "e.png").size == (800, 800)
    lm.crop_region(src, [900, 1700, 1080, 1920], tmp_path / "e2.png", grid=False)
    assert Image.open(tmp_path / "e2.png").getpixel((10, 10)) == (90, 90, 90)


def test_diff_map_ignores_overlays_and_finds_planted_difference(tmp_path: Path) -> None:
    ref = save(tmp_path / "r.png", Image.new("RGB", (1080, 1920), (40, 40, 60)))
    # a white block exactly in cell column 3 (x 540-720), row 5 (y 960-1152), plus one inside an overlay
    ours_im = rect_img(1080, 1920, [((540, 960, 720, 1152), (255, 255, 255)), ((0, 0, 200, 100), (255, 0, 0))],
                       bg=(40, 40, 60))
    ours = save(tmp_path / "o.png", ours_im)
    d = lm.diff_map(ref, ours, [[0, 0, 220, 120]], tmp_path / "d.png")
    assert Image.open(tmp_path / "d.png").size == (1080, 1920)
    assert d["hot"][0]["box"] == [540, 960, 720, 1152] and d["hot"][0]["amount"] > 0.3
    assert len(d["hot"]) == 1   # the red block in the overlay is ignored
    assert 0 < d["mean"] < 0.05
    same = lm.diff_map(ref, ref, [], tmp_path / "d2.png")
    assert same == {"mean": 0.0, "hot": []}


def test_colour_masses_shares_and_planted_change(tmp_path: Path) -> None:
    a, b = (20, 20, 80), (240, 200, 40)
    ref = save(tmp_path / "r.png", rect_img(1080, 1200, [((0, 600, 1080, 1200), b)], bg=a))
    ours = save(tmp_path / "o.png", rect_img(1080, 1200, [((0, 300, 1080, 1200), b)], bg=a))
    m = lm.colour_masses(ref, ours, ["#141450", "#F0C828"], [])
    assert abs(sum(x["reference"] for x in m) - 1) < 1e-6 and abs(sum(x["ours"] for x in m) - 1) < 1e-6
    top = m[0]
    assert abs(top["reference"] - 0.5) < 0.02 and abs(top["ours"] - 0.25) < 0.02 or abs(top["ours"] - 0.75) < 0.02
    assert {x["hex"] for x in m} == {"#141450", "#F0C828"}
    # an overlay over the changed band removes the difference
    m2 = lm.colour_masses(ref, ours, ["#141450", "#F0C828"], [[0, 300, 1080, 600]])
    assert max(abs(x["reference"] - x["ours"]) for x in m2) < 0.02


def test_measured_text_mentions_top_colour_and_cell() -> None:
    masses = [{"hex": "#2a0e3a", "reference": 0.14, "ours": 0.27}, {"hex": "#ffffff", "reference": 0.3, "ours": 0.29}]
    diff = {"mean": 0.1, "hot": [{"box": [540, 1260, 720, 1470], "amount": 0.3}]}
    text = lm.measured_text(diff, masses)
    assert "#2A0E3A 14% → 27%" in text and "almost twice" in text
    assert "#FFFFFF" not in text   # a 1 point change is not notable
    assert "x 540-720, y 1260-1470 (strong)" in text
    quiet = lm.measured_text({"mean": 0.0, "hot": []}, [{"hex": "#000000", "reference": 0.5, "ours": 0.5}])
    assert "\n" not in quiet and "match" in quiet


def test_compare_image(tmp_path: Path) -> None:
    ref = save(tmp_path / "r.png", Image.new("RGB", (500, 900), (200, 0, 0)))
    ours = save(tmp_path / "o.png", Image.new("RGB", (1080, 1944), (0, 0, 200)))
    lm.compare_image(ref, ours, tmp_path / "c.png")
    im = Image.open(tmp_path / "c.png")
    assert im.size[1] == 1280
    assert im.getpixel((5, 5))[0] > 150 and im.getpixel((im.width - 5, 5))[2] > 150
