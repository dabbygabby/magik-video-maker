import json
import shutil

import pytest

from reelgen import sound
from reelgen.job import Job

R = lambda **k: {"id": 1, "name": "n", "username": "u", "license": "http://creativecommons.org/publicdomain/zero/1.0/",  # noqa: E731
                 "duration": 3.0, "previews": {"preview-hq-mp3": "http://x/1.mp3"}, "avg_rating": 0, "num_downloads": 0, **k}
BY = "http://creativecommons.org/licenses/by/4.0/"
NC = "http://creativecommons.org/licenses/by-nc/4.0/"


def test_license_kind_and_label():
    assert sound.license_kind("http://creativecommons.org/publicdomain/zero/1.0/") == "cc0"
    assert sound.license_kind(BY) == "by" and sound.license_kind("Attribution") == "by"
    assert sound.license_kind(NC) is None
    assert sound.license_kind("http://creativecommons.org/licenses/by-sa/3.0/") is None
    assert sound.license_kind("Sampling+") is None
    assert sound.license_label(BY) == "CC BY 4.0" and sound.license_label("http://creativecommons.org/licenses/by/3.0/") == "CC BY 3.0"


def test_filter_candidates():
    res = [R(id=1, license=NC), R(id=2, duration=10.0), R(id=3, duration=0.1), R(id=4, previews={}), R(id=5, license=BY)]
    got = sound.filter_candidates(res, 0.2, 6)
    assert [r["id"] for r in got] == [5]


def test_choose_prefers_rating_and_unused():
    a, b = R(id=1, avg_rating=4.5, num_downloads=100), R(id=2, avg_rating=1, num_downloads=5)
    c = R(id=3, avg_rating=4.4, num_downloads=90)
    assert sound.choose([b, a])["id"] == 1
    assert sound.choose([a, c], used={1})["id"] == 3
    assert sound.choose([]) is None


def test_query_variants_shorten():
    v = sound.query_variants("night forest crickets, very light wind")
    assert v[0] == "night forest crickets very light wind" and "night forest crickets" in v and "night forest" in v
    assert len(v) == len(set(x.lower() for x in v)) and len(v) <= 6
    assert sound.query_variants("cow moo in open field")[0] == "cow moo in open field"


def test_search_filter():
    f = sound.search_filter(0.2, 6)
    assert f.startswith("duration:[0.2 TO 6]") and 'license:("Creative Commons 0" OR "Attribution")' in f


def test_credits_text():
    s = [{"freesound_id": 1, "name": "A", "username": "u1", "license": "CC0", "license_url": "http://creativecommons.org/publicdomain/zero/1.0/"},
         {"freesound_id": 2, "name": "B", "username": "u2", "license": "CC BY 4.0", "license_url": BY},
         {"freesound_id": 2, "name": "B", "username": "u2", "license": "CC BY 4.0", "license_url": BY}]
    t = sound.credits_text(s)
    assert t == '"B" by u2 (freesound.org/s/2) — CC BY 4.0\n'
    assert "No attribution" in sound.credits_text(s[:1])


LINES = [{"scene": "a", "i": 0, "start": 0.3, "end": 4.0}, {"scene": "a", "i": 1, "start": 4.25, "end": 8.0},
         {"scene": "b", "i": 0, "start": 8.6, "end": 12.0}]


def test_scene_and_ambience_windows():
    sc = sound.scene_windows(LINES)
    assert sc == [{"scene": "a", "start": 0.3, "end": 8.0}, {"scene": "b", "start": 8.6, "end": 12.0}]
    w = sound.ambience_windows(sc, 12.8)
    assert w[0]["start"] == 0 and w[0]["fade_in"] == 0.5
    assert w[0]["end"] == pytest.approx(8.3 + 0.3) and w[1]["start"] == pytest.approx(8.3 - 0.3)
    assert w[1]["end"] == 12.8 and w[1]["fade_out"] == 0.5



