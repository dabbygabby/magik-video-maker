"""Props in staging (rule storyboard.prop-subjects): a shot about a prop (named or inferred), framed by its drawn box and
kept clear of people; free props drawn in front of people on their ground line; a prop too big for a hand stood beside
its holder. Fake drawings, no browser, no network."""
import copy
import shutil
import sys
from pathlib import Path

import pytest

from reelgen import acting, composer, prop_staging, rulebook
from reelgen import staging as st
from reelgen.stages import s5_plan as s5

ROOT = Path(__file__).resolve().parent.parent
H, W = st.H, st.W
GEO = {
    "standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789],
                 "face": [235, 190, 130, 110]},
    "sitting": {"ground": (300, 880), "head": [200, 300, 200, 230], "body": [160, 302, 280, 589],
                "face": [235, 390, 130, 110]},
}
PROPS = {"cooker": {"ground": (210, 300), "box": [26, 24, 387, 277]},
         "scooter": {"ground": (350, 560), "box": [70, 145, 620, 417]},
         "cup": {"ground": (40, 120), "box": [10, 5, 60, 115]}}
PUSH = {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": 0.5, "focus_y": 0.5}


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y=0.62, scale=0.8, pose="standing", actions=None, heading=None):
    c = {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": "front", "facing": "right",
         "acting": [], "actions": actions or [], "speaking": []}
    if heading:
        c["heading"] = heading
    return c


def prop(pid, x=0.5, y=0.62, scale=1.0, held_by=None, hand=None):
    return {"id": pid, "x": x, "y": y, "scale": scale, "held_by": held_by, "hand": hand, "aim": None,
            "enter_t": 0.0, "motion": "", "heading": None}


def shot(sid, chars, props=(), framing="close_up", beat="", about=None, a=0.0, b=3.0):
    s = {"id": sid, "start": a, "end": b, "setting": "home", "angle": "wide", "framing": framing,
         "transition_in": "cut", "characters": chars, "props": list(props), "fx": [], "camera": dict(PUSH), "beat": beat}
    if about:
        s["about"] = about
    return s


def run(shots, on=True, framing=False, lines=None):
    return st.stage(shots, geo, lines=lines, opts=st.options(prop_subjects=on, framing=framing), props=PROPS,
                    names={"a": ["Golu"]})


# ------------------------------------------------------------------ the gate
def test_rule_off_changes_nothing_and_drops_about():
    shots = [shot("s1", [], [prop("cooker")]), shot("s2", [ch("a", 0.3)], [prop("cooker", 0.7)], about="cooker", a=3, b=6)]
    plain = copy.deepcopy(shots)
    plain[1].pop("about")
    assert st.stage(shots, geo, opts=st.options(), props=PROPS) == st.stage(plain, geo, opts=st.options())
    assert not any("about" in s for s in run(shots, on=False))


def test_the_rule_switch_follows_the_rulebook():
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_prop_subject_rule
    book = copy.deepcopy(rulebook.current())
    book["rules"] = [r for r in book["rules"] if r["id"] != st.PROPS_RULE]
    kind = {"format": "story", "production": "animation", "language": "hinglish", "genre": None, "writer": "room"}
    assert not st.options({"reel_kind": kind, "rulebook": book})["prop_subjects"]
    book["rules"].append(add_prop_subject_rule.make_rule())
    assert st.options({"reel_kind": kind, "rulebook": book})["prop_subjects"]
    assert not st.options({"reel_kind": dict(kind, production="talking_head"), "rulebook": book})["prop_subjects"]


# ------------------------------------------------------------------ the subject
def test_a_shot_with_nobody_and_one_prop_is_about_it():
    out = run([shot("s", [], [prop("cooker")])], lines=[{"start": 0, "end": 3, "speaker": None}])
    assert out[0]["about"] == "cooker" and out[0]["subject"] == "cooker"


def test_with_people_in_the_shot_only_the_planner_makes_a_prop_the_subject():
    """A beat that names a prop is not enough (it took a close-up off its person on teen-seeti p1s7_b)."""
    s = shot("s", [ch("a", 0.2)], [prop("cooker", 0.7), prop("cup", 0.4)], beat="The cooker rocks on its flame.")
    assert "about" not in run([s])[0]
    s2 = shot("s", [ch("a", 0.2)], [prop("cooker", 0.7)], beat="The cooker rocks on its flame.", about="cooker")
    assert run([s2])[0]["about"] == "cooker"


