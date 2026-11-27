"""reelgen.plan_check: what a staged storyboard's frames show, judged with no render (rule storyboard.plan-check)."""
import copy
import importlib.util
from pathlib import Path

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import plan_check as pc
from reelgen import rule_checks, rulebook

from test_opening_pace import FullLLM, full  # noqa: F401 - fixture
from test_series_plan import bible, ctx, good, job, lines_json  # noqa: F401 - fixtures

# a standing figure 900 units tall: head box, face (brows to mouth) and body, ground at 300,880
GEO = {"ground": (300, 880), "head": [200, 100, 200, 230], "face": [220, 180, 160, 100], "body": [150, 100, 300, 780]}


def geo(cid, pose, view):
    return dict(GEO)


def actor(cid, x, y, scale=1.0, **kw):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": "standing", "view": "front", "facing": "right",
            "acting": [], "actions": [], "speaking": [], **kw}


def shot(chars, subject=None, framing="wide", props=None, sid="s1", **kw):
    s = {"id": sid, "start": 0.0, "end": 3.0, "setting": "room", "angle": "wide", "framing": framing,
         "transition_in": "cut", "characters": chars, "props": props or [], "fx": [], "subject": subject,
         "camera": {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}}
    s.update(kw)
    return s


BOX = {"viewbox": [200, 200], "ground": [100, 200]}


def octx(**cfg):
    o = pc.options({"rulebook": None, **cfg}, strengths={pc.RULE: "must"}, bible={"props": {"box": BOX}})
    return {"plan_check": o, "staging_opts": {}}


def kinds(shots, **cfg):
    return [(f["kind"], f["who"]) for f in pc.check_shots(shots, geo, octx(**cfg))]


# ------------------------------------------------------------------------------------------------ each finding
def test_a_subject_hidden_behind_someone_in_front():
    found = pc.check_shots([shot([actor("a", .5, .67), actor("b", .5, .7)], subject="a")], geo, octx())
    f = next(f for f in found if f["kind"] == "subject_covered")
    assert f["who"] == "a" and f["severity"] == "must" and f["value"] >= 0.5
    assert "s1: the shot is about a" in f["text"] and "behind b" in f["text"]


def test_someone_behind_the_subject_hides_nothing():
    assert ("subject_covered", "a") not in kinds([shot([actor("a", .5, .7), actor("b", .5, .6)], subject="a")])


def test_a_subject_out_of_the_frame():
    assert ("subject_out", "a") in kinds([shot([actor("a", -.1, .7)], subject="a")])


def test_a_face_in_the_caption_band():
    # face 700-800 units above the ground: at y 0.95 (1824 px) it sits at 1124-1224 px, in the band
    assert ("face_captions", "a") in kinds([shot([actor("a", .5, .95)], subject="a")])


def test_a_face_in_the_top_band():
    assert ("face_top", "a") in kinds([shot([actor("a", .5, .37)], subject="a")])


def test_someone_never_in_the_frame():
    assert ("never_in_frame", "b") in kinds([shot([actor("a", .5, .7), actor("b", 2.0, .7)], subject="a")])


def test_a_listener_framing_left_out_on_purpose_is_not_reported():
    s = shot([actor("a", .5, .7), actor("b", 2.0, .7)], subject="a", framing="medium", framed=1.4)
    assert ("never_in_frame", "b") not in kinds([s])


def test_a_free_prop_behind_a_body_is_advice():
    found = pc.check_shots([shot([actor("a", .5, .7)], props=[{"id": "box", "x": .5, "y": .6, "scale": 1.0}])],
                           geo, octx())
    f = next(f for f in found if f["kind"] == "prop_hidden")
    assert f["severity"] == "should" and f["who"] == "box"


def test_a_small_subject_in_a_close_up_is_advice():
    assert ("subject_small", "a") in kinds([shot([actor("a", .5, .7, scale=0.4)], subject="a", framing="close_up")])


def test_a_prop_can_be_the_subject():
    s = shot([actor("a", .5, .7)], subject="box", props=[{"id": "box", "x": .5, "y": .6, "scale": 1.0}])
    found = pc.check_shots([s], geo, octx())
    assert [(f["kind"], f["who"]) for f in found] == [("subject_covered", "box")]
    assert "of the box is hidden behind a" in found[0]["text"]


def test_a_fault_on_a_passing_moment_only_is_not_reported():
    # b walks across in front of a for a short part of the shot
    walk = {"kind": "walk_to", "t": 0.2, "dur": 0.6, "x": 0.9, "y": 0.7}
    s = shot([actor("a", .5, .6), actor("b", .45, .7, actions=[walk])], subject="a")
    assert ("subject_covered", "a") not in kinds([s])


def test_thresholds_come_from_the_settings():
    s = [shot([actor("a", .5, .67), actor("b", .5, .7)], subject="a")]
    assert ("subject_covered", "a") in kinds(s)
    assert ("subject_covered", "a") not in kinds(s, check_face_covered=1.01)


