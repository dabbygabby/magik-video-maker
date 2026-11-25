"""Camera height (decision 0041): the height a shot picks, the fallback, the set lines per height, the tilt that
foreshortens every figure, and the rulebook settings behind them."""
from __future__ import annotations

import pytest

from reelgen import camera_height as ch
from reelgen import rulebook


ANGLE = {"svg": "sets/room_wide.svg", "viewbox": [1296, 2304], "ground_y": 1500}
FIG = {"ground": (300, 880), "head": [220, 100, 160, 200], "body": [180, 90, 240, 790]}


def test_height_of_defaults_to_eye():
    assert ch.height_of({}) == "eye"
    assert ch.height_of({"camera_height": "low"}) == "low"
    assert ch.height_of({"camera_height": "sideways"}) == "eye"
    assert ch.height_of(None) == "eye"


def test_normalize_off_drops_the_field_and_on_keeps_or_falls_back():
    shots = [{"id": "a", "setting": "room", "angle": "wide", "camera_height": "low"},
             {"id": "b", "setting": "room", "angle": "wide", "camera_height": "bogus"},
             {"id": "c", "setting": "room", "angle": "wide"}]
    off = ch.normalize([dict(s) for s in shots], on=False)
    assert all("camera_height" not in s for s in off)
    on = ch.normalize([dict(s) for s in shots], on=True)
    assert [s["camera_height"] for s in on] == ["low", "eye", "eye"]
    back = ch.normalize([dict(s) for s in shots], on=True, fallback={("room", "wide", "low")})
    assert back[0]["camera_height"] == "eye" and back[0]["camera_height_wanted"] == "low"


def test_set_lines_follow_the_height():
    n = ch.numbers()
    low, high = ch.set_spec(ANGLE, "low", n), ch.set_spec(ANGLE, "high", n)
    # a low camera: the ground line drops and the horizon sits just above it (more ceiling or sky shows)
    assert low["ground_y"] > ANGLE["ground_y"]
    assert low["ground_y"] - low["horizon_y"] == pytest.approx(n["camera_low_horizon"] * n["camera_eye_px"], abs=0.2)
    # a high camera: the horizon is far up (more floor shows), above every head
    assert high["horizon_y"] < low["horizon_y"]
    assert high["ground_y"] - high["horizon_y"] > n["camera_eye_px"]
    assert ch.ground_line(ANGLE, "eye", n) == pytest.approx((1500 - 192) / 1920, abs=1e-3)
    assert ch.ground_line(ANGLE, "low", n) > ch.ground_line(ANGLE, "eye", n) > ch.ground_line(ANGLE, "high", n)


def test_a_drawn_height_gives_its_own_lines():
    a = dict(ANGLE, heights={"low": {"svg": "sets/room_wide_low.svg", "ground_y": 1600, "horizon_y": 1400}})
    lines = ch.depth_lines([{"id": "room", "angles": {"wide": a}}])
    assert lines[("room", "wide", "low")] == {"ground": 1600 - 192, "horizon": 1400 - 192}
    spec = ch.set_spec(a, "high", ch.numbers())                 # not drawn: where it will be drawn
    assert lines[("room", "wide", "high")]["horizon"] == pytest.approx(spec["horizon_y"] - 192)


def test_set_horizon_is_read_from_the_ground_group():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304"><g id="sky"/><g id="far"/><g id="mid"/>'
           '<g id="ground" data-ground-y="1615" data-horizon-y="1391"><rect width="9" height="9"/></g></svg>')
    assert ch.set_horizon_y(svg) == 1391
    assert ch.set_horizon_y(svg.replace(' data-horizon-y="1391"', "")) is None


def test_needed_sets_and_views_only_for_what_the_shots_show():
    bible_sets = [{"id": "room", "angles": {"wide": ANGLE, "door": dict(ANGLE, svg="sets/room_door.svg")}}]
    shots = [{"id": "a", "setting": "room", "angle": "wide", "camera_height": "low",
              "characters": [{"id": "ravi", "view": "front", "pose": "standing",
                              "actions": [{"kind": "turn", "view": "side"}]},
                             {"id": "mira", "view": "front", "pose": "kneeling", "actions": []}]},
             {"id": "b", "setting": "room", "angle": "door", "camera_height": "eye", "characters": []}]
    assert ch.needed_sets(shots, bible_sets) == {("room", "wide"): ["low"]}
    chars = [{"id": "ravi", "svg": "characters/ravi.svg", "views": {"side": {"svg": "characters/ravi_side.svg"}}},
             {"id": "mira", "svg": "characters/mira.svg"}]
    assert ch.needed_views(shots, chars) == {"ravi": [("front", "low"), ("side", "low")]}   # a kneeler keeps its pose
    chars[0]["heights"] = {"low": {"front": {"svg": "characters/ravi_front_low.svg"}}}
    assert ch.needed_views(shots, chars) == {"ravi": [("side", "low")]}


