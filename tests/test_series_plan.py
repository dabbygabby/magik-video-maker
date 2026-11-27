"""Series mode: CLI job creation + preflight, stage-module selection, series_part, select.json consumers,
plan schema v2, script-mode validation and `run` with a stubbed LLM. No network."""
import copy
import io
import json
import shutil
import types

import pytest
from rich.console import Console
from typer.testing import CliRunner

import reelgen.stages.s5_plan as s5
from reelgen import cli, pipeline
from reelgen.job import WORK, Job, StageError
from reelgen.llm import LLM
from reelgen.stages import series_part, series_words

STORY = "pytest-story"
DUR = 16.5

# (scene, i, speaker, start, end)
LINES = [("sA", 0, "narrator", 0.3, 3.0), ("sA", 1, "mohit", 3.3, 6.0), ("sA", 2, "narrator", 6.25, 9.0),
         ("sB", 0, "narrator", 9.6, 12.5), ("sB", 1, "kavita", 12.75, 15.5)]
WORDS = [{"w": f"w{i}", "start": round(0.3 + i * 0.6, 3), "end": round(0.3 + i * 0.6 + 0.4, 3)} for i in range(26)]


def script():
    def line(sp, i):
        return {"speaker": sp, "hinglish": f"line {i}", "devanagari": "x", "delivery": "calm", "picture": f"pic {i}"}
    return {"title": "Series T", "logline": "log", "parts": [{
        "part": 1, "title": "P1", "hook": "hook", "cliffhanger": "cliff",
        "scenes": [
            {"id": "sA", "place": "forest", "characters": ["mohit"], "transition_in": "cut", "ambience": "a",
             "sfx": [], "lines": [line("narrator", 0), line("mohit", 1), line("narrator", 2)]},
            {"id": "sB", "place": "forest again", "characters": ["mohit", "kavita"], "transition_in": "cross_dissolve",
             "ambience": "a", "sfx": [], "lines": [line("narrator", 0), line("kavita", 1)]}]},
        {"part": 2, "title": "P2", "hook": "h", "cliffhanger": "c", "scenes": []}]}


def lines_json():
    return [{"scene": sc, "i": i, "speaker": sp, "delivery": "calm", "hinglish": f"line {i}", "start": a, "end": b}
            for sc, i, sp, a, b in LINES]


def bible():
    def ch(cid, views=True):
        c = {"id": cid, "name": cid.title(), "role": "r", "look": "l", "acting_notes": "n", "gestures": ["g"],
             "scale": 1.0, "rig": {"pivots": {"head": [300, 350]}}}
        if views:
            c["views"] = {"three_quarter": {"svg": "characters/x.svg", "viewbox": [600, 900], "ground": [300, 880],
                                            "rig": {"head_bbox": [200, 120, 200, 230]}}}
        return c
    return {"story": {"title": "T", "logline": "l"}, "style": {"ground": "#111111"},
            "characters": [ch("mohit"), ch("kavita", views=False)],
            "props": {"phone_torch": {"svg": "<svg/>", "grip": [10, 10], "beam_origin": [1, 1]}},
            "settings": [{"id": "forest", "name": "Forest", "description": "d", "time_of_day": "n", "lighting": "l",
                          "angles": {"wide": {"viewbox": [1296, 2304], "ground_y": 1700},
                                     "reverse": {"viewbox": [1296, 2304], "ground_y": 1700}}},
                         {"id": "room", "name": "Room", "description": "d", "time_of_day": "n", "lighting": "l"}]}


def actor(cid, x=0.5, **kw):
    c = {"id": cid, "pose": "standing", "view": "front", "x": x, "y": 0.62, "scale": 1.0, "facing": "right",
         "acting": [], "actions": [], "speaking": []}
    c.update(kw)
    return c


def shot(i, a, b, scene, tin, angle="wide", chars=None, **kw):
    s = {"id": f"s{i}", "start": a, "end": b, "scene": scene, "angle": angle, "setting": "forest", "framing": "wide",
         "transition_in": tin,
         "camera": {"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": .5, "focus_y": .5},
         "characters": chars if chars is not None else [actor("mohit")],
         "props": [], "fx": ["dust"], "transition_out": "cut", "beat": "b"}
    s.update(kw)
    return s


def good():
    both = lambda: [actor("mohit", .3), actor("kavita", .7)]  # noqa: E731
    return {"shots": [
        shot(1, 0, 3.3, "sA", "cut"),
        shot(2, 3.3, 6.25, "sA", "continuous", chars=[actor("mohit", speaking=[{"start": 3.3, "end": 6.0}])]),
        shot(3, 6.25, 9.6, "sA", "continuous"),
        shot(4, 9.6, 12.75, "sB", "cross_dissolve", angle="reverse", chars=both()),
        shot(5, 12.75, 16.5, "sB", "continuous", angle="reverse",
             chars=[actor("mohit", .3), actor("kavita", .7, speaking=[{"start": 12.8, "end": 15.5}])])],
        "emphasis": [{"id": "cap-0", "word": "w0"}]}