def test_a_held_prop_or_an_unknown_id_is_never_the_subject():
    s = shot("s", [ch("a", 0.5)], [prop("cup", held_by="a", hand="r")], about="cup")
    assert acting.thing_subject(s) is None
    assert "about" not in run([s])[0]


def test_acting_returns_the_prop_and_the_beat_check_skips_it():
    s = shot("s", [ch("a", 0.3)], [prop("cooker", 0.7)], about="cooker")
    ln = {"start": 0, "end": 3, "speaker": "a"}
    assert acting.subject(s, ln) == "cooker" and acting.moment_subject(s, ln) == "cooker"
    assert acting.main_subject(s, [ln]) == "cooker"
    assert acting.default_size("a", s, ln, "reveal") == "small"
    beats = [{"beat": "reveal", "start": 0, "end": 3, "text": "x"}]
    assert acting.beat_move_problems([s], [ln], beats) == []


# ------------------------------------------------------------------ framing a prop
def test_a_prop_close_up_frames_its_drawn_box():
    out = run([shot("s", [], [prop("cooker", 0.5, 0.6, 1.0)])], lines=[{"start": 0, "end": 3, "speaker": None}])
    s = out[0]
    box = st.prop_box(s["props"][0], PROPS)
    a, b = st.cam_states(s["camera"])
    sb = st.on_screen(box, b)
    # the height target (0.40) unless the drawing is too wide for it: then nearly the frame's width
    assert (sb[3] - sb[1]) / H == pytest.approx(0.40, abs=0.02) or (sb[2] - sb[0]) / (W - 32) == pytest.approx(0.92, abs=0.02)
    assert 0 <= sb[0] and sb[2] <= W and sb[1] >= 0.07 * H - 1 and sb[3] <= st.PROP_BOTTOM * H + 1


def test_a_prop_subject_is_framed_even_with_the_framing_rule_off_and_people_are_not():
    s1 = shot("s1", [], [prop("cooker")])
    s2 = shot("s2", [ch("a", 0.5, scale=1.6)], a=3, b=6)
    out = run([s1, s2], framing=False, lines=[{"start": 0, "end": 6, "speaker": None}])
    assert "framed" in out[0] and "framed" not in out[1]


# ------------------------------------------------------------------ keeping it clear
def test_people_step_off_a_subject_prop_in_order_and_say_so():
    s = shot("s", [ch("a", 0.42), ch("b", 0.62)], [prop("cooker", 0.5, 0.6, 0.5)], framing="wide", about="cooker")
    out = run([s])
    a, b = out[0]["characters"]
    assert a["x"] < 0.42 and b["x"] > 0.62 and a["x"] < b["x"]
    assert a["x"] >= 0.42 - 0.15 - 1e-6 and b["x"] <= 0.62 + 0.15 + 1e-6
    assert "aside" in out[0]["prop_note"]


def test_a_walker_is_not_moved_and_the_note_says_the_prop_is_still_covered():
    walk = {"kind": "walk_to", "t": 0.5, "dur": 1.0, "x": 0.45, "y": 0.62}
    s = shot("s", [ch("a", 0.5, actions=[walk])], [prop("cooker", 0.5, 0.6, 0.5)], framing="wide", about="cooker")
    out = run([s])
    assert out[0]["characters"][0]["x"] == 0.5 and "still partly behind" in out[0]["prop_note"]


# ------------------------------------------------------------------ draw order (a fix, not gated)
def entry(pid, x, y, scale=1.0):
    return {"id": pid, "x": x, "y": y, "scale": scale, "held_by": None,
            "entry": {"viewbox": [420, 300], "ground": [210, 300], "rig": {"bbox": [26, 24, 387, 277]}}}


def test_a_prop_on_someones_ground_line_is_drawn_in_front_of_them():
    y, kind = composer.prop_depth(entry("cooker", 0.5, 0.66), [(0.68, 0.5, "standing")])
    assert (y, kind) == (0.68, 2)                          # after the actor at 0.68 (actors are kind 1)
    assert composer.prop_depth(entry("cooker", 0.5, 0.60), [(0.69, 0.5, "standing")]) == (0.60, 0)   # further back


