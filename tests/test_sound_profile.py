"""Sound profiles from reference reels: pooling, tracks, study reels, looks, and which reference a story gets."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from reelgen import look_source, sound_profile as sp, styles


def m(**o):
    base = {"version": 1, "duration_s": 60.0, "speech_share": 0.7, "phrases": 10, "voice_lufs": -18.0,
            "bed": {"kind": "music", "in_pauses_lu": -14.0, "under_voice_lu": -20.0, "duck_db": 6.0,
                    "duck_confidence": "high", "tempo_bpm": 100.0, "steady_beat": True,
                    "moods": [{"label": "Scary music", "share": 1.0}], "genres": ["Ambient music"],
                    "brightness_hz": 900.0, "contour_db": [0, 0, 0, 2, 2, 2, 2, 4, 4, 4], "arc": "builds"},
            "hits": {"per_10s": 1.5, "kinds": {"whoosh": 0.5, "impact": 0.5}, "level_lu": -4.0, "stands_out_db": 9.0,
                     "on_cut_share": 0.6, "on_line_share": 0.4, "on_beat_share": None, "in_pause_share": 0.5,
                     "start_hit": True, "riser_per_10s": 0.2, "riser_into_beat_share": None,
                     "dropout_before_hit_share": None, "dropout_s": None, "gap_s": 5.0},
            "ending": {"kind": "sting", "tail_s": 1.0, "silent_tail_s": 0.5, "fade_s": None, "hard_cut": True}}
    for k, v in o.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return base


def test_pool_empty_and_weights():
    assert sp.pool([]) is None
    a, b = m(duration_s=90, bed={"in_pauses_lu": -10.0}), m(duration_s=30, bed={"in_pauses_lu": -20.0})
    p = sp.pool([a, b])
    assert p["reels"] == 2 and p["seconds"] == 120
    assert p["bed"]["in_pauses_lu"] == -10.0          # weighted median follows the longer reel
    assert p["bed"]["kind"] == "music" and p["bed"]["music_reels"] == 2
    assert sp.pool([a, b], weights=[1, 3])["bed"]["in_pauses_lu"] == -20.0


def test_duck_prefers_high_confidence():
    p = sp.pool([m(bed={"duck_db": 10.0, "duck_confidence": "low"}), m(bed={"duck_db": 4.0})])
    assert p["bed"]["duck_db"] == 4.0 and p["bed"]["duck_confidence"] == "high"
    low = sp.pool([m(bed={"duck_db": 10.0, "duck_confidence": "low"})])
    assert low["bed"]["duck_db"] == 10.0 and low["bed"]["duck_confidence"] == "low"
    none = sp.pool([m(bed={"duck_db": None, "duck_confidence": None})])
    assert none["bed"]["duck_db"] is None and none["bed"]["duck_confidence"] is None


def test_tempo_only_when_most_music_reels_steady():
    steady = sp.pool([m(), m(bed={"tempo_bpm": 120.0}), m(bed={"steady_beat": False, "tempo_bpm": 70.0})])
    assert steady["bed"]["steady_beat"] is True and steady["bed"]["tempo_bpm"] in (100.0, 110.0, 120.0)
    loose = sp.pool([m(bed={"steady_beat": False}), m(bed={"steady_beat": False}), m()])
    assert loose["bed"]["steady_beat"] is False and loose["bed"]["tempo_bpm"] is None
    amb = sp.pool([m(bed={"kind": "ambience", "steady_beat": False, "tempo_bpm": None})])
    assert amb["bed"]["steady_beat"] is None and amb["bed"]["tempo_bpm"] is None        # no music: no beat to tell
    unknown = sp.pool([m(bed={"steady_beat": None}), m(bed={"steady_beat": None})])
    assert unknown["bed"]["steady_beat"] is None and unknown["bed"]["tempo_bpm"] is None  # not measurable: unknown


def test_merged_shares_sum_to_one():
    a = m(bed={"moods": [{"label": "Scary music", "share": 0.5}, {"label": "Sad music", "share": 0.5}]},
          hits={"kinds": {"whoosh": 1.0}})
    b = m(hits={"kinds": {"impact": 1.0}})
    p = sp.pool([a, b])
    assert sum(p["hits"]["kinds"].values()) == pytest.approx(1, abs=1e-3)
    assert sum(x["share"] for x in p["bed"]["moods"]) == pytest.approx(1, abs=1e-3)
    assert p["bed"]["moods"][0]["label"] == "Scary music"
    assert p["bed"]["contour_db"][9] == 4.0 and p["bed"]["arc"] == "builds"


def test_ending_majority_and_shares():
    p = sp.pool([m(duration_s=20, ending={"kind": "fade_out", "fade_s": 2.0, "hard_cut": False}),
                 m(duration_s=40), m(duration_s=40)])
    assert p["ending"]["kind"] == "sting"
    assert p["ending"]["kinds"]["sting"] == pytest.approx(0.8) and p["ending"]["fade_s"] == 2.0
    assert p["hits"]["start_hit_share"] == 1.0 and p["ending"]["hard_cut_share"] == pytest.approx(0.8)
    assert p["hits"]["on_beat_share"] is None


def test_arc():
    assert sp.arc_of([0, 0, 0, 3, 3, 3, 3, 0, 0, 0]) == "peaks_mid"
    assert sp.arc_of([3] * 3 + [0] * 4 + [3] * 3) == "dips_mid"
    assert sp.arc_of([3] * 3 + [2] * 4 + [0] * 3) == "falls"
    assert sp.arc_of([1] * 10) == "flat" and sp.arc_of([None] * 10) is None


def test_tracks_and_notes():
    rows = [
        {"reel": "a", "creator": "x", "url": "u1", "views": 10, "audio": {"kind": "music", "title": "Dark", "artist": "A"}},
        {"reel": "b", "creator": "y", "url": "u2", "views": 500, "audio": {"kind": "music", "title": "dark", "artist": "a"}},
        {"reel": "c", "creator": "z", "url": "u3", "views": 5, "audio": {"kind": "original", "title": "orig"}},
        {"reel": "d", "creator": "z", "url": "u4", "views": 6, "audio": {"kind": "original"}},
        {"reel": "e", "creator": "w", "url": "u5", "views": 1, "audio": None},
        {"reel": "f", "creator": "v", "url": "u6", "views": 900, "audio": {"kind": "music", "title": "Zed", "artist": "B", "start_ms": 5}},
    ]
    t = sp.tracks(rows)
    assert [x["title"] for x in t] == ["Zed", "dark"] and t[0]["start_ms"] == 5 and t[1]["reel"] == "b"
    n = sp.notes(rows)
    assert n == ["@z uses its own original audio: no library track to name",
                 "@w: Instagram didn't say which sound it uses"]


def _w(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def study_tree(tmp_path):
    runs, jobs = tmp_path / "runs", tmp_path / "jobs"
    spec = {"r1": ("story", "animation", "hin", 100), "r2": ("story", "talking_head", "hin", 9000),
            "r3": ("explainer", "animation", "hin", 50), "r4": ("story", "animation", "eng", 7000),
            "r5": ("story", "animation", "hin", 300)}
    for rid, (fmt, prod, lang, _v) in spec.items():
        _w(runs / rid / "anatomy.json", {"format": fmt, "production": prod, "measured": {"language": lang}})
        if rid != "r5":   # r5 has no sound measure
            _w(runs / rid / "sound_design.json", m())
    _w(jobs / "j1" / "job.json", {"reel": "r1", "meta": {"creator": "c1", "views": 100, "url": "u1",
                                                         "audio": {"kind": "music", "title": "T", "artist": "A"}}})
    _w(jobs / "j2" / "job.json", {"reel": "r2", "meta": {"creator": "c2", "views": 9000, "url": "u2"}})
    _w(jobs / "j4" / "job.json", {"reel": "r4", "meta": {"creator": "c4", "views": 7000, "url": "u4"}})
    return runs, jobs


def test_study_reels(tmp_path):
    runs, jobs = study_tree(tmp_path)
    kind = {"format": "story", "production": "animation", "language": "hinglish"}
    got = sp.study_reels(kind, 5, runs, jobs)
    assert [r["id"] for r in got] == ["r1", "r4", "r2"]    # production, then language, then views; r3 wrong format, r5 unmeasured
    assert got[0]["views"] == 100 and got[0]["audio"]["title"] == "T" and got[0]["creator"] == "c1"
    assert len(sp.study_reels(kind, 1, runs, jobs)) == 1
    assert sp.study_reels(None, 3, runs, jobs) == [] and sp.study_reels({"production": "x"}, 3, runs, jobs) == []
    prof = sp.kind_profile(kind, 2, runs, jobs)
    assert prof["source"]["kind"] == "study" and "2 best story reels" in prof["source"]["label"]
    assert prof["pooled"]["reels"] == 2 and prof["tracks"][0]["title"] == "T"
    assert sp.kind_profile({"format": "nothing"}, 3, runs, jobs) is None


@pytest.fixture
def looks(tmp_path, monkeypatch):
    monkeypatch.setattr(styles, "LIB_LOOKS", tmp_path / "looks")
    monkeypatch.setattr(look_source, "measure", lambda video: ([], {}, [1.0, 2.0]))
    calls = []

    def measure_file(video, cuts=None):
        calls.append((video.name, cuts))
        if "BAD" in video.name:
            raise RuntimeError("no audio")
        return m()

    monkeypatch.setattr(sp, "_game", lambda name: SimpleNamespace(measure_file=measure_file))
    return tmp_path / "looks", calls


def make_look(root, links):
    d = root / "lk"
    _w(d / "look.json", {"links": links})
    return d


def test_measure_and_ensure_look(looks):
    root, calls = looks
    links = [{"url": "u1", "code": "AAA", "status": "fetched", "file": "source/ig-AAA.mp4", "creator": "c1"},
             {"url": "u2", "code": "BAD", "status": "fetched", "file": "source/ig-BAD.mp4"},
             {"url": "u3", "code": "CCC", "status": "failed", "file": None},
             {"url": "u4", "code": "DDD", "status": "fetched", "file": "source/ig-DDD.mp4",
              "audio": {"kind": "original"}}]
    d = make_look(root, links)
    steps = []
    fetched = []

    def fake_fetch(link):
        fetched.append(link["code"])
        return {"kind": "music", "title": "Song", "artist": "S"}

    doc = sp.measure_look(d, links, steps.append, fake_fetch)
    assert set(doc["reels"]) == {"AAA", "DDD"} and fetched == ["AAA"]
    assert doc["audio"]["AAA"]["title"] == "Song" and doc["audio"]["DDD"]["kind"] == "original"
    assert doc["creators"]["AAA"] == "c1" and doc["pooled"]["reels"] == 2
    assert any("Couldn't measure the sound of reel 2" in s for s in steps)
    assert calls[0][1] == [1.0, 2.0] and (d / sp.PROFILE_FILE).is_file()

    prof = sp.look_profile("lk")
    assert prof["source"]["kind"] == "look" and prof["source"]["label"] == "the 2 reels the look was learnt from"
    assert prof["reels"][0]["url"] == "https://www.instagram.com/reel/AAA/" and prof["reels"][0]["seconds"] == 60.0
    assert prof["tracks"][0]["title"] == "Song" and any("original audio" in n or "didn't say" in n for n in prof["notes"])

    n = len(calls)
    assert sp.ensure_look("lk", fetch_meta=fake_fetch)["pooled"]["reels"] == 2   # BAD stays missing -> re-measures
    assert len(calls) > n


def test_ensure_look_cases(looks):
    root, calls = looks
    assert sp.ensure_look(None) is None and sp.ensure_look("nope") is None
    make_look(root, [{"url": "u", "code": "X", "status": "failed", "file": None}])
    assert sp.ensure_look("lk") is None and not (root / "lk" / sp.PROFILE_FILE).exists()
    d = make_look(root, [{"url": "u", "code": "AAA", "status": "fetched", "file": "source/a.mp4"}])
    got = sp.ensure_look("lk", fetch_meta=lambda ln: (_ for _ in ()).throw(RuntimeError("x")))
    assert got["pooled"]["reels"] == 1 and got["tracks"] == []
    k = len(calls)
    sp.ensure_look("lk")                                   # current file: nothing re-measured
    assert len(calls) == k
    doc = json.loads((d / sp.PROFILE_FILE).read_text())
    doc["version"] = 0
    _w(d / sp.PROFILE_FILE, doc)
    assert sp.read_look("lk") is None
    sp.ensure_look("lk")
    assert len(calls) == k + 1


def test_for_story(looks, tmp_path, monkeypatch):
    root, calls = looks
    runs, jobs = study_tree(tmp_path)
    monkeypatch.setattr(sp, "STUDY_RUNS", runs)
    monkeypatch.setattr(sp, "STUDY_JOBS", jobs)
    monkeypatch.setattr(sp.kind_profile, "__defaults__", (3, runs, jobs))
    raw = {"id": "s", "look": "lk", "language": "hinglish", "kind": {"format": "story", "production": "animation"}}
    assert sp.for_story(raw, {"match_reference": False}) is None
    # no look files -> the study
    p = sp.for_story(raw, {})
    assert p["source"]["kind"] == "study"
    # a look with fetched reels wins
    make_look(root, [{"url": "u", "code": "AAA", "status": "fetched", "file": "source/a.mp4"}])
    assert sp.for_story(raw, {})["source"]["kind"] == "look"
    # nothing anywhere
    assert sp.for_story({"id": "s", "look": "zz"}, {"match_study_reels": 0}) is None


def test_look_rows_name_the_creator_from_an_original_sound():
    doc = {"reels": {"AAA": {}, "BBB": {}}, "creators": {},
           "audio": {"AAA": {"kind": "original", "title": "Original audio", "artist": "maker"}, "BBB": None}}
    rows = sp._rows_from_look(doc)
    assert [r["creator"] for r in rows] == ["maker", None]
    assert sp.notes(rows) == ["@maker uses its own original audio: no library track to name",
                              "Reel BBB: Instagram didn't say which sound it uses"]


def test_study_tracks_read_the_saved_media_details(tmp_path):
    runs, jobs = tmp_path / "runs", tmp_path / "jobs"
    (runs / "reel-1").mkdir(parents=True)
    (runs / "reel-1" / "anatomy.json").write_text(json.dumps({"format": "story", "production": "animation"}))
    (runs / "reel-1" / "sound_design.json").write_text(json.dumps(m()))
    job = jobs / "job-1"
    (job / "instagram").mkdir(parents=True)
    (job / "job.json").write_text(json.dumps({"reel": "reel-1", "meta": {
        "creator": "c", "views": 10, "url": "u", "audio": {"kind": "music", "title": "Song", "artist": "Band"}}}))
    (job / "instagram" / "media-1.json").write_text(json.dumps({"clips_metadata": {
        "audio_type": "licensed_music", "music_info": {
            "music_asset_info": {"title": "Song", "display_artist": "Band", "audio_asset_id": "9"},
            "music_consumption_info": {"audio_asset_start_time_in_ms": 64500, "allow_media_creation_with_music": True}}}}))
    prof = sp.kind_profile({"format": "story"}, runs=runs, jobs=jobs)
    assert prof["tracks"][0]["title"] == "Song" and prof["tracks"][0]["start_ms"] == 64500
