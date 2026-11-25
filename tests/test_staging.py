"""reelgen.staging: simulated group staging (no browser, fake drawings)."""
import pytest

from reelgen import staging as st

GEO = {
    "standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789]},
    "kneeling": {"ground": (300, 880), "head": [200, 250, 200, 220], "body": [165, 242, 270, 649]},
    "lying": {"ground": (450, 560), "head": [650, 400, 180, 160], "body": [50, 377, 800, 197]},
}


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y, scale=0.7, pose="standing", facing="right", actions=None):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": "front", "facing": facing,
            "acting": [], "actions": actions or [], "speaking": []}


def shot(sid, a, b, chars, tin="cut", framing="medium", cam=None):
    return {"id": sid, "start": a, "end": b, "setting": "forest", "angle": "low", "framing": framing,
            "transition_in": tin, "characters": chars, "props": [], "fx": [],
            "camera": cam or {"type": "drift", "from": 1.0, "to": 1.04, "focus_x": 0.5, "focus_y": 0.5}}


def walk(t, dur, x, y):
    return {"kind": "walk_to", "t": t, "dur": dur, "x": x, "y": y, "view": None, "facing": None, "pose": None}


def kneel(t):
    return {"kind": "pose_to", "t": t, "dur": None, "x": None, "y": None, "view": None, "facing": None,
            "pose": "kneeling"}


def test_cam_states_mirror_kit():
    a, b = st.cam_states({"type": "push_in", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.25})
    assert a[0] == 1.0 and b[0] == pytest.approx(1.08) and a[2] == 480
    a, b = st.cam_states({"type": "drift", "from": 1.2, "to": 1.2})
    assert (a[0], b[0], a[3], b[3]) == (1.04, 1.06, -14, 14)
    a, b = st.cam_states({"type": "pan_left", "from": 1.0, "to": 1.0})
    assert a[0] == 1.1 and a[3] == pytest.approx(-43.2) and b[3] == pytest.approx(43.2)
    assert st.on_screen([540, 960, 540, 960], (1.5, 540, 960, 0, 0)) == [540, 960, 540, 960]


def test_groups_follow_continuous_same_angle():
    s = [shot("a", 0, 2, []), shot("b", 2, 4, [], tin="continuous"), shot("c", 4, 6, [], tin="cut")]
    assert [[x["id"] for x in g] for g in st.groups_of(s)] == [["a", "b"], ["c"]]


def test_kneeler_walks_to_the_head_of_someone_lying():
    d = shot("d", 0, 3, [ch("mohit", 0.2, 0.6), ch("kavita", 0.55, 0.62, pose="lying")])
    e = shot("e", 3, 6, [ch("mohit", 0.2, 0.6, actions=[walk(3.1, 0.8, 0.4, 0.66), kneel(4.0)]),
                         ch("kavita", 0.55, 0.62, pose="lying")], tin="continuous", framing="close_up",
             cam={"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": 0.5, "focus_y": 0.5})
    out = st.stage([d, e], geo)
    m = next(c for c in out[1]["characters"] if c["id"] == "mohit")
    w = next(a for a in m["actions"] if a["kind"] == "walk_to")
    k = next(c for c in out[1]["characters"] if c["id"] == "kavita")
    # her head is right of her middle, so he kneels at her shoulder, just left of it, on her ground line,
    # facing right (towards her head)
    head_x = (k["x"] * 1080 + (650 + 90 - 450) * k["scale"]) / 1080
    assert w["y"] == pytest.approx(k["y"] - 0.004, abs=1e-3) and k["x"] < w["x"] < head_x
    assert m["facing"] == "right" and not any(a["kind"] == "turn" and a["facing"] == "left" for a in m["actions"])
    # the close-up is aimed at the two of them and zooms past the old 1.35 limit, heads still in band and frame
    cam = out[1]["camera"]
    assert cam["to"] > 1.35 and 0.3 < cam["focus_x"] < 0.9
    assert st.problems(st.groups_of(out)[0], geo) == []


