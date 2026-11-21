"""Sound, voice and movement of a reel (game/media.py), on synthetic audio and frames."""
import json
import shutil
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import media as M
from test_runner import Fake, env, play, run  # noqa: F401  (the runner's fixtures, for the clean-up test)

SR = 16000
HAVE_MODEL = M.load_yamnet() is not None


# ---------------------------------------------------------------- synthetic audio

def tone(hz, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    y = amp * np.sin(2 * np.pi * hz * t)
    ramp = min(len(y) // 2, int(0.03 * SR))          # a voice does not start or stop in one sample
    y[:ramp] *= np.linspace(0, 1, ramp)
    y[len(y) - ramp:] *= np.linspace(1, 0, ramp)
    return y.astype(np.float32)


# word, start, end, hz, amplitude
SPEC = [("one", 0.5, 1.0, 150, 0.05), ("two", 1.2, 1.7, 150, 0.05), ("three", 1.9, 2.4, 150, 0.05),
        ("four", 2.6, 3.1, 300, 0.4), ("five", 3.3, 3.8, 150, 0.05), ("six", 4.6, 5.1, 150, 0.05)]
WORDS = [{"w": w, "start": a, "end": b} for w, a, b, _, _ in SPEC]
CLICKS = [5.6, 6.2]
DUR = 7.0


def make_audio(bed=0.005):
    y = tone(220, DUR, bed)                                   # a quiet sine bed (music-like)
    for _, a, b, hz, amp in SPEC:
        y[int(a * SR):int(b * SR)] += tone(hz, b - a, amp)
    rng = np.random.default_rng(1)
    for c in CLICKS:
        i = int(c * SR)
        y[i:i + 80] += (rng.uniform(-1, 1, 80) * 0.6).astype(np.float32)
    return y


def write_wav(path, y, sr=48000):
    t = np.arange(int(len(y) / SR * sr)) / sr
    y = np.interp(t, np.arange(len(y)) / SR, y)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())


ANATOMY = {"read": {"turns": [{"t": 5.5, "kind": "x", "what": ""}, {"t": 3.0, "kind": "x", "what": ""}],
                    "payoff": {"t": 4.6}, "beats": [{"t0": 0.0, "t1": 3.0}, {"t0": 6.2, "t1": 7.0}]}}


def test_speech_intervals_are_a_union():
    got = M.speech_intervals([{"w": "a", "start": 1, "end": 2}, {"w": "b", "start": 1.5, "end": 3},
                              {"w": "c", "start": 4, "end": 5}])
    assert got == [(1, 3), (4, 5)]


def test_effects_are_onsets_that_are_not_words_starting():
    got = M.sound(make_audio(), WORDS, ANATOMY, yam=None)
    ts = [e["t"] for e in got["sfx"]]
    assert len(ts) == 2 and all(abs(t - c) < 0.1 for t, c in zip(ts, CLICKS))
    assert got["sfx_per_10s"] == pytest.approx(10 * 2 / DUR, abs=0.01)
    assert got["speech_share"] == pytest.approx(3.0 / DUR, abs=0.01)
    assert 0.0 < got["silence_share"] < 1.0
    assert got["hit_on_turn_share"] == 0.5            # the turn at 5.5 has a click at 5.6; the one at 3.0 has none
    assert got["hit_on_beat_share"] == 0.5
    assert got["music_share"] is None and got["sfx_labels"] is None and got["yamnet"] is False


def test_effects_without_anatomy_have_no_turn_share():
    got = M.sound(make_audio(), WORDS, None, yam=None)
    assert got["hit_on_turn_share"] is None


@pytest.mark.skipif(not HAVE_MODEL, reason="the YAMNet model is not installed")
def test_sound_names_with_yamnet():
    got = M.sound(make_audio(), WORDS, ANATOMY, yam=M.load_yamnet())
    assert got["yamnet"] is True and 0.0 <= got["music_share"] <= 1.0
    assert all(e["label"] is None or isinstance(e["label"], str) for e in got["sfx"])
    assert sum(got["sfx_labels"].values()) == sum(1 for e in got["sfx"] if e["label"])
    assert isinstance(got["music_labels"], list) and len(got["music_labels"]) <= 5
    assert "Music" not in got["music_labels"]
    assert got["top_classes"]


def test_yin_finds_the_pitch():
    for hz in (100, 150, 250, 380):
        assert M.yin_pitch(tone(hz, 1024 / SR, 0.2)) == pytest.approx(hz, rel=0.03)
    assert M.yin_pitch(np.zeros(1024, dtype=np.float32)) is None
    assert M.yin_pitch((np.random.default_rng(0).uniform(-1, 1, 1024) * 0.2).astype(np.float32)) is None


def test_voice_loudness_pitch_emphasis_pauses():
    got = M.voice(make_audio(), WORDS, ANATOMY)
    by = {p["w"]: p for p in got["per_word"]}
    assert by["one"]["hz"] == pytest.approx(150, rel=0.03) and by["four"]["hz"] == pytest.approx(300, rel=0.03)
    assert by["four"]["db"] - by["one"]["db"] > 15
    assert got["pitch_median_hz"] == pytest.approx(150, rel=0.03)
    assert got["pitch_range_st"] > 0 and got["loudness_range_db"] > 5
    assert [e["word"] for e in got["emphasised"]] == ["four"]
    assert got["emphasis_per_10s"] == pytest.approx(10 / DUR, abs=0.01)
    assert got["pauses"] == 1                          # 3.8 -> 4.6 is the only gap over 0.4 s
    assert got["pause_before_payoff_s"] == pytest.approx(0.8, abs=0.01)
    assert len(got["speed_by_third"]) == 3 and all(v > 0 for v in got["speed_by_third"])


def test_voice_without_anatomy_or_words():
    assert M.voice(make_audio(), WORDS)["pause_before_payoff_s"] is None
    empty = M.voice(make_audio(), [])
    assert empty["words"] == 0 and empty["pitch_median_hz"] is None and empty["speed_by_third"] is None


def test_measure_reads_a_wav_and_a_video(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    import subprocess
    wav = tmp_path / "audio.wav"
    write_wav(wav, make_audio())
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=96x160:d=2:r=12",
                    "-pix_fmt", "yuv420p", str(mp4)], check=True)
    got = M.measure(wav, mp4, {"words": WORDS}, ANATOMY)
    assert set(got) == {"sound", "voice", "movement"}
    assert got["voice"]["pitch_median_hz"] == pytest.approx(150, rel=0.05)
    assert got["movement"]["seconds"] >= 1


