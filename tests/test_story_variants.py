"""Hook variants and MP4 rendering (reelgen.studio.story_variants): voice, plan, mix, compose and render faked."""
from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import composer, job as jobmod, render
from reelgen.stages import s6_compose
from reelgen.job import Job
from reelgen.studio import server, stories, story_animation, story_audio, story_variants as sv


def ln(text, beat=""):
    return {"speaker": "narrator", "hinglish": text, "devanagari": text, "delivery": "", "picture": "", "beat": beat}


MAIN_OPEN = [ln("Main hook line", "hook")]
VARIANTS = [
    {"angle": "claim", "replace_first": 1, "opening": MAIN_OPEN, "hook_text": "MAIN CARD", "why": "w0"},
    {"angle": "pain", "replace_first": 1, "opening": [ln("Pain line one"), ln("Pain line two")], "hook_text": "PAIN CARD",
     "why": "w1"},
    {"angle": "number", "replace_first": 1, "opening": [ln("Number line")], "hook_text": "NUM CARD", "why": "w2"}]
CTA = ln("Send it", "cta")

SCRIPT = {"title": "T", "parts": [{
    "part": 1, "title": "P1", "hook": "Main hook line", "hook_text": "MAIN CARD", "scenes": [
        {"id": "s1", "place": "shop", "sfx": [{"line": 1, "sound": "bell"}],
         "lines": MAIN_OPEN + [ln("Lekin phir kuch hua", "turn"), ln("Aur yeh hua")]},
        {"id": "s2", "place": "shop", "sfx": [], "lines": [ln("Aakhri line"), CTA]}]}]}

MAIN_LINES = [{"scene": "s1", "i": 0, "speaker": "narrator", "delivery": "", "hinglish": "Main hook line", "start": 0.2, "end": 1.8},
              {"scene": "s1", "i": 1, "speaker": "narrator", "delivery": "", "hinglish": "Lekin phir kuch hua", "start": 2.0, "end": 3.5},
              {"scene": "s1", "i": 2, "speaker": "narrator", "delivery": "", "hinglish": "Aur yeh hua", "start": 3.6, "end": 5.0},
              {"scene": "s2", "i": 0, "speaker": "narrator", "delivery": "", "hinglish": "Aakhri line", "start": 5.2, "end": 6.0}]


def shot(sid, a, b):
    return {"id": sid, "start": a, "end": b, "scene": "s1", "setting": "shop", "framing": "wide", "characters": [
        {"id": "ravi", "acting": [{"t": a + 0.1, "do": "nod", "dur": 0.4}], "actions": [], "speaking": []}], "props": []}


PLAN = {"duration": 6.0, "mode": "series", "shots": [shot("a", 0.0, 2.0), shot("b", 2.0, 4.0), shot("c", 4.0, 6.0)],
        "captions": [], "cards": [], "beats": []}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


@pytest.fixture()
def book(env, monkeypatch):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    s = new_story()
    sdir = work / s.id
    sdir.mkdir(exist_ok=True)
    write(sdir / "script.json", SCRIPT)
    hooks = {"parts": [dict(VARIANTS[0], part=1, variants=VARIANTS, main=0, cta=CTA, cta_text="Send it")]}
    write(sdir / "hooks.json", hooks)
    main = work / f"{s.id}-p1"
    main_part = json.loads(json.dumps(SCRIPT["parts"][0]))
    main_part.update(story=s.id, voice_id="v1", voices={})
    write(main / "part.json", main_part)
    write(main / "select.json", {"mode": "series", "hook": "Main hook line", "title": "T"})
    write(main / "lines.json", MAIN_LINES)
    write(main / "words.json", {"duration": 6.0, "words": [{"w": "Main", "start": 0.2, "end": 1.0}]})
    write(main / "envelope.json", {"duration": 6.0, "fps": 30, "frames": 181, "values": []})
    write(main / "plan.json", PLAN)
    write(main / "bible.json", {"characters": [], "story": {"title": "T"}, "style": {"direction": "dark_storybook"}})
    write(main / "compose.json", {"rounds": 0})
    write(main / "creative_r0.json", {"settings": [{"id": "shop", "css": "", "html": ""}], "css": "",
                                      "shots": [{"id": i, "props": "", "fg": "", "fx": "", "js": f"JS-{i}"} for i in "abc"]})
    (main / "composition").mkdir()
    (main / "composition" / "index.html").write_text("<html/>")
    (main / "characters").mkdir()
    (main / "characters" / "ravi.svg").write_text("<svg/>")
    (main / "voice").mkdir()
    (main / "voice" / "take_s1_0-2.mp3").write_bytes(b"main-take")
    (main / "compose_parts").mkdir()
    (main / "compose_parts" / "shot_c.json").write_text("{}")
    (main / "compose_parts" / "_complete").write_text("")
    for f in ("audio.wav", "audio_voice.wav"):
        (main / f).write_bytes(b"w")
    Job(id=main.name, bible="library/bible.json", extra={"story": s.id, "part": 1, "scenes": None}).save()
    old = time.time() - 100
    for f in main.rglob("*"):
        os.utime(f, (old, old))
    return SimpleNamespace(id=s.id, work=work, main=main, sdir=sdir)


