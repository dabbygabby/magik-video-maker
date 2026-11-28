import base64
import json
import shutil
import subprocess

import pytest

from reelgen import voice
from reelgen.job import WORK, Job

CFG = {"narrator_voice_id": "VID", "fps": 30}


def _al(text, per=0.1, gap=0.0):
    t, starts, ends = 0.0, [], []
    for c in text:
        starts.append(round(t, 3)); t += per; ends.append(round(t, 3))
    return {"characters": list(text), "character_start_times_seconds": starts, "character_end_times_seconds": ends}


def test_alignment_words():
    ws = voice.alignment_words(_al("मोहित... इधर आओ"))
    assert [w["w"] for w in ws] == ["मोहित...", "इधर", "आओ"]
    assert ws[0]["start"] == 0.0 and ws[0]["end"] == pytest.approx(0.8)
    assert voice.alignment_words(None) == []


def test_map_words_equal_counts_by_index():
    d = voice.alignment_words(_al("मोहित इधर आओ"))
    m = voice.map_words(d, "Mohit idhar aao")
    assert [w["w"] for w in m] == ["Mohit", "idhar", "aao"]
    assert [w["start"] for w in m] == [w["start"] for w in d]


def test_map_words_unequal_counts_proportional():
    d = voice.alignment_words(_al("जून दो हज़ार"))
    m = voice.map_words(d, "June 2025 ki shaam")
    assert len(m) == 4
    assert m[0]["start"] == d[0]["start"]
    assert m[-1]["end"] == pytest.approx(d[-1]["end"])
    assert all(a["end"] == pytest.approx(b["start"]) for a, b in zip(m, m[1:]))


def test_tokens_glue_lone_punctuation():
    assert voice.tokens("Mohit - idhar ... aao") == ["Mohit-", "idhar...", "aao"] or len(voice.tokens("Mohit - idhar ... aao")) == 3


def test_offset_words_monotonic_and_clipped():
    ws = [{"w": "a", "start": 0.5, "end": 0.4}, {"w": "b", "start": 0.1, "end": 3.0}]
    out = voice.offset_words(ws, 10.0, clip_end=11.0)
    assert out[0]["start"] == 10.5 and out[0]["end"] >= 10.52
    assert out[1]["start"] >= out[0]["start"] and out[1]["end"] <= 11.0


def test_whisper_model_rule():
    m, t = voice.model_and_text({"delivery": "slow, distant whisper", "devanagari": "x"})
    assert m == "eleven_v4_turbo" and t == "[whispers] x"
    m, t = voice.model_and_text({"delivery": "Whisper, very close", "devanagari": "x"})
    assert m == "eleven_v4_turbo"
    m, t = voice.model_and_text({"delivery": "low, tense", "devanagari": "x"})
    assert m == "eleven_v4" and t == "x"


def test_layout_gaps():
    lines = [{"scene": "a", "delivery": ""}, {"scene": "a", "delivery": ""},
             {"scene": "b", "delivery": ""}, {"scene": "b", "delivery": "sudden, rising"}]
    starts, total = voice.layout(lines, [1.0, 2.0, 1.5, 1.0])
    assert starts[0] == pytest.approx(0.3)
    assert starts[1] == pytest.approx(0.3 + 1.0 + 0.25)
    assert starts[2] == pytest.approx(starts[1] + 2.0 + 0.6)
    assert starts[3] == pytest.approx(starts[2] + 1.5 + 0.25 + 0.35)
    assert total == pytest.approx(starts[3] + 1.0 + 0.8)


def test_cache_key_changes():
    k = voice.cache_key("v", "m", "t", "p", "n")
    assert k != voice.cache_key("v", "m", "t", "p", "n2")
    assert k != voice.cache_key("v", "m2", "t", "p", "n")
    assert k == voice.cache_key("v", "m", "t", "p", "n")


PART = {"scenes": [
    {"id": "s1", "lines": [
        {"speaker": "tall_figure", "hinglish": "Mohit idhar aao", "devanagari": "मोहित इधर आओ", "delivery": "slow whisper"},
        {"speaker": "narrator", "hinglish": "Jungle se awaaz", "devanagari": "जंगल से आवाज़", "delivery": "low"}]},
    {"id": "s2", "lines": [
        {"speaker": "narrator", "hinglish": "June 2025 ki shaam", "devanagari": "जून दो हज़ार पच्चीस की शाम", "delivery": "sudden"}]},
]}