def test_tilt_foreshortens_a_figure_from_below_and_above():
    n = ch.numbers()
    low, high = ch.tilt_geo(FIG, "low", n), ch.tilt_geo(FIG, "high", n)
    # from below: taller, with a narrower (smaller) head; the feet stay on the ground point
    assert low["body"][3] > FIG["body"][3] and low["head"][2] < FIG["head"][2]
    assert low["body"][1] + low["body"][3] == pytest.approx(FIG["body"][1] + FIG["body"][3], abs=0.5)
    # from above: shorter, with a wider (bigger) head, and the head lower down the drawing
    assert high["body"][3] < FIG["body"][3] and high["head"][2] > FIG["head"][2]
    assert high["head"][1] > FIG["head"][1]
    assert ch.tilt_geo(FIG, "eye", n) is FIG


def test_tilt_matches_chrome():
    # measured in the renderer's Chrome on a 600x900 box with transform-origin 300px 880px (decision 0041): a 200 px bar
    # at y 100 shows 183.7 px wide at y 40.1 from below, 216.0 px wide at y 185.1 from above
    n = ch.numbers()
    for h, (top, width) in {"low": (40.1, 183.7), "high": (185.1, 216.0)}.items():
        (x0, y0), (x1, _) = ch.tilt_point(-100, 100 - 880, h, n), ch.tilt_point(100, 100 - 880, h, n)
        assert 880 + y0 == pytest.approx(top, abs=0.5) and x1 - x0 == pytest.approx(width, abs=0.5)
    assert ch.tilt_css("low", n, 0.9) == "perspective(1944.0px) rotateX(12deg) scaleY(1.2)"
    assert ch.tilt_css("high", n) == "perspective(2160.0px) rotateX(-14deg) scaleY(0.85)"
    assert ch.tilt_css("eye", n) is None


def _measure(box, head):
    return {"bbox": box, "parts": {"head": head}}


def test_view_problems_check_the_head_size_by_height():
    n = ch.numbers()
    eye = _measure([180, 90, 240, 790], [220, 100, 160, 200])
    svg = '<svg><path fill="#aa5533"/></svg>'
    smaller = _measure([180, 60, 240, 820], [230, 70, 140, 180])
    bigger = _measure([170, 160, 260, 720], [205, 160, 190, 230])
    assert ch.view_problems("low", eye, smaller, svg, svg, n) == []
    assert any("smaller" in p for p in ch.view_problems("low", eye, bigger, svg, svg, n))
    assert ch.view_problems("high", eye, bigger, svg, svg, n) == []
    assert any("bigger" in p for p in ch.view_problems("high", eye, smaller, svg, svg, n))
    off_ground = _measure([180, 60, 240, 780], [230, 70, 140, 180])
    assert any("ground line" in p for p in ch.view_problems("low", eye, off_ground, svg, svg, n))
    other = '<svg><path fill="#00ff00"/><path fill="#0000ff"/></svg>'
    assert any("colours" in p for p in ch.view_problems("low", eye, smaller, svg, other, n))


def test_the_rulebook_holds_the_numbers():
    """The code's defaults are the draft's settings, each under its rule (decision 0041)."""
    book = rulebook.draft()
    by_rule = {ch.RULE: ch.DEFAULTS, ch.VIEWS_RULE: ch.VIEW_DEFAULTS, ch.WALK_RULE: ch.WALK_DEFAULTS}
    for rid, defaults in by_rule.items():
        r = rulebook.rule(book, rid)
        got = {s["key"]: s["value"] for s in r["settings"]}
        assert got == pytest.approx(defaults), rid
    rulebook.validate(book)
    # the new prompt slots exist in the draft
    assert "studio_design_plan.camera-heights" in book["sections"] and "s4_height_svg.drawing" in book["sections"]
