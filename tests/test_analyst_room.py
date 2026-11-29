"""The analysts and the learnings pool inside the template flow and the writers' room (LLM and network faked)."""
import json
import sys
import types

import pytest

from reelgen import analysts, learnings, templates
from reelgen.room import analyst_room, common, direct, judges, run, takes, writer

KIND = {"format": "story", "production": "animation", "language": "english", "genre": "horror"}
INP = {"story": "s", "source": "src", "source_kind": "brief", "telling": "", "kind": KIND, "audience": None,
       "length_s": None, "exclude_reels": [], "templates": ["t1"], "template": None, "channel": "ch"}
T = {"id": "t1", "name": "N", "duration_s": 30, "pace_wps": 2.0, "genre": "horror", "ask": {"kind": "none"},
     "hook": {}, "beats": [], "ending": {}}
ANALYSES = {k: {"kind": k, "summary": k} for k in ("hook", "script", "cta", "composition")}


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
def work(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path / "work")
    holder = {}
    monkeypatch.setattr(common, "llm", lambda cfg, story: holder["f"])
    return holder


@pytest.fixture
def pool(monkeypatch):
    monkeypatch.setattr(analysts, "load", lambda tid: dict(ANALYSES))
    monkeypatch.setattr(analysts, "writer_text", lambda a: "WRITER TEXT " + ",".join(sorted(a)))
    monkeypatch.setattr(learnings, "for_writer", lambda g, c=None, cfg=None: f"LEARN {g} {c}")
    monkeypatch.setattr(learnings, "for_grader", lambda g, k, c=None, cfg=None: f"GRADER {k}")


# ------------------------------------------------------------------ prompt variables

def test_writer_vars_on_and_off(pool):
    v = analyst_room.writer_vars(INP, T, {})
    assert v["analysis"].startswith("## How the template works") and "WRITER TEXT" in v["analysis"]
    assert v["learnings"].startswith("## What winning reels") and "LEARN horror ch" in v["learnings"]
    assert analyst_room.writer_vars(INP, T, {"analysts_on": False}) == {"analysis": "", "learnings": ""}


def test_genre_channel_sources():
    assert analyst_room.genre_channel({"kind": {"genre": "g", "channel": "c2"}}, {"genre": "x"}) == ("g", "c2")
    assert analyst_room.genre_channel({"kind": {}, "channel": "c"}, {"genre": "x"}) == ("x", "c")
    assert analyst_room.genre_channel({}, None) == ("", None)


def test_takes_variables(work, pool, monkeypatch):
    mod = types.ModuleType("reelgen.templates")
    mod.load = lambda tid: T
    mod.skeleton_text = lambda t, words=False: "SKEL"
    monkeypatch.setattr(takes, "validate_templates", lambda m: (lambda d: None))
    monkeypatch.setitem(sys.modules, "reelgen.templates", mod)
    monkeypatch.setattr("reelgen.templates", mod, raising=False)
    import reelgen
    monkeypatch.setattr(reelgen, "templates", mod, raising=False)
    for cfg, has in (({"model_default": "m", "model_compose": "mc"}, True),
                     ({"model_default": "m", "model_compose": "mc", "analysts_on": False}, False)):
        work["f"] = Fake({"room_t_takes": {"takes": [], "recommended": 0, "why": "x"}})
        takes.run("st", cfg, INP, {}, {"templates": ["t1"]})
        _, v, _ = work["f"].calls[0]
        assert ("### How it works (four analysts)\nWRITER TEXT" in v["templates"]) is has
        assert bool(v["learnings"]) is has


def test_writer_template_variables(work, pool, monkeypatch):
    work["f"] = Fake({"room_t_write": {"lines": []}})
    monkeypatch.setattr(writer, "validate_template_words", lambda *a, **k: None)
    monkeypatch.setattr(writer, "_speakers_text", lambda c: "")
    monkeypatch.setattr(writer, "wave_template", lambda t, i: t)
    monkeypatch.setattr(writer, "effective_ask", lambda t: "none")
    mod = types.ModuleType("reelgen.templates")
    mod.skeleton_text = lambda t, words=False: "SKEL"
    monkeypatch.setitem(sys.modules, "reelgen.templates", mod)
    import reelgen
    monkeypatch.setattr(reelgen, "templates", mod, raising=False)
    cfg = {"model_default": "m", "model_compose": "mc"}
    for c, has in ((cfg, True), ({**cfg, "analysts_on": False}, False)):
        writer._write_template("st", c, INP, {"title": "x", "template": "t1"}, {}, T, [], None, None, 0, "")
        _, v, _ = work["f"].calls[-1]
        assert bool(v["analysis"]) is has and bool(v["learnings"]) is has


