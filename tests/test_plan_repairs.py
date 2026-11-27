"""The storyboard's answer is repaired in code before it is checked, a retry asks only for the shots still wrong,
and gestures a drawing can't play are swapped for the nearest move it can. No network."""
import copy

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import acting
from reelgen.llm import LLMError
from tests.test_series_plan import DUR, actor, good, shot, ctx, job  # noqa: F401  (fixtures)


def repaired(ctx, mut):  # noqa: F811
    """The plan after `mut`: it fails the checks as it is, passes once repaired; returns the repair kinds."""
    d = good()
    mut(d)
    with pytest.raises(ValueError):
        s5.check_series(copy.deepcopy(d), ctx, repair=False)
    log: list = []
    shots = s5.check_series(d, ctx, log=log)
    assert log and all({"kind", "shot", "what"} <= set(x) for x in log)
    return {x["kind"] for x in log}, shots


# ------------------------------------------------------------------------------------------------ repairs
def test_a_clean_plan_needs_no_repair(ctx):  # noqa: F811
    log: list = []
    assert s5.check_series(good(), ctx, log=log) == s5.check_series(good(), ctx, repair=False)
    assert log == []


def test_transitions_are_repaired(ctx):  # noqa: F811
    kinds, shots = repaired(ctx, lambda d: d["shots"][2].update(transition_in="whip_pan"))
    assert kinds == {"transition"} and shots[2]["transition_in"] == "cut"
    kinds, shots = repaired(ctx, lambda d: d["shots"][0].update(transition_in="flash"))
    assert kinds == {"transition"} and shots[0]["transition_in"] == "cut"
    kinds, shots = repaired(ctx, lambda d: d["shots"][3].update(transition_in="cut"))
    assert shots[3]["transition_in"] == "cross_dissolve"          # the script's, for the scene's first shot


def test_emphasis_is_repaired(ctx):  # noqa: F811
    def bad(d):
        d["emphasis"] = [{"id": "cap-99", "word": "x"}, {"id": "cap-1", "word": "nothere"}, {"id": "cap-0", "word": "w0"}]
    kinds, _ = repaired(ctx, bad)
    assert kinds == {"emphasis"}
    out = s5.repair_answer({"shots": [], "emphasis": [{"id": "cap-99", "word": "x"}, {"id": "cap-1", "word": "nothere"}]},
                           ctx)
    assert out["emphasis"] == [{"id": "cap-1", "word": ""}]


def test_too_many_emphasised_groups_keep_the_first_40_percent(ctx):  # noqa: F811
    groups = sorted(ctx["caption_ids"], key=lambda g: int(g.split("-")[1]))
    d = {"shots": [], "emphasis": [{"id": g, "word": ctx["caption_texts"][g].split()[0]} for g in groups]}
    out = s5.repair_answer(d, ctx)
    assert sum(1 for e in out["emphasis"] if e["word"]) == int(0.4 * len(groups))
    assert out["emphasis"][0]["word"]                               # the first ones keep theirs


def test_a_view_the_character_lacks_becomes_the_nearest_it_has(ctx):  # noqa: F811
    kinds, shots = repaired(ctx, lambda d: d["shots"][3]["characters"][1].update(view="three_quarter", heading="none"))
    assert kinds == {"view"} and shots[3]["characters"][1]["view"] == "front"


def test_numbers_come_into_range(ctx):  # noqa: F811
    prop = {"id": "phone_torch", "x": .5, "y": .7, "scale": 5.0, "held_by": "", "hand": "none", "enter_t": 0,
            "motion": "fade"}
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["props"].append(prop))
    assert kinds == {"range"} and shots[0]["props"][0]["scale"] == 3.0


