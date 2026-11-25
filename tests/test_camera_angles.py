"""Camera angles pick the drawing (decision 0031): a set angle's camera, a character's heading in the place, and the
view + mirroring code works out from the two."""
from __future__ import annotations

import pytest

from reelgen import camera_angles as ca
from reelgen.stages import s5_plan
from reelgen.studio import story_design


def test_a_set_angle_names_its_camera_or_its_name_says_it():
    assert ca.camera_of("wide", {"camera": "side"}) == "side"
    assert ca.camera_of("wide", {}) == "front" and ca.camera_of("wide", None) == "front"
    assert ca.camera_of("reverse", {}) == "reverse" and ca.camera_of("from_behind", {}) == "reverse"
    assert ca.camera_of("desk_side", {}) == "side" and ca.camera_of("side_left", {}) == "side_left"
    assert ca.camera_of("sofa_45", {}) == "three_quarter" and ca.camera_of("three_quarter_left", {}) == "three_quarter_left"
    assert ca.camera_of("odd", {"camera": "upside_down"}) == "front"        # unknown: read from the name


@pytest.mark.parametrize("heading,camera,expect", [
    ("camera", "front", ("front", None)),
    ("camera_right", "front", ("three_quarter", "right")),
    ("right", "front", ("side", "right")),
    ("left", "front", ("side", "left")),
    ("away", "front", ("back", None)),
    ("right", "side", ("front", None)),              # facing the side camera
    ("camera", "side", ("side", "left")),            # facing the front camera, seen from the right
    ("away", "side", ("side", "right")),
    ("camera", "three_quarter", ("three_quarter", "left")),
    ("right", "reverse", ("side", "left")),          # the reverse flips left and right
    ("away", "reverse", ("front", None)),
    ("camera", "side_left", ("side", "right")),
])
def test_heading_and_camera_give_the_drawing(heading, camera, expect):
    assert ca.view_for(heading, camera) == expect


def test_two_people_facing_each_other_read_right_from_every_camera():
    for cam in ("front", "three_quarter", "side", "reverse"):
        (va, fa), (vb, fb) = ca.view_for("right", cam), ca.view_for("left", cam)
        if va == vb == "side":
            assert {fa, fb} == {"left", "right"}                       # profiles face each other


def test_a_missing_drawing_falls_back_to_the_nearest():
    assert ca.drawn("back", ["front", "three_quarter"]) == "three_quarter"
    assert ca.drawn("side", ["front"]) == "front" and ca.drawn("back", ["front", "side", "back"]) == "back"


def _shot(**chars) -> dict:
    return {"id": "s1", "setting": "room", "angle": "side_view", "characters": [
        {"id": cid, "pose": c.get("pose", "standing"), "view": "front", "facing": "right", "heading": c.get("heading"),
         "actions": c.get("actions", [])} for cid, c in chars.items()]}


def test_apply_sets_views_from_headings_and_leaves_the_rest():
    cams = {("room", "side_view"): "side"}
    have = {"ravi": ["front", "three_quarter", "side", "back"], "mina": ["front"]}
    s = _shot(ravi={"heading": "camera", "actions": [{"kind": "turn", "t": 1.0, "heading": "right"}]},
              mina={"heading": "camera"}, guest={})
    [out] = ca.apply([s], cams, have)
    ravi, mina, guest = out["characters"]
    assert out["camera_angle"] == "side"
    assert (ravi["view"], ravi["facing"]) == ("side", "left")
    assert (ravi["actions"][0]["view"], ravi["actions"][0].get("facing")) == ("front", None)
    assert mina["view"] == "front" and mina["facing"] == "left"              # no side drawing: the nearest she has
    assert (guest["view"], guest["facing"]) == ("front", "right")            # no heading: as planned


def test_a_seated_character_keeps_its_pose_drawing():
    [out] = ca.apply([_shot(ravi={"heading": "right", "pose": "sitting"})], {("room", "side_view"): "front"},
                     {"ravi": ["front", "side"]})
    assert out["characters"][0]["view"] == "front" and out["characters"][0]["facing"] == "right"


def test_the_planner_gets_each_angles_camera_and_the_headings():
    vars_ctx = {"settings": [{"id": "room", "angles": {"wide": {"description": "d", "ground_y": 1500},
                                                       "side_view": {"description": "s", "ground_y": 1500, "camera": "side"}}}]}
    assert ca.angle_lines(vars_ctx["settings"]) == {("room", "wide"): "front", ("room", "side_view"): "side"}
    assert s5_plan.HEADINGS == list(ca.HEADINGS) and "side" in s5_plan.VIEWS and "back" in s5_plan.VIEWS
    turn = s5_plan.normalize_series_shots([{"id": "s", "start": 0, "end": 2, "characters": [
        {"id": "ravi", "heading": "none", "actions": [{"kind": "turn", "t": 1, "heading": "left", "view": "none",
                                                       "facing": "none", "x": 0, "y": 0}]}], "props": []}])
    c = turn[0]["characters"][0]
    assert c["heading"] is None and c["actions"][0]["heading"] == "left" and c["actions"][0]["x"] is None


def test_the_sets_plan_carries_the_camera():
    plan = {"poses": [], "props": [], "views": [], "angles": [
        {"setting": "room", "name": "wide", "description": "d", "brief": "b", "ground_y": 1500, "camera": "front"},
        {"setting": "room", "name": "talk", "description": "d", "brief": "b", "ground_y": 1500, "camera": "side"},
        {"setting": "room", "name": "reverse", "description": "d", "brief": "b", "ground_y": 1500}]}
    from pathlib import Path
    spec = story_design._to_spec(plan, Path("/tmp/x/bible.json"))
    assert {k: v["camera"] for k, v in spec["angles"]["room"].items()} == {"wide": "front", "talk": "side",
                                                                          "reverse": "reverse"}
    assert story_design.PLAN_SCHEMA["properties"]["angles"]["items"]["properties"]["camera"]["enum"] == list(ca.CAMERAS)
