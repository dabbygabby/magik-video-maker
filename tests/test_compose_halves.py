"""The compose step in two halves: write_shots (model calls, no drawings or audio needed), assemble_and_check (the page,
its check, fix rounds and an optional MP4 rendered alongside the first check), and stale_shots after a re-staging."""
import copy
import json
import shutil
import sys
import threading
import types

import pytest

from reelgen.job import WORK, Job, StageError
from reelgen.stages import s6_compose

PLAN = {"fps": 30, "duration": 12.0, "title": "T", "shots": [
    {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "angle": "wide", "beat": "a",
     "characters": [{"id": "mohit", "x": 0.3, "y": 0.6}]},
    {"id": "s2", "start": 4.0, "end": 8.0, "setting": "forest", "angle": "wide", "beat": "b",
     "characters": [{"id": "mohit", "x": 0.5, "y": 0.6}]},
    {"id": "s3", "start": 8.0, "end": 12.0, "setting": "hut", "beat": "c",
     "characters": [{"id": "mohit", "x": 0.6, "y": 0.6}]}],
    "captions": [{"text": "hi", "start": 0.1, "end": 1.0}]}
BIBLE = {"story": {"title": "t"}, "style": {"ground": "#000000"},
         "characters": [{"id": "mohit", "name": "Mohit", "role": "r", "look": "l", "outfit": "o", "accessories": [],
                         "palette": {}, "acting_notes": "a", "gestures": [], "scale": 1.0, "svg": "characters/mohit.svg",
                         "rig": {}}],
         "settings": [{"id": "forest", "name": "Forest"}, {"id": "hut", "name": "Hut"}]}
CFG = {"model_compose": "m", "compose_fix_rounds": 2, "compose_effort": "medium", "fps": 30}
OK = {"lint": {"findings": []}}


@pytest.fixture
def job():
    d = WORK / "pytest-compose-halves"
    design = WORK / "pytest-compose-halves-design"
    for x in (d, design):
        shutil.rmtree(x, ignore_errors=True)
    d.mkdir(parents=True)
    design.mkdir(parents=True)
    # the kit plan promises the forest's "wide" angle; nothing is drawn yet (no characters/, sets/, audio)
    (design / "design_spec.json").write_text(json.dumps({"angles": {"forest": {"wide": {"ground_y": 1500}}}}))
    j = Job(id="pytest-compose-halves", bible=f"work/{design.name}/bible.json")
    j.write_json("plan.json", PLAN)
    j.write_json("bible.json", BIBLE)
    j.save()
    yield j
    for x in (d, design):
        shutil.rmtree(x, ignore_errors=True)


@pytest.fixture
def stub(monkeypatch):
    s = types.SimpleNamespace(asks=[], checks=[], snaps=0, renders=[], lock=threading.Lock(), synced=0)

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def render_prompt(self, name, variables):
            return name + json.dumps(variables, sort_keys=True, default=str)

        def ask(self, name, variables, **kw):
            who = variables.get("shot_id") or variables.get("setting_id") or variables.get("part")
            with s.lock:
                s.asks.append((name, who))
            if kw["schema"] is s6_compose.SETTING_SCHEMA:
                d = {"css": "", "html": "<svg/>", "notes": "n"}
            else:
                d = {"props": "", "fg": "", "fx": "", "js": f"// {name} {who}", "css": "", "notes": "n"}
            kw["validate"](d)
            return d

    def assemble(job, cfg, plan, bible, creative, out_dir, shifts=None):
        # the page needs the drawings and the audio: they must exist by now
        assert job.path("audio.wav").is_file() and job.path("characters/mohit.svg").is_file()
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True)
        (out_dir / "index.html").write_text(json.dumps([x["js"] for x in creative["shots"]]))
        return out_dir

    def fake_render(cfg, project, out, quality=None, timeout=None):
        s.renders.append((project / "index.html").read_text())
        out.write_bytes(b"mp4")
        return {"path": out, "seconds": 1.0, "summary": None}

    mod = types.ModuleType("reelgen.composer")
    mod.assemble = assemble
    mod.part_problems = lambda kind, pid, part, **kw: []
    mod.static_problems = lambda c, p: []
    monkeypatch.setitem(sys.modules, "reelgen.composer", mod)
    monkeypatch.setattr(s6_compose, "LLM", FakeLLM)
    monkeypatch.setattr(s6_compose.render, "check", lambda cfg, project, timeout=None: s.checks.pop(0) if s.checks else OK)
    monkeypatch.setattr(s6_compose.render, "snapshot", lambda *a, **k: (setattr(s, "snaps", s.snaps + 1), [])[1])
    monkeypatch.setattr(s6_compose.render, "render", fake_render)
    monkeypatch.setattr(s6_compose.render, "verify_output", lambda path, dur, cfg: {"duration": dur})
    from reelgen.stages import s4_bible

    def sync_kit(job):
        s.synced += 1
        return {"sets": [], "props": [], "characters": [], "bible": False, "geometry_changed": []}
    monkeypatch.setattr(s4_bible, "sync_kit", sync_kit)
    monkeypatch.setattr(s4_bible, "geometry_block", lambda job: [])
    return s


def draw(job, angles=True):
    """What the drawing steps and the sound step would have made by the time the page is assembled."""
    (job.dir / "characters").mkdir(exist_ok=True)
    (job.dir / "characters" / "mohit.svg").write_text("<svg/>")
    job.path("audio.wav").write_bytes(b"wav")
    job.write_json("envelope.json", {"duration": 12.0, "values": []})
    if angles:
        bible = job.read_json("bible.json")
        bible["settings"][0]["angles"] = {"wide": {"svg": "sets/forest_wide.svg"}}
        job.write_json("bible.json", bible)


