"""The voice's speech requests run side by side (`tts_max_parallel`) and give exactly what one at a time gives."""
from __future__ import annotations

import base64
import shutil
import subprocess
import threading
import time

import pytest
from test_voice import _al, job  # noqa: F401 - job is a fixture

from reelgen import voice
from reelgen.job import StageError

CFG = {"narrator_voice_id": "VID", "fps": 30, "voice_take": "scene"}


def part(n: int = 6) -> dict:
    return {"scenes": [{"id": f"s{k}", "lines": [
        {"speaker": "narrator", "hinglish": f"line {k}", "devanagari": "यह " + "बात " * (k + 1), "delivery": "low"}]}
        for k in range(n)]}


@pytest.fixture
def speech(monkeypatch, tmp_path):
    mp3 = tmp_path / "t.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=0.5", str(mp3)], check=True)
    b64 = base64.b64encode(mp3.read_bytes()).decode()

    class Box:
        calls: list = []
        now = 0
        peak = 0
        lock = threading.Lock()
        fail_on: str | None = None

    box = Box()
    box.calls = []

    def fake(voice_id, model, text, prev, nxt, speed=1.0):
        with box.lock:
            box.calls.append(text)
            box.now += 1
            box.peak = max(box.peak, box.now)
        try:
            time.sleep(0.15)
            if box.fail_on and box.fail_on in text:
                raise StageError("ElevenLabs TTS failed: HTTP 500")
            return {"audio_base64": b64, "alignment": _al(text, per=0.05)}
        finally:
            with box.lock:
                box.now -= 1

    monkeypatch.setattr(voice, "_tts_request", fake)
    return box


def test_requests_run_side_by_side_up_to_the_limit(job, speech):
    t = time.time()
    res = voice.synthesize_part(job, {**CFG, "tts_max_parallel": 3}, part(6))
    took = time.time() - t
    assert res["lines"] == 6 and res["cache_hits"] == 0
    assert speech.peak == 3                          # never more than the named setting
    assert took < 6 * 0.15                           # not one after another


def test_default_limit_is_four(job, speech):
    voice.synthesize_part(job, CFG, part(8))
    assert speech.peak == voice.TTS_PARALLEL == 4


def test_same_result_as_one_at_a_time(job, speech):
    voice.synthesize_part(job, {**CFG, "tts_max_parallel": 4}, part(6))
    many = (job.read_json("lines.json"), job.read_json("words.json"), job.read_json("envelope.json"))
    shutil.rmtree(job.path("voice"))
    speech.calls.clear()
    speech.peak = 0
    voice.synthesize_part(job, {**CFG, "tts_max_parallel": 1}, part(6))
    assert speech.peak == 1
    assert (job.read_json("lines.json"), job.read_json("words.json"), job.read_json("envelope.json")) == many
    assert [ln["scene"] for ln in many[0]] == [f"s{k}" for k in range(6)]      # in the script's order


def test_cached_takes_make_no_request(job, speech):
    voice.synthesize_part(job, CFG, part(4))
    speech.calls.clear()
    res = voice.synthesize_part(job, CFG, part(4))
    assert res["cache_hits"] == 4 and res["chars_billed"] == 0 and speech.calls == []


def test_only_the_changed_scene_is_asked_again(job, speech):
    voice.synthesize_part(job, CFG, part(4))
    speech.calls.clear()
    p = part(4)
    p["scenes"][2]["voice_take"] = 1
    res = voice.synthesize_part(job, CFG, p)
    assert res["cache_hits"] == 3 and len(speech.calls) == 1


def test_one_failed_request_fails_the_part(job, speech):
    speech.fail_on = "बात बात बात "
    with pytest.raises(StageError, match="HTTP 500"):
        voice.synthesize_part(job, {**CFG, "tts_max_parallel": 4}, part(6))
    assert not job.path("audio_voice.wav").exists()


def test_line_mode_is_parallel_too(job, speech):
    cfg = {**CFG, "voice_take": "line", "tts_max_parallel": 2}
    p = {"scenes": [{"id": "s1", "lines": [
        {"speaker": "narrator", "hinglish": f"l{k}", "devanagari": f"बात {k}", "delivery": "low"} for k in range(4)]}]}
    res = voice.synthesize_part(job, cfg, p)
    assert res["lines"] == 4 and speech.peak == 2


def test_run_ordered_keeps_order_and_limit():
    seen = []

    def f(x):
        time.sleep(0.05 * (5 - x))
        seen.append(x)
        return x * 2

    assert voice.run_ordered(f, [1, 2, 3, 4], 4) == [2, 4, 6, 8]
    assert seen != [1, 2, 3, 4]                       # they really overlapped
    assert voice.run_ordered(lambda x: x, [], 4) == []
    assert voice.parallel_limit({"tts_max_parallel": 0}) == 1 and voice.parallel_limit({"tts_max_parallel": "x"}) == 4


def test_stored_settings_asked_once_per_voice_under_threads(monkeypatch):
    calls = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"stability": 0.5}'

    def fake_open(req, timeout=0):
        calls.append(1)
        time.sleep(0.05)
        return Resp()

    monkeypatch.setattr(voice, "_STORED", {})
    monkeypatch.setattr(voice, "_api_key", lambda: "k")
    monkeypatch.setattr(voice.urllib.request, "urlopen", fake_open)
    out = voice.run_ordered(lambda _: voice.stored_settings("V"), list(range(6)), 6)
    assert len(calls) == 1 and all(o == {"stability": 0.5} for o in out)
