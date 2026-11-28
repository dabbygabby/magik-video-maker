"""Studio voices and sound steps: views, voice choices, Voice Design, voicing, sound planning and mixing (no network)."""
from __future__ import annotations

import base64
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import BIBLE, env, new_story  # noqa: F401 - env is a fixture

from reelgen import job as jobmod
from reelgen import sound, voice
from reelgen.llm import LLM
from reelgen.stages import series_part
from reelgen.studio import library, server, stories, story_audio, tasks, voices

CFG = {"narrator_voice_id": "BUNTY", "model_default": "m"}


def ln(text, beat="", speaker="narrator", deva="हिंदी"):
    return {"speaker": speaker, "hinglish": text, "devanagari": deva, "delivery": "calm", "picture": f"pic {text}",
            "beat": beat}


def script() -> dict:
    s1 = {"id": "p1s1", "place": "shop", "characters": ["ravi"], "ambience": "night crickets",
          "sfx": [{"line": 0, "sound": "door creak"}, {"line": 1, "sound": "whispering voice"}],
          "lines": [ln("hook", "hook"), ln("lekin phir", "turn"), ln("reveal", "reveal"),
                    ln("kya", speaker="ravi", deva="क्या हुआ भाई"), ln("fir", speaker="ravi", deva="फिर")]}
    s2 = {"id": "p2s1", "place": "home", "characters": [], "ambience": "", "sfx": [],
          "lines": [ln("two", "hook"), ln("isliye", "turn")]}
    return {"title": "The Coin", "logline": "l", "source": {}, "parts": [
        {"part": 1, "title": "One", "hook": "h", "scenes": [s1]},
        {"part": 2, "title": "Two", "hook": "h", "scenes": [s2]}]}


@pytest.fixture()
def story(env, monkeypatch):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    monkeypatch.setattr(series_part, "WORK", work)
    monkeypatch.setattr(story_audio, "load_config", lambda: CFG)
    s = new_story()
    folder = work / s.id
    folder.mkdir(exist_ok=True)
    (folder / "script.json").write_text(json.dumps(script()))
    bdir = work / f"{s.id}-design"
    bdir.mkdir()
    bible = {**BIBLE, "characters": [{**BIBLE["characters"][0], "age": "40", "role": "shopkeeper",
                                      "personality": "Kind and tired."}]}
    (bdir / "bible.json").write_text(json.dumps(bible))
    raw = stories.load_raw(s.id)
    raw["bible"] = stories.rel_path(bdir / "bible.json")
    stories.save_raw(raw)
    return SimpleNamespace(id=s.id, dir=folder, work=work)


def lib_voice(item_id: str, vid: str, name: str | None = None):
    return library.write_studio_item("voices", {
        "id": item_id, "name": name or item_id, "look": None, "summary": "", "tags": [], "preview": None,
        "audio": f"/files/library/voices/{item_id}/sample.mp3", "gallery": [], "palette": [],
        "facts": [{"label": voices.ID_LABEL, "value": vid}], "origin": "studio"})


def ran(story, status: str = "review") -> None:
    stories.set_step(story.id, "voices", status)


@pytest.fixture()
def fake_voice(monkeypatch):
    calls = []

    def synth(job, cfg, part):
        calls.append({"job": job.id, "part": part})
        flat = voice.flatten_lines(part)
        rows = [{"scene": x["scene"], "i": x["i"], "speaker": x["speaker"], "delivery": x["delivery"],
                 "hinglish": x["hinglish"], "start": 2.0 * k, "end": 2.0 * k + 1.5} for k, x in enumerate(flat)]
        job.write_json("lines.json", rows)
        job.path("audio_voice.wav").write_bytes(b"RIFF")
        return {}

    monkeypatch.setattr(voice, "synthesize_part", synth)
    return calls


def voiced(story, fake_voice) -> None:
    ran(story, "not_started")
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, None, lambda s: None)


# ------------------------------------------------------------------------------------------------- voices view


