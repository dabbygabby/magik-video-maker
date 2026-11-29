"""Acting choices (decision 0038): each move's speed and size, accents, holds, poses on twos, the new rig gestures,
walk moods, the planner's defaults and checks. Python (reelgen/acting.py, kitsettings, rig, composer, planner, looks),
the rig in node (real hose.js) and the kit in node (fake timeline). No rendering."""
import copy
import json
import math
import shutil
import subprocess
import sys

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import acting, composer, look_motion, rig_convert
from reelgen import kitsettings as ks
from reelgen import rig as R
from reelgen.config import ROOT, load_config
from reelgen.studio import looks
from tests.test_composer import _hero_info, _mini_reel, _tw, run_kit
from tests.test_motion_grammar import HARNESS_FN, KIT, NO_GASP, _look, _shot, run_rig
from tests.test_rig_side import ARJUN, HOSE, _leg, side_rig
from tests.test_series_plan import ctx, good, job  # noqa: F401  (fixtures)
from test_studio_looks import ANSWER  # noqa: F401
from test_studio_stories import env  # noqa: F401  (fixture)

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")
SNAP = math.sqrt(0.35)
NEW_GESTURES = ("hand_to_chin_l hand_to_chin_r hand_over_mouth_l hand_over_mouth_r wipe_tear_l wipe_tear_r rub_hands "
                "clenched_fists hug_self scratch_head_l scratch_head_r facepalm_l facepalm_r cover_ears shh_l shh_r "
                "beckon_l beckon_r arms_crossed hands_on_hips wave_l wave_r clap namaste pleading tauba "
                "hand_on_heart_l hand_on_heart_r finger_wag_l finger_wag_r forehead_slap_l forehead_slap_r").split()


# ================================================================================================ acting.py: the numbers
def test_timing_of_each_speed():
    """timing(): normal is 1/1/1, a snap arrives in 0.35 and lets go and winds up in its square root, slow likewise."""
    assert acting.timing("normal") == {"in": 1, "out": 1, "wind": 1}
    t = acting.timing("snap")
    assert t["in"] == pytest.approx(0.35) and t["out"] == pytest.approx(SNAP) and t["wind"] == pytest.approx(SNAP)
    assert acting.timing("quick")["in"] == pytest.approx(0.6)
    s = acting.timing("slow")
    assert s["in"] == pytest.approx(2.6) and s["out"] == pytest.approx(math.sqrt(2.6))
    assert acting.timing("bogus") == {"in": 1, "out": 1, "wind": 1}


def test_timing_follows_a_rulebook_override():
    """timing(): the rulebook's acting_speed_snap changes a snap's times."""
    t = acting.timing("snap", {"acting_speed_snap": 0.5})
    assert t["in"] == 0.5 and t["out"] == pytest.approx(math.sqrt(0.5))


def test_amplitude_by_size_speed_dial_and_cap():
    """amplitude(): sizes 0.6/1/1.5/2, a snap pushes x1.2 and a quick move x1.1, the cap is 2.2, the dial multiplies."""
    amp = acting.amplitude
    assert [amp("normal", s) for s in ("small", "normal", "big", "huge")] == [0.6, 1.0, 1.5, 2.0]
    assert amp("snap", "normal") == pytest.approx(1.2) and amp("quick", "normal") == pytest.approx(1.1)
    assert amp("snap", "huge") == 2.2                                   # 2.4 would break a face: capped
    assert amp("normal", "big", {"acting_dial": 1.2}) == pytest.approx(1.8)
    assert amp("normal", "huge", {"acting_dial": 1.2}) == 2.2           # the dial stays inside the cap
    assert amp("normal", "small", {"acting_size_small": 0.05}) == 0.2   # never below 0.2


def test_accent_frames_by_size():
    """accent(): nothing below big, 2 frames for big, 4 for huge."""
    assert acting.accent("small") == acting.accent("normal") == 0
    assert acting.accent("big") == pytest.approx(2 / 30, abs=1e-4)
    assert acting.accent("huge") == pytest.approx(4 / 30, abs=1e-4)


def test_rig_move_slow_eases_in_and_out():
    """rig_move: a slow move asks for an inOut ease on its main key (a slow arrival isn't a snappy back); others don't."""
    assert acting.rig_move({"do": "wave_r", "speed": "slow", "size": "normal"})["ease"] == "inOut"
    assert "ease" not in acting.rig_move({"do": "wave_r", "speed": "snap", "size": "normal"})
    assert "ease" not in acting.rig_move({"do": "wave_r", "speed": "normal", "size": "normal"})


def test_track_main_key_ease_defaults_and_item_ease():
    """rig.track: a gesture's main key defaults to "back", a reach (sparse pose) to "inOut", and an item `ease` wins."""
    gest = _track([{"t": 1.0, "pose": "wave_r", "hold": 0.8}], ANTIC)
    assert next(k for k in gest if k["t"] == 1.0)["ease"] == "back"
    reach = _track([{"t": 1.0, "pose": {"reach_r": ["head", 1, 1]}, "hold": 0.8}], ANTIC)
    assert next(k for k in reach if k["t"] == 1.0)["ease"] == "inOut"
    slow = _track([{"t": 1.0, "pose": "wave_r", "hold": 0.8, "ease": "inOut"}], ANTIC)
    assert next(k for k in slow if k["t"] == 1.0)["ease"] == "inOut"


def test_rig_move_fields():
    """rig_move(): a plain move adds nothing, a snap sets in/out/antic, a big one a size, accent, extreme and settle,
    and a reach keeps only the speed's times."""
    assert acting.rig_move({"do": "wave_r", "speed": "normal", "size": "normal"}) == {}
    snap = acting.rig_move({"do": "wave_r", "speed": "snap", "size": "normal"})
    assert snap["in"] == pytest.approx(0.3 * 0.35, abs=1e-4) and snap["out"] == pytest.approx(0.4 * SNAP, abs=1e-4)
    assert snap["antic"] == pytest.approx(SNAP, abs=1e-4) and "accent" not in snap
    big = acting.rig_move({"do": "wave_r", "speed": "normal", "size": "big"})
    assert big["size"] == 1.5 and big["accent"] == pytest.approx(2 / 30, abs=1e-4)
    assert big["extreme"] == pytest.approx(1.5 * (1 + 0.15), abs=1e-4) and big["settle"] > 0
    assert "in" not in big
    reach = acting.rig_move({"do": "reach", "speed": "snap", "size": "big"}, reach=True)
    assert "size" not in reach and "accent" not in reach and "extreme" not in reach
    assert reach["in"] == pytest.approx(0.3 * 0.35, abs=1e-4) and reach["antic"] == pytest.approx(SNAP, abs=1e-4)


# ================================================================================================ acting.py: the subject
def _c(cid, x=0.5, **kw):
    return {"id": cid, "x": x, **kw}


def test_subject_is_the_only_character_the_speaker_or_the_nearest_to_the_camera():
    """subject(): the lone character; else the line's speaker when on screen; else the one clearly nearest the camera's
    focus (margin 0.08); None when two are equally near or nobody is there."""
    assert acting.subject({"characters": [_c("a")]}, {"speaker": "zz"}) == "a"
    two = {"characters": [_c("a", 0.3), _c("b", 0.7)], "camera": {"focus_x": 0.5}}
    assert acting.subject(two, {"speaker": "b"}) == "b"
    assert acting.subject(two, {"speaker": "narrator"}) is None             # equally near the middle
    assert acting.subject({**two, "camera": {"focus_x": 0.35}}, None) == "a"
    near = {"characters": [_c("a", 0.45), _c("b", 0.55)], "camera": {"focus_x": 0.49}}
    assert acting.subject(near, None) is None                               # 0.04 vs 0.06: inside the 0.08 margin
    assert acting.subject({"characters": []}, None) is None


