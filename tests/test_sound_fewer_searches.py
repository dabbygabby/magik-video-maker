"""Fewer Freesound searches for the same sounds: the search order, the shared empty log, the minute window, lazy
alternates, and what a story's family already chose (room tones per place, the bed through a world). No network."""
from __future__ import annotations

import json

import pytest
from test_sound_bed_style import bed, run  # noqa: F401 - run is a fixture
from test_studio_audio import CFG, fake_voice, sfx, story, voiced  # noqa: F401 - fixtures
from test_studio_stories import env  # noqa: F401

from reelgen import sound
from reelgen.studio import sound_family, stories, story_audio

# a small Freesound: a query finds the sounds whose words hold every one of its words (Freesound's own rule)
CORPUS = [{"id": 1, "w": "kitchen pressure cooker hiss"}, {"id": 2, "w": "pressure cooker whistle"},
          {"id": 3, "w": "night crickets field"}, {"id": 4, "w": "crickets"}, {"id": 5, "w": "steel plate clink"},
          {"id": 6, "w": "steel ladle clang metal"}, {"id": 7, "w": "kitchen ambience night"},
          {"id": 8, "w": "door curtain whoosh"}, {"id": 9, "w": "tea slurp"}]
CORPUS += [{"id": 100 + k, "w": f"crickets night loop {k}"} for k in range(20)]


def result(s):
    return {"id": s["id"], "name": s["w"], "license": "http://creativecommons.org/publicdomain/zero/1.0/",
            "duration": 3.0, "previews": {"preview-hq-mp3": f"https://x/{s['id']}.mp3"}}


@pytest.fixture()
def fs(monkeypatch):
    asked: list[str] = []

    def search(q, filt, page_size=15):
        asked.append(q)
        ws = sound._words(q)
        return [result(s) for s in CORPUS if ws <= set(s["w"].split())][:page_size]

    monkeypatch.setattr(sound, "_search", search)
    return asked


def every_variant(variants, lo, hi, limit=12):
    """The old way: every variant in turn until there are enough."""
    seen, out = set(), []
    for q in variants:
        for r in sound.filter_candidates(sound._search(q, sound.search_filter(lo, hi)), lo, hi, None):
            if r["id"] not in seen:
                seen.add(r["id"])
                out.append(r["id"])
                if len(out) >= limit:
                    return out
    return out


DESCS = ["quiet night kitchen: a pressure cooker hissing low, crickets outside the small window",
         "sudden steel ladle clang off-screen", "pressure cooker whistle", "tea slurp",
         "night crickets field, very light wind", "a heavy door curtain whooshing aside", "dead TV static crackle"]


def test_same_candidates_with_fewer_searches(fs):
    old_n = new_n = 0
    for d in DESCS:
        v = sound.query_variants(d)
        fs.clear()
        old = every_variant(v, 0.2, 6.0)
        old_n += len(fs)
        fs.clear()
        new = [r["id"] for r in sound.candidates_for(v, 0.2, 6.0, set())]
        assert new == old, d
        assert fs[0] == v[0]                     # the best variant (the whole description) is searched first
        new_n += len(fs)
    assert new_n <= old_n * 0.8, (new_n, old_n)          # 31 of 40 here


def test_first_variant_that_finds_enough_is_the_only_search(fs):
    v = ["crickets night loop", "crickets night", "crickets"]
    sound.candidates_for(v, 0.2, 6.0, set())
    assert fs == ["crickets night loop"]


def test_the_empty_log_skips_a_query_holding_all_the_words_of_an_empty_one(fs):
    log, stats = sound.EmptyLog(), {}
    sound.candidates_for(["glass harmonica"], 0.2, 6.0, set(), empty=log, stats=stats)
    sound.candidates_for(["old glass harmonica"], 0.2, 6.0, set(), empty=log, stats=stats)
    assert fs == ["glass harmonica"] and stats == {"searched": 1, "skipped": 1}
    # another filter (another length) is searched again
    sound.candidates_for(["old glass harmonica"], 1.0, 6.0, set(), empty=log)
    assert fs[-1] == "old glass harmonica"


