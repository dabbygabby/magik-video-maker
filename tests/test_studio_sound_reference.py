"""The studio Sound step matched to reference reels (decision 0036): planning, mixing, the correction pass, the view (no network)."""
from __future__ import annotations

import copy
import json
import os

import pytest
from test_studio_audio import CFG, plan_answer, script, story, fake_voice, sfx, voiced  # noqa: F401
from test_studio_stories import env  # noqa: F401

from reelgen import sound
from reelgen.llm import LLM
from reelgen.studio import story_audio, story_variants, stories

REF = {"source": {"kind": "study", "look": None, "label": "the reel study's 2 best story reels", "reel_kind": None},
       "reels": [{"id": "reel-018", "creator": "plotshift.studios", "views": 589048,
                  "url": "https://www.instagram.com/reel/DesSAfgu3mw/", "seconds": 112.5}],
       "tracks": [{"title": "Song", "artist": "Band", "reel": "reel-009", "creator": "x", "url": "u", "views": 7195,
                   "start_ms": 64500}],
       "notes": ["@y uses its own original audio: no library track to name"],
       "pooled": {"reels": 2, "seconds": 170.0, "speech_share": 0.6,
                  "bed": {"kind": "music", "in_pauses_lu": -12.0, "under_voice_lu": -18.0, "duck_db": 6.0,
                          "duck_confidence": "high", "tempo_bpm": 100.0, "steady_beat": True,
                          "moods": [{"label": "Scary music", "share": 0.6}], "genres": ["Ambient music"],
                          "brightness_hz": 800.0, "contour_db": [0, 0, 0, 0, 0, 0, 0, 2, 3, 4], "arc": "builds"},
                  "hits": {"per_10s": 5.0, "kinds": {"whoosh": 0.5, "impact": 0.3, "riser": 0.2}, "level_lu": -2.0,
                           "stands_out_db": 9.0, "on_cut_share": 0.6, "on_line_share": 0.3, "on_beat_share": 0.4,
                           "in_pause_share": 0.5, "start_hit_share": 1.0, "riser_per_10s": 0.3,
                           "riser_into_beat_share": 1.0, "dropout_before_hit_share": 0.5, "dropout_s": 0.5,
                           "gap_s": 3.0},
                  "ending": {"kind": "cut_to_silence", "kinds": {"cut_to_silence": 1.0}, "tail_s": 0.5,
                             "silent_tail_s": 0.4, "fade_s": None, "hard_cut_share": 1.0}}}

RUN_CFG = {**CFG, "match_hits_per_10s_max": 6}   # the passes come from sound_match.DEFAULTS


def measure_dict(in_pauses: float) -> dict:
    return {"bed": {"kind": "music", "in_pauses_lu": in_pauses, "under_voice_lu": -18.0, "duck_db": 6.0,
                    "duck_confidence": "high", "tempo_bpm": 100.0, "steady_beat": True,
                    "moods": [{"label": "Scary music", "share": 0.6}], "genres": []},
            "hits": {"per_10s": 5.0, "level_lu": -2.0, "on_cut_share": 0.6, "on_beat_share": 0.4},
            "ending": {"kind": "cut_to_silence"},
            "events": [{"t": 1.0}, {"t": 4.0}, {"t": 7.0}]}


class Rig:
    def __init__(self, sfx):
        self.sfx = sfx
        self.mix_calls: list[tuple[str, dict | None, list]] = []
        self.measures: dict[str, int] = {}
        self.first_in_pauses = -18.0      # the first mix of every job measures this
        self.next_in_pauses = -12.0       # later ones this

    def ref_asks(self):
        return [a for a in self.sfx.asks]


