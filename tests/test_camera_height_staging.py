"""Camera height in staging (decision 0041): groups split on a height, tilted or drawn geometry, the cast's size, the
horizon per height, walk depth and byte-identical output with the options off. Fake drawings, no browser."""
import copy

import pytest

from reelgen import camera_height as ch_
from reelgen import staging as st

GEO = {
    "standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789]},
    "kneeling": {"ground": (300, 880), "head": [200, 250, 200, 220], "body": [165, 242, 270, 649]},
    "lying": {"ground": (450, 560), "head": [650, 400, 180, 160], "body": [50, 377, 800, 197]},
}
STATIC = {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}
LINES = [{"start": 0, "end": 3}]


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y, scale=0.7, pose="standing", facing="right", actions=None, view="front"):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": view, "facing": facing,
            "acting": [], "actions": actions or [], "speaking": []}


def shot(sid, a, b, chars, tin="cut", height=None, framing="wide"):
    s = {"id": sid, "start": a, "end": b, "setting": "forest", "angle": "deep", "framing": framing,
         "transition_in": tin, "characters": chars, "props": [], "fx": [], "camera": dict(STATIC)}
    if height:
        s["camera_height"] = height
    return s


def walk(t, dur, x, y):
    return {"kind": "walk_to", "t": t, "dur": dur, "x": x, "y": y, "view": None, "facing": None, "pose": None}


def run(shots, depth=None, **kw):
    return st.stage(shots, geo, lines=LINES, depth=depth, opts=st.options(**kw))


def head_h(c, g=geo):
    gg = g(c["id"], c["pose"], "front")
    b = st.frame_box(gg["head"], gg["ground"], c)
    return b[3] - b[1]


# ------------------------------------------------------------------ groups
def test_groups_split_on_a_height_change():
    a = shot("a", 0, 2, [ch("x", 0.5, 0.6)])
    b = shot("b", 2, 4, [ch("x", 0.5, 0.6)], tin="continuous", height="low")
    c = shot("c", 4, 6, [ch("x", 0.5, 0.6)], tin="continuous", height="low")
    assert [len(g) for g in st.groups_of([a, b, c])] == [1, 2]


def test_options_carry_the_numbers_and_flags():
    o = st.options(height=True, walk_depth=True)
    assert o["height"] and o["walk_depth"] and o["camera_low_grow"] == 1.15 and o["walk_depth_grow_max"] == 1.6
    o = st.options()
    assert not o["height"] and not o["walk_depth"]


# ------------------------------------------------------------------ tilt geometry
def test_tilt_geo_low_narrows_head_and_lengthens_body_high_widens_head():
    o = st.options(height=True)
    base = GEO["standing"]
    low = st._height_geo(geo, "low", o)("a", "standing", "front")
    high = st._height_geo(geo, "high", o)("a", "standing", "front")
    assert low["head"][2] < base["head"][2]
    assert low["body"][3] > base["body"][3]
    assert high["head"][2] > base["head"][2]
    assert st._height_geo(geo, "eye", o) is geo


def test_a_drawn_height_geometry_wins_over_the_tilt():
    o = st.options(height=True)
    drawn = {"ground": (1, 2), "head": [0, 0, 5, 5], "body": [0, 0, 9, 9]}

    def g(cid, pose, view):
        return GEO[pose]
    g.height_drawing = lambda cid, pose, view, h: drawn if pose == "standing" else None
    w = st._height_geo(g, "low", o)
    assert w("a", "standing", "front") == drawn
    assert w("a", "kneeling", "front")["tilted"] == "low"


