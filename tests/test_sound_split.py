"""The Sound step in two halves (`prepare_sound`: the script; `mix_sound`: the voice and the cuts), and what makes
each fast: searches started at once, answers and files kept per machine, loudness measured once per file (no network)."""
from __future__ import annotations

import json
import threading
import time

import pytest
from test_studio_audio import CFG, fake_voice, sfx, story, voiced  # noqa: F401 - fixtures
from test_studio_sound_reference import REF, RUN_CFG, rig_for, write_shots
from test_studio_stories import env  # noqa: F401

from reelgen import sound
from reelgen.llm import LLM
from reelgen.studio import stories, story_audio


def raw_of(story):
    return stories.load_raw(story.id)


def plan_of(story) -> dict:
    return json.loads((story.dir / "sound_plan.json").read_text())


def unvoice(story) -> None:
    for n in (1, 2):
        pdir = story.work / f"{story.id}-p{n}"
        (pdir / "audio_voice.wav").unlink(missing_ok=True)
        (pdir / "lines.json").unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------- the two halves


def test_run_sound_is_prepare_then_mix(story, sfx):
    story_audio.run_sound(raw_of(story), CFG, None, None, lambda s: None)
    whole, sounds = plan_of(story), dict(sfx.mixed)
    (story.dir / "sound_plan.json").unlink()
    sfx.mixed.clear()
    story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)
    assert plan_of(story)["mix_stale"] is True and not sfx.mixed       # nothing mixed by the first half
    story_audio.mix_sound(raw_of(story), CFG, lambda s: None)
    assert plan_of(story) == whole and sfx.mixed == sounds


def test_prepare_needs_no_voice_and_leaves_the_story_record_alone(story, sfx):
    unvoice(story)
    before = (story.dir / "story.json").read_bytes()
    plan = story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)
    assert (story.dir / "story.json").read_bytes() == before
    assert plan["hits_on"] == "voice" and plan["mix_stale"] is True and plan_of(story) == plan
    assert list(plan["hits"]) == ["whoosh", "impact"]
    amb = next(n for n in sfx.needs if n["key"] == "p1:p1s1:amb")
    assert amb["min"] == 20.0                          # no line times yet: any length that loops
    assert [s["id"] for s in plan["parts"]["1"]["slots"]] == ["p1:p1s1:amb", "p1:p1s1:fx0"]
    with pytest.raises(ValueError, match="Voice the story first"):
        story_audio.mix_sound(raw_of(story), CFG, lambda s: None)


def test_mix_alone_needs_the_plan(story, sfx):
    with pytest.raises(ValueError, match="Run Sound first"):
        story_audio.mix_sound(raw_of(story), CFG, lambda s: None)


def test_prepare_with_a_reference_before_the_voice_then_mix_places_the_hits(story, sfx, monkeypatch, fake_voice):
    r = rig_for(story, sfx, monkeypatch, REF)
    unvoice(story)
    plan = story_audio.prepare_sound(raw_of(story), RUN_CFG, lambda s: None)
    assert plan["hits_on"] == "script"
    assert {"whoosh", "impact"} <= set(plan["hits"])                 # a cut and the end always have a type to use
    assert not any(h.get("at") in ("cut", "end") for h in plan["parts"]["1"]["hits"])
    keys = [ln.split(" · ")[0] for ln in sfx.asks[0][1]["lines"].splitlines()]
    assert not any(":cut:" in k or k.endswith(":end") for k in keys)       # the plan call saw only the script
    # the voice and the storyboard arrive later
    story_audio.run_voices(raw_of(story), CFG, None, None, lambda s: None)
    write_shots(story)
    story_audio.mix_sound(raw_of(story), RUN_CFG, lambda s: None)
    after = plan_of(story)
    assert after["hits_on"] == "voice" and after["mix_stale"] is False
    hits = after["parts"]["1"]["hits"]
    cuts = [h for h in hits if h.get("at") == "cut"]
    assert cuts and all(h["type"] == "whoosh" for h in cuts)               # a cut: the usual type for a cut
    assert any(h.get("at") == "end" for h in hits)
    planned = [h for h in hits if h.get("scene") == "p1s1" and h.get("line") == 1]
    assert not planned or planned[0]["type"] == "whoosh"                   # the plan call's own choice is kept
    assert r.mix_calls and all(c[0].endswith(("-p1", "-p2")) for c in r.mix_calls)


def test_voiced_story_with_a_reference_plans_on_the_cuts_as_before(story, sfx, monkeypatch):
    rig_for(story, sfx, monkeypatch, REF)
    write_shots(story)
    plan = story_audio.prepare_sound(raw_of(story), RUN_CFG, lambda s: None)
    assert plan["hits_on"] == "voice"
    assert any(h.get("at") == "cut" for h in plan["parts"]["1"]["hits"])


# ------------------------------------------------------------------------------------------- speed


def test_scene_searches_start_before_the_plan_call_ends(story, sfx, monkeypatch):
    started = threading.Event()
    real_cands = sound.candidates_for
    real_ask = LLM.ask

    def cands(variants, lo, hi, used, limit=12, **kw):
        if "night" in variants[0]:
            started.set()
        return real_cands(variants, lo, hi, used, limit, **kw)

    def ask(self, name, variables, **kw):
        assert started.wait(5), "the ambience search had not started when the plan call was made"
        return real_ask(self, name, variables, **kw)

    monkeypatch.setattr(sound, "candidates_for", cands)
    monkeypatch.setattr(LLM, "ask", ask)
    story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)