def test_actions_come_inside_their_shot(ctx):  # noqa: F811
    walk = {"kind": "walk_to", "t": 2.0, "dur": 2.0, "x": .4, "y": .62, "view": None, "facing": None, "pose": None}
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["characters"][0].update(actions=[walk]))
    w = next(a for a in shots[0]["characters"][0]["actions"] if a["kind"] == "walk_to")
    assert kinds == {"time"} and w["t"] + w["dur"] <= shots[0]["end"] + 0.05 and w["x"] == pytest.approx(.4, abs=.2)
    turn = {"kind": "turn", "t": 5.0, "facing": "left", "dur": None, "x": None, "y": None, "view": None, "pose": None}
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["characters"][0].update(actions=[turn]))
    assert kinds == {"time"} and shots[0]["start"] <= shots[0]["characters"][0]["actions"][0]["t"] <= shots[0]["end"]


def test_speaking_is_clipped_to_the_characters_own_lines(ctx):  # noqa: F811
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["characters"][0].update(speaking=[{"start": 0.5, "end": 2.5}]))
    assert kinds == {"speaking"} and shots[0]["characters"][0]["speaking"] == []
    kinds, shots = repaired(ctx, lambda d: d["shots"][1]["characters"][0].update(speaking=[{"start": 3.3, "end": 7.5}]))
    assert shots[1]["characters"][0]["speaking"] == [{"start": 3.3, "end": 6.0}]


def test_held_props_whose_holder_is_missing(ctx):  # noqa: F811
    held = lambda **kw: {"id": "phone_torch", "x": .5, "y": .5, "scale": 1, "held_by": "mohit", "hand": "l",  # noqa
                         "enter_t": 1, "motion": "m", **kw}
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["props"].append(held(held_by="kavita")))
    assert kinds == {"held_prop"} and shots[0]["props"][0]["held_by"] is None        # it stands where it was put
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["props"].append(held(held_by="kavita", y=1.9)))
    assert shots[0]["props"] == []                                                    # nowhere sensible: dropped
    kinds, shots = repaired(ctx, lambda d: d["shots"][0]["props"].append(held(hand="none")))
    assert shots[0]["props"][0]["hand"] == "r"


def test_starts_move_onto_lines_and_scenes(ctx):  # noqa: F811
    kinds, shots = repaired(ctx, lambda d: d["shots"][3].update(start=9.0))      # sB's first line is at 9.6
    assert kinds == {"scene_start"} and shots[3]["start"] == 9.6 and shots[2]["end"] == 9.6
    kinds, shots = repaired(ctx, lambda d: d["shots"][2].update(start=7.0))      # between lines: the nearest start
    assert kinds == {"line_boundary"} and shots[2]["start"] == 6.25


def test_a_long_shot_is_split_as_continuous(ctx):  # noqa: F811
    one = shot(4, 9.6, 16.5, "sB", "cross_dissolve", angle="reverse",
               chars=[actor("mohit", acting=[{"t": 14.0, "do": "nod", "dur": 0.6}])])
    kinds, shots = repaired(ctx, lambda d: d["shots"].__setitem__(slice(3, 5), [one]))
    assert kinds == {"shot_length"}
    a, b = shots[3], shots[4]
    assert (a["id"], b["id"], b["transition_in"], b["split_from"]) == ("s4", "s4_2", "continuous", "s4")
    assert a["end"] == b["start"] == 12.75 and b["end"] == DUR
    assert [m["do"] for m in b["characters"][0]["acting"]] == ["nod"] and not a["characters"][0]["acting"]


def test_a_reveal_gets_its_big_move(ctx):  # noqa: F811
    ctx["strengths"] = {"storyboard.acting-timing": "must"}
    ctx["beats"] = [{"beat": "reveal", "start": 3.3, "end": 6.0, "text": "the truth", "scene": "sA", "i": 1, "n": 0}]
    kinds, shots = repaired(ctx, lambda d: d["shots"][1]["characters"][0].update(
        acting=[{"t": 3.5, "do": "eyes_wide", "dur": 1.0, "size": "normal"}]))
    assert kinds == {"beat_move"} and shots[1]["characters"][0]["acting"][0]["size"] == "big"
    kinds, shots = repaired(ctx, lambda d: None)                      # no move at all: eyes_wide, big, at the line
    added = shots[1]["characters"][0]["acting"][0]
    assert kinds == {"beat_move"} and (added["do"], added["size"], added["t"]) == ("eyes_wide", "big", 3.3)