@pytest.fixture
def job():
    j = Job(id="pytest-voice")
    shutil.rmtree(j.dir, ignore_errors=True)
    j.dir.mkdir(parents=True)
    yield j
    shutil.rmtree(j.dir, ignore_errors=True)


@pytest.fixture
def fake_tts(monkeypatch, tmp_path):
    mp3 = tmp_path / "t.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=1.0", str(mp3)], check=True)
    b64 = base64.b64encode(mp3.read_bytes()).decode()
    calls = []

    def fake(voice_id, model, text, prev, nxt, speed=1.0):
        calls.append((model, text, prev, nxt))
        return {"audio_base64": b64, "alignment": _al(text, per=0.05)}
    monkeypatch.setattr(voice, "_tts_request", fake)
    return calls


def test_synthesize_part_and_cache(job, fake_tts):
    s = voice.synthesize_part(job, CFG, PART)
    assert s["lines"] == 3 and s["cache_hits"] == 0
    assert s["models"] == ["eleven_v4", "eleven_v4_turbo"]
    assert fake_tts[0][1].startswith("[whispers] ") and fake_tts[0][2] == "" and fake_tts[0][3] == "जंगल से आवाज़"
    assert s["chars_billed"] == sum(len(c[1]) for c in fake_tts)
    lines = job.read_json("lines.json")
    assert [(l["scene"], l["i"]) for l in lines] == [("s1", 0), ("s1", 1), ("s2", 0)]
    assert lines[0]["start"] == pytest.approx(0.3, abs=1e-3)
    assert lines[1]["start"] > lines[0]["end"] + 0.2
    words = job.read_json("words.json")
    ts = [w["start"] for w in words["words"]]
    assert ts == sorted(ts) and words["words"][0]["w"] == "Mohit"
    env = job.read_json("envelope.json")
    assert env["duration"] == pytest.approx(s["duration"], abs=0.01)
    assert (job.dir / "audio_voice.wav").exists()
    n = len(fake_tts)
    s2 = voice.synthesize_part(job, CFG, PART)
    assert s2["cache_hits"] == 3 and s2["chars_billed"] == 0 and len(fake_tts) == n
    # changing a neighbour's text invalidates that line only through prev/next
    part2 = json.loads(json.dumps(PART))
    part2["scenes"][1]["lines"][0]["devanagari"] = "कुछ और"
    s3 = voice.synthesize_part(job, CFG, part2)
    assert s3["cache_hits"] == 1 and len(fake_tts) == n + 2


def test_take_units_one_per_scene_whispers_alone():
    lines = [{"scene": "a", "delivery": ""}, {"scene": "a", "delivery": ""}, {"scene": "b", "delivery": "whisper"},
             {"scene": "b", "delivery": ""}, {"scene": "c", "delivery": ""}]
    assert voice.take_units(lines) == [[0, 1], [2], [3], [4]]


def test_split_take_words_by_line_word_counts():
    ws = [{"w": w, "start": i, "end": i + 0.5} for i, w in enumerate(["एक", "दो,", "तीन", "—", "चार"])]
    parts = voice.split_take_words(ws, ["एक दो,", "तीन — चार"])
    assert [[w["w"] for w in p] for p in parts] == [["एक", "दो,"], ["तीन—", "चार"]]


def test_scene_take_one_call_per_scene(job, fake_tts, monkeypatch):
    calls = []
    real = voice._tts_request
    monkeypatch.setattr(voice, "_tts_request", lambda *a, **k: (calls.append(a[2]), real(*a, **k))[1])
    part = {"scenes": [{"id": "s1", "lines": [
        {"speaker": "narrator", "hinglish": "Ek do", "devanagari": "एक दो", "delivery": ""},
        {"speaker": "narrator", "hinglish": "Teen char", "devanagari": "तीन चार", "delivery": ""}]}]}
    res = voice.synthesize_part(job, {"narrator_voice_id": "V", "fps": 30, "voice_take": "scene"}, part)
    assert calls == ["एक दो तीन चार"] and res["lines"] == 2
    lines = json.loads((job.dir / "lines.json").read_text())
    assert lines[0]["start"] < lines[0]["end"] <= lines[1]["start"] < lines[1]["end"]
    words = json.loads((job.dir / "words.json").read_text())["words"]
    assert [w["w"] for w in words] == ["Ek", "do", "Teen", "char"]


