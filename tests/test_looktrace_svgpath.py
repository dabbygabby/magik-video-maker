"""svgpath: parse, write, measure, move, rasterise and colour helpers for traced SVG paths."""
from __future__ import annotations

import numpy as np
import pytest

from reelgen.looktrace import svgpath as sp

SQUARE = "M0,0 L10,0 10,10 0,10 0,0 Z"


def square_shape(x0: float = 0, y0: float = 0, size: float = 10) -> dict:
    x1, y1 = x0 + size, y0 + size
    return {"subs": sp.parse_d(f"M{x0},{y0} L{x1},{y0} {x1},{y1} {x0},{y1} {x0},{y0} Z")}


def circle_d(r: float = 50, k: float = 0.5523) -> str:
    h = r * k
    return (f"M{r},0 C{r},{h} {h},{r} 0,{r} C{-h},{r} {-r},{h} {-r},0 "
            f"C{-r},{-h} {-h},{-r} 0,{-r} C{h},{-r} {r},{-h} {r},0 Z")


def cubic_at(sub: np.ndarray, t: float) -> np.ndarray:
    p0, c1, c2, p1 = sub[0], sub[1], sub[2], sub[3]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t ** 2 * c2 + t ** 3 * p1


def test_parse_absolute_and_relative_lines() -> None:
    a = sp.parse_d("M1,2 L11,2 V12 H1 Z")[0]
    r = sp.parse_d("m1,2 l10,0 v10 h-10 z")[0]
    assert np.allclose(a, r)
    assert np.allclose(a[[0, 3, 6, 9]], [[1, 2], [11, 2], [11, 12], [1, 12]])


def test_parse_implicit_linetos_after_moveto() -> None:
    sub = sp.parse_d("M0,0 10,0 10,10")[0]
    assert sub.shape == (7, 2)
    assert np.allclose(sub[[0, 3, 6]], [[0, 0], [10, 0], [10, 10]])


def test_parse_numbers_without_separators() -> None:
    sub = sp.parse_d("M10,10c3.61,.67,7.02,.56,10.69,.5")[0]
    assert np.allclose(sub, [[10, 10], [13.61, 10.67], [17.02, 10.56], [20.69, 10.5]])
    sub = sp.parse_d("M0,0l-.19.5")[0]
    assert np.allclose(sub[-1], [-0.19, 0.5])


def test_parse_several_subpaths_and_lone_moveto() -> None:
    subs = sp.parse_d("M0,0 L10,0 10,10 Z M20,20 L30,20 30,30 Z M5,5")
    assert len(subs) == 2
    assert np.allclose(subs[1][0], [20, 20])
    assert sp.parse_d("M5,5") == []
    assert sp.parse_d("M5,5 Z") == []


def test_parse_subpath_shape_is_1_plus_3n() -> None:
    subs = sp.parse_d("M0,0 L1,0 L1,1 C2,2 3,3 4,4 Q5,5 6,6 Z")
    assert subs[0].shape == (1 + 3 * 4, 2)
    assert subs[0].shape[1] == 2


def test_parse_line_handles_sit_at_thirds() -> None:
    sub = sp.parse_d("M0,0 L9,3")[0]
    assert np.allclose(sub[1], [3, 1])
    assert np.allclose(sub[2], [6, 2])
    assert np.allclose(sub[3], [9, 3])


def test_parse_quadratic_matches_cubic_midpoint() -> None:
    sub = sp.parse_d("M0,0 Q10,20 20,0")[0]
    quad_mid = 0.25 * np.array([0, 0]) + 0.5 * np.array([10, 20]) + 0.25 * np.array([20, 0])
    assert np.allclose(cubic_at(sub, 0.5), quad_mid)


def test_parse_smooth_cubic_reflects_previous_handle() -> None:
    sub = sp.parse_d("M0,0 C0,10 10,10 10,0 S20,-10 20,0")[0]
    assert sub.shape == (7, 2)
    assert np.allclose(sub[4], [10, -10])            # reflection of (10, 10) about (10, 0)
    assert np.allclose(sub[5:], [[20, -10], [20, 0]])