def test_a_late_reaction_move_starts_early_enough_to_be_held(ctx):  # noqa: F811
    ctx["strengths"] = {"storyboard.hold-before-cut": "must"}
    def late(d):
        d["shots"][2].update(framing="close_up")
        d["shots"][3]["transition_in"] = "cross_dissolve"
        d["shots"][2]["characters"][0]["acting"] = [{"t": 9.4, "do": "brows_raise", "dur": 0.5}]
    kinds, shots = repaired(ctx, late)
    assert "hold_before_cut" in kinds
    acts = shots[2]["characters"][0]["acting"]
    assert any(a["do"] == "hold" for a in acts) and min(a["t"] for a in acts if a["do"] == "brows_raise") < 9.2


def test_redundant_cuts_become_continuous():
    ctx = {"scenes": [{"id": "x", "transition_in": "cut"}]}
    shots = [shot(i, i, i + 1, "x", "cut") for i in range(5)]
    shots[4]["framing"] = "close_up"                                  # a real change of set-up: stays a cut
    log: list = []
    out = s5.repair_cuts(shots, ctx, log)
    assert [s["transition_in"] for s in out] == ["cut", "continuous", "continuous", "cut", "cut"]
    assert [x["kind"] for x in log] == ["cuts", "cuts"]


# ------------------------------------------------------------------------------------------------ playable gestures
def _rigged(stances=(), views=None):
    return {"id": "dadi", "hose": {"file": "characters/dadi_hose.json", "stances": list(stances)}, "views": views or {}}


def test_playable_follows_the_drawing_the_shot_shows():
    dadi = _rigged()
    assert acting.playable(dadi, "finger_wag_r", "standing", "front")
    assert not acting.playable(dadi, "finger_wag_r", "sitting", "front")          # no sitting stance in the rig
    assert acting.playable(_rigged(["sitting"]), "finger_wag_r", "sitting", "front")
    assert acting.playable(dadi, "nod", "sitting", "front") and acting.playable({}, "point_r")   # kit moves: always
    assert not acting.playable({"id": "x"}, "shrug")                               # no rig at all
    side = _rigged(views={"side": {"svg": "s.svg", "hose": {"file": "h.json"}}, "back": {"svg": "b.svg"}})
    assert acting.playable(side, "wave_r", "standing", "side")
    assert not acting.playable(side, "wave_r", "standing", "side", fits={"dadi/side": False})   # redrawn since
    assert not acting.playable(side, "wave_r", "standing", "back")                  # the back view has no rig


def test_unplayable_gestures_become_the_nearest_move():
    """jawab-mat-dena: dadi (a rig with no stances) sitting was given finger_wag_r and slump."""
    s = shot(1, 0, 4, "x", "cut", chars=[actor("dadi", pose="sitting", acting=[
        {"t": 0.5, "do": "finger_wag_r", "dur": 1}, {"t": 2.0, "do": "slump", "dur": 1}, {"t": 3.0, "do": "nod", "dur": .5}])])
    log: list = []
    acting.repair_unplayable([s], {"dadi": _rigged()}, None, log)
    acts = s["characters"][0]["acting"]
    assert [a["do"] for a in acts] == ["point_r", "look_down", "nod"]
    assert acts[0]["repaired"].startswith("finger_wag_r -> point_r") and [x["kind"] for x in log] == ["gesture"] * 2


def test_a_gesture_after_sitting_down_is_judged_in_the_new_pose():
    c = actor("dadi", actions=[{"kind": "pose_to", "t": 1.0, "pose": "sitting"}],
              acting=[{"t": 0.5, "do": "shrug", "dur": .4}, {"t": 2.0, "do": "shrug", "dur": .4}])
    acting.repair_unplayable([shot(1, 0, 4, "x", "cut", chars=[c])], {"dadi": _rigged()})
    assert [a["do"] for a in c["acting"]] == ["shrug", "brows_raise"]