@pytest.fixture()
def fakes(book, monkeypatch):
    calls = SimpleNamespace(voice=[], notes=[], mixed=[], composed=[], tweaked=[], asked=[])

    def voice(job, cfg, part):
        calls.voice.append((job.id, part))
        t, lines = 0.2, []
        for sc in part["scenes"]:
            for i, l in enumerate(sc["lines"]):
                lines.append({"scene": sc["id"], "i": i, "speaker": "narrator", "delivery": "", "hinglish": l["hinglish"],
                              "start": round(t, 3), "end": round(t + 1.4, 3)})
                t += 1.6
        dur = round(t + 0.2, 3)
        job.write_json("lines.json", lines)
        job.write_json("words.json", {"duration": dur, "words": [{"w": "x", "start": 0.3, "end": 0.8}]})
        job.write_json("envelope.json", {"duration": dur, "fps": 30, "frames": 10, "values": []})
        job.path("audio_voice.wav").write_bytes(b"new-voice")

    def replan(job, cfg, note):
        calls.notes.append(note)
        plan = job.read_json("plan.json")
        plan["shots"] = [shot("a", 0.0, 1.9), shot("b", 1.9, 3.4), shot("z", 3.4, plan["duration"])]   # "b" collides
        job.write_json("plan.json", plan)

    def mix(job, cfg, plan, pplan):
        calls.mixed.append((job.id, pplan))
        job.path("audio.wav").write_bytes(b"mixed")

    def ask_part(llm, name, variables, schema, cfg, kind, pid, part_problems, cache_dir=None, note=None):
        calls.asked.append((name, pid, note))
        return {"props": "", "fg": "", "fx": "", "js": f"NEW-{pid}", "css": ""}, {"seconds": 0, "attempts": 1}

    def assemble(job, cfg, plan, bible, creative, out_dir, shifts=None):
        calls.composed.append((job.id, {s["id"]: s["js"] for s in creative["shots"]}, shifts))
        write(out_dir / "index.html", "x")
        return out_dir

    monkeypatch.setattr(sv, "DUR_TOL", 10.0)       # the fake voice stretches every shot; the guard has its own test
    monkeypatch.setattr(sv, "_voice", voice)
    monkeypatch.setattr(sv, "_replan", replan)
    monkeypatch.setattr(s6_compose, "_ask_part", ask_part)
    monkeypatch.setattr(composer, "assemble", assemble)
    monkeypatch.setattr(composer, "part_problems", lambda *a, **k: [])
    monkeypatch.setattr(render, "check", lambda cfg, project, timeout=None: {})
    monkeypatch.setattr(sv, "LLM", lambda cfg, d: None)
    monkeypatch.setattr(story_audio, "_mix_job", mix)
    monkeypatch.setattr(story_audio, "measure_audio_file", lambda job, which: None)
    monkeypatch.setattr(story_animation, "measure_picture", lambda job, cfg: calls.tweaked.append(job.id))
    return calls


