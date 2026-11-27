"""Fidgeting (decision 0042, principle 8): idle characters make small, seeded moves, planned at compose time. No network,
no Chrome; the rig poses are checked on the Arjun fixture rig's pose table (no node)."""
import copy
import json

import pytest

from reelgen import acting, composer, fidgets, scriptgen
from reelgen import rig as R
from reelgen.config import load_config
from reelgen.job import Job
from reelgen.stages import s5_plan as s5
from tests.test_composer import PLAN2, creative2, v2_bible
from tests.test_rig_side import ARJUN

MG = fidgets.FIDGET_DEFAULTS["fidget_margin"]
DRAWN = {"temper": "normal", "rig": False, "rig_stances": set(), "stance": {"weight": "l", "hand": "loose"},
         "hair": False, "cloth": False, "glasses": False}
RIGGED = {**DRAWN, "rig": True, "rig_stances": {"standing", "sitting"}, "stance": {"weight": "l", "hand": "hip"},
          "hair": True, "cloth": True, "glasses": True}


def shot(chars, end=20.0, **kw):
    return {"id": "s1", "start": 0.0, "end": end, "characters": chars, **kw}


def ch(cid, **kw):
    return {"id": cid, "pose": "standing", "view": "front", "x": 0.5, "y": 0.8, "acting": [], "actions": [],
            "speaking": [], **kw}


def fid(c):
    return [a for a in c["acting"] if a.get("fidget")]


def span(a):
    return float(a["t"]), float(a["t"]) + float(a["dur"])


def clear(a, lo, hi):
    t0, t1 = span(a)
    return t1 <= lo or t0 >= hi


# ------------------------------------------------------------------------------------------------ a drawn idle character
def busy_char():
    return ch("a", acting=[{"t": 8.0, "do": "brows_raise", "dur": 0.8, "speed": "normal", "size": "normal"},
                           {"t": 11.0, "do": "hold", "dur": 1.0, "speed": "normal", "size": "normal"}],
              actions=[{"kind": "walk_to", "t": 15.0, "dur": 2.0, "x": 0.6, "y": 0.8}],
              speaking=[{"start": 4.0, "end": 6.0}])


def test_a_long_idle_stretch_gets_small_seeded_fidgets_clear_of_everything_planned():
    shots = [shot([busy_char()], end=30.0)]
    out = fidgets.add(shots, None, {"a": DRAWN})
    fs = fid(out[0]["characters"][0])
    assert len(fs) >= 3
    assert all(a["size"] == "small" and a["fidget"] is True and a["speed"] == "normal" for a in fs)
    assert {a["do"] for a in fs} <= {"look_left", "look_right", "shift_weight"}
    assert all(a["side"] in ("l", "r") for a in fs if a["do"] == "shift_weight")
    assert fidgets.add(shots, None, {"a": DRAWN}) == out                  # deterministic
    assert shots[0]["characters"][0]["acting"] == busy_char()["acting"]   # the input is untouched
    keep = [a for a in out[0]["characters"][0]["acting"] if not a.get("fidget")]
    assert keep == busy_char()["acting"]                                  # planned moves untouched
    for a in fs:
        assert clear(a, 8.0 - MG - 0.15, 9.4 + MG)                        # brows_raise: arrives, holds, lets go
        assert clear(a, 11.0 - MG, 12.0 + MG)                             # the hold
        assert clear(a, 4.0 - MG, 6.0 + MG)                               # its own line
        assert clear(a, 15.0 - MG, 17.0 + MG + 0.3)                       # the walk
        assert a["t"] + 0.5 < 30.0 - MG