def test_cover_ambience_gaps():
    w = [{"scene": k, "start": a, "end": b, "fade_in": 0.6, "fade_out": 0.6}
         for k, a, b in (("a", 0, 10), ("b", 9.7, 20), ("c", 19.7, 30), ("d", 29.7, 40))]
    w[0]["fade_in"] = w[-1]["fade_out"] = 0.5
    # b and c have no bed: a runs through them, d is untouched
    out = sound.cover_ambience_gaps(w, {"a", "d"})
    assert out["a"]["end"] == 30 and out["a"]["fade_out"] == 0.6 and out["d"]["start"] == 29.7
    # a leading gap: the first scene with a bed starts early, with the clip-edge fade
    out = sound.cover_ambience_gaps(w, {"c", "d"})
    assert out["c"]["start"] == 0 and out["c"]["fade_in"] == 0.5
    # the last scene missing: its predecessor runs to the end with the edge fade
    out = sound.cover_ambience_gaps(w, {"a", "b", "c"})
    assert out["c"]["end"] == 40 and out["c"]["fade_out"] == 0.5
    assert sound.cover_ambience_gaps(w, set())["a"]["end"] == 10

def test_duck_expr_and_merge():
    assert sound.merge_speech(LINES) == [(0.3, 8.0), (8.6, 12.0)]
    e = sound.duck_expr([(1.0, 2.0), (5.0, 6.0)])
    assert e.startswith("1-0.3690*max(") and "clip(" in e and e.count("clip(") == 2
    assert sound.duck_expr([]) == "1"


def test_build_mix_command():
    amb = [{"file": "a.mp3", "start": 0.0, "end": 8.6, "fade_in": 0.5, "fade_out": 0.6, "applied_db": -20.0},
           {"file": "b.mp3", "start": 8.0, "end": 12.8, "fade_in": 0.6, "fade_out": 0.5, "applied_db": -18.0}]
    sfx = [{"file": "s.mp3", "start": 4.25, "dur": 2.0, "applied_db": -6.0}]
    args, fc = sound.build_mix(614400, "v.wav", amb, sfx, [(0.3, 8.0)])
    assert args == ["-i", "v.wav", "-stream_loop", "-1", "-i", "a.mp3", "-stream_loop", "-1", "-i", "b.mp3", "-i", "s.mp3"]
    assert "adelay=8000:all=1" in fc and "adelay=4250:all=1" in fc and "adelay=0:all=1" in fc
    assert "afade=t=out:st=8.000:d=0.600" in fc and "volume=-20.00dB" in fc
    assert "eval=frame" in fc and "amix=inputs=3" in fc and fc.endswith("[out]")
    assert "apad=whole_len=614400,atrim=end_sample=614400" in fc
    _, fc2 = sound.build_mix(48000, "v.wav", [], [], [])
    assert fc2.endswith("[out]") and "amix" not in fc2


def test_parse_ebur128_and_gain():
    err = "...\n[Parsed_ebur128_0] Summary:\n\n  Integrated loudness:\n    I:         -30.2 LUFS\n    Threshold: -40 LUFS\n\n  Sample peak:\n    Peak:       -5.1 dBFS\n"
    assert sound.parse_ebur128(err) == (-30.2, -5.1)
    assert sound.applied_gain(-20, -30.0, None) == pytest.approx(-6.0)
    assert sound.applied_gain(-8, -40.0, -5.0, sfx=True) == pytest.approx(2.0)  # peak-limited: -3 - (-5)
    assert sound.applied_gain(-20, None, None) == pytest.approx(-13.0)


@pytest.fixture
def job():
    j = Job(id="pytest-sound")
    shutil.rmtree(j.dir, ignore_errors=True)
    j.dir.mkdir(parents=True)
    yield j
    shutil.rmtree(j.dir, ignore_errors=True)