def test_voices_view_characters_description_and_narrator_fallback(story):
    lib_voice("bunty", "BUNTY", "Bunty")
    v = story_audio.voices_view(story.id)
    assert [(c.id, c.lines, c.name, c.role) for c in v.characters] == [("ravi", 2, "Ravi", "shopkeeper")]
    d = v.characters[0].suggested_description
    assert "accent" not in d.lower() and "Ravi, about 40" in d and len(d) <= 600
    assert v.characters[0].voice is None and v.characters[0].design is None
    assert (v.narrator.library_id, v.narrator.voice_id, v.narrator.name) == ("bunty", "BUNTY", "Bunty")
    assert [r.library_id for r in v.library] == ["bunty"]
    assert [p.part for p in v.parts] == [1, 2] and v.parts[0].audio is None and v.parts[0].duration is None
    assert [ln_.speaker for ln_ in v.parts[0].scenes[0].lines][:2] == ["narrator", "narrator"]


def test_voices_view_narrator_without_library_and_missing_script(story, env):
    v = story_audio.voices_view(story.id)
    assert (v.narrator.library_id, v.narrator.voice_id, v.narrator.name) == ("", "BUNTY", "Narrator")
    (story.dir / "script.json").unlink()
    with pytest.raises(KeyError, match="Write the script first"):
        story_audio.voices_view(story.id)


def test_voices_view_voiced_part(story, fake_voice):
    voiced(story, fake_voice)
    v = story_audio.voices_view(story.id)
    p1 = v.parts[0]
    assert p1.audio and p1.audio.startswith(f"/files/work/{story.id}-p1/audio_voice.wav?v=")
    assert p1.duration == pytest.approx(9.5)
    sc = p1.scenes[0]
    assert (sc.start, sc.end) == (0.0, pytest.approx(9.5)) and len(sc.lines) == 5 and sc.takes == 0


# --------------------------------------------------------------------------------------------- voice choices


def test_set_character_voice_marks_stale_once_voiced(story):
    lib_voice("v1", "EL1")
    assert story_audio.set_character_voice(story.id, "ravi", "v1").characters[0].voice.voice_id == "EL1"
    assert stories.load_raw(story.id)["steps"]["voices"]["status"] == "not_started"
    ran(story)
    stories.set_step(story.id, "sound", "approved")
    story_audio.set_character_voice(story.id, "ravi", None)
    steps = stories.load_raw(story.id)["steps"]
    assert steps["voices"]["status"] == "stale" and steps["sound"]["status"] == "stale"


def test_set_voice_validation_and_conflict(story):
    with pytest.raises(KeyError):
        story_audio.set_character_voice(story.id, "ghost", None)
    with pytest.raises(ValueError):
        story_audio.set_character_voice(story.id, "ravi", "nope")
    library.write_studio_item("voices", {"id": "noid", "name": "n", "look": None, "summary": "", "tags": [],
                                         "preview": None, "audio": None, "gallery": [], "palette": [], "facts": [],
                                         "origin": "studio"})
    with pytest.raises(ValueError):
        story_audio.set_narrator(story.id, "noid")
    lib_voice("v1", "EL1")
    assert story_audio.set_narrator(story.id, "v1").narrator.voice_id == "EL1"
    stories.set_step(story.id, "sound", "running")
    with pytest.raises(stories.Conflict):
        story_audio.set_narrator(story.id, "v1")


# ------------------------------------------------------------------------------------------------ voice design


def fake_eleven(monkeypatch, calls):
    def post(path, body, attempts=4):
        calls.append((path, body))
        if path.endswith("/design"):
            return {"previews": [{"generated_voice_id": f"g{k}", "media_type": "audio/mpeg", "duration_secs": 3,
                                  "audio_base_64": base64.b64encode(b"mp3" + bytes([k])).decode()} for k in range(3)]}
        return {"voice_id": "NEWVOICE"}

    monkeypatch.setattr(story_audio, "_eleven_post", post)