# ================================================================================================ acting.py: defaults
def _ln(start, end, speaker="a", beat=None, delivery="", i=0):
    out = {"start": start, "end": end, "speaker": speaker, "delivery": delivery, "scene": "s", "i": i}
    if beat:
        out["beat"] = beat
    return out


def _shot_of(chars, **kw):
    return {"id": "s1", "start": 0.0, "end": 12.0, **kw, "characters": chars}


def _mv(t, do="eyes_wide", **kw):
    return {"t": t, "do": do, "dur": 0.8, **kw}


def _one(shots):
    return shots[0]["characters"][0]["acting"][0]


def test_defaults_a_reveal_makes_the_lone_characters_move_big():
    """apply_defaults: one character, a line tagged reveal under the move -> size big."""
    shots = [_shot_of([_c("a", acting=[_mv(7.0)])])]
    lines = [_ln(0, 3, beat="hook"), _ln(6, 9, beat="reveal", i=1)]
    out = acting.apply_defaults(shots, lines)
    assert _one(out)["size"] == "big" and _one(out)["speed"] == "normal"
    assert "speed" not in _one(shots)                                       # the input is untouched


def test_defaults_a_listener_reacts_small_and_a_turn_makes_the_speaker_big():
    """apply_defaults: two characters, a plain line by A -> A normal, B small; the same on a turn line -> A big, B small."""
    chars = lambda: [_c("a", 0.3, acting=[_mv(4.0)]), _c("b", 0.7, acting=[_mv(4.0)])]   # noqa: E731
    for beat, want_a in ((None, "normal"), ("turn", "big")):
        lines = [_ln(0, 3, beat="hook"), _ln(3.5, 6, speaker="a", beat=beat, i=1)]
        out = acting.apply_defaults([_shot_of(chars())], lines)
        a, b = (c["acting"][0] for c in out[0]["characters"])
        assert (a["size"], b["size"]) == (want_a, "small")


def test_defaults_speed_comes_from_the_deliveries_and_a_flinch_always_snaps():
    """apply_defaults: shocked -> snap, sad and slow -> slow, a flinch snaps even on a sad line."""
    def speed_of(delivery, do="eyes_wide"):
        shots = [_shot_of([_c("a", acting=[_mv(4.0, do)])])]
        lines = [_ln(0, 3, beat="hook"), _ln(3.5, 6, delivery=delivery, i=1)]
        return _one(acting.apply_defaults(shots, lines))["speed"]
    assert speed_of("shocked, loud") == "snap"
    assert speed_of("sad and slow") == "slow"
    assert speed_of("sad and slow", "flinch") == "snap"
    assert speed_of("") == "normal"
    assert speed_of("", "forehead_slap_r") == "snap"                        # a gesture's own speed


def test_defaults_keep_the_planners_choices_and_fill_auto_or_missing():
    """apply_defaults: explicit speed/size stay, "auto" or missing are replaced."""
    shots = [_shot_of([_c("a", acting=[_mv(1.0, speed="slow", size="huge"), _mv(2.0, speed="auto", size="auto"), _mv(3.0)])])]
    out = acting.apply_defaults(shots, [_ln(0, 2, beat="hook")])[0]["characters"][0]["acting"]
    assert (out[0]["speed"], out[0]["size"]) == ("slow", "huge")
    for a in out[1:]:
        assert a["speed"] in acting.SPEEDS and a["size"] in acting.SIZES


def test_defaults_hold_and_freeze_are_always_normal():
    """apply_defaults: hold and freeze get normal/normal (they have no extreme to scale)."""
    shots = [_shot_of([_c("a", acting=[_mv(1.0, "hold"), _mv(2.0, "freeze")])])]
    out = acting.apply_defaults(shots, [_ln(0, 5, beat="reveal")])[0]["characters"][0]["acting"]
    assert all((a["speed"], a["size"]) == ("normal", "normal") for a in out)


def test_defaults_the_first_line_is_the_hook_when_none_is_tagged():
    """apply_defaults: with no hook tagged the first line counts as it (subject big); once tagged it doesn't."""
    shots = [_shot_of([_c("a", acting=[_mv(1.0), _mv(5.0)])])]
    out = acting.apply_defaults(shots, [_ln(0, 3), _ln(4, 7, i=1)])[0]["characters"][0]["acting"]
    assert (out[0]["size"], out[1]["size"]) == ("big", "normal")


def test_defaults_actions_reach_speed_and_walk_mood():
    """apply_defaults: a reach gets a speed (snap on a shocked line), a walk keeps a known mood and gets None for an
    unknown one, a turn's speed and mood become None."""
    acts = [{"kind": "reach", "t": 4.0, "dur": 1.0, "to": "head"}, {"kind": "walk_to", "t": 1.0, "mood": "angry"},
            {"kind": "walk_to", "t": 2.0, "mood": "none"}, {"kind": "walk_to", "t": 3.0},
            {"kind": "turn", "t": 5.0, "speed": "slow", "mood": "angry"}]
    lines = [_ln(0, 3, beat="hook"), _ln(3.5, 6, delivery="shocked", i=1)]
    out = acting.apply_defaults([_shot_of([_c("a", actions=acts)])], lines)[0]["characters"][0]["actions"]
    assert out[0]["speed"] == "snap"
    assert [out[1]["mood"], out[2]["mood"], out[3]["mood"]] == ["angry", None, None]
    assert out[4]["speed"] is None and out[4]["mood"] is None


def test_defaults_read_beats_from_the_beat_list_too():
    """beat_of / apply_defaults: a line without its own beat takes it from the beats list by (scene, i)."""
    beats = [{"beat": "reveal", "start": 6, "end": 9, "text": "x", "scene": "s", "i": 1}]
    shots = [_shot_of([_c("a", acting=[_mv(7.0)])])]
    out = acting.apply_defaults(shots, [_ln(0, 3, beat="hook"), _ln(6, 9, i=1)], beats)
    assert _one(out)["size"] == "big"


# ================================================================================================ acting.py: holds
def _hold_shot(*acting_items, actions=None):
    ch = {"id": "a", "acting": list(acting_items)}
    if actions:
        ch["actions"] = actions
    return _shot_of([ch], end=6.0)


def test_holds_grow_a_move_so_it_lets_go_when_the_hold_ends():
    """apply_holds: eyes_wide t=1 dur=1 would release at 2.25, inside a hold of 1.2-3.2, so its dur grows so that it
    releases at 3.2; a move that lets go before the hold and step_back/freeze are untouched."""
    hold = _mv(1.2, "hold"); hold["dur"] = 2
    early = {"t": 0.0, "do": "brows_raise", "dur": 0.5}
    caught = {"t": 1.0, "do": "eyes_wide", "dur": 1.0}
    shots = [_hold_shot(early, caught, hold, {"t": 1.5, "do": "step_back", "dur": 1}, {"t": 1.6, "do": "freeze", "dur": 1})]
    out = acting.apply_holds(shots)[0]["characters"][0]["acting"]
    assert out[0]["dur"] == 0.5
    assert acting.release_t(out[1]) == pytest.approx(3.2, abs=1e-3) and out[1]["dur"] == pytest.approx(1.95, abs=1e-3)
    assert out[3]["dur"] == 1 and out[4]["dur"] == 1
    assert shots[0]["characters"][0]["acting"][1]["dur"] == 1.0             # the input is untouched