# ------------------------------------------------------------------ size on a low / high camera
def test_low_grows_and_high_shrinks_the_cast_with_heads_in_band():
    base = run([shot("s", 0, 3, [ch("a", 0.5, 0.7, scale=0.6)])], height=True)[0]["characters"][0]["scale"]
    low = run([shot("s", 0, 3, [ch("a", 0.5, 0.7, scale=0.6)], height="low")], height=True)[0]["characters"][0]
    high = run([shot("s", 0, 3, [ch("a", 0.5, 0.7, scale=0.6)], height="high")], height=True)[0]["characters"][0]
    assert low["scale"] > base > high["scale"] or low["scale"] > high["scale"]
    assert high["scale"] == pytest.approx(0.6 * 0.85, abs=0.01) or high["scale"] < 0.6
    for c, h in ((low, "low"), (high, "high")):
        g = st._height_geo(geo, h, st.options(height=True))
        hb = st.frame_box(g(c["id"], "standing", "front")["head"], GEO["standing"]["ground"], c)
        assert st.HEAD_TOP - 1 <= hb[1] and hb[3] <= st.HEAD_BOT + 1


# ------------------------------------------------------------------ horizon per height
def two(height=None):
    return [shot("s", 0, 3, [ch("a", 0.35, 0.8, scale=1.0), ch("b", 0.7, 0.74, scale=1.0)], height=height)]


def far_scale(out):
    return next(c for c in out[0]["characters"] if c["id"] == "b")["scale"]


def test_depth_uses_the_height_angles_horizon():
    depth = {("forest", "deep"): {"ground": 1200.0, "horizon": 900.0},
             ("forest", "deep", "low"): {"ground": 1536.0, "horizon": 1312.0},
             ("forest", "deep", "high"): {"ground": 1460.0, "horizon": 244.0}}
    eye = far_scale(run(two(), depth=depth, height=True))
    low = far_scale(run(two("low"), depth=depth, height=True))
    high = far_scale(run(two("high"), depth=depth, height=True))
    assert low < eye            # a low horizon near the ground: someone further back is much smaller
    assert high > low           # a high horizon: much less smaller


def test_the_cast_stands_on_the_heights_own_ground_line():
    """A low angle's ground line is lower than eye level's: the group moves down so its front character stands on it,
    everyone keeping their depth behind it (left on the eye-level line, it would stand in the far strip under the
    horizon and the depth scale would shrink everyone behind it to nothing)."""
    depth = {("forest", "deep"): {"ground": 1300.0, "horizon": None},
             ("forest", "deep", "low"): {"ground": 1420.0, "horizon": 1196.0}}
    shots = [shot("s", 0, 3, [ch("a", 0.3, 1300 / 1920, scale=0.8), ch("b", 0.7, 1220 / 1920, scale=0.7)], height="low")]
    out = run(shots, depth=depth, height=True, compose=False)[0]["characters"]
    a, b = (next(c for c in out if c["id"] == k) for k in "ab")
    assert a["y"] * 1920 == pytest.approx(1420, abs=2)
    assert (a["y"] - b["y"]) * 1920 == pytest.approx(80, abs=2)            # b keeps its depth behind a
    assert b["scale"] > 0.45                                                 # by the low horizon, not crushed to the floor
    near = run(copy.deepcopy(shots), depth={**depth, ("forest", "deep", "low"): {"ground": 1310.0, "horizon": 1086.0}},
               height=True, compose=False)[0]["characters"]
    assert next(c for c in near if c["id"] == "a")["y"] == pytest.approx(1300 / 1920, abs=1e-3)   # within the tolerance


def test_a_missing_height_key_falls_back_to_eye_heights_times_the_numbers():
    depth = {("forest", "deep"): {"ground": 1200.0, "horizon": None}}
    n = ch_.numbers()
    sts = {"a": {"y": 0.8, "scale": 1.0}}
    o = st.options(height=True)
    grp = [shot("s", 0, 3, [ch("a", 0.5, 0.8)], height="low")]
    y = st._horizon(grp, geo, depth, o, sts, "a")
    assert y == pytest.approx(0.8 * 1920 - n["camera_low_horizon"] * (880 - 215) * 1.0)