def test_parse_smooth_quadratic_reflects_control() -> None:
    sub = sp.parse_d("M0,0 Q5,10 10,0 T20,0")[0]
    assert sub.shape == (7, 2)
    # second quadratic has control (15, -10): its cubic handles are at 2/3 towards it
    assert np.allclose(sub[4], [10 + 2 * 5 / 3, -2 * 10 / 3])
    assert np.allclose(sub[6], [20, 0])


def test_parse_arc_raises() -> None:
    with pytest.raises(ValueError):
        sp.parse_d("M0,0 A5,5 0 0 1 10,0")


def test_to_d_round_trip_and_commands() -> None:
    subs = sp.parse_d("M0,0 C3.5,10.25 6,12 10,0 Q15,-5 20,5 L0,5 Z M50,50 L60,50 60,60 Z")
    text = sp.to_d(subs, 3)
    back = sp.parse_d(text)
    assert len(back) == len(subs)
    for a, b in zip(subs, back):
        assert np.allclose(a, b, atol=1e-3)
    letters = {ch for ch in text if ch.isalpha()}
    assert letters <= {"M", "C", "Z"}


def test_to_d_precision_and_negative_zero() -> None:
    sub = np.array([[0.04, -0.04], [1.26, 2.0], [3.0, 3.0], [1.0, 1.0]])
    assert sp.to_d([sub], 1) == "M0,0C1.3,2 3,3 1,1Z"
    assert sp.to_d([sub], 0) == "M0,0C1,2 3,3 1,1Z"
    assert "-0" not in sp.to_d([sub], 1)


def test_read_shapes_attributes_in_any_order() -> None:
    svg = ('<svg><path fill="#aBc123" d="M0,0 L10,0 10,10 Z" id="p1"/>'
           '<path id="p2" d="M0,0 L5,0 5,5 Z" fill="#00ff00"/></svg>')
    shapes = sp.read_shapes(svg)
    assert [s["id"] for s in shapes] == ["p1", "p2"]
    assert shapes[0]["fill"] == "#ABC123"
    assert shapes[1]["fill"] == "#00FF00"
    assert shapes[0]["d"] == "M0,0 L10,0 10,10 Z"
    assert shapes[0]["subs"][0].shape == (7, 2)


def test_read_shapes_keeps_url_fill_and_skips_tags_without_d() -> None:
    svg = '<svg><path fill="url(#g)" d="M0,0 L4,0 4,4 Z"/><path fill="#fff"/><path d="M0,0 L1,0 1,1 Z"/></svg>'
    shapes = sp.read_shapes(svg)
    assert len(shapes) == 2
    assert shapes[0]["fill"] == "url(#g)"
    assert shapes[1]["fill"] == "#000000"
    assert "id" not in shapes[1]


def test_read_shapes_applies_translate_and_rewrites_d() -> None:
    svg = '<svg><path d="M0,0 L10,0 10,10 Z" fill="#111111" transform="translate(5,6)"/></svg>'
    shape = sp.read_shapes(svg)[0]
    assert np.allclose(shape["subs"][0][0], [5, 6])
    assert np.allclose(shape["subs"][0][3], [15, 6])
    assert shape["d"].startswith("M5,6C")
    assert np.allclose(sp.parse_d(shape["d"])[0], shape["subs"][0], atol=0.01)     # d is written at 2 decimals


def test_flatten_point_counts() -> None:
    closed = sp.parse_d(SQUARE)[0]
    assert len(sp.flatten(closed, steps=4)) == 4 * 4
    assert len(sp.flatten(closed, steps=6)) == 6 * 4
    open_sub = sp.parse_d("M0,0 L10,0 L10,10")[0]
    flat = sp.flatten(open_sub, steps=4)
    assert len(flat) == 4 * 2 + 1
    assert np.allclose(flat[-1], [10, 10])


def test_measure_square() -> None:
    m = sp.measure({"subs": sp.parse_d(SQUARE)})
    assert m["area"] == pytest.approx(100)
    assert m["centre"] == pytest.approx((5, 5))
    assert m["bbox"] == pytest.approx((0, 0, 10, 10))
    assert m["points"] == 13


def test_measure_hole_subtracts() -> None:
    shape = {"subs": sp.parse_d(SQUARE) + sp.parse_d("M2,2 L2,8 8,8 8,2 Z")}
    assert sp.measure(shape)["area"] == pytest.approx(64)