def test_design_voice_saves_previews(story, monkeypatch):
    calls: list = []
    fake_eleven(monkeypatch, calls)
    with pytest.raises(ValueError):
        story_audio.start_design(story.id, "ravi", "  ")
    with pytest.raises(KeyError):
        story_audio.start_design(story.id, "ghost", "x")
    t = story_audio.start_design(story.id, "ravi", "warm old man")
    raw = tasks.read_raw(t.id)
    assert raw["action"] == "design_voice" and raw["params"]["character"] == "ravi"
    shown: list = []
    out = story_audio.design_voice(raw, {}, shown.append)
    assert out == {"kind": "story", "id": story.id, "step": "voices"} and shown == ["Designing a voice for Ravi"]
    path, body = calls[0]
    assert path.endswith("/text-to-voice/design") and body["voice_description"] == "warm old man"
    assert body["model_id"] == "eleven_ttv_v3" and 100 <= len(body["text"]) <= 1000 and "क्या हुआ भाई" in body["text"]
    state = json.loads((story.dir / "voices.json").read_text())
    assert [p["generated_voice_id"] for p in state["designs"]["ravi"]["previews"]] == ["g0", "g1", "g2"]
    assert (story.dir / "voice_design" / "ravi" / "g1.mp3").read_bytes() == b"mp3\x01"
    d = story_audio.voices_view(story.id).characters[0].design
    assert d.description == "warm old man" and d.previews[2].audio.startswith(
        f"/files/work/{story.id}/voice_design/ravi/g2.mp3?v=")


def test_keep_voice_creates_library_item_and_assigns(story, monkeypatch):
    calls: list = []
    fake_eleven(monkeypatch, calls)
    story_audio.design_voice(tasks.read_raw(story_audio.start_design(story.id, "ravi", "warm").id), {}, lambda s: None)
    ran(story)
    with pytest.raises(ValueError):
        story_audio.keep_voice(story.id, "ravi", "bogus")
    v = story_audio.keep_voice(story.id, "ravi", "g1")
    path, body = calls[-1]
    assert path == "/v1/text-to-voice" and body["generated_voice_id"] == "g1" and body["voice_name"] == "Ravi (My Coin)"
    assert body["labels"] == {"story": story.id, "character": "ravi"}
    ch = v.characters[0]
    assert ch.voice and ch.voice.voice_id == "NEWVOICE" and ch.voice.name == "Ravi (My Coin)" and ch.design is None
    item = library.get_item("voices", ch.voice.library_id)
    assert voices.elevenlabs_id(item) == "NEWVOICE" and item.tags == ["designed"]
    assert {f.label: f.value for f in item.facts}["Made with"] == "ElevenLabs Voice Design"
    assert (library.LIB / "voices" / item.id / "sample.mp3").read_bytes() == b"mp3\x01"
    assert stories.load_raw(story.id)["steps"]["voices"]["status"] == "stale"


# ------------------------------------------------------------------------------------------------- voices step


def test_run_voices_writes_script_and_voices_every_part(story, fake_voice):
    lib_voice("nar", "NARR")
    lib_voice("rv", "RAVI")
    state = {"narrator": "nar", "characters": {"ravi": "rv"}, "designs": {}, "scenes": {}}
    (story.dir / "voices.json").write_text(json.dumps(state))
    steps: list = []
    # stale mix files and a plan from an earlier run
    old = story.work / f"{story.id}-p1"
    old.mkdir()
    for f in story_audio.MIX_FILES:
        (old / f).write_text("x")
    (story.dir / "sound_plan.json").write_text(json.dumps({"music": None, "hits": {}, "parts": {}, "mix_stale": False}))
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, None, steps.append)
    sc = json.loads((story.dir / "script.json").read_text())
    assert sc["voice_id"] == "NARR" and sc["voices"] == {"ravi": "RAVI"}
    assert "voice_note" not in sc["parts"][0]["scenes"][0]
    assert [c["job"] for c in fake_voice] == [f"{story.id}-p1", f"{story.id}-p2"]
    assert fake_voice[0]["part"]["voice_id"] == "NARR" and fake_voice[0]["part"]["voices"] == {"ravi": "RAVI"}
    job = jobmod.Job.load(f"{story.id}-p1")
    assert job.extra == {"story": story.id, "part": 1, "scenes": None} and job.bible == stories.load_raw(story.id)["bible"]
    assert steps == ["Voicing part 1", "Voicing part 2"]
    for f in story_audio.MIX_FILES:
        assert not (old / f).exists()
    assert json.loads((story.dir / "sound_plan.json").read_text())["mix_stale"] is True