def test_the_main_subject_waits_out_beats_and_nobody_fidgets_in_a_reveal_or_turn():
    a, b = ch("a"), ch("b", x=0.8)
    beats = [{"beat": "proof", "start": 5.0, "end": 9.0}, {"beat": "reveal", "start": 13.0, "end": 16.0}]
    out = fidgets.add([shot([a, b], subject="a")], beats, {"a": DRAWN, "b": DRAWN})[0]["characters"]
    fa, fb = fid(out[0]), fid(out[1])
    assert fa and fb
    assert all(clear(f, 5.0 - MG, 9.0 + MG) for f in fa)                  # a is the subject of the proof
    assert any(not clear(f, 5.0 - MG, 9.0 + MG) for f in fb)              # b is only a listener
    for f in fa + fb:
        assert clear(f, 13.0 - MG, 16.0 + MG)
    # with no `subject` key the main subject is worked out: one character alone is its own
    solo = fidgets.add([shot([ch("a")])], [{"beat": "turn", "start": 2.0, "end": 6.0}], {"a": DRAWN})
    assert all(clear(f, 2.0 - MG, 6.0 + MG) for f in fid(solo[0]["characters"][0]))


def test_a_listener_waits_while_another_character_takes_the_focus():
    a = ch("a", acting=[{"t": 6.0, "do": "eyes_wide", "dur": 0.8, "speed": "normal", "size": "big"},
                        {"t": 12.0, "do": "shrug", "dur": 0.8, "speed": "normal", "size": "normal"}])
    out = fidgets.add([shot([a, ch("b", x=0.8)])], None, {"a": DRAWN, "b": DRAWN})[0]["characters"]
    moves = acting.focus_moves(a)
    assert len(moves) == 2
    fb = fid(out[1])
    assert fb
    for _what, _sz, f0, f1 in moves:
        assert all(clear(f, f0 - MG, f1 + MG) for f in fb)


def test_the_plan_checks_see_the_same_plan_before_and_after():
    a = ch("a", acting=[{"t": 6.0, "do": "scared", "dur": 0.8, "speed": "snap", "size": "big"},
                        {"t": 6.8, "do": "facepalm_r", "dur": 0.8, "speed": "normal", "size": "normal"}])
    b = ch("b", x=0.8, acting=[{"t": 6.5, "do": "shrug", "dur": 0.8, "speed": "normal", "size": "normal"}])
    shots = [shot([a, b])]
    out = fidgets.add(shots, None, {"a": RIGGED, "b": DRAWN})
    assert sum(len(fid(c)) for c in out[0]["characters"]) >= 2
    assert acting.competing_actions(out) == acting.competing_actions(shots) != []
    assert acting.face_cover_problems(out) == acting.face_cover_problems(shots) != []
    assert acting.focus_moves(out[0]["characters"][0]) == acting.focus_moves(a)


# ------------------------------------------------------------------------------------------------ temper
def test_nervous_characters_fidget_clearly_more_than_calm_ones():
    out = fidgets.add([shot([ch("n"), ch("c"), ch("m")])], None,
                      {"n": {**DRAWN, "temper": "nervous"}, "c": {**DRAWN, "temper": "calm"}, "m": DRAWN})
    n, c, m = (len(fid(x)) for x in out[0]["characters"])
    assert n >= c + 2 and n > m >= c and c >= 1, (n, m, c)


def test_temper_reads_the_field_then_the_words():
    assert fidgets.temper({"fidget": "calm", "personality": "nervous and jumpy"}) == "calm"
    assert fidgets.temper({"fidget": "nervous"}) == "nervous"
    assert fidgets.temper({"personality": "a shy, restless kid"}) == "nervous"
    assert fidgets.temper({"personality": "calm, patient and wise"}) == "calm"
    assert fidgets.temper({"acting_notes": "stoic", "role": "an energetic teen"}) == "nervous"   # 2 nervous vs 1 calm
    assert fidgets.temper({"personality": "a plain shopkeeper"}) == "normal"
    assert fidgets.temper({"fidget": "bogus", "personality": "gentle"}) == "calm"
    assert fidgets.temper({}) == "normal"