# ------------------------------------------------------------------------------------------------ the rule
def test_the_rule_unpublished_means_no_checks_key_and_no_call(monkeypatch):
    monkeypatch.setattr(pc, "check_shots", lambda *a, **k: pytest.fail("checked with the rule off"))
    plan = {"shots": [shot([actor("a", .5, .7)])]}
    off = pc.attach(plan, {"plan_check": pc.options({}, strengths={"other.rule": "must"})}, geo)
    assert "checks" not in off and not pc.enabled({}) and not pc.options({}, strengths={})["on"]


def test_findings_reach_the_studio_and_the_run():
    plan = {"shots": [], "checks": [
        {"shot": "s1", "kind": "subject_covered", "severity": "must", "text": "s1: hidden"},
        {"shot": "s2", "kind": "prop_hidden", "severity": "should", "text": "s2: behind"}]}
    rows = pc.as_checks(plan, 30)
    assert [(r["id"], r["status"]) for r in rows] == [("plan-check-subject-covered", "fail"),
                                                       ("plan-check-prop-hidden", "warn")]
    assert pc.warning_lines(plan, "part 1: ") == ["part 1: s1: hidden"]
    assert pc.as_checks({"shots": []}) == []
    # the storyboard's check list carries them (rule_checks.storyboard_checks)
    plan.update(shots=[shot([actor("a", .5, .7)])], duration=3.0)
    ids = [c["id"] for c in rule_checks.storyboard_checks(plan, None)]
    assert "plan-check-subject-covered" in ids


def _book_with_rule():
    spec = importlib.util.spec_from_file_location(
        "add_plan_check_rule", Path(__file__).resolve().parent.parent / "scripts" / "add_plan_check_rule.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    book = copy.deepcopy(rulebook.current())
    book["rules"] = [r for r in book["rules"] if r["id"] != pc.RULE] + [mod.make_rule()]
    return book


def test_the_plan_carries_its_checks_while_the_rule_is_published(job, full):  # noqa: F811
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "rulebook": _book_with_rule()})
    assert isinstance(plan["checks"], list)
    assert [c[0] for c in full.calls] == ["s5_plan_script"]            # the re-ask is off by default
    off = copy.deepcopy(rulebook.current())               # the same rulebook without the rule: the check does not run
    off["rules"] = [r for r in off["rules"] if r["id"] != pc.RULE]
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "rulebook": off})
    assert "checks" not in plan


# ------------------------------------------------------------------------------------------------ the re-ask
def _found(ids):
    return {"errs": [f"{i}: the shot is about mohit, but 90% of mohit's face is hidden: move." for i in ids],
            "ids": ids, "shots": good()["shots"], "count": len(ids)}


def test_the_reask_is_off_by_default(ctx):  # noqa: F811
    ctx["plan_check"] = pc.options({}, strengths={pc.RULE: "must"})
    assert not pc.reask_wanted(ctx)
    asked = []
    out, rec = s5.opening_reask(lambda e, t: asked.append(t), lambda d: d, good(), good(), ctx, "full")
    assert asked == [] and rec is None


def test_the_reask_asks_once_for_the_failing_shot_only(ctx, monkeypatch):  # noqa: F811
    ctx["plan_check"] = pc.options({"check_reask": 1}, strengths={pc.RULE: "must"})
    assert pc.reask_wanted(ctx)
    answers = iter([_found(["s4"]), None])
    monkeypatch.setattr(pc, "reask_findings", lambda full, c: next(answers))
    asked = []

    def ask(errs, targets):
        asked.append((errs, targets))
        return good()
    out, rec = s5.opening_reask(ask, lambda d: d, good(), good(), ctx, "full", say=lambda m: None)
    assert len(asked) == 1 and asked[0][1] == ["s4"] and "s4: the shot is about mohit" in asked[0][0][0]
    assert rec["kept"] is True and rec["plan_check_before"] == 1 and rec["plan_check_after"] == 0


def test_a_reask_that_fixes_nothing_keeps_the_first_answer(ctx, monkeypatch):  # noqa: F811
    ctx["plan_check"] = pc.options({"check_reask": 1}, strengths={pc.RULE: "must"})
    monkeypatch.setattr(pc, "reask_findings", lambda full, c: _found(["s4"]))
    first, asked = good(), []
    out, rec = s5.opening_reask(lambda e, t: asked.append(t) or good(), lambda d: d, first, good(), ctx, "full",
                                say=lambda m: None)
    assert len(asked) == 1 and out is first and rec["kept"] is False


def test_the_check_is_fast():
    import time
    shots = [shot([actor("a", .3 + .01 * i, .6), actor("b", .5, .7), actor("c", .7, .65)], subject="a",
                  props=[{"id": "box", "x": .5, "y": .6}], sid=f"s{i}") for i in range(30)]
    t0 = time.time()
    pc.check_shots(shots, geo, octx())
    assert time.time() - t0 < 1.0
