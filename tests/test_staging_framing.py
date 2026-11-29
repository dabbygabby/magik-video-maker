"""Closer framing (rule storyboard.framing-sizes): close-ups and medium shots zoomed and aimed for the size of their
main subject's face. Fake drawings, no browser, no network."""
import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

from reelgen import rulebook
from reelgen import staging as st
from reelgen.stages import s6_compose

ROOT = Path(__file__).resolve().parent.parent
H, W = st.H, st.W

# a 600x900 drawing: head 200..430 (hair on top), face (brows to mouth) 190..300, feet at 880
GEO = {
    "standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789],
                 "face": [235, 190, 130, 110]},
    "sitting": {"ground": (300, 880), "head": [200, 300, 200, 230], "body": [160, 302, 280, 589],
                "face": [235, 390, 130, 110]},
    "kneeling": {"ground": (300, 880), "head": [200, 250, 200, 220], "body": [165, 242, 270, 649],
                 "face": [235, 335, 130, 100]},
}
STATIC = {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}
PUSH = {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": 0.5, "focus_y": 0.5}
LINES = [{"start": 0, "end": 3}]


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y=0.62, scale=0.8, pose="standing", facing="right", actions=None, view="front"):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": view, "facing": facing,
            "acting": [], "actions": actions or [], "speaking": []}


def shot(sid, chars, framing="close_up", cam=None, a=0.0, b=3.0, tin="cut", subject=None, angle="low"):
    s = {"id": sid, "start": a, "end": b, "setting": "forest", "angle": angle, "framing": framing,
         "transition_in": tin, "characters": chars, "props": [], "fx": [], "camera": dict(cam or PUSH)}
    if subject:
        s["subject"] = subject
    return s


def walk(t, dur, x, y):
    return {"kind": "walk_to", "t": t, "dur": dur, "x": x, "y": y, "view": None, "facing": None, "pose": None}


def run(shots, framing=True, lines=None, **kw):
    return st.stage(shots, geo, lines=lines, opts=st.options(framing=framing, **kw))


def settled(s):
    a, b = st.cam_states(s["camera"])
    return a if s["camera"]["type"] == "pull_out" else b


def on(s, c, part="face"):
    """The part of character entry c on screen when shot s's camera settles."""
    g = GEO[c.get("pose", "standing")]
    return st.on_screen(st.frame_box(g[part], g["ground"], c), settled(s))


def inside_share(box):
    w = box[2] - box[0]
    return max(0.0, min(box[2], W) - max(box[0], 0.0)) / w


# ------------------------------------------------------------------ the gate
def varied():
    return [shot("s1", [ch("a", 0.4), ch("b", 0.75, scale=0.6)], framing="medium", subject="a"),
            shot("s2", [ch("a", 0.5)], cam={"type": "crash_zoom", "from": 1.0, "to": 1.3, "focus_x": 0.5, "focus_y": 0.5},
                 a=3, b=5, subject="a"),
            shot("s3", [ch("a", 0.3), ch("b", 0.7)], framing="wide", a=5, b=7),
            shot("s4", [], cam={"type": "push_in", "from": 1.0, "to": 1.3, "focus_x": 0.4, "focus_y": 0.3}, a=7, b=9),
            shot("s5", [ch("a", 0.5)], angle="insert", a=9, b=11)]


def test_rule_off_is_identical_to_today():
    today = st.stage(varied(), geo, opts=st.options())
    assert st.stage(varied(), geo, opts=st.options(framing=False)) == today
    assert st.stage(varied(), geo, opts=st.options({"staging_third": 0.333})) == today     # no reel kind: off
    assert not any("framed" in s or "framing_note" in s for s in today)


def test_the_rule_switches_it_on_for_its_kind_only():
    book = copy.deepcopy(rulebook.current())
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_framing_rule
    book["rules"] = [r for r in book["rules"] if r["id"] != st.FRAMING_RULE]
    kind = {"format": "story", "production": "animation", "language": "hinglish", "genre": None, "writer": "room"}
    assert not st.framing_on({"reel_kind": kind, "rulebook": book})
    book["rules"].append(add_framing_rule.make_rule())
    assert st.framing_on({"reel_kind": kind, "rulebook": book})
    assert not st.framing_on({"reel_kind": dict(kind, production="talking_head"), "rulebook": book})
    assert not st.framing_on(None) and not st.framing_on({"rulebook": book})
    o = st.options({"reel_kind": kind, "rulebook": book, "framing_close_face": 0.25})
    assert o["framing"] and o["framing_close_face"] == 0.25


def test_wide_insert_and_empty_shots_keep_todays_camera():
    off, on_ = st.stage(varied(), geo, opts=st.options()), run(varied())
    for i in (2, 3, 4):
        assert on_[i]["camera"] == off[i]["camera"]


