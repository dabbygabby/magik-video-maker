"""The run's adapter (make_nodes) calls the real pieces with the right arguments and turns what they report into the
run's warnings. Every piece is replaced by a recorder: no model call, no drawing, no sound."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from reelgen import job as jobmod
from reelgen.job import Job
from reelgen.stages import s6_compose
from reelgen.studio import (make_nodes, make_run, stories, story_animation, story_audio, story_design, story_steps,
                            story_storyboard, story_variants)

CFG = {"llm_priority": "critical", "x": 1}


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> make_nodes.Ctx:
    work = tmp_path / "work"
    monkeypatch.setattr(stories, "WORK", work)
    monkeypatch.setattr(jobmod, "WORK", work)
    design = work / "s-design"
    (design / "characters").mkdir(parents=True)
    (design / "characters" / "a.svg").write_text("<svg/>")
    (design / "characters" / "a_sitting.svg").write_text("<svg/>")
    stories.write_json(design / "bible.json", {"characters": [
        {"id": "a", "svg": "characters/a.svg", "poses": {"sitting": {"svg": "characters/a_sitting.svg"}}}]})
    stories.write_json(work / "s" / "script.json", {"parts": [{"part": 1, "scenes": []}]})
    steps = {n: {"status": "approved", "task_id": None, "error": None, "note": None, "updated_at": None,
                 "approved_at": None} for n in stories.STEPS}
    stories.write_json(work / "s" / "story.json", {
        "id": "s", "title": "T", "look": "dark_storybook", "parts": 1, "writer": "room", "origin": "studio",
        "bible": str(design / "bible.json"), "source": {"kind": "brief"}, "created_at": "x", "updated_at": "x",
        "steps": steps})
    Job(id="s-p1", bible=str(design / "bible.json")).save()
    stories.write_json(work / "s-p1" / "plan.json", {"shots": [
        {"id": "p1s1", "characters": [{"id": "a", "pose": "standing", "view": "front", "actions": [
            {"kind": "turn", "t": 1, "view": "side"}, {"kind": "pose_to", "t": 2, "pose": "sitting"}]}]},
        {"id": "p1s2", "characters": [{"id": "a", "pose": "standing", "view": "back", "actions": []}]}],
        "warnings": [{"shot": "p1s2", "rule": "storyboard.x", "problem": "too long"}]})
    return make_nodes.Ctx("s", CFG, step=lambda t: None)


class Recorder:
    def __init__(self, result=None):
        self.calls: list[tuple[tuple, dict]] = []
        self.result = result

    def __call__(self, *args, **kw):
        self.calls.append((args, kw))
        return self.result(*args, **kw) if callable(self.result) else self.result


def _check_story_call(rec: Recorder, ctx, *rest, **kw):
    assert len(rec.calls) == 1
    args, got = rec.calls[0]
    assert args[0]["id"] == "s" and args[1] is CFG
    assert args[2:] == rest and got == kw


def test_draw_cast_draws_only_the_fronts(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(story_design, "draw_cast", rec)
    make_nodes.draw_cast(ctx)
    _check_story_call(rec, ctx, ctx.step)


def test_plan_kit(ctx, monkeypatch):
    rec = Recorder({"angles": {}})
    monkeypatch.setattr(story_design, "plan_kit", rec)
    assert make_nodes.run("kit_plan", ctx) == {"warnings": []}
    _check_story_call(rec, ctx, None, ctx.step)


def test_sets_and_props_are_two_calls(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(story_design, "draw_sets_props", rec)
    make_nodes.draw_sets(ctx)
    make_nodes.draw_props(ctx)
    assert [c[1] for c in rec.calls] == [{"only": ("sets",)}, {"only": ("props",)}]
    assert all(c[0][2] is ctx.step for c in rec.calls)


def test_voices_and_sound(ctx, monkeypatch):
    voices, prep, mix = Recorder(), Recorder({"music": {}}), Recorder()
    monkeypatch.setattr(story_audio, "run_voices", voices)
    monkeypatch.setattr(story_audio, "prepare_sound", prep)
    monkeypatch.setattr(story_audio, "mix_sound", mix)
    make_nodes.voices(ctx)
    assert make_nodes.run("sound_prep", ctx) == {"warnings": []}
    make_nodes.mix_sound(ctx)
    _check_story_call(voices, ctx, None, None, ctx.step)
    _check_story_call(prep, ctx, ctx.step)
    _check_story_call(mix, ctx, ctx.step)


def test_hooks_of_a_room_story_only_check(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setitem(story_steps.ROOM_RUNNERS, "story_hooks", rec)
    make_nodes.hooks(ctx)
    _check_story_call(rec, ctx, None, None, ctx.step)


def test_storyboard_plan_and_its_warnings(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(story_storyboard, "plan", rec)
    out = make_nodes.run("storyboard", ctx)
    _check_story_call(rec, ctx, None, ctx.step)
    assert out["warnings"] == ["part 1: shot p1s2; rule storyboard.x; problem too long"]


def test_plan_needs_and_ensure_for_plan(ctx, monkeypatch):
    assert make_nodes.plan_needs(ctx)["characters"] == [
        ["a", "standing", "front"], ["a", "standing", "side"], ["a", "sitting", "front"], ["a", "standing", "back"]]
    rec = Recorder({"drawn": ["a side"], "had": ["a sitting"], "failed": {"a back": "the check failed"}})
    monkeypatch.setattr(story_design, "ensure_for_plan", rec)
    out = make_nodes.run("plan_drawings", ctx)
    _check_story_call(rec, ctx, make_nodes.plan_needs(ctx), ctx.step)
    assert out["warnings"] == ["a back not drawn, falls back: the check failed"]
    assert make_nodes.outputs("plan_drawings", ctx) == [stories.WORK / "s-design" / "characters" / "a_sitting.svg"]


def test_an_old_storyboard_is_not_restaged(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(story_storyboard, "extras", rec)
    monkeypatch.setattr(story_storyboard, "restage", rec)
    assert make_nodes.run("plan_extras", ctx)["warnings"] == [make_nodes.OLD_PLAN]
    assert make_nodes.run("restage", ctx)["warnings"] == [make_nodes.OLD_PLAN]
    assert not rec.calls and make_nodes.outputs("restage", ctx) == []


def test_extras_and_restage_report_warnings(ctx, monkeypatch):
    stories.write_json(ctx.pdir(1) / "plan_raw.json", {"answer": {}})
    ex = Recorder({1: {"fallback_shots": ["p1s2"], "heights": {"failed": {"kothri/wide low": "bad ground"}},
                       "props": {"failed": {}}, "waiting": [["rasoi", "wide", "low"]]}})
    rs = Recorder({1: {"changed": {}, "redo": [], "problems": ["p1s1: head out of frame"], "extras_left": ["cooker/side"]}})
    monkeypatch.setattr(story_storyboard, "extras", ex)
    monkeypatch.setattr(story_storyboard, "restage", rs)
    w = make_nodes.run("plan_extras", ctx)["warnings"]
    _check_story_call(ex, ctx, ctx.step)
    assert w == ["part 1: back to eye level: p1s2", "part 1: kothri/wide low not drawn: bad ground",
                 "part 1: heights waiting for their eye-level angle: rasoi/wide/low"]
    w = make_nodes.run("restage", ctx)["warnings"]
    _check_story_call(rs, ctx, ctx.step)
    assert w == ["part 1: restaging kept the old staging: p1s1: head out of frame", "part 1: still not drawn: cooker/side"]


def test_shots_are_written_with_reuse_all_and_stale_ones_again(ctx, monkeypatch):
    seen = []

    def write(job, cfg):
        seen.append((job.id, job.extra.get("compose_reuse"), cfg))
        return {"part_warnings": [{"part": "shot p1s2", "fallback": "plain", "reason": "bad js"}]}
    monkeypatch.setattr(s6_compose, "write_shots", write)
    out = make_nodes.run("shots", ctx)
    assert seen == [("s-p1", "all", CFG)] and Job.load("s-p1").extra.get("compose_reuse") is None
    assert out["warnings"] == ["part 1: part shot p1s2; fallback plain; reason bad js"]
    written_on = stories.read_json(ctx.pdir(1) / make_nodes.SHOTS_PLAN)
    # restaging moves p1s2
    plan = stories.read_json(ctx.pdir(1) / "plan.json")
    plan["shots"][1]["characters"][0]["x"] = 0.9
    stories.write_json(ctx.pdir(1) / "plan.json", plan)
    stale = Recorder(["p1s2"])
    monkeypatch.setattr(s6_compose, "stale_shots", stale)
    make_nodes.run("shots_redo", ctx)
    (job, before, after, cfg), _ = stale.calls[0]
    assert job.id == "s-p1" and before == written_on and after == plan and cfg is CFG
    assert len(seen) == 2 and stories.read_json(ctx.pdir(1) / make_nodes.SHOTS_PLAN) == plan
    monkeypatch.setattr(s6_compose, "stale_shots", Recorder([]))
    make_nodes.run("shots_redo", ctx)
    assert len(seen) == 2                       # nothing stale: no call


def test_assemble_renders_with_the_check_and_render_reuses_it(ctx, monkeypatch):
    asm, clear = Recorder({"video": None}), Recorder()
    monkeypatch.setattr(s6_compose, "assemble_and_check", asm)
    monkeypatch.setattr(story_animation, "_clear_after", clear)
    stories.write_json(ctx.pdir(1) / "compose.json", {"part_warnings": [{"part": "setting x", "reason": "plain"}]})
    out = make_nodes.run("assemble", ctx)
    (job, cfg), kw = asm.calls[0]
    assert job.id == "s-p1" and cfg is CFG and kw == {"video": job.dir / "s-p1.mp4", "sync": True}
    assert clear.calls and out["warnings"] == ["part 1: part setting x; reason plain"]
    mp4 = ctx.pdir(1) / "s-p1.mp4"
    rv, mp = Recorder(mp4), Recorder()
    monkeypatch.setattr(story_variants, "render_video", rv)
    monkeypatch.setattr(story_animation, "measure_picture", mp)
    make_nodes.run("render", ctx)
    assert rv.calls[0][0] == ("s", 1, None, CFG, ctx.step)
    (job, cfg), kw = mp.calls[0]
    assert job.id == "s-p1" and kw == {"video": mp4}


def test_call_stats_read_the_logs(ctx, tmp_path):
    d = ctx.pdir(1) / "llm"
    d.mkdir()
    (d / "001_s6_shot.json").write_text(json.dumps({"seconds": 40.0, "queue_s": 12.5, "cc": {"time_to_request_ms": 800}}))
    (d / "002_s6_shot.json").write_text(json.dumps({"seconds": 20.0, "error": "bad", "queue_s": 0}))
    (d / "003_s5_plan_script.json").write_text(json.dumps({"seconds": 99.0}))
    graph = make_run.build_graph(ctx, ctx.raw())
    run = make_run.Run("s", CFG, graph, {"shots"})
    stats = run.call_stats("shots", {"started_ts": 0})
    assert stats == {"n": 2, "failed": 1, "seconds": 60.0, "queue_s": 12.5, "to_request_s": 0.8}
    assert run.call_stats("voices", {"started_ts": 0}) is None


def test_the_mix_places_again_cut_hits_from_another_plan(ctx, monkeypatch):
    seen = []
    monkeypatch.setattr(story_audio, "mix_sound", lambda raw, cfg, step: seen.append(
        stories.read_json(stories.WORK / "s" / "sound_plan.json")["hits_on"]))
    plan = stories.read_json(ctx.pdir(1) / "plan.json")
    plan["shots"][0]["start"], plan["shots"][1]["start"] = 0.0, 2.5
    stories.write_json(ctx.pdir(1) / "plan.json", plan)
    sp = {"reference": {"pooled": {}}, "hits_on": "voice",
          "parts": {"1": {"hits": [{"at": "cut", "t": 2.5}, {"scene": "a", "line": 0}]}}}
    stories.write_json(stories.WORK / "s" / "sound_plan.json", sp)
    assert make_nodes.run("sound_mix", ctx)["warnings"] == [] and seen == ["voice"]
    sp["parts"]["1"]["hits"][0]["t"] = 3.1            # placed on an older storyboard's cut
    stories.write_json(stories.WORK / "s" / "sound_plan.json", sp)
    assert make_nodes.run("sound_mix", ctx)["warnings"] and seen[-1] == "script"