def test_holds_use_the_moves_speed_and_grow_a_reach_too():
    """apply_holds: a slow move arrives later so its release is later; a reach inside the hold grows too."""
    hold = {"t": 1.2, "do": "hold", "dur": 3.0}
    slow = {"t": 1.0, "do": "eyes_wide", "dur": 1.0, "speed": "slow"}       # arrives in 0.65: releases at 2.65
    reach = {"kind": "reach", "t": 1.0, "dur": 1.0, "to": "head", "hand": "r"}   # releases at 2.3
    out = acting.apply_holds([_hold_shot(slow, hold, actions=[reach])])[0]["characters"][0]
    assert acting.release_t(out["acting"][0]) == pytest.approx(4.2, abs=1e-3)
    assert out["actions"][0]["dur"] == pytest.approx(1.0 + (4.2 - 2.3), abs=1e-3)


def test_shots_without_holds_come_back_as_the_same_object():
    """apply_holds: no hold anywhere -> the very same list (nothing copied)."""
    shots = [_hold_shot({"t": 1.0, "do": "eyes_wide", "dur": 1.0})]
    assert acting.apply_holds(shots) is shots


# ================================================================================================ acting.py: checks
def test_face_cover_overlap_is_a_problem_but_not_after_the_expression_lets_go():
    """face_cover_problems: a facepalm during a big scared -> one problem naming both; after it lets go -> none."""
    scared = {"t": 1.0, "do": "scared", "dur": 1.0, "size": "big"}
    bad = [_shot_of([_c("a", acting=[scared, {"t": 1.5, "do": "facepalm_r", "dur": 0.8}])])]
    errs = acting.face_cover_problems(bad)
    assert len(errs) == 1 and "facepalm_r" in errs[0] and "scared" in errs[0]
    ok = [_shot_of([_c("a", acting=[scared, {"t": 3.0, "do": "facepalm_r", "dur": 0.8}])])]
    assert acting.face_cover_problems(ok) == []


def test_face_cover_only_when_the_expression_is_the_point():
    """face_cover_problems: a normal eyes_wide in a two-character medium shot is not the point; in a close-up of its one
    character it is. A reach to the mouth covers."""
    eyes = {"t": 1.0, "do": "eyes_wide", "dur": 1.0, "size": "normal"}
    cover = {"t": 1.5, "do": "hand_over_mouth_r", "dur": 0.8}
    medium = [_shot_of([_c("a", 0.3, acting=[eyes, cover]), _c("b", 0.7)], framing="medium")]
    assert acting.face_cover_problems(medium) == []
    close = [_shot_of([_c("a", acting=[eyes, cover])], framing="close_up")]
    assert len(acting.face_cover_problems(close)) == 1
    reach = [_shot_of([_c("a", acting=[eyes], actions=[{"kind": "reach", "t": 1.5, "dur": 1.0, "to": "mouth"}])],
                      framing="close_up")]
    assert len(acting.face_cover_problems(reach)) == 1


def _reveal(start=4.0, end=6.0):
    return [{"beat": "reveal", "start": start, "end": end, "text": "the truth", "scene": "s", "i": 0}], \
        [_ln(start, end)]


def test_a_reveal_needs_a_big_move_on_its_subject():
    """beat_move_problems: a big move inside [start-0.4, end] -> none; only normal/small -> one problem naming the subject."""
    beats, lines = _reveal()
    shot = lambda size, t=4.2: [{"id": "s1", "start": 3.0, "end": 7.0,      # noqa: E731
                                 "characters": [_c("a", acting=[{"t": t, "do": "eyes_wide", "size": size}])]}]
    assert acting.beat_move_problems(shot("big"), lines, beats) == []
    assert acting.beat_move_problems(shot("huge", 3.7), lines, beats) == []         # a little before the line counts
    for size in ("normal", "small"):
        errs = acting.beat_move_problems(shot(size), lines, beats)
        assert len(errs) == 1 and "subject a" in errs[0] and "REVEAL" in errs[0]


def test_beat_check_skips_shots_with_nobody_and_other_beats():
    """beat_move_problems: a shot with no characters (or a proof beat) is skipped."""
    beats, lines = _reveal()
    assert acting.beat_move_problems([{"id": "s1", "start": 3.0, "end": 7.0, "characters": []}], lines, beats) == []
    proof = [{**beats[0], "beat": "proof"}]
    one = [{"id": "s1", "start": 3.0, "end": 7.0, "characters": [_c("a")]}]
    assert acting.beat_move_problems(one, lines, proof) == []


# ================================================================================================ the planner
def _props(schema, *path):
    node = schema
    for p in path:
        node = node["properties"][p]
        node = node.get("items", node)
    return node["properties"]


def test_plan_schema_offers_speed_size_and_mood():
    """PLAN_SCHEMA_V2: acting items have speed and size enums (+ auto); actions speed (+ auto) and mood (+ none)."""
    ac = _props(s5.PLAN_SCHEMA_V2, "shots", "characters", "acting")
    assert ac["speed"]["enum"] == list(acting.SPEEDS) + ["auto"] and ac["size"]["enum"] == list(acting.SIZES) + ["auto"]
    an = _props(s5.PLAN_SCHEMA_V2, "shots", "characters", "actions")
    # "none" and "" both mean empty (s5_plan.BLANK): the CLI re-asks the whole plan for one refused value
    assert an["mood"]["enum"] == list(acting.MOODS) + ["none", ""]
    assert an["speed"]["enum"] == list(acting.SPEEDS) + ["auto", "none", ""]


def test_normalize_keeps_walk_mood_and_reach_speed_and_blanks_the_rest():
    """normalize_series_shots: walk_to keeps mood angry (None for "none"), reach keeps speed slow, a turn's mood/speed
    become None, and an action without those keys (older plans) gets no new keys."""
    acts = [{"kind": "walk_to", "t": 1, "dur": 2, "x": 0.5, "y": 0.8, "mood": "angry"},
            {"kind": "walk_to", "t": 4, "dur": 2, "x": 0.6, "y": 0.8, "mood": "none"},
            {"kind": "reach", "t": 1, "dur": 1, "hand": "r", "to": "head", "speed": "slow"},
            {"kind": "turn", "t": 2, "heading": "away", "mood": "angry", "speed": "snap"},
            {"kind": "walk_to", "t": 7, "dur": 1, "x": 0.4, "y": 0.8}]
    out = s5.normalize_series_shots([{"id": "s1", "start": 0.0, "end": 9.0,
                                      "characters": [{"id": "a", "acting": [], "actions": copy.deepcopy(acts)}]}])
    a = out[0]["characters"][0]["actions"]
    assert a[0]["mood"] == "angry" and a[1]["mood"] is None and a[2]["speed"] == "slow"
    assert a[3]["mood"] is None and a[3]["speed"] is None
    assert "mood" not in a[4] and "speed" not in a[4]


def _with_acting(plan, shot_i, cid, items):
    for c in plan["shots"][shot_i]["characters"]:
        if c["id"] == cid:
            c["acting"] = items
    return plan


def test_check_series_settles_every_speed_and_size(ctx):  # noqa: F811
    """check_series: after it every acting item has a concrete speed and size (no "auto")."""
    ctx["strengths"] = {}
    plan = _with_acting(good(), 0, "mohit", [{"t": 1.0, "do": "eyes_wide", "dur": 1.0, "speed": "auto", "size": "auto"},
                                            {"t": 2.0, "do": "brows_raise", "dur": 0.8}])
    shots = s5.check_series(plan, ctx)
    items = [a for s in shots for c in s["characters"] for a in c["acting"]]
    assert items and all(a["speed"] in acting.SPEEDS and a["size"] in acting.SIZES for a in items)


