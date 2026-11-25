"""Sound design measures (examples/reel-study/game/sound_design.py) on synthetic signals: a voice-like signal, a bed,
kicks, hits, a riser, a dropout and different endings. No YAMNet, no network, no media files."""
from __future__ import annotations

import json
import sys
import wave

import numpy as np
import pytest

from reelgen.config import ROOT

sys.path.append(str(ROOT / "examples" / "reel-study" / "game"))
import media  # noqa: E402
import sound_design as sd  # noqa: E402

SR = 16000
RNG = np.random.default_rng(7)


def t_axis(dur):
    return np.arange(int(dur * SR)) / SR


def hp_noise(dur, lo, hi=None, seed=1):
    """White noise band-limited in the frequency domain."""
    n = int(dur * SR)
    x = np.random.default_rng(seed).standard_normal(n)
    f = np.fft.rfftfreq(n, 1 / SR)
    X = np.fft.rfft(x)
    X[f < lo] = 0
    if hi:
        X[f > hi] = 0
    y = np.fft.irfft(X, n)
    return (y / np.sqrt(np.mean(y ** 2))).astype(np.float64)


def regular_words(n=9, length=0.4, gap=0.5, start=0.5):
    return [(start + i * (length + gap), start + i * (length + gap) + length) for i in range(n)]


def voice(dur, words, seed=3):
    """Harmonics of 190 Hz up to 3.5 kHz, a 4 Hz syllable swell and a little 2-6 kHz noise, only inside the words."""
    t = t_axis(dur)
    sig = sum(np.sin(2 * np.pi * 190 * n * t) / n for n in range(1, 19))
    sig = sig * (0.55 + 0.45 * np.sin(2 * np.pi * 4 * t))
    sig = sig + 0.15 * hp_noise(dur, 2000, 6000, seed)
    env = np.zeros(len(t))
    for a, b in words:
        env[(t >= a) & (t < b)] = 1.0
    env = np.convolve(env, np.ones(160) / 160, mode="same")      # 10 ms edges
    env[env > 0] = np.maximum(env[env > 0], 0.0)
    out = sig * env
    return 0.1 * out / np.sqrt(np.mean(sig ** 2))


def bed_raw(dur):
    t = t_axis(dur)
    return (np.sin(2 * np.pi * 55 * t) + np.sin(2 * np.pi * 82 * t) +
            0.5 * (np.sin(2 * np.pi * 440 * t) + np.sin(2 * np.pi * 554 * t) + np.sin(2 * np.pi * 659 * t)))


def ref_lufs(v, words):
    return sd.loudness(v, SR, spans=words)


def bed(dur, v, words, rel_lu=-14.0, duck_db=0.0):
    """A bed at rel_lu under the voice (measured by the module), ducked inside the words by duck_db with 50 ms ramps."""
    b = bed_raw(dur)
    b = b * 10 ** ((ref_lufs(v, words) + rel_lu - sd.loudness(b, SR)) / 20)
    if duck_db:
        t = t_axis(dur)
        m = np.zeros(len(t))
        for a, c in words:
            m[(t >= a) & (t < c)] = 1.0
        m = np.convolve(m, np.ones(800) / 800, mode="same")
        b = b * (1.0 - m * (1.0 - 10 ** (-duck_db / 20)))
    return b


def kicks(dur, bpm=100.0, amp=0.3, start=0.3):
    out = np.zeros(int(dur * SR))
    k = int(0.09 * SR)
    tk = np.arange(k) / SR
    burst = amp * np.sin(2 * np.pi * 60 * tk) * np.exp(-tk / 0.03)
    t = start
    while t + 0.1 < dur:
        i = int(t * SR)
        out[i:i + k] += burst[:len(out[i:i + k])]
        t += 60.0 / bpm
    return out


def hit(dur, at, amp, length=0.25, seed=5):
    out = np.zeros(int(dur * SR))
    n = int(length * SR)
    tk = np.arange(n) / SR
    env = np.minimum(tk / 0.002, 1.0) * np.exp(-tk / 0.08)
    h = hp_noise(length, 1000, None, seed) * env * amp
    i = int(at * SR)
    out[i:i + n] += h[:len(out[i:i + n])]
    return out