def test_fetch_sounds_with_stubs(job, monkeypatch):
    monkeypatch.setattr("reelgen.sound.judge", lambda cfg, job, needs: {n["key"]: (n["cands"][0] if n["cands"] else None) for n in needs})
    queries, downloads = [], []

    def fake_search(q, filt, page_size=15):
        queries.append(q)
        if q == "cow moo in open field":      # nothing for the full query -> falls back
            return []
        if "zzz" in q:
            return [R(id=9, license=NC)]
        return [R(id=sum(map(ord, q)), name=f"snd {q}", duration=100.0 if "forest" in q or "evening" in q else 2.0)]

    def fake_dl(url, dest):
        downloads.append(dest.name)
        dest.write_bytes(b"x")
    monkeypatch.setattr(sound, "_search", fake_search)
    monkeypatch.setattr(sound, "_download", fake_dl)
    part = {"scenes": [{"id": "a", "ambience": "night forest crickets, light wind",
                        "sfx": [{"line": 1, "sound": "cow moo in open field"}, {"line": 0, "sound": "zzz stinger"},
                                {"line": 7, "sound": "nope"}]}]}
    out = sound.fetch_sounds(job, {}, part, LINES[:2])
    assert [s["role"] for s in out] == ["ambience", "sfx"]
    assert out[1]["start"] == 4.25 and out[1]["line"] == 1 and out[1]["query"] != "cow moo in open field"
    assert out[0]["start"] == 0.3 and out[0]["end"] == 8.0 and out[0]["file"].startswith("sound/")
    miss = json.loads((job.dir / "sound_misses.json").read_text())
    assert {m["query"] for m in miss} == {"zzz stinger", "nope"}
    assert (job.dir / "credits.txt").exists() and json.loads((job.dir / "sound.json").read_text()) == out
    n = len(downloads)
    sound.fetch_sounds(job, {}, part, LINES[:2])
    assert len(downloads) == n  # cached in sound/


def test_name_gate():
    assert sound.name_matches("Cow moo #3", "open field cow") and not sound.name_matches("lock.wav", "open field")
    assert not sound.name_matches("Necksnap_build.wav", "dry twig snapping")
    assert sound.filter_candidates([R(id=1, name="lock.wav"), R(id=2, name="Open Field Wind")], 0.2, 6, "open field")[0]["id"] == 2


def _hit_setup(job, monkeypatch):
    monkeypatch.setattr("reelgen.sound.judge", lambda cfg, job, needs: {n["key"]: (n["cands"][0] if n["cands"] else None) for n in needs})
    queries = []

    def fake_search(q, filt, page_size=15):
        queries.append(q)
        return [R(id=sum(map(ord, q)), name=f"whoosh {q}", username="u", license=BY, duration=1.0)]
    monkeypatch.setattr(sound, "_search", fake_search)
    monkeypatch.setattr(sound, "_download", lambda url, dest: dest.write_bytes(b"x"))
    return queries


def test_turn_hits(job, monkeypatch):
    queries = _hit_setup(job, monkeypatch)
    part = {"scenes": [{"id": "a", "lines": [{"beat": "turn"}, {"beat": "reveal"}]}, {"id": "b", "lines": [{"beat": "turn"}]}]}
    out = sound.fetch_sounds(job, {}, part, LINES)
    assert len(out) == 3 and len({s["freesound_id"] for s in out}) == 1
    assert [s["start"] for s in out] == [0.22, 4.17, 8.52]
    assert [s["gain_db"] - sound.SFX_DB for s in out] == [0, 2, 0]
    assert all(s["end"] - s["start"] == 1.2 or s["end"] - s["start"] <= 1.2 for s in out)
    assert len([q for q in queries if "whoosh" in q or "impact" in q]) >= 1
    assert (job.dir / "credits.txt").read_text().count("freesound.org/s/") == 1


def test_turn_hit_skips_scripted_sfx_line(job, monkeypatch):
    _hit_setup(job, monkeypatch)
    part = {"scenes": [{"id": "a", "sfx": [{"line": 0, "sound": "door slam"}],
                        "lines": [{"beat": "turn"}, {"beat": "turn"}]}]}
    out = sound.fetch_sounds(job, {}, part, LINES[:2])
    assert sorted((s["line"], s["query"] == "door slam" or s["start"]) for s in out if s["line"] == 0)[0][0] == 0
    assert len([s for s in out if s["line"] == 0]) == 1 and len([s for s in out if s["line"] == 1]) == 1


def test_no_beats_no_turn_hit(job, monkeypatch):
    queries = _hit_setup(job, monkeypatch)
    out = sound.fetch_sounds(job, {}, {"scenes": [{"id": "a", "lines": [{}, {}]}]}, LINES[:2])
    assert out == [] and queries == []
    part = {"scenes": [{"id": "a", "lines": [{"beat": "turn"}]}]}
    assert sound.fetch_sounds(job, {"turn_hits": False}, part, LINES[:1]) == []