# ------------------------------------------------------------------ sizes
def test_a_lone_close_up_reaches_the_face_target_inside_the_limits():
    out = run([shot("s", [ch("a", 0.5, scale=1.6)], subject="a")])
    s = out[0]
    f = on(s, s["characters"][0])
    assert (f[3] - f[1]) / H == pytest.approx(0.20, abs=0.01)
    o = st.options(framing=True)
    face_top = f[1] - st.FACE_ABOVE * (f[3] - f[1])
    assert face_top >= o["framing_face_top"] * H - 1 and f[3] + st.FACE_BELOW * (f[3] - f[1]) <= o["framing_face_bottom"] * H + 1
    assert s["framed"] == pytest.approx(s["camera"]["to"], abs=1e-3) and "framing_note" not in s
    assert s["framing"] == "close_up"


def test_a_medium_cuts_a_standing_subject_above_the_feet():
    out = run([shot("s", [ch("a", 0.5, scale=1.2)], framing="medium", subject="a")])
    s = out[0]
    c = s["characters"][0]
    body, head = on(s, c, "body"), on(s, c, "head")
    assert body[3] > H                                   # the feet are out of the frame
    cut = (H - head[1]) / (body[3] - head[1])
    assert cut <= 0.8 + 0.02
    f = on(s, c)
    assert (f[3] - f[1]) / H >= 0.10 - 0.005


def test_the_planned_move_keeps_its_strength_around_the_target():
    out = run([shot("s", [ch("a", 0.5, scale=1.6)], subject="a")])
    cam = out[0]["camera"]
    assert cam["type"] == "push_in" and cam["from"] / cam["to"] == pytest.approx(1.0 / 1.2, abs=0.01)


def test_never_wider_than_the_planner_asked():
    big = ch("a", 0.5, scale=2.4)
    out = run([shot("s", [big], cam={"type": "push_in", "from": 1.0, "to": 1.3, "focus_x": 0.5, "focus_y": 0.5},
                    subject="a")])
    assert out[0]["camera"]["to"] >= 1.3 - 1e-6 or "framing_note" in out[0]


# ------------------------------------------------------------------ people
def test_two_people_medium_shares_the_frame_with_the_nearest_listener():
    out = run([shot("s", [ch("a", 0.35), ch("b", 0.62, scale=0.75)], framing="medium", subject="a")])
    s = out[0]
    a, b = s["characters"]
    assert inside_share(on(s, b, "head")) >= 0.67 - 0.01
    assert inside_share(on(s, a, "head")) == pytest.approx(1.0)


@pytest.mark.parametrize("framing", ["close_up", "medium"])
def test_three_people_no_listener_is_a_half_face(framing):
    out = run([shot("s", [ch("a", 0.5), ch("b", 0.2, scale=0.7), ch("c", 0.82, scale=0.7)], framing=framing,
                    subject="a")])
    s = out[0]
    for c in s["characters"][1:]:
        share = inside_share(on(s, c, "head"))
        assert share >= 0.67 - 0.01 or share <= 0.12 + 0.01
    f = on(s, s["characters"][0])
    assert 0 <= f[0] and f[2] <= W


def test_a_listener_at_the_edge_is_in_or_out_and_the_shot_says_so():
    out = run([shot("s", [ch("a", 0.5), ch("b", 0.95, scale=0.8)], subject="a")])
    s = out[0]
    share = inside_share(on(s, s["characters"][1], "head"))
    assert share >= 0.66 or share <= 0.13
    if share <= 0.13:
        assert "left out of the frame" in s["framing_note"]


def test_no_subject_frames_everyone():
    out = run([shot("s", [ch("a", 0.35), ch("b", 0.65)])])
    s = out[0]
    for c in s["characters"]:
        assert inside_share(on(s, c, "head")) >= 0.66


def test_a_walking_subject_stays_in_frame_over_its_whole_move():
    a = ch("a", 0.3, actions=[walk(0.5, 1.5, 0.7, 0.62)])
    out = run([shot("s", [a], subject="a")])
    s = out[0]
    cs = settled(s)
    for x in (0.3, 0.7):
        g = GEO["standing"]
        f = st.on_screen(st.frame_box(g["face"], g["ground"], dict(a, x=x)), cs)
        assert 0 <= f[0] and f[2] <= W


# ------------------------------------------------------------------ limits
def test_a_target_that_cannot_be_met_zooms_less_and_says_why():
    tiny = ch("a", 0.5, scale=0.4)
    out = run([shot("s", [tiny], subject="a")])
    s = out[0]
    assert s["camera"]["to"] == pytest.approx(3.0)
    assert "zoom stops at 3x" in s["framing_note"]
    assert s["framing"] == "close_up" and [c["id"] for c in s["characters"]] == ["a"]