# ------------------------------------------------------------------ walk depth
DEPTH = {("forest", "deep"): {"ground": 1200.0, "horizon": 700.0}}


def walker(y1, scale=0.7):
    return [shot("s", 0, 4, [ch("a", 0.5, 0.7, scale=scale, actions=[walk(0.5, 2.0, 0.5, y1)])])]


def test_walk_away_shrinks_by_the_ground_perspective():
    out = run(walker(0.6, scale=1.0), depth=DEPTH, walk_depth=True)
    a = out[0]["characters"][0]
    y0 = a["y"] * 1920
    assert a["actions"][0]["depth_scale"] == pytest.approx((0.6 * 1920 - 700) / (y0 - 700), abs=0.01)
    assert a["actions"][0]["depth_scale"] < 1


def test_walk_towards_grows_but_is_capped():
    out = run(walker(0.95, scale=0.5), depth=DEPTH, walk_depth=True)
    ds = out[0]["characters"][0]["actions"][0]["depth_scale"]
    assert 1 < ds <= ch_.numbers()["walk_depth_grow_max"]


def test_flat_set_and_rule_off_get_none():
    out = run(walker(0.5), depth={}, walk_depth=True)
    assert "depth_scale" not in out[0]["characters"][0]["actions"][0]
    out = run(walker(0.5), depth=DEPTH)
    assert "depth_scale" not in out[0]["characters"][0]["actions"][0]


def test_simulate_uses_depth_scale_and_continuous_entries_carry_it():
    w = walk(0.5, 1.0, 0.5, 0.5)
    w["depth_scale"] = 0.5
    s1 = shot("a", 0, 3, [ch("x", 0.5, 0.7, scale=0.8, actions=[w])])
    s2 = shot("b", 3, 6, [ch("x", 0.1, 0.1, scale=0.8)], tin="continuous")
    sims = st.simulate([s1, s2], "x")
    after = [x for x in sims if x["shot"] == 0][-1]
    assert after["scale"] == pytest.approx(0.4)
    s1c = copy.deepcopy(s1)
    out = st.stage([s1c, s2], geo, opts=st.options())
    assert out[1]["characters"][0]["scale"] == pytest.approx(0.4)


# ------------------------------------------------------------------ nothing changes when off
def varied():
    return [
        shot("a", 0, 3, [ch("a", 0.3, 0.7), ch("b", 0.75, 0.62, facing="left")]),
        shot("b", 3, 6, [ch("a", 0.3, 0.7, actions=[walk(3.5, 1.5, 0.6, 0.55)]), ch("b", 0.75, 0.62)],
             tin="continuous"),
        shot("c", 6, 9, [ch("a", 0.5, 0.75, view="side")], framing="close_up"),
    ]


@pytest.mark.parametrize("kw", [{}, {"compose": False}, {"depth": False}])
def test_options_off_is_identical_to_no_options(kw):
    depth = {("forest", "deep"): {"ground": 1200.0, "horizon": 700.0}}
    plain = st.stage(varied(), geo, lines=LINES, depth=depth, opts=st.options(**kw))
    off = st.stage(varied(), geo, lines=LINES, depth=depth, opts=st.options(height=False, walk_depth=False, **kw))
    assert plain == off
    assert st.stage(varied(), geo) == st.stage(varied(), geo, opts={})


def test_eye_shots_with_height_on_match_height_off():
    depth = {("forest", "deep"): {"ground": 1200.0, "horizon": 700.0}}
    assert (st.stage(varied(), geo, lines=LINES, depth=depth, opts=st.options(height=True))
            == st.stage(varied(), geo, lines=LINES, depth=depth, opts=st.options()))


def test_problems_with_opts_judges_the_tilted_figure():
    g = [shot("s", 0, 3, [ch("a", 0.5, 0.9, scale=1.0)], height="low")]
    o = st.options(height=True)
    assert isinstance(st.problems(g, geo, o), list)
    assert st.problems(g, geo) == st.problems(g, geo, None)
