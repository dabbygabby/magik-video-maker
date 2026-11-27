"""The opening's pace (rule storyboard.opening-pace) and the series storyboard's shot limits as rule numbers, and where
a character's gestures can play, with a fake model. With no opening rule nothing changes."""
import copy

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import look_motion, rulebook
from reelgen.llm import LLM, LLMError
from reelgen.studio import stories

from test_plan_slim import slim_answer
from test_series_plan import actor, bible, ctx, good, job, lines_json, shot  # noqa: F401 - fixtures

OPENING = {"opening_seconds": 9.0, "opening_picture_max": 3.5}


def octx(job, **cfg):
    return s5.series_ctx(job, cfg, job.read_json("bible.json"), job.read_json("words.json"),
                         job.read_json("envelope.json"), job.read_json("part.json"), lines_json())


def plain(shots):
    return [(s["id"], s["start"], s["end"], s["transition_in"], s["framing"]) for s in shots]


# ------------------------------------------------------------------------------------------------ the numbers
def test_the_numbers_are_rule_numbers_with_todays_defaults():
    nums = rulebook.settings(kind=rulebook.kind_of("story", "animation", "hinglish"))
    assert (nums["series_shot_min"], nums["series_shot_max"]) == (s5.SERIES_SHOT_MIN, s5.SERIES_SHOT_MAX)
    assert nums["opening_seconds"] == 0 and nums["opening_picture_max"] == s5.OPENING_PICTURE_MAX


def test_a_storys_own_numbers_reach_the_series_planner(job):
    cfg = rulebook.for_kind({}, rulebook.kind_of("story", "animation", "hinglish"))
    raw = {"settings": {"series_shot_max": 3.0, "series_shot_min": 0.9, "opening_seconds": 20,
                        "opening_picture_max": 3}}
    c = octx(job, **stories.own_settings(cfg, raw))
    assert (c["shot_min"], c["shot_max"], c["opening_seconds"], c["opening_picture_max"]) == (0.9, 3.0, 20.0, 3.0)
    assert s5.opening_limits(c) == (20.0, 3.0)


def test_a_look_sets_them(job, monkeypatch):
    monkeypatch.setattr(look_motion, "measured", lambda look: {"avg_shot_s": 2.0, "camera_move_share": 0.3})
    monkeypatch.setattr(look_motion, "_look_style", lambda look: {"opening": {"seconds": 15, "picture_max": 2.5}})
    cfg = look_motion.apply(rulebook.for_kind({}, rulebook.kind_of("story", "animation", "hinglish")), "fast_look")
    c = octx(job, **cfg)
    assert c["shot_max"] == look_motion.numbers({"avg_shot_s": 2.0})["series_shot_max"] < s5.SERIES_SHOT_MAX
    assert s5.opening_limits(c) == (15.0, 2.5)


# ------------------------------------------------------------------------------------------------ pictures
def test_a_continuous_run_is_one_picture():
    shots = good()["shots"]
    assert [p["ids"] for p in s5.pictures(shots)] == [["s1", "s2", "s3"], ["s4", "s5"]]
    shots[1]["camera"]["type"] = "crash_zoom"          # a continuous crash zoom or whip shows a new picture
    assert [p["ids"] for p in s5.pictures(shots)] == [["s1"], ["s2", "s3"], ["s4", "s5"]]


def test_only_the_time_inside_the_opening_counts(job):
    c = octx(job, **OPENING)
    pics = s5.opening_pictures(good()["shots"], c)
    assert [(p["ids"], p["seconds"], p["over"]) for p in pics] == [(["s1", "s2", "s3"], 9.0, True)]
    c = octx(job, opening_seconds=11.0, opening_picture_max=3.5)
    assert [(p["seconds"], p["over"]) for p in s5.opening_pictures(good()["shots"], c)] == [(9.6, True), (1.4, False)]
    assert not s5.opening_pictures(good()["shots"], octx(job, opening_seconds=11.0, opening_picture_max=9.3))[0]["over"]


# ------------------------------------------------------------------------------------------------ no opening rule
def test_no_opening_rule_changes_nothing(job, ctx):
    log0, log1 = [], []
    a = s5.check_series(good(), ctx, log=log0, warnings=[])
    b = s5.check_series(good(), octx(job, opening_seconds=0, opening_picture_max=3.5), log=log1, warnings=[])
    assert a == b and log0 == log1 and s5.opening_problems(a, ctx) == [] and s5.opening_limits(ctx) is None
    variables = s5.series_prompt_vars({}, job.read_json("bible.json"), job.read_json("part.json"), lines_json(), ctx)
    for name in ("s5_plan_script", "s5_plan_slim"):
        vs = dict(variables, task="")
        assert "The opening" not in _render(name, vs, {})
        assert "The opening: for its first 9 s the picture changes at least every 3.5 s" in _render(name, vs, OPENING)