def test_fidgets_false_on_a_character_or_a_shot_means_none():
    out = fidgets.add([shot([ch("a", fidgets=False), ch("b")])], None, {"a": DRAWN, "b": DRAWN})
    assert not fid(out[0]["characters"][0]) and fid(out[0]["characters"][1])
    out = fidgets.add([shot([ch("a"), ch("b")], fidgets=False), shot([ch("a")], id="s2")], None, {})
    assert not any(fid(c) for c in out[0]["characters"]) and fid(out[1]["characters"][0])
    again = fidgets.add(out, None, {})                   # a character that already has fidgets keeps just those
    assert again == out


# ------------------------------------------------------------------------------------------------ who can do what
def test_a_rigged_front_standing_character_plays_rig_fidgets():
    out = fidgets.add([shot([ch("a")], end=60.0)], None, {"a": RIGGED})
    fs = fid(out[0]["characters"][0])
    names = {a["do"] for a in fs}
    assert names <= set(R.fidget_names()) | {"look_left", "look_right"}
    assert R.SHIFT in names and names & {"fidget_hair_r", "fidget_cloth_r", "fidget_glasses_r", "fidget_scratch_r",
                                         "fidget_fingers"}
    sided = [n for n in names if n.startswith("fidget_") and n not in ("fidget_fingers", R.SHIFT)]
    assert sided and all(n.endswith("_r") for n in sided)       # the hand on the hip (weight l) stays; the free one moves
    assert not names & {"shift_weight"}
    # no hair, cloth or glasses in the drawing: none of those fidgets
    plain = fidgets.add([shot([ch("a")], end=60.0)], None, {"a": {**RIGGED, "hair": False, "cloth": False,
                                                                 "glasses": False}})
    assert not {a["do"] for a in fid(plain[0]["characters"][0])} & {"fidget_hair_r", "fidget_cloth_r",
                                                                    "fidget_glasses_r"}


def test_a_side_view_only_glances_a_lying_character_never_shifts_and_a_back_view_does_nothing():
    side = fidgets.add([shot([ch("a", view="side")], end=60.0)], None, {"a": RIGGED})
    assert {a["do"] for a in fid(side[0]["characters"][0])} <= {"look_left", "look_right"}
    lying = fidgets.add([shot([ch("a", pose="lying")], end=60.0)], None, {"a": DRAWN})
    got = {a["do"] for a in fid(lying[0]["characters"][0])}
    assert got and got <= {"look_left", "look_right"}
    drawn_rig_lying = fidgets.add([shot([ch("a", pose="lying")], end=60.0)], None, {"a": RIGGED})
    assert not {a["do"] for a in fid(drawn_rig_lying[0]["characters"][0])} & {R.SHIFT, "shift_weight"}
    back = fidgets.add([shot([ch("a", view="back")], end=60.0)], None, {"a": DRAWN})
    assert not fid(back[0]["characters"][0])
    sitting = fidgets.add([shot([ch("a", pose="sitting")], end=60.0)], None, {"a": DRAWN})
    assert "shift_weight" in {a["do"] for a in fid(sitting[0]["characters"][0])}


def test_cast_info_reads_the_bible_the_hose_file_and_the_drawing(tmp_path):
    (tmp_path / "characters").mkdir()
    (tmp_path / "characters/m.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"><g id="head">'
        '<g id="ponytail" data-drag="0.6" data-pivot="300 300"/><g id="glasses"/></g>'
        '<g id="dupatta" data-drag="0.5" data-pivot="300 400"/></g></svg>')
    (tmp_path / "hose.json").write_text(json.dumps(ARJUN))
    bible = {"characters": [{"id": "m", "svg": "characters/m.svg", "hose": {"file": "hose.json"},
                             "personality": "restless"},
                            {"id": "z", "svg": "missing.svg", "look": "wears round spectacles"}, {"name": "no id"}]}
    info = fidgets.cast_info(tmp_path, bible)
    assert set(info) == {"m", "z"}
    m = info["m"]
    assert m["rig"] and "standing" in m["rig_stances"] and m["temper"] == "nervous"
    assert m["hair"] and m["cloth"] and m["glasses"] and set(m["stance"]) == {"weight", "hand"}
    z = info["z"]
    assert not z["rig"] and not z["hair"] and not z["cloth"] and z["glasses"] and z["rig_stances"] == set()
    assert not fidgets.cast_info(tmp_path, bible, rigged_ok=False)["m"]["rig"]