def test_every_gesture_has_a_fallback_the_kit_plays():
    for g in acting.rigmod.gesture_names():
        new = acting.fallback_for(g, {"id": "x"}, "standing", "front")
        assert new and new in s5.ACTIONS and not acting.is_rig_gesture(new), g


# ------------------------------------------------------------------------------------------------ fidgets and dead fields
def test_fidgets_view_facing_and_transition_out_may_be_left_out(ctx):  # noqa: F811
    d = good()
    for s in d["shots"]:
        s.pop("transition_out")
        for c in s["characters"]:
            c.pop("view")
            c.pop("facing")
            c["heading"] = "camera"
    shots = s5.check_series(d, ctx)
    assert all(s["fidgets"] is True and all(c["fidgets"] is True for c in s["characters"]) for s in shots)
    assert shots[0]["characters"][0]["view"] == "front"                 # facing a front camera
    assert shots[3]["characters"][0]["view"] == "three_quarter"         # the reverse camera: the nearest to his back


# ------------------------------------------------------------------------------------------------ asking for what failed
def test_fix_targets_names_the_shots_or_asks_for_the_whole_plan():
    d = {"shots": [{"id": f"s{i}", "scene": "a" if i < 4 else "b", "transition_in": "cut"} for i in range(1, 11)]}
    assert s5.fix_targets(["s2: unknown angle 'x' for forest. Use one of: wide."], d) == ["s2"]
    assert s5.fix_targets(["s2_2: robot alone"], d, [{"id": "s2_2", "split_from": "s2"}]) == ["s2"]
    assert s5.fix_targets(["scene b: more than 2 hard cuts inside the scene; make s7 ..."], d) == \
        ["s5", "s6", "s7", "s8", "s9", "s10"]
    assert s5.fix_targets(["no shot covers scene(s) b; every scene needs at least one shot."], d) is None
    assert s5.fix_targets([f"s{i}: x" for i in range(1, 9)], d) is None             # most of the plan: ask for it all


def test_merge_fix_replaces_by_id_and_adds_new_shots():
    d = {"shots": [{"id": "a", "start": 0, "v": 1}, {"id": "b", "start": 2, "v": 1}], "emphasis": []}
    out = s5.merge_fix(d, [{"id": "b", "start": 2, "v": 2}, {"id": "b2", "start": 3, "v": 2}])
    assert [(s["id"], s["v"]) for s in out["shots"]] == [("a", 1), ("b", 2), ("b2", 2)] and d["shots"][1]["v"] == 1