def rig_for(story, sfx, monkeypatch, ref, riser_key_suffix=":cut:c"):
    r = Rig(sfx)
    monkeypatch.setattr(story_audio.sound_profile, "for_story", lambda raw, cfg, step=None: copy.deepcopy(ref))

    def ask(self, name, variables, **kw):
        sfx.asks.append((name, variables, kw))
        keys = [ln.split(" · ")[0] for ln in variables["lines"].splitlines() if ln.strip()]
        types = {k: ("riser" if k.endswith(riser_key_suffix) else "whoosh") for k in keys}
        ans = {"hits": [{"key": k, "type": types[k]} for k in keys], "music": plan_answer()["music"]}
        kw["validate"](ans)
        return ans

    def mix(job, cfg, part, lines, sounds, moves=None):
        r.mix_calls.append((job.id, moves, copy.deepcopy(sounds)))
        sfx.mixed[job.id] = sounds
        job.path("audio.wav").write_bytes(b"RIFF")
        return job.path("audio.wav")

    def measure(job):
        k = r.measures.get(job.id, 0)
        r.measures[job.id] = k + 1
        return measure_dict(r.first_in_pauses if k == 0 else r.next_in_pauses)

    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(sound, "mix", mix)
    monkeypatch.setattr(story_audio, "measure_design", measure)
    return r


def write_shots(story) -> None:
    pdir = story.work / f"{story.id}-p1"
    (pdir / "plan.json").write_text(json.dumps({"duration": 10.0, "shots": [
        {"id": "a", "start": 0.0, "end": 3.0}, {"id": "b", "start": 3.0, "end": 7.0}, {"id": "c", "start": 7.0, "end": 10.0}]}))


def run(story, cfg=None):
    story_audio.run_sound(stories.load_raw(story.id), cfg or RUN_CFG, None, None, lambda s: None)
    return json.loads((story.dir / "sound_plan.json").read_text())


def p1_sounds(r: Rig, story, last: bool = True):
    calls = [c for c in r.mix_calls if c[0] == f"{story.id}-p1"]
    return calls[-1] if last else calls


# ------------------------------------------------------------------------------------------------------ 1


def test_without_reference_plan_is_classic(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, None)
    monkeypatch.setattr(story_audio.sound_profile, "for_story", lambda raw, cfg, step=None: None)
    write_shots(story)
    plan = run(story, CFG)
    assert "reference" not in plan
    assert r.sfx.asks[0][1]["reference"] == ""
    assert plan["parts"]["1"]["hits"] == [{"scene": "p1s1", "line": 1, "type": "whoosh", "beat": "turn"},
                                          {"scene": "p1s1", "line": 2, "type": "whoosh", "beat": "reveal"}]
    assert r.mix_calls and all(moves is None for _, moves, _ in r.mix_calls)


# ------------------------------------------------------------------------------------------------------ 2


def test_with_reference_plan_carries_it(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF)
    write_shots(story)
    plan = run(story)
    ref = plan["reference"]
    assert set(ref) == {"source", "reels", "tracks", "notes", "pooled", "settings", "describe"}
    assert ref["settings"]["mix_music_db"] == -12.0 and ref["settings"]["mix_duck_db"] == 6.0
    assert ref["settings"]["mix_hit_db"] == -10.0
    variables = sfx.asks[0][1]
    assert "100 BPM" in variables["reference"]
    keys = [ln.split(" · ")[0] for ln in variables["lines"].splitlines()]
    assert any(k.startswith("p1:cut:") for k in keys) and "p1:end" in keys
    h1 = plan["parts"]["1"]["hits"]
    cut = [h for h in h1 if h.get("at") == "cut"]
    assert cut and all(h["scene"] is None and h["line"] is None and h["shot"] and h["t"] is not None for h in cut)
    assert any(h.get("at") == "end" for h in h1)
    assert not [h for h in plan["parts"]["2"]["hits"] if h.get("at") == "cut"]


# ------------------------------------------------------------------------------------------------------ 3


def test_mix_follows_the_reference(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF)
    r.first_in_pauses = -12.0                     # already matching: one mix per part
    write_shots(story)
    plan = run(story)
    _, moves, sounds = p1_sounds(r, story)
    assert moves["contour"] and moves["bed_end"] is not None and moves["dips"]
    reveal_t = 4.0                                # the reveal line starts at 4 s
    assert moves["dips"][0][1] == pytest.approx(reveal_t) and moves["dips"][0][0] < reveal_t
    music = next(s for s in sounds if s["role"] == "music")
    assert music["gain_db"] == -12.0
    cut = next(h for h in plan["parts"]["1"]["hits"] if h.get("at") == "cut")
    assert cut["type"] == "riser"
    shot_start = {"a": 0.0, "b": 3.0, "c": 7.0}[cut["shot"]]
    risers = [s for s in sounds if s["role"] == "sfx" and s["end"] == pytest.approx(shot_start) and s["scene"] is None]
    assert risers and risers[0]["start"] == pytest.approx(shot_start - 3.0)       # builds in, ends on the moment
    assert risers[0]["gain_db"] == -10.0
    # a non-riser hit sits a lead before its moment
    line_hit = next(s for s in sounds if s["role"] == "sfx" and s["line"] == 1)
    assert line_hit["start"] == pytest.approx(2.0 - sound.mixv(RUN_CFG, "mix_hit_lead"))