# ------------------------------------------------------------------------------------------------ the pose table
def test_poses_for_adds_the_fidget_poses_to_every_rig():
    st = {"weight": "l", "hand": "hip"}
    table = R.poses_for(ARJUN, st)
    assert {k for k in table if k.startswith("fidget")} == set(R.fidget_names())
    for n in ("fidget_hair_r", "fidget_hair_l", "fidget_scratch_r~b", "fidget_scratch_l~b", "fidget_fingers~b"):
        assert n in table and table[n]["from"] == R.STANCE
    assert table["fidget_hair_l"]["reach_l"][0] == "ear_l"               # mirrored for the left hand
    assert "face" not in str([R.fidget_library()[k]["pose"] for k in R.fidget_library()])
    # one pose track plays on every rig of a character: a side rig knows every fidget pose too (in profile)
    prof = copy.deepcopy(ARJUN)
    prof["view"] = "side"
    assert {k for k in R.poses_for(prof, st) if k.startswith("fidget")} == set(R.fidget_names())
    # without a relaxed stance the weight cannot shift: the pose is the stance itself
    plain = R.poses_for(ARJUN)
    assert plain[R.SHIFT] == {"from": R.STANCE} and "fidget_hair_r" in plain


def test_fidget_shift_puts_the_weight_on_the_other_leg_and_keeps_the_stances_hand():
    for w in "lr":
        table = R.poses_for(ARJUN, {"weight": w, "hand": "hip"})
        stand, shift = table["standing"], table[R.SHIFT]
        assert "from" not in shift
        assert stand["body_x"] * shift["body_x"] < 0 and stand["lean"] * shift["lean"] < 0
        assert shift[f"reach_{w}"] == stand[f"reach_{w}"] and shift[f"hand_{w}"] == stand[f"hand_{w}"]
        assert f"foot_x_{w}" in shift and f"foot_x_{w}" not in stand     # the other foot is the free one now


def test_covers_face_knows_the_glasses_fidget_and_names_are_parsed():
    assert R.covers_face("fidget_glasses_l") and R.covers_face("fidget_glasses_r")
    assert not R.covers_face("fidget_hair_r") and not R.covers_face("fidget_fingers")
    assert R.fidget_of("fidget_scratch_l~b") is R.fidget_library()["fidget_scratch"]
    assert R.fidget_of("fidget_fingers") is R.fidget_library()["fidget_fingers"]
    assert R.fidget_of("wave_r") is None and R.fidget_of(R.SHIFT) is None
    assert not set(R.fidget_names()) & set(R.gesture_names())            # the planner never offers them


