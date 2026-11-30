"""Chatterbox voices (decision 0055): the worker's text helpers, the take metadata, and voice.py routing with the
worker stubbed (the real one needs tools/chatterbox/.venv and minutes per take)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from reelgen import chatterbox, cli, voice
from reelgen.config import ROOT
from reelgen.job import WORK, Job

sys.path.insert(0, str(ROOT / "tools" / "chatterbox"))
import textprep  # noqa: E402


# ---------------------------------------------------------------- worker text helpers
def test_aligner_words_are_what_the_voice_says():
    assert textprep.aligner_word("40") == "forty"
    assert textprep.aligner_word("1987.") == "nineteeneightyseven"
    assert textprep.aligner_word("2005") == "twothousandfive"
    assert textprep.aligner_word("Don’t!") == "don't"
    assert textprep.aligner_word("...") == "" and textprep.aligner_word("-") == ""


def test_judge_catches_skipped_and_garbled_takes():
    assert textprep.judge(150, 10.0, 0.9, 0.9) == (True, "")
    assert not textprep.judge(270, 10.0, 0.9, 0.9)[0], "27 letters/s: words squeezed, the take skipped some"
    assert not textprep.judge(40, 10.0, 0.9, 0.9)[0], "4 letters/s: stretched over babble"
    assert not textprep.judge(150, 10.0, 0.22, 0.9)[0], "last words don't match"
    assert not textprep.judge(150, 10.0, 0.9, 0.59)[0], "words said wrong"
    assert not textprep.judge(10, 0.0, 1, 1)[0]


def test_word_times_fill_unaligned_words_between_neighbours():
    out = textprep.word_times(4, {0: (0.0, 0.5, 0.9), 2: (1.0, 1.4, 0.8), 3: (1.5, 2.0, 0.95)}, 2.5)
    assert [w["start"] for w in out] == [0.0, 0.5, 1.0, 1.5]
    assert out[1] == {"start": 0.5, "end": 1.0, "score": 0.0}
    assert len(textprep.word_times(3, {}, 3.0)) == 3


def test_chunks_keep_whole_sentences_and_every_word():
    text = " ".join(["This is sentence number %d, and it goes on a while." % k for k in range(12)])
    parts = textprep.chunks(text, limit=120)
    assert [w for p in parts for w in p] == textprep.words(text)
    assert all(p[-1].endswith(".") for p in parts) and len(parts) > 1
    assert all(len(" ".join(p)) <= 120 for p in parts)
    assert textprep.chunks("one short line") == [["one", "short", "line"]]


# ---------------------------------------------------------------- reelgen side
def test_clean_text_language_and_settings():
    assert chatterbox.clean_text("[whispers] Don't  open [slower, tense] it.") == "Don't open it."
    assert chatterbox.language_of("नमस्ते दोस्तों") == "hi" and chatterbox.language_of("Hello there") == "en"
    s = chatterbox.settings({"chatterbox_cfg_weight": "0.4", "chatterbox_seed": "bad"})
    assert s["cfg_weight"] == 0.4 and s["seed"] == chatterbox.DEFAULTS["seed"]


def test_the_three_narrator_voices_have_recordings():
    for name in ("echo", "puck", "michael"):
        assert chatterbox.reference_path(f"chatterbox:{name}").is_file()
    assert chatterbox.reference_path("chatterbox:builtin") is None
    with pytest.raises(Exception, match="no Chatterbox voice"):
        chatterbox.reference_path("chatterbox:nobody")


def test_work_item_key_follows_text_take_and_voice(tmp_path):
    a = chatterbox.work_item("chatterbox:echo", "Hello there.", 0, {}, tmp_path / "take_s1_0-1")
    assert a["mp3"].name == "take_s1_0-1.wav" and a["meta"].name == "take_s1_0-1.json"
    assert a["chatterbox"]["language"] == "en" and a["chatterbox"]["reference"].endswith("echo.flac")
    same = chatterbox.work_item("chatterbox:echo", "[whispers] Hello there.", 0, {}, tmp_path / "x")
    assert same["key"] == a["key"], "an audio tag Chatterbox can't use doesn't re-voice the take"
    retake = chatterbox.work_item("chatterbox:echo", "Hello there.", 1, {}, tmp_path / "x")
    assert retake["key"] != a["key"] and retake["chatterbox"]["seed"] == a["chatterbox"]["seed"] + 10_000
    assert chatterbox.work_item("chatterbox:puck", "Hello there.", 0, {}, tmp_path / "x")["key"] != a["key"]


def test_alignment_round_trips_through_voice_words():
    words = [{"w": "Never", "start": 0.1, "end": 0.5}, {"w": "open", "start": 0.6, "end": 0.9},
             {"w": "it.", "start": 1.0, "end": 1.3}]
    back = voice.alignment_words(chatterbox.alignment_from_words(words))
    assert [w["w"] for w in back] == ["Never", "open", "it."]
    assert [(w["start"], w["end"]) for w in back] == [(0.1, 0.5), (0.6, 0.9), (1.0, 1.3)]


# ---------------------------------------------------------------- routing (worker stubbed)
@pytest.fixture
def job():
    j = Job(id="pytest-chatterbox")
    shutil.rmtree(j.dir, ignore_errors=True)
    j.dir.mkdir(parents=True)
    yield j
    shutil.rmtree(j.dir, ignore_errors=True)


@pytest.fixture
def fake_worker(monkeypatch):
    """Stands in for speak.py: a 1 s tone per take, its words spread evenly over it."""
    calls = []

    def run(jobs, log=None, on_done=None):
        calls.append(jobs)
        out = {}
        for j in jobs:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=200:d=1.0", "-ar", "24000",
                            j["out"]], check=True)
            ws = j["text"].split()
            res = {"out": j["out"], "seconds": 1.0, "tries": 1, "seed": j["seed"], "ok": True, "why": "",
                   "words": [{"w": w, "start": k / len(ws), "end": (k + 1) / len(ws), "score": 0.9}
                             for k, w in enumerate(ws)]}
            out[j["out"]] = res
            if on_done:
                on_done(res)
        return out

    monkeypatch.setattr(chatterbox, "run_worker", run)
    monkeypatch.setattr(voice, "_tts_request", lambda *a, **k: pytest.fail("ElevenLabs must not be called"))
    return calls


PART = {"language": "english", "scenes": [
    {"id": "s1", "lines": [
        {"speaker": "narrator", "hinglish": "My grandfather kept one rule.", "devanagari": "My grandfather kept one rule."},
        {"speaker": "narrator", "hinglish": "Never open the cellar door.", "devanagari": "Never open the cellar door."}]},
    {"id": "s2", "voice_note": "slower, tense", "lines": [
        {"speaker": "narrator", "hinglish": "Then we heard knocking.", "devanagari": "Then we heard knocking."}]}]}


def test_an_english_part_is_read_by_chatterbox_in_one_batch(job, fake_worker):
    cfg = {"narrator_voice_id": "ELEVEN", "narrator_voice_by_language": {"english": "chatterbox:echo"}, "fps": 30,
           "voice_take": "scene"}
    res = voice.synthesize_part(job, cfg, json.loads(json.dumps(PART)))
    assert len(fake_worker) == 1 and len(fake_worker[0]) == 2, "one worker run, one take per scene"
    assert fake_worker[0][1]["text"] == "Then we heard knocking.", "the scene direction isn't read aloud"
    assert res["chars_billed"] == 0 and res["cache_hits"] == 0 and res["models"] == ["chatterbox"]
    words = json.loads((job.dir / "words.json").read_text())
    assert [w["w"] for w in words["words"]][:5] == ["My", "grandfather", "kept", "one", "rule."]
    assert len(words["words"]) == 14 and words["source"] == "chatterbox forced alignment"
    lines = json.loads((job.dir / "lines.json").read_text())
    assert [ln["voice"] for ln in lines] == ["chatterbox:echo"] * 3
    assert lines[0]["end"] <= lines[1]["start"] < lines[1]["end"] <= lines[2]["start"]
    meta = json.loads((job.dir / "voice" / "take_s1_0-1.json").read_text())
    assert meta["voice_id"] == "chatterbox:echo" and meta["checked"] is True

    again = voice.synthesize_part(job, cfg, json.loads(json.dumps(PART)))
    assert len(fake_worker) == 1 and again["cache_hits"] == 2, "saved takes are reused"


def test_line_mode_routes_too(job, fake_worker):
    cfg = {"narrator_voice_id": "chatterbox:michael", "fps": 30, "voice_take": "line"}
    res = voice.synthesize_part(job, cfg, json.loads(json.dumps(PART)))
    assert len(fake_worker[0]) == 3 and res["lines"] == 3 and res["chars_billed"] == 0


# ---------------------------------------------------------------- preflight
@pytest.fixture
def story(monkeypatch):
    sid = "pytest-chatterbox-story"
    for k in ("ANTHROPIC_API_KEY", "FREESOUND_API_KEY"):
        monkeypatch.setenv(k, "k")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_env", lambda: None)
    (WORK / sid).mkdir(parents=True, exist_ok=True)
    (WORK / sid / "script.json").write_text(json.dumps({"language": "english", "parts": [{"part": 1, **PART}]}))
    yield sid
    shutil.rmtree(WORK / sid, ignore_errors=True)


def test_preflight_needs_no_elevenlabs_key_when_chatterbox_reads_everything(story):
    j = Job(id="x", bible="b.json", extra={"story": story, "part": 1, "scenes": None})
    local = {"narrator_voice_id": "ELEVEN", "narrator_voice_by_language": {"english": "chatterbox:echo"}}
    assert not any("ELEVENLABS" in p for p in cli.preflight(j, local, ["audio"]))
    assert any("ELEVENLABS" in p for p in cli.preflight(j, {"narrator_voice_id": "ELEVEN"}, ["audio"]))


def test_library_lists_the_chatterbox_voices(tmp_path, monkeypatch):
    from reelgen.studio import library, voices
    monkeypatch.setattr(library, "LIB", tmp_path / "library")
    monkeypatch.setattr(library, "load_config", lambda: {"narrator_voice_by_language": {"english": "chatterbox:echo"}})
    entries = library.harvest_voices(tmp_path / "library", [])
    assert {"chatterbox-echo", "chatterbox-puck", "chatterbox-michael"} <= set(entries)
    echo = entries["chatterbox-echo"].item
    assert "default" in echo["tags"] and echo["audio"].endswith("/chatterbox-echo/sample.mp3")
    assert (tmp_path / "library" / "voices" / "chatterbox-echo" / "sample.mp3").is_file()
    library._finalize(tmp_path / "library", "voices", entries)
    item = library.get_item("voices", "chatterbox-puck")
    assert voices.voice_id_of(item) == "chatterbox:puck" and voices.elevenlabs_id(item) is None