def make(book, index=1):
    steps = []
    sv.make_variant(book.id, 1, index, {"fps": 30}, steps.append)
    return book.work / f"{book.id}-p1-h{index}", steps


def test_make_variant_part_json_and_voice(book, fakes):
    vdir, steps = make(book)
    part = json.loads((vdir / "part.json").read_text())
    s1 = part["scenes"][0]
    assert [l["hinglish"] for l in s1["lines"]] == ["Pain line one", "Pain line two", "Lekin phir kuch hua", "Aur yeh hua"]
    assert s1["lines"][0]["beat"] == "hook" and s1["lines"][2]["beat"] == "turn"          # the main's later lines
    assert [f["line"] for f in s1["sfx"]] == [2]                                           # sfx followed its line
    assert part["hook_text"] == "PAIN CARD" and part["hook"] == "Pain line one" and part["voice_id"] == "v1"
    assert part["scenes"][1]["lines"][-1]["beat"] == "cta"
    assert fakes.voice[0][0] == f"{book.id}-p1-h1"
    sel = json.loads((vdir / "select.json").read_text())
    assert sel["hook"] == "Pain line one"
    main_part = json.loads((book.main / "part.json").read_text())
    assert main_part["scenes"][0]["lines"][0]["hinglish"] == "Main hook line"             # the main is untouched
    assert steps[-1].startswith("Hook 2")


def test_variant_head_when_hooks_replace_different_line_counts():
    orig = [ln("Original first"), ln("Original second"), ln("Original third")]
    main_v = {"replace_first": 1, "opening": [ln("Main hook")]}
    # the variant keeps the first original line the main replaced: it comes back after the variant's opening
    n, head = sv.variant_head(main_v, {"replace_first": 0, "opening": [ln("Q?")]}, orig)
    assert n == 1 and [x["hinglish"] for x in head] == ["Q?", "Original first"]
    # the variant replaces two lines: the main's part loses its hook and the second original line
    n, head = sv.variant_head(main_v, {"replace_first": 2, "opening": [ln("Big")]}, orig)
    assert n == 2 and [x["hinglish"] for x in head] == ["Big"]
    n, head = sv.variant_head(main_v, {"replace_first": 1, "opening": [ln("A"), ln("B")]}, orig)
    assert n == 1 and [x["hinglish"] for x in head] == ["A", "B"]
    with pytest.raises(jobmod.StageError):
        sv.variant_head(main_v, {"replace_first": 0, "opening": [ln("Q?")]}, None)


def test_make_variant_puts_back_the_line_the_main_replaced(book, fakes):
    hooks = json.loads((book.work / book.id / "hooks.json").read_text())
    hooks["parts"][0]["variants"][2] = dict(VARIANTS[2], replace_first=0)
    write(book.work / book.id / "hooks.json", hooks)
    before = json.loads(json.dumps(SCRIPT))
    before["parts"][0]["scenes"][0]["lines"] = [ln("Before-hooks first line")] + SCRIPT["parts"][0]["scenes"][0]["lines"][1:]
    write(book.work / book.id / "script_before_hooks.json", before)
    vdir, _ = make(book, 2)
    lines = [l["hinglish"] for l in json.loads((vdir / "part.json").read_text())["scenes"][0]["lines"]]
    assert lines == ["Number line", "Before-hooks first line", "Lekin phir kuch hua", "Aur yeh hua"]
    assert "Before-hooks first line" in fakes.notes[0]