# ---------------------------------------------------------------- synthetic frames

H, W = 320, 180


def noise(seed):
    rng = np.random.default_rng(seed)
    f = np.fft.fft2(rng.standard_normal((H, W)))
    fy, fx = np.fft.fftfreq(H)[:, None], np.fft.fftfreq(W)[None, :]
    img = np.real(np.fft.ifft2(f * np.exp(-(fx ** 2 + fy ** 2) * 800)))
    return (128 + 50 * img / img.std()).astype(np.float32).clip(0, 255)


def zoomed(img, factor):
    """The picture seen closer: its centre cropped (1/factor of it) and blown up (factor > 1 is a zoom in)."""
    w, h = W / factor, H / factor
    box = ((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2)
    return np.asarray(Image.fromarray(img, "F").resize((W, H), Image.BILINEAR, box=box), dtype=np.float32)


def test_a_pan_is_a_pan():
    a = noise(1)
    got = M.label_step(a, np.roll(a, 5, axis=1))
    assert got["label"] == "pan" and got["tx"] == pytest.approx(5 / W, abs=0.004)


def test_zoom_in_and_out_have_a_direction():
    a = noise(2)
    assert M.label_step(a, zoomed(a, 1.03))["label"] == "zoom_in"
    assert M.label_step(zoomed(a, 1.03), a)["label"] == "zoom_out"


def test_a_cut_and_a_still():
    assert M.label_step(noise(3), noise(4))["label"] == "cut"
    a = noise(5)
    assert M.label_step(a, a.copy())["label"] == "still"
    assert M.label_step(a, a + 3.0)["label"] in ("moving", "still")      # a brightness drift is not camera motion


def test_movement_per_second():
    a, b = noise(6), noise(7)
    frames = [a] * 7                                                      # second 0: still
    frames += [np.roll(b, 5 * k, axis=1) for k in range(13)]              # one cut step, then a long pan
    c = noise(8)
    frames += [zoomed(c, 1.03 ** k) for k in range(1, 15)]                # a cut into a long zoom
    got = M.movement(frames)
    assert got["labels"][0] == "still" and got["labels"][1] == "cut"
    assert "pan" in got["labels"] and "zoom_in" in got["labels"]
    assert got["cuts_per_10s"] > 0 and got["zooms_per_10s"] > 0 and got["pans_per_10s"] > 0
    assert 0 < got["camera_move_share"] <= 1 and 0 < got["still_share"] < 1 and got["mean_motion"] > 0
    assert len(got["labels"]) == got["seconds"]


def _step(label, scale=0.0, tx=0.0, diff=3.0):
    return {"label": label, "scale": scale, "tx": tx, "ty": 0.0, "diff": diff}


def test_a_zoom_that_flickers_is_one_zoom():
    labels = ["zoom_in", "zoom_in", "moving", "zoom_in", "zoom_in", "zoom_in", "pan", "zoom_in", "zoom_in"]
    steps = [_step(l, 0.008) for l in labels]
    cats = M._smooth(list(labels))
    runs = M._camera_runs(cats, steps)
    assert [r[0] for r in runs] == ["zoom_in"]            # one move, not three runs
    assert runs[0][1:] == (0, len(labels) - 1)


def test_one_step_blips_and_tiny_drifts_are_not_camera_moves():
    labels = ["still", "zoom_in", "still", "still", "pan", "still"]
    assert M._camera_runs(M._smooth(labels), [_step(l, 0.01, 0.02) for l in labels]) == []
    slow = ["zoom_out"] * 4                                # four steps, but only 0.4% in all
    assert M._camera_runs(slow, [_step("zoom_out", -0.001) for _ in slow]) == []
    two_dirs = ["zoom_in", "zoom_in", "zoom_out", "zoom_out"]
    assert [r[0] for r in M._camera_runs(two_dirs, [_step(l, 0.01 if l == "zoom_in" else -0.01)
                                                    for l in two_dirs])] == ["zoom_in", "zoom_out"]


def test_flickering_frames_count_one_zoom_not_many():
    c = noise(11)
    frames = [zoomed(c, 1.02 ** k) for k in range(1, 16)]
    frames[7] = np.roll(frames[7], 9, axis=0)               # one frame jumps sideways mid-zoom: phase correlation flickers
    got = M.movement(frames)
    assert got["zooms_per_10s"] <= 10 * 2 / (14 / M.FPS)    # at most two runs; the old per-step count would be higher


def test_a_cut_is_a_spike_not_a_dark_scene_change():
    base = [noise(20)] * 6
    # a low-contrast cut: new picture only 12 grey levels different on average, in a clip that is otherwise still
    other = np.clip(base[0] + 14.0 * np.sign(noise(21) - 128), 0, 255)
    frames = base + [other] * 6
    assert M.find_cuts([float(np.abs(a - b).mean()) for a, b in zip(frames, frames[1:])]) == [5]
    # steady fast animation (every step differs by ~12) has no spike, so no cut
    assert M.find_cuts([12.0] * 20) == []
    # a cut that smears over two steps is one cut
    assert M.find_cuts([1, 1, 1, 1, 18, 14, 1, 1, 1, 1, 1, 1]) == [4]
    assert M.find_cuts([1.0] * 12 + [90.0, 1.0] * 1 + [1.0] * 4) == [12]


def test_speech_alone_has_no_effects_and_a_hit_between_words_is_one():
    y = tone(150, DUR, 0.0)
    for _, a, b, hz, amp in SPEC:
        y[int(a * SR):int(b * SR)] += tone(hz, b - a, max(amp, 0.2))      # loud syllable-like words, no pauses filled
    speech = M.speech_intervals(WORDS)
    assert M.onsets(y, speech=speech) == [] or all(any(abs(t - w["start"]) <= M.WORD_START_GUARD for w in WORDS)
                                                   for t in M.onsets(y, speech=speech))
    got = M.sound(y, WORDS, None, yam=None)
    assert got["sfx"] == [] and got["sfx_per_10s"] == 0.0
    y2 = y.copy()
    rng = np.random.default_rng(3)
    y2[int(4.0 * SR):int(4.0 * SR) + 400] += (rng.uniform(-1, 1, 400) * 0.8).astype(np.float32)   # a hit in the 3.8-4.6 gap
    got2 = M.sound(y2, WORDS, None, yam=None)
    assert len(got2["sfx"]) == 1 and abs(got2["sfx"][0]["t"] - 4.0) < 0.1


def test_a_quiet_breath_in_a_pause_is_not_an_effect():
    y = make_audio()
    rng = np.random.default_rng(4)
    i = int(4.0 * SR)
    y[i:i + 3200] += (rng.uniform(-1, 1, 3200) * 0.002).astype(np.float32)   # far below the voice
    ts = [e["t"] for e in M.sound(y, WORDS, None, yam=None)["sfx"]]
    assert all(abs(t - 4.0) > 0.3 for t in ts)


@pytest.mark.skipif(not HAVE_MODEL, reason="the YAMNet model is not installed")
def test_yamnet_effects_are_merged_and_not_counted_twice():
    yam = M.load_yamnet()
    assert "Whoosh, swoosh, swish" in yam.names and "Whoosh, swoosh, swish" in M.EFFECT_CLASS_NAMES
    y = make_audio()
    hits = M.yamnet_effects(y, yam)
    assert all({"t", "label", "score"} <= set(h) for h in hits) and all(h["score"] >= M.YAMNET_EFFECT_SCORE for h in hits)
    assert all(b["t"] - a["t"] > 0.5 for a, b in zip(hits, hits[1:]))          # merged within half a second
    ts = [e["t"] for e in M.sound(y, WORDS, None, yam)["sfx"]]
    assert all(b - a > M.EFFECT_DEDUPE for a, b in zip(ts, ts[1:]))            # no effect counted twice
    assert M.yamnet_effects(np.zeros(100, dtype=np.float32), yam) == []


def test_all_force_remeasures_from_kept_media(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    import subprocess
    runs = tmp_path / "runs"
    media = runs / "reel-001" / "media"
    media.mkdir(parents=True)
    write_wav(media / "audio.wav", make_audio())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=96x160:d=2:r=12",
                    "-pix_fmt", "yuv420p", str(media / "small.mp4")], check=True)
    (runs / "reel-001" / "vault").mkdir()                     # no breakdown any more: the words come from pieces.json
    (runs / "reel-001" / "vault" / "pieces.json").write_text(
        json.dumps({"pieces": [{"words": WORDS[:3]}, {"words": WORDS[3:]}]}))
    monkeypatch.setattr(M, "RUNS", runs)
    out = runs / "reel-001" / "media.json"
    monkeypatch.setattr("sys.argv", ["media.py", "all"])
    M.main()
    out.write_text('{"old": true}')
    M.main()
    assert out.read_text() == '{"old": true}'                 # without --force it is left alone
    monkeypatch.setattr("sys.argv", ["media.py", "all", "--force"])
    M.main()
    again = json.loads(out.read_text())
    assert again["version"] == 1 and again["voice"]["words"] == len(WORDS)


