"""The music bed follows the story's genre and mood, not a reference reel of another genre; a series and a channel keep
their bed (made-up profiles and plans, no network)."""
from __future__ import annotations

import json

import pytest
from test_sound_profile import _w, m
from test_studio_audio import sfx, story, fake_voice  # noqa: F401
from test_studio_stories import env  # noqa: F401

from reelgen import channels, sound_match as sm, sound_profile as sp
from reelgen.studio import stories, story_audio

BEAT = {"kind": "music", "tempo_bpm": 110.0, "steady_beat": True,
        "moods": [{"label": "Exciting music", "share": 1.0}], "genres": ["Electronic music"]}
DRONE = {"kind": "music", "tempo_bpm": None, "steady_beat": False,
         "moods": [{"label": "Scary music", "share": 1.0}], "genres": ["Ambient music"]}


def tree(tmp_path, reels):
    """reels: {id: (genre, bed overrides)}; all story / animation / Hindi."""
    runs = tmp_path / "runs"
    for rid, (genre, bed) in reels.items():
        _w(runs / rid / "anatomy.json", {"format": "story", "production": "animation", "genre": genre,
                                         "measured": {"language": "hin"}})
        _w(runs / rid / "sound_design.json", m(bed=bed))
    return runs, tmp_path / "jobs"


HORROR = {"format": "story", "production": "animation", "language": "hinglish", "genre": "horror"}


def test_other_genre_references_give_no_beat_words(tmp_path):
    runs, jobs = tree(tmp_path, {"r1": ("business", BEAT), "r2": ("drama", BEAT), "r3": ("tech", BEAT)})
    prof = sp.kind_profile(HORROR, 3, runs, jobs)
    bed = prof["pooled"]["bed"]
    assert bed["style_from_story"] and bed["tempo_bpm"] is None and bed["steady_beat"] is None and not bed["moods"]
    assert "horror" in prof["source"]["bed_note"] and "not copied" in prof["source"]["bed_note"]
    text = sm.reference_text(prof)
    assert "BPM" not in text and "steady beat" not in text and "Mood" not in text
    assert "Hits" in text                    # hits and levels still come from the format's reference
    assert sm.settings(prof, {})["mix_duck_db"] == 6.0 and sm.use_music(prof)
    style = sm.bed_style("horror", "tense and close", prof)
    assert style["beat"] is False and "drone" in style["words"]
    block = sm.style_text(style)
    assert "No steady beat" in block and "BPM" not in block and "tense and close" in block
    assert sm.bed_moves(prof, [], 30.0, {})["contour"] == []


def test_same_genre_reference_with_a_beat_still_gives_a_beat(tmp_path):
    runs, jobs = tree(tmp_path, {"r1": ("horror", BEAT), "r2": ("horror", BEAT), "r3": ("business", DRONE)})
    prof = sp.kind_profile(HORROR, 3, runs, jobs)
    bed = prof["pooled"]["bed"]
    assert not bed.get("style_from_story") and bed["steady_beat"] and bed["tempo_bpm"] == 110.0
    assert "from 2 horror reels" in prof["source"]["bed_note"]
    assert "about 110 BPM" in sm.reference_text(prof)
    style = sm.bed_style("horror", "tense", prof)
    assert style["beat"] is True and style["bpm"] == 110.0 and "welcome" in sm.style_text(style)


def test_one_same_genre_reel_is_not_enough(tmp_path):
    runs, jobs = tree(tmp_path, {"r1": ("horror", BEAT), "r2": ("business", BEAT), "r3": ("tech", BEAT)})
    assert sp.kind_profile(HORROR, 3, runs, jobs)["pooled"]["bed"]["style_from_story"]


def test_story_without_genre_is_unchanged(tmp_path):
    runs, jobs = tree(tmp_path, {"r1": ("business", BEAT), "r2": ("drama", BEAT)})
    prof = sp.kind_profile({**HORROR, "genre": None}, 3, runs, jobs)
    assert prof["pooled"]["bed"]["tempo_bpm"] == 110.0 and not prof["source"]["bed_note"]


def test_style_beats_tempo_when_ranking():
    drone = {"id": 1, "name": "Dark Atmospheric Drone (Seamless Loop)", "bpm": None, "loopable": True, "tags": ["drone"]}
    beaty = {"id": 2, "name": "Shadow Of Death (Beat Loop)", "bpm": 110, "bpm_confidence": 0.9, "loopable": True,
             "tags": ["beat", "hip hop"]}
    mixed = {"id": 3, "name": "130bpm dark ambient beat loop", "bpm": 130, "bpm_confidence": 0.9, "loopable": True}
    # even a reference that says 110 BPM (a same-genre one would not be stripped) cannot lift a beat over a drone
    ref = {"pooled": {"bed": {"kind": "music", "tempo_bpm": 110.0, "steady_beat": True, "moods": []}}}
    style = sm.bed_style("horror", "tense", None)
    ranked = sm.rank([beaty, mixed, drone], ref, style)
    assert [c["id"] for c in ranked] == [1, 3, 2]
    # a story that wants a beat prefers one
    wants = sm.bed_style("horror", "tense", ref)
    assert sm.rank([drone, beaty], ref, wants)[0]["id"] == 2