def test_replans_only_the_opening_shots(book, fakes):
    vdir, _ = make(book)
    assert len(fakes.notes) == 1 and "PAIN CARD" in fakes.notes[0] and "Pain line one" in fakes.notes[0]
    assert "Re-plan ONLY the shots that cover the opening: a" in fakes.notes[0]
    plan = json.loads((vdir / "plan.json").read_text())
    ids = [s["id"] for s in plan["shots"]]
    assert ids == ["a", "bh1", "b", "c"]                                                   # collision renamed
    for x, y in zip(plan["shots"], plan["shots"][1:]):
        assert x["end"] == y["start"]
    assert plan["shots"][0]["start"] == 0.0 and plan["shots"][-1]["end"] == plan["duration"]
    retimed = json.loads((vdir / "plan_retimed.json").read_text())
    later = {s["id"]: s for s in plan["shots"][2:]}
    for s in retimed["shots"][1:]:                                                         # later shots: the main's, shifted
        assert later[s["id"]]["characters"] == s["characters"] and later[s["id"]]["end"] == s["end"]
    assert retimed["shots"][1]["start"] > PLAN["shots"][1]["start"]                        # shifted later in time
    assert json.loads((book.main / "plan.json").read_text()) == PLAN


def test_mix_follows_the_new_opening_and_compose_reuses_cache(book, fakes):
    write(book.sdir / "sound_plan.json", {"parts": {"1": {
        "slots": [{"role": "sfx", "scene": "s1", "line": 1}, {"role": "sfx", "scene": "s2", "line": 0}],
        "hits": [{"scene": "s1", "line": 0, "type": "turn"}, {"scene": "s1", "line": 1, "type": "turn"}]}}})
    vdir, _ = make(book)
    job_id, pplan = fakes.mixed[0]
    assert job_id == vdir.name
    assert [(s["scene"], s["line"]) for s in pplan["slots"]] == [("s1", 2), ("s2", 0)]
    assert [(h["scene"], h["line"]) for h in pplan["hits"]] == [("s1", 0), ("s1", 2)]
    assert fakes.tweaked == [vdir.name]


def test_no_sound_plan_uses_the_voice_as_audio(book, fakes):
    vdir, _ = make(book)
    assert (vdir / "audio.wav").read_bytes() == b"new-voice" and not fakes.mixed


def test_clone_keeps_the_mains_files_safe(book, fakes):
    vdir, _ = make(book)
    assert os.stat(vdir / "characters" / "ravi.svg").st_ino == os.stat(book.main / "characters" / "ravi.svg").st_ino
    assert os.stat(vdir / "voice" / "take_s1_0-2.mp3").st_ino != os.stat(book.main / "voice" / "take_s1_0-2.mp3").st_ino
    assert (book.main / "audio.wav").read_bytes() == b"w" and (book.main / "voice" / "take_s1_0-2.mp3").read_bytes() == b"main-take"
    assert Job.load(vdir.name).extra["variant"] == 1 and Job.load(vdir.name).bible == "library/bible.json"


def test_status_recorded_and_failure(book, fakes, monkeypatch):
    vdir, _ = make(book)
    st = json.loads((vdir / "variant.json").read_text())
    assert st["status"] == "made" and st["index"] == 1 and st["angle"] == "pain" and st["hook_text"] == "PAIN CARD"
    assert st["made_at"] and st["error"] is None

    def boom(job, cfg, note):
        raise RuntimeError("planner down")
    monkeypatch.setattr(sv, "_replan", boom)
    with pytest.raises(RuntimeError):
        make(book, 2)
    st = json.loads((book.work / f"{book.id}-p1-h2" / "variant.json").read_text())
    assert st["status"] == "failed" and "planner down" in st["error"]


def test_make_variant_refuses_main_and_unanimated(book, fakes):
    with pytest.raises(ValueError):
        sv.make_variant(book.id, 1, 0, {}, lambda s: None)
    with pytest.raises(KeyError):
        sv.make_variant(book.id, 1, 9, {}, lambda s: None)
    (book.main / "composition" / "index.html").unlink()
    with pytest.raises(stories.Conflict):
        sv.make_variant(book.id, 1, 1, {}, lambda s: None)


@pytest.fixture()
def renders(monkeypatch):
    calls = []

    def fake_render(cfg, project, out, quality=None, timeout=None):
        calls.append((project, out))
        out.write_bytes(b"mp4")
        return {"path": out, "seconds": 3.24, "summary": None}
    monkeypatch.setattr(render, "render", fake_render)
    monkeypatch.setattr(render, "verify_output", lambda path, dur, cfg: {"duration": dur})
    return calls


