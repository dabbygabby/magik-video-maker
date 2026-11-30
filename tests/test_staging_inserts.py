"""Close inserts on a part of a character (`about` = "<id>:feet|hands|eyes"): the parser, the part boxes, the camera
aimed and sized on the part, a prop `about` unchanged, and the repair that drops an `about` it can't honour. No
network, no browser."""
import pytest

from reelgen import staging as st
from reelgen.stages import s5_plan as s5

H, W = st.H, st.W
BODY = [185, 102, 230, 789]
PARTS = st.part_boxes({"body": BODY, "arm-l": [150, 300, 60, 400], "arm-r": [390, 300, 60, 400],
                       "eyes": [250, 200, 100, 30]})
GEO = {"ground": (300, 880), "head": [200, 100, 200, 230], "body": BODY, "face": [235, 190, 130, 110],
       "parts": PARTS}
PUSH = {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": 0.5, "focus_y": 0.5}


def geo(cid, pose, view):
    return GEO


def ch(cid="a", x=0.5, y=0.62, scale=0.8):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": "standing", "view": "front", "facing": "right",
            "acting": [], "actions": [], "speaking": []}


def shot(chars, about=None, framing="close_up", props=()):
    s = {"id": "s1", "start": 0.0, "end": 3.0, "setting": "home", "angle": "wide", "framing": framing,
         "transition_in": "cut", "characters": chars, "props": list(props), "fx": [], "camera": dict(PUSH), "beat": ""}
    if about:
        s["about"] = about
    return s


def run(s, **kw):
    return st.stage([s], geo, opts=st.options(framing=False, prop_subjects=kw.pop("prop", True)), **kw)[0]


# ------------------------------------------------------------------ the parser
def test_parser():
    assert st.parse_part_about("a:feet") == ("a", "feet")
    assert st.parse_part_about("a_b: Hands ") == ("a_b", "hands")
    for bad in ("cooker", "a:knees", ":feet", "", None, 3):
        assert st.parse_part_about(bad) is None
    assert st.part_about(shot([ch("a")], "a:eyes")) == ("a", "eyes")
    assert st.part_about(shot([ch("a")], "b:eyes")) is None          # b is not in the shot
    assert st.part_about(shot([ch("a")], "a")) is None


# ------------------------------------------------------------------ the boxes
def test_part_boxes_without_legs_use_the_bottom_of_the_body():
    f = PARTS["feet"]
    assert f == pytest.approx([185, 102 + 0.86 * 789, 230, 0.14 * 789])
    h = PARTS["hands"]                                  # the lower 30 % of the arms' union (y 300-700)
    assert h == pytest.approx([150, 300 + 0.7 * 400, 300, 120])
    assert PARTS["eyes"] == [250, 200, 100, 30]


def test_part_boxes_with_legs_use_the_legs():
    p = st.part_boxes({"body": BODY, "leg-l": [200, 500, 80, 380], "leg-r": [320, 520, 80, 360]})
    assert p["feet"] == pytest.approx([200, 500 + 0.75 * 380, 200, 0.25 * 380])
    assert "hands" not in p and "eyes" not in p


# ------------------------------------------------------------------ the camera
def seen(s, part):
    """(centre, height share, box size in px) of the part at the settled end of the camera, for the staged cast."""
    c = s["characters"][0]
    box = st.frame_box(PARTS[part], GEO["ground"], {"x": c["x"], "y": c["y"], "scale": c["scale"], "facing": "right"})
    _, b = st.cam_states(s["camera"])
    sb = st.on_screen(box, b)
    return ((sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2), (sb[3] - sb[1]) / H, (box[2] - box[0], box[3] - box[1])


def test_an_insert_centres_and_sizes_the_camera_on_the_feet():
    out = run(shot([ch("a", scale=1.0)], "a:feet"))
    (cx, cy), h, (bw, bh) = seen(out, "feet")
    want = min(3.0, 0.30 * H / bh, 0.92 * (W - 32) / bw)
    assert out["framed"] == pytest.approx(want, abs=0.01) and 1.0 < want
    assert h == pytest.approx(bh * want / H, abs=0.005)
    assert cx == pytest.approx(W / 2, abs=2) and cy == pytest.approx(0.33 * H, abs=2)
    assert out["subject"] == "a" and out["framing_note"].startswith("insert on a's feet")
    c = out["characters"][0]
    assert c["x"] == 0.5 and c["y"] == 0.62 and c["scale"] == 1.0          # nobody moved


def test_the_zoom_never_passes_the_cap():
    out = run(shot([ch("a", scale=1.0)], "a:eyes"))             # a tiny box: it would ask for far more than 3x
    assert out["framed"] == pytest.approx(3.0)
    assert max(out["camera"]["from"], out["camera"]["to"]) <= 3.0 + 1e-9
    assert "stops at 3x" in out["framing_note"]
    tight = st.stage([shot([ch("a")], "a:eyes")], geo, opts=dict(st.options(framing=False), framing_zoom_max=2.0))[0]
    assert tight["framed"] == pytest.approx(2.0)


def test_a_wide_shot_or_a_missing_box_is_framed_as_before():
    out = run(shot([ch("a")], "a:feet", framing="wide"))
    assert "framed" not in out and out["about"] == "a:feet"
    g2 = dict(GEO, parts={})
    s = st.stage([shot([ch("a")], "a:feet")], lambda *a: g2, opts=st.options(framing=False))[0]
    assert "insert on" not in s.get("framing_note", "")


def test_a_prop_about_still_frames_the_prop():
    props = {"cup": {"ground": (40, 120), "box": [10, 5, 60, 115]}}
    cup = {"id": "cup", "x": 0.5, "y": 0.62, "scale": 1.0, "held_by": None, "hand": None, "aim": None,
           "enter_t": 0.0, "motion": "", "heading": None}
    out = st.stage([shot([], "cup", props=[cup])], geo, opts=st.options(framing=False, prop_subjects=True), props=props)[0]
    assert out["about"] == "cup"
    assert "framed" in out and "insert on" not in out.get("framing_note", "")


# ------------------------------------------------------------------ the repair
def test_an_about_naming_someone_not_in_the_shot_is_dropped_with_a_note():
    shots = [shot([ch("a")], "b:feet"), shot([ch("a")], "a:knees"), shot([ch("a")], "a:feet"), shot([ch("a")], "cup")]
    log: list = []
    s5.repair_part_about(shots, log)
    assert "about" not in shots[0] and "about" not in shots[1]
    assert shots[2]["about"] == "a:feet" and shots[3]["about"] == "cup"
    assert [x["kind"] for x in log] == ["about", "about"] and "not in the shot" in log[0]["what"]
    assert "feet, hands, eyes" in log[1]["what"]