def test_measure_circle_area() -> None:
    m = sp.measure({"subs": sp.parse_d(circle_d())})
    assert m["area"] == pytest.approx(np.pi * 2500, rel=0.01)
    assert m["centre"] == pytest.approx((0, 0), abs=1e-6)


def test_measure_empty_and_d_only_shape() -> None:
    assert sp.measure({"subs": []}) == {"bbox": (0.0, 0.0, 0.0, 0.0), "area": 0.0, "centre": (0.0, 0.0), "points": 0}
    m = sp.measure({"d": SQUARE})
    assert m["area"] == pytest.approx(100)
    assert m["points"] == 13


def test_affine_translates() -> None:
    p = np.array([[1.0, 2.0], [3.0, 4.0]])
    assert np.allclose(sp.affine(e=5, f=-3)(p), [[6, -1], [8, 1]])


def test_about_scale_keeps_centre() -> None:
    p = np.array([[0.0, 0.0], [10.0, 0.0], [5.0, 5.0]])
    out = sp.about(5, 5, sx=2)(p)
    assert np.allclose(out[:, 0], [-5, 15, 5])
    assert np.allclose(out[:, 1], [0, 0, 5])


def test_about_rotation_is_clockwise_on_screen() -> None:
    p = np.array([[15.0, 5.0]])                       # right of the centre (5, 5)
    assert np.allclose(sp.about(5, 5, deg=90)(p), [[5, 15]])     # now below it


def test_move_returns_copy_and_rewrites_d() -> None:
    shape = {"d": SQUARE, "fill": "#123456", "subs": sp.parse_d(SQUARE)}
    before = shape["subs"][0].copy()
    moved = sp.move(shape, sp.affine(e=5))
    assert np.array_equal(shape["subs"][0], before)
    assert shape["d"] == SQUARE
    assert moved is not shape
    assert moved["fill"] == "#123456"
    assert np.allclose(moved["subs"][0][0], [5, 0])
    assert moved["d"].startswith("M5,0C")
    assert "d" not in sp.move({"subs": shape["subs"]}, sp.affine(e=1))


def test_chain_applies_in_order() -> None:
    p = np.array([[1.0, 1.0]])
    out = sp.chain(sp.affine(e=1), sp.about(0, 0, sx=3))(p)      # shift first, then scale
    assert np.allclose(out, [[6, 1]])
    out = sp.chain(sp.about(0, 0, sx=3), sp.affine(e=1))(p)      # scale first, then shift
    assert np.allclose(out, [[4, 1]])


def test_raster_shape_and_coverage() -> None:
    mask = sp.raster(square_shape(5, 5), (30, 20))
    assert mask.dtype == bool
    assert mask.shape == (20, 30)
    assert 100 <= mask.sum() <= 121
    big = sp.raster(square_shape(2, 2), (40, 40), scale=2)
    assert 400 <= big.sum() <= 484


def test_raster_hole_stays_empty() -> None:
    shape = {"subs": sp.parse_d("M0,0 L20,0 20,20 0,20 Z") + sp.parse_d("M5,5 L5,15 15,15 15,5 Z")}
    mask = sp.raster(shape, (30, 30))
    assert mask[2, 2]
    assert not mask[10, 10]


def test_hex_rgb_forms() -> None:
    assert sp.hex_rgb("#abc") == (170, 187, 204)
    assert sp.hex_rgb("abc") == (170, 187, 204)
    assert sp.hex_rgb("#FF8000") == (255, 128, 0)
    assert sp.hex_rgb("ff8000") == (255, 128, 0)


def test_rgb_hex_clamps_rounds_and_round_trips() -> None:
    assert sp.rgb_hex((300, -4, 127.6)) == "#FF0080"
    assert sp.rgb_hex(sp.hex_rgb("#1a2B3c")) == "#1A2B3C"


def test_path_tag_contents() -> None:
    shape = {"subs": sp.parse_d(SQUARE), "fill": "#ABCDEF"}
    tag = sp.path_tag(shape, 1, ' id="x"')
    assert tag.startswith("<path ")
    assert f'd="{sp.to_d(shape["subs"], 1)}"' in tag
    assert 'fill="#ABCDEF"' in tag
    assert ' id="x"' in tag
    assert tag.endswith("/>")