def test_write_shots_needs_no_drawings_and_no_audio(job, stub):
    assert not (job.dir / "characters").exists() and not job.path("audio.wav").exists()
    saved = s6_compose.write_shots(job, CFG)
    # the forest's angle is planned in the kit, so it is never drawn by the model; the hut has none: asked
    assert sorted(stub.asks) == [("s6_setting", "hut"), ("s6_shot", "s1"), ("s6_shot", "s2"), ("s6_shot", "s3")]
    assert saved["on_promise"] == ["forest"] and saved["asked"] == ["hut"]
    assert job.read_json(s6_compose.SHOTS_FILE)["shots"]["s2"]["js"] == "// s6_shot s2"
    assert job.path("creative_r0.json").is_file() and not job.path("compose.json").exists()
    assert not job.path("composition").exists() and stub.synced == 0


def test_assemble_and_check_after_the_drawings_land(job, stub):
    s6_compose.write_shots(job, CFG)
    draw(job)
    stub.asks.clear()
    out = s6_compose.assemble_and_check(job, CFG)
    assert stub.asks == [] and stub.synced == 1                 # no model call; the drawings were synced first
    c = job.read_json("compose.json")
    assert c["rounds"] == 0 and c["errors"] == [] and set(c["parts"]) == {"setting forest", "setting hut",
                                                                           "shot s1", "shot s2", "shot s3"}
    assert out["video"] is None and "video" not in c and stub.renders == [] and stub.snaps == 0


def test_a_promised_angle_that_never_got_drawn_stops_the_page(job, stub):
    s6_compose.write_shots(job, CFG)
    draw(job, angles=False)
    with pytest.raises(StageError, match="forest/wide"):
        s6_compose.assemble_and_check(job, CFG)


def test_assemble_needs_written_shots_for_this_plan(job, stub):
    draw(job)
    with pytest.raises(StageError, match="write the shots first"):
        s6_compose.assemble_and_check(job, CFG)
    s6_compose.write_shots(job, CFG)
    plan = job.read_json("plan.json")
    plan["shots"].append(dict(plan["shots"][-1], id="s4", start=12.0, end=13.0))
    job.write_json("plan.json", plan)
    with pytest.raises(StageError, match="s4"):
        s6_compose.assemble_and_check(job, CFG)


def test_the_video_is_rendered_alongside_the_first_check(job, stub):
    s6_compose.write_shots(job, CFG)
    draw(job)
    video = job.dir / f"{job.id}.mp4"
    out = s6_compose.assemble_and_check(job, CFG, video=video)
    assert out["video"] == video and video.read_bytes() == b"mp4" and len(stub.renders) == 1
    rec = s6_compose.video_current(job, video)
    assert rec and rec["verify"] == {"duration": 12.0}
    assert job.read_json("compose.json")["video"]["seconds"] == 1.0
    (job.dir / "composition" / "index.html").write_text("rebuilt")     # a page built again: the video is old
    assert s6_compose.video_current(job, video) is None


def test_a_fixed_page_is_rendered_again_after_it_passes(job, stub):
    s6_compose.write_shots(job, CFG)
    draw(job)
    stub.checks = [{"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-x", "time": 5.0,
                                           "message": "kaput"}]}}, OK]
    video = job.dir / f"{job.id}.mp4"
    s6_compose.assemble_and_check(job, CFG, video=video)
    assert [a for a in stub.asks if a[0] == "s6_fix_part"] == [("s6_fix_part", "shot s2")]
    assert len(stub.renders) == 2 and "s6_fix_part" in stub.renders[-1]      # the last one shows the fixed page
    assert s6_compose.video_current(job, video)


def test_run_is_both_halves(job, stub):
    draw(job)
    s6_compose.run(job, CFG)
    assert job.read_json("compose.json")["rounds"] == 0 and stub.synced == 0 and stub.renders == []


# ---------------------------------------------------------------- which shots a re-staging makes stale
def _moved(plan, sid, dx):
    p = copy.deepcopy(plan)
    c = next(s for s in p["shots"] if s["id"] == sid)["characters"][0]
    c["x"] = round(c["x"] + dx, 4)
    return p


def test_stale_shots_are_the_ones_whose_prompt_changed(job, stub):
    s6_compose.write_shots(job, CFG)
    assert s6_compose.stale_shots(job, PLAN, copy.deepcopy(PLAN), CFG) == []
    assert s6_compose.stale_shots(job, PLAN, _moved(PLAN, "s2", 0.02), CFG) == ["s2"]
    # a neighbour's beat is in each shot's prompt
    after = copy.deepcopy(PLAN)
    after["shots"][0]["beat"] = "new"
    assert s6_compose.stale_shots(job, PLAN, after, CFG) == ["s1", "s2"]
    # a new shot, and a setting the model draws whose own prompt changed: all of its shots
    after = copy.deepcopy(PLAN)
    after["shots"][2]["end"] = 11.0
    after["shots"].append({"id": "s4", "start": 11.0, "end": 12.0, "setting": "hut", "beat": "d",
                           "characters": [{"id": "mohit", "x": 0.5, "y": 0.6}]})
    assert s6_compose.stale_shots(job, PLAN, after, CFG) == ["s3", "s4"]


def test_writing_again_after_a_restage_asks_only_the_stale_shots(job, stub):
    job.extra["compose_reuse"] = "all"
    s6_compose.write_shots(job, CFG)
    after = _moved(_moved(PLAN, "s1", -0.01), "s3", 0.05)
    stale = s6_compose.stale_shots(job, PLAN, after, CFG)
    job.write_json("plan.json", after)
    stub.asks.clear()
    s6_compose.write_shots(job, CFG)
    assert sorted(w for _n, w in stub.asks) == sorted(stale) == ["s1", "s3"]