def test_render_main_and_variant(book, fakes, renders):
    out = sv.render_video(book.id, 1, None, {}, lambda s: None)
    assert out == book.main / f"{book.id}-p1.mp4" and out.read_bytes() == b"mp4"
    r = json.loads((book.main / "render.json").read_text())
    assert r["status"] == "done" and r["seconds"] == 3.2 and r["verify"]["duration"] == 6.0
    make(book)
    sv.render_video(book.id, 1, 1, {}, lambda s: None)
    assert renders[1][0] == book.work / f"{book.id}-p1-h1" / "composition"
    view = sv.variants_view(book.id).parts[0]
    assert view.main.render.status == "done" and view.main.render.url.startswith(f"/files/work/{book.id}-p1/{book.id}-p1.mp4?v=")
    v1 = view.variants[0]
    assert v1.render.url.startswith(f"/files/work/{book.id}-p1-h1/{book.id}-p1-h1.mp4?v=")


def test_render_failure_recorded(book, fakes, monkeypatch):
    def bad(*a, **k):
        raise jobmod.StageError("chrome died")
    monkeypatch.setattr(render, "render", bad)
    with pytest.raises(jobmod.StageError):
        sv.render_video(book.id, 1, None, {}, lambda s: None)
    r = sv.variants_view(book.id).parts[0].main.render
    assert r.status == "failed" and "chrome died" in r.error and r.url is None


def test_view_lists_variants_without_the_main(book, fakes):
    p = sv.variants_view(book.id).parts[0]
    assert (p.main.index, p.main.angle, p.main.hook_text, p.main.render) == (0, "claim", "MAIN CARD", None)
    assert [(v.index, v.angle, v.status, v.src) for v in p.variants] == [(1, "pain", "not_made", None), (2, "number", "not_made", None)]
    assert p.variants[0].opening_text == "Pain line one Pain line two" and p.variants[0].why == "w1"
    make(book)
    v = sv.variants_view(book.id).parts[0].variants[0]
    assert v.status == "made" and not v.stale and v.made_at
    assert v.src.startswith(f"/files/work/{book.id}-p1-h1/composition/index.html?v=")
    assert v.audio.startswith(f"/files/work/{book.id}-p1-h1/audio.wav?v=")


def test_main_main_index_follows_hooks(book, fakes):
    hooks = json.loads((book.sdir / "hooks.json").read_text())
    hooks["parts"][0]["main"] = 2
    write(book.sdir / "hooks.json", hooks)
    p = sv.variants_view(book.id).parts[0]
    assert p.main.index == 2 and p.main.hook_text == "NUM CARD" and [v.index for v in p.variants] == [0, 1]


def test_stale_when_the_main_is_redone(book, fakes):
    make(book)
    assert not sv.variants_view(book.id).parts[0].variants[0].stale
    future = time.time() + 50
    os.utime(book.main / "compose.json", (future, future))
    assert sv.variants_view(book.id).parts[0].variants[0].stale
    assert (book.work / f"{book.id}-p1-h1").is_dir()                                       # kept, not deleted


def test_stale_when_the_hook_or_main_changes(book, fakes):
    make(book)
    hooks = json.loads((book.sdir / "hooks.json").read_text())
    hooks["parts"][0]["variants"][1]["hook_text"] = "NEW CARD"
    write(book.sdir / "hooks.json", hooks)
    assert sv.variants_view(book.id).parts[0].variants[0].stale


def test_old_hooks_json_has_no_variants(book, fakes):
    old = {"parts": [{"part": 1, "replace_first": 1, "opening": MAIN_OPEN, "hook_text": "OLD CARD", "cta": CTA}]}
    write(book.sdir / "hooks.json", old)
    p = sv.variants_view(book.id).parts[0]
    assert p.variants == [] and p.main.index == 0 and p.main.hook_text == "OLD CARD"
    (book.sdir / "hooks.json").unlink()
    assert sv.variants_view(book.id).parts[0].variants == []


