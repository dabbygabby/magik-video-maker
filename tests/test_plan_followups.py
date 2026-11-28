"""Fewer follow-up calls to the storyboard planner (ADR 0049, round two of its repairs): what the recorded follow-ups
asked for that needs no creative choice is done in code (a long crash zoom, whip pan or held-prop shot split, two big
moves at once with nobody's moment, a reaction that can't land before its cut, two kneelers sent to one head, a cut
that only changes the framing past a scene's limit), and what is left of one plan goes out in one call, the opening's
pace included. With no problem in the answer nothing changes. No network."""
import copy

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import acting
from reelgen import staging as st
from reelgen.llm import LLM, LLMError

from test_opening_pace import OPENING, _faster
from test_plan_slim import slim_answer
from test_series_plan import DUR, actor, ctx, good, job, shot  # noqa: F401 - fixtures


def repaired(ctx, mut):  # noqa: F811
    """The plan after `mut`: it fails the checks as it is, passes once repaired; returns (repairs, shots)."""
    d = good()
    mut(d)
    with pytest.raises(ValueError):
        s5.check_series(copy.deepcopy(d), ctx, repair=False)
    log: list = []
    return log, s5.check_series(d, ctx, log=log)


def _long(camera=None, props=None):
    one = shot(4, 9.6, 16.5, "sB", "cross_dissolve", angle="reverse",
               chars=[actor("mohit", acting=[{"t": 14.0, "do": "nod", "dur": 0.6}])], props=props or [])
    if camera:
        one["camera"] = camera
    return lambda d: d["shots"].__setitem__(slice(3, 5), [one])


# ------------------------------------------------------------------------------------------------ a long shot
def test_a_long_whip_pan_is_split_and_the_second_half_drifts(ctx):  # noqa: F811
    log, shots = repaired(ctx, _long({"type": "whip_pan", "from": 1.1, "to": 1.2, "focus_x": .5, "focus_y": .5}))
    a, b = shots[3], shots[4]
    assert (b["id"], b["transition_in"], a["end"]) == ("s4_2", "continuous", 12.75)
    assert a["camera"]["type"] == "whip_pan" and b["camera"]["type"] == "drift"
    assert any(x["kind"] == "shot_length" and "the whip pan stays in s4" in x["what"] for x in log)


def test_a_long_crash_zoom_punches_in_the_first_half_and_holds(ctx):  # noqa: F811
    log, shots = repaired(ctx, _long({"type": "crash_zoom", "from": 1.0, "to": 1.3, "focus_x": .5, "focus_y": .5}))
    a, b = shots[3], shots[4]
    assert a["camera"]["type"] == "crash_zoom" and b["camera"]["type"] == "drift"
    # the punch lands in the first half and the second holds that zoom with a slow creep
    assert a["camera"]["to"] == b["camera"]["from"] and 0 < b["camera"]["to"] - b["camera"]["from"] <= 0.02 + 1e-9
    assert any(x["kind"] == "shot_length" for x in log)


def test_a_long_shot_with_a_held_prop_is_split_and_keeps_it_in_the_hand(ctx):  # noqa: F811
    held = [{"id": "phone_torch", "x": .5, "y": .5, "scale": 1, "held_by": "mohit", "hand": "r", "enter_t": 9.6,
             "motion": "m"}]
    log, shots = repaired(ctx, _long(props=held))
    a, b = shots[3], shots[4]
    assert b["transition_in"] == "continuous"
    assert [p["held_by"] for p in a["props"]] == ["mohit"] and [p["held_by"] for p in b["props"]] == ["mohit"]


def test_a_long_orbit_is_still_the_planners():
    s = shot(4, 9.6, 16.5, "sB", "cut", camera={"type": "orbit_left", "from": 1.1, "to": 1.1})
    ctx = {"duration": DUR, "line_starts": [9.6, 12.75], "shot_max": 6.0, "shot_min": 1.5}
    assert s5.split_long_shots([s], ctx, []) == [s]


# ------------------------------------------------------------------------------------------------ one focus
def _three(a_move, b_move, lines=None):
    s = {"id": "s1", "start": 0.0, "end": 3.0, "framing": "medium", "transition_in": "cut",
         "camera": {"type": "push_in", "focus_x": 0.5, "focus_y": 0.5},
         "characters": [dict(actor("papa", 0.4), acting=[a_move]), dict(actor("sonu", 0.6), acting=[b_move]),
                        actor("dadi", 0.9)]}
    return [s]