def test_kneeling_from_the_start_is_placed_and_faces_her():
    s = shot("s", 0, 3, [ch("mohit", 0.15, 0.5, pose="kneeling"), ch("kavita", 0.5, 0.52, pose="lying",
                                                                          facing="left")])
    out = st.stage([s], geo)
    m, k = out[0]["characters"]
    # facing left mirrors her: her head is now left of her middle, so he kneels at her shoulder just right of
    # the head, facing left (towards it)
    assert m["x"] < k["x"] and m["facing"] == "left" and m["y"] == pytest.approx(k["y"] - 0.004, abs=1e-3)


def test_body_cut_by_the_frame_edge_slides_in():
    out = st.stage([shot("s", 0, 3, [ch("mohit", 0.02, 0.6)])], geo)
    c = out[0]["characters"][0]
    assert c["x"] > 0.02 and st.problems(st.groups_of(out)[0], geo) == []


def test_walk_into_the_caption_band_moves_the_group_up():
    s = shot("s", 0, 4, [ch("mohit", 0.5, 0.6, actions=[walk(0.5, 1.0, 0.5, 1.15)])])
    out = st.stage([s], geo)
    w = out[0]["characters"][0]["actions"][0]
    assert w["y"] < 1.15 and st.problems(st.groups_of(out)[0], geo) == []


def test_continuous_entries_are_synced_to_where_the_actor_is():
    d = shot("d", 0, 3, [ch("mohit", 0.3, 0.6, actions=[walk(1, 1, 0.6, 0.62)])])
    e = shot("e", 3, 6, [ch("mohit", 0.1, 0.9, scale=1.3)], tin="continuous")
    out = st.stage([d, e], geo)
    m = out[1]["characters"][0]
    w = out[0]["characters"][0]["actions"][0]
    assert (m["x"], m["y"], m["scale"]) == (w["x"], w["y"], out[0]["characters"][0]["scale"])


def test_wide_shots_keep_the_planned_camera():
    cam = {"type": "pan_right", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}
    out = st.stage([shot("s", 0, 3, [ch("mohit", 0.5, 0.6)], framing="wide", cam=dict(cam))], geo)
    assert out[0]["camera"] == cam


def test_kneel_waits_for_the_walk_and_people_dont_overlap():
    s = shot("s", 0, 4, [ch("mohit", 0.2, 0.5, actions=[kneel(1.0), walk(1.0, 0.8, 0.5, 0.5)]),
                         ch("kavita", 0.45, 0.52, pose="lying"), ch("villager_1", 0.85, 0.5)])
    out = st.stage([s], geo)
    m = out[0]["characters"][0]
    w = next(a for a in m["actions"] if a["kind"] == "walk_to")
    k = next(a for a in m["actions"] if a["kind"] == "pose_to")
    assert k["t"] == pytest.approx(w["t"] + w["dur"])
    # he kneels at her head; the villager standing there steps aside instead of overlapping him
    v = out[0]["characters"][2]
    mb = st.frame_box(GEO["kneeling"]["body"], GEO["kneeling"]["ground"], dict(m, x=w["x"], y=w["y"], facing="left"))
    vb = st.frame_box(GEO["standing"]["body"], GEO["standing"]["ground"], v)
    assert min(mb[2], vb[2]) - max(mb[0], vb[0]) < 0.2 * min(mb[2] - mb[0], vb[2] - vb[0])


def test_nobody_walks_on_their_knees():
    s = shot("s", 0, 4, [ch("mohit", 0.2, 0.5, pose="kneeling", actions=[walk(0.2, 1.0, 0.6, 0.5)])])
    out = st.stage([s], geo)
    m = out[0]["characters"][0]
    assert m["pose"] == "standing"
    k = next(a for a in m["actions"] if a["kind"] == "pose_to")
    assert k["pose"] == "kneeling" and k["t"] == pytest.approx(1.2)