def test_stuck_making_shows_failed(book, fakes):
    vdir = book.work / f"{book.id}-p1-h1"
    vdir.mkdir()
    write(vdir / "variant.json", {"status": "making"})
    old = time.time() - sv.MAKING_TIMEOUT - 10
    os.utime(vdir / "variant.json", (old, old))
    assert sv.variants_view(book.id).parts[0].variants[0].status == "failed"
    os.utime(vdir / "variant.json", None)
    assert sv.variants_view(book.id).parts[0].variants[0].status == "making"


def test_routes(book, fakes, renders):
    c = TestClient(server.app)
    assert c.get(f"/api/stories/{book.id}/variants").json()["parts"][0]["variants"][0]["status"] == "not_made"
    assert c.post(f"/api/stories/{book.id}/variants/1/0").status_code == 400               # the main
    assert c.post(f"/api/stories/{book.id}/variants/1/9").status_code == 404
    assert c.post(f"/api/stories/{book.id}/variants/7/1").status_code == 404
    t = c.post(f"/api/stories/{book.id}/variants/1/1")
    assert t.status_code == 200 and t.json()["action"] == "story_variant"
    assert c.get(f"/api/stories/{book.id}/variants").json()["parts"][0]["variants"][0]["status"] == "making"
    assert c.post(f"/api/stories/{book.id}/variants/1/1").status_code == 409               # already being made
    assert c.post(f"/api/stories/{book.id}/render", json={"part": 1, "variant": 1}).status_code == 409   # not made yet
    r = c.post(f"/api/stories/{book.id}/render", json={"part": 1, "variant": None})
    assert r.status_code == 200 and r.json()["action"] == "story_render"
    assert c.get(f"/api/stories/{book.id}/variants").json()["parts"][0]["main"]["render"]["status"] == "rendering"
    assert c.post(f"/api/stories/{book.id}/render", json={"part": 1}).status_code == 409   # already rendering
    assert c.post(f"/api/stories/{book.id}/render", json={"part": 4}).status_code == 404


def test_route_409_before_animation(book, fakes):
    (book.main / "composition" / "index.html").unlink()
    c = TestClient(server.app)
    assert c.post(f"/api/stories/{book.id}/variants/1/1").status_code == 409
    assert c.post(f"/api/stories/{book.id}/render", json={"part": 1}).status_code == 409


def test_task_runners(book, fakes, renders):
    cfg = {"model_compose": "m", "fps": 30}
    res = sv.run_variant_task({"params": {"story": book.id, "part": 1, "index": 1}}, cfg, lambda s: None)
    assert res == {"kind": "variant", "id": book.id, "part": 1, "variant": 1}
    res = sv.run_render_task({"params": {"story": book.id, "part": 1, "index": None}}, cfg, lambda s: None)
    assert res == {"kind": "render", "id": book.id, "part": 1, "variant": None}


def test_variant_asks_only_the_opening_shots_and_shifts_the_rest(book, fakes):
    vdir, _ = make(book)
    # the opening shots (a, and the new bh1) are asked once each; b and c are the main's, not asked
    assert sorted(pid for _n, pid, _note in fakes.asked) == ["a", "bh1"]
    assert all(n == "s6_shot" and "PAIN CARD" in note and "Pain line one" in note for n, _p, note in fakes.asked)
    job_id, js, shifts = fakes.composed[-1]
    assert js == {"a": "NEW-a", "bh1": "NEW-bh1", "b": "JS-b", "c": "JS-c"}
    retimed = json.loads((vdir / "plan_retimed.json").read_text())
    plan = json.loads((vdir / "plan.json").read_text())
    start = {s["id"]: s["start"] for s in plan["shots"]}
    assert set(shifts) == {"b", "c"}
    assert shifts["b"] == pytest.approx(start["b"] - 2.0, abs=1e-3) and shifts["c"] == pytest.approx(start["c"] - 4.0, abs=1e-3)
    meta = json.loads((vdir / "compose.json").read_text())
    assert meta["asked"] == ["a", "bh1"] and meta["calls"] == 2 and meta["variant"]
    assert json.loads((vdir / "creative_r0.json").read_text())["shots"][2]["js"] == "JS-b"
    assert json.loads((book.main / "creative_r0.json").read_text())["shots"][0]["js"] == "JS-a"   # the main's is untouched


