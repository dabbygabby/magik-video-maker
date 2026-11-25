"""Camera height in the storyboard planner (decision 0041): the rule switches the shot field on, a new height is a cut,
the planner is told each angle's heights, and a height whose set could not be drawn falls back to eye level."""
from __future__ import annotations

import copy

import reelgen.stages.s5_plan as s5
from reelgen import camera_height as ch

from tests.test_series_plan import actor, good, shot  # noqa: F401 - the fixtures below come from there too
from tests.test_series_plan import ctx, job  # noqa: F401


def _raw(height_first="low", height_second="low", tin="continuous"):
    d = good()
    d["shots"][0]["camera_height"] = height_first
    d["shots"][1]["camera_height"] = height_second
    d["shots"][1]["transition_in"] = tin
    for s in d["shots"][2:]:
        s["camera_height"] = "eye"
    return d["shots"]


def test_rule_off_drops_the_height(job, ctx):
    ctx["height_on"] = False
    shots = s5.prepare_series_shots(_raw(), ctx)
    assert all("camera_height" not in s for s in shots)


def test_rule_on_keeps_it_and_a_new_height_is_a_cut(job, ctx):
    ctx["height_on"] = True
    shots = s5.prepare_series_shots(_raw("low", "low"), ctx)
    assert [s["camera_height"] for s in shots[:3]] == ["low", "low", "eye"]
    assert shots[1]["transition_in"] == "continuous"
    assert shots[2]["transition_in"] == "cut" and shots[2].get("auto_cut")          # low -> eye can't be continuous
    shots = s5.prepare_series_shots(_raw("eye", "high"), ctx)
    assert shots[1]["transition_in"] == "cut"


def test_a_failed_height_goes_back_to_eye_level(job, ctx):
    ctx["height_on"] = True
    ctx["height_fallback"] = {("forest", "wide", "low")}
    shots = s5.prepare_series_shots(_raw("low", "low"), ctx)
    assert shots[0]["camera_height"] == "eye" and shots[0]["camera_height_wanted"] == "low"


def test_the_planner_sees_each_angles_heights():
    n = ch.numbers()
    a = {"svg": "sets/forest_wide.svg", "viewbox": [1296, 2304], "ground_y": 1500, "heights_planned": ["high"],
         "heights": {"low": {"svg": "sets/forest_wide_low.svg", "ground_y": 1615, "horizon_y": 1391}}}
    line = s5.heights_line(a, n)
    assert line.startswith("eye (ground_line_y 0.68)")
    assert "low (ground_line_y 0.74; drawn)" in line
    assert "high (ground_line_y 0.64; suggested for this place)" in line


def test_draw_heights_falls_back_and_restages(job, ctx, monkeypatch):
    ctx["height_on"] = True
    data = {"shots": _raw("low", "low", tin="cut"), "emphasis": []}
    shots = s5.check_series(copy.deepcopy(data), ctx)
    assert shots[0]["camera_height"] == "low"
    monkeypatch.setattr(ch, "ensure", lambda *a, **k: {"drawn": [], "failed": {"forest/wide/low": "no"},
                                                       "failed_sets": [("forest", "wide", "low")]})
    rep = s5.draw_heights(job, {}, data, shots, ctx, say=lambda m: None)
    kept = rep.pop("shots")
    assert [s["camera_height"] for s in kept[:2]] == ["eye", "eye"]
    assert rep["fallback"] == [kept[0]["id"], kept[1]["id"]] and rep["failed_sets"] == [["forest", "wide", "low"]]


def test_draw_heights_does_nothing_without_low_or_high(job, ctx, monkeypatch):
    ctx["height_on"] = True
    called = []
    monkeypatch.setattr(ch, "ensure", lambda *a, **k: called.append(1))
    shots = s5.check_series(good(), ctx)
    assert s5.draw_heights(job, {}, good(), shots, ctx) is None and not called
    ctx["height_on"] = False
    assert s5.draw_heights(job, {}, {"shots": _raw()}, _raw(), ctx) is None and not called


def test_the_staging_options_follow_the_rules(job, ctx):
    o = ctx["staging_opts"]
    assert set(ch.ALL_DEFAULTS) <= set(o)
    assert o["height"] == ctx["height_on"]