def big(t, do="brows_raise", dur=1.2):
    return {"t": t, "do": do, "dur": dur, "speed": "normal", "size": "big"}


def test_two_big_moves_with_nobodys_moment_keep_the_one_that_starts_first():
    shots = _three(big(1.0), big(0.5, "eyes_wide", 0.8))
    lines = [{"scene": "x", "i": 0, "speaker": "narrator", "start": 0.0, "end": 3.0}]
    assert acting.competing_actions(shots) and acting.moment_subject(shots[0], lines[0]) is None
    log: list = []
    acting.repair_focus(shots, lines, log=log)
    papa, sonu = shots[0]["characters"][:2]
    assert papa["acting"][0]["size"] == "small" and sonu["acting"][0]["size"] == "big"
    assert acting.focus_problems(shots, lines) == []
    assert log[0]["what"] == "sonu has the moment (moves first): papa's brows_raise big -> small"


def test_the_shots_subject_keeps_its_move_before_the_earlier_one():
    shots = _three(big(1.0), big(0.5, "eyes_wide", 0.8))
    shots[0]["subject"] = "papa"
    lines = [{"scene": "x", "i": 0, "speaker": "narrator", "start": 0.0, "end": 3.0}]
    acting.repair_focus(shots, lines)
    assert [c["acting"][0]["size"] for c in shots[0]["characters"][:2]] == ["big", "small"]


def test_a_move_that_carries_a_reveal_is_never_the_one_made_small():
    # sonu's move starts later, but it carries the [REVEAL] on sonu: papa's earlier move is the one made small
    shots = _three(big(0.3, "eyes_wide", 1.0), big(0.8))
    lines = [{"scene": "x", "i": 0, "speaker": "narrator", "start": 0.0, "end": 1.2},
             {"scene": "x", "i": 1, "speaker": "sonu", "start": 1.2, "end": 3.0}]
    beats = [{"beat": "reveal", "start": 1.2, "end": 3.0}]
    assert acting.competing_actions(shots)
    acting.repair_focus(shots, lines, beats=beats)
    papa, sonu = shots[0]["characters"][:2]
    assert papa["acting"][0]["size"] == "small" and sonu["acting"][0]["size"] == "big"
    assert acting.beat_move_problems(shots, lines, beats) == []


# ------------------------------------------------------------------------------------------------ hold before the cut
def _reaction(acts):
    a = {"id": "s1", "start": 0.0, "end": 3.0, "framing": "close_up", "transition_in": "cut",
         "characters": [dict(actor("chintu"), acting=acts)]}
    b = {"id": "s2", "start": 3.0, "end": 5.0, "framing": "medium", "transition_in": "cut", "characters": []}
    return [a, b]


def test_a_reaction_that_lands_a_hair_late_still_gets_its_hold():
    # repair_late_moves rounds a move to the millisecond: it can land 0.5 ms into the beat (nimbu-mirchi-2 p1s2_b)
    scared = {"t": 2.513, "do": "scared", "dur": 0.1, "speed": "snap", "size": "normal"}
    assert 2.6 < scared["t"] + acting.arrive_s(scared) < 2.601
    out = acting.add_cut_holds(_reaction([scared]), None)
    assert any(m["do"] == "hold" for m in out[0]["characters"][0]["acting"])
    assert acting.hold_problems(out, None) == []


def test_a_move_inside_the_planners_own_hold_moves_earlier():
    # the planner added the hold but left its move in the last beat (nimbu-mirchi-2's second follow-up)
    acts = [{"t": 1.2, "do": "eyes_wide", "dur": 0.8, "speed": "slow", "size": "big"},
            {"t": 2.75, "do": "scared", "dur": 0.1, "speed": "snap", "size": "normal"},
            {"t": 2.55, "do": "hold", "dur": 0.45, "speed": "normal", "size": "normal"}]
    shots = _reaction(acts)
    assert "inside the last 0.4 s" in acting.hold_problems(shots, None)[0]
    log: list = []
    acting.repair_late_moves(shots, None, log=log)
    assert acting.hold_problems(shots, None) == [] and log[0]["kind"] == "hold_before_cut"