# ------------------------------------------------------------------ the draft

WORDS = {"speakers": [], "lines": [{"speaker": "narrator", "text": "one two three four", "beat": "hook"},
                                   {"speaker": "narrator", "text": "five six", "beat": "turn"}],
         "openings": [{"angle": "a", "line": "open", "card": "CARD"}], "send_line": "send it", "caption": "cap"}


def test_draft_text():
    t = analyst_room.draft_text(WORDS, T)
    assert "1. [hook] (~0.0 s) NARRATOR: one two three four" in t
    assert "2. [turn] (~2.0 s) NARRATOR: five six" in t
    assert "Hook card: CARD" in t and "Send line: send it" in t and "Caption: cap" in t


def test_picture_text():
    s = {"parts": [{"scenes": [{"place": "hall", "transition_in": "cut", "characters": ["a"], "ambience": "wind",
                                "sfx": [{"line": 0, "sound": "thud"}],
                                "lines": [{"speaker": "narrator", "hinglish": "hi", "delivery": "d", "picture": "p"}]}]}]}
    t = analyst_room.picture_text(s)
    assert "Scene 1: hall (in by cut)" in t and "thud" in t and "picture: p" in t


# ------------------------------------------------------------------ judging

def _view(score=8, swiped=None):
    return {"score": score, "swiped_at": swiped}


def _grades(h=8, s=8, c=8, copied=()):
    mk = lambda k, v: {"kind": k, "score": v, "checks": [], "fixes": [{"where": "w", "problem": "pr", "fix": "fx"}],
                       "verdict": "v", "copied": list(copied) if k == "hook" else []}
    return {"hook": mk("hook", h), "script": mk("script", s), "cta": mk("cta", c)}


@pytest.fixture
def judging(work, pool, monkeypatch):
    work["f"] = Fake({})
    monkeypatch.setattr(judges, "viewer", lambda *a: _view())
    monkeypatch.setattr(judges, "vs_winner", lambda *a: pytest.fail("vs_winner must not run"))
    monkeypatch.setattr(analyst_room, "analyses_of", lambda tid, cfg: dict(ANALYSES) if analyst_room.on(cfg) else {})
    mod = types.ModuleType("reelgen.templates")
    mod.load = lambda tid: T
    monkeypatch.setitem(sys.modules, "reelgen.templates", mod)
    import reelgen
    monkeypatch.setattr(reelgen, "templates", mod, raising=False)
    seen = {}

    def grade_all(drafts, analyses, learn, story_text, length_text, cfg, log_dir):
        seen.update(drafts=drafts, learn=learn, length=length_text)
        return seen["grades"]
    monkeypatch.setattr(analysts, "grade_all", grade_all)
    return seen


def test_judge_round_uses_analysts(judging):
    judging["grades"] = _grades()
    j = judges.judge_round("st", {"model_default": "m", "model_compose": "mc"}, INP, WORDS, T, 0)
    assert set(judging["drafts"]) == {"hook", "script", "cta"} and judging["learn"]["hook"] == "GRADER hook"
    assert j["passed"] and j["winner"] == {} and j["analyst_mean"] == 8.0
    assert common.read("st", "judged_r0.json")["analysts"]["hook"]["score"] == 8


def test_judge_round_fails_on_low_score_or_copied(judging):
    cfg = {"model_default": "m", "model_compose": "mc"}
    judging["grades"] = _grades(s=5)
    assert not judges.judge_round("st", cfg, INP, WORDS, T, 0)["passed"]
    judging["grades"] = _grades(copied=["a line"])
    assert not judges.judge_round("st", cfg, INP, WORDS, T, 1)["passed"]