def test_searches_go_out_at_once_up_to_the_minute_window(monkeypatch):
    clock, slept = [1000.0], []
    monkeypatch.setattr(sound.time, "monotonic", lambda: clock[0])

    def sleep(s):
        slept.append(round(s, 3))
        clock[0] += s

    monkeypatch.setattr(sound.time, "sleep", sleep)
    monkeypatch.setattr(sound, "_recent_searches", type(sound._recent_searches)())
    monkeypatch.setattr(sound, "_last_search", [0.0])
    sound.configure({"freesound_searches_per_minute": 3, "freesound_search_gap_s": 0.1})
    try:
        for _ in range(4):
            sound._throttle()
        assert slept == [0.1, 0.1, 59.8]      # three 0.1 s apart, the fourth a minute after the first
    finally:
        sound.configure({})


def test_only_the_picks_are_downloaded(story, sfx):  # noqa: F811
    story_audio.prepare_sound(stories.load_raw(story.id), CFG, lambda s: None)
    plan = json.loads((story.dir / "sound_plan.json").read_text())
    slots = [plan["music"], *plan["hits"].values(), *(s for pp in plan["parts"].values() for s in pp["slots"])]
    chosen = {s["chosen"] for s in slots if s["chosen"] is not None}
    alternates = {c["freesound_id"] for s in slots for c in s["candidates"]} - chosen
    got = {int(u.rsplit("/", 1)[1].split(".")[0]) for u in sfx.downloads}
    assert got == chosen and alternates and not (got & alternates)


# ------------------------------------------------------------------------------------------------- the family


def tone(i, name="Old Crickets"):
    return {**bed(i, name), "duration": 40.0}


def make_story(work, sid, cast_from=None, created="2026-11-01T00:00:00", place="shop", amb_id=None, music_id=None,
               amb="night crickets in the shop"):
    folder = work / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "story.json").write_text(json.dumps({"id": sid, "cast_from": cast_from, "created_at": created}))
    if amb_id is None and music_id is None:
        return
    (folder / "script.json").write_text(json.dumps({"parts": [{"part": 1, "scenes": [
        {"id": "p1s1", "place": place, "ambience": amb}]}]}))
    amb = {"id": "p1:p1s1:amb", "role": "ambience", "label": "Ambience", "scene": "p1s1", "line": None,
           "query": amb, "candidates": [tone(amb_id), tone(amb_id + 1, "Other")],
           "chosen": amb_id}
    (folder / "sound_plan.json").write_text(json.dumps({
        "music": {"id": "music", "role": "music", "label": "Music bed", "query": "q",
                  "candidates": [bed(music_id)] if music_id else [], "chosen": music_id},
        "parts": {"1": {"slots": [amb] if amb_id else [], "hits": []}}}))


def test_family_runs_through_a_world_to_its_earlier_stories(story):  # noqa: F811
    make_story(story.work, "world")                                       # a world: no sound plan
    make_story(story.work, "first", "world", "2026-11-02T00:00:00", amb_id=900, music_id=777)
    make_story(story.work, "later", "world", "2999-01-01T00:00:00", amb_id=950, music_id=888)
    make_story(story.work, "stranger", None, amb_id=990, music_id=999)
    raw = {**stories.load_raw(story.id), "cast_from": "world"}
    assert sound_family.family(raw) == ["world", "first"]       # made later or unrelated: not family
    assert sound_family.family({**raw, "cast_from": None}) == []


