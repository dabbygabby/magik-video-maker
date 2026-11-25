"""New camera moves in assets/kit/kit.js (crash_zoom, whip_pan, shake, orbits, prop swaps), run in node."""
import pytest

from tests.test_composer import _mini_reel, _tw, run_kit


def _cam(calls, sid="s1"):
    return _tw(calls, f"{sid}-cam", "fromTo")


def test_crash_zoom_three_tweens():
    shot = {"id": "s1", "start": 2.0, "end": 6.0, "camera": {"type": "crash_zoom", "from": 1.0, "to": 1.5, "focus_x": 0.4, "focus_y": 0.3}, "characters": []}
    c = _cam(run_kit(_mini_reel([shot], actors={"s1": {}})))
    assert [x["t"] for x in c] == [2.0, 2.22, 2.52]
    assert [x["to"]["ease"] for x in c] == ["expo.out", "power2.out", "sine.out"]
    assert c[0]["to"]["scale"] == pytest.approx(1.5 * 1.03, abs=1e-3) and c[1]["to"]["scale"] == 1.5
    assert c[0]["from"]["scale"] == 1.0 and c[0]["to"]["transformOrigin"] == "40% 30%"
    assert c[2]["to"]["scale"] == pytest.approx(1.515, abs=1e-3)
    assert c[2]["t"] + c[2]["to"]["duration"] == pytest.approx(6.0, abs=0.01)


def test_crash_zoom_short_shot_fits_and_small_range_uses_amount():
    shot = {"id": "s1", "start": 0.0, "end": 0.4, "camera": {"type": "crash_zoom", "from": 1.0, "to": 1.0}, "characters": []}
    c = _cam(run_kit(_mini_reel([shot], actors={"s1": {}})))
    assert len(c) == 2
    assert c[1]["t"] + c[1]["to"]["duration"] <= 0.4 + 0.01
    assert c[1]["to"]["scale"] == pytest.approx(1.35)


def test_crash_kick_only_in_shaker_groups_without_shake():
    shot = {"id": "s1", "start": 1.0, "end": 4.0, "camera": {"type": "crash_zoom", "from": 1.0, "to": 1.4}, "characters": []}
    reel = _mini_reel([shot], actors={"s1": {}})
    assert not _tw(run_kit(reel), "s1-shake")
    reel["shakers"] = ["s1"]
    k = _tw(run_kit(reel), "s1-shake", "fromTo")
    assert [x["t"] for x in k] == [1.22, 1.27, 1.32, 1.37]
    assert abs(k[0]["to"]["x"]) == 10 and k[-1]["to"]["x"] == 0 and k[-1]["to"]["y"] == 0
    assert k[1]["to"]["x"] == pytest.approx(-0.6 * k[0]["to"]["x"])
    reel["settings"] = {"motion_crash_kick_px": 0}
    assert not _tw(run_kit(reel), "s1-shake")
    shot["camera"]["shake"] = 0.5      # a shot with its own shake gets the shake, not the kick
    reel["settings"] = {}
    assert len(_tw(run_kit(reel), "s1-shake", "fromTo")) > 4


def _whip_shot(fx):
    return {"id": "s1", "start": 0.0, "end": 3.0, "camera": {"type": "whip_pan", "from": 1.1, "to": 1.2, "focus_x": fx}, "characters": []}


@pytest.mark.parametrize("fx,dir", [(0.7, 1), (0.5, 1), (0.3, -1)])
def test_whip_pan_cut_in_lands_from_the_side(fx, dir):
    reel = _mini_reel([_whip_shot(fx)], actors={"s1": {}})
    c = _cam(run_kit(reel))
    travel = min(1080 * 0.9, (1.1 * 1296 - 1080) / 2 - 8)
    # it lands on the shot's opening framing (the drift's start, x -14) from `travel` to the side
    assert c[0]["from"]["x"] == pytest.approx(-14 + dir * travel, abs=0.01) and c[0]["to"]["x"] == -14
    assert c[0]["to"]["ease"] == "expo.out" and c[0]["to"]["duration"] == 0.3 and c[0]["t"] == 0.0
    moves = [x for x in c if "filter" not in x["to"]]
    assert len(moves) == 2 and moves[1]["t"] == 0.3 and moves[1]["from"]["x"] == -14          # then the drift
    # no smear filter on the page: today's CSS blur on the camera
    blur = [x for x in c if "filter" in x["to"]]
    assert blur and blur[0]["from"]["filter"] == "blur(22px)" and blur[0]["to"]["filter"] == "blur(0px)"
    assert not _tw(run_kit(reel), "whip-smear-blur")
    reel["smear"] = True
    calls = run_kit(reel)
    sm = _tw(calls, "whip-smear-blur", "fromTo")
    assert sm and sm[0]["from"]["attr"]["stdDeviation"] == "48 0" and sm[-1]["to"]["attr"]["stdDeviation"] == "0 0"
    assert not [x for x in _cam(calls) if "filter" in x["to"]]