def test_the_face_cover_check_runs_only_while_its_rule_is_published(ctx):  # noqa: F811
    """series_errors: with storyboard.secondary-action in the strengths a facepalm over a big scared is an error
    ("covers the face"); without the rule the check is silent."""
    plan = _with_acting(good(), 0, "mohit", [{"t": 1.0, "do": "scared", "dur": 1.0, "size": "big"},
                                            {"t": 1.4, "do": "facepalm_r", "dur": 0.8}])
    ctx["strengths"] = {"storyboard.secondary-action": "must"}
    with pytest.raises(ValueError, match="covers the face"):
        s5.check_series(copy.deepcopy(plan), ctx, repair=False)      # the check itself (code repairs it otherwise)
    ctx["strengths"] = {}
    try:
        s5.check_series(copy.deepcopy(plan), ctx, repair=False)
    except ValueError as e:                  # it may fail for other reasons (a character without a rig can't facepalm)
        assert "covers the face" not in str(e)


def test_the_reveal_check_runs_only_while_its_rule_is_published(ctx):  # noqa: F811
    """series_errors: with storyboard.acting-timing a reveal with no big move on its subject is an error; a big move
    satisfies it; without the rule the check is silent."""
    ctx["beats"] = [{"beat": "reveal", "start": 3.3, "end": 6.0, "text": "the truth", "scene": "sA", "i": 1, "n": 0}]
    plan = lambda size: _with_acting(good(), 1, "mohit", [{"t": 3.5, "do": "eyes_wide", "dur": 1.0, "size": size}])  # noqa: E731
    ctx["strengths"] = {"storyboard.acting-timing": "must"}
    with pytest.raises(ValueError, match="REVEAL"):
        s5.check_series(plan("normal"), ctx, repair=False)           # the check itself (code repairs it otherwise)
    try:
        s5.check_series(plan("big"), ctx, repair=False)
    except ValueError as e:
        assert "REVEAL" not in str(e)
    ctx["strengths"] = {}
    try:
        s5.check_series(plan("normal"), ctx, repair=False)
    except ValueError as e:
        assert "REVEAL" not in str(e)


# ================================================================================================ rig.track
def _track(items, antic=None, start=0.0):
    return R.track(start, items, antic)


ANTIC = {"share": 0.15, "dur": 0.13}


def test_track_without_acting_choices_has_the_old_shape():
    """rig.track: no new fields -> t/pose/dur/ease/part only: wind-up 0.13 s, in 0.3, out 0.4."""
    keys = _track([{"t": 1.0, "pose": "wave_r", "hold": 0.8}], ANTIC)
    assert keys[1] == {"t": 0.87, "pose": "wave_r", "dur": 0.13, "ease": "inOut", "part": -0.15}
    assert keys[2] == {"t": 1.0, "pose": "wave_r", "dur": 0.3, "ease": "back"}
    assert keys[3] == {"t": 2.1, "pose": R.STANCE, "dur": 0.4, "ease": "inOut"}
    assert len(keys) == 4 and not any("size" in k for k in keys)


def test_track_in_out_and_antic_set_the_times():
    """rig.track: in is the main key's dur, the release starts at t + in + hold for out, the wind-up is 0.13 x antic
    but never under two frames."""
    keys = _track([{"t": 1.0, "pose": "shrug", "hold": 0.8, "in": 0.1, "out": 0.2, "antic": 1.5}], ANTIC)
    wind, main, rel = keys[1], keys[2], keys[3]
    assert wind["dur"] == pytest.approx(0.195) and wind["t"] == pytest.approx(1.0 - 0.195)
    assert main["t"] == 1.0 and main["dur"] == 0.1
    assert rel["t"] == pytest.approx(1.9) and rel["dur"] == 0.2
    fast = _track([{"t": 1.0, "pose": "shrug", "hold": 0.8, "antic": 0.1}], ANTIC)
    assert fast[1]["dur"] == pytest.approx(2 / 30, abs=1e-3)


def test_track_size_and_accent():
    """rig.track: size goes on the wind-up and the main key; an accent hits the extreme, settles to the plain size at
    t + in + accent, then releases."""
    sized = _track([{"t": 1.0, "pose": "shrug", "hold": 0.8, "size": 1.5}], ANTIC)
    assert [k.get("size") for k in sized[1:3]] == [1.5, 1.5] and "size" not in sized[3]
    keys = _track([{"t": 1.0, "pose": "shrug", "hold": 0.8, "size": 1.5, "accent": 2 / 30, "extreme": 1.725,
                    "settle": 0.21}], ANTIC)
    snap = next(k for k in keys if k["t"] == 1.0)
    assert snap["ease"] == "snap" and snap["size"] == 1.725 and snap["dur"] == 0.3
    settle = next(k for k in keys if k["t"] == pytest.approx(1.0 + 0.3 + 2 / 30, abs=1e-3))
    assert settle["size"] == 1.5 and settle["dur"] == pytest.approx(0.21) and settle["ease"] == "inOut"
    assert keys[-1]["pose"] == R.STANCE and keys[-1]["t"] == pytest.approx(2.1)


