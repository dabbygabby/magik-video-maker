"""Matching a reel's sound to the reference: mix numbers, music fit, hit places, bed moves, corrections, rows."""
from __future__ import annotations

import pytest

from reelgen import sound_match as sm
from tests.test_sound_profile import m
from reelgen import sound_profile as sp


def prof(**o):
    return {"source": {"kind": "look", "look": "x", "label": "the 2 reels the look was learnt from", "reel_kind": None},
            "pooled": sp.pool([m(**o)])}


def lines_for(n=8, each=3.0):
    return [{"scene": "s1" if i < n // 2 else "s2", "i": i % (n // 2), "start": i * each, "end": (i + 1) * each - 0.2,
             "hinglish": f"line {i}"} for i in range(n)]


def part_for(beats):
    n = len(beats)
    half = n // 2
    mk = lambda b, i: {"beat": b, "hinglish": f"line {i}", "picture": f"pic {i}"}
    return {"part": 1, "scenes": [{"id": "s1", "lines": [mk(b, i) for i, b in enumerate(beats[:half])]},
                                  {"id": "s2", "lines": [mk(b, i + half) for i, b in enumerate(beats[half:])]}]}


def test_settings_clamp_and_unknowns():
    s = sm.settings(prof(), {})
    assert s == {"mix_music_db": -14.0, "mix_duck_db": 6.0, "mix_hit_db": -12.0}
    big = prof(bed={"in_pauses_lu": -50.0, "duck_db": 40.0}, hits={"level_lu": 10.0},
               ending={"kind": "fade_out", "fade_s": 9.0})
    s = sm.settings(big, {})
    assert s == {"mix_music_db": -32.0, "mix_duck_db": 15.0, "mix_hit_db": 0.0, "mix_music_fade_out": 4.0}
    assert sm.settings(big, {"match_music_db_min": -40})["mix_music_db"] == -40.0
    none = prof(bed={"kind": "none", "in_pauses_lu": None, "duck_db": None, "duck_confidence": None},
                hits={"level_lu": None})
    assert sm.settings(none, {}) == {}
    assert sm.use_music(none) is False and sm.use_music(prof()) is True and sm.use_music(None) is True


def test_fit_and_rank():
    p = prof(bed={"tempo_bpm": 100.0})
    exact, _ = sm.fit({"bpm": 100, "bpm_confidence": 0.9, "tonality": "C minor", "loopable": True, "category": "Music"}, p)
    octave, _ = sm.fit({"bpm": 200, "bpm_confidence": 0.9, "tonality": "C minor", "loopable": True, "category": "Music"}, p)
    far, _ = sm.fit({"bpm": 140, "bpm_confidence": 0.9, "tonality": "C major", "loopable": False, "category": "Music"}, p)
    assert exact == pytest.approx(octave) and exact > 0.95 and far < 0.6
    score, why = sm.fit({"bpm": 98, "tonality": "C minor", "loopable": True}, p)
    assert "98 BPM (ref 100)" in why and "C minor" in why and "loops" in why
    assert sm.fit({}, {"pooled": {"bed": {}}}) == (0.5, "")
    r = sm.rank([{"id": 1, "bpm": 140, "tonality": "C major"}, {"id": 2, "bpm": 100, "tonality": "A minor"}], p)
    assert [c["id"] for c in r] == [2, 1] and "_fit" in r[0] and "_fit_reason" in r[0]


def test_fit_unsteady_reference_and_ambience():
    p = prof(bed={"steady_beat": False, "tempo_bpm": None})
    drone = sm.fit({"bpm": None, "loopable": True, "category": "Music"}, p)[0]
    beaty = sm.fit({"bpm": 120, "bpm_confidence": 0.9, "loopable": True, "category": "Music"}, p)[0]
    assert drone > beaty
    amb = prof(bed={"kind": "ambience", "steady_beat": False, "moods": []})
    assert sm.fit({"category": "Sound effects"}, amb)[0] > sm.fit({"category": "Music"}, amb)[0]