def test_whip_pan_travel_is_capped_by_the_set_edge():
    shot = _whip_shot(0.7)
    shot["camera"]["from"], shot["camera"]["to"] = 1.0, 1.05
    c = _cam(run_kit(_mini_reel([shot], actors={"s1": {}})))
    assert c[0]["from"]["x"] == pytest.approx(-14 + (1.0 * 1296 - 1080) / 2 - 8)


def test_whip_pan_as_continuous_member():
    s1 = {"id": "s1", "start": 0.0, "end": 3.0, "characters": []}
    s2 = {"id": "s2", "start": 3.0, "end": 6.0, "continuous": True, "camera": {"type": "whip_pan", "from": 1.1, "to": 1.2, "focus_x": 0.6}, "characters": []}
    reel = _mini_reel([s1, s2], hosts={"s1": "s1", "s2": "s1"}, actors={"s1": {}}, trans={})
    reel["smear"] = True
    calls = run_kit(reel)
    c = _cam(calls)
    boundary = [x for x in c if x["t"] == 3.0][0]
    assert boundary["to"]["duration"] == 0.3 and boundary["to"]["ease"] == "expo.inOut"
    sm = _tw(calls, "whip-smear-blur", "fromTo")
    assert [x["t"] for x in sm] == [3.0, 3.15]
    assert [x["id"] for x in _tw(calls, "s1-cam", "set")] == ["s1-cam", "s1-cam"]


def test_whip_transition_with_and_without_smear():
    s1 = {"id": "s1", "start": 0.0, "end": 5.0, "characters": []}
    s2 = {"id": "s2", "start": 5.0, "end": 9.0, "characters": []}
    tr = {"s2": {"type": "whip_pan", "dur": 0.35, "overlap": 0.35, "t": 5.0, "from": "s1"}}
    reel = _mini_reel([s1, s2], trans=tr, actors={"s1": {}, "s2": {}})
    a = _tw(run_kit(reel), "s1-in", "fromTo")
    assert a[0]["to"]["filter"].startswith("blur(")
    reel["smear"] = True
    calls = run_kit(reel)
    a, b = _tw(calls, "s1-in", "fromTo"), _tw(calls, "s2-in", "fromTo")
    assert len(a) == 1 and "filter" not in a[0]["to"] and "filter" not in a[0]["from"]
    assert len(b) == 1 and "filter" not in b[0]["to"] and (b[0]["from"]["x"], b[0]["to"]["x"]) == (1080, 0)
    sm = _tw(calls, "whip-smear-blur", "fromTo")
    assert sm and {x["t"] for x in sm} == {5.0, 5.175}


def _shake_reel(shake=0.8, shakers=("s1",), members=False):
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "camera": {"type": "static", "shake": shake}, "characters": []}
    reel = _mini_reel([s1], actors={"s1": {}})
    reel["shakers"] = list(shakers)
    return reel


def test_shake_is_deterministic_bounded_and_ends_at_zero():
    c1 = _tw(run_kit(_shake_reel()), "s1-shake", "fromTo")
    c2 = _tw(run_kit(_shake_reel()), "s1-shake", "fromTo")
    assert c1 == c2 and 18 <= len(c1) <= 22                      # 4 s at 5 hz
    for x in c1:
        assert abs(x["to"]["x"]) <= 0.8 * 7 + 1e-6 and abs(x["to"]["y"]) <= 0.7 * 0.8 * 7 + 1e-6 and abs(x["to"]["rotation"]) <= 0.8 * 0.6 + 1e-6
    last = c1[-1]
    assert (last["to"]["x"], last["to"]["y"], last["to"]["rotation"]) == (0, 0, 0)
    assert last["t"] + last["to"]["duration"] == pytest.approx(4.0, abs=0.01)
    assert c1[0]["from"] == {"x": 0, "y": 0, "rotation": 0, "transformOrigin": "50% 50%"}


def test_shake_needs_a_shaker_group_and_a_shake():
    assert not _tw(run_kit(_shake_reel(shakers=())), "s1-shake")
    assert not _tw(run_kit(_shake_reel(shake=0)), "s1-shake")


def test_shake_of_a_continuous_member():
    s1 = {"id": "s1", "start": 0.0, "end": 3.0, "characters": []}
    s2 = {"id": "s2", "start": 3.0, "end": 6.0, "continuous": True, "camera": {"type": "static", "shake": 1}, "characters": []}
    reel = _mini_reel([s1, s2], hosts={"s1": "s1", "s2": "s1"}, actors={"s1": {}})
    reel["shakers"] = ["s1"]
    c = _tw(run_kit(reel), "s1-shake", "fromTo")
    assert c and c[0]["t"] == 3.0 and c[-1]["t"] + c[-1]["to"]["duration"] == pytest.approx(6.0, abs=0.01)


