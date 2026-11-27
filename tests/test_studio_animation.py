"""Studio animation step: the view and animating parts / reanimating a shot (no network, no renderer)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import composer, job as jobmod, pipeline, render
from reelgen.config import ROOT
from reelgen.job import Job, StageError
from reelgen.stages import s7_qa
from reelgen.studio import server, stories, story_animation as sa

PLAN = {"duration": 6.0, "shots": [
    {"id": "a", "start": 0.0, "end": 3.0, "framing": "wide", "beat": "one"},
    {"id": "b", "start": 3.0, "end": 6.0, "framing": "close", "beat": "two"}]}
OUTS = {"compose": ["composition/index.html", "compose.json"], "qa": ["qa/qa.json"], "render": ["render.json"]}


def script(parts=1):
    return {"title": "T", "parts": [{"part": n, "title": f"Part {n}", "scenes": []} for n in range(1, parts + 1)]}


def make_part(work, sid, n):
    pdir = work / f"{sid}-p{n}"
    pdir.mkdir()
    (pdir / "plan.json").write_text(json.dumps(PLAN))
    (pdir / "bible.json").write_text("{}")
    (pdir / "envelope.json").write_text(json.dumps({"duration": 6.0}))
    (pdir / "audio_voice.wav").write_bytes(b"v")
    Job(id=f"{sid}-p{n}").save()
    return pdir


@pytest.fixture()
def snaps(monkeypatch):
    """render.snapshot without a browser: flat grey frames, shades taken from `snaps.shades` (cycled)."""
    from PIL import Image
    calls = SimpleNamespace(times=[], shades=[10, 10, 200, 60, 60, 140], fail=None)

    def snapshot(cfg, project, times, out_dir, timeout=None):
        if calls.fail:
            raise StageError(calls.fail)
        calls.times.append(list(times))
        out_dir.mkdir(parents=True, exist_ok=True)
        out = []
        for i, _t in enumerate(times):
            f = out_dir / f"frame-{i:02d}-at-{i}s.png"
            Image.new("L", (90, 160), calls.shades[i % len(calls.shades)]).save(f)
            out.append(f)
        return out
    monkeypatch.setattr(render, "snapshot", snapshot)
    return calls


@pytest.fixture()
def book(env, monkeypatch):  # noqa: F811
    import shutil
    from reelgen import rulebook
    folder = env / "rules" / "rulebook"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "rules" / "rulebook" / "v2.json", folder / "v2.json")
    monkeypatch.setattr(rulebook, "FOLDER", folder)
    return folder


@pytest.fixture()
def story(env, monkeypatch, snaps):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    s = new_story()
    (work / s.id).mkdir(exist_ok=True)
    (work / s.id / "script.json").write_text(json.dumps(script()))
    return SimpleNamespace(id=s.id, work=work, pdir=make_part(work, s.id, 1))


def raw_of(story):
    return stories.load_raw(story.id)


def animate(pdir, errors=0, rounds=1):
    (pdir / "composition").mkdir(exist_ok=True)
    (pdir / "composition" / "index.html").write_text("<html/>")
    (pdir / "compose.json").write_text(json.dumps({"rounds": rounds, "errors": [{}] * errors, "warnings": [{}, {}]}))


def test_view_before_and_after(story):
    p = sa.animation_view(story.id).parts[0]
    assert p.src is None and (p.rounds, p.errors, p.warnings) == (0, 0, 0)
    assert [s.id for s in p.shots] == ["a", "b"] and p.shots[1].framing == "close" and p.duration == 6.0
    animate(story.pdir, errors=1, rounds=2)
    p = sa.animation_view(story.id).parts[0]
    assert p.src.startswith(f"/files/work/{story.id}-p1/composition/index.html?v=")
    assert (p.rounds, p.errors, p.warnings) == (2, 1, 2) and "audio_voice.wav" in p.audio


@pytest.fixture()
def composer_calls(story, monkeypatch):
    calls = []

    def stage(job, name):
        def run(j, cfg):
            calls.append((name, j.id, j.extra.get("compose_note"), cfg.get("compose_workers")))
            animate(j.dir)
        return SimpleNamespace(run=run, OUTPUTS=OUTS.get(name, []))
    monkeypatch.setattr(pipeline, "stage_module", stage)
    return calls


def add_part2(story):
    (story.work / story.id / "script.json").write_text(json.dumps(script(2)))
    return make_part(story.work, story.id, 2)


def test_animates_all_parts(story, composer_calls):
    p2 = add_part2(story)
    for d in (story.pdir, p2):
        (d / "qa").mkdir()
        (d / "qa" / "qa.json").write_text("{}")
        (d / "render.json").write_text("{}")
    steps = []
    sa.run_animation(raw_of(story), {"compose_workers": 12}, " more motion ", None, steps.append)
    assert sorted(c[1:] for c in composer_calls) == [(f"{story.id}-p1", "more motion", 6), (f"{story.id}-p2", "more motion", 6)]
    assert steps[0] == "Animating 2 part(s)" and "Animated part 1" in steps and "Animated part 2" in steps
    for d in (story.pdir, p2):
        assert "compose_note" not in Job.load(d.name).extra
        assert not (d / "qa" / "qa.json").exists() and not (d / "render.json").exists()


def test_part_item_only_that_part(story, composer_calls):
    add_part2(story)
    sa.run_animation(raw_of(story), {"compose_workers": 12}, None, {"kind": "part", "part": 2}, lambda s: None)
    assert [(c[1], c[2], c[3]) for c in composer_calls] == [(f"{story.id}-p2", None, 12)]


def test_part_failure_reported(story, monkeypatch):
    def stage(job, name):
        def run(j, cfg):
            raise StageError("boom")
        return SimpleNamespace(run=run, OUTPUTS=[])
    monkeypatch.setattr(pipeline, "stage_module", stage)
    with pytest.raises(StageError, match="Couldn't animate part 1: boom"):
        sa.run_animation(raw_of(story), {}, None, None, lambda s: None)


def test_storyboard_missing(story):
    (story.pdir / "plan.json").unlink()
    with pytest.raises(ValueError, match="Plan the storyboard first"):
        sa.run_animation(raw_of(story), {}, None, None, lambda s: None)


def test_shot_item_validation(story):
    item = {"kind": "shot", "part": 1, "id": "a"}
    with pytest.raises(KeyError):
        sa.run_animation(raw_of(story), {}, "x", {**item, "id": "zz"}, lambda s: None)
    with pytest.raises(ValueError, match="Say what to change"):
        sa.run_animation(raw_of(story), {}, None, item, lambda s: None)
    with pytest.raises(ValueError, match="Animate the part first"):
        sa.run_animation(raw_of(story), {}, "x", item, lambda s: None)


@pytest.fixture()
def shot_env(story, monkeypatch):
    animate(story.pdir)
    (story.pdir / "creative_r0.json").write_text(json.dumps({"v": "orig"}))
    (story.pdir / "qa").mkdir()
    (story.pdir / "qa" / "qa.json").write_text("{}")
    monkeypatch.setattr(pipeline, "stage_module", lambda job, name: SimpleNamespace(run=None, OUTPUTS=OUTS.get(name, [])))
    monkeypatch.setattr(sa, "LLM", lambda cfg, d: object())
    st = SimpleNamespace(redo=[], assembled=[], checks=[], reports=[])

    def redo_parts(llm, cfg, kit, creative, groups):
        st.redo.append(groups)
        return {"v": f"new{len(st.redo)}"}, list(groups), []
    monkeypatch.setattr(s7_qa, "redo_parts", redo_parts)
    monkeypatch.setattr(composer, "assemble", lambda job, cfg, plan, bible, creative, project: st.assembled.append(creative))

    def check(cfg, project, timeout=None):
        st.checks.append(1)
        return st.reports.pop(0) if st.reports else {}
    monkeypatch.setattr(render, "check", check)
    monkeypatch.setattr(render, "findings", lambda rep: (rep.get("e", []), rep.get("w", [])))
    return st


ITEM = {"kind": "shot", "part": 1, "id": "a"}
ERR = {"code": "X", "selector": "#s", "message": "bad"}


def test_shot_redo_success(story, shot_env):
    steps = []
    shot_env.reports = [{"w": [{"code": "W", "message": "m"}]}]
    sa.run_animation(raw_of(story), {}, "slower", ITEM, steps.append)
    assert steps == ["Reanimating shot a", "Measuring the picture of part 1"]
    assert shot_env.redo == [{"shot a": ["The creator asks for this change: slower"]}]
    assert shot_env.assembled == [{"v": "new1"}]
    assert json.loads((story.pdir / "creative_qa1.json").read_text()) == {"v": "new1"}
    comp = json.loads((story.pdir / "compose.json").read_text())
    assert comp["edits"] == [{"shot": "a", "note": "slower"}] and comp["errors"] == [] and len(comp["warnings"]) == 1
    assert not (story.pdir / "qa" / "qa.json").exists()


def test_shot_redo_fixed_in_one_pass(story, shot_env):
    shot_env.reports = [{"e": [ERR]}, {}]
    sa.run_animation(raw_of(story), {}, "slower", ITEM, lambda s: None)
    assert len(shot_env.redo) == 2 and "[X]" in shot_env.redo[1]["shot a"][0]
    assert (story.pdir / "creative_qa1.json").is_file()


def test_shot_redo_still_failing(story, shot_env):
    shot_env.reports = [{"e": [ERR]}, {"e": [ERR]}]
    with pytest.raises(StageError, match="Shot a still fails the HyperFrames check"):
        sa.run_animation(raw_of(story), {}, "slower", ITEM, lambda s: None)
    assert len(shot_env.redo) == 2 and len(shot_env.checks) == 2
    assert shot_env.assembled[-1] == {"v": "orig"} and len(shot_env.assembled) == 3
    assert not list(story.pdir.glob("creative_qa*.json"))
    assert (story.pdir / "qa" / "qa.json").exists()


def test_route(story):
    animate(story.pdir)
    r = TestClient(server.app).get(f"/api/stories/{story.id}/animation")
    assert r.status_code == 200 and r.json()["parts"][0]["warnings"] == 2


# ------------------------------------------------------------------------------------------ the picture, measured

def test_animating_measures_the_picture(story, composer_calls, snaps, book):
    sa.run_animation(raw_of(story), {"compose_workers": 12}, None, None, lambda s: None)
    assert snaps.times == [[0.0, 1.0, 2.0, 3.0, 4.0, 5.0]]          # one frame a second of the 6 s part
    m = json.loads((story.pdir / "picture.json").read_text())
    assert (m["seconds"], m["big_changes"], m["longest_still_s"]) == (6, 3, 1)
    assert not (story.pdir / "picture_frames").exists()            # the frames are only needed to measure
    checks = {c.id: c for c in sa.animation_view(story.id).parts[0].checks}
    assert {"study-N07", "study-N08", "study-N09"} <= set(checks)
    assert checks["study-N08"].status == "pass" and "measured on the animation" in checks["study-N08"].detail


def test_a_measure_of_an_older_animation_is_not_shown(story, composer_calls, book):
    sa.run_animation(raw_of(story), {"compose_workers": 12}, None, None, lambda s: None)
    index = story.pdir / "composition" / "index.html"
    st = index.stat()
    import os
    os.utime(index, (st.st_atime, st.st_mtime + 5))                # re-animated since it was measured
    ids = {c.id for c in sa.animation_view(story.id).parts[0].checks}
    assert "study-N07" not in ids and "study-N09" in ids


def test_a_failed_measure_never_fails_the_animation(story, composer_calls, snaps, book):
    snaps.fail = "no browser"
    sa.run_animation(raw_of(story), {"compose_workers": 12}, None, None, lambda s: None)
    assert (story.pdir / "composition" / "index.html").is_file() and not (story.pdir / "picture.json").exists()
    assert "study-N07" not in {c.id for c in sa.animation_view(story.id).parts[0].checks}


def test_a_part_on_a_fallback_shows_as_a_warning():
    comp = {"part_warnings": [{"part": "shot p1s8_f1", "fallback": "played plain",
                               "reason": "k lookup '.p1s8f1-warm' finds nothing", "rejected": "x.json"}, {"bad": 1}]}
    checks = sa.fallback_checks(comp)
    assert [(c.id, c.status) for c in checks] == [("compose.fallback.shot.p1s8_f1", "warn")]
    assert checks[0].title == "Shot p1s8_f1 played plain" and "p1s8f1-warm" in checks[0].detail
    assert sa.fallback_checks({}) == []


def test_a_mended_shot_shows_as_a_quiet_note_not_a_warning():
    comp = {"part_warnings": [{"part": "shot p1s4_a", "fallback": "mended", "rejected": None,
                               "reason": "Shot p1s4_a: added the missing element .p1s4a-cone (it was styled but never drawn)"}]}
    checks = sa.fallback_checks(comp)
    assert [(c.id, c.status, c.title) for c in checks] == [
        ("compose.mended.shot.p1s4_a", "pass", "Shot p1s4_a mended")]
    assert ".p1s4a-cone" in checks[0].detail


import subprocess  # noqa: E402

_POPEN = subprocess.Popen       # the stories fixture stands in for Popen (task workers); ffmpeg needs the real one


def test_animating_in_halves_measures_the_picture_from_the_video(story, snaps, book, monkeypatch):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    monkeypatch.setattr(subprocess, "Popen", _POPEN)
    calls = []

    def write_shots(j, cfg):
        calls.append("write")

    def assemble_and_check(j, cfg, video=None):
        calls.append(("page", video.name if video else None))
        animate(j.dir)
        # a 6 s video whose picture changes like the snapshot fake's grey levels, one level a second
        src = "+".join(f"between(T\\,{i}\\,{i + 0.999})*{v}" for i, v in enumerate([10, 10, 200, 60, 60, 140]))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=90x160:r=30:d=6",
                        "-vf", f"geq=lum='{src}':cb=128:cr=128", "-pix_fmt", "yuv420p", str(video)], check=True)
        return {"video": video}

    monkeypatch.setattr(pipeline, "stage_module", lambda job, name: SimpleNamespace(
        write_shots=write_shots, assemble_and_check=assemble_and_check, run=None, OUTPUTS=OUTS.get(name, [])))
    sa.run_animation(raw_of(story), {"compose_workers": 12, "fps": 30}, None, None, lambda s: None)
    assert calls == ["write", ("page", f"{story.id}-p1.mp4")]
    assert snaps.times == []                                        # the page was never snapshotted
    m = json.loads((story.pdir / "picture.json").read_text())
    assert (m["seconds"], m["big_changes"], m["longest_still_s"]) == (6, 3, 1)