def test_track_cycle_alternates_and_ends_on_the_gesture():
    """rig.track: a cycle alternates the other pose and the gesture every half period between arrival and release, an
    even number of keys, the last one back on the gesture, none past the release."""
    for hold in (2.0, 0.9):
        keys = _track([{"t": 1.0, "pose": "wave_r", "hold": hold, "size": 1.5,
                        "cycle": {"pose": "wave_r~b", "period": 0.4}}], ANTIC)
        rel = keys[-1]
        cyc = [k for k in keys if k["t"] >= 1.3 - 1e-6 and k is not rel and k["dur"] == 0.2]
        assert len(cyc) % 2 == 0 and len(cyc) >= 4
        assert [k["pose"] for k in cyc] == ["wave_r~b", "wave_r"] * (len(cyc) // 2)
        assert all(k["size"] == 1.5 for k in cyc)
        assert all(k["t"] + k["dur"] <= rel["t"] + 1e-6 for k in cyc)
        assert rel["t"] == pytest.approx(1.0 + 0.3 + hold)


# ================================================================================================ hose.js: size and gestures
@needs_node
def test_amp_scales_the_body_fully_and_the_arms_by_a_quarter():
    """hose.js amp: size 1.5 puts shrug/head_tilt at 1.5x their offset from rest and the arm angles at 1.25x; size 1 or
    missing is exactly the pose."""
    code = ("const rest = rig.full('rest'), full = rig.full('shrug');"
            "const at = (k) => rig.at([{t:0,pose:'rest'}, Object.assign({t:0,pose:'shrug',dur:0.3,ease:'inOut'}, k)], 1);"
            "return {rest, full, big: at({size:1.5}), one: at({size:1}), none: at({})};")
    g = run_rig(code)
    rest, full, big = g["rest"], g["full"], g["big"]
    body = [c for c in ("shrug", "head_tilt") if abs(full[c] - rest[c]) > 1e-6]
    assert body
    for c in body:
        assert big[c] == pytest.approx(rest[c] + 1.5 * (full[c] - rest[c]))
    arms = [c for c in full if c.split("_")[0] in ("shoulder", "elbow", "wrist") and isinstance(full[c], (int, float))
            and abs(full[c] - rest[c]) > 1e-6]
    assert arms
    for c in arms:
        assert big[c] == pytest.approx(rest[c] + 1.25 * (full[c] - rest[c]))
    for k in ("one", "none"):
        assert all(g[k][c] == pytest.approx(full[c]) for c in full if isinstance(full[c], (int, float)))


LAND_JS = ("const out = {}; const P = rig.at([{t:0,pose:'rest'},{t:0,pose:'hands_on_head',dur:0.3,size:1.6}], 1);"
           "rig.set(P); const hp = rig.state.pts;"
           "out.targets = ['l','r'].map(k => !!P['_target_'+k]);"
           "out.miss = ['l','r'].map(k => Math.hypot(hp['hand_'+k][0]-P['_target_'+k][0], hp['hand_'+k][1]-P['_target_'+k][1]));"
           "return out;")


@needs_node
def test_amp_keeps_a_reached_hand_on_its_spot():
    """hose.js amp: hands_on_head at size 1.6 still lands its hands within 3 units of their targets."""
    g = run_rig(LAND_JS)
    assert g["targets"] == [True, True] and all(m < 3.0 for m in g["miss"]), g["miss"]


@needs_node
def test_amp_never_breaks_a_joint_even_at_size_four():
    """hose.js amp: after rig.set of any pose at size 4 every channel is inside its joint range."""
    code = ("const out = [];"
            "for (const name of Object.keys(rig.poses)) {"
            "  const Q = rig.at([{t:0,pose:'rest'},{t:0,pose:name,dur:0.3,size:4}], 1); rig.set(Q);"
            "  for (const ch of Hose.channels) { const r = Hose.range(rig.cur, ch); const v = rig.cur[ch];"
            "    if (r && typeof v === 'number' && (v < r[0] - 1e-6 || v > r[1] + 1e-6)) out.push([name, ch, v, r]); } }"
            "return out;")
    assert run_rig(code) == []


@needs_node
@pytest.mark.parametrize("rig_name", ["front", "side"])
def test_every_gesture_solves_on_the_front_and_side_rigs(rig_name):
    """hose.js: every pose of the table (cycle poses `~b` included) verifies without throwing; on the front rig every
    hand that was sent somewhere ends within REACH_MAX."""
    rig = ARJUN if rig_name == "front" else side_rig()
    table = R.poses_for(rig)
    assert any(n.endswith(R.CYCLE) for n in table)
    code = ("const out = {}; for (const n of Object.keys(rig.poses)) { try { out[n] = rig.verify(n).miss; }"
            "catch (e) { out[n] = 'ERR ' + e.message; } } return out;")
    got = run_rig(code, rig=rig, table=table)
    assert set(got) == set(table)
    assert [n for n, m in got.items() if isinstance(m, str)] == []
    if rig_name == "front":
        far = {n: m for n, m in got.items() for v in m.values() if v > rig_convert.REACH_MAX}
        assert far == {}


@needs_node
@pytest.mark.parametrize("rig_name", ["front", "side"])
def test_a_repeating_gesture_goes_between_its_poses_without_flipping_a_joint(rig_name):
    """hose.js: a cycle goes back and forth between a gesture's pose and its `~b` pose, so the two must bend each
    joint the same way: on Kabir's rig the clap's elbows once solved bent opposite ways and every clap swung the arms
    straight down through the hips (found on the demo render). No arm joint may jump more than 90 degrees."""
    rig = ARJUN if rig_name == "front" else side_rig()
    table = R.poses_for(rig)
    code = ("const out = {}; for (const n of Object.keys(rig.poses)) { if (!n.endsWith('~b')) continue;"
            "  const a = rig.full(n.slice(0, -2)), b = rig.full(n); let worst = 0;"
            "  for (const k of ['shoulder_l','elbow_l','wrist_l','shoulder_r','elbow_r','wrist_r'])"
            "    worst = Math.max(worst, Math.abs(a[k] - b[k]));"
            "  out[n] = worst; } return out;")
    got = run_rig(code, rig=rig, table=table)
    assert got and {n: w for n, w in got.items() if w > 90} == {}


def test_the_new_gestures_exist_and_have_their_marks():
    """rig: the 31 new gesture names exist; covers_face, own_speed and cycle_period read the library."""
    assert set(NEW_GESTURES) <= set(R.gesture_names())
    for name in ("facepalm_r", "hand_over_mouth_l", "shh_r", "wipe_tear_r", "forehead_slap_l", "mouth", "forehead"):
        assert R.covers_face(name), name
    for name in ("wave_r", "clap", "namaste", "head", "nothing"):
        assert not R.covers_face(name), name
    assert R.own_speed("forehead_slap_r") == "snap" and R.own_speed("namaste") == "slow"
    assert R.own_speed("shrug") is None
    assert R.cycle_period("wave_r") > 0 and R.cycle_period("namaste") is None


# ================================================================================================ hose.js: walk moods
def _walk_args(**extra):
    dist = 0.62 * _leg() * 3
    return {"t": 0, "dur": 1.6, "dist": dist, **extra}


SIDE = {"rig": None, "table": {"rest": {"facing": "right"}}}


def _side(code, args=None):
    return run_rig(code, args=args, rig=side_rig(), table={"rest": {"facing": "right"}})


@needs_node
def test_mood_gaits_differ_from_the_plain_walk_and_amount_zero_is_plain():
    """hose.js gaitOf: angry swings more, leans more and makes fists; amount 0 gives GAIT's own numbers."""
    code = ("const a = Hose.gaitOf('angry'), z = Hose.gaitOf('angry', 0);"
            "return {GAIT: Hose.GAIT, a, z, none: Hose.gaitOf(null)};")
    g = _side(code)
    G = g["GAIT"]
    assert g["a"]["arm"] > G["arm"] and g["a"]["lean"] > G["lean"] and g["a"]["hand"] == "fist"
    assert g["none"] == G
    assert all(g["z"][k] == pytest.approx(G[k]) for k in G)


@needs_node
def test_mood_changes_how_many_steps_a_walk_takes():
    """hose.js walkSteps: for the same distance and time a scared walk takes more steps than a plain one, a tired one
    no more."""
    code = ("const w = args; const n = (m) => Hose.walkSteps(rig.rig, w.dist, w.dur, m, 1);"
            "return {plain: n(null), scared: n('scared'), tired: n('tired')};")
    g = _side(code, _walk_args())
    assert g["scared"] > g["plain"] >= g["tired"]


@needs_node
def test_mid_walk_posture_of_each_mood():
    """hose.js Rig.walk: angry leans more than plain and fists the hands (unless one holds something); scared crunches
    and shrugs; happy sinks deeper at a step contact."""
    code = ("const w = args, rest = rig.full('rest');"
            "const mk = (m, steps) => Object.assign({}, w, {steps: steps, mood: m});"
            "const steps = Hose.walkSteps(rig.rig, w.dist, w.dur, null, 1);"
            "const mid = (m, P) => rig.walk(P || rest, mk(m, steps), 0.8);"
            "const held = Object.assign({}, rest, {held_r: 'phone'});"
            "const lowest = (m) => { let b = -1e9; for (let t = 0.2; t <= 1.4; t += 0.01) b = Math.max(b, rig.walk(rest, mk(m, steps), t).body_y); return b; };"
            "return {rest: {lean: rest.lean, crunch: rest.crunch, shrug: rest.shrug, hand_r: rest.hand_r},"
            "  plain: mid(null), angry: mid('angry'), angry_held: mid('angry', held), scared: mid('scared'),"
            "  low_plain: lowest(null), low_happy: lowest('happy')};")
    g = _side(code, _walk_args())
    assert g["angry"]["lean"] > g["plain"]["lean"] and g["angry"]["hand_r"] == "fist"
    assert g["plain"]["hand_r"] == g["rest"]["hand_r"] and g["angry_held"]["hand_r"] != "fist"
    assert g["scared"]["crunch"] > g["rest"]["crunch"] and g["scared"]["shrug"] > g["rest"]["shrug"]
    assert g["low_happy"] > g["low_plain"]


# ================================================================================================ the kit: speed and size
def _acting_kit(do, t=1.0, dur=0.8, settings=None, shot_end=6.0, **kw):
    shot = {"id": "s1", "start": 0.0, "end": shot_end,
            "characters": [{"id": "hero", "acting": [{"t": t, "do": do, "dur": dur, **kw}]}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}})
    if settings:
        reel["settings"] = settings
    return run_kit(reel, missing=NO_GASP)