def test_a_later_shot_whose_length_moved_is_asked_again(book, fakes, monkeypatch):
    monkeypatch.setattr(sv, "DUR_TOL", -1.0)          # nothing counts as unchanged
    make(book)
    assert sorted(pid for _n, pid, _note in fakes.asked) == ["a", "b", "bh1", "c"]


def test_fix_rounds_redo_only_opening_shots(book, fakes, monkeypatch):
    reports = [{"lint": {"findings": [{"code": "x", "severity": "error", "message": "boom", "selector": "#a-cam"}]}}, {}]
    monkeypatch.setattr(render, "check", lambda cfg, project, timeout=None: reports.pop(0))
    redone = []

    def redo(llm, cfg, kit, creative, groups):
        redone.append(sorted(groups))
        return creative, list(groups), []
    from reelgen.stages import s7_qa
    monkeypatch.setattr(s7_qa, "redo_parts", redo)
    vdir, _ = make(book)
    assert redone == [["shot a"]] and json.loads((vdir / "compose.json").read_text())["calls"] == 3


def test_shift_proxy_in_kit_js(tmp_path):
    import shutil
    import subprocess
    from reelgen.config import ROOT
    if not shutil.which("node"):
        pytest.skip("no node")
    script = tmp_path / "t.js"
    script.write_text("""
global.window = {}; global.document = {};
require(%s);
const calls = [];
const tl = new Proxy({}, {get: (t, p) => (...a) => { calls.push([p, ...a]); return tl; }});
const s = window.kit.shiftTl(tl, 1.5);
s.to("x", {a: 1}, 2).from("x", {}, "<").set("x", {}, "+=0.2").fromTo("x", {}, {}, 0.5).call(() => 0, [], 3)
 .add("f", 4).addLabel("l", 5).addPause(6).to("x", {}, undefined);
console.log(JSON.stringify(calls.map(c => [c[0], ...c.slice(1).filter(x => typeof x === "number" || (typeof x === "string" && x !== "x"))])));
""" % json.dumps(str(ROOT / "assets/kit/kit.js")))
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert got == [["to", 3.5], ["from", "<"], ["set", "+=0.2"], ["fromTo", 2.0], ["call", 4.5], ["add", "f", 5.5],
                   ["addLabel", "l", 6.5], ["addPause", 7.5], ["to"]]


def test_an_error_naming_no_shot_goes_to_the_opening_shots(book, fakes, monkeypatch):
    font = {"code": "font_family_without_font_face", "severity": "error", "selector": "[data-composition-id]",
            "message": "Font families used without @font-face declaration: baloo 2."}
    reports = [{"lint": {"findings": [font]}}, {}]
    monkeypatch.setattr(render, "check", lambda cfg, project, timeout=None: reports.pop(0))
    redone = []

    def redo(llm, cfg, kit, creative, groups):
        redone.append({k: v for k, v in groups.items()})
        return creative, list(groups), []
    from reelgen.stages import s7_qa
    monkeypatch.setattr(s7_qa, "redo_parts", redo)
    vdir, _ = make(book)
    meta = json.loads((vdir / "compose.json").read_text())
    assert len(redone) == 1 and sorted(redone[0]) == sorted(f"shot {s}" for s in meta["asked"])
    assert all(any("baloo 2" in line for line in v) for v in redone[0].values())
    assert not set(meta["reused"]) & {k[5:] for k in redone[0]}                     # reused shots are never re-asked


