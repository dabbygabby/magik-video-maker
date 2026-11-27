"""Studio storyboard step: the frame view (boxes as the composer places them) and planning the parts (no network)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import job as jobmod
from reelgen import pipeline
from reelgen.job import Job, StageError
from reelgen.stages import series_part
from reelgen.studio import server, stories, story_storyboard as sb

TQ = {"svg": "characters/ravi_tq.svg", "viewbox": [500, 800], "ground": [250, 780]}
BIBLE = {
    "characters": [{"id": "ravi", "name": "Ravi", "svg": "characters/ravi.svg", "views": {"three_quarter": TQ},
                    "poses": {"sitting": {"svg": "characters/ravi_sit.svg", "viewbox": [700, 600], "ground": [350, 580]}}},
                   {"id": "mina", "name": "Mina", "svg": "characters/mina.svg"}],
    "settings": [{"id": "shop", "name": "Shop", "angles": {"wide": {"svg": "sets/shop_wide.svg"}}}],
    "props": {"lamp": {"svg": "props/lamp.svg", "viewbox": [80, 200], "ground": [40, 200]},
              "mic": {"svg": "props/mic.svg", "viewbox": [80, 260]}},
}
PLAN = {"shots": [
    {"id": "a", "start": 0.0, "end": 3.0, "scene": "p1s1", "setting": "shop", "angle": "wide", "framing": "wide",
     "transition_in": "cut", "camera": {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": 0.4},
     "characters": [{"id": "ravi", "pose": "standing", "view": "three_quarter", "x": 0.3, "y": 0.8, "scale": 1.0,
                     "facing": "left", "speaking": [{"start": 0, "end": 1}]},
                    {"id": "mina", "x": 0.6, "y": 0.6, "scale": 0.5, "facing": "right", "speaking": []}],
     "props": [], "beat": "Ravi looks"},
    {"id": "b", "start": 3.0, "end": 6.0, "scene": "p1s1", "setting": "shop", "angle": "wide",
     "camera": {"type": "static", "from": 1.0, "to": 1.0},
     "characters": [{"id": "ravi", "pose": "sitting", "view": "three_quarter", "x": 0.5, "y": 0.7, "scale": 1.0}],
     "props": [{"id": "lamp", "x": 0.2, "y": 0.9, "scale": 2.0, "held_by": None},
               {"id": "mic", "held_by": "ravi", "hand": "r", "scale": 1.0},
               {"id": "ghost", "x": 0.1, "y": 0.1}]},
]}
LINES = [{"scene": "p1s1", "i": 0, "speaker": "narrator", "hinglish": "one", "start": 0.2, "end": 2.5},
         {"scene": "p1s1", "i": 1, "speaker": "ravi", "hinglish": "two", "start": 3.5, "end": 5.0}]
SCENE = {"id": "p1s1", "lines": [{"speaker": "narrator", "hinglish": "one"}, {"speaker": "ravi", "hinglish": "two"}]}


def script(parts=1, scene=SCENE):
    return {"title": "T", "parts": [{"part": n, "title": f"Part {n}", "scenes": [scene]} for n in range(1, parts + 1)]}


@pytest.fixture()
def story(env, monkeypatch):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    monkeypatch.setattr(series_part, "WORK", work)
    s = new_story()
    (work / s.id).mkdir(exist_ok=True)
    (work / s.id / "script.json").write_text(json.dumps(script()))
    pdir = work / f"{s.id}-p1"
    pdir.mkdir()
    (pdir / "lines.json").write_text(json.dumps(LINES))
    (pdir / "envelope.json").write_text(json.dumps({"duration": 6.0}))
    (pdir / "bible.json").write_text(json.dumps(BIBLE))
    (pdir / "plan.json").write_text(json.dumps(PLAN))
    (pdir / "audio_voice.wav").write_bytes(b"v")
    Job(id=f"{s.id}-p1").save()
    return SimpleNamespace(id=s.id, work=work, pdir=pdir)


def test_actor_boxes_and_drawings(story):
    part = sb.storyboard_view(story.id).parts[0]
    a, b = part.shots
    ravi, mina = a.actors[1], a.actors[0]       # sorted by y: mina (0.6) is behind ravi (0.8)
    assert [x.id for x in a.actors] == ["mina", "ravi"]
    assert ravi.src.startswith(f"/files/work/{story.id}-p1/characters/ravi_tq.svg?v=") or "ravi_tq" in ravi.src
    assert ravi.left == pytest.approx(0.3 * 1080 - 250) and ravi.top == pytest.approx(0.8 * 1920 - 780)
    assert (ravi.width, ravi.height) == (500, 800) and ravi.flip and ravi.speaking
    assert mina.left == pytest.approx(0.6 * 1080 - 300 * 0.5) and mina.top == pytest.approx(0.6 * 1920 - 880 * 0.5)
    assert (mina.width, mina.height) == (300, 450) and not mina.flip and not mina.speaking
    # sitting: not the three-quarter drawing, own viewbox
    sit = b.actors[0]
    assert "ravi_sit.svg" in sit.src and (sit.width, sit.height) == (700, 600)
    assert sit.left == pytest.approx(0.5 * 1080 - 350) and sit.top == pytest.approx(0.7 * 1920 - 580)


def test_props_set_lines_camera(story):
    part = sb.storyboard_view(story.id).parts[0]
    a, b = part.shots
    assert [p.id for p in b.props] == ["lamp"]            # mic is held, ghost isn't in the bible
    lamp = b.props[0]
    assert lamp.left == pytest.approx(0.2 * 1080 - 40 * 2) and lamp.top == pytest.approx(0.9 * 1920 - 200 * 2)
    assert (lamp.width, lamp.height) == (160, 400)
    assert b.held == ["Ravi holds mic"]
    assert a.set is None or "shop_wide" in a.set
    assert a.setting_name == "Shop" and a.camera.from_ == 1.0 and a.camera.to == 1.2
    assert (a.camera.focus_x, a.camera.focus_y) == (0.4, 0.5)
    assert [ln.hinglish for ln in a.lines] == ["one"] and [ln.hinglish for ln in b.lines] == ["two"]


def test_set_url_audio_and_duration(story):
    (story.pdir / "sets").mkdir()
    (story.pdir / "sets" / "shop_wide.svg").write_text("<svg/>")
    part = sb.storyboard_view(story.id).parts[0]
    assert part.shots[0].set.startswith(f"/files/work/{story.id}-p1/sets/shop_wide.svg?v=")
    assert part.duration == 6.0 and part.title == "Part 1"
    assert "audio_voice.wav" in part.audio
    (story.pdir / "audio.wav").write_bytes(b"m")
    assert "audio.wav?v=" in sb.storyboard_view(story.id).parts[0].audio


def test_part_without_plan(story):
    (story.pdir / "plan.json").unlink()
    assert sb.storyboard_view(story.id).parts[0].shots == []


@pytest.fixture()
def planner(story, monkeypatch):
    calls = []

    def stage(job, name):
        def run(j, cfg):
            calls.append((name, j.id, j.bible, j.extra.get("plan_note")))
        return SimpleNamespace(run=run, OUTPUTS={"compose": ["composition/index.html", "compose.json"],
                                                 "qa": ["qa/qa.json"], "render": ["render.json"]}.get(name, []))
    monkeypatch.setattr(pipeline, "stage_module", stage)
    return calls


def raw_of(story):
    return stories.load_raw(story.id)


def add_part2(story):
    (story.work / story.id / "script.json").write_text(json.dumps(script(2)))
    p2 = story.work / f"{story.id}-p2"
    p2.mkdir()
    (p2 / "lines.json").write_text("[]")
    (p2 / "plan.json").write_text(json.dumps(PLAN))
    Job(id=f"{story.id}-p2").save()


def test_plans_all_parts(story, planner):
    add_part2(story)
    raw = {**raw_of(story), "bible": "work/x/bible.json"}
    steps = []
    sb.run_storyboard(raw, {}, None, None, steps.append)
    plans = sorted(c[1] for c in planner if c[0] == "plan")
    assert plans == [f"{story.id}-p1", f"{story.id}-p2"]
    assert steps[0] == "Planning 2 part(s)" and "Planned part 1" in steps and "Planned part 2" in steps
    assert all(c[2] == "work/x/bible.json" for c in planner)
    assert Job.load(f"{story.id}-p1").bible == "work/x/bible.json"


def test_part_item_only_that_part(story, planner):
    add_part2(story)
    sb.run_storyboard(raw_of(story), {}, "more drama", {"kind": "part", "part": 2}, lambda s: None)
    assert [c[1] for c in planner if c[0] == "plan"] == [f"{story.id}-p2"]
    assert [c[3] for c in planner if c[0] == "plan"] == ["more drama"]


def test_shot_item_note_and_cleanup(story, planner):
    for rel in ("composition/index.html", "compose.json", "qa/qa.json", "render.json"):
        p = story.pdir / rel
        p.parent.mkdir(exist_ok=True)
        p.write_text("x")
    sb.run_storyboard(raw_of(story), {}, "make it close", {"kind": "shot", "part": 1, "id": "b"}, lambda s: None)
    note = [c[3] for c in planner if c[0] == "plan"][0]
    assert note.startswith("Change only shot b: make it close.") and "Keep every other shot exactly as it is" in note
    assert "plan_note" not in Job.load(f"{story.id}-p1").extra
    for rel in ("composition/index.html", "compose.json", "qa/qa.json", "render.json"):
        assert not (story.pdir / rel).exists()
    assert (story.pdir / "plan.json").exists()


def test_shot_errors(story, planner):
    item = {"kind": "shot", "part": 1, "id": "b"}
    with pytest.raises(ValueError, match="Say what to change"):
        sb.run_storyboard(raw_of(story), {}, "", item, lambda s: None)
    with pytest.raises(KeyError):
        sb.run_storyboard(raw_of(story), {}, "x", {**item, "id": "zzz"}, lambda s: None)
    assert planner == []


def test_voiced_part_keeps_its_voice_timing(story, planner):
    sb.run_storyboard(raw_of(story), {}, None, None, lambda s: None)
    assert json.loads((story.pdir / "lines.json").read_text()) == LINES
    part = sb.storyboard_view(story.id).parts[0]
    assert part.estimated is False and part.audio


def test_unvoiced_part_is_planned_on_estimated_timing(story, planner):
    (story.pdir / "audio_voice.wav").unlink()
    sb.run_storyboard(raw_of(story), {"voice_wps": 1.0, "voice_lead_in": 0.2, "voice_line_gap": 0.15,
                                      "voice_tail": 0.6}, None, None, lambda s: None)
    assert [c[0] for c in planner] == ["bible", "plan"]
    lines = json.loads((story.pdir / "lines.json").read_text())
    assert [(ln["scene"], ln["i"], ln["hinglish"]) for ln in lines] == [("p1s1", 0, "one"), ("p1s1", 1, "two")]
    assert lines[0]["start"] == 0.2 and lines[1]["start"] == pytest.approx(1.35)   # 0.2 + 1 word / 1 wps + 0.15
    words = json.loads((story.pdir / "words.json").read_text())
    assert [w["w"] for w in words["words"]] == ["one", "two"] and words["sentences"]
    env = json.loads((story.pdir / "envelope.json").read_text())
    assert env["method"].startswith("estimated") and env["duration"] == pytest.approx(2.95)
    assert env["frames"] == len(env["values"]) == int(2.95 * 30) + 1
    part = sb.storyboard_view(story.id).parts[0]
    assert part.estimated is True and part.audio is None and part.duration == pytest.approx(2.95)


def test_voice_of_older_wording_is_replaced_by_the_estimate(story, planner):
    scene = {**SCENE, "lines": [SCENE["lines"][0], {"speaker": "ravi", "hinglish": "two, rewritten"}]}
    (story.work / story.id / "script.json").write_text(json.dumps(script(scene=scene)))
    sb.run_storyboard(raw_of(story), {}, None, None, lambda s: None)
    lines = json.loads((story.pdir / "lines.json").read_text())
    assert lines[1]["hinglish"] == "two, rewritten"
    assert sb.storyboard_view(story.id).parts[0].estimated is True


def test_storyboard_needs_a_script(story, planner):
    (story.work / story.id / "script.json").write_text(json.dumps({"title": "T", "parts": []}))
    with pytest.raises(KeyError, match="Write the script first"):
        sb.run_storyboard(raw_of(story), {}, None, None, lambda s: None)


def test_failures_collected(story, planner, monkeypatch):
    add_part2(story)
    real = pipeline.stage_module

    def stage(job, name):
        m = real(job, name)
        if name == "plan" and job.id.endswith("p1"):
            m.run = lambda j, c: (_ for _ in ()).throw(RuntimeError("boom"))
        return m
    monkeypatch.setattr(pipeline, "stage_module", stage)
    steps = []
    with pytest.raises(StageError, match="Couldn't plan part 1: boom"):
        sb.run_storyboard(raw_of(story), {}, None, None, steps.append)
    assert "Planned part 2" in steps


def test_the_run_entry_points(story, planner, monkeypatch):
    """plan asks the planner on the kit's plan (no extras, no restage); extras and restage run per part."""
    from reelgen.stages import s5_plan
    add_part2(story)
    calls = []
    monkeypatch.setattr(s5_plan, "plan_series", lambda job, cfg, provisional=False: calls.append(("plan", job.id, provisional)))
    monkeypatch.setattr(s5_plan, "plan_extras", lambda job, cfg: calls.append(("extras", job.id)) or {"changed": False})
    monkeypatch.setattr(s5_plan, "restage", lambda job, cfg: calls.append(("restage", job.id)) or {"redo": []})
    raw = raw_of(story)
    steps = []
    sb.plan(raw, {}, None, steps.append)
    assert sorted(calls) == [("plan", f"{story.id}-p1", True), ("plan", f"{story.id}-p2", True)]
    assert [c[0] for c in planner] == ["bible", "bible"]          # the part's copy of the kit, no plan stage
    assert sb.extras(raw, {}, steps.append) == {1: {"changed": False}, 2: {"changed": False}}
    assert sb.restage(raw, {}, steps.append) == {1: {"redo": []}, 2: {"redo": []}}
    assert "Restage: part 2 done" in steps


def test_route(story):
    r = TestClient(server.app).get(f"/api/stories/{story.id}/storyboard")
    assert r.status_code == 200
    body = r.json()
    assert body["parts"][0]["shots"][0]["camera"]["from"] == 1.0
    assert len(body["parts"][0]["shots"]) == 2
