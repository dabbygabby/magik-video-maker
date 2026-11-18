import pytest

import reelgen.llm as llm_mod
from reelgen.llm import LLM, LLMError
from reelgen.stages.s3_words import (
    build_sentences, clean_words, has_devanagari, has_latin, make_validator,
    reference_for_window)

FPS = 30


def r(w, s, e):
    return {"w": w, "start": s, "end": e, "p": 0.9}


def loud(d):
    return [0.5] * int(d * FPS)


def test_punct_merge():
    out = clean_words([r("Papa", 0, .4), r(",", .4, .45), r("hans", .5, .9), r("।", .9, 1.0)], 5, loud(5), FPS)
    assert [w["w"] for w in out] == ["Papa,", "hans।"]
    out = clean_words([r("...", 0, .1), r("a", .2, .5)], 5, loud(5), FPS)
    assert [w["w"] for w in out] == ["a"]


def test_clamp_and_drop_end():
    out = clean_words([r("a", -1, .5), r("b", 4.99, 6), r("c", 5.5, 6)], 5, loud(5), FPS)
    assert [w["w"] for w in out] == ["a"]
    assert out[0]["start"] == 0


def test_monotonic_and_min_dur():
    out = clean_words([r("a", 1, 1.01), r("b", .5, .6)], 5, loud(5), FPS)
    assert out[1]["start"] == 1
    assert out[0]["end"] - out[0]["start"] >= 0.08 - 1e-9
    assert out[1]["end"] >= out[1]["start"] + 0.08 - 1e-9


def test_trailing_silence():
    env = [0.5] * 90 + [0.0] * 60  # 5 s
    out = clean_words([r("a", 1, 1.5), r("ghost", 4.0, 4.5)], 5, env, FPS)
    assert [w["w"] for w in out] == ["a"]
    out = clean_words([r("a", 1, 1.5), r("real", 4.0, 4.5)], 5, loud(5), FPS)
    assert len(out) == 2


def test_sentences():
    ws = [{"w": "a", "start": 0, "end": .3}, {"w": "b.", "start": .3, "end": .6},
          {"w": "c", "start": .7, "end": 1}, {"w": "d", "start": 2, "end": 2.3},
          {"w": "e।", "start": 2.4, "end": 2.6}, {"w": "f", "start": 2.7, "end": 3}]
    s = build_sentences(ws)
    assert [x["text"] for x in s] == ["a b.", "c", "d e।", "f"]
    assert s[0]["start"] == 0 and s[0]["end"] == .6


def test_validator():
    v = make_validator(2, "roman")
    v({"words": [{"i": 0, "w": "a"}, {"i": 1, "w": "b"}]})
    for bad in ([{"i": 0, "w": "a"}],
                [{"i": 1, "w": "a"}, {"i": 0, "w": "b"}],
                [{"i": 0, "w": "a"}, {"i": 1, "w": " "}],
                [{"i": 0, "w": "a"}, {"i": 1, "w": "पापा"}]):
        with pytest.raises(ValueError):
            v({"words": bad})
    make_validator(1, "devanagari")({"words": [{"i": 0, "w": "पापा"}]})


def test_script_detect():
    assert has_devanagari("पापा") and not has_devanagari("papa")
    assert has_latin("पा a") and not has_latin("पापा")


def test_reference_window():
    segs = [{"start": 0, "end": 5, "text": "a"}, {"start": 5, "end": 10, "text": "b"},
            {"start": 10, "end": 15, "text": "c"}]
    assert reference_for_window(segs, 4, 10) == "a b"


def test_render_prompt(tmp_path, monkeypatch):
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "t.md").write_text("hi {{a}} {{b}}")
    monkeypatch.setattr(llm_mod, "ROOT", tmp_path)
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    L = LLM({}, tmp_path / "log")
    assert L.render_prompt("t", {"a": "x", "b": [1, "é"]}) == 'hi x [\n  1,\n  "é"\n]'
    with pytest.raises(LLMError, match="b"):
        L.render_prompt("t", {"a": "x"})
    with pytest.raises(LLMError):
        L.render_prompt("nope", {})


def test_no_key(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMError):
        LLM({}, tmp_path)


def test_real_prompt(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    out = LLM({}, tmp_path).render_prompt("s3_transliterate", {
        "script": "Roman", "reference_text": "Papa hans diye", "count": 1,
        "words": [{"i": 0, "w": "पापा"}]})
    assert "{{" not in out and "पापा" in out


# ---- merge_repeats / snap_to_voice (added by orchestrator) -------------------------------------
from reelgen.stages.s3_words import merge_repeats, snap_to_voice


def test_merge_repeats_keeps_short_exact_repeats():
    ws = [{"w": "बार", "start": 2.08, "end": 2.3}, {"w": "बार", "start": 2.3, "end": 2.5}]
    assert [w["w"] for w in merge_repeats(ws)] == ["बार", "बार"]


def test_merge_repeats_keeps_real_repeats():
    ws = [{"w": "jaldi", "start": 1.0, "end": 1.4}, {"w": "jaldi", "start": 1.4, "end": 1.8}]
    assert len(merge_repeats(ws)) == 2


def test_snap_to_voice_moves_start_to_onset():
    fps = 30
    env = [0.0] * 30 + [0.8] * 30          # voice starts at 1.0 s
    ws = [{"w": "Dadi", "start": 0.6, "end": 1.5}]
    out = snap_to_voice(ws, env, fps)
    assert abs(out[0]["start"] - 1.0) < 1e-6 and out[0]["end"] == 1.5


def test_snap_to_voice_leaves_voiced_starts_alone():
    env = [0.8] * 60
    ws = [{"w": "ne", "start": 0.5, "end": 0.7}]
    assert snap_to_voice(ws, env, 30)[0]["start"] == 0.5


def test_snap_to_voice_keeps_min_duration():
    env = [0.0] * 59 + [0.9]
    ws = [{"w": "x", "start": 1.0, "end": 2.0}]
    out = snap_to_voice(ws, env, 30)
    assert out[0]["end"] - out[0]["start"] >= 0.08 - 1e-9


def test_merge_repeats_folds_stutter_fragment():
    ws = [{"w": "तो", "start": 17.62, "end": 17.8}, {"w": "म", "start": 17.8, "end": 17.9},
          {"w": "मेरा", "start": 17.9, "end": 18.02}, {"w": "है", "start": 18.02, "end": 18.3}]
    out = merge_repeats(ws)
    assert [w["w"] for w in out] == ["तो", "मेरा", "है"]
    assert out[1]["start"] == 17.8 and out[1]["end"] == 18.02


def test_snap_to_voice_skips_previous_words_release_tail():
    fps = 30
    # previous phrase decays (0.3 → 0) over the word's first frames, then 0.5 s of silence, then voice
    env = [0.3, 0.25, 0.17, 0.11, 0.05, 0.02] + [0.0] * 10 + [0.6] * 20
    ws = [{"w": "Dadi", "start": 0.0, "end": 1.0}]
    out = snap_to_voice(ws, env, fps)
    assert abs(out[0]["start"] - 16 / fps) < 1e-3


def test_snap_to_voice_ignores_short_internal_dips():
    env = [0.6] * 10 + [0.05] * 2 + [0.6] * 10   # a 2-frame plosive closure
    ws = [{"w": "chitthi", "start": 0.0, "end": 0.7}]
    assert snap_to_voice(ws, env, 30)[0]["start"] == 0.0