# ---------------------------------------------------------------- one bad opening shot never fails the variant
def test_a_rejected_opening_shot_plays_plain_and_the_variant_is_made(book, fakes, monkeypatch):
    real = s6_compose._ask_part

    def ask_part(llm, name, variables, schema, cfg, kind, pid, part_problems, cache_dir=None, note=None):
        if pid == "a":
            raise s6_compose.PartRejected("bad", {"props": "", "fg": "", "fx": "", "js": "k.el('#gone')"},
                                          ["shot a js: k lookup '#gone' finds nothing: #gone is not in this shot"])
        return real(llm, name, variables, schema, cfg, kind, pid, part_problems, cache_dir, note)
    monkeypatch.setattr(s6_compose, "_ask_part", ask_part)
    vdir, _ = make(book)
    meta = json.loads((vdir / "compose.json").read_text())
    assert [w["part"] for w in meta["part_warnings"]] == ["shot a"]
    assert meta["part_warnings"][0]["fallback"] == "played plain"
    assert any(w["code"] == "part_fallback" for w in meta["warnings"])
    js = {s["id"]: s["js"] for s in json.loads((vdir / "creative_r0.json").read_text())["shots"]}
    assert js["a"] == "" and js["bh1"] == "NEW-bh1" and js["b"] == "JS-b"
    assert json.loads((vdir / "variant.json").read_text())["status"] == "made"


def test_every_opening_call_failing_is_the_model_not_a_shot(book, fakes, monkeypatch):
    def ask_part(*a, **k):
        raise s6_compose.PartRejected("session limit")
    monkeypatch.setattr(s6_compose, "_ask_part", ask_part)
    with pytest.raises(Exception, match="No opening shot could be asked"):
        make(book)


def test_a_failed_fix_keeps_the_shot_and_a_still_blamed_opening_shot_plays_plain(book, fakes, monkeypatch):
    err = {"lint": {"findings": [{"code": "x", "severity": "error", "message": "boom", "selector": "#a-cam"}]}}
    reports = [err, err, err, {}]
    monkeypatch.setattr(render, "check", lambda cfg, project, timeout=None: reports.pop(0))
    redone = []

    def redo(llm, cfg, kit, creative, groups):
        redone.append(sorted(groups))
        return creative, [], [{"part": k, "reason": "no"} for k in groups]       # every fix fails
    from reelgen.stages import s7_qa
    monkeypatch.setattr(s7_qa, "redo_parts", redo)
    vdir, _ = make(book)
    assert redone == [["shot a"], ["shot a"]] and not reports
    meta = json.loads((vdir / "compose.json").read_text())
    assert [w["part"] for w in meta["part_warnings"]] == ["shot a"] and "boom" in meta["part_warnings"][0]["reason"]
    assert fakes.composed[-1][1]["a"] == "" and fakes.composed[-1][1]["b"] == "JS-b"


def test_an_error_in_a_reused_shot_is_not_sent_to_the_opening(book, fakes, monkeypatch):
    err = {"lint": {"findings": [{"code": "x", "severity": "error", "message": "boom", "selector": "#b-cam"}]}}
    monkeypatch.setattr(render, "check", lambda cfg, project, timeout=None: err)
    redone = []

    def redo(llm, cfg, kit, creative, groups):
        redone.append(groups)
        return creative, [], []
    from reelgen.stages import s7_qa
    monkeypatch.setattr(s7_qa, "redo_parts", redo)
    with pytest.raises(Exception, match="still has errors"):
        make(book)
    assert redone == []


def test_render_uses_the_video_made_with_the_animation(book, fakes, renders):
    out = book.main / f"{book.main.name}.mp4"
    out.write_bytes(b"mp4")
    index = book.main / "composition" / "index.html"
    (book.main / "video.json").write_text(json.dumps({"path": out.name, "page_mtime_ns": index.stat().st_mtime_ns,
                                                      "verify": {"duration": 6.0}}))
    sv.render_video(book.id, 1, None, {"fps": 30}, lambda s: None)
    r = json.loads((book.main / "render.json").read_text())
    assert renders == [] and r["status"] == "done" and r["reused_video"] and r["seconds"] == 0.0
    # a page built again since is rendered again
    index.write_text("<html>new</html>")
    st = index.stat()
    os.utime(index, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    sv.render_video(book.id, 1, None, {"fps": 30}, lambda s: None)
    assert len(renders) == 1 and "reused_video" not in json.loads((book.main / "render.json").read_text())