def test_run_voices_scene_item_bumps_take_and_voices_one_part(story, fake_voice):
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    fake_voice.clear()
    item = {"kind": "scene", "part": 2, "id": "p2s1"}
    story_audio.run_voices(stories.load_raw(story.id), CFG, "slower, sad", item, lambda s: None)
    assert [c["job"] for c in fake_voice] == [f"{story.id}-p2"]
    scene = fake_voice[0]["part"]["scenes"][0]
    assert scene["voice_note"] == "slower, sad" and scene["voice_take"] == 1
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, item, lambda s: None)
    state = json.loads((story.dir / "voices.json").read_text())
    assert state["scenes"]["2:p2s1"] == {"note": None, "take": 2}
    sc = json.loads((story.dir / "script.json").read_text())
    assert "voice_note" not in sc["parts"][1]["scenes"][0] and sc["parts"][1]["scenes"][0]["voice_take"] == 2
    assert "voice_take" not in sc["parts"][0]["scenes"][0]
    with pytest.raises(KeyError):
        story_audio.run_voices(stories.load_raw(story.id), CFG, None, {"kind": "scene", "part": 9, "id": "x"}, lambda s: None)
    with pytest.raises(KeyError):
        story_audio.run_voices(stories.load_raw(story.id), CFG, None, {"kind": "scene", "part": 1, "id": "zz"}, lambda s: None)


def test_run_voices_note_without_item_hits_every_scene(story, fake_voice):
    story_audio.run_voices(stories.load_raw(story.id), CFG, "warmer", None, lambda s: None)
    assert len(fake_voice) == 2
    v = story_audio.voices_view(story.id)
    assert all(s.note == "warmer" and s.takes == 1 for p in v.parts for s in p.scenes)


def test_mix_item_is_not_valid_for_voices(story):
    ran(story)
    with pytest.raises(ValueError):
        stories.run_step(story.id, "voices", None, {"kind": "mix"})


# -------------------------------------------------------------------------------------------------- sound step


class SoundFakes:
    def __init__(self):
        self.mixed: dict[str, list] = {}
        self.downloads: list = []
        self.asks: list = []
        self.next_id = 100
        self.ids: dict = {}


@pytest.fixture()
def sfx(story, fake_voice, monkeypatch):
    f = SoundFakes()
    voiced(story, fake_voice)
    stories.set_step(story.id, "voices", "approved")

    def cands(variants, lo, hi, used, limit=12, **kw):
        key = tuple(variants)
        if key not in f.ids:
            f.ids[key] = f.next_id
            f.next_id += 10
        base = f.ids[key]
        return [{"id": base + k, "name": f"snd{base + k}", "username": "u", "license": "Attribution", "duration": 3.0,
                 "previews": {"preview-hq-mp3": f"https://x/{base + k}.mp3"}, "_query": variants[0]} for k in range(5)]

    def judge(cfg, job_like, needs):
        assert job_like.llm_dir == story.dir / "llm"
        f.needs = needs
        return {n["key"]: (None if n["key"] == "hit:impact" else n["cands"][2]) for n in needs}

    def ask(self, name, variables, **kw):
        f.asks.append((name, variables, kw))
        kw["validate"](plan_answer())
        return plan_answer()

    def download(url, dest):
        f.downloads.append(url)
        dest.write_bytes(b"mp3")

    def mix(job, cfg, part, lines, sounds):
        f.mixed[job.id] = sounds
        job.path("audio.wav").write_bytes(b"RIFF")
        return job.path("audio.wav")

    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(sound, "candidates_for", cands)
    monkeypatch.setattr(sound, "judge", judge)
    monkeypatch.setattr(sound, "_download", download)
    monkeypatch.setattr(sound, "mix", mix)
    return f