def test_genres_other_than_horror_get_their_own_words():
    assert sm.bed_style("comedy", "", None)["beat"] is None and "playful" in sm.bed_style("comedy", "", None)["words"]
    assert sm.style_text(sm.bed_style("nothing-known", "", None)) == ""
    assert sm.bed_style("horror", "", None, "warm sitar drone")["words"] == "warm sitar drone"


# ------------------------------------------------------------------------------------------------ series and channel


def bed(i, name="Old Drone"):
    return {"freesound_id": i, "name": name, "username": "u", "license": "CC0", "license_url": "https://l/0",
            "duration": 60.0, "preview": f"https://x/{i}.mp3"}


def write_plan(folder, music_id=None, **extra):
    c = bed(music_id) if music_id else None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sound_plan.json").write_text(json.dumps({"music": {
        "id": "music", "role": "music", "label": "Music bed", "query": "q", "candidates": [c] if c else [],
        "chosen": music_id}, **extra}))


@pytest.fixture()
def run(story, sfx, monkeypatch, env):  # noqa: F811
    monkeypatch.setattr(story_audio.sound_profile, "for_story", lambda raw, cfg, step=None: None)
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(channels, "_known_voice", lambda v: True)

    def go(cast_from=None, channel=None):
        raw = stories.load_raw(story.id)
        raw["cast_from"] = cast_from
        raw["channel"] = channel
        stories.save_raw(raw)
        story_audio.run_sound(stories.load_raw(story.id), {"model_default": "m", "narrator_voice_id": "B"}, None, None,
                              lambda s: None)
        return json.loads((story.dir / "sound_plan.json").read_text())

    return go


def music_of(plan):
    return plan["music"]["chosen"], [c["freesound_id"] for c in plan["music"]["candidates"]]


def test_no_known_bed_searches(run):
    plan = run()
    assert plan["music_source"] == "search" and plan["music"]["chosen"] is not None


def test_cast_from_carries_the_bed(run, story):
    write_plan(story.work / "earlier", 777)
    plan = run(cast_from="earlier")
    chosen, cands = music_of(plan)
    assert chosen == 777 and cands[0] == 777 and plan["music_source"] == "series"
    assert plan["music"]["candidates"][0]["preview"] == "https://x/777.mp3" and len(cands) > 1
    # an earlier story without a bed changes nothing
    write_plan(story.work / "earlier", None)
    assert run(cast_from="earlier")["music_source"] == "search"


def test_channel_default_when_nothing_else(run, story):
    channels.create_channel({"id": "chan", "name": "Chan", "genre": "horror",
                             "sound": {"bed": bed(555, "Channel Drone"), "bed_words": "slow sitar drone"}})
    plan = run(channel="chan")
    assert music_of(plan)[0] == 555 and plan["music_source"] == "channel"
    # the series' bed comes before the channel's
    write_plan(story.work / "earlier", 777)
    plan = run(cast_from="earlier", channel="chan")
    chosen, cands = music_of(plan)
    assert chosen == 777 and cands[:2] == [777, 555] and plan["music_source"] == "series"


def test_creators_pick_comes_first_and_survives_a_rerun(run, story):
    write_plan(story.work / "earlier", 777)
    plan = run(cast_from="earlier")
    cand = plan["music"]["candidates"][1]["freesound_id"]
    story_audio.choose_sound(story.id, "music", cand)
    after = json.loads((story.dir / "sound_plan.json").read_text())
    assert after["music_source"] == "creator" and after["music_pick"]["freesound_id"] == cand
    again = run(cast_from="earlier")
    chosen, cands = music_of(again)
    assert chosen == cand and cands[:2] == [cand, 777] and again["music_source"] == "creator"


def test_channel_words_and_genre_reach_the_plan_prompt(run, story, sfx):
    channels.create_channel({"id": "chan", "name": "Chan", "genre": "horror", "sound": {"bed_words": "slow sitar drone"}})
    run(channel="chan")
    v = sfx.asks[0][1]
    assert "slow sitar drone" in v["bed_style"] and "No steady beat" in v["bed_style"]


def test_channel_sound_validation_and_update_keeps_it(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    assert channels.validate({"id": "ab", "name": "A"})["sound"] == {"bed": None, "bed_words": ""}
    for bad in ({"bed": {"name": "x"}}, {"bed": {"freesound_id": 1}}, {"bed_words": "x" * 300}, {"bed": "a"}):
        with pytest.raises(ValueError):
            channels.validate({"id": "ab", "name": "A", "sound": bad})
    channels.create_channel({"id": "ab", "name": "A", "sound": {"bed": bed(5)}})
    assert channels.update_channel("ab", {"name": "B"})["sound"]["bed"]["freesound_id"] == 5