def test_moments():
    part = part_for(["hook", "", "turn", "", "", "reveal", "", "cta"])
    lines = lines_for()
    shots = [{"id": "a", "start": 0.0, "end": 5.0}, {"id": "b", "start": 5.0, "end": 12.0},
             {"id": "c", "start": 23.9, "end": 24.0}]
    ms = sm.moments(part, lines, shots, 24.0)
    keys = [x["key"] for x in ms]
    assert "p1:s1:0" in keys and "p1:cut:b" in keys and "p1:end" in keys
    assert "p1:cut:a" not in keys and "p1:cut:c" not in keys
    assert [x["t"] for x in ms] == sorted(x["t"] for x in ms)
    line = next(x for x in ms if x["key"] == "p1:s1:2")
    assert line["beat"] == "turn" and line["picture"] == "pic 2" and line["line"] == 2 and line["t"] == 6.0
    cut = next(x for x in ms if x["key"] == "p1:cut:b")
    assert cut["beat"] == "cut" and cut["line"] is None and cut["scene"] == "s1" and cut["text"] == "line 1"
    assert next(x for x in ms if x["key"] == "p1:end")["t"] == pytest.approx(23.8)
    assert len([x for x in sm.moments(part, lines, None, 24.0) if x["beat"] == "cut"]) == 0


def test_place_hits():
    part = part_for(["hook", "", "turn", "", "", "reveal", "", "cta"])
    lines = lines_for()
    p = prof(hits={"per_10s": 1.5})
    got = sm.place_hits(p, part, lines, None, 24.0, {})
    assert len(got) == 4                                   # round(1.5 * 2.4)
    assert any(h["beat"] == "reveal" for h in got) and all("score" in h for h in got)
    ts = [h["t"] for h in got]
    assert ts == sorted(ts) and all(b - a >= 1.2 for a, b in zip(ts, ts[1:]))
    assert sm.place_hits(prof(hits={"per_10s": None}), part, lines, None, 24.0, {}) is None
    assert len(sm.place_hits(prof(hits={"per_10s": 9.0}), part, lines, None, 24.0, {})) <= 7   # max 3 per 10 s
    one = sm.place_hits(prof(hits={"per_10s": 0.5}), part, lines, None, 24.0, {})
    assert [h["beat"] for h in one] == ["reveal"]


def test_place_hits_cut_heavy():
    lines = lines_for(4, 6.0)
    part = part_for(["", "", "", ""])
    shots = [{"id": f"k{i}", "start": s, "end": s + 3} for i, s in enumerate((3.0, 9.0, 15.0, 21.0))]
    cutty = prof(hits={"per_10s": 1.2, "on_cut_share": 1.0, "on_line_share": 0.0, "start_hit": False},
                 ending={"kind": "fade_out"})
    got = sm.place_hits(cutty, part, lines, shots, 24.0, {})
    assert len(got) == 3 and all(h["beat"] == "cut" for h in got)


def test_bed_moves():
    lines = [{"start": 0, "end": 4, "beat": ""}, {"start": 4, "end": 9, "beat": "reveal"},
             {"start": 9, "end": 12, "beat": "cta"}]
    p = prof(bed={"contour_db": [0, 1, 2, 3, 4, 5, 8, -9, None, 1]},
             hits={"dropout_before_hit_share": 0.6, "dropout_s": 3.0, "riser_per_10s": 0.5, "riser_into_beat_share": 0.8},
             ending={"kind": "cut_to_silence"})
    mv = sm.bed_moves(p, lines, 20.0, {})
    assert mv["contour"][0] == [1.0, 0] and mv["contour"][6] == [13.0, 6.0] and mv["contour"][7][1] == -6.0
    assert len(mv["contour"]) == 9
    assert mv["dips"] == [[3.0, 4.0, 18.0]]                # dropout_s clamped to 1.0
    assert mv["bed_end"] == pytest.approx(12.15) and mv["end_fade"] is None and mv["riser_lead"] is True
    fade = sm.bed_moves(prof(ending={"kind": "fade_out", "fade_s": 2.0}), lines, 20.0, {})
    assert fade["end_fade"] == 2.0 and fade["bed_end"] is None and fade["dips"] == [] and fade["riser_lead"] is False
    amb = sm.bed_moves(prof(bed={"kind": "ambience"}), lines, 20.0, {})
    assert amb["contour"] == []