def _head_tw(calls, key="rotation"):
    return [c for c in _tw(calls, "s1-hero-head", "fromTo") if key in c["to"] and not c["to"].get("yoyo")]


@needs_node
@pytest.mark.parametrize("speed,f", [("snap", 0.35), ("normal", 1.0), ("slow", 2.6)])
def test_speed_changes_the_key_times_of_a_head_tilt(speed, f):
    """kit: head_tilt_right at t=1 arrives in 0.25 x f, lets go at 1 + in + dur over 0.35 x sqrt(f), and winds up in
    its square root (never under two frames)."""
    tw = _head_tw(_acting_kit("head_tilt_right", speed=speed, size="normal"))
    wind = [c for c in tw if c["t"] < 1.0]
    main = [c for c in tw if c["t"] == 1.0][0]
    rel = [c for c in tw if c["t"] > 1.0][-1]
    assert main["to"]["duration"] == pytest.approx(0.25 * f, abs=2e-3)
    assert rel["t"] == pytest.approx(1 + main["to"]["duration"] + 0.8, abs=2e-3)
    assert rel["to"]["duration"] == pytest.approx(0.35 * math.sqrt(f), abs=2e-3)
    assert wind and wind[0]["to"]["duration"] >= 2 / 30 - 1e-3
    if speed == "snap":
        normal = _head_tw(_acting_kit("head_tilt_right"))
        assert wind[0]["to"]["duration"] < [c for c in normal if c["t"] < 1.0][0]["to"]["duration"]


def _peak(calls, prop="rotation", sel=_head_tw):
    vals = [abs(c["to"][prop]) for c in sel(calls, prop) if c["t"] >= 1.0]
    return vals


@needs_node
def test_size_scales_the_extreme_within_the_limits():
    """kit: head_tilt_right small 4.8, big settles at 12, huge+snap never past LIM.tilt 18 (its accent included);
    eyes_wide huge scale <= 1.5; brows_raise small -8.4."""
    small = _head_tw(_acting_kit("head_tilt_right", size="small", speed="normal"))
    assert [c["to"]["rotation"] for c in small if c["t"] == 1.0] == [4.8]
    big = _head_tw(_acting_kit("head_tilt_right", size="big", speed="normal"))
    assert 12 in [c["to"]["rotation"] for c in big]
    huge = _head_tw(_acting_kit("head_tilt_right", size="huge", speed="snap"))
    assert max(abs(c["to"]["rotation"]) for c in huge) <= 18 + 1e-6
    assert max(abs(c["to"]["rotation"]) for c in huge) > 12
    eyes = _tw(_acting_kit("eyes_wide", size="huge", speed="normal"), "s1-hero-eyes", "fromTo")
    scales = [c["to"]["scale"] for c in eyes if "scale" in c["to"]]
    assert scales and max(scales) <= 1.5 + 1e-6 and max(scales) > 1.28
    brows = _tw(_acting_kit("brows_raise", size="small", speed="normal"), "s1-hero-brows", "fromTo")
    assert [c["to"]["y"] for c in brows if c["t"] == 1.0] == [-8.4]


@needs_node
def test_a_big_step_goes_one_and_a_half_times_as_far():
    """kit: step_forward big moves the actor 1.5x as far as a normal one."""
    def dx(size):
        calls = _acting_kit("step_forward", size=size, speed="normal")
        xs = [c["to"]["x"] for c in _tw(calls, "s1-hero", "to") if isinstance(c["to"].get("x"), str) and c["t"] == 1.0]
        return float(xs[0].lstrip("+="))
    assert dx("big") / dx("normal") == pytest.approx(1.5, rel=1e-2)


@needs_node
def test_big_moves_hold_their_extreme_then_settle():
    """kit: a big head tilt goes past the peak (power3.out), holds two frames and settles to 12; huge holds four; a
    normal one has no settle tween and arrives with a back.out ease."""
    for size, frames in (("big", 2), ("huge", 4)):
        tw = _head_tw(_acting_kit("head_tilt_right", size=size, speed="normal"))
        main = [c for c in tw if c["t"] == 1.0][0]
        assert main["to"]["ease"] == "power3.out"
        peak = 12 if size == "big" else 16
        ext = main["to"]["rotation"]
        assert ext > peak - 1e-6
        settle = [c for c in tw if c["from"]["rotation"] == ext and c is not main][0]
        assert settle["t"] == pytest.approx(1 + 0.25 + frames / 30, abs=2e-3)
        assert settle["to"]["rotation"] == pytest.approx(peak, abs=1e-6) if size == "big" else settle["to"]["rotation"] < ext
    tw = _head_tw(_acting_kit("head_tilt_right", size="normal", speed="normal"))
    assert [c["to"]["ease"] for c in tw if c["t"] == 1.0][0].startswith("back.out")
    slow = _head_tw(_acting_kit("head_tilt_right", size="normal", speed="slow"))
    assert [c["to"]["ease"] for c in slow if c["t"] == 1.0][0].startswith("back.inOut")   # a slow move eases in too
    assert len([c for c in tw if c["t"] >= 1.0]) == 2                        # arrive and release, no settle


# ================================================================================================ the kit: holds
def _hold_reel(blinks=None, with_hold=True):
    acting_items = [{"t": 1.0, "do": "eyes_wide", "dur": 1.0}]
    if with_hold:
        acting_items.append({"t": 1.2, "do": "hold", "dur": 2.0})
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero", "acting": acting_items}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}})
    if blinks:
        reel["blinks"] = blinks
    return run_kit(reel, missing=NO_GASP)


@needs_node
def test_a_hold_pauses_breathing_and_blinks():
    """kit: with a hold at 1.2-3.2 no breathing tween starts or runs inside it, and the blink at 2.0 is dropped while
    0.5 and 4.0 stay; without a hold today's single breathing tween (repeat 2) plays."""
    calls = _hold_reel({"s1": {"hero": [0.5, 2.0, 4.0]}})
    breath = [c for c in _tw(calls, "s1-hero-body", "fromTo") if c["to"].get("yoyo")]
    assert breath
    for c in breath:
        t0, t1 = c["t"], c["t"] + c["to"]["duration"] * (c["to"].get("repeat", 0) + 1)
        assert t0 >= 3.2 - 1e-6 or t1 <= 1.2 + 1e-6, (t0, t1)
    blink_ts = {c["t"] for c in _tw(calls, "s1-hero-eye-l", "fromTo")}
    assert 2.0 not in blink_ts and {0.5, 4.0} <= blink_ts
    plain = _hold_reel(with_hold=False)
    one = [c for c in _tw(plain, "s1-hero-body", "fromTo") if c["to"].get("yoyo")]
    assert len(one) == 1 and one[0]["t"] == 0 and one[0]["to"]["repeat"] == math.floor(6 / 1.6) - 1