# ------------------------------------------------------------------------------------------------ the composer
def test_rig_items_turns_a_fidget_into_a_quiet_item_and_leaves_gestures_alone():
    table = R.poses_for(ARJUN, {"weight": "l", "hand": "hip"})
    fidget = {"t": 3.0, "do": "fidget_hair_r", "dur": 0.8, "speed": "normal", "size": "small", "fidget": True}
    scratch = {**fidget, "t": 9.0, "do": "fidget_scratch_r"}
    shift = {**fidget, "t": 15.0, "do": R.SHIFT, "dur": 1.6}
    nope = {**fidget, "t": 18.0, "do": "fidget_hair_l"}
    wave = {"t": 6.0, "do": "wave_r", "dur": 1.0, "speed": "quick", "size": "big"}
    sh = {"characters": [{"id": "hero", "actions": [], "acting": [fidget, wave, scratch, shift, nope]}]}
    cfg = load_config()
    items = composer.rig_items("hero", [sh], ARJUN, table, 1.0, (300, 880), {}, cfg)
    by = {it["pose"]: it for it in items}
    assert by["fidget_hair_r"] == {"t": 3.0, "pose": "fidget_hair_r", "hold": 0.8, "in": 0.4, "out": 0.5,
                                   "ease": "inOut"}
    assert by["fidget_scratch_r"]["cycle"] == {"pose": "fidget_scratch_r~b", "period": 0.3}
    assert by[R.SHIFT]["hold"] == 1.6 and "cycle" not in by[R.SHIFT]
    assert not {"size", "accent", "symmetric"} & set(by["fidget_hair_r"])
    assert {"size", "accent", "cycle"} <= set(by["wave_r"])               # a gesture is exactly what it was
    assert len(items) == 5 - 0 and by["fidget_hair_l"]["pose"] == "fidget_hair_l"
    # a rig without the pose (a profile one) plays nothing
    items = composer.rig_items("hero", [sh], ARJUN, {k: v for k, v in table.items() if not k.startswith("fidget")},
                               1.0, (300, 880), {}, cfg)
    assert [it["pose"] for it in items] == ["wave_r"]


def _html(tmp_path, name):
    job = Job.load("lucknow-p1")
    out = composer.assemble(job, load_config(), PLAN2, v2_bible(job), creative2(), tmp_path / name)
    return (out / "index.html").read_text()


def test_assemble_adds_fidgets_only_while_the_rule_is_published(tmp_path, monkeypatch):
    real = scriptgen.rule_on
    monkeypatch.setattr(scriptgen, "rule_on", lambda s, rid: False if rid == "animation.fidgets" else real(s, rid))
    off = _html(tmp_path, "off")
    assert '"fidget"' not in off
    monkeypatch.setattr(scriptgen, "rule_on", lambda s, rid: True if rid == "animation.fidgets" else real(s, rid))
    on = _html(tmp_path, "on")
    assert '"fidget": true' in on or '"fidget":true' in on
    # a rulebook from before decision 0042 (v20 has no animation.fidgets): the page is what it was
    from reelgen import rulebook
    monkeypatch.setattr(scriptgen, "rule_on", real)
    book = rulebook.published(20)
    if book is None or any(r["id"] == "animation.fidgets" for r in book["rules"]):
        pytest.skip("needs rulebook v20 from before the fidgets rule")
    strengths = scriptgen.strengths_of
    monkeypatch.setattr(scriptgen, "strengths_of", lambda cfg, kind=None: strengths({**(cfg or {}), "rulebook": book}, kind))
    old = _html(tmp_path, "real")
    assert '"fidget"' not in old and '"smears":true' not in old.replace(" ", "")      # neither rule: as it was
    assert old.replace('"smears": true', "").replace('"smears":true', "").replace(",}", "}") == \
        off.replace(',"smears":true', "").replace(', "smears": true', "")


def test_the_plan_schema_has_the_fidget_switches_and_normalising_sets_them():
    shot_props = s5.PLAN_SCHEMA_V2["properties"]["shots"]["items"]
    # optional: fidgets are on unless the planner switches them off (forced to say, it wrote false nine times in ten)
    assert shot_props["properties"]["fidgets"] == {"type": "boolean"} and "fidgets" not in shot_props["required"]
    cprops = shot_props["properties"]["characters"]["items"]
    assert cprops["properties"]["fidgets"] == {"type": "boolean"} and "fidgets" not in cprops["required"]
    s = {"id": "s1", "start": 0.0, "end": 4.0, "props": [], "characters": [
        {"id": "a", "actions": [], "acting": [], "speaking": []},
        {"id": "b", "actions": [], "acting": [], "speaking": [], "fidgets": False}]}
    out = s5.normalize_series_shots([s, {**s, "id": "s2", "fidgets": False}])
    assert out[0]["fidgets"] is True and [c["fidgets"] for c in out[0]["characters"]] == [True, False]
    assert out[1]["fidgets"] is False