def plan_answer() -> dict:
    return {"hits": [{"key": "p1:p1s1:1", "type": "whoosh"}, {"key": "p1:p1s1:2", "type": "impact"},
                     {"key": "p2:p2s1:1", "type": "whoosh"}],
            "music": {"queries": ["tense ambient loop", "dark drone loop", "suspense synth background"], "why": "w"}}


def storyboard_first(story) -> jobmod.Job:
    """Part 1 planned before the voice: estimated timing and a two-shot plan cut at the first line's end."""
    from reelgen.studio import story_storyboard
    job = story_audio._job_for(story.id, 1, None)
    series_part.run(job, CFG)
    story_storyboard.write_estimated_timing(job, CFG)
    est = job.read_json("lines.json")
    dur = job.read_json("envelope.json")["duration"]
    job.write_json("plan.json", {"duration": dur, "shots": [
        {"id": "a", "start": 0.0, "end": est[0]["end"], "characters": [], "props": []},
        {"id": "b", "start": est[0]["end"], "end": dur, "characters": [], "props": [{"id": "x", "enter_t": est[1]["start"]}]}],
        "captions": []})
    return job


def test_estimated_timing_is_not_a_voice(story, fake_voice):
    storyboard_first(story)
    p1 = story_audio.voices_view(story.id).parts[0]
    assert p1.audio is None and p1.duration is None and all(ln.end == 0 for ln in p1.scenes[0].lines)
    with pytest.raises(ValueError, match="Voice the story first"):
        story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)


def test_voicing_re_times_the_storyboard(story, monkeypatch):
    job = storyboard_first(story)

    def synth(job, cfg, part):
        flat = voice.flatten_lines(part)
        rows = [{"scene": x["scene"], "i": x["i"], "speaker": x["speaker"], "delivery": x["delivery"],
                 "hinglish": x["hinglish"], "start": 2.0 * k, "end": 2.0 * k + 1.5} for k, x in enumerate(flat)]
        job.write_json("lines.json", rows)
        job.write_json("words.json", {"words": [{"w": r["hinglish"], "start": r["start"], "end": r["end"]} for r in rows]})
        job.write_json("envelope.json", {"duration": rows[-1]["end"] + 0.5, "method": "voice-only (series mode)"})
        job.path("audio_voice.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(voice, "synthesize_part", synth)
    steps: list = []
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, {"kind": "scene", "part": 1, "id": "p1s1"},
                           steps.append)
    assert "Storyboard of part 1 re-timed to the voice" in steps
    plan = job.read_json("plan.json")
    a, b = plan["shots"]
    assert (a["end"], b["start"], b["end"]) == (1.5, 1.5, 10.0)     # cut where line 0 now ends, to the new length
    assert b["props"][0]["enter_t"] == 2.0                           # entered with line 1
    assert plan["duration"] == 10.0 and [c["text"] for c in plan["captions"]][0] == "hook"
    assert story_audio.voice_matches(job)


def test_run_sound_requires_voiced_story(story, fake_voice):
    with pytest.raises(ValueError, match="Voice the story first"):
        story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)


def test_plan_validator_rejects_bad_plans():
    check = story_audio._plan_validator(["a", "b"])
    check({"hits": [{"key": "a", "type": "pop"}, {"key": "b", "type": "pop"}], "music": {"queries": ["1", "2", "3"], "why": ""}})
    with pytest.raises(ValueError) as e:
        check({"hits": [{"key": "a", "type": "pop"}, {"key": "a", "type": "pop"}, {"key": "z", "type": "pop"}],
               "music": {"queries": ["1"], "why": ""}})
    assert "'b'" in str(e.value) and "'a'" in str(e.value) and "'z'" in str(e.value) and "exactly 3" in str(e.value)