def _orbit_reel(dir=1, deg=30, to_angle=None, zoom=1.0, extra_shot=None):
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "camera": {"type": "orbit_right" if dir > 0 else "orbit_left", "from": zoom, "to": zoom},
          "orbit": {"dir": dir, "deg": deg, "from_camera": 0, "to_camera": dir * deg, "to_angle": to_angle}, "characters": []}
    reel = _mini_reel([s1], actors={"s1": {}})
    if to_angle:
        reel["set2"] = ["s1"]
    return reel


def _x(calls, id):
    return _tw(calls, id, "fromTo")


@pytest.mark.parametrize("dir", [1, -1])
def test_orbit_without_second_set_slides_layers_with_parallax(dir):
    calls = run_kit(_orbit_reel(dir=dir, deg=30))
    px = 150 * 30 / 45                                           # 100; the cap at zoom 1.12 is 164.8
    far, mid = _x(calls, "s1-bg-sky"), _x(calls, "s1-bg-mid")
    assert [c["to"]["x"] for c in _x(calls, "s1-bg-far")] == [dir * px]
    assert far[0]["to"]["x"] == dir * px and mid[0]["to"]["x"] == pytest.approx(dir * px * 0.6)
    assert _x(calls, "s1-fr-fg-left")[0]["to"]["x"] == pytest.approx(-dir * px * 1.4)
    assert _x(calls, "s1-fr-fg-right")[0]["to"]["x"] == pytest.approx(-dir * px * 1.4)
    assert far[0]["t"] == 0.0 and far[0]["to"]["duration"] == 4.0 and far[0]["to"]["ease"] == "power2.inOut"
    assert not _x(calls, "s1-bg-ground")                         # under the subject's feet
    assert not _x(calls, "s1-set2") and not _x(calls, "s1-bg2-far")
    cam = _x(calls, "s1-cam")[0]
    assert cam["from"]["scale"] == cam["to"]["scale"] or cam["to"]["scale"] == 1.12
    assert cam["from"]["scale"] == 1.12                          # the minimum orbit zoom
    # the depth drift is skipped for this group: exactly one x tween per layer
    assert len(_x(calls, "s1-bg-sky")) == 1 and len(_x(calls, "s1-fr-fg-left")) == 1


def test_orbit_px_is_capped_by_the_zoom():
    calls = run_kit(_orbit_reel(deg=90))                         # 300 px wanted, 100 + 0.12 * 540 = 164.8 allowed
    assert _x(calls, "s1-bg-far")[0]["to"]["x"] == pytest.approx(164.8, abs=0.01)


def test_orbit_with_second_set_crossfades_and_counter_slides():
    calls = run_kit(_orbit_reel(dir=1, deg=45, to_angle="side"))
    px = 150
    assert _x(calls, "s1-bg-far")[0]["to"]["x"] == pytest.approx(min(px, 164.8))
    p = min(px, 164.8)
    b2 = _x(calls, "s1-bg2-far")[0]
    assert b2["from"]["x"] == pytest.approx(-p) and b2["to"]["x"] == 0 and b2["t"] == 0.0
    assert _x(calls, "s1-bg2-mid")[0]["from"]["x"] == pytest.approx(-p * 0.6)
    assert _x(calls, "s1-fr2-fg-left")[0]["from"]["x"] == pytest.approx(p * 1.4)
    assert not _x(calls, "s1-bg2-ground")
    for id, a, b in (("s1-set2", 0, 1), ("s1-fgset2", 0, 1), ("s1-fgset", 1, 0)):
        c = _x(calls, id)[0]
        assert (c["from"]["opacity"], c["to"]["opacity"]) == (a, b)
        assert c["t"] == pytest.approx(1.2) and c["to"]["duration"] == pytest.approx(1.6) and c["to"]["ease"] == "power1.inOut"


def test_prop_swaps_squash_swap_unsquash():
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "characters": []}
    props = {"s1": {"lamp": {"enter_t": 0, "swaps": [{"t": 1.5, "from": 0, "to": 1}]}}}
    calls = run_kit(_mini_reel([s1], actors={"s1": {}}, props=props))
    pre = "s1-prop-lamp"
    out, inc = _x(calls, pre + "-ov0")[0], _x(calls, pre + "-ov1")[0]
    assert out["t"] == 1.5 and out["to"]["scaleX"] == 0.86 and out["to"]["duration"] == 0.06
    assert inc["t"] == 1.56 and inc["from"]["scaleX"] == 0.86 and inc["to"]["scaleX"] == 1
    assert _tw(calls, pre + "-ov0", "set")[0]["t"] == 1.56 and _tw(calls, pre + "-ov1", "set")[0]["t"] == 1.56
    assert _tw(calls, pre + "-ov1", "set")[0]["to"]["opacity"] == 1
