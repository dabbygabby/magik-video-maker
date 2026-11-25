import json

import pytest

from reelgen import rulebook, voice_examples as ve
from reelgen.config import load_config
from reelgen.llm import LLM
from reelgen.room import common, model_reel, research, takes

KIND = {"format": "story", "production": "animation", "language": "hinglish"}
INP = {"story": "s", "source": "a source text", "source_kind": "brief", "telling": "", "kind": KIND,
       "audience": None, "length_s": None, "exclude_reels": []}
CFG = {"model_default": "m-def", "model_compose": "m-comp"}


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables, kw))
        a = self.answers[name]
        if kw.get("validate"):
            kw["validate"](a)
        return a


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path / "work")
    holder = {}
    monkeypatch.setattr(common, "llm", lambda cfg, story: holder["f"])
    return holder


def _research():
    return {"topic": "t", "facts": [{"fact": f"f{i}", "source": "https://x.com", "use": "u"} for i in range(3)],
            "situations": [{"situation": "s", "source": ""}], "terms": [{"term": "a", "meaning": "b"}],
            "risks": [], "searched": ["q"]}


def test_research(tmp_path, fake):
    fake["f"] = Fake({"room_research": _research()})
    out = research.run("st", CFG, INP)
    name, v, kw = fake["f"].calls[0]
    assert kw["web"] is True and kw["model"] == "m-def" and kw["max_tokens"] == 12000
    assert v["telling"] == "(none)"
    assert json.loads((tmp_path / "work/st/room/research.json").read_text())["topic"] == out["topic"]


def test_research_validate():
    bad = _research()
    bad["facts"][1]["source"] = "no link"
    with pytest.raises(ValueError, match="fact 2"):
        research.validate(bad)
    bad = _research()
    bad["facts"] = bad["facts"][:2]
    with pytest.raises(ValueError, match="at least 3"):
        research.validate(bad)


def _study(tmp_path):
    runs = tmp_path / "runs"

    def reel(rid, fmt, lang, views):
        d = runs / rid
        (d / "vault").mkdir(parents=True)
        (d / "anatomy.json").write_text(json.dumps({
            "format": fmt, "production": "animation", "measured": {"language": lang, "duration_s": 30},
            "read": {"topic": f"topic {rid}", "format_detail": "fd", "structure": "st",
                     "beats": [{"t0": 0, "t1": 3, "role": "hook", "what": "w"}],
                     "payoff": {"what": "the payoff"}, "notable": ["n1"],
                     "retention_devices": [{"device": "loop", "what": "ends where it began"}]}}))
        ws = [{"w": f"w{i}." if i % 5 == 4 else f"w{i}", "start": i * 0.3} for i in range(60)]
        (d / "vault" / "pieces.json").write_text(json.dumps({"pieces": [{"words": ws}]}))
        (d / "vault" / "reel.json").write_text(json.dumps(
            {"creator": "c", "views": views, "duration": 30, "breakdown": str(tmp_path / "none")}))

    reel("a", "story", "hin", 100)
    reel("b", "list", "hin", 9000)
    reel("c", "story", "eng", 50)
    ve.load_reels.cache_clear()
    return runs


def test_candidates_and_model(tmp_path, fake):
    runs = _study(tmp_path)
    try:
        assert [c["id"] for c in model_reel.candidates(KIND, runs=runs)] == ["a", "c", "b"]
        assert [c["id"] for c in model_reel.candidates(KIND, exclude=["a"], runs=runs)] == ["c", "b"]
        assert model_reel.candidates(KIND, runs=runs)[0]["topic"] == "topic a"
        m = model_reel.build("a", "why", ["b"], runs=runs)
        assert m["payoff"] == "the payoff" and m["beats"][0]["role"] == "hook"
        assert m["transcript"].startswith("w0") and m["devices"] == ["loop: ends where it began"]
        v = model_reel._validator({"a", "b"})
        with pytest.raises(ValueError):
            v({"reel": "zzz", "why": "x", "also": []})
        with pytest.raises(ValueError):
            v({"reel": "a", "why": "x", "also": ["a"]})
        v({"reel": "a", "why": "x", "also": ["b"]})
    finally:
        ve.load_reels.cache_clear()


def test_model_run(tmp_path, fake, monkeypatch):
    runs = _study(tmp_path)
    real = model_reel.candidates
    monkeypatch.setattr(model_reel, "candidates", lambda k, e=(), n=12: real(k, e, n, runs=runs))
    try:
        fake["f"] = Fake({"room_model": {"reel": "a", "why": "fits", "also": []}})
        # build() reads the default study, so point it at ours by patching voice_examples.STUDY users
        orig = model_reel.build
        monkeypatch.setattr(model_reel, "build", lambda r, w, a: orig(r, w, a, runs=runs))
        out = model_reel.run("st", CFG, INP, _research())
        assert out["reel"] == "a" and out["why"] == "fits" and out["beats"]
        assert "### a" in fake["f"].calls[0][1]["candidates"]
        assert (tmp_path / "work/st/room/model.json").is_file()
    finally:
        ve.load_reels.cache_clear()


def _take(t):
    return {"title": t, "angle": "a", "tone": "t", "story": "s", "point": "p", "value": "v", "send_to": "x",
            "uses": ["f0"], "shape": "sh"}


def test_takes(tmp_path, fake):
    good = {"takes": [_take("A"), _take("B"), _take("C")], "recommended": 1, "why": "w"}
    fake["f"] = Fake({"room_takes": good})
    out = takes.run("st", CFG, INP, _research(), {"reel": "a"}, note="n")
    kw = fake["f"].calls[0][2]
    assert kw["note"] == "n" and kw["model"] == "m-comp" and out["chosen"] is None
    with pytest.raises(ValueError, match="exactly 3"):
        takes.validate({**good, "takes": good["takes"][:2]})
    with pytest.raises(ValueError, match="different titles"):
        takes.validate({**good, "takes": [_take("A"), _take("a"), _take("C")]})
    with pytest.raises(ValueError, match="recommended"):
        takes.validate({**good, "recommended": 3})
    res = takes.choose("st", 2, "  my edit ")
    assert res["chosen"] == 2 and res["edited"] == "my edit"
    assert takes.choose("st", 0)["edited"] is None
    with pytest.raises(ValueError):
        takes.choose("st", 5)


def test_prompts_render():
    llm = object.__new__(LLM)
    llm.cfg = rulebook.for_kind(load_config(), KIND, rulebook.draft())
    base = {"source_kind": "brief", "source": "s", "telling": "(none)", "audience": "a", "kind": "k"}
    llm.render_prompt("room_research", base)
    llm.render_prompt("room_model", {"story": "s", "kind": "k", "audience": "a", "candidates": "c"})
    llm.render_prompt("room_takes", {**base, "language": "hinglish", "length": "l", "research": "r", "model": "m",
                                   "cast": "c"})


def test_a_why_that_names_another_take_than_recommended_is_sent_back():
    good = {"takes": [{k: (["u"] if k == "uses" else f"{k} {i}") for k in takes._FIELDS} for i in range(3)],
            "recommended": 1, "why": "Take 2 opens on the mistake."}
    takes.validate(good)
    takes.validate({**good, "why": "It opens on the mistake."})
    with pytest.raises(ValueError, match="counts from 0"):
        takes.validate({**good, "recommended": 2})