def test_every_sound_is_downloaded_once_and_in_parallel(story, sfx, monkeypatch):
    live, peak = [0], [0]
    lock = threading.Lock()
    real = sound._download

    def slow(url, dest):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.1)
        real(url, dest)
        with lock:
            live[0] -= 1

    monkeypatch.setattr(sound, "_download", slow)
    story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)
    got = len(sfx.downloads)
    assert got >= 3 and len(set(sfx.downloads)) == got and peak[0] > 1
    story_audio.mix_sound(raw_of(story), CFG, lambda s: None)
    story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)
    assert len(sfx.downloads) == got                   # the mixes and a second plan find them in the cache
    pdir = story.work / f"{story.id}-p1"
    assert all(p.stat().st_size > 0 for p in (pdir / "sound").glob("*.mp3"))


def test_plan_file_writes_do_not_lose_each_other(story, sfx):
    story_audio.prepare_sound(raw_of(story), CFG, lambda s: None)
    story_audio._update_plan(story.id, lambda p: p.update(count=0))

    def bump():
        for _ in range(25):
            story_audio._update_plan(story.id, lambda p: p.update(count=p["count"] + 1))

    threads = [threading.Thread(target=bump) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert plan_of(story)["count"] == 100
    assert story_audio._update_plan("no-such-story-plan", lambda p: None) is None


def test_voice_choice_marks_stale_under_the_story_lock(story, sfx, monkeypatch):
    stories.set_step(story.id, "voices", "approved")
    stories.set_step(story.id, "sound", "approved")
    monkeypatch.setattr(stories, "save_raw", lambda raw: (_ for _ in ()).throw(AssertionError("unlocked save")))
    raw = raw_of(story)
    story_audio._touch(raw)
    assert stories.load_raw(story.id)["steps"]["voices"]["status"] == "stale"
    assert raw["steps"]["sound"]["status"] == "stale"


# ------------------------------------------------------------------------------------------- the machine's cache


def test_a_search_answer_is_kept_and_asked_once(monkeypatch):
    calls = []

    def net(query, filt, page_size=15):
        calls.append(query)
        time.sleep(0.05)
        return [{"id": 1, "name": query}]

    monkeypatch.setattr(sound, "_search_net", net)
    sound.configure({})
    out = []
    threads = [threading.Thread(target=lambda: out.append(sound._search("rain", "f"))) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == ["rain"] and all(o == [{"id": 1, "name": "rain"}] for o in out)
    assert sound._search("rain", "f") == [{"id": 1, "name": "rain"}]
    sound._search("rain", "other filter")
    assert len(calls) == 2
    sound.configure({"freesound_cache_days": 0})        # saved answers off
    sound._search("rain", "f")
    assert len(calls) == 3
    sound.configure({})


def test_an_old_search_answer_is_asked_again(monkeypatch):
    calls = []
    monkeypatch.setattr(sound, "_search_net", lambda q, f, page_size=15: calls.append(q) or [])
    sound.configure({"freesound_cache_days": 1})
    sound._search("wind", "f")
    for p in (sound.cache_root() / "search").glob("*.json"):
        old = time.time() - 3 * 86400
        import os
        os.utime(p, (old, old))
    sound._search("wind", "f")
    assert calls == ["wind", "wind"]
    sound.configure({})


def test_a_file_is_downloaded_once_for_every_story(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(sound, "_download", lambda url, dest: (calls.append(url), dest.write_bytes(b"mp3"))[0])
    a, b = tmp_path / "a" / "7.mp3", tmp_path / "b" / "7.mp3"
    sound.fetch_preview(7, "http://x/7.mp3", a)
    sound.fetch_preview(7, "http://x/7.mp3", b)
    sound.fetch_preview(7, "http://x/7.mp3", b)
    assert calls == ["http://x/7.mp3"] and a.read_bytes() == b.read_bytes() == b"mp3"
    t = threading.Thread
    threads = [t(target=sound.cached_preview, args=(9, "http://x/9.mp3")) for _ in range(5)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    assert calls.count("http://x/9.mp3") == 1


def test_loudness_is_measured_once_per_content(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(sound, "_measure", lambda p: (calls.append(p), (-20.0, -3.0))[1])
    a, b, c = tmp_path / "a.mp3", tmp_path / "b.mp3", tmp_path / "c.mp3"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    c.write_bytes(b"other")
    assert sound.measure(a) == sound.measure(b) == (-20.0, -3.0)
    sound.measure(c)
    sound.measure(a)
    assert len(calls) == 2


def test_cache_dir_can_be_unwritable(monkeypatch, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("x")
    monkeypatch.setenv("REELGEN_SOUND_CACHE", str(blocked / "inside"))     # a path that can't be made
    monkeypatch.setattr(sound, "_search_net", lambda q, f, page_size=15: [{"id": 2}])
    assert sound._search("q", "f") == [{"id": 2}]
    f = tmp_path / "x.mp3"
    f.write_bytes(b"x")
    monkeypatch.setattr(sound, "_measure", lambda p: (-18.0, -2.0))
    assert sound.measure(f) == (-18.0, -2.0)
    monkeypatch.setattr(sound, "_download", lambda url, dest: dest.write_bytes(b"mp3"))
    dest = tmp_path / "s" / "5.mp3"
    sound.fetch_preview(5, "http://x/5.mp3", dest)            # no cache: straight into the story's folder
    assert dest.read_bytes() == b"mp3"