def test_a_face_never_enters_the_caption_band():
    low = ch("a", 0.5, y=0.95, scale=0.8, pose="sitting")
    out = run([shot("s", [low], subject="a")])
    s = out[0]
    f = on(s, s["characters"][0])
    assert f[3] <= st.options(framing=True)["framing_face_bottom"] * H + 1


@pytest.mark.parametrize("height", ["low", "high"])
def test_low_and_high_cameras_keep_the_limits(height):
    s = shot("s", [ch("a", 0.5)], subject="a")
    s["camera_height"] = height
    out = st.stage([s], geo, opts=st.options(height=True, framing=True))
    o = st.options(height=True, framing=True)
    g = st._height_geo(geo, height, o)("a", "standing", "front")
    c = out[0]["characters"][0]
    f = st.on_screen(st.frame_box(st._face_vb(g), g["ground"], c), settled(out[0]))
    assert f[3] <= o["framing_face_bottom"] * H + 1 and f[1] >= 0
    assert out[0]["camera"]["to"] > 1.2


def test_an_unmeasured_face_is_estimated_from_the_head():
    g = {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789]}
    f = st._face_vb(g)
    assert f[1] == pytest.approx(100 + st.FACE_EST[0] * 230) and f[3] == pytest.approx((st.FACE_EST[1] - st.FACE_EST[0]) * 230)
    assert st._face_vb(dict(g, face=[1, 2, 3, 4], tilted="low")) == f      # a tilted figure: the estimate


# ------------------------------------------------------------------ the animator is told
def test_only_framed_shots_get_a_camera_view():
    out = run([shot("s", [ch("a", 0.5)], subject="a")])
    view = s6_compose.camera_view(out[0])
    assert view and f"{out[0]['framed']:g}x" in view and "k.toScreen" in view
    assert s6_compose.camera_view(st.stage(varied(), geo, opts=st.options())[0]) is None


# ------------------------------------------------------------------ the rule script
def test_the_rule_script_adds_and_publishes_once(tmp_path):
    folder = tmp_path / "rulebook"
    shutil.copytree(ROOT / "rules" / "rulebook", folder)
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_framing_rule
    if add_framing_rule._find(rulebook.published(folder=folder), st.FRAMING_RULE):
        pytest.skip("already published in this checkout")
    if rulebook.changed(rulebook.draft(folder=folder), rulebook.published(folder=folder)):
        (folder / "draft.json").unlink()                 # this test wants a clean draft
    n = rulebook.version(folder=folder)
    assert add_framing_rule.main(["--folder", str(folder)]) == 0
    assert rulebook.version(folder=folder) == n + 1
    r = rulebook.rule(rulebook.published(folder=folder), st.FRAMING_RULE)
    assert {s["key"] for s in r["settings"]} == set(st.FRAMING_DEFAULTS)
    assert add_framing_rule.main(["--folder", str(folder)]) == 0
    assert rulebook.version(folder=folder) == n + 1           # twice: nothing changes
    other = tmp_path / "other"
    shutil.copytree(ROOT / "rules" / "rulebook", other)
    (other / "draft.json").unlink(missing_ok=True)
    d = rulebook.draft(folder=other)
    d["rules"][0]["title"] += " (edited)"
    rulebook.save_draft(d, folder=other)
    assert add_framing_rule.main(["--folder", str(other)]) == 2      # other unpublished changes: refused
    assert rulebook.version(folder=other) == n



def test_someone_lying_is_framed_whole_in_a_medium(monkeypatch):
    """Do Maa, 29 Nov: a woman lying beside the boy counted as 'in' a medium when the end with her head was inside, so
    the camera zoomed in on the boy and cut her long body off at the edge. Someone lying is in only with most of their
    body, as listener or as the subject; a close-up still aims at the face."""
    lying = {"ground": (450, 560), "head": [60, 380, 150, 160], "body": [40, 380, 820, 180], "face": [80, 410, 110, 100]}
    monkeypatch.setitem(GEO, "lying", lying)
    boy = ch("boy", 0.3, y=0.6, scale=0.7)
    woman = ch("woman", 0.62, y=0.6, scale=0.7, pose="lying")
    out = run([shot("s1", [boy, woman], framing="medium", subject="boy")])
    assert inside_share(on(out[0], out[0]["characters"][1], "body")) >= st.FRAMING_DEFAULTS["framing_lying_in"] - 0.01
    out = run([shot("s1", [ch("boy", 0.3, y=0.6, scale=0.7), ch("woman", 0.62, y=0.6, scale=0.7, pose="lying")],
                    framing="medium", subject="woman")])
    assert inside_share(on(out[0], out[0]["characters"][1], "body")) >= 0.99
    standing = run([shot("s1", [ch("a", 0.4), ch("b", 0.75, scale=0.6)], framing="medium", subject="a")])
    assert standing == run([shot("s1", [ch("a", 0.4), ch("b", 0.75, scale=0.6)], framing="medium", subject="a")])