def test_judge_round_off_keeps_the_winner_path(judging, monkeypatch):
    monkeypatch.setattr(judges, "vs_winner", lambda *a: {"hold_up": "yes", "verdict": "v"})
    j = judges.judge_round("st", {"model_default": "m", "model_compose": "mc", "analysts_on": False}, INP, WORDS, T, 0)
    assert j["winner"]["hold_up"] == "yes" and "analysts" not in j


def test_notes_and_best():
    j = {"viewer": [_view()], "mean": 8, "analysts": _grades(h=4, copied=["stolen line"]), "winner": {}}
    n = judges.notes(j)
    assert "Hook analyst: 4/10" in n and "pr → fx" in n and "Copied from the winning reel" in n and "stolen line" in n
    assert "holds up" not in n
    rounds = [({}, {"swiped": False, "mean": 9, "analyst_mean": 4, "analysts": {"x": 1}}),
              ({}, {"swiped": False, "mean": 7, "analyst_mean": 8, "analysts": {"x": 1}}),
              ({}, {"swiped": True, "mean": 10, "analyst_mean": 10, "analysts": {"x": 1}})]
    assert judges.best(rounds) == 1


def test_round_summary_and_verdict_in_analyst_mode():
    j = {"round": 1, "mean": 7, "swiped": False, "passed": False, "winner": {}, "analysts": _grades(7, 6, 8)}
    assert run._verdict(j) == "hook 7, script 6, cta 8"
    assert run._round_summary(j)["analysts"] == {"hook": 7, "script": 6, "cta": 8}
    old = {"round": 0, "mean": 7, "swiped": False, "passed": True, "winner": {"hold_up": "yes"}}
    assert run._round_summary(old)["hold_up"] == "yes" and "analysts" not in run._round_summary(old)


# ------------------------------------------------------------------ the picture

def _built(tag):
    script = {"parts": [{"scenes": [{"place": tag, "transition_in": "cut", "characters": [], "ambience": "", "sfx": [],
                                     "lines": []}]}], "room": {}}
    return {"script": script, "hooks": {"parts": [{"cta": None}]}, "before": {}, "answer": {"tag": tag}}


@pytest.fixture
def directing(work, pool, monkeypatch):
    work["f"] = Fake({})
    calls, saved = [], []

    def drun(story, cfg, inp, words, bible, take, note=None, previous=None, keep=None):
        calls.append((note, previous))
        if keep is not None:
            keep["answer"] = {"tag": "second" if note else "first"}
        return _built("second" if note else "first")
    monkeypatch.setattr(direct, "run", drun)
    monkeypatch.setattr(direct, "save", lambda story, b: saved.append(b["script"]["parts"][0]["scenes"][0]["place"]))
    monkeypatch.setattr(analyst_room, "analyses_of", lambda tid, cfg: dict(ANALYSES) if analyst_room.on(cfg) else {})
    monkeypatch.setattr(analyst_room, "story_text", lambda s, t: "story")
    mod = types.ModuleType("reelgen.templates")
    mod.load = lambda tid: T
    monkeypatch.setitem(sys.modules, "reelgen.templates", mod)
    import reelgen
    monkeypatch.setattr(reelgen, "templates", mod, raising=False)
    return calls, saved


def _direct(scores):
    it = iter(scores)
    return lambda *a, **k: {"kind": "composition", "score": next(it), "checks": [], "fixes": [], "verdict": "v",
                            "copied": []}


@pytest.mark.parametrize("scores,place,redirects", [([8], "first", 0), ([5, 8], "second", 1), ([6, 4], "first", 1)])
def test_direct_locked_redirects_once_and_keeps_the_better(directing, monkeypatch, scores, place, redirects):
    calls, saved = directing
    monkeypatch.setattr(analysts, "grade", _direct(scores))
    out = run.direct_locked("st", {"model_default": "m", "model_compose": "mc", "rulebook_version": 1}, INP, WORDS,
                            {"characters": []}, {"template": "t1", "title": "x"}, T, {"rounds": [], "best": 0})
    assert out["script"]["parts"][0]["scenes"][0]["place"] == place
    assert len(calls) == 1 + redirects
    if redirects:
        assert "Composition analyst" in calls[1][0] and calls[1][1] == {"tag": "first"}
    assert out["script"]["room"]["picture_score"] == max(scores) if place == "second" or len(scores) == 1 else scores[0]
    rec = common.read("st", "picture_graded.json")
    assert rec["first"]["score"] == scores[0] and (len(scores) == 1 or rec["second"]["score"] == scores[1])


