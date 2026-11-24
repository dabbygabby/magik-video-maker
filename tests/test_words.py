import json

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
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: None)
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


import types
from concurrent.futures import ThreadPoolExecutor  # noqa: F401
from reelgen.job import StageError
from reelgen.stages import s3_words as s3


def _words(n, end_every=None):
    return [{"w": f"w{i}" + ("." if end_every and (i + 1) % end_every == 0 else ""),
             "start": float(i), "end": i + 0.5} for i in range(n)]


def test_split_batches_sizes_and_sentence_breaks():
    ws = _words(300)
    b = s3.split_batches(ws, 120)
    assert [len(x) for x in b] == [120, 120, 60]
    assert sum(b, []) == list(range(300))
    ws = _words(300, end_every=50)  # sentence ends at 50, 100, 150...
    b = s3.split_batches(ws, 120)
    assert [len(x) for x in b] == [100, 100, 100] or all(len(x) <= 120 for x in b)
    assert all(ws[x[-1]]["w"].endswith(".") for x in b[:-1])
    assert sum(b, []) == list(range(300))


def test_batch_reference_window():
    ws = _words(30)  # word times 0..29.5
    segs = [{"start": 100 + s, "end": 110 + s, "text": f"seg{s}"} for s in range(0, 100, 10)]
    # words 10..19 -> absolute 110..119.5, padded 108..121.5 -> segs at 100-110, 110-120, 120-130
    assert s3.batch_reference(segs, 100.0, ws, list(range(10, 20))) == "seg0 seg10 seg20"
    assert s3.batch_reference(segs, 100.0, ws, list(range(10, 20)), pad=0) == "seg10"


class _StubLLM:
    fail = set()
    calls = []

    def __init__(self, cfg, d):
        pass

    def ask(self, name, vars_, *, schema, validate, **kw):
        type(self).calls.append(vars_)
        first = vars_["words"][0]["w"]
        if first in type(self).fail:
            raise LLMError("boom")
        d = {"words": [{"i": x["i"], "w": x["w"].upper()} for x in vars_["words"]]}
        validate(d)
        return d


def _run_respell(monkeypatch, tmp_path, n, needs, fail=()):
    monkeypatch.setattr(s3, "LLM", _StubLLM)
    _StubLLM.fail, _StubLLM.calls = set(fail), []
    ws = _words(n, end_every=40)
    job = types.SimpleNamespace(llm_dir=tmp_path)
    segs = [{"start": 100.0, "end": 100.0 + n + 5, "text": "ref"}]
    out = s3._respell(job, {"translit_batch_words": 100}, ws, segs, 100.0, "ref", "roman", True, needs,
                      s3.Console(quiet=True))
    return ws, out


def test_respell_single_call_when_small(monkeypatch, tmp_path):
    ws, ran = _run_respell(monkeypatch, tmp_path, 100, False)
    assert ran and len(_StubLLM.calls) == 1 and ws[0]["w"] == "W0" and ws[-1]["w"].startswith("W99")


def test_respell_batches_map_back_in_order(monkeypatch, tmp_path):
    ws, ran = _run_respell(monkeypatch, tmp_path, 250, False)
    assert ran and len(_StubLLM.calls) >= 3
    assert all(c["count"] <= 100 and c["words"][0]["i"] == 0 for c in _StubLLM.calls)
    assert [w["w"] for w in ws] == [f"W{i}" + ("." if (i + 1) % 40 == 0 else "") for i in range(250)]


def test_respell_failed_batch_keeps_original(monkeypatch, tmp_path):
    first_of_second = None
    ws0 = _words(250, end_every=40)
    b = s3.split_batches(ws0, 100)
    first_of_second = ws0[b[1][0]]["w"]
    ws, ran = _run_respell(monkeypatch, tmp_path, 250, False, fail=[first_of_second])
    assert ran
    assert ws[b[1][0]]["w"] == first_of_second  # untouched
    assert ws[0]["w"] == "W0" and ws[b[2][0]]["w"].startswith("W")


def test_respell_failed_batch_with_needs_raises(monkeypatch, tmp_path):
    ws0 = _words(250, end_every=40)
    b = s3.split_batches(ws0, 100)
    with pytest.raises(StageError, match="batch 2/"):
        _run_respell(monkeypatch, tmp_path, 250, True, fail=[ws0[b[1][0]]["w"]])



def test_backend_order(monkeypatch):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: None)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "t")
    assert llm_mod.backends({}) == ["claude_code", "api"]
    assert llm_mod.backends({"llm_backend": "api"}) == ["api"]
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    assert llm_mod.backends({}) == ["api"]                       # auto uses a session only with a token
    assert llm_mod.backends({"llm_backend": "claude_code"}) == ["claude_code", "api"]


