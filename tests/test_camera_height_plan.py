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


def _inp(job):
    return s5._inputs(job)


def test_a_height_that_failed_to_draw_is_staged_at_eye_level(job, ctx, monkeypatch):
    ctx["height_on"] = True
    data = {"shots": _raw("low", "low", tin="cut"), "emphasis": []}
    first = s5.stage_answer(job, {}, data, copy.deepcopy(ctx), _inp(job))
    assert first["shots"][0]["camera_height"] == "low" and "camera_heights" not in first
    extras = {"heights": {"drawn": [], "failed": {"forest/wide/low": "no"}, "failed_sets": [["forest", "wide", "low"]]}}
    plan = s5.stage_answer(job, {}, data, ctx, _inp(job), extras=extras, previous=first)
    kept, rep = plan["shots"], plan["camera_heights"]
    assert [s["camera_height"] for s in kept[:2]] == ["eye", "eye"]
    assert rep["fallback"] == [kept[0]["id"], kept[1]["id"]] and rep["failed_sets"] == [["forest", "wide", "low"]]


def test_extras_draw_nothing_without_low_or_high(job, monkeypatch):
    called = []
    monkeypatch.setattr(ch, "draw_sets", lambda *a, **k: called.append(1))
    monkeypatch.setattr(ch, "draw_views", lambda *a, **k: called.append(1))
    monkeypatch.setattr(s5.prop_angles, "draw", lambda *a, **k: ({"looked_at": [], "drawn": [], "failed": {}}, set(), {}))
    job.write_json("plan.json", {"shots": good()["shots"]})
    rep = s5.plan_extras(job, {}, say=lambda m: None)
    assert rep["heights"] is None and not rep["changed"] and not called


def test_the_staging_options_follow_the_rules(job, ctx):
    o = ctx["staging_opts"]
    assert set(ch.ALL_DEFAULTS) <= set(o)
    assert o["height"] == ctx["height_on"]