@pytest.fixture
def job(monkeypatch):
    j = Job(id="pytest-series", bible="x", extra={"story": STORY, "part": 1, "scenes": None})
    for d in (j.dir, WORK / STORY):
        shutil.rmtree(d, ignore_errors=True)
    j.dir.mkdir(parents=True)
    (WORK / STORY).mkdir(parents=True)
    (WORK / STORY / "script.json").write_text(json.dumps(script()))
    j.write_json("select.json", {"mode": "series", "start": 0, "end": None, "duration": None, "title": "Series T",
                                 "part_label": "PART 1", "hook": "hook", "reason": "script", "segments": []})
    j.write_json("part.json", script()["parts"][0])
    j.write_json("lines.json", lines_json())
    j.write_json("words.json", {"words": WORDS, "sentences": []})
    j.write_json("envelope.json", {"duration": DUR})
    j.write_json("bible.json", bible())
    monkeypatch.setattr(s5, "_measure_heads", lambda *a, **k: {})
    yield j
    for d in (j.dir, WORK / STORY):
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def ctx(job):
    return s5.series_ctx(job, {}, job.read_json("bible.json"), job.read_json("words.json"),
                         job.read_json("envelope.json"), job.read_json("part.json"), lines_json())


def fails(ctx, mut, text):
    """The check itself (repairs off: many of these are repaired in code, see test_plan_repairs.py)."""
    d = good()
    mut(d)
    with pytest.raises(ValueError) as e:
        s5.check_series(d, ctx, repair=False)
    assert text in str(e.value), str(e.value)


# ------------------------------------------------------------------ CLI
def quiet():
    return Console(file=io.StringIO())


def test_series_job_ids_and_extra(tmp_path):
    b = tmp_path / "bible.json"
    j, fs = cli._prepare_job(None, None, None, None, False, None, None, b, quiet(), story="pytest-nostory", part=1)
    assert j.id == "pytest-nostory-p1" and fs is None
    assert j.extra == {"story": "pytest-nostory", "part": 1, "scenes": None}
    assert j.bible == str(b) and j.video is None and j.transcript is None
    j, _ = cli._prepare_job(None, None, None, None, False, None, None, b, quiet(), story="pytest-nostory", part=2,
                            scenes="p2s1, p2s2")
    assert j.id == "pytest-nostory-p2-p2s1-p2s2" and j.extra["scenes"] == ["p2s1", "p2s2"]
    j, _ = cli._prepare_job(None, None, None, None, False, "mine", None, b, quiet(), story="s", part=3)
    assert j.id == "mine"


def test_series_args_validated(tmp_path):
    with pytest.raises(StageError, match="--part"):
        cli._prepare_job(None, None, None, None, False, None, None, None, quiet(), story="s")
    with pytest.raises(StageError, match="need --story"):
        cli._prepare_job(None, None, None, None, False, None, None, None, quiet(), part=1)


def test_series_resume_redoes_from_select_when_slice_changes(tmp_path):
    j = Job(id="pytest-series-resume", extra={"story": "s", "part": 1, "scenes": None})
    try:
        j.save()
        same, fs = cli._prepare_job(None, None, None, None, False, "pytest-series-resume", None, None, quiet(),
                                    story="s", part=1)
        assert fs is None
        sliced, fs = cli._prepare_job(None, None, None, None, False, "pytest-series-resume", None, None, quiet(),
                                      story="s", part=1, scenes="a")
        assert fs == "select" and sliced.extra["scenes"] == ["a"]
    finally:
        shutil.rmtree(j.dir, ignore_errors=True)