def test_a_held_reaction_with_nothing_late_is_left_as_it_is():
    acts = [{"t": 1.2, "do": "eyes_wide", "dur": 0.8, "speed": "slow", "size": "big"},
            {"t": 2.55, "do": "hold", "dur": 0.45, "speed": "normal", "size": "normal"}]
    shots = _reaction(acts)
    before = copy.deepcopy(shots)
    assert acting.repair_late_moves(shots, None, log=[]) == before


# ------------------------------------------------------------------------------------------------ kneelers
GEO = {"standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789]},
       "kneeling": {"ground": (300, 880), "head": [200, 250, 200, 220], "body": [165, 242, 270, 649]},
       "lying": {"ground": (450, 560), "head": [650, 400, 180, 160], "body": [50, 377, 800, 197]}}


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y, scale=0.7, pose="standing", facing="right"):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": "front", "facing": facing,
            "acting": [], "actions": [], "speaking": []}


def sshot(chars):
    return {"id": "s", "start": 0, "end": 3, "setting": "forest", "angle": "wide", "framing": "medium",
            "transition_in": "cut", "characters": chars, "props": [], "fx": [],
            "camera": {"type": "drift", "from": 1.0, "to": 1.04, "focus_x": 0.5, "focus_y": 0.5}}


def test_two_kneelers_and_one_lying_send_only_the_nearest_to_her_head():
    # namak p1s2_c: papa and amma both knelt at the lying sonu's head, stood on each other, and were asked twice
    s = sshot([ch("papa", 0.25, 0.55, 0.5, "kneeling"), ch("amma", 0.6, 0.55, 0.5, "kneeling"),
               ch("sonu", 0.8, 0.56, 0.4, "lying")])
    out = st.stage([s], geo)
    papa, amma, _ = out[0]["characters"]
    assert papa["x"] == pytest.approx(0.25, abs=0.05) and amma["x"] > 0.6     # amma kneels at the head; papa stays
    assert st.problems(st.groups_of(out)[0], geo) == []


def test_two_kneelers_on_each_other_are_slid_apart():
    s = sshot([ch("papa", 0.45, 0.6, 0.6, "kneeling"), ch("amma", 0.47, 0.6, 0.6, "kneeling")])
    assert st.problems([s], geo)
    st._separate([s], geo)
    assert st.problems([s], geo) == []


def test_a_small_overlap_of_two_kneelers_stays_as_it_was():
    s = sshot([ch("papa", 0.30, 0.6, 0.6, "kneeling"), ch("amma", 0.43, 0.6, 0.6, "kneeling")])
    before = copy.deepcopy(s)
    assert next(st._clashes([s], geo, 0.05), None) is not None and st.problems([s], geo) == []
    st._separate([s], geo)
    assert s == before


def test_the_overlap_message_says_why_when_they_would_fit_side_by_side():
    s = sshot([ch("papa", 0.45, 0.6, 0.6, "kneeling"), ch("amma", 0.47, 0.6, 0.6, "kneeling")])
    [msg] = [p for p in st.problems([s], geo) if "overlap" in p]
    assert "they fit side by side" in msg and "more than the 1080 px frame" not in msg
    wide = sshot([ch("papa", 0.45, 0.6, 2.2, "kneeling"), ch("amma", 0.5, 0.6, 2.2, "kneeling")])
    assert any("more than the 1080 px frame" in p for p in st.problems([wide], geo))


# ------------------------------------------------------------------------------------------------ cuts
def test_too_many_cuts_join_framing_changes_from_the_last_back():
    ctx = {"scenes": [{"id": "x", "transition_in": "cut"}]}
    shots = [shot(i, i, i + 1, "x", "cut", framing=f) for i, f in
             enumerate(["wide", "medium", "close_up", "medium", "close_up"])]
    shots[2]["characters"] = [actor("mohit"), actor("kavita", .7)]          # a new cast: a real cut, kept
    log: list = []
    out = s5.repair_cuts(shots, ctx, log)
    # s4 (close-up after s3's medium) and s1 join; s2 and s3 change the cast: real cuts, kept
    assert [s["transition_in"] for s in out] == ["cut", "continuous", "cut", "cut", "continuous"]
    assert [x["shot"] for x in log] == ["s4", "s1"] and "a camera move" in log[0]["what"]