class FakeLLM:
    """llm.ask's contract: validate the parsed answer, raise LLMError('... failed validation ...') when it fails."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def ask(self, name, variables, schema=None, validate=None, retries=1, **kw):
        self.calls.append({"name": name, "variables": variables, "schema": schema, "retries": retries})
        data = self.answers.pop(0)
        try:
            validate(copy.deepcopy(data))
        except ValueError as e:
            raise LLMError(f"{name}: model output failed validation after 1 attempts: {e}") from e
        return data

    def render_prompt(self, name, variables):
        return "BASE PROMPT"


def test_a_retry_asks_only_for_the_failing_shot(ctx):  # noqa: F811
    first = good()
    first["shots"][0]["angle"] = "nope"                       # needs the planner: which angle?
    fixed = copy.deepcopy(good()["shots"][0])
    llm = FakeLLM([first, {"shots": [fixed]}])
    out = s5.plan_answer(llm, {"v": 1}, ctx, {"model_default": "m"}, say=lambda m: None)
    assert [c["name"] for c in llm.calls] == ["s5_plan_script", "s5_plan_fix"] and llm.calls[0]["retries"] == 0
    fix = llm.calls[1]
    assert fix["schema"] is s5.FIX_SCHEMA and fix["variables"]["base"] == "BASE PROMPT"
    assert "unknown angle 'nope'" in fix["variables"]["problems"]
    assert "FIX     " in fix["variables"]["shots"] and "CONTEXT " in fix["variables"]["shots"]
    assert '"id":"s3"' not in fix["variables"]["shots"]        # only the shot and its neighbour are shown
    assert [s["id"] for s in out["shots"]] == ["s1", "s2", "s3", "s4", "s5"] and out["shots"][0]["angle"] == "wide"


def test_a_whole_plan_problem_asks_for_the_whole_plan(ctx):  # noqa: F811
    first = good()
    for s in first["shots"]:
        s["scene"] = "sA"                                      # scene sB is missing: not one shot's problem
    llm = FakeLLM([first, good()])
    s5.plan_answer(llm, {}, ctx, {"model_default": "m"}, say=lambda m: None)
    assert llm.calls[1]["name"] == "s5_plan_fix" and llm.calls[1]["schema"] is s5.PLAN_SCHEMA_V2
    assert "Return the full corrected output" in llm.calls[1]["variables"]["ask"]


def test_a_repairable_first_answer_needs_no_retry(ctx):  # noqa: F811
    first = good()
    first["shots"][2]["transition_in"] = "whip_pan"
    first["emphasis"].append({"id": "cap-99", "word": "x"})
    llm = FakeLLM([first])
    assert s5.plan_answer(llm, {}, ctx, {"model_default": "m"}) == first and len(llm.calls) == 1


def test_it_gives_up_after_the_retries(ctx):  # noqa: F811
    bad = good()
    bad["shots"][0]["angle"] = "nope"
    llm = FakeLLM([bad, {"shots": [bad["shots"][0]]}, {"shots": [bad["shots"][0]]}])
    with pytest.raises(LLMError, match="unknown angle"):
        s5.plan_answer(llm, {}, ctx, {"model_default": "m"}, say=lambda m: None)
    assert len(llm.calls) == 1 + s5.FIX_ROUNDS


def test_the_plan_keeps_its_repairs(job, monkeypatch):  # noqa: F811
    first = good()
    first["shots"][2]["transition_in"] = "whip_pan"
    monkeypatch.setattr(s5, "LLM", lambda cfg, d: FakeLLM([first]))
    s5.run(job, {"model_default": "m", "fps": 30})
    plan = job.read_json("plan.json")
    assert [r["kind"] for r in plan["repairs"]] == ["transition"] and plan["shots"][2]["transition_in"] == "cut"


# ------------------------------------------------------------------------------------------------ empty values
def test_the_schema_takes_every_empty_value_the_prompt_names():
    """teen-seeti-2: a prop's heading left "" failed the CLI's schema check and the whole plan was written again."""
    assert s5.empty_value_problems() == []
    from reelgen.config import ROOT
    assert '"none" and "" both mean empty' in (ROOT / "prompts" / "s5_plan_script.md").read_text()


def test_an_answer_full_of_empty_values_is_valid_and_cleaned(ctx):  # noqa: F811
    d = good()
    c = d["shots"][0]["characters"][0]
    c.update(heading="", view="none", facing="")
    c["actions"] = [{"kind": "turn", "t": 1.0, "dur": 0, "x": 0, "y": 0, "view": "", "facing": "", "heading": "left",
                     "pose": "", "hand": "", "to": "", "speed": "", "mood": ""}]
    d["shots"][0]["props"] = [{"id": "phone_torch", "x": .5, "y": .7, "scale": 1, "held_by": "", "hand": "",
                               "aim": "", "enter_t": 0, "motion": "", "heading": ""}]
    # the fixture's shots predate some required fields; every value in it must be one the schema takes
    assert [p for p in s5.schema_problems(d, s5.PLAN_SCHEMA_V2) if p[1] != "missing"] == []
    shots = s5.check_series(d, ctx)
    p, a = shots[0]["props"][0], shots[0]["characters"][0]["actions"][0]
    assert p["heading"] is None and p["hand"] is None and p["held_by"] is None and p["aim"] is None
    assert a["hand"] is None and a["mood"] is None and a["pose"] is None


# ------------------------------------------------------------------------------------------------ the cut limit
def _three_cuts():
    d = good()
    d["shots"][1].update(transition_in="cut", angle="reverse")
    d["shots"][2].update(transition_in="cut")
    return d


def test_the_cut_limit_is_a_setting(job, ctx):  # noqa: F811
    s5.check_series(_three_cuts(), ctx)                          # two cuts inside sA: the default allows them
    ctx["max_cuts"] = 1
    with pytest.raises(ValueError, match="more than 1 hard cuts"):
        s5.check_series(_three_cuts(), ctx)
    c4 = s5.series_ctx(job, {"plan_max_cuts_per_scene": 4}, job.read_json("bible.json"), job.read_json("words.json"),
                       job.read_json("envelope.json"), job.read_json("part.json"), ctx["lines"])
    assert c4["max_cuts"] == 4 and s5.max_cuts({}) == s5.MAX_CUTS_PER_SCENE == 2
    v = s5.series_prompt_vars(job.read_json("select.json"), job.read_json("bible.json"), job.read_json("part.json"),
                              ctx["lines"], c4)
    assert v["max_cuts"] == "4"


def test_style_problems_are_told_from_must_fix_ones():
    assert s5.style_rule("scene p1s8: more than 2 hard cuts inside the scene; make p1s8_h ...")
    assert s5.style_rule("s3: mohit's nod (big) and kavita's shrug (big) take the focus at the same time (1-2 s).")
    assert s5.style_rule("s1: robo alone in the first 20 s; put the human lead in the shot")
    assert s5.style_rule("s2: lasts 6.63 s after snapping to word boundaries; every shot must be at most 6 s.")
    for must in ("s1: unknown angle 'x' for forest. Use one of: wide.", "no shot covers scene(s) sB; every scene",
                 "s2: mohit head at y 100-300 (t=1, zoom 1.00): staging could not fit this; space them out.",
                 "s1: mohit walk_to at t=9 is outside the shot (0-3.3). Use a time inside the shot."):
        assert s5.style_rule(must) is None, must
    w = s5.as_warning("scene sA: more than 1 hard cuts inside the scene; make s3 (and any further cut) 'continuous'.")
    assert (w["scene"], w["shot"], w["rule"]) == ("sA", None, "storyboard.scenes-continuous")


def test_style_problems_are_accepted_after_the_retries(ctx):  # noqa: F811
    ctx["max_cuts"] = 1
    first = _three_cuts()
    still = [first["shots"][1], first["shots"][2]]
    llm = FakeLLM([first, {"shots": still}, {"shots": still}])
    out = s5.plan_answer(llm, {}, ctx, {"model_default": "m"}, say=lambda m: None)
    assert len(llm.calls) == 1 + s5.FIX_ROUNDS and out["shots"][1]["transition_in"] == "cut"
    warnings: list = []
    s5.check_series(out, ctx, warnings=warnings)
    assert [w["rule"] for w in warnings] == ["storyboard.scenes-continuous"]


def test_the_plan_keeps_accepted_style_problems_as_warnings(job, monkeypatch):  # noqa: F811
    first = _three_cuts()
    still = [first["shots"][1], first["shots"][2]]
    monkeypatch.setattr(s5, "LLM", lambda cfg, d: FakeLLM([first, {"shots": still}, {"shots": still}]))
    s5.run(job, {"model_default": "m", "fps": 30, "plan_max_cuts_per_scene": 1})
    plan = job.read_json("plan.json")
    assert [(w["scene"], w["rule"]) for w in plan["warnings"]] == [("sA", "storyboard.scenes-continuous")]


def test_a_retry_for_cuts_names_the_joined_short_shot_and_explains_the_count(ctx):  # noqa: F811
    d = _three_cuts()
    d["shots"][2:3] = [shot(31, 6.25, 6.9, "sA", "flash", angle="wide"), shot(3, 6.9, 9.6, "sA", "continuous")]
    ctx["max_cuts"] = 1
    with pytest.raises(s5.PlanProblems) as e:
        s5.check_series(d, ctx)
    targets = s5.fix_targets(e.value.errs, d, e.value.shots)
    assert "s31" in targets and "s3" in targets                  # s31 is too short: joined to s3, its flash is the cut
    [note] = s5.fix_notes(e.value.errs, e.value.shots, ctx)
    assert "s3 (with s31 joined to it" in note and "at most 1" in note and "flash" in note