# ---------------------------------------------------------------- run folder, clean-up, CLI

def test_cleanup_keeps_audio_and_a_small_video(env, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    job_id = play(env, monkeypatch, Fake())
    job = run(env, job_id)
    assert job["status"] == "done"
    media = env["runs"] / job["reel"] / "media"
    assert (media / "audio.wav").stat().st_size > 1000
    assert (media / "small.mp4").stat().st_size > 100
    assert not env["video"].exists()
    import av
    with av.open(str(media / "small.mp4")) as c:
        s = c.streams.video[0]
        assert s.codec_context.width == 360 and not c.streams.audio


def test_write_and_all(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    import subprocess
    runs = tmp_path / "runs"
    bd = tmp_path / "bd"
    bd.mkdir()
    (bd / "transcript.json").write_text(json.dumps({"words": WORDS}))
    write_wav(bd / "audio.wav", make_audio())
    vid = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=96x160:d=2:r=12",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    for r in ("reel-001", "reel-002"):
        (runs / r / "vault").mkdir(parents=True)
        (runs / r / "vault" / "reel.json").write_text(json.dumps({"breakdown": str(bd), "video": str(vid)}))
    (runs / "reel-003" / "vault").mkdir(parents=True)             # no audio or video left: skipped
    (runs / "reel-003" / "vault" / "reel.json").write_text(json.dumps({"breakdown": str(tmp_path / "gone")}))
    monkeypatch.setattr(M, "RUNS", runs)
    res = M.write("reel-001", runs, log=lambda *_: None)
    saved = json.loads((runs / "reel-001" / "media.json").read_text())
    assert saved["version"] == 1 and saved["made"] and set(saved) == {"version", "made", "sound", "voice", "movement"}
    assert saved["voice"]["words"] == len(WORDS) and res["movement"]["labels"]
    with pytest.raises(RuntimeError):
        M.write("reel-003", runs)
    monkeypatch.setattr("sys.argv", ["media.py", "all"])
    M.main()
    assert (runs / "reel-002" / "media.json").exists() and not (runs / "reel-003" / "media.json").exists()