def test_room_tone_and_bed_come_from_the_family_without_a_search(run, story, sfx):  # noqa: F811
    make_story(story.work, "world")
    make_story(story.work, "first", "world", "2026-11-02T00:00:00", place="shop", amb_id=900, music_id=777)
    plan = run(cast_from="world")
    amb = plan["parts"]["1"]["slots"][0]
    assert amb["role"] == "ambience" and amb["chosen"] == 900
    assert [c["freesound_id"] for c in amb["candidates"]] == [900, 901]       # its alternates come with it
    assert amb["reused_from"] == {"story": "first", "scene": "p1s1", "place": "shop"}
    assert "p1:p1s1:amb" not in [n["key"] for n in sfx.needs]                 # the judge never saw it
    assert plan["searches"]["room_tones_reused"] == 1
    assert plan["music"]["chosen"] == 777 and plan["music_source"] == "series"
    # the sound effects are still the story's own
    assert any(s["role"] == "sfx" and s["chosen"] for s in plan["parts"]["1"]["slots"])
    # the creator can still change it
    story_audio.choose_sound(story.id, "p1:p1s1:amb", 901)
    assert json.loads((story.dir / "sound_plan.json").read_text())["parts"]["1"]["slots"][0]["chosen"] == 901


def test_another_place_or_a_short_tone_is_searched(run, story, sfx):  # noqa: F811
    make_story(story.work, "world")
    make_story(story.work, "first", "world", "2026-11-02T00:00:00", place="temple", amb_id=900)
    plan = run(cast_from="world")
    assert "reused_from" not in plan["parts"]["1"]["slots"][0]
    assert "p1:p1s1:amb" in [n["key"] for n in sfx.needs]


def test_the_same_place_in_another_mood_is_searched(run, story, sfx):  # noqa: F811
    make_story(story.work, "world")
    make_story(story.work, "first", "world", "2026-11-02T00:00:00", place="shop", amb_id=900,
               amb="bright morning market: hens, a radio, kids far off")
    plan = run(cast_from="world")
    assert "reused_from" not in plan["parts"]["1"]["slots"][0]            # the shop at night is not the shop at noon
    assert "p1:p1s1:amb" in [n["key"] for n in sfx.needs]
    assert plan["searches"]["room_tones_reused"] == 0


def test_a_room_tone_is_lent_only_to_a_scene_that_reads_alike():
    def slot(i, q):
        return {"story": f"s{i}", "scene": "p1s1", "query": q,
                "slot": {"chosen": i, "candidates": [{"freesound_id": i, "duration": 40.0}]}}
    tones = {"field": [slot(1, "Cold dawn: birdsong starting up, a rooster far off, mist dripping from the eaves"),
                       slot(2, "Moonlit field again: crickets back, wind in the crop, peaceful except for the far whistles")]}
    got = sound_family.tone_for("field", "A quiet moonlit hillside: wind and crickets back again", 10.0, tones)
    assert got and got["story"] == "s2"
    assert sound_family.tone_for("field", "Dead-quiet night: faint crickets, a lantern flame hissing", 10.0, tones) is None
    assert sound_family.tone_for("field", "A quiet moonlit hillside: wind and crickets back again", 60.0, tones) is None
    assert sound_family.tone_for("lane", "wind and crickets", 10.0, tones) is None
    assert sound_family.tone_for("field", "", 10.0, tones) is None


def test_no_family_is_unchanged(run, story, sfx):  # noqa: F811
    make_story(story.work, "stranger", None, place="shop", amb_id=990, music_id=999)
    plan = run()
    assert all("reused_from" not in s for pp in plan["parts"].values() for s in pp["slots"])
    assert plan["music_source"] == "search" and plan["searches"]["room_tones_reused"] == 0
    assert "p1:p1s1:amb" in [n["key"] for n in sfx.needs]


def test_background_downloads_do_not_hold_the_step(story, sfx, monkeypatch):  # noqa: F811
    import threading
    gate, real = threading.Event(), sound._download

    def slow(url, dest):
        gate.wait(5)
        real(url, dest)

    monkeypatch.setattr(sound, "_download", slow)
    cfg = {**CFG, "sound_prefetch_background": True}
    story_audio.prepare_sound(stories.load_raw(story.id), cfg, lambda s: None)
    assert sfx.downloads == []                   # the step is done; its picks are still downloading
    gate.set()
    story_audio.mix_sound(stories.load_raw(story.id), cfg, lambda s: None)
    assert sfx.downloads and len(set(sfx.downloads)) == len(sfx.downloads)       # each file fetched once
    assert all(p.stat().st_size > 0 for p in (story.work / f"{story.id}-p1" / "sound").glob("*.mp3"))
