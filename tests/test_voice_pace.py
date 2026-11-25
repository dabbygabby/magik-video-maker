"""A narrator's measured pace scales the word budget (decided 2026-11-25)."""
from __future__ import annotations

import json

import pytest
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import voice_pace as vp
from reelgen.studio import stories


@pytest.fixture(autouse=True)
def pace_file(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "PACE_FILE", tmp_path / "lib" / "voice_pace.json")


def row(words, start, end, **kw):
    return {"speaker": "narrator", "hinglish": " ".join(["w"] * words), "start": start, "end": end, **kw}


def test_measure_by_voice_or_narrator_speaker():
    lines = [row(10, 0, 4, voice="a"), row(5, 4, 6, voice="b"), row(7, 6, 8),
             row(3, 8, 8, voice="a"), row(4, 8, 9, speaker="kid")]
    assert vp.measure(lines, "a") == (17, 6.0)  # voice rows plus the older voiceless narrator row
    assert vp.measure(lines, "b") == (12, 4.0)
    assert vp.measure([row(7, 6, 8), row(4, 8, 9, speaker="kid")], "z") == (7, 2.0)


def test_record_and_wps_threshold_and_overwrite():
    assert vp.wps("a") is None
    vp.record("a", "j1", [row(50, 0, 20, voice="a")])
    assert vp.wps("a") is None            # under MIN_WORDS
    vp.record("a", "j2", [row(50, 0, 20, voice="a")])
    assert vp.wps("a") == 2.5
    vp.record("a", "j2", [row(70, 0, 20, voice="a")])   # overwrites that job
    assert vp.wps("a") == 3.0
    vp.record("", "j3", [row(5, 0, 1)])
    vp.record("a", "j3", [])
    assert set(json.loads(vp.PACE_FILE.read_text())) == {"a"}


def test_apply_scales_once_and_leaves_unknown():
    vp.record("slow", "j", [row(255, 0, 100, voice="slow")])
    cfg = {"voice_wps": 2.95, "script_words_min": 100, "script_words_max": 200, "part_words_max": 300, "other": 1}
    out = vp.apply(cfg, "slow")
    r = 2.55 / 2.95
    assert out["part_words_max"] == int(300 * r + 0.5) and out["script_words_min"] == int(100 * r + 0.5)
    assert out["voice_wps"] == 2.55 and out["pace_voice"] == "slow" and out["pace_ratio"] == round(r, 3)
    assert cfg["part_words_max"] == 300
    assert vp.apply(out, "slow") == out
    assert vp.apply(cfg, "nobody") == cfg and vp.apply(cfg, None) == cfg


def test_story_cfg_follows_the_chosen_narrator(env):  # noqa: F811
    s = new_story()
    vp.record("slow-id", "j", [row(255, 0, 100, voice="slow-id")])
    cfg = {"voice_wps": 2.95, "part_words_max": 300, "part_seconds": 60, "narrator_voice_id": "def"}
    raw = stories.load_raw(s.id)
    assert stories.narrator_voice_id(raw, cfg) == "def"
    base = stories.story_cfg(cfg, raw)["part_words_max"]
    cfg["narrator_voice_id"] = "slow-id"      # default narrator is the slow voice
    assert stories.narrator_voice_id(raw, cfg) == "slow-id"
    assert stories.story_cfg(cfg, raw)["part_words_max"] < base
