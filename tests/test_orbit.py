"""reelgen.orbit: the camera circles round the subject and the drawings follow it (decision 0035). Pure functions."""
import copy

import pytest

from reelgen import orbit

ALL = ["front", "three_quarter", "side", "back"]
CAMS = {("forest", "wide"): "front", ("forest", "q"): "three_quarter", ("forest", "side"): "side",
        ("forest", "reverse"): "reverse", ("forest", "same"): "front", ("forest", "q_left"): "three_quarter_left"}


def ease_inv(y):
    """The progress at which the eased camera has done `y` of its move."""
    return (y / 2) ** 0.5 if y < 0.5 else 1 - (2 * (1 - y)) ** 0.5 / 2


def char(cid="mohit", heading="camera", **kw):
    c = {"id": cid, "pose": "standing", "view": "front", "facing": "right", "heading": heading, "x": 0.5, "y": 0.6,
         "scale": 1.0, "actions": []}
    c.update(kw)
    return c


def shot(sid, a, b, typ="orbit_right", chars=None, tin="cut", angle="wide", **kw):
    s = {"id": sid, "start": a, "end": b, "setting": "forest", "angle": angle, "camera_angle": CAMS[("forest", angle)],
         "transition_in": tin, "camera": {"type": typ, "from": 1.0, "to": 1.2, "focus_x": 0.5, "focus_y": 0.5},
         "characters": [char()] if chars is None else chars}
    s.update(kw)
    return s


def autos(c):
    return [a for a in c["actions"] if a.get("auto") == "orbit"]


def test_ease_is_power2_in_out():
    assert orbit.ease(0) == 0 and orbit.ease(1) == 1 and orbit.ease(0.5) == 0.5
    assert orbit.ease(0.25) == pytest.approx(0.125) and orbit.ease(0.75) == pytest.approx(0.875)
    assert orbit.ease(-1) == 0 and orbit.ease(2) == 1


def test_target_picks_the_nearest_drawn_angle_round_the_right_way():
    assert orbit.target("forest", "wide", 1, CAMS) == (45.0, "q")
    assert orbit.target("forest", "wide", -1, CAMS) == (45.0, "q_left")


def test_target_ignores_same_camera_and_too_far_angles_and_the_other_direction():
    only = {("forest", "wide"): "front", ("forest", "same"): "front", ("forest", "reverse"): "reverse"}
    assert orbit.target("forest", "wide", 1, only) == (30.0, None)
    assert orbit.target("forest", "wide", 1, only, default_deg=25) == (25.0, None)
    left_only = {("forest", "wide"): "front", ("forest", "q_left"): "three_quarter_left"}
    assert orbit.target("forest", "wide", 1, left_only) == (30.0, None)
    near = {("forest", "wide"): "front", ("forest", "x"): "front", ("other", "q"): "three_quarter"}
    assert orbit.target("forest", "wide", 1, near) == (30.0, None)             # another setting's angle is no target


def test_target_is_measured_from_the_shots_own_angle():
    assert orbit.target("forest", "q", 1, CAMS) == (45.0, "side")
    assert orbit.target("forest", "side", -1, CAMS) == (45.0, "q")


def test_cam_deg_follows_the_orbit_the_shot_sits_at_or_the_camera_after_one():
    s = shot("a", 0, 4)
    orbit.plan([s], CAMS, {})
    assert orbit.cam_deg(s, 0) == 0 and orbit.cam_deg(s, 4) == 45 and orbit.cam_deg(s, 2) == pytest.approx(22.5)
    assert orbit.cam_deg(s, 1) == pytest.approx(45 * 0.125)
    assert orbit.cam_deg(shot("b", 0, 1, "static", angle="q"), 0.5) == 45
    assert orbit.cam_deg({"camera_deg": -30, "camera_angle": "front"}, 0) == -30
    assert orbit.cam_deg({}, 0) == 0