def measure(y, words, **kw):
    ws = [{"w": "w", "start": a, "end": b} for a, b in words]
    return sd.measure(y.astype(np.float32), SR, words=ws, yam=None, **kw)


# ------------------------------------------------------------------ 1. bed level and ducking

def test_bed_level_and_duck():
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    res = measure(v + bed(dur, v, words, -14.0, 6.0), words)
    b = res["bed"]
    assert b["in_pauses_lu"] == pytest.approx(-14, abs=2.5)
    assert b["duck_db"] == pytest.approx(6, abs=2)
    assert b["duck_confidence"] == "high"
    assert b["kind"] in ("ambience", "music")
    assert b["under_voice_lu"] == pytest.approx(-20, abs=3)
    assert res["speech_source"] == "words" and res["phrases"] == 9


# ------------------------------------------------------------------ 2. tempo

def test_kick_tempo_and_steady_beat():
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    b = bed(dur, v, words, -14.0)
    res = measure(v + b + kicks(dur, 100.0), words)["bed"]
    assert res["steady_beat"] is True
    assert any(res["tempo_bpm"] == pytest.approx(x, rel=0.04) for x in (100, 50, 200))
    assert measure(v + b, words)["bed"]["steady_beat"] is False


# ------------------------------------------------------------------ 3. hits and what they land on

def test_hits_land_between_words_and_on_cuts():
    dur, words = 9.0, regular_words(5, 0.4, 1.2)     # long gaps: the hit needs a quiet half second before it
    v = voice(dur, words)
    at = [words[1][1] + 0.8, words[2][1] + 0.8, words[3][1] + 0.8]
    h = sum(hit(dur, a, 0.3, seed=i) for i, a in enumerate(at))
    y = v + bed(dur, v, words, -14.0) + h
    res = measure(y, words)
    for a in at:
        near = [e for e in res["events"] if abs(e["t"] - a) <= 0.12]
        assert near, (a, [e["t"] for e in res["events"]])
        assert near[0]["level_lu"] is not None and "pause" in near[0]["on"]
    res = measure(y, words, cuts=at)
    assert len(res["events"]) == 3
    assert all("cut" in e["on"] for e in res["events"])
    assert res["hits"]["on_cut_share"] == 1.0
    assert measure(y, words)["hits"]["on_cut_share"] is None


# ------------------------------------------------------------------ 4. endings

END_WORDS = [(0.5, 1.3), (2.1, 2.9), (3.7, 5.0)]


def test_ending_cut_to_silence():
    dur = 6.1
    v = voice(dur, END_WORDS)
    b = bed(dur, v, END_WORDS, -10.0)
    b[int(5.1 * SR):] = 0.0
    e = measure(v + b, END_WORDS)["ending"]
    assert e["kind"] == "cut_to_silence" and e["hard_cut"] is True


def test_ending_fade_out():
    dur = 7.5
    v = voice(dur, END_WORDS)
    b = bed(dur, v, END_WORDS, -10.0)
    t = t_axis(dur)
    b = b * np.clip(1.0 - (t - 5.0) / 2.5, 0.0, 1.0)
    e = measure(v + b, END_WORDS)["ending"]
    assert e["kind"] == "fade_out"
    assert 1.5 <= e["fade_s"] <= 3.5


def test_ending_sting():
    dur = 6.4
    v = voice(dur, END_WORDS)
    y = v + bed(dur, v, END_WORDS, -14.0) + hit(dur, 5.7, 0.3)
    e = measure(y, END_WORDS)["ending"]
    assert e["kind"] == "sting"
    assert e["sting_t"] == pytest.approx(5.7, abs=0.15)


def test_ending_voice_to_end():
    words = [(0.5, 1.3), (2.1, 2.9), (3.7, 6.0)]
    v = voice(6.0, words)
    e = measure(v, words)["ending"]
    assert e["kind"] == "voice_to_end"


# ------------------------------------------------------------------ 5. no bed