def test_run_sound_plans_picks_and_mixes(story, sfx):
    steps: list = []
    story_audio.run_sound(stories.load_raw(story.id), CFG, "keep it quiet", None, steps.append)
    assert steps[0] == "Planning the hits and music" and steps[1] == "Finding sounds on Freesound"
    assert steps[2:] == ["Mixing 2 parts"]
    name, variables, kw = sfx.asks[0]
    assert name == "studio_sound_plan" and kw["note"] == "keep it quiet" and kw["effort"] == "low"
    assert variables["genre"] == "drama" and variables["mood"] == "warm"
    assert variables["lines"].splitlines()[0].startswith("p1:p1s1:1 · turn · lekin phir — pic lekin phir")
    assert "- whoosh:" in variables["types"]

    plan = json.loads((story.dir / "sound_plan.json").read_text())
    assert plan["mix_stale"] is False and list(plan["hits"]) == ["whoosh", "impact"]
    music = plan["music"]
    assert music["id"] == "music" and music["role"] == "music" and len(music["candidates"]) == 3
    assert music["chosen"] == music["candidates"][0]["freesound_id"]
    assert music["candidates"][0]["license"] == "CC BY" and music["candidates"][0]["license_url"] == "Attribution"
    assert plan["hits"]["impact"]["chosen"] is None and len(plan["hits"]["impact"]["candidates"]) == 3
    p1 = plan["parts"]["1"]
    assert [s["id"] for s in p1["slots"]] == ["p1:p1s1:amb", "p1:p1s1:fx0"]   # the voice-like sfx is skipped
    amb = next(n for n in sfx.needs if n["key"] == "p1:p1s1:amb")
    assert amb["min"] == 9.5 and p1["slots"][1]["label"] == "Door creak" and p1["slots"][1]["line"] == 0
    assert p1["hits"] == [{"scene": "p1s1", "line": 1, "type": "whoosh", "beat": "turn"},
                          {"scene": "p1s1", "line": 2, "type": "impact", "beat": "reveal"}]
    assert plan["parts"]["2"]["slots"] == []

    s1 = sfx.mixed[f"{story.id}-p1"]
    assert s1[0]["role"] == "music" and (s1[0]["start"], s1[0]["gain_db"]) == (0.0, sound.MUSIC_DB)
    assert s1[0]["end"] == pytest.approx(9.5 + 0.6) and s1[0]["freesound_id"] == music["chosen"]
    amb_s = next(s for s in s1 if s["role"] == "ambience")
    assert (amb_s["scene"], amb_s["start"], amb_s["end"], amb_s["gain_db"]) == ("p1s1", 0.0, 9.5, sound.AMBIENCE_DB)
    fx = next(s for s in s1 if s["role"] == "sfx" and s["line"] == 0)
    assert fx["start"] == 0.0 and fx["gain_db"] == sound.SFX_DB
    hits = [s for s in s1 if s["role"] == "sfx" and s["line"] != 0]
    assert [(h["line"], h["start"]) for h in hits] == [(1, pytest.approx(1.92))]   # impact has no sound
    assert min(3.0, 1.2) == pytest.approx(round(hits[0]["end"] - hits[0]["start"], 3))
    s2 = sfx.mixed[f"{story.id}-p2"]
    assert [s["role"] for s in s2] == ["music", "sfx"] and s2[1]["start"] == pytest.approx(0.0 + 2.0 - 0.08)
    job = jobmod.Job.load(f"{story.id}-p1")
    assert json.loads(job.path("sound_misses.json").read_text()) == [] and job.path("credits.txt").exists()
    assert job.path("audio.wav").exists()


def test_reveal_hit_gets_extra_gain(story, sfx):
    sfx_pick = sfx
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    plan = json.loads((story.dir / "sound_plan.json").read_text())
    imp = plan["hits"]["impact"]
    story_audio.choose_sound(story.id, "hit:impact", imp["candidates"][1]["freesound_id"])
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, {"kind": "mix"}, lambda s: None)
    s1 = sfx_pick.mixed[f"{story.id}-p1"]
    rev = [s for s in s1 if s["line"] == 2]
    assert len(rev) == 1 and rev[0]["start"] == pytest.approx(4.0 - 0.08) and rev[0]["gain_db"] == sound.SFX_DB + 2