@pytest.mark.parametrize("heading,cam,expect", [
    (0, 0, ("front", None)), (0, 22, ("front", None)), (0, 22.5, ("three_quarter", "left")),
    (0, -40, ("three_quarter", "right")), (90, 0, ("side", "right")), (-90, 0, ("side", "left")),
    (0, 180, ("back", None)), (180, 0, ("back", None)), (0, 67.5, ("side", "left")), (170, -170, ("front", None)),
])
def test_view_at_matches_camera_angles_view_for(heading, cam, expect):
    assert orbit.view_at(heading, cam) == expect


def test_view_at_agrees_with_view_for_on_the_named_cameras():
    from reelgen import camera_angles as ca
    for h in ca.HEADINGS:
        for c in ca.CAMERAS:
            assert orbit.view_at(ca.HEADINGS[h], ca.CAMERAS[c]) == ca.view_for(h, c)


def test_a_character_facing_the_camera_swaps_to_three_quarter_at_22_degrees():
    s = shot("a", 0, 4)
    orbit.plan([s], CAMS, {"mohit": ALL})
    assert s["orbit"] == {"dir": 1, "deg": 45.0, "from_camera": 0.0, "to_camera": 45.0, "to_angle": "q"}
    (a,) = autos(s["characters"][0])
    assert a["kind"] == "turn" and a["view"] == "three_quarter" and a["facing"] == "left" and a["heading"] == "camera"
    assert a["t"] == pytest.approx(4 * ease_inv(0.5), abs=0.01)           # the camera is at 22.5 degrees halfway
    assert {"dur", "x", "y", "pose", "hand", "to"} <= set(a) and a["dur"] is None


def test_orbit_left_turns_the_other_way():
    s = shot("a", 0, 4, "orbit_left")
    orbit.plan([s], CAMS, {"mohit": ALL})
    assert s["orbit"]["dir"] == -1 and s["orbit"]["to_camera"] == -45 and s["orbit"]["to_angle"] == "q_left"
    (a,) = autos(s["characters"][0])
    assert a["view"] == "three_quarter" and a["facing"] == "right"


def test_a_long_orbit_swaps_twice_at_the_eased_times():
    cams = {("forest", "wide"): "front", ("forest", "side"): "side"}
    s = shot("a", 0, 4)
    orbit.plan([s], cams, {"mohit": ALL})
    a, b = autos(s["characters"][0])
    assert (a["view"], b["view"]) == ("three_quarter", "side") and a["facing"] == b["facing"] == "left"
    assert a["t"] == pytest.approx(4 * ease_inv(0.25), abs=0.01) and b["t"] == pytest.approx(4 * ease_inv(0.75), abs=0.01)


def test_a_character_without_the_drawing_keeps_the_nearest_one_so_nothing_swaps():
    s = shot("a", 0, 4)
    orbit.plan([s], CAMS, {"mohit": ["front"]})
    assert autos(s["characters"][0]) == []
    s = shot("a", 0, 4)
    orbit.plan([s], CAMS, {})                                                # unknown character: front only
    assert autos(s["characters"][0]) == []


def test_front_and_back_keep_the_facing():
    s = shot("a", 0, 4, chars=[char(heading="away", facing="left")])
    orbit.plan([s], {("forest", "wide"): "front", ("forest", "side"): "side"}, {"mohit": ALL})
    acts = autos(s["characters"][0])
    assert [(a["view"], a["facing"]) for a in acts] == [("side", "right")]    # back -> side at 112.5 degrees round
    s = shot("a", 0, 4, chars=[char(heading="away", facing="left")])
    orbit.plan([s], CAMS, {"mohit": ALL})
    assert autos(s["characters"][0]) == []                                    # still the back at 45 degrees