def _render(name, variables, cfg):
    llm = LLM.__new__(LLM)
    llm.cfg = dict(cfg)
    return llm.render_prompt(name, variables)


def test_the_rule_unpublished_means_no_check_and_no_text(job):
    book = copy.deepcopy(rulebook.current())
    rulebook.rule(book, s5.OPENING_RULE)["status"] = "retired"
    c = octx(job, rulebook=book, **OPENING)
    assert c["opening_on"] is False and s5.opening_limits(c) is None
    log = []
    s5.check_series(good(), c, log=log, warnings=[])
    assert not [x for x in log if x["kind"] == "opening"] and s5.opening_probe(good(), c) == ([], [])
    variables = s5.series_prompt_vars({}, job.read_json("bible.json"), job.read_json("part.json"), lines_json(), c)
    assert "The opening" not in _render("s5_plan_slim", dict(variables, task=""), dict(OPENING, rulebook=book))


def test_a_rule_text_names_config_numbers():
    assert rulebook.fill_cfg("every {{cfg:a}} s in {{cfg:b}}", {"a": 3.0, "b": 20}) == "every 3 s in 20"
    assert rulebook.fill_cfg("every {{cfg:a}} s", {"a": 0}) is None and rulebook.fill_cfg("x {{cfg:a}}", None) is None
    assert rulebook.fill_cfg("no numbers", None) == "no numbers"


# ------------------------------------------------------------------------------------------------ the code's fallback
def test_the_fallback_cuts_to_another_framing(job):
    c = octx(job, **OPENING)
    log = []
    shots = s5.check_series(good(), c, log=log, warnings=[])
    opening = [x for x in log if x["kind"] == "opening"]
    assert opening and all("stayed on one picture for" in x["what"] for x in opening)
    assert all(not p["over"] for p in s5.opening_pictures(shots, c))
    cuts = [s for s in shots if s.get("opening_cut")]
    assert cuts and all(s["transition_in"] == "cut" and s["auto_cut"] for s in cuts)
    for s in cuts:
        before = shots[shots.index(s) - 1]
        assert s["framing"] != before["framing"] and {s["framing"], before["framing"]} <= {"close_up", "medium"}
        assert not s5.counts_as_cut(s, c)             # not counted toward the scene's cut limit
    assert shots[-1]["end"] == good()["shots"][-1]["end"] and len(shots) > len(good()["shots"]) - 1


def test_the_fallback_splits_one_long_shot_at_a_line(job):
    d = good()
    d["shots"] = [shot(1, 0, 9.6, "sA", "cut"), *d["shots"][3:]]
    c = octx(job, **OPENING)
    log = []
    shots = s5.check_series(d, c, log=log, warnings=[])
    sa = [s for s in shots if s["scene"] == "sA"]
    assert len(sa) >= 3 and all(s["end"] - s["start"] <= 3.5 + s5.OPENING_SLACK for s in sa)
    assert [s.get("split_from") for s in sa[1:]] == ["s1"] * (len(sa) - 1)
    assert all(s["transition_in"] == "cut" and s["framing"] != p["framing"] for p, s in zip(sa, sa[1:]))
    assert all(round(s["start"], 3) in c["line_starts"] + c["split_points"] for s in sa[1:])
    # outside the opening a long shot is split as before: continuous halves (split_long_shots)
    assert s5.split_long_shots(copy.deepcopy(d["shots"]), octx(job), []) == \
        s5.split_long_shots(copy.deepcopy(d["shots"]), c, [])


# ------------------------------------------------------------------------------------------------ the targeted retry
class FullLLM:
    calls: list = []
    fix = None            # the retry's shots, or None for "the same again"

    def __init__(self, cfg, log_dir):
        self.cfg = cfg

    def render_prompt(self, name, variables):
        llm = LLM.__new__(LLM)
        llm.cfg = self.cfg
        return llm.render_prompt(name, variables)

    def ask(self, name, variables, **kw):
        FullLLM.calls.append((name, variables, kw))
        if name == "s5_plan_fix":
            if FullLLM.fix is None:
                return {"shots": copy.deepcopy(good()["shots"][:3])}
            return {"shots": copy.deepcopy(FullLLM.fix)}
        d = good()
        try:
            kw["validate"](d)
        except ValueError as e:
            raise LLMError(f"failed validation: {e}")
        return d


@pytest.fixture
def full(monkeypatch):
    FullLLM.calls, FullLLM.fix = [], None
    monkeypatch.setattr(s5, "LLM", FullLLM)
    return FullLLM


def _faster():
    a, b, c = copy.deepcopy(good()["shots"][:3])
    b.update(transition_in="cut", framing="close_up")
    c.update(transition_in="cut", framing="medium")
    return [a, b, c]