@pytest.fixture
def cli_env(monkeypatch, tmp_path):
    launcher = tmp_path / "launcher.mjs"
    launcher.write_text("x")
    for k in ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "FREESOUND_API_KEY"):
        monkeypatch.setenv(k, "k")
    monkeypatch.setattr(cli.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(cli.render_mod, "LAUNCHER", launcher)
    monkeypatch.setattr(cli, "load_env", lambda: None)
    (WORK / STORY).mkdir(parents=True, exist_ok=True)
    (WORK / STORY / "script.json").write_text("{}")
    yield
    shutil.rmtree(WORK / STORY, ignore_errors=True)


ALL = ["select", "audio", "words", "bible", "plan", "compose", "qa", "render"]


def sjob(bible="b.json"):
    return Job(id="x", bible=bible, extra={"story": STORY, "part": 1, "scenes": None})


def test_preflight_series_needs_no_video_or_scribe(cli_env, monkeypatch, tmp_path):
    b = tmp_path / "bible.json"
    b.write_text(json.dumps({"characters": []}))
    p = cli.preflight(sjob(str(b)), {"words_engine": "elevenlabs"}, ALL)
    assert p == []
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.delenv("FREESOUND_API_KEY")
    p = "\n".join(cli.preflight(sjob(str(b)), {"words_engine": "elevenlabs"}, ALL))
    assert "ELEVENLABS_API_KEY" in p and "FREESOUND_API_KEY" in p
    assert "video" not in p and "transcript" not in p
    # the keys are only demanded when the audio stage runs
    assert cli.preflight(sjob(str(b)), {}, ["plan", "compose"]) == []


def test_preflight_series_script_and_bible(cli_env, tmp_path):
    (WORK / STORY / "script.json").unlink()
    p = "\n".join(cli.preflight(sjob(None), {}, ["select", "bible"]))
    assert f"work/{STORY}/script.json" in p and "--bible" in p
    # ffprobe isn't needed by select alone in series mode
    assert cli.preflight(sjob("b"), {}, ["plan"]) == []


def test_make_series_cli_reports_problems(cli_env, monkeypatch):
    monkeypatch.delenv("FREESOUND_API_KEY")
    (WORK / STORY / "script.json").unlink()
    r = CliRunner().invoke(cli.app, ["make", "--story", STORY, "--part", "1"])
    try:
        assert r.exit_code == 1
        assert "FREESOUND_API_KEY" in r.output and "script not found" in r.output and "nothing was run" in r.output
        assert "video" not in r.output
    finally:
        shutil.rmtree(WORK / f"{STORY}-p1", ignore_errors=True)


# ------------------------------------------------------------------ pipeline
def test_stage_module_selection():
    series, normal = Job(id="a", extra={"story": "s", "part": 1}), Job(id="b")
    assert pipeline.stage_module(series, "select").__name__ == "reelgen.stages.series_part"
    assert pipeline.stage_module(series, "words").__name__ == "reelgen.stages.series_words"
    assert pipeline.stage_module(series, "plan").__name__ == "reelgen.stages.s5_plan"
    assert pipeline.stage_module(series, "bible").__name__ == "reelgen.stages.s4_bible"
    assert pipeline.SERIES_STAGE_MODULES["audio"] == "reelgen.stages.series_audio"
    assert pipeline.stage_module(normal, "select").__name__ == "reelgen.stages.s1_select"
    assert pipeline.stage_module(normal, "audio").__name__ == "reelgen.stages.s2_audio"
    assert pipeline.stage_module(normal, "words").__name__ == "reelgen.stages.s3_words"
    assert pipeline.STAGE_MODULES["select"] == "reelgen.stages.s1_select"


def test_series_words_requires_words_and_is_never_deleted(job):
    job.path("words.json").unlink()
    with pytest.raises(StageError, match="words.json is missing"):
        series_words.run(job, {})
    wrote = types.SimpleNamespace(NAME="audio", OUTPUTS=["words.json"],
                                  run=lambda j, c: j.path("words.json").write_text("{}"))
    res = pipeline.run_pipeline(job, {}, modules={"audio": wrote, "words": series_words})
    assert [(n, s) for n, s, _ in res] == [("audio", "ran"), ("words", "ran")]
    assert job.path("words.json").exists()


# ------------------------------------------------------------------ series_part
def test_series_part_outputs(job):
    for n in ("part.json", "select.json", "transcript.json"):
        job.path(n).unlink(missing_ok=True)
    series_part.run(job, {})
    part = job.read_json("part.json")
    assert part["part"] == 1 and [s["id"] for s in part["scenes"]] == ["sA", "sB"]
    sel = job.read_json("select.json")
    assert sel == {"mode": "series", "start": 0, "end": None, "duration": None, "title": "Series T",
                   "part_label": "PART 1", "hook": "hook", "reason": "script", "segments": []}
    assert job.read_json("transcript.json") == {"segments": []}
    assert series_part.OUTPUTS == ["part.json", "select.json", "transcript.json"] and series_part.NAME == "select"


def test_series_part_slice_and_errors(job):
    job.extra["scenes"] = ["sB"]
    series_part.run(job, {})
    assert [s["id"] for s in job.read_json("part.json")["scenes"]] == ["sB"]
    job.extra["scenes"] = ["nope"]
    with pytest.raises(StageError, match="no scene"):
        series_part.run(job, {})
    job.extra.update(scenes=None, part=9)
    with pytest.raises(StageError, match="no part 9"):
        series_part.run(job, {})
    with pytest.raises(StageError, match="not a series job"):
        series_part.run(Job(id="pytest-series"), {})


# ------------------------------------------------------------------ select.json consumers
def test_summary_falls_back_to_envelope_duration(job):
    out = io.StringIO()
    Console(file=out, width=100).print(cli._summary_panel(job, [("select", "skipped", 0.0)], 1.0, 0))
    text = out.getvalue()
    assert "Series T" in text and "PART 1" in text and "16.5s" in text and "series" in text
    assert cli._clip_duration(job, job.read_json("select.json")) == DUR
    assert cli._clip_duration(job, {"start": 10, "end": 40}) == 30


def test_render_stage_prints_series_segment(job, monkeypatch, capsys, tmp_path):
    from reelgen.stages import s8_render
    monkeypatch.setattr(s8_render.render, "render", lambda *a, **k: {"path": tmp_path / "o.mp4", "seconds": 1.0})
    monkeypatch.setattr(s8_render.render, "verify_output", lambda *a, **k: {})
    s8_render.run(job, {})
    assert "PART 1" in capsys.readouterr().out


# ------------------------------------------------------------------ schema v2
def test_schema_v2_closed_and_extended():
    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                assert n["additionalProperties"] is False
                # only fields code sets or defaults may be left out (each optional field grows the grammar)
                assert set(n["required"]) <= set(n["properties"])
                assert set(n["properties"]) - set(n["required"]) <= {"view", "facing", "fidgets", "transition_out"}
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(s5.PLAN_SCHEMA_V2)
    assert "pattern" not in str(s5.PLAN_SCHEMA_V2) and "minItems" not in str(s5.PLAN_SCHEMA_V2)
    shot = s5.PLAN_SCHEMA_V2["properties"]["shots"]["items"]["properties"]
    assert {"scene", "angle", "transition_in"} <= set(shot)
    assert set(shot["transition_in"]["enum"]) >= {"cut", "fade", "dip_to_black", "match_cut", "whip_pan", "zoom_through",
                                                 "cross_dissolve", "flash", "continuous"}
    actor_p = shot["characters"]["items"]["properties"]
    assert actor_p["view"]["enum"] == ["front", "three_quarter", "side", "back", "none", ""] and "acting" in actor_p
    assert actor_p["heading"]["enum"][:2] == ["camera", "camera_right"] and {"none", ""} <= set(actor_p["heading"]["enum"])
    assert set(actor_p["actions"]["items"]["properties"]) == {"kind", "t", "dur", "x", "y", "view", "facing", "heading", "pose",
                                                                   "hand", "to", "speed", "mood"}   # acting choices (0038)
    assert set(actor_p["acting"]["items"]["properties"]) == {"t", "do", "dur", "speed", "size"}
    assert actor_p["actions"]["items"]["properties"]["kind"]["enum"] == ["walk_to", "turn", "pose_to", "reach"]
    assert set(shot["props"]["items"]["properties"]) == {"id", "x", "y", "scale", "held_by", "hand", "aim", "enter_t",
                                                         "motion", "heading"}       # a prop faces somewhere (0034)
    assert s5.PLAN_SCHEMA is not s5.PLAN_SCHEMA_V2 and "scene" not in str(s5.PLAN_SCHEMA)


# ------------------------------------------------------------------ validation
def test_good_passes(ctx):
    shots = s5.check_series(good(), ctx)
    assert [s["id"] for s in shots] == ["s1", "s2", "s3", "s4", "s5"]
    assert shots[0]["start"] == 0 and shots[-1]["end"] == DUR


def test_snap_to_line_starts(ctx):
    d = good()
    d["shots"][1].update(start=3.45)    # 0.15 from the line at 3.3
    d["shots"][0]["end"] = 3.45
    d["shots"][3].update(start=9.0)      # 0.6 from the nearest line start: stays, then reported
    out = s5.snap_to_lines(d["shots"], ctx["line_starts"], DUR)
    assert out[1]["start"] == out[0]["end"] == 3.3
    assert out[3]["start"] == 9.0
    assert out[0]["start"] == 0 and out[-1]["end"] == DUR
    assert d["shots"][1]["start"] == 3.45     # input untouched
    fails(ctx, lambda d: d["shots"][3].update(start=9.0), "not on a line boundary")


def test_snap_makes_a_near_miss_valid(ctx):
    d = good()
    d["shots"][1]["start"] = 3.45
    s5.check_series(d, ctx)


def test_scene_rules(ctx):
    fails(ctx, lambda d: d["shots"][0].update(transition_in="flash"), "must use the scene's transition_in 'cut'")
    fails(ctx, lambda d: d["shots"][3].update(transition_in="cut"), "'cross_dissolve'")
    fails(ctx, lambda d: d["shots"][2].update(transition_in="whip_pan"), "must be 'continuous'")
    fails(ctx, lambda d: d["shots"][0].update(scene="zz"), "unknown scene")
    fails(ctx, lambda d: [s.update(scene="sA") for s in d["shots"]], "no shot covers scene(s) sB")
    fails(ctx, lambda d: d["shots"][3].update(scene="sA"), "must start at the scene's first line")


def test_scene_order_and_return(ctx):
    def swap(d):
        for s in d["shots"][:3]:
            s["scene"] = "sB"
        for s in d["shots"][3:]:
            s["scene"] = "sA"
    fails(ctx, swap, "script order")


def test_cuts_inside_scene_limited(ctx):
    d = good()
    s5.check_series(d, ctx)
    d["shots"][1].update(transition_in="cut")
    d["shots"][2].update(transition_in="cut")            # two cuts: allowed
    s5.check_series(d, ctx)
    d3 = good()
    d3["shots"][3:] = [shot(4, 9.6, 11.2, "sB", "cross_dissolve", angle="reverse"),
                       shot(5, 11.2, 12.75, "sB", "cut", angle="reverse"),
                       shot(6, 12.75, 14.3, "sB", "cut", angle="reverse"),     # >= 1.5 s, so it isn't merged away
                       shot(7, 14.3, 16.5, "sB", "cut", angle="reverse")]
    d3["shots"][4]["characters"] = d3["shots"][5]["characters"] = d3["shots"][6]["characters"] = [actor("mohit")]
    d3["shots"][3]["characters"] = [actor("mohit")]
    # boundaries 11.2 / 14.3 are not line starts; snapping can't fix them, so only the cut-count message is checked
    with pytest.raises(ValueError) as e:
        s5.check_series(d3, ctx, repair=False)
    assert "more than 2 hard cuts inside the scene" in str(e.value)


def test_continuous_keeps_angle_setting_and_cast(ctx):
    # a "continuous" shot that changes angle, setting or cast is really a new set-up: it becomes a cut (no error)
    for change in (lambda d: d["shots"][2].update(angle="reverse"),
                   lambda d: d["shots"][4].update(characters=[actor("mohit", .3)])):
        d = good()
        change(d)
        out = s5.check_series(d, ctx)
        assert any(s["transition_in"] == "cut" and s.get("auto_cut") for s in out)
    # a cut may change angle and cast; props may come and go on a continuous shot
    d = good()
    d["shots"][2].update(transition_in="cut", angle="reverse", characters=[actor("mohit"), actor("kavita", .8)])
    s5.check_series(d, ctx)
    d = good()
    d["shots"][2]["props"] = [{"id": "phone_torch", "x": .5, "y": .6, "scale": 1.0, "held_by": "mohit", "hand": "r",
                               "enter_t": 7.0, "motion": "slide_in"}]
    d["shots"][2]["characters"][0]["actions"] = [{"kind": "walk_to", "t": 6.5, "dur": 1.5, "x": .4, "y": .62,
                                                  "view": None, "facing": None, "pose": None}]
    out = s5.check_series(d, ctx)
    assert out[2]["props"][0]["hand"] == "r"


def test_ids_exist(ctx):
    fails(ctx, lambda d: d["shots"][0].update(angle="nope"), "unknown angle 'nope' for forest")
    fails(ctx, lambda d: d["shots"][0]["characters"][0].update(view="three_quarter") or
          d["shots"][3]["characters"][1].update(view="three_quarter"), "kavita has no 'three_quarter' view")
    fails(ctx, lambda d: d["shots"][0]["props"].append(
        {"id": "ghost", "x": .5, "y": .5, "scale": 1, "held_by": None, "hand": None, "enter_t": 1, "motion": "m"}),
        "unknown prop 'ghost'")
    fails(ctx, lambda d: d["shots"][0]["characters"][0].update(pose="lying"), "has no 'lying' pose")
    d = good()
    d["shots"][0]["characters"][0]["view"] = "three_quarter"
    s5.check_series(d, ctx)            # mohit has the view


def test_held_props(ctx):
    held = lambda **kw: {"id": "phone_torch", "x": .5, "y": .5, "scale": 1, "held_by": "mohit", "hand": "l",  # noqa
                         "enter_t": 1, "motion": "m", **kw}
    fails(ctx, lambda d: d["shots"][0]["props"].append(held(held_by="kavita")), "held by 'kavita', who is not in the shot")
    fails(ctx, lambda d: d["shots"][0]["props"].append(held(hand=None)), "has no hand")
    d = good()
    d["shots"][0]["props"].append(held(held_by=None, hand="l"))     # not held: hand is nulled, not an error
    assert s5.check_series(d, ctx)[0]["props"][0]["hand"] is None
    d = good()
    d["shots"][0]["props"].append(held())
    s5.check_series(d, ctx)


def act(kind, t, **kw):
    a = {"kind": kind, "t": t, "dur": None, "x": None, "y": None, "view": None, "facing": None, "pose": None}
    a.update(kw)
    return a


def test_actions(ctx):
    def put(*acts):
        return lambda d: d["shots"][0]["characters"][0].update(actions=list(acts))
    fails(ctx, put(act("turn", 5.0, facing="left")), "outside the shot")
    fails(ctx, put(act("walk_to", 2.0, dur=2.0, x=.4, y=.62)), "past the shot end")
    fails(ctx, put(act("walk_to", 1.0, x=.4, y=.62)), "needs x, y and dur")
    # a walk that would leave the frame is pulled back in by staging (a fix, not a model retry)
    d = good()
    put(act("walk_to", 1.0, dur=1, x=1.4, y=.62))(d)
    walk = next(a for a in s5.check_series(d, ctx)[0]["characters"][0]["actions"] if a["kind"] == "walk_to")
    assert walk["x"] < 1.0
    fails(ctx, put(act("turn", 1.0)), "needs a heading (or a view and/or a facing)")
    fails(ctx, put(act("pose_to", 1.0, pose="flying")), "has no 'flying' pose")
    fails(ctx, lambda d: d["shots"][3]["characters"][1].update(actions=[act("turn", 10.0, view="three_quarter")]),
          "kavita has no 'three_quarter' view")
    d = good()
    d["shots"][0]["characters"][0]["actions"] = [act("walk_to", 1.0, dur=1.5, x=.4, y=.62),
                                                 act("turn", 2.5, view="three_quarter", facing="left"),
                                                 act("pose_to", 3.0, pose="standing")]
    out = s5.check_series(d, ctx)
    # fields that don't apply to a kind are nulled (the walk's own turns are added round it: decision 0032)
    planned_turn = next(a for a in out[0]["characters"][0]["actions"] if a["kind"] == "turn" and not a.get("auto"))
    assert planned_turn["x"] is None


def test_speaking_only_on_own_lines(ctx):
    fails(ctx, lambda d: d["shots"][0]["characters"][0].update(speaking=[{"start": 0.5, "end": 2.5}]),
          "mouths move only on the character's own lines")
    fails(ctx, lambda d: d["shots"][1]["characters"][0].update(speaking=[{"start": 3.3, "end": 7.5}]),
          "is not on a line spoken by mohit")
    fails(ctx, lambda d: d["shots"][3]["characters"][0].update(speaking=[{"start": 10.0, "end": 12.0}]),
          "mohit's own lines are at 3.3-6")
    fails(ctx, lambda d: d["shots"][3]["characters"][1].update(speaking=[{"start": 10.0, "end": 11.0}]),
          "kavita's own lines are at 12.75-15.5")
    d = good()
    d["shots"][1]["characters"][0]["speaking"] = [{"start": 3.4, "end": 5.9}]
    s5.check_series(d, ctx)


def test_shot_length_and_existing_rules_still_apply(ctx):
    # (head positions are nudged into the band by fit_heads before validation, as in the classic planner)
    d = good()
    d["shots"][0]["characters"][0].update(y=0.3)
    assert s5.check_series(d, ctx)[0]["characters"][0]["y"] > 0.3
    fails(ctx, lambda d: d["shots"][0].update(setting="mars"), "unknown setting")
    fails(ctx, lambda d: d["emphasis"].append({"id": "cap-99", "word": "x"}), "not a caption group id")
    fails(ctx, lambda d: d["shots"].__setitem__(slice(3, 5), [shot(4, 9.6, 16.5, "sB", "cross_dissolve", angle="reverse")]),
          "at most 6 s")


def test_all_errors_listed(ctx):
    d = good()
    d["shots"][0]["angle"] = "nope"
    d["shots"][2]["angle"] = "reverse"
    with pytest.raises(ValueError) as e:
        s5.check_series(d, ctx)
    assert "unknown angle" in str(e.value)


def test_view_head_box_used_by_fit_heads(ctx):
    d = good()["shots"]
    d[0]["characters"][0].update(view="three_quarter", y=0.3)
    ctx["characters"]["mohit"]["views"]["three_quarter"]["rig"]["head_bbox"] = [200, 20, 200, 230]  # head near the top
    out = s5.fit_heads(d, ctx)
    top, _ = s5.head_span(out[0]["characters"][0], [200, 20, 200, 230], out[0]["camera"], (300, 880))
    assert top >= s5.HEAD_TOP_MIN
    assert s5.head_key("mohit", "standing", "three_quarter") == "mohit@three_quarter"
    assert s5.head_key("mohit", "lying", "three_quarter") == "mohit:lying" and s5.head_key("mohit") == "mohit"


# ------------------------------------------------------------------ run
def test_prompt_renders_with_every_variable(job, ctx):
    v = s5.series_prompt_vars(job.read_json("select.json"), job.read_json("bible.json"), job.read_json("part.json"),
                              lines_json(), ctx)
    text = LLM.render_prompt(None, "s5_plan_script", v)
    assert "Part 1 of" in text and "[0.30–3.00] (narrator, calm) line 0 — picture: pic 0" in text
    assert "Scene sB — place: forest again" in text and "script transition_in: cross_dissolve" in text
    assert "wide" in text and "reverse" in text                 # angles of forest
    assert "phone_torch" in text and "holdable" in text
    assert "mohit" in text and "three_quarter" in text
    assert v["ground_hint"] == "0.79"          # ground_y 1705 of 2304 -> (1705 - 192) / 1920 of the frame


def test_run_script_mode_writes_valid_plan_v2(job, monkeypatch):
    seen = {}

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            seen.update(name=name, variables=variables, kw=kw)
            data = copy.deepcopy(good())
            data["shots"][1]["start"] = 3.4      # near-miss, snapped to the line start
            kw["validate"](data)
            return data

        def render_prompt(self, name, variables):
            return "base"

    monkeypatch.setattr(s5, "LLM", FakeLLM)
    s5.run(job, {"model_default": "m", "fps": 30})
    plan = job.read_json("plan.json")
    assert seen["name"] == "s5_plan_script" and seen["kw"]["schema"] is s5.PLAN_SCHEMA_V2 and seen["kw"]["retries"] == 0
    assert plan["mode"] == "series" and plan["story"] == STORY and plan["part"] == 1
    assert plan["duration"] == DUR and plan["part_label"] == "PART 1" and plan["title"] == "Series T"
    assert plan["scenes"] == ["sA", "sB"]
    assert [s["id"] for s in plan["shots"]] == ["s1", "s2", "s3", "s4", "s5"]
    assert plan["shots"][1]["start"] == 3.3 and plan["shots"][0]["end"] == 3.3 and plan["shots"][-1]["end"] == DUR
    assert plan["shots"][3]["transition_in"] == "cross_dissolve" and plan["shots"][4]["angle"] == "reverse"
    assert plan["shots"][1]["characters"][0]["speaking"] == [{"start": 3.3, "end": 6.0}]
    assert plan["captions"][0]["emphasis"] == "w0" and plan["captions"][0]["words"][0] == "w0"
    s5.check_series(plan, s5.series_ctx(job, {}, job.read_json("bible.json"), job.read_json("words.json"),
                                        job.read_json("envelope.json"), job.read_json("part.json"), lines_json()))


def test_normal_job_still_uses_the_classic_planner(job, monkeypatch):
    job.extra.clear()
    called = {}
    monkeypatch.setattr(s5, "run_series", lambda *a: called.setdefault("series", True))
    monkeypatch.setattr(s5, "run_long", lambda *a: None)
    monkeypatch.setattr(s5, "LLM", lambda *a: types.SimpleNamespace(ask=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classic"))))
    with pytest.raises(RuntimeError, match="classic"):
        s5.run(job, {"model_default": "m"})
    assert "series" not in called


def test_normalize_series_sentinels_become_none():
    shots = [{"start": 10.0, "end": 14.0, "props": [{"id": "phone_torch", "held_by": "", "hand": "none"},
                        {"id": "village_torch", "held_by": "villager_1", "hand": "none"},
                        {"id": "cow", "held_by": "mohit", "hand": "r"}],
              "characters": [{"actions": [
                  {"kind": "turn", "t": 11, "dur": 0, "x": 0, "y": 0, "view": "none", "facing": "left", "pose": ""},
                  {"kind": "walk_to", "t": 12, "dur": 1.5, "x": 0.0, "y": 0.75, "view": "none", "facing": "none",
                   "pose": ""},
                  {"kind": "pose_to", "t": 0.8, "dur": 0, "x": 0, "y": 0, "view": "none", "facing": "none",
                   "pose": "kneeling"}]}]}]
    out = s5.normalize_series_shots(shots)
    p = out[0]["props"]
    assert (p[0]["held_by"], p[0]["hand"]) == (None, None)
    assert (p[1]["held_by"], p[1]["hand"]) == ("villager_1", None)
    assert p[2]["hand"] == "r"
    turn, walk, pose = out[0]["characters"][0]["actions"]
    assert turn["view"] is None and turn["facing"] == "left" and turn["dur"] is None
    assert walk["x"] == 0.0 and walk["y"] == 0.75 and walk["dur"] == 1.5 and walk["view"] is None
    assert pose["pose"] == "kneeling" and pose["x"] is None
    assert pose["t"] == 10.8 and turn["t"] == 11   # a shot-relative time is made absolute; absolute ones stay
    assert "anyOf" not in json.dumps(s5.PLAN_SCHEMA_V2)


def test_held_props_use_the_bible_held_scale_and_aim_only_at_cast(ctx):
    d = good()
    d["shots"][0]["props"] = [{"id": "phone_torch", "x": .5, "y": .6, "scale": 1.0, "held_by": "mohit", "hand": "r",
                               "aim": "kavita", "enter_t": 0.5, "motion": "m"}]
    shots = s5.check_series(d, dict(ctx, held_scale={"phone_torch": 0.33}))
    p = shots[0]["props"][0]
    assert p["scale"] == 0.33
    cast = {c["id"] for c in shots[0]["characters"]}
    assert p["aim"] == ("kavita" if "kavita" in cast else None)


def test_a_long_line_may_split_at_a_word_start():
    from reelgen.stages.s5_plan import mid_line_points, snap_to_lines
    lines = [{"start": 10.0, "end": 15.0}, {"start": 15.2, "end": 16.5}]
    words = [{"start": s} for s in (10.0, 10.8, 11.5, 12.6, 13.9, 14.6, 15.2, 15.9)]
    pts = mid_line_points(lines, words)
    assert pts == [11.5, 12.6, 13.9]                     # inside the long line, >= 1 s from its ends; none in the short one
    shots = [{"start": 0, "end": 1}, {"start": 12.4, "end": 15.2}, {"start": 15.1, "end": 16.5}]
    out = snap_to_lines(shots, [0.0, 10.0, 15.2], 16.5, splits=pts)
    assert [s["start"] for s in out] == [0.0, 12.6, 15.2]


def test_merge_short_shots_folds_a_short_line_into_its_neighbour():
    from reelgen.stages.s5_plan import merge_short_shots

    def shot(i, a, b, scene, chars, tin="cut"):
        return {"id": i, "start": a, "end": b, "scene": scene, "transition_in": tin,
                "characters": [{"id": c, "speaking": [{"start": a, "end": b}] if c == chars[0] else []} for c in chars]}
    shots = [shot("a", 0.0, 4.0, "s1", ["arjun"]), shot("b", 4.0, 5.38, "s2", ["meera", "arjun"], "whip_pan"),
             shot("c", 5.38, 9.0, "s2", ["arjun", "meera"], "continuous"), shot("d", 9.0, 9.9, "s3", ["sharma"])]
    out = merge_short_shots(shots, 1.5)
    assert [s["id"] for s in out] == ["a", "c", "d"]                 # d is alone in its scene: left for validation
    c = out[1]
    assert (c["start"], c["transition_in"]) == (4.0, "whip_pan")
    meera = next(x for x in c["characters"] if x["id"] == "meera")
    assert meera["speaking"] == [{"start": 4.0, "end": 5.38}]       # her short line keeps its mouth movement
    assert shots[2]["start"] == 5.38                                 # the input is not changed


# ------------------------------------------------------------------ beats, faces, HUD
def test_beat_times_join_order_and_item_numbers():
    part = {"scenes": [{"id": "a", "lines": [{"beat": ""}, {"beat": "item"}, {"beat": "turn"}]},
                       {"id": "b", "lines": [{"beat": "item"}, {}]}]}
    lines = [{"scene": "b", "i": 0, "start": 9.0, "end": 10.0, "hinglish": "z"},
             {"scene": "a", "i": 1, "start": 3.0, "end": 4.0, "hinglish": "x"},
             {"scene": "a", "i": 0, "start": 1.0, "end": 2.0, "hinglish": "w"},
             {"scene": "a", "i": 2, "start": 5.0, "end": 6.0, "hinglish": "y"},
             {"scene": "b", "i": 1, "start": 10.0, "end": 11.0, "hinglish": "q"}]
    out = s5.beat_times(part, lines)
    assert [(b["beat"], b["start"], b["n"], b["text"]) for b in out] == [
        ("item", 3.0, 1, "x"), ("turn", 5.0, 0, "y"), ("item", 9.0, 2, "z")]
    assert out[0]["scene"] == "a" and out[0]["i"] == 1 and out[0]["end"] == 4.0


def test_series_prompt_vars_beat_tags(job, ctx):
    part = job.read_json("part.json")
    part["hud"] = {"label": "LOOT", "total": 2}
    part["scenes"][0]["lines"][0]["beat"] = "hook"
    part["scenes"][0]["lines"][1]["beat"] = "item"
    part["scenes"][1]["lines"][0]["beat"] = "turn"
    v = s5.series_prompt_vars({}, job.read_json("bible.json"), part, lines_json(), ctx)
    assert "[HOOK] [" in v["scenes"] and "[ITEM 1/2] [" in v["scenes"] and "[TURN] [" in v["scenes"]


def test_face_first_repairs_early_long_wides():
    sh = [shot(1, 5, 8, "sA", "cut"), shot(2, 8, 9.5, "sA", "cut"), shot(3, 25, 30, "sA", "cut")]
    out = s5.face_first(sh)
    assert [s["framing"] for s in out] == ["medium", "wide", "wide"]
    assert sh[0]["framing"] == "wide"                      # input untouched


def test_nonhuman_alone_early(job, ctx):
    ctx["nonhuman"] = {"kavita"}
    shots = s5.prepare_series_shots(good()["shots"], ctx)
    ctx["nonhuman"] = {"mohit"}
    errs = s5.series_errors(shots, ctx)
    assert any("alone in the first 20 s" in e for e in errs)
    for s in shots:                                        # exemption: close_up + arm gesture
        s["framing"] = "close_up"
        for c in s["characters"]:
            c["acting"] = [{"t": s["start"] + 0.1, "do": "point_l"}]
    assert not any("alone in the first 20 s" in e and "s1:" in e for e in s5.series_errors(shots, ctx))


# ------------------------------------------------------------------ camera playbook: crash zoom, whip, shake, orbit
def test_schema_v2_has_the_new_camera_moves_and_shake():
    cam = s5.PLAN_SCHEMA_V2["properties"]["shots"]["items"]["properties"]["camera"]
    assert {"crash_zoom", "whip_pan", "orbit_left", "orbit_right"} <= set(cam["properties"]["type"]["enum"])
    assert cam["properties"]["shake"] == {"type": "number"} and "shake" in cam["required"]
    assert s5.CAMERA_TYPES[:8] == ["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "drift"]
    assert "shake" not in s5.PLAN_SCHEMA["properties"]["shots"]["items"]["properties"]["camera"]["properties"]


def test_repair_clamps_shake_and_fixes_a_backwards_crash_zoom():
    sh = [shot(1, 0, 3, "sA", "cut", camera={"type": "crash_zoom", "from": 1.3, "to": 1.0, "focus_x": .5, "focus_y": .5,
                                            "shake": 2.5}),
          shot(2, 3, 6, "sA", "cut", camera={"type": "drift", "from": 1.0, "to": 1.0, "focus_x": .5, "focus_y": .5,
                                            "shake": -1})]
    out = s5.repair_shots(sh)
    assert out[0]["camera"]["shake"] == 1.0 and out[1]["camera"]["shake"] == 0.0
    assert (out[0]["camera"]["from"], out[0]["camera"]["to"]) == (1.0, 1.3)
    assert sh[0]["camera"]["shake"] == 2.5                                  # input untouched
    legacy = s5.repair_shots([shot(1, 0, 3, "sA", "cut")])
    assert "shake" not in legacy[0]["camera"]                               # the legacy schema has none


def test_repair_calms_an_orbit_with_nobody_to_circle_or_too_short():
    orb = {"type": "orbit_right", "from": 1.0, "to": 1.2, "focus_x": .5, "focus_y": .5}
    out = s5.repair_shots([shot(1, 0, 3, "sA", "cut", chars=[], camera=dict(orb)),
                           shot(2, 3, 4, "sA", "cut", camera=dict(orb)),
                           shot(3, 4, 7, "sA", "cut", camera=dict(orb))])
    assert [(s["camera"]["type"], s["camera"]["from"], s["camera"]["to"]) for s in out] == [
        ("drift", 1.0, 1.04), ("drift", 1.0, 1.04), ("orbit_right", 1.0, 1.2)]


def test_prepare_series_shots_plans_the_orbit(job, ctx):
    ctx["cameras"] = {("forest", "wide"): "front", ("forest", "reverse"): "reverse"}
    ctx["views_of"] = {"mohit": ["front", "three_quarter", "side", "back"], "kavita": ["front"]}
    raw = good()["shots"]
    raw[0]["camera"] = {"type": "orbit_right", "from": 1.0, "to": 1.2, "focus_x": .5, "focus_y": .5}
    raw[0]["characters"][0]["heading"] = "camera"
    shots = s5.prepare_series_shots(raw, ctx)
    first = shots[0]
    assert first["camera"]["type"] == "orbit_right" and first["orbit"]["dir"] == 1
    assert first["orbit"]["to_angle"] is None and first["orbit"]["deg"] == 30         # no drawing of the place that far round
    assert any(a.get("auto") == "orbit" for a in first["characters"][0]["actions"])
    assert all("orbit" not in s for s in shots[1:])
    ctx["orbit_deg"] = 40
    assert s5.prepare_series_shots(raw, ctx)[0]["orbit"]["deg"] == 40


def test_series_ctx_carries_the_orbit_degrees(job):
    c = s5.series_ctx(job, {"motion_orbit_deg": 25}, job.read_json("bible.json"), job.read_json("words.json"),
                      job.read_json("envelope.json"), job.read_json("part.json"), lines_json())
    assert c["orbit_deg"] == 25.0