def test_no_bed():
    dur, words = 9.0, regular_words()
    res = measure(voice(dur, words), words)
    b = res["bed"]
    assert b["kind"] == "none" and b["duck_db"] is None and b["in_pauses_lu"] is None
    assert b["brightness_hz"] is None and all(v is None for v in b["contour_db"])


# ------------------------------------------------------------------ 6. riser

def test_riser_into_a_hit():
    dur = 9.0
    words = [(0.5, 1.3), (2.1, 2.9), (5.8, 6.6), (7.4, 8.2)]
    v = voice(dur, words)
    t = t_axis(dur)
    end_amp = 0.3 * 10 ** (-12 / 20)
    ramp = np.clip((t - 3.8) / 1.5, 0.0, 1.0)
    amp = end_amp * 10 ** (-15 * (1 - ramp) / 20)
    rise = hp_noise(dur, 3500, None, 9) * amp * ((t >= 3.8) & (t < 5.3))
    y = v + bed(dur, v, words, -16.0) + rise + hit(dur, 5.3, 0.3)
    res = measure(y, words)
    assert len(res["risers"]) == 1, res["risers"]
    assert "hit" in res["risers"][0]["into"]
    assert res["risers"][0]["rise_db"] >= 6


# ------------------------------------------------------------------ 7. dropout

def test_dropout_before_a_hit():
    dur, words = 9.0, regular_words(5, 0.4, 1.2)
    v = voice(dur, words)
    b = bed(dur, v, words, -14.0)
    t = t_axis(dur)
    d0 = words[2][1] + 0.25               # the bed goes away in the quiet gap after a word ...
    d1 = d0 + 0.5
    b[(t >= d0) & (t < d1)] = 0.0
    y = v + b + hit(dur, d1, 0.3)         # ... and comes back on a hit
    res = measure(y, words)
    assert len(res["dropouts"]) == 1, res["dropouts"]
    assert "hit" in res["dropouts"][0]["before"]
    assert res["hits"]["dropout_before_hit_share"] == 1.0


def test_pauses_in_speech_are_not_dropouts():
    """Voice-free frames only, against the bed's own level: a bed that stops with the voice has no dropouts, and a bed
    with no pause level (no bed) cannot drop out."""
    dur, words = 9.0, regular_words(5, 0.4, 1.2)
    v = voice(dur, words)
    res = measure(v + bed(dur, v, words, -14.0, 20.0), words)    # ducked 20 dB under every word
    assert res["dropouts"] == []
    assert measure(v, words)["dropouts"] == []


def test_union_with_vad_makes_pauses_voice_free(monkeypatch):
    """A word the transcript missed (the VAD hears it) is not a pause: the bed there is not read as the bed."""
    dur, words = 9.0, regular_words(5, 0.4, 1.2)
    v = voice(dur, words)
    extra = (words[1][1] + 0.1, words[1][1] + 1.0)         # speech in a gap, missing from the words
    v2 = v + voice(dur, [extra], seed=11)
    monkeypatch.setattr(sd, "speech_from_vad", lambda y, sr=SR: [extra] + words)
    res = measure(v2, words)
    assert res["bed"]["kind"] == "none"
    monkeypatch.setattr(sd, "speech_from_vad", lambda y, sr=SR: None)
    assert measure(v2, words)["bed"]["kind"] != "none"     # words alone read the missing speech as a bed


# ------------------------------------------------------------------ 8. contour

def test_contour_builds():
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    b = bed(dur, v, words, -16.0)
    b = b * np.where(t_axis(dur) >= 6.0, 2.0, 1.0)
    res = measure(v + b, words)["bed"]
    assert res["arc"] == "builds"
    assert len(res["contour_db"]) == 10 and len(res["energy_db"]) == 10


# ------------------------------------------------------------------ 9. the study: a reel on disk