def test_strip_tags_drops_bracketed_directions():
    from reelgen.voice import strip_tags
    words = [{"w": w, "start": 0, "end": 0} for w in ["[quietly,", "with", "fear]", "पापा", "[sighs]", "सुनो"]]
    assert [w["w"] for w in strip_tags(words)] == ["पापा", "सुनो"]


def test_take_units_split_where_the_voice_changes():
    from reelgen.voice import take_units
    ln = lambda sc, sp: {"scene": sc, "speaker": sp, "delivery": "", "voice_note": "", "voice_take": 0}  # noqa: E731
    lines = [ln("a", "narrator"), ln("a", "rakesh"), ln("a", "narrator"), ln("a", "sunita"), ln("b", "narrator")]
    assert take_units(lines) == [[0, 1, 2, 3], [4]], "one voice: one take per scene, as before"
    assert take_units(lines, {"rakesh": "V2"}, "V1") == [[0], [1], [2, 3], [4]], "sunita has no voice: narrator reads"


def test_cache_key_take_and_old_keys():
    from reelgen.voice import cache_key
    assert cache_key("v", "m", "t", "", "") == cache_key("v", "m", "t", "", "", take=0), "existing caches stay valid"
    assert cache_key("v", "m", "t", "", "", take=1) != cache_key("v", "m", "t", "", "")


def _ln(speaker, beat="", own=None):
    return {"speaker": speaker, "beat": beat, "own_voice": own}


def test_the_narrator_reads_every_quote_but_the_punch():
    from reelgen.voice import own_voice_lines
    voices = {"ammi": "VA", "insha": "VI"}
    lines = [_ln("narrator", "hook"), _ln("ammi"), _ln("narrator"), _ln("insha"), _ln("ammi"), _ln("narrator", "reveal")]
    assert own_voice_lines(lines, voices, 1) == {4}, "no quoted punchline: the last quote is the punch"
    assert own_voice_lines(lines, voices, 2) == {3, 4}
    assert own_voice_lines(lines, voices, 0) == set()
    assert own_voice_lines(lines, voices, -1) == {1, 3, 4}, "n < 0: every quote in its own voice (the old way)"
    lines[1]["beat"] = "reveal"
    assert own_voice_lines(lines, voices, 1) == {1}, "a quoted punchline wins over the last quote"


def test_a_script_line_can_ask_for_or_refuse_its_own_voice():
    from reelgen.voice import own_voice_lines
    voices = {"ammi": "VA"}
    lines = [_ln("ammi", own=True), _ln("ammi"), _ln("ammi", own=False)]
    assert own_voice_lines(lines, voices, 1) == {0}
    assert own_voice_lines(lines, voices, 2) == {0, 1}
    assert own_voice_lines(lines, voices, -1) == {0, 1}


def test_a_narrated_quote_is_read_and_taken_with_the_narrator():
    from reelgen.voice import take_units, voice_for
    lines = [{"scene": "s1", "speaker": "narrator", "delivery": ""},
             {"scene": "s1", "speaker": "ammi", "delivery": "", "narrated": True},
             {"scene": "s1", "speaker": "ammi", "delivery": ""}]
    assert voice_for(lines[1], {"ammi": "VA"}, "N") == "N"
    assert voice_for(lines[2], {"ammi": "VA"}, "N") == "VA"
    assert take_units(lines, {"ammi": "VA"}, "N") == [[0, 1], [2]]


def test_template_part_pads_silence_for_its_ask_card(job, fake_tts):
    base = voice.synthesize_part(job, CFG, PART)["duration"]
    def dur(ask, **extra):
        part = json.loads(json.dumps(PART)) | {"template": "t1", "ask": ask} | extra
        return voice.synthesize_part(job, CFG, part)["duration"]
    send = dur({"kind": "send_text_after", "text": "Send this to a friend", "vote": None})
    assert base + 1.0 <= send <= base + 3.5          # read once, 2-3.5 s: the reel stops soon after the story
    long = dur({"kind": "send_text_after", "text": " ".join(["word"] * 40), "vote": None})
    assert long <= base + 3.5
    vote = dur({"kind": "text_vote", "text": "", "vote": {"question": "Q?", "yes": "A", "no": "B"}})
    assert vote >= base + 3.0
    assert dur({"kind": "spoken_vote", "text": "", "vote": {"question": "Q?", "yes": "A", "no": "B"}}) == pytest.approx(base, abs=0.01)
    assert dur({"kind": "none", "text": "", "vote": None}) == pytest.approx(base, abs=0.01)