def test_choose_sound_and_sound_view(story, sfx):
    with pytest.raises(KeyError):
        story_audio.choose_sound(story.id, "music", None)   # no plan yet
    v0 = story_audio.sound_view(story.id)
    assert v0.planned is False and [p.part for p in v0.parts] == [1, 2] and v0.music is None
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    stories.set_step(story.id, "sound", "approved")
    v = story_audio.sound_view(story.id)
    assert v.planned and v.music.id == "music" and [h.id for h in v.hits] == ["hit:whoosh", "hit:impact"]
    assert v.parts[0].audio.startswith(f"/files/work/{story.id}-p1/audio.wav?v=")
    assert [h.text for h in v.parts[0].hits] == ["lekin phir", "reveal"] and v.mix_stale is False
    with pytest.raises(KeyError):
        story_audio.choose_sound(story.id, "nope", None)
    with pytest.raises(ValueError):
        story_audio.choose_sound(story.id, "music", 999999)
    other = v.music.candidates[1].freesound_id
    v = story_audio.choose_sound(story.id, "music", other)
    assert v.music.chosen == other and v.mix_stale is True
    assert stories.load_raw(story.id)["steps"]["sound"]["status"] == "review"
    assert story_audio.choose_sound(story.id, "p1:p1s1:amb", None).parts[0].slots[0].chosen is None
    stories.set_step(story.id, "sound", "running")
    with pytest.raises(stories.Conflict):
        story_audio.choose_sound(story.id, "music", other)


def test_mix_item_remixes_with_current_picks(story, sfx):
    with pytest.raises(ValueError, match="Run Sound first"):
        story_audio.run_sound(stories.load_raw(story.id), CFG, None, {"kind": "mix"}, lambda s: None)
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    story_audio.choose_sound(story.id, "music", None)
    assert story_audio.sound_view(story.id).mix_stale is True
    sfx.mixed.clear()
    calls = len(sfx.asks)
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, {"kind": "mix"}, lambda s: None)
    assert len(sfx.asks) == calls and all(s["role"] != "music" for ss in sfx.mixed.values() for s in ss)
    assert story_audio.sound_view(story.id).mix_stale is False


def test_voicing_again_marks_plan_stale_and_removes_mix(story, sfx):
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    assert (story.work / f"{story.id}-p1" / "audio.wav").exists()
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, {"kind": "scene", "part": 1, "id": "p1s1"}, lambda s: None)
    assert not (story.work / f"{story.id}-p1" / "audio.wav").exists()
    assert story_audio.sound_view(story.id).mix_stale is True


# ------------------------------------------------------------------------------------------------------ routes


def test_routes(story, monkeypatch):
    client = TestClient(server.app)
    lib_voice("v1", "EL1")
    r = client.get(f"/api/stories/{story.id}/voices")
    assert r.status_code == 200 and r.json()["characters"][0]["id"] == "ravi"
    assert client.put(f"/api/stories/{story.id}/voices/narrator", json={"library_id": "v1"}).json()["narrator"]["voice_id"] == "EL1"
    r = client.put(f"/api/stories/{story.id}/voices/characters/ravi", json={"library_id": "v1"})
    assert r.json()["characters"][0]["voice"]["library_id"] == "v1"
    assert client.put(f"/api/stories/{story.id}/voices/characters/ghost", json={"library_id": None}).status_code == 404
    assert client.put(f"/api/stories/{story.id}/voices/characters/ravi", json={"library_id": "zzz"}).status_code == 400
    r = client.post(f"/api/stories/{story.id}/voices/characters/ravi/design", json={"description": "deep voice"})
    assert r.status_code == 200 and r.json()["action"] == "design_voice"
    assert client.post(f"/api/stories/{story.id}/voices/characters/ravi/keep", json={"generated_voice_id": "x"}).status_code == 400
    r = client.get(f"/api/stories/{story.id}/sound")
    assert r.status_code == 200 and r.json()["planned"] is False
    assert client.put(f"/api/stories/{story.id}/sound/slots/music", json={"freesound_id": None}).status_code == 404


# ------------------------------------------------------------------------- reel study audio measures


