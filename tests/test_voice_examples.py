import json

import pytest

from reelgen import voice_examples as ve


def _reel(runs, rid, fmt, prod, lang, views, words, dur=30.0, breakdown=False):
    d = runs / rid
    (d / "vault").mkdir(parents=True)
    (d / "anatomy.json").write_text(json.dumps(
        {"format": fmt, "production": prod, "measured": {"language": lang, "duration_s": dur}}))
    meta = {"creator": "c", "views": views, "duration": dur}
    ws = [{"w": w, "start": i * 0.3} for i, w in enumerate(words)]
    if breakdown:
        bd = runs.parent / f"bd-{rid}"
        bd.mkdir()
        (bd / "transcript.json").write_text(json.dumps({"words": ws}))
        meta["breakdown"] = str(bd)
    else:
        meta["breakdown"] = str(runs.parent / "missing")
        half = len(ws) // 2
        (d / "vault" / "pieces.json").write_text(json.dumps(
            {"pieces": [{"words": ws[:half]}, {"words": ws[half:]}]}))
    (d / "vault" / "reel.json").write_text(json.dumps(meta))


def _text(n):
    return [f"w{i}." if i % 5 == 4 else f"w{i}" for i in range(n)]


@pytest.fixture
def runs(tmp_path):
    r = tmp_path / "runs"
    r.mkdir()
    _reel(r, "a", "story", "animation", "hin", 1000, _text(60))
    _reel(r, "b", "story", "talking_head", "eng", 5000, _text(60), breakdown=True)
    _reel(r, "c", "list", "animation", "hin", 9000, _text(60))
    _reel(r, "d", "skit", "mixed", "eng", 100, _text(60))
    _reel(r, "e", "story", "animation", "hin", 99999, _text(10))
    ve.load_reels.cache_clear()
    yield r
    ve.load_reels.cache_clear()


def test_load(runs):
    reels = ve.load_reels(runs)
    assert {r["id"] for r in reels} == {"a", "b", "c", "d", "e"}
    b = next(r for r in reels if r["id"] == "b")
    assert b["language"] == "eng" and b["views"] == 5000 and len(b["tokens"]) == 60


def test_pick_order(runs):
    kind = {"format": "story", "production": "animation", "language": "hinglish"}
    assert [r["id"] for r in ve.pick(kind, 3, runs=runs)] == ["a", "b", "c"]
    assert ve.pick({"format": "story", "language": "english"}, 1, runs=runs)[0]["id"] == "b"
    assert ve.pick({"format": "list", "language": "english"}, 1, runs=runs)[0]["id"] == "c"
    assert ve.pick({"language": "hindi", "production": "mixed"}, 1, runs=runs)[0]["id"] == "c"


def test_pick_exclude_min_words_none(runs):
    kind = {"format": "story"}
    assert [r["id"] for r in ve.pick(kind, 3, exclude=["a"], runs=runs)][0] == "b"
    assert "e" not in [r["id"] for r in ve.pick(kind, 9, runs=runs)]
    assert "e" in [r["id"] for r in ve.pick(kind, 9, runs=runs, min_words=5)]
    assert [r["id"] for r in ve.pick(None, 2, runs=runs)] == ["c", "b"]


def test_examples_text(runs):
    t = ve.examples_text({"format": "story", "production": "animation", "language": "hinglish"}, 1,
                         max_words=10, runs=runs)
    assert t.startswith("### Example 1: a story reel (animation, Hindi), 1,000 views, about 30 s\n<words>\n")
    assert " …\n</words>" in t
    full = ve.examples_text({"format": "story"}, 1, max_words=100, runs=runs)
    assert "…" not in full
    assert "\n\n### Example 2" in ve.examples_text(None, 2, runs=runs)
    assert ve.examples_text(None, 3, runs=runs, exclude="abcde") == ""


def test_sentences():
    toks = ["वह", "थी,", "फिर", "था।", "क्या?", "हाँ...", "—", "आख़िर", "बात"]
    assert sentences_len(toks) == [4, 1, 1, 2]
    assert ve.sentences(['"ok."', "next"]) == [['"ok."'], ["next"]]


def sentences_len(toks):
    return [len(s) for s in ve.sentences(toks)]


def test_speech():
    s = ve.speech("Ek do teen. Yeh ek lambi si line hai bhai! ₹800 mein 10-12 log")
    assert s["words"] == 14 and s["sentences"] == 3
    assert s["words_per_sentence"] == 4.7 and s["median_words_per_sentence"] == 4.0
    assert s["fragment_share"] == 0.67 and s["numbers"] == 2
    lines = ve.speech(["ek do", "teen char paanch chhe saat"])
    assert lines["sentences"] == 2 and lines["fragment_share"] == 0.5
    assert ve.speech("") == ve.speech([]) == {
        "words": 0, "sentences": 0, "words_per_sentence": 0.0, "median_words_per_sentence": 0.0,
        "fragment_share": 0.0, "numbers": 0}


def test_numbers_per_min():
    assert ve.numbers_per_min(5, 30) == 10.0
    assert ve.numbers_per_min(5, 0) == 0.0


def test_norms(runs):
    n = ve.norms({"format": "story"}, runs=runs, min_reels=2)
    assert n["n"] == 3 and n["format"] == "story"
    assert {"fragment_share_q3", "numbers_per_min_q3", "median_words_q1"} <= set(n)
    allr = ve.norms({"format": "story"}, runs=runs)
    assert allr["n"] == 5 and allr["format"] == "all"
    assert ve.norms(None, runs=runs)["format"] == "all"


def test_norms_empty(tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    assert ve.norms(None, runs=empty) == {"n": 0}


@pytest.mark.skipif(len(list(ve.STUDY.glob("reel-*"))) < 10, reason="real study not present")
def test_real_study():
    ve.load_reels.cache_clear()
    assert len(ve.load_reels()) >= 30
    kind = {"format": "story", "production": "animation", "language": "hinglish"}
    # the study keeps growing (reel-053, a 9.8M-view animated Hindi story, overtook reel-037 on 26 Nov), so the pick is
    # checked for what it must be, not for one reel: the same format, production and language, most viewed first
    picks = ve.pick(kind, 2)
    assert all((r["format"], r["production"], r["language"]) == ("story", "animation", "hin") for r in picks)
    assert picks[0]["views"] >= picks[1]["views"]


def test_norms_read_each_reel_as_one_text(tmp_path):
    from reelgen import voice_examples as ve
    run = tmp_path / "reel-x"
    (run / "vault").mkdir(parents=True)
    (run / "anatomy.json").write_text(json.dumps({"format": "story", "production": "animation",
                                                  "measured": {"language": "hin", "duration_s": 30.0}}))
    (run / "vault" / "reel.json").write_text(json.dumps({"creator": "c", "views": 5, "duration": 30.0, "breakdown": ""}))
    text = "Ek din Rekha ne apni beti se poocha ki aaj kitna kamaya. " * 8
    (run / "vault" / "pieces.json").write_text(json.dumps({"pieces": [{"words": [{"w": t, "start": 0} for t in text.split()]}]}))
    ve.load_reels.cache_clear()
    n = ve.norms({"format": "story"}, runs=tmp_path, min_reels=1)
    ve.load_reels.cache_clear()
    assert n["fragment_share_q3"] == 0.0 and n["median_words_q1"] == 12.0