def test_cut_hit_starts_a_lead_before_its_shot(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF, riser_key_suffix=":nothing")    # no riser: cut hits are plain whooshes
    r.first_in_pauses = -12.0
    write_shots(story)
    plan = run(story)
    cut = next(h for h in plan["parts"]["1"]["hits"] if h.get("at") == "cut")
    shot_start = {"a": 0.0, "b": 3.0, "c": 7.0}[cut["shot"]]
    _, _, sounds = p1_sounds(r, story)
    starts = [s["start"] for s in sounds if s["role"] == "sfx" and s["scene"] is None and s["line"] is None]
    assert any(st == pytest.approx(max(0.0, shot_start - sound.mixv(RUN_CFG, "mix_hit_lead"))) for st in starts)


# ------------------------------------------------------------------------------------------------------ 4


def test_correction_pass_raises_a_quiet_bed(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF)             # first measure: bed 6 LU too quiet
    write_shots(story)
    run(story)
    calls = p1_sounds(r, story, last=False)
    assert len(calls) == 2
    gains = [next(s for s in sounds if s["role"] == "music")["gain_db"] for _, _, sounds in calls]
    assert gains == [-12.0, -6.0]                          # +6 dB, clamped at match_music_db_max
    mp = json.loads((story.work / f"{story.id}-p1" / "mix_plan.json").read_text())
    passes = mp["match"]["passes"]
    assert len(passes) == 2 and "corrections" in passes[0] and "corrections" not in passes[1]
    assert passes[0]["corrections"]["mix_music_db"] == 6.0 and passes[1]["settings"]["mix_music_db"] == -6.0


def test_no_correction_when_already_matching(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF)
    r.first_in_pauses = -12.0
    write_shots(story)
    run(story)
    assert len(p1_sounds(r, story, last=False)) == 1
    mp = json.loads((story.work / f"{story.id}-p1" / "mix_plan.json").read_text())
    assert len(mp["match"]["passes"]) == 1 and "corrections" not in mp["match"]["passes"][0]


# ------------------------------------------------------------------------------------------------------ 5, 6


def test_match_reference_false_means_no_reference(story, sfx, monkeypatch):
    real = story_audio.sound_profile.for_story
    r = rig_for(story, sfx, monkeypatch, None)
    monkeypatch.setattr(story_audio.sound_profile, "for_story", real)      # the real one honours match_reference
    write_shots(story)
    plan = run(story, {**RUN_CFG, "match_reference": False})
    assert "reference" not in plan and sfx.asks[-1][1]["reference"] == ""
    assert all(moves is None for _, moves, _ in r.mix_calls)


def test_bed_none_means_no_music(story, sfx, monkeypatch):
    ref = copy.deepcopy(REF)
    ref["pooled"]["bed"] = {"kind": "none"}
    r = rig_for(story, sfx, monkeypatch, ref)
    write_shots(story)
    plan = run(story)
    assert plan["music"]["chosen"] is None
    assert "mix_music_db" not in plan["reference"]["settings"]
    assert all(s["role"] != "music" for _, _, sounds in r.mix_calls for s in sounds)


# ------------------------------------------------------------------------------------------------------ 7