@pytest.fixture()
def study_rules(tmp_path, monkeypatch):
    import shutil
    from reelgen import rulebook
    from reelgen.config import ROOT
    f = tmp_path / "rulebook"
    f.mkdir()
    book = json.loads((ROOT / "rules" / "rulebook" / "v3.json").read_text())
    for step, m, p, row in (("voices", "pitch_range_st", "at_least_low", {"low": 4, "high": 8, "median": 6, "n": 9}),
                            ("sound", "sfx_per_10s", "at_least_low", {"low": 2, "high": 5, "median": 3, "n": 9})):
        book["rules"].append({"id": f"study.{m}", "title": m, "status": "active",
                              "check": {"engine": "measure", "step": step, "id": m.upper(), "measure": m,
                                        "unit": "", "pass": p, "row": row}})
    (f / "v3.json").write_text(json.dumps(book))
    monkeypatch.setattr(rulebook, "FOLDER", f)


def test_voices_measure_is_saved_and_shown(story, fake_voice, study_rules, monkeypatch):
    from reelgen import rule_checks
    seen = []

    def fake(wav, words, anatomy, which):
        seen.append((wav.name, which, anatomy))
        return {"pitch_range_st": 6.0, "per_word": [1]}

    monkeypatch.setattr(rule_checks, "measure_audio", fake)
    monkeypatch.setattr(story_audio.Job, "read_json", story_audio.Job.read_json)
    ran(story, "not_started")
    job_dir = story.work / f"{story.id}-p1"
    orig = voice.synthesize_part

    def synth(job, cfg, part):                      # the fake voice, plus a words.json like the real one
        orig(job, cfg, part)
        job.write_json("words.json", {"words": []})
        return {}

    monkeypatch.setattr(voice, "synthesize_part", synth)
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    m = json.loads((job_dir / "voice_measure.json").read_text())
    assert m["pitch_range_st"] == 6.0 and "per_word" not in m and "audio_mtime" in m
    assert seen[0][:2] == ("audio_voice.wav", "voice")
    assert seen[0][2]["read"]["payoff"]["t"] == 4.0       # the reveal line (third line, 2 s apart)
    checks = story_audio.voices_view(story.id).parts[0].checks
    assert [c.id for c in checks] == ["study-PITCH_RANGE_ST"] and checks[0].status == "pass"
    (job_dir / "audio_voice.wav").write_bytes(b"RIFFxx")  # voice changed since: measure is stale, not shown
    import os
    os.utime(job_dir / "audio_voice.wav", (1, 1))
    assert story_audio.voices_view(story.id).parts[0].checks == []


def test_failed_measure_never_fails_voices(story, fake_voice, monkeypatch):
    from reelgen import rule_checks

    def boom(*a, **k):
        raise RuntimeError("no model")

    monkeypatch.setattr(rule_checks, "measure_audio", boom)
    orig = voice.synthesize_part

    def synth(job, cfg, part):
        orig(job, cfg, part)
        job.write_json("words.json", {"words": []})
        return {}

    monkeypatch.setattr(voice, "synthesize_part", synth)
    ran(story, "not_started")
    story_audio.run_voices(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    assert not (story.work / f"{story.id}-p1" / "voice_measure.json").exists()
    assert story_audio.voices_view(story.id).parts[0].checks == []


def test_sound_measure_after_mix(story, sfx, study_rules, monkeypatch):
    from reelgen import rule_checks

    def fake(wav, words, anatomy, which):
        assert (wav.name, which) == ("audio.wav", "sound")
        return {"sfx_per_10s": 1.0}

    monkeypatch.setattr(rule_checks, "measure_audio", fake)
    orig = sound.mix

    def mix(job, cfg, part, lines, sounds):
        job.write_json("words.json", {"words": []})
        return orig(job, cfg, part, lines, sounds)

    monkeypatch.setattr(sound, "mix", mix)
    story_audio.run_sound(stories.load_raw(story.id), CFG, None, None, lambda s: None)
    assert json.loads((story.work / f"{story.id}-p1" / "sound_measure.json").read_text())["sfx_per_10s"] == 1.0
    v = story_audio.sound_view(story.id)
    assert [c.id for c in v.parts[0].checks] == ["study-SFX_PER_10S"] and v.parts[0].checks[0].status == "warn"