def test_direct_locked_off_does_not_grade(directing, monkeypatch):
    calls, _ = directing
    monkeypatch.setattr(analysts, "grade", lambda *a, **k: pytest.fail("no grading"))
    out = run.direct_locked("st", {"model_default": "m", "model_compose": "mc", "analysts_on": False}, INP, WORDS,
                            {"characters": []}, {"template": "t1", "title": "x"}, T, {"rounds": [], "best": 0})
    assert len(calls) == 1 and "picture_score" not in out["script"]["room"]


# ------------------------------------------------------------------ templates.add / analyse

@pytest.fixture
def tpl(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "ROOT", tmp_path / "templates")
    media = tmp_path / "templates" / "ig-abc" / "media"
    media.mkdir(parents=True)
    for n, c in (("reel.mp4", "x"), ("meta.json", json.dumps({"duration": 20, "creator": "c"})), ("scribe.json", "{}")):
        (media / n).write_text(c)
    fetch = types.ModuleType("fetch")
    fetch.find_links = lambda u: [("https://www.instagram.com/reel/abc/", "abc")]
    monkeypatch.setitem(sys.modules, "fetch", fetch)
    order = []
    monkeypatch.setattr(analysts, "analyse_template", lambda tid, cfg, **k: order.append("analyse") or {})
    monkeypatch.setattr(analysts, "load", lambda tid: {"hook": {"lessons": []}})
    monkeypatch.setattr(analysts, "finder_lookup", lambda tid: {"views": 100, "views_vs_usual": 3})
    monkeypatch.setattr(templates, "read", lambda tid, cfg, step=print: order.append("read") or
                        {"id": tid, "genre": "horror", "stats": {}, "channels": ["ch"]})
    monkeypatch.setattr(learnings, "merge", lambda genre, tid, an, cfg, **k: order.append(("merge", genre, k)) or {})
    return order


def test_add_runs_analyse_read_merge(tpl):
    t = templates.add("u", ["ch"], {})
    assert tpl[:2] == ["analyse", "read"] and tpl[2][0] == "merge" and tpl[2][1] == "horror"
    assert tpl[2][2]["channel"] == "ch" and tpl[2][2]["info"] == {"views": 100, "x_usual": 3}
    assert t["id"] == "ig-abc"


def test_add_survives_an_analyst_failure(tpl, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(analysts, "analyse_template", boom)
    msgs = []
    templates.add("u", [], {}, step=msgs.append)
    assert "read" in tpl and any(m.startswith("Analysts failed") for m in msgs)


def test_add_survives_a_merge_failure(tpl, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(learnings, "merge", boom)
    msgs = []
    assert templates.add("u", [], {}, step=msgs.append)["id"] == "ig-abc"
    assert any("Pooling the lessons failed" in m for m in msgs)


def test_add_off_only_reads(tpl):
    templates.add("u", [], {"analysts_on": False})
    assert tpl == ["read"]


def test_analyse_existing(tpl):
    templates.save("ig-abc", {"id": "ig-abc", "channels": ["ch"]})
    templates.analyse("ig-abc", {}, force=True, kinds=["hook"])
    assert tpl[:2] == ["analyse", "read"] and tpl[2][0] == "merge"


def test_read_passes_analyses(tmp_path, monkeypatch):
    for on, want in ((True, "READER"), (False, "(not analysed)")):
        monkeypatch.setattr(analysts, "load", lambda tid: {"hook": {}})
        monkeypatch.setattr(analysts, "reader_text", lambda a: "READER")
        assert templates._analyses_text("x", {"analysts_on": on}) == want
    monkeypatch.setattr(analysts, "load", lambda tid: {})
    assert templates._analyses_text("x", {}) == "(not analysed)"


def test_grade_schema_requires_copied():
    assert "copied" in analysts.GRADE_SCHEMA["required"]