# ================================================================================================ the kit: on twos
# A fake page whose gsap.timeline() is a second recorder: on twos the kit puts character tweens there and drives it from
# one clock tween on the main timeline (its onUpdate seeks the child to the grid time); the harness plays that clock
# frame by frame and records the times the child is sent to.
TWOS_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const calls = [], els = {};
function el(id) {
  if (!els[id]) els[id] = { id: id, querySelector: () => el(id + "|q"), querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }) };
  return els[id];
}
const document = { getElementById: (id) => (spec.missing || []).includes(id) ? null : el(id), querySelectorAll: () => [] };
function recorder(on) {
  const o = {};
  for (const m of ["fromTo", "to", "set", "from"]) o[m] = function (target, a, b, c) {
    const id = typeof target === "string" ? target : target && target.id;
    calls.push(m === "fromTo" ? { m, id, from: a, to: b, t: c, on } : { m, id, to: a, t: b, on });
    return o;
  };
  return o;
}
let now = 0;
const tl = recorder("main");
tl.time = function (t) { if (t === undefined) return now; now = t; return tl; };
const sent = [];
const child = recorder("child");
child.time = function (t) { if (t === undefined) return sent.length ? sent[sent.length - 1] : 0; sent.push(t); return child; };
const win = {};
if (spec.gsap) win.gsap = { timeline: () => child };
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document, console });
win.kit.build(tl, spec.reel, {});
const clock = calls.find((c) => c.on === "main" && c.to && typeof c.to.onUpdate === "function" && !c.id);
const frames = [];
if (clock) for (let f = 0; f <= 90; f++) { now = f / 30; clock.to.onUpdate(); frames.push([f, sent[sent.length - 1]]); }
const out = JSON.parse(JSON.stringify(calls, (k, v) => typeof v === "function" ? "fn" : v));
process.stdout.write(JSON.stringify({ calls: out, frames, clock: !!clock }));
"""


def run_twos(reel, gsap=True):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    spec = {"kit": str(KIT), "reel": reel, "missing": NO_GASP, "gsap": gsap}
    p = subprocess.run(["node", "-e", TWOS_HARNESS], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def _twos_reel(steps):
    shot = {"id": "s1", "start": 0.0, "end": 6.0,
            "camera": {"type": "push_in", "from": 1, "to": 1.1, "focus_x": 0.5, "focus_y": 0.5},
            "characters": [{"id": "hero", "acting": [{"t": 1.0, "do": "head_tilt_right", "dur": 0.8}]}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}})
    if steps:
        reel["settings"] = {"motion_steps": steps}
    return reel


@needs_node
def test_on_twos_characters_go_on_a_stepped_timeline_and_the_camera_stays_smooth():
    """kit: motion_steps 2 puts the head tilt's tweens (same times and eases) on the characters' own timeline and the
    camera on the main one; one clock tween on the main timeline drives the characters' timeline."""
    got = run_twos(_twos_reel(2))
    head = [c for c in got["calls"] if c.get("id") == "s1-hero-head" and "rotation" in c["to"]]
    assert head and all(c["on"] == "child" for c in head)
    assert [c["t"] for c in head] == [c["t"] for c in run_twos(_twos_reel(None))["calls"]
                                      if c.get("id") == "s1-hero-head" and "rotation" in c["to"]]
    cam = [c for c in got["calls"] if c.get("id") == "s1-cam"]
    assert cam and all(c["on"] == "main" for c in cam)
    assert got["clock"]