def test_a_long_opening_picture_is_asked_again_alone_once(job, full):
    full.fix = _faster()
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, **OPENING})
    assert [c[0] for c in full.calls] == ["s5_plan_script", "s5_plan_fix"]
    _, vs, kw = full.calls[1]
    assert kw["schema"] is s5.FIX_SCHEMA and "Return only the shots s1, s2, s3" in vs["ask"]
    assert "s1 + s2 + s3 show the same picture for 9.0 s" in vs["problems"] and "FIX     " in vs["shots"]
    assert "The opening: for its first 9 s" in vs["base"]
    assert plan["opening_retry"]["kept"] is True and plan["opening_retry"]["asked"] == ["s1", "s2", "s3"]
    assert [s["transition_in"] for s in plan["shots"][:3]] == ["cut", "cut", "cut"]
    assert not [x for x in plan.get("repairs") or [] if x["kind"] == "opening"]      # nothing left for the code
    assert job.read_json(s5.RAW_FILE)["opening"]["kept"] is True
    assert s5.restage(job, {"model_default": "m", "fps": 30, **OPENING}, sync=False)["problems"] == []
    assert job.read_json("plan.json")["opening_retry"]["kept"] is True                 # restage keeps the record


def test_a_retry_that_fixes_nothing_is_not_kept_and_code_cuts(job, full):
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, **OPENING})
    assert [c[0] for c in full.calls] == ["s5_plan_script", "s5_plan_fix"]              # once, never twice
    assert plan["opening_retry"]["kept"] is False
    assert [x for x in plan["repairs"] if x["kind"] == "opening"]
    assert any(s.get("opening_cut") for s in plan["shots"])


def test_no_opening_rule_makes_one_call(job, full):
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30})
    assert [c[0] for c in full.calls] == ["s5_plan_script"] and "opening_retry" not in plan
    assert "opening" not in job.read_json(s5.RAW_FILE)


class SlimLLM(FullLLM):
    def ask(self, name, variables, **kw):
        FullLLM.calls.append((name, variables, kw))
        if name == "s5_plan_fix":
            fixed = copy.deepcopy(slim_answer()["shots"][2])
            fixed.update(id="sA_c", cut=True)
            return {"shots": [fixed]}
        d = slim_answer()
        try:
            kw["validate"](d)
        except ValueError as e:
            raise LLMError(f"failed validation: {e}")
        return d


def test_the_slim_answer_gets_the_same_retry(job, ctx, monkeypatch):
    FullLLM.calls = []
    monkeypatch.setattr(s5, "LLM", SlimLLM)
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_answer": "slim", **OPENING})
    assert [c[0] for c in FullLLM.calls] == ["s5_plan_slim", "s5_plan_fix"]
    _, vs, kw = FullLLM.calls[1]
    assert kw["schema"] is s5.SLIM_FIX_SCHEMA and "sA_b + sA_c show the same picture" in vs["problems"]
    assert "`cut`: true" in vs["problems"]
    raw = job.read_json(s5.RAW_FILE)
    assert raw["opening"]["kept"] is True and raw["slim"]["shots"][2].get("cut") is True
    assert plan["opening_retry"]["kept"] is True
    # the cut the planner made inside the opening does not count toward the scene's two
    assert all(not s5.counts_as_cut(s, s5._ctx(job, {**OPENING}, s5._inputs(job), False))
               for s in plan["shots"] if s["start"] < 9)


# ------------------------------------------------------------------------------------------------ gestures
def test_the_planner_is_told_where_gestures_play(job, ctx):
    rigged = {"id": "nani", "hose": {"file": "nani.json", "stances": ["sitting"]},
              "poses": {"sitting": {}, "kneeling": {}},
              "views": {"three_quarter": {"svg": "a.svg"}, "side": {"svg": "b.svg", "hose": {"file": "side.json"}}}}
    assert s5.gesture_where(rigged) == {"gestures_play": "only standing (front, side views) or sitting; standing in "
                                                         "the three_quarter view, kneeling: face moves, point and "
                                                         "arm_raise only"}
    assert "side" not in s5.gesture_where(rigged, {"nani/side": False})["gestures_play"].split(";")[0]
    assert s5.gesture_where({"id": "a", "hose": {"file": "a.json"}}) == {"gestures_play": "standing"}
    assert s5.gesture_where({"id": "b"}) == {}
    b = job.read_json("bible.json")
    b["characters"][0]["hose"] = {"file": "m.json", "stances": []}
    v = s5.series_prompt_vars({}, b, job.read_json("part.json"), lines_json(), ctx)
    by_id = {c["id"]: c for c in v["characters"]}
    assert by_id["mohit"]["gestures_play"].startswith("only standing (front view)")
    assert "gestures_play" not in by_id["kavita"]