def test_someone_sitting_on_a_big_prop_stays_in_front_of_it_but_not_on_a_small_one():
    big = entry("charpai", 0.5, 0.68, scale=1.6)          # 619 px wide: a seat
    assert composer.prop_depth(big, [(0.68, 0.5, "sitting")]) == (0.68, 0)
    small = entry("laptop", 0.5, 0.67, scale=0.6)         # 232 px wide: not a seat
    assert composer.prop_depth(small, [(0.68, 0.5, "sitting")]) == (0.68, 2)


# ------------------------------------------------------------------ a prop too big for a hand
def big_case(walks=False, jointed=True, pid="scooter"):
    acts = [{"kind": "walk_to", "t": 0.2, "dur": 2.0, "x": 0.7, "y": 0.62}] if walks else []
    s = shot("s", [ch("a", 0.35, scale=1.0, actions=acts, heading="right")],
             [prop(pid, 0.5, 0.68, 1.0, held_by="a", hand="r")], framing="medium")
    log = []
    prop_staging.stand_big_props([s], geo, PROPS, {}, {"a"} if jointed else set(), st.options(), log)
    return s, log


def test_a_scooter_given_to_a_hand_stands_beside_its_holder():
    s, log = big_case()
    p, c = s["props"][0], s["characters"][0]
    assert p["held_by"] is None and p["hand"] is None and p["y"] == c["y"] and p["heading"] == "right"
    assert p["x"] > c["x"]                                # heading right: on the holder's right (ahead)
    reach = [a for a in c["actions"] if a["kind"] == "reach"]
    assert reach and reach[0]["to"] == "scooter" and reach[0]["hand"] == "r"
    assert log and log[0]["kind"] == "big_prop" and "too big" in log[0]["what"]


def test_a_walking_holder_takes_the_prop_along():
    s, log = big_case(walks=True)
    assert s["props"][0]["follow"] == "a"
    assert not any(a["kind"] == "reach" for a in s["characters"][0]["actions"])
    hp = {"follow": "a", "held_by": None}
    moves = composer.follow_moves(hp, [s])
    assert moves == [{"t": 0.2, "dx": round((0.7 - 0.35) * 1080, 2), "dy": 0.0, "dur": 2.0, "ease": "power1.inOut"}]


def test_a_cup_stays_in_the_hand():
    s, log = big_case(pid="cup")
    assert s["props"][0]["held_by"] == "a" and not log


def test_a_holder_without_a_rig_gets_no_reach():
    s, _ = big_case(jointed=False)
    assert s["props"][0]["held_by"] is None and not s["characters"][0]["actions"]


# ------------------------------------------------------------------ the planner's field
def test_the_slim_answer_carries_about_through():
    assert "about" in s5._SLIM_SHOT_PROPS and "about" in s5._SLIM_OPTIONAL
    full = s5.PLAN_SCHEMA_V2["properties"]["shots"]["items"]
    assert "about" in full["properties"]
    out = s5.normalize_series_shots([dict(shot("s", [], [prop("cooker")]), about="")])
    assert "about" not in out[0]


# ------------------------------------------------------------------ the rule script
def test_the_rule_script_adds_and_publishes_once(tmp_path):
    folder = tmp_path / "rulebook"
    shutil.copytree(ROOT / "rules" / "rulebook", folder)
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_prop_subject_rule as script
    if script._find(rulebook.published(folder=folder), st.PROPS_RULE):
        pytest.skip("already published in this checkout")
    (folder / "draft.json").unlink(missing_ok=True)
    n = rulebook.version(folder=folder)
    assert script.main(["--folder", str(folder)]) == 0
    r = rulebook.rule(rulebook.published(folder=folder), st.PROPS_RULE)
    assert {s["key"] for s in r["settings"]} == set(st.PROP_DEFAULTS)
    assert script.main(["--folder", str(folder)]) == 0 and rulebook.version(folder=folder) == n + 1
    other = tmp_path / "other"
    shutil.copytree(ROOT / "rules" / "rulebook", other)
    (other / "draft.json").unlink(missing_ok=True)
    d = rulebook.draft(folder=other)
    d["rules"][0]["title"] += " (edited)"
    rulebook.save_draft(d, folder=other)
    assert script.main(["--folder", str(other)]) == 2
