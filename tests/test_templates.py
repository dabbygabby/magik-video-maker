import json

import pytest

from reelgen import templates as T


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "ROOT", tmp_path / "templates")


def mk(tid, **kw):
    t = {"id": tid, "name": tid, "channels": [], "genre": "horror", "told_by": "narrator", "made_at": tid,
         "hook": {"type": "rule"}, "beats": [{"t0": 0, "t1": 5, "role": "hook"}],
         "transcript": [{"t": 0, "speaker": "narrator", "text": "x"}], "notes": ""}
    t.update(kw)
    T.save(tid, t)
    return t


def test_store_and_filters():
    mk("a", channels=["c1"])
    mk("b", channels=["c2"], genre="tech")
    mk("c", channels=["c1"], told_by="text_only")
    assert T.load("a")["id"] == "a"
    assert [t["id"] for t in T.list_templates()] == ["c", "b", "a"]
    assert all("transcript" not in t for t in T.list_templates())
    assert {t["id"] for t in T.list_templates(channel="c1")} == {"a", "c"}
    assert [t["id"] for t in T.list_templates(genre="tech")] == ["b"]
    assert [t["id"] for t in T.for_story("c1", "horror")] == ["a"]
    assert [t["id"] for t in T.for_story("nochannel", "tech")] == ["b"]
    T.update("a", {"name": "New", "id": "zzz", "told_by": "dialogue", "notes": "n", "channels": ["c9"]})
    a = T.load("a")
    assert (a["id"], a["told_by"], a["name"], a["notes"], a["channels"]) == ("a", "narrator", "New", "n", ["c9"])
    with pytest.raises(ValueError):
        T.update("a", {"channels": "c1"})
    T.delete("a")
    with pytest.raises(KeyError):
        T.load("a")


def test_measure():
    tr = [{"t": 0, "speaker": "narrator", "text": "Hello there. One two three four five six."},
          {"t": 5, "speaker": "sound", "text": "(bang bang bang)"}]
    m = T.measure(tr, 4.0)
    assert m == {"pace_wps": 2.0, "sentence_words": 4.0, "fragment_share": 0.5}
    m = T.measure([{"t": 0, "speaker": "narrator", "text": "Run. Now. Go away from here please."}], 10)
    assert m["fragment_share"] == 0.67


def test_transcript_from_scribe():
    def w(text, s, e, ty="word"):
        return {"text": text, "start": s, "end": e, "type": ty}
    sc = {"words": [w("Hi", 0, .3), w("there.", .4, .8), w("Next", 1, 1.2), w("one", 1.3, 1.5),
                    w("(wind)", 1.6, 2, "audio_event"), w("late", 5, 5.2), w("word", 5.3, 5.5),
                    w("x", 5.6, 5.7), w("y", 6.8, 7)]}
    lines = T.transcript_from_scribe(sc)
    assert [(ln["speaker"], ln["text"]) for ln in lines] == [
        ("narrator", "Hi there."), ("narrator", "Next one"), ("sound", "(wind)"),
        ("narrator", "late word x"), ("narrator", "y")]
    long = {"words": [w(f"w{i}", i, i + .5) for i in range(25)]}
    assert [len(ln["text"].split()) for ln in T.transcript_from_scribe(long)] == [20, 5]


def good():
    beats = [{"t0": i * 5, "t1": i * 5 + 5, "role": r, "shape": "s", "on_screen": "o"}
             for i, r in enumerate(["hook", "setup", "escalation", "climax", "end"])]
    return {"name": "N", "told_by": "narrator", "premise": "p",
            "hook": {"type": "rule", "shape": "s", "first_picture": "f", "card": ""}, "want": "w", "beats": beats,
            "open_loops": ["l"], "climax": "c", "ending": {"type": "reveal", "shape": "s"},
            "ask": {"kind": "none", "shape": "", "text": ""}, "on_screen": [], "humour": "", "look": "l",
            "why_it_works": ["w"], "lessons": ["a", "b", "c"], "speakers": []}


def test_validate_read():
    T.validate_read(good(), 25)
    d = good()
    d["beats"][1], d["beats"][2] = d["beats"][2], d["beats"][1]
    with pytest.raises(ValueError, match="sorted"):
        T.validate_read(d, 25)
    d = good()
    d["beats"][2]["t0"] = 8
    with pytest.raises(ValueError, match="overlap"):
        T.validate_read(d, 25)
    d = good()
    d["beats"][0]["role"] = "setup"
    with pytest.raises(ValueError, match="hook"):
        T.validate_read(d, 25)
    d = good()
    d["lessons"] = ["a"]
    with pytest.raises(ValueError, match="lessons"):
        T.validate_read(d, 25)


def test_skeleton_text():
    t = {**mk("a", name="Naam"), **good(), "id": "a", "name": "Naam", "stats": {}, "pace_wps": 2.0,
         "transcript": [{"t": 1.5, "speaker": "narrator", "text": "secret line"}]}
    s = T.skeleton_text(t)
    assert "0-5 s [hook]" in s and "secret line" not in s
    assert "[1.5] narrator: secret line" in T.skeleton_text(t, words=True)


def test_read_mocked(monkeypatch):
    d = T.ROOT / "ig-X" / "media"
    d.mkdir(parents=True)
    (d / "scribe.json").write_text(json.dumps({"words": [
        {"text": "Raat", "start": 0, "end": .5, "type": "word"}, {"text": "ko", "start": .6, "end": .8, "type": "word"},
        {"text": "darr", "start": .9, "end": 1.2, "type": "word"}, {"text": "hai.", "start": 1.3, "end": 1.6, "type": "word"}]}))
    (d / "meta.json").write_text(json.dumps({"creator": "acct", "duration": 25.0, "likes": 5, "comments": 2,
                                             "posted": "2026-11-01"}))
    T.save("ig-X", {"id": "ig-X", "url": "u", "name": "Mine", "channels": ["zzz"], "notes": "keep",
                    "own": True, "from_post": {"post": "big", "x": 6.1}})
    monkeypatch.setattr(T, "sheets", lambda v, dest: [])
    import reelgen.llm as llm
    monkeypatch.setattr(llm.LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(llm.LLM, "ask", lambda self, name, variables, **kw: good())
    t = T.read("ig-X", {"model_default": "m"}, step=lambda m: None)
    assert t["name"] == "Mine" and t["notes"] == "keep" and t["channels"] == ["zzz"]
    assert t["own"] is True and t["from_post"] == {"post": "big", "x": 6.1}     # an own winner stays one (phase 5)
    assert t["duration_s"] == 25.0 and t["pace_wps"] == 0.16 and t["language"] == "hinglish"
    assert t["genre"] == "other" and t["read_by"] == "m"
    assert T.load("ig-X")["hook"]["type"] == "rule"


def test_for_story_skips_templates_not_read_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "ROOT", tmp_path)
    T.save("ig-stub", {"id": "ig-stub", "channels": ["c"], "genre": "horror"})      # still downloading
    T.save("ig-read", {"id": "ig-read", "channels": ["c"], "genre": "horror", "told_by": "first_person",
                               "hook": {"type": "rule"}, "beats": [{"t0": 0, "t1": 5, "role": "hook"}]})
    assert [t["id"] for t in T.for_story("c", "horror")] == ["ig-read"]