def test_corrections():
    ref = sp.pool([m()])
    ours = m(bed={"in_pauses_lu": -20.0, "duck_db": 2.0}, hits={"level_lu": -9.0}, events=[{"t": 1}, {"t": 2}])
    c = sm.corrections(ref, ours, {})
    assert c == {"mix_music_db": 6.0, "mix_hit_db": 5.0, "mix_duck_db": 4.0}
    few = m(bed={"in_pauses_lu": -15.0, "duck_db": 5.0, "duck_confidence": "low"}, hits={"level_lu": -9.0}, events=[{"t": 1}])
    assert sm.corrections(ref, few, {}) == {}              # inside tolerance, one event, low confidence
    assert sm.corrections(ref, m(bed={"duck_db": 2.0, "duck_confidence": "low"}), {}).get("mix_duck_db") is None
    assert sm.corrections(ref, {}, {}) == {}


def test_compare_and_describe():
    ref = sp.pool([m()])
    ours = m(bed={"in_pauses_lu": -20.0, "tempo_bpm": 102.0}, hits={"per_10s": 1.4, "on_cut_share": 0.1},
             ending={"kind": "fade_out"})
    rows = {r["id"]: r for r in sm.compare(ref, ours)}
    assert rows["bed"]["ok"] is True and rows["in_pauses"]["ok"] is False and rows["in_pauses"]["reference"] == "-14 LU"
    assert rows["tempo"]["ok"] is True and rows["tempo"]["reference"] == "100 BPM"
    assert rows["mood"]["ok"] is None and rows["hits"]["ok"] is True
    assert rows["on_cuts"]["ok"] is False and rows["ending"]["ok"] is False
    assert rows["duck"]["reference"] == "6 dB"
    assert "on_beats" not in rows                           # reference unknown
    d = {r["label"]: r["value"] for r in sm.describe(prof())}
    assert d["Learnt from"].startswith("the 2 reels") and "-14 LU between lines" in d["Under the voice"]
    assert "ducked 6 dB" in d["Under the voice"] and d["Tempo"] == "about 100 BPM with a steady beat"
    assert d["Hits"].startswith("1.5 every 10 s: whooshes 50%, impacts 50%") and "60% on cuts" in d["Hits"]
    assert "Ending" in d and sm.describe(None) == []
    none = {r["label"]: r["value"] for r in sm.describe(prof(bed={"kind": "none"}))}
    assert none["Under the voice"] == "nothing: the voice is alone" and "Tempo" not in none


def test_reference_text():
    t = sm.reference_text(prof(hits={"on_beat_share": 0.2, "dropout_before_hit_share": 0.5, "dropout_s": 0.4,
                                     "riser_into_beat_share": 1.0}))
    assert t.startswith("## The reference reels (measured from their audio)") and t.endswith("\n\n")
    assert "100 BPM" in t and "whooshes 50%" in t and "60% on picture cuts" in t and "20% on story beats" in t
    assert "scary" in t and "music" not in t.split("Mood:")[1].split("\n")[0]
    assert "cuts to silence after a sting" in t and "the 2 reels the look was learnt from" in t
    assert sm.reference_text(None) == ""
    assert "nothing" in sm.reference_text(prof(bed={"kind": "none"}))


def test_a_sting_ending_always_gets_its_end_hit():
    part = part_for(["hook", "", "turn", "", "", "reveal", "", ""])
    lines = lines_for()
    got = sm.place_hits(prof(hits={"per_10s": 1.0}, ending={"kind": "sting"}), part, lines, None, 24.0, {})
    assert [h["beat"] for h in got][-1] == "end" and any(h["beat"] == "reveal" for h in got)
    plain = sm.place_hits(prof(hits={"per_10s": 1.0}, ending={"kind": "fade_out"}), part, lines, None, 24.0, {})
    assert all(h["beat"] != "end" for h in plain)