def test_session_failure_falls_back_to_the_api(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: "t")
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    L = LLM({"model_default": "m"}, tmp_path)

    def cc(*a, **k):
        raise LLMError("usage limit reached")
    monkeypatch.setattr(L, "_call_cc", cc)
    monkeypatch.setattr(L, "_call_api", lambda *a, **k: {"text": "hi", "stop_reason": "end_turn", "usage": None,
                                                     "served_by": "m", "request_id": None})
    (tmp_path / "p").mkdir()
    monkeypatch.setattr(llm_mod, "ROOT", tmp_path / "p")
    (tmp_path / "p" / "prompts").mkdir()
    (tmp_path / "p" / "prompts" / "t.md").write_text("hello")
    assert L.ask("t", {}) == "hi"
    log = json.loads(next((tmp_path).glob("*_t.json")).read_text())
    assert log["backend"] == "api" and "usage limit" in log["backend_errors"][0]


def test_token_only_mode_never_uses_the_api(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("REELGEN_LLM_MODE", "token_only")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: "t")
    L = LLM({"model_default": "m"}, tmp_path)
    assert L.backends == ["claude_code"] and L.client is None
    monkeypatch.setenv("REELGEN_LLM_MODE", "api_only")
    assert llm_mod.backends({}) == ["api"]
    monkeypatch.setenv("REELGEN_LLM_MODE", "token_then_api")
    assert llm_mod.backends({}) == ["claude_code", "api"]
    monkeypatch.setenv("REELGEN_LLM_MODE", "token_only")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: None)
    with pytest.raises(LLMError, match="token_only needs CLAUDE_CODE_OAUTH_TOKEN"):
        llm_mod.backends({})
    monkeypatch.setenv("REELGEN_LLM_MODE", "bogus")
    with pytest.raises(LLMError, match="REELGEN_LLM_MODE"):
        llm_mod.backends({})


def test_token_only_waits_for_a_new_token_after_a_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("REELGEN_LLM_MODE", "token_only")
    monkeypatch.setattr(llm_mod, "WAIT_FILE", tmp_path / "WAITING.txt")
    tokens = {"t": "old"}
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: tokens["t"])
    L = LLM({"model_default": "m", "claude_token_wait": 5}, tmp_path)
    calls = []

    def cc(*a, **k):
        calls.append(tokens["t"])
        if tokens["t"] == "old":
            llm_mod._CC_DOWN.update(reason="usage limit reached", token="old")
            raise llm_mod.SessionBlocked("usage limit reached")
        return {"text": "ok", "stop_reason": "end_turn", "usage": None, "served_by": "m", "request_id": None}
    monkeypatch.setattr(L, "_call_cc", cc)
    sleeps = []

    def fake_sleep(s):                       # the user drops a new token into .env while the run waits
        sleeps.append(s)
        tokens["t"] = "new"
    monkeypatch.setattr(llm_mod.time, "sleep", fake_sleep)
    rec = {}
    out = L._call("m", None, None, 100, None, [{"type": "text", "text": "x"}], rec)
    assert out["text"] == "ok" and calls == ["old", "new"] and rec["backend"] == "claude_code"
    assert not (tmp_path / "WAITING.txt").exists() and not llm_mod._CC_DOWN and sleeps


def test_blocked_patterns():
    for msg in ("Claude AI usage limit reached|1731960000", "You've hit your limit · resets 11pm",
                "OAuth token has expired. Please run /login", "Invalid API key · Please run /login"):
        assert llm_mod._BLOCKED.search(msg), msg
    assert not llm_mod._BLOCKED.search("Overloaded")


def test_session_limit_message_is_recognised():
    assert llm_mod._BLOCKED.search("You've hit your session limit · resets 1am (Asia/Calcutta)")
    assert llm_mod._BLOCKED.search("You've hit your weekly limit · resets Mon 5pm")


def test_token_only_retries_the_same_token_after_a_reset(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("REELGEN_LLM_MODE", "token_only")
    monkeypatch.setattr(llm_mod, "WAIT_FILE", tmp_path / "WAITING.txt")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: "same")
    llm_mod._CC_DOWN.clear()
    L = LLM({"model_default": "m", "claude_token_wait": 100, "claude_token_retry": 0}, tmp_path)
    state = {"n": 0}

    def cc(*a, **k):
        state["n"] += 1
        if state["n"] == 1:                       # limit hit, then the user resets it: same token works on the retry
            llm_mod._CC_DOWN.update(reason="You've hit your session limit", token="same")
            raise llm_mod.SessionBlocked("You've hit your session limit")
        return {"text": "ok", "stop_reason": "end_turn", "usage": None, "served_by": "m", "request_id": None}
    monkeypatch.setattr(L, "_call_cc", cc)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    out = L._call("m", None, None, 100, None, [{"type": "text", "text": "x"}], {})
    assert out["text"] == "ok" and state["n"] == 2 and not (tmp_path / "WAITING.txt").exists() and not llm_mod._CC_DOWN