def test_non_standing_walking_and_headingless_characters_are_left_alone():
    walk = {"kind": "walk_to", "t": 1.0, "dur": 1.0, "x": 0.6, "y": 0.6, "view": None, "facing": None}
    s = shot("a", 0, 4, chars=[char("k", pose="kneeling"), char("w", actions=[walk]), char("n", heading=None),
                               char("m")])
    orbit.plan([s], CAMS, {c: ALL for c in "kwnm"})
    assert [bool(autos(c)) for c in s["characters"]] == [False, False, False, True]
    assert s["characters"][1]["actions"] == [walk]


def test_continuous_shots_after_an_orbit_get_the_end_camera_and_repicked_drawings():
    a = shot("a", 0, 4)
    b = shot("b", 4, 7, "static", tin="continuous", chars=[char(actions=[
        {"kind": "turn", "t": 5.0, "view": "front", "facing": "right", "heading": "camera"}])])
    c = shot("c", 7, 9, "static", tin="cut", angle="q")
    orbit.plan([a, b, c], CAMS, {"mohit": ALL})
    assert "camera_deg" not in a and b["camera_deg"] == 45 and "camera_deg" not in c and "orbit" not in b
    ch = b["characters"][0]
    assert (ch["view"], ch["facing"]) == ("three_quarter", "left")
    assert (ch["actions"][0]["view"], ch["actions"][0]["facing"]) == ("three_quarter", "left")


def test_groups_without_an_orbit_are_not_touched():
    shots = [shot("a", 0, 3, "push_in"), shot("b", 3, 5, "drift", tin="continuous"), shot("c", 5, 8)]
    before = copy.deepcopy(shots[:2])
    orbit.plan(shots, CAMS, {"mohit": ALL})
    assert shots[:2] == before and "orbit" in shots[2]


def test_a_second_orbit_in_a_group_is_parallax_only_and_starts_where_the_first_ended():
    a, b = shot("a", 0, 4), shot("b", 4, 8, tin="continuous")
    orbit.plan([a, b], CAMS, {"mohit": ALL})
    assert a["orbit"]["to_angle"] == "q" and b["orbit"]["to_angle"] is None
    assert b["orbit"]["from_camera"] == 45 and b["orbit"]["to_camera"] == 45 + orbit.ORBIT_DEG
    assert b["characters"][0]["view"] == "three_quarter"                      # re-picked for where the camera is


def test_the_characters_own_mid_orbit_turn_is_repicked_and_not_doubled():
    turn = {"kind": "turn", "t": 2.0, "dur": None, "view": "front", "facing": "right", "heading": "left"}
    s = shot("a", 0, 3, chars=[char(actions=[turn])])
    orbit.plan([s], CAMS, {"mohit": ALL})
    c = s["characters"][0]
    own = next(a for a in c["actions"] if a is turn)
    assert own["view"] == "back" and "auto" not in own                         # facing left, the camera at 35 degrees
    times = [a["t"] for a in autos(c)]
    assert times and all(not 2.0 <= t < 2.15 for t in times)
    assert all(a["t"] <= 3 - orbit.NEAR_END for a in autos(c))


def test_prune_undoes_everything_once_the_shot_is_no_longer_an_orbit():
    a, b = shot("a", 0, 4), shot("b", 4, 7, "static", tin="continuous")
    orbit.plan([a, b], CAMS, {"mohit": ALL})
    assert a["characters"][0]["actions"] and "camera_deg" in b
    a["camera"]["type"] = "static"                                             # staging calmed it
    orbit.prune([a, b], {"mohit": ALL})
    assert "orbit" not in a and autos(a["characters"][0]) == [] and "camera_deg" not in b
    assert (b["characters"][0]["view"], a["characters"][0]["actions"]) == ("front", [])


def test_prune_keeps_a_shot_that_is_still_an_orbit():
    a = shot("a", 0, 4)
    orbit.plan([a], CAMS, {"mohit": ALL})
    before = copy.deepcopy(a)
    orbit.prune([a])
    assert a == before