def test_sound_view_shows_reference_and_match(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF)
    r.first_in_pauses = -12.0
    write_shots(story)
    run(story)
    v = story_audio.sound_view(story.id)
    assert v.reference is not None and v.reference.source == "study" and v.reference.tracks[0].start_ms == 64500
    assert v.reference.applied and v.reference.reels[0].id == "reel-018" and v.reference.notes
    hits = v.parts[0].hits
    assert any(h.at in ("cut", "end") and h.t is not None for h in hits)
    assert v.parts[0].match == []                           # no sound_design.json yet
    pdir = story.work / f"{story.id}-p1"
    mtime = (pdir / "audio.wav").stat().st_mtime
    (pdir / "sound_design.json").write_text(json.dumps({**measure_dict(-14.0), "audio_mtime": mtime}))
    rows = story_audio.sound_view(story.id).parts[0].match
    assert rows and "in_pauses" in [x.id for x in rows]
    (pdir / "sound_design.json").write_text(json.dumps({**measure_dict(-14.0), "audio_mtime": mtime + 5}))
    assert story_audio.sound_view(story.id).parts[0].match == []
    os.utime(pdir / "audio.wav", (1, 1))
    assert story_audio.sound_view(story.id).parts[0].match == []


# ------------------------------------------------------------------------------------------------------ 8, 9


def test_variant_remap_keeps_cut_hits():
    pplan = {"slots": [], "hits": [
        {"scene": None, "line": None, "type": "riser", "beat": "cut", "at": "cut", "t": 7.0, "shot": "c", "text": ""},
        {"scene": None, "line": None, "type": "whoosh", "beat": "end", "at": "end", "t": 9.5, "shot": None, "text": ""},
        {"scene": "p1s1", "line": 2, "type": "whoosh", "beat": "turn"}]}
    out = story_variants.remap_sound_part(pplan, "p1s1", 5, 3)
    assert out["hits"][:2] == pplan["hits"][:2] and out["hits"][2]["line"] == 2
    out = story_variants.remap_sound_part(pplan, "p1s1", 5, 1)
    assert [h["type"] for h in out["hits"]] == ["riser", "whoosh"]          # the dropped line's hit goes, cut and end stay


def test_design_anatomy_from_beats():
    part = script()["parts"][0]
    lines = [{"scene": "p1s1", "i": k, "start": 2.0 * k, "end": 2.0 * k + 1.5, "hinglish": "x"} for k in range(5)]
    a = story_audio.design_anatomy(part, lines)["read"]
    assert a["hook"] == {"t": 0.0} and a["payoff"] == {"t": 4.0}
    assert a["turns"] == [{"t": 2.0, "kind": "turn"}]
    assert a["beats"] == [{"t0": 0.0, "t1": 1.5, "role": "hook"}]


def test_a_bed_correction_moves_the_music_and_the_ambience_together():
    cfg = {"mix_music_db": -18.0, "mix_ambience_db": -20.0}
    got = story_audio._corrected(cfg, {"mix_music_db": 3.0, "mix_hit_db": -40.0})
    assert got["mix_music_db"] == -15.0 and got["mix_ambience_db"] == -17.0
    assert got["mix_hit_db"] == -24.0                   # held inside the rulebook's range


def test_hits_take_the_reference_level_and_the_scripts_effects_keep_theirs(story, sfx, monkeypatch):
    r = rig_for(story, sfx, monkeypatch, REF, riser_key_suffix=":nothing")
    r.first_in_pauses = -12.0
    write_shots(story)
    plan = run(story)
    _, _, sounds = p1_sounds(r, story)
    script_fx = next(s for s in sounds if s["role"] == "sfx" and s["line"] == 0)       # the door creak on line 0
    assert script_fx["gain_db"] == sound.SFX_DB                                         # long effects: the rulebook level
    hits = [s for s in sounds if s["role"] == "sfx" and s is not script_fx]
    assert hits and all(h["gain_db"] in (-10.0, -8.0) for h in hits)                    # -10 (+2 on the reveal)
    end = [h for h in plan["parts"]["1"]["hits"] if h.get("at") == "end"]
    if end:                                                                              # the sting starts as the bed stops
        last = max(float(ln["end"]) for ln in json.loads((story.work / f"{story.id}-p1" / "lines.json").read_text()))
        assert any(s["start"] == pytest.approx(last + 0.15) for s in hits)


def test_a_correction_never_jumps_past_the_cap():
    from reelgen import sound_match
    ref = {"bed": {"in_pauses_lu": -22.0}, "hits": {"level_lu": 2.0}}
    ours = {"bed": {"in_pauses_lu": -9.0}, "hits": {"level_lu": -1.0}, "events": [{}, {}]}
    assert sound_match.corrections(ref, ours, {}) == {"mix_music_db": -6.0, "mix_hit_db": 3.0}