def write_wav(path, y):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def test_measure_reel_writes_json(tmp_path, monkeypatch):
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    run = tmp_path / "reel-001"
    (run / "media").mkdir(parents=True)
    write_wav(run / "media" / "audio.wav", v + bed(dur, v, words, -14.0, 6.0))
    ws = [{"w": "w", "start": a, "end": b} for a, b in words]
    monkeypatch.setattr(media, "sources", lambda reel, runs=None: (run / "media" / "audio.wav", run / "media" / "small.mp4"))
    monkeypatch.setattr(media, "transcript_of", lambda r: {"words": ws})
    monkeypatch.setattr(media, "load_yamnet", lambda: None)
    monkeypatch.setattr(sd, "video_cuts", lambda video: [2.0, 4.0])
    res = sd.measure_reel("reel-001", runs=tmp_path, log=lambda *_: None)
    saved = json.loads((run / "sound_design.json").read_text(encoding="utf-8"))
    assert res["version"] == 1 and saved["version"] == 1 and "made" in saved
    assert saved["cuts"] == [2.0, 4.0] and saved["speech_source"] == "words"
    assert saved["bed"]["kind"] in ("ambience", "music")


# ------------------------------------------------------------------ fixes from the first real reel

def _riser_signal(hit_at=None):
    dur = 9.0
    words = [(0.5, 1.3), (2.1, 2.9), (5.8, 6.6), (7.4, 8.2)]
    v = voice(dur, words)
    t = t_axis(dur)
    ramp = np.clip((t - 3.8) / 1.5, 0.0, 1.0)
    amp = 0.3 * 10 ** (-12 / 20) * 10 ** (-15 * (1 - ramp) / 20)
    y = v + bed(dur, v, words, -16.0) + hp_noise(dur, 3500, None, 9) * amp * ((t >= 3.8) & (t < 5.3))
    if hit_at:
        y = y + hit(dur, hit_at, 0.3)
    return y, words


def test_riser_that_leads_nowhere_is_dropped():
    y, words = _riser_signal()                       # no hit, no cut, the next line is 0.5 s away
    assert measure(y, words)["risers"] == []
    res = measure(y, words, cuts=[5.3])              # a cut where it ends: it leads somewhere
    assert len(res["risers"]) == 1 and "cut" in res["risers"][0]["into"]


def test_inaudible_event_is_dropped(monkeypatch):
    dur, words = 9.0, regular_words(5, 0.4, 1.2)
    v = voice(dur, words)
    y = v + hit(dur, 3.3, 0.3)                        # a real hit at 3.3; nothing at all at 8.0
    monkeypatch.setattr(media, "sound", lambda *a, **k: {"sfx": [
        {"t": 3.2, "label": None, "score": None}, {"t": 8.2, "label": None, "score": None}]})
    ev = measure(y, words)["events"]
    assert [round(e["t"]) for e in ev] == [3]         # 3.2 is found by a window that reaches the hit; 8.2 is silence


def test_contour_ignores_a_dropout():
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    b = bed(dur, v, words, -16.0)
    t = t_axis(dur)
    b[(t >= 2.9) & (t < 3.9)] = 0.0                   # a 1 s dropout inside tenth 3 (2.7-3.6) and 4
    c = measure(v + b, words)["bed"]["contour_db"]
    assert c[3] is None or abs(c[3]) < 4, c


def test_hits_in_pauses_do_not_raise_the_bed_reading():
    dur, words = 9.0, regular_words(5, 0.4, 1.2)
    v = voice(dur, words)
    at = [words[i][1] + 0.8 for i in (1, 2, 3)]
    bd = bed(dur, v, words, -14.0)
    y = v + bd + sum(hit(dur, a, 0.8, length=0.4, seed=i) for i, a in enumerate(at))
    res = measure(y, words)
    assert len(res["events"]) >= 2
    assert res["bed"]["in_pauses_lu"] == pytest.approx(-14, abs=2.5)


def test_beat_confidence_is_peakiness():
    """Kicks make the autocorrelation peak stand far above the other tempi; a steady pad does not."""
    dur, words = 9.0, regular_words()
    v = voice(dur, words)
    b = bed(dur, v, words, -14.0)
    kick = measure(v + b + kicks(dur, 100.0), words)["bed"]["beat_confidence"]
    pad = measure(v + b, words)["bed"]["beat_confidence"]
    assert kick >= sd.BEAT_MIN * 1.5 and pad < sd.BEAT_MIN