def test_cuts_within_the_limit_are_left():
    ctx = {"scenes": [{"id": "x", "transition_in": "cut"}]}
    shots = [shot(i, i, i + 1, "x", "cut", framing=f) for i, f in enumerate(["wide", "medium", "close_up"])]
    assert [s["transition_in"] for s in s5.repair_cuts(copy.deepcopy(shots), ctx, [])] == ["cut"] * 3


# ------------------------------------------------------------------------------------------------ one follow-up call
class OneLLM:
    """The planner's first answer has a shot to fix (an unknown angle) and an opening picture too long; the follow-up
    returns the shots fixed and cut faster."""
    calls: list = []

    def __init__(self, cfg, log_dir):
        self.cfg = cfg

    def render_prompt(self, name, variables):
        llm = LLM.__new__(LLM)
        llm.cfg = self.cfg
        return llm.render_prompt(name, variables)

    def ask(self, name, variables, **kw):
        OneLLM.calls.append((name, variables, kw))
        if name == "s5_plan_fix":
            d = {"shots": _faster()}
        else:
            d = good()
            d["shots"][0]["angle"] = "nope"
        if kw.get("validate"):
            try:
                kw["validate"](d)
            except ValueError as e:
                raise LLMError(f"failed validation: {e}")
        return d


def test_a_fix_and_the_opening_go_out_in_one_call(job, monkeypatch):  # noqa: F811
    OneLLM.calls = []
    monkeypatch.setattr(s5, "LLM", OneLLM)
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, **OPENING})
    assert [c[0] for c in OneLLM.calls] == ["s5_plan_script", "s5_plan_fix"]
    _, vs, kw = OneLLM.calls[1]
    assert "unknown angle 'nope'" in vs["problems"] and "show the same picture" in vs["problems"]
    assert "Return only the shots s1, s2, s3" in vs["ask"] and kw["schema"] is s5.FIX_SCHEMA
    rec = plan["opening_retry"]
    # s1's unknown angle makes s2 a cut, so the opening's long picture is s2 + s3; the call asks for all three
    assert rec["with_fix"] is True and rec["kept"] is True and rec["asked"] == ["s2", "s3"]
    assert rec["left"] == [] and plan["shots"][0]["angle"] == "wide"


def test_with_opening_adds_nothing_without_an_opening_problem(ctx):  # noqa: F811
    errs, targets = ["s1: something"], ["s1"]
    assert s5.with_opening(errs, targets, good(), ctx, "full") == (errs, targets, {})


class OneSlimLLM(OneLLM):
    def ask(self, name, variables, **kw):
        OneLLM.calls.append((name, variables, kw))
        if name == "s5_plan_fix":
            a, c = copy.deepcopy(slim_answer()["shots"][0]), copy.deepcopy(slim_answer()["shots"][2])
            a["id"] = "sA_a"
            c.update(id="sA_c", cut=True)
            return {"shots": [a, c]}
        d = slim_answer()
        d["shots"][0]["set"] = "forest/nope"
        try:
            kw["validate"](d)
        except ValueError as e:
            raise LLMError(f"failed validation: {e}")
        return d


def test_the_slim_answer_sends_a_fix_and_the_opening_in_one_call(job, monkeypatch):  # noqa: F811
    OneLLM.calls = []
    monkeypatch.setattr(s5, "LLM", OneSlimLLM)
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_answer": "slim", **OPENING})
    assert [c[0] for c in OneLLM.calls] == ["s5_plan_slim", "s5_plan_fix"]
    _, vs, kw = OneLLM.calls[1]
    assert "nope" in vs["problems"] and "show the same picture" in vs["problems"]
    assert kw["schema"] is s5.SLIM_FIX_SCHEMA
    assert plan["opening_retry"]["with_fix"] is True and plan["shots"][0]["angle"] == "wide"


# ------------------------------------------------------------------------------------------------ nothing else changes
def test_a_clean_plan_comes_out_as_before(ctx):  # noqa: F811
    log: list = []
    assert s5.check_series(good(), ctx, log=log) == s5.check_series(good(), ctx, repair=False) and log == []