def test_low_lying_head_is_lifted_even_when_the_planned_zoom_hid_it():
    # zooming 1.3x about a point below her head lifts it out of the captions; at 1x it is in them
    s = shot("s", 0, 3, [ch("kavita", 0.5, 0.53, pose="lying")], framing="close_up",
             cam={"type": "push_in", "from": 1.2, "to": 1.3, "focus_x": 0.5, "focus_y": 0.6})
    out = st.stage([s], geo)
    k = out[0]["characters"][0]
    head_bottom = k["y"] * 1920 - (560 - 560) * k["scale"]
    assert head_bottom <= 990 and out[0]["camera"]["to"] > 1.35


def test_nobody_stands_in_front_of_her_head():
    s = shot("s", 0, 3, [ch("kavita", 0.45, 0.5, pose="lying"), ch("villager_1", 0.62, 0.56, scale=0.8)])
    out = st.stage([s], geo)
    k, v = out[0]["characters"]
    hb = st.frame_box(GEO["lying"]["head"], GEO["lying"]["ground"], k)
    vb = st.frame_box(GEO["standing"]["body"], GEO["standing"]["ground"], v)
    assert v["y"] < k["y"] or min(vb[2], hb[2]) - max(vb[0], hb[0]) <= 0.2 * (hb[2] - hb[0])


def test_upright_people_stand_at_the_depth_of_someone_lying():
    s = shot("s", 0, 3, [ch("mohit", 0.3, 0.74, scale=0.6), ch("kavita", 0.6, 0.51, pose="lying", scale=0.6)])
    out = st.stage([s], geo)
    m, k = out[0]["characters"]
    assert abs(m["y"] - k["y"]) <= 0.05 and m["y"] <= k["y"]


def test_a_walker_into_someone_moves_its_walk_end_not_them():
    s = shot("s", 0, 4, [ch("mohit", 0.3, 0.6), ch("villager_1", 0.8, 0.6, actions=[walk(1.0, 1.0, 0.35, 0.6)])])
    out = st.stage([s], geo)
    m, v = out[0]["characters"]
    w = v["actions"][0]
    assert m["x"] == 0.3 and abs(w["x"] - 0.3) * 1080 > 0.9 * 45 * 0.7    # mohit stays; the walker stops clear


def test_close_up_does_not_undo_the_separation():
    cam = {"type": "push_in", "from": 1.5, "to": 1.7, "focus_x": 0.5, "focus_y": 0.5}
    s = shot("s", 0, 3, [ch("mohit", 0.4, 0.6), ch("villager_1", 0.45, 0.6)], framing="close_up", cam=cam)
    out = st.stage([s], geo)
    a, b = (st.frame_box(GEO["standing"]["body"], GEO["standing"]["ground"], c) for c in out[0]["characters"])
    assert min(a[2], b[2]) - max(a[0], b[0]) <= 0.06 * (a[2] - a[0]) and st.problems(st.groups_of(out)[0], geo) == []


def test_three_in_a_row_nobody_lands_on_a_third():
    s = shot("s", 0, 3, [ch("mohit", 0.65, 0.6), ch("villager_1", 0.65, 0.6, scale=0.6), ch("villager_2", 0.3, 0.6, scale=1.1)])
    out = st.stage([s], geo)
    bx = [st.frame_box(GEO["standing"]["body"], GEO["standing"]["ground"], c) for c in out[0]["characters"]]
    for i in range(3):
        for j in range(i + 1, 3):
            a, b = bx[i], bx[j]
            assert min(a[2], b[2]) - max(a[0], b[0]) <= 0.06 * min(a[2] - a[0], b[2] - b[0])


def test_three_wide_under_a_tilt_relax_the_camera():
    cam = {"type": "tilt_down", "from": 1.0, "to": 1.05, "focus_x": 0.5, "focus_y": 0.5}
    s = shot("s", 0, 3, [ch("mohit", 0.18, 0.6, scale=1.0), ch("villager_1", 0.5, 0.6, scale=1.0),
                         ch("villager_2", 0.85, 0.6, scale=1.0)], framing="wide", cam=cam)
    out = st.stage([s], geo)
    assert st.problems(st.groups_of(out)[0], geo) == []