@needs_node
@pytest.mark.parametrize("steps", [2, 3])
def test_on_twos_poses_change_only_on_the_grid(steps):
    """kit: played frame by frame, the characters' timeline is sent to the last grid point at or before each frame:
    it only moves on every `steps`-th frame, and to exactly that frame's time."""
    frames = run_twos(_twos_reel(steps))["frames"]
    for f, t in frames:
        assert t == pytest.approx((f // steps) * steps / 30, abs=1e-9), (f, t)


@needs_node
def test_on_ones_and_missing_gsap_keep_every_tween_on_the_main_timeline():
    """kit: motion_steps 1 (default) and a page without gsap.timeline keep characters on the main timeline, no clock."""
    for got in (run_twos(_twos_reel(None)), run_twos(_twos_reel(1)), run_twos(_twos_reel(2), gsap=False)):
        assert not got["clock"] and all(c["on"] == "main" for c in got["calls"])


# ================================================================================================ the kit: walk moods
def _walk_kit(mood=None, x=0.85, settings=None, side=False, dur=2.0):
    a = {"do": "walk_to", "x": x, "y": 0.8, "t": 1.0, "dur": dur}
    if mood:
        a["mood"] = mood
    shot = {"id": "s1", "start": 0.0, "end": 8.0, "characters": [{"id": "hero", "actions": [a]}]}
    info = _hero_info()
    if side:
        piv = {"body": [300, 880], "head": [300, 350], "arm-l": [300, 382], "arm-r": [300, 382],
               "leg-l": [300, 640], "leg-r": [300, 640]}
        info = _hero_info(variants=[{"id": "s1-hero", "view": "side", "pose": "standing", "facing": "right",
                                     "origin": "300px 880px", "pivots": piv}])
    reel = _mini_reel([shot], actors={"s1": {"hero": info}})
    if settings:
        reel["settings"] = settings
    return run_kit(reel, missing=NO_GASP)


def _rot(calls, part):
    return [c["to"]["rotation"] for c in _tw(calls, f"s1-hero-{part}", "fromTo") if c["t"] >= 1.0 and "rotation" in c["to"]]


@needs_node
def test_an_angry_drawn_walk_swings_wider():
    """kit: mood angry swings the legs 1.15x (front view 8 -> 9.2) and the arms 1.7x."""
    plain, angry = _walk_kit(x=0.65), _walk_kit("angry", x=0.65)
    assert _rot(plain, "leg-l")[0] == 8 and _rot(angry, "leg-l")[0] == pytest.approx(9.2)
    assert _rot(angry, "arm-l")[0] == pytest.approx(_rot(plain, "arm-l")[0] * 1.7, abs=1e-2)


@needs_node
def test_a_scared_drawn_walk_takes_more_smaller_steps_and_glances():
    """kit: mood scared takes more steps (more leg tweens) with smaller swings and darts the eyes."""
    plain, scared = _walk_kit(), _walk_kit("scared")
    assert len(_rot(scared, "leg-l")) > len(_rot(plain, "leg-l"))
    assert max(abs(r) for r in _rot(scared, "leg-l")) < max(abs(r) for r in _rot(plain, "leg-l"))
    eyes = [c for c in _tw(scared, "s1-hero-eyes", "fromTo") if c["to"].get("x")]
    assert eyes and not [c for c in _tw(plain, "s1-hero-eyes", "fromTo") if c["to"].get("x")]


@needs_node
def test_an_angry_side_walk_leans_forward_and_amount_zero_is_plain():
    """kit: in the side view angry adds a body lean (positive walking right); walk_mood_amount 0 gives exactly the
    plain walk's leg rotations."""
    def body_lean(calls):
        return [c["to"]["rotation"] for c in _tw(calls, "s1-hero-body", "fromTo") if c["to"].get("rotation")]
    assert body_lean(_walk_kit(side=True)) == []
    lean = body_lean(_walk_kit("angry", side=True))
    assert lean and lean[0] > 0
    plain = _walk_kit(x=0.65)
    zero = _walk_kit("angry", x=0.65, settings={"walk_mood_amount": 0})
    assert _rot(zero, "leg-l") == _rot(plain, "leg-l") and _rot(zero, "leg-r") == _rot(plain, "leg-r")


# ================================================================================================ composer.rig_items
def test_rig_items_carry_speed_size_accent_and_a_cycle():
    """composer.rig_items: a quick big wave carries in/out/antic/size/accent and a cycle; a plain shrug only t/pose/hold."""
    table = R.poses_for(ARJUN)
    shot = {"characters": [{"id": "hero", "x": 0.5, "y": 0.8, "facing": "right", "actions": [], "acting": [
        {"t": 1.0, "do": "wave_r", "dur": 1.0, "speed": "quick", "size": "big"},
        {"t": 4.0, "do": "shrug", "dur": 0.8, "speed": "normal", "size": "normal"}]}]}
    wave, shrug = composer.rig_items("hero", [shot], ARJUN, table, 1.0, (300, 880), {}, load_config())
    assert {"in", "out", "antic", "size", "accent", "extreme", "settle"} <= set(wave)
    assert wave["cycle"]["pose"] == "wave_r~b" and wave["cycle"]["period"] > 0
    assert shrug == {"t": 4.0, "pose": "shrug", "hold": 0.8, "symmetric": True}   # a twin offset (decision 0040)


# ================================================================================================ looks and settings
def test_look_steps_from_the_looks_style(env):  # noqa: F811
    """look_motion.steps: on_twos true -> 2, false -> 1, nothing -> None; apply sets motion_steps only when the look
    says; describe shows a Poses row only then."""
    _look("twos", style={"on_twos": True})
    _look("ones", style={"on_twos": False})
    _look("silent", style={"cartoon": 0.5})
    assert look_motion.steps("twos")[0] == 2 and look_motion.steps("ones")[0] == 1
    assert look_motion.steps("silent") is None and look_motion.steps(None) is None
    assert look_motion.apply({}, "twos")["motion_steps"] == 2
    assert look_motion.apply({}, "ones")["motion_steps"] == 1
    assert "motion_steps" not in look_motion.apply({}, "silent")
    assert any(r["label"] == "Poses" for r in look_motion.describe(None, "twos"))
    assert not any(r["label"] == "Poses" for r in look_motion.describe(None, "silent"))


@pytest.mark.parametrize("value", [True, False, None])
def test_validate_look_accepts_on_twos_booleans_or_nothing(value):
    """validate_look: style.on_twos true, false or missing is fine."""
    a = copy.deepcopy(ANSWER)
    if value is not None:
        a["style"]["on_twos"] = value
    looks.validate_look(a)


def test_validate_look_rejects_a_non_boolean_on_twos():
    """validate_look: style.on_twos "yes" is rejected (so the look writer retries)."""
    a = copy.deepcopy(ANSWER)
    a["style"]["on_twos"] = "yes"
    with pytest.raises(ValueError, match="on_twos"):
        looks.validate_look(a)


def test_the_dial_scales_acting_by_the_square_root_of_its_factor():
    """kitsettings.with_dial: motion_cartoon 1 sets acting_dial to sqrt(1.8); the default dial changes nothing."""
    assert ks.with_dial({"motion_cartoon": 1})["acting_dial"] == round(math.sqrt(1.8), 4)
    assert "acting_dial" not in ks.with_dial({})
    assert ks.with_dial({"motion_cartoon": 0})["acting_dial"] == round(math.sqrt(0.4), 4)


def test_a_default_config_sends_no_acting_settings_to_the_page():
    """kit_overrides: a default config contains no acting_* or motion_steps key."""
    over = ks.kit_overrides(load_config())
    assert not [k for k in over if k.startswith("acting_") or k in ("motion_steps", "walk_mood_amount")]
    assert ks.kit_overrides({"acting_snap_x": 1, "motion_steps": 2}) == {"motion_steps": 2}


@needs_node
def test_the_library_check_passes_on_every_local_rig():
    """scripts/check_gestures.py on every rig in library/cast (local data: skipped where there is none): every
    gesture and spot lands, nothing throws, no repeating gesture flips a joint between its poses."""
    if not list((ROOT / "library/cast").glob("*/hose.json")):
        pytest.skip("no library rigs in this checkout")
    p = subprocess.run([sys.executable, str(ROOT / "scripts/check_gestures.py")], capture_output=True, text=True,
                       timeout=600, cwd=ROOT)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-1000:]


def test_subject_is_the_planners_named_subject_before_the_camera_aim():
    from reelgen import acting
    shot = {"subject": "dadi", "camera": {"focus_x": 0.3},
            "characters": [{"id": "amma", "x": 0.3}, {"id": "dadi", "x": 0.7}]}
    assert acting.subject(shot, {"speaker": "narrator"}) == "dadi"
    assert acting.subject({**shot, "subject": None}, {"speaker": "narrator"}) == "amma"   # the aim, as before


def test_a_disguised_speaker_is_the_subject_as_the_figure_on_screen():
    """The line is Nani's, but she is on screen as the woman in white: that figure is the subject, whether code swapped
    her in (disguise_of) or the planner placed the disguise itself (the shot's stand_ins)."""
    from reelgen import acting
    line = {"speaker": "nani", "start": 1.0, "end": 3.0}
    cast = [{"id": "safed_aurat", "x": 0.8}, {"id": "mama", "x": 0.3}, {"id": "chintu", "x": 0.5}]
    plain = {"start": 0.0, "end": 4.0, "characters": copy.deepcopy(cast), "camera": {"focus_x": 0.5}}
    assert acting.subject(plain, line) == "chintu"                         # nothing says who Nani is here
    placed = dict(plain, stand_ins={"nani": "safed_aurat"})
    assert acting.subject(placed, line) == "safed_aurat" and acting.main_subject(placed, [line]) == "safed_aurat"
    swapped = copy.deepcopy(plain)
    swapped["characters"][0]["disguise_of"] = "nani"
    assert acting.subject(swapped, line) == "safed_aurat"
    # apply_disguises marks a disguise the planner placed, only while the hidden one is off screen and unrevealed
    d = [{"id": "nani", "as": "safed_aurat", "until_t": 10.0}]
    shots = s5.apply_disguises([copy.deepcopy(plain), dict(copy.deepcopy(plain), start=12.0, end=14.0),
                                dict(copy.deepcopy(plain), characters=cast + [{"id": "nani", "x": 0.1}])], d)
    assert shots[0].get("stand_ins") == {"nani": "safed_aurat"}
    assert "stand_ins" not in shots[1] and "stand_ins" not in shots[2]


def test_an_off_screen_voice_makes_the_one_who_reacts_the_subject():
    """Do Maa, 29 Nov: a voice calls from outside; the still woman lying nearest the camera's aim became the subject and
    the boy who snapped awake was framed as a listener, half off the edge. An off-screen speaker's moment is about the
    one who reacts."""
    boy = _c("boy", 0.25, acting=[{"t": 0.2, "do": "scared", "size": "huge"}, {"t": 1.0, "do": "eyes_wide", "size": "big"}])
    woman = _c("woman", 0.55)
    shot = {"start": 0.0, "end": 3.0, "characters": [boy, woman], "camera": {"focus_x": 0.5}}
    line = {"start": 0.1, "end": 2.8, "speaker": "maa"}                       # not on screen
    assert acting.moment_subject(shot, line) == "boy"
    assert acting.main_subject(shot, [line]) == "boy"
    assert acting.subject(shot, {"speaker": "narrator"}) == "woman"          # narration still goes by the aim
