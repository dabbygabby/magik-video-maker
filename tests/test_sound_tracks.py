"""The track a reel uses (fetch.py) and kept on a look's reels (look_source.fetch)."""
from __future__ import annotations

import json
import subprocess

from reelgen import look_source

F = look_source._game("fetch")

MUSIC = {"code": "X1", "user": {"username": "u"}, "clips_metadata": {
    "audio_type": "licensed_music", "music_canonical_id": "1864",
    "music_info": {"music_asset_info": {"title": "On Hold", "display_artist": "Justice, Tame Impala",
                                        "audio_asset_id": 1620971306430249},
                   "music_consumption_info": {"allow_media_creation_with_music": True,
                                              "audio_asset_start_time_in_ms": 64500}},
    "original_sound_info": None, "mashup_info": {"has_nonmimicable_additional_audio": True}}}


def test_music_track_details():
    a = F.stats_from_media(MUSIC)["audio"]
    assert a["kind"] == "music" and a["title"] == "On Hold" and a["artist"] == "Justice, Tame Impala"
    assert a["start_ms"] == 64500 and a["asset_id"] == "1620971306430249"
    assert a["can_use"] is True and a["voice_over"] is True


def test_original_sound_has_no_track_details():
    item = {"clips_metadata": {"audio_type": "original_sounds", "original_sound_info": {"original_audio_title": "o"},
                               "mashup_info": {"has_nonmimicable_additional_audio": False}}}
    a = F.stats_from_media(item)["audio"]
    assert a["kind"] == "original" and a["start_ms"] is None and a["asset_id"] is None and a["can_use"] is None
    assert a["voice_over"] is False
    bare = F.stats_from_media({})["audio"]
    assert set(bare) >= {"start_ms", "asset_id", "can_use", "voice_over"} and bare["voice_over"] is None


def test_attribution_from_dumps(tmp_path):
    assert F.music_attribution_from_pages(tmp_path) is None
    (tmp_path / "a.dump").write_text('HEADER x\n{"a": {"b": [{"clips_music_attribution_info": {"artist_name": "Art", '
                                     '"song_name": "Song", "uses_original_audio": false}}]}}')
    assert F.music_attribution_from_pages(tmp_path) == {"title": "Song", "artist": "Art", "original": False}


def _fake(info, dump=None):
    def fake(args, timeout=300, cwd=None):
        if dump:
            (cwd / "p.dump").write_text(dump)
        return subprocess.CompletedProcess(args, 0, json.dumps(info), "")
    return fake


def test_fetch_reel_track_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", _fake({"track": "T", "artist": "A"}))
    a = F.fetch_reel("u", "C", tmp_path, download=False)["meta"]["audio"]
    assert a["kind"] == "music" and a["title"] == "T" and a["artist"] == "A" and a["start_ms"] is None
    dump = 'h\n{"clips_music_attribution_info": {"artist_name": "AA", "song_name": "SS", "uses_original_audio": false}}'
    monkeypatch.setattr(F, "run_ytdlp", _fake({"track": "T"}, dump))
    a = F.fetch_reel("u", "C", tmp_path, download=False)["meta"]["audio"]
    assert (a["kind"], a["title"], a["artist"]) == ("music", "SS", "AA")
    monkeypatch.setattr(F, "run_ytdlp", _fake({}, dump.replace("false", "true")))
    assert F.fetch_reel("u", "C", tmp_path, download=False)["meta"]["audio"]["kind"] == "original"
    monkeypatch.setattr(F, "run_ytdlp", _fake({}))
    assert "audio" not in F.fetch_reel("u", "C", tmp_path, download=False)["meta"]


def test_look_source_fetch_keeps_audio(tmp_path, monkeypatch):
    audio = {"kind": "music", "title": "T"}

    def fake_reel(url, code, src):
        (src / f"ig-{code}.mp4").write_bytes(b"v")
        return {"meta": {"creator": "c", "duration": 5, "audio": audio}}
    monkeypatch.setattr(F, "fetch_reel", fake_reel)
    got = look_source.fetch([{"url": "u", "code": "A"}], tmp_path)
    assert got[0]["audio"] == audio and got[0]["creator"] == "c"
    again = look_source.fetch([{"url": "u", "code": "A", "audio": audio}], tmp_path)
    assert again[0]["audio"] == audio