def test_people_too_wide_to_fit_stay_at_the_smallest_scale_and_are_reported():
    # three wide seated bodies in one frame: shrinking can't separate them above SCALE_MIN, so staging stops there and
    # the planner hears about the overlap (not about a scale it never wrote)
    wide = dict(GEO, sitting={"ground": (300, 880), "head": [400, 300, 200, 200], "body": [0, 300, 1100, 580]})
    g = lambda cid, pose, view: wide[pose]
    s = shot("s", 0, 3, [ch("sir", 0.22, 0.68, scale=1.0), ch("priya", 0.6, 0.68, scale=0.9, pose="sitting"),
                         ch("aarav", 0.84, 0.68, scale=0.95, pose="sitting")], framing="wide")
    out = st.stage([s], g)
    assert all(c["scale"] >= st.SCALE_MIN for c in out[0]["characters"])
    probs = st.problems(st.groups_of(out)[0], g)
    assert any("overlap" in p and "smaller scales" in p for p in probs)


def test_a_static_camera_never_zooms_out_below_1():
    cam = {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}
    out = st.stage([shot("s", 0, 3, [ch("meera", 0.5, 0.62)], cam=cam)], geo)
    c = out[0]["camera"]
    assert c["from"] >= 1.0 and c["to"] >= 1.0


# ------------------------------------------------------------------ camera playbook (mirror of the kit's camState)
def test_cam_states_of_the_new_camera_moves():
    a, b = st.cam_states({"type": "crash_zoom", "from": 1.0, "to": 1.0, "focus_x": 0.4, "focus_y": 0.3})
    assert (a[0], b[0]) == (1.0, pytest.approx(1.35)) and (a[1], a[2], a[3], a[4]) == (432, 576, 0, 0)
    a, b = st.cam_states({"type": "crash_zoom", "from": 1.0, "to": 1.2})
    assert (a[0], b[0]) == (1.0, 1.2)                                     # a real range is kept
    assert st.cam_states({"type": "whip_pan", "from": 1.2, "to": 1.2}) == st.cam_states({"type": "drift", "from": 1.2, "to": 1.2})
    for typ in ("orbit_left", "orbit_right"):
        a, b = st.cam_states({"type": typ, "from": 1.0, "to": 1.05})
        assert (a[0], b[0], a[3], a[4]) == (1.12, 1.12, 0, 0)
        a, b = st.cam_states({"type": typ, "from": 1.1, "to": 1.3})
        assert (a[0], b[0]) == (1.12, 1.3)


def test_a_crash_zoom_close_up_is_reaimed_and_keeps_a_punch():
    s = shot("s", 0, 3, [ch("hero", 0.5, 0.62)], framing="close_up",
             cam={"type": "crash_zoom", "from": 1.0, "to": 1.2, "focus_x": 0.1, "focus_y": 0.9})
    out = st.stage([s], geo)
    cam = out[0]["camera"]
    assert cam["type"] == "crash_zoom" and cam["to"] > 1.2 and cam["to"] - cam["from"] >= 0.1
    assert (cam["focus_x"], cam["focus_y"]) != (0.1, 0.9)                 # aimed at the face, not where the planner said
    assert st._reaimed(out[0])


def test_close_ups_and_mediums_of_the_new_moves_are_reaimed_other_types_still_become_push_in():
    for typ in ("orbit_left", "orbit_right", "whip_pan", "crash_zoom"):
        s = shot("s", 0, 3, [ch("hero", 0.5, 0.62)], framing="medium",
                 cam={"type": typ, "from": 1.0, "to": 1.3, "focus_x": 0.5, "focus_y": 0.5})
        assert st._reaimed(s)
    s = shot("s", 0, 3, [ch("hero", 0.5, 0.62)], framing="close_up",
             cam={"type": "pan_left", "from": 1.0, "to": 1.0})
    assert st.stage([s], geo)[0]["camera"]["type"] == "push_in"
    s = shot("s", 0, 3, [ch("hero", 0.5, 0.62)], framing="medium", cam={"type": "pan_left", "from": 1.0, "to": 1.0})
    assert not st._reaimed(s)
