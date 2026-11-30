"""A teacher's methods as rulebook rules (reelgen/craft.py): on/off switch, grading ids, card numbers, draft shape."""
import re
from pathlib import Path

import pytest

from reelgen import analysts as A
from reelgen import craft, rulebook, scriptgen
from reelgen.llm import LLM
from reelgen.room import analyst_room, writer
from reelgen.studio import stories

import test_room_templates as rt

ROOT = Path(__file__).resolve().parent.parent


def _rule(rid, source="creator", section="p.craft", text="- **Do** the thing", order=0):
    return {"id": rid, "title": rid, "source": source, "status": "active", "strength": "should",
            "placements": [{"section": section, "text": text, "order": order}]}


def _book(*rules):
    return {"sections": {"p.craft": {"step": "script", "prompt": "p", "header": "## Methods"}}, "rules": list(rules)}


ADV = _rule("craft.hook-triple", "advice", text="- **Triple** the hook")
OWN = _rule("x.mine", "creator", text="- creator text")


# 1
@pytest.mark.parametrize("cfg", [None, {}, {"craft_on": True}])
def test_active_keeps_advice(cfg):
    ids = [r["id"] for r in rulebook.active(_book(ADV, OWN), None, cfg)]
    assert ids == ["craft.hook-triple", "x.mine"]


def test_active_drops_advice_when_off():
    assert [r["id"] for r in rulebook.active(_book(ADV, OWN), None, {"craft_on": False})] == ["x.mine"]


# 2
def test_section_text():
    book = _book(ADV, OWN)
    both = rulebook.section_text(book, "p.craft", None, {})
    assert "Triple" in both and "creator text" in both and both.startswith("## Methods")
    off = rulebook.section_text(book, "p.craft", None, {"craft_on": False})
    assert "creator text" in off and "Triple" not in off
    assert rulebook.section_text(_book(ADV), "p.craft", None, {"craft_on": False}) == ""


# 3
def test_strengths_of():
    book = _book(ADV, OWN)
    assert "craft.hook-triple" not in scriptgen.strengths_of({"rulebook": book, "craft_on": False})
    s = scriptgen.strengths_of({"rulebook": book})
    assert "craft.hook-triple" in s and "x.mine" in s


# 4
@pytest.mark.parametrize("rid,kind", [
    ("craft.hook-triple", "hook"), ("craft.story-chain", "script"), ("craft.ending-x", "cta"),
    ("craft.picture-first-two-seconds", "composition"), ("tpl.open-loops", None), ("craft.weird-x", None)])
def test_analyst_of(rid, kind):
    assert craft.analyst_of(rid) == kind


# 5
def test_grader_text_and_ids():
    cfg = {"rulebook": _book(ADV, OWN)}
    t = craft.grader_text("hook", cfg)
    assert "K:craft.hook-triple" in t and "Triple the hook" in t and "**" not in t.replace(craft.GRADE_HEAD, "")
    assert craft.ids("hook", cfg) == {"K:craft.hook-triple"}
    assert craft.grader_text("cta", cfg) == "" and craft.ids("cta", cfg) == set()
    off = {**cfg, "craft_on": False}
    assert craft.grader_text("hook", off) == "" and craft.ids("hook", off) == set()


# 6
def test_grade_craft_ids(monkeypatch, tmp_path):
    an = {"hook": {"kind": "hook", "checklist": [{"id": "h1", "question": "q", "weight": 2}], "summary": "s",
                   "details": {}, "recipe": [], "must_keep": [], "free_to_change": [], "risks": [], "lessons": [],
                   "findings": []}}
    cfg = {"model_default": "m", "rulebook": _book(ADV)}
    seen = {}

    def ask(self, name, variables, **kw):
        seen["vars"], seen["validate"] = variables, kw["validate"]
        return {"score": 5, "checks": [], "fixes": [], "verdict": "v"}

    monkeypatch.setattr(LLM, "ask", ask)
    A.grade("hook", "d", an, "", "s", "l", cfg, tmp_path)
    assert "K:craft.hook-triple" in seen["vars"]["craft"]
    check = seen["validate"]

    def res(cid):
        return {"score": 5, "checks": [{"id": cid, "pass": True, "note": ""}], "fixes": [], "verdict": "v"}

    check(res("K:craft.hook-triple"))
    check(res("h1"))
    for bad in ("K:craft.hook-nope", "zz9"):
        with pytest.raises(ValueError):
            check(res(bad))
    A.grade("hook", "d", an, "", "s", "l", {**cfg, "craft_on": False}, tmp_path)
    assert seen["vars"]["craft"] == ""
    with pytest.raises(ValueError):
        seen["validate"](res("K:craft.hook-triple"))


# 7
def test_card_number_problems():
    bad = {"angle": "a", "line": "Saat baje...", "card": "7 baje ke baad"}
    probs = writer.card_number_problems([bad])
    assert len(probs) == 1 and "7" in probs[0]
    assert writer.card_number_problems([{**bad, "line": "7 baje ke baad sab band"}]) == []
    assert writer.card_number_problems([{"angle": "a", "line": "x", "card": "koi number nahi"}]) == []
    assert len(writer.card_number_problems([bad, {**bad, "line": "7 baje"}])) == 1


# 8
def test_validate_template_words_card_rule():
    card_rule = _rule("craft.hook-card", "advice")
    cfg = {**rt.CFG, "rulebook": _book(card_rule)}
    t = rt._fit(rt._t(dur=15))
    w = rt._words()
    w["openings"][0]["card"] = "Only 7 days left now"
    with pytest.raises(ValueError, match="card says 7"):
        writer.validate_template_words(w, set(), cfg, None, t, "english", "")
    writer.validate_template_words(w, set(), {**cfg, "craft_on": False}, None, t, "english", "")
    w["lines"][0]["text"] = w["lines"][0]["text"] + " 7"
    w["openings"][0]["line"] = w["lines"][0]["text"]
    writer.validate_template_words(w, set(), cfg, None, t, "english", "")


# 9
def test_real_draft():
    d = rulebook.draft()
    adv = [r for r in d["rules"] if r.get("source") == rulebook.ADVICE]
    assert adv
    for r in adv:
        assert re.match(r"^craft\.[a-z]+-[a-z0-9\-]+$", r["id"])
        assert re.match(r"^[a-z]+\.[a-z0-9][a-z0-9\-]*$", r["id"])
        assert r["strength"] == "should" and craft.analyst_of(r["id"]) is not None
        assert r["placements"] and all(p["section"].endswith(".craft") for p in r["placements"])
    rulebook.validate(d)
    slots = set()
    for p in (ROOT / "prompts").glob("*.md"):
        slots |= set(re.findall(r"\{\{rules:([a-z0-9_.\-]+\.craft)\}\}", p.read_text(encoding="utf-8")))
    assert slots and slots <= set(d["sections"])


# 10
def test_picture_text_hook_card():
    part = {"scenes": [{"place": "ward", "transition_in": "cut", "lines": [{"speaker": "narrator", "text": "Hi"}]}]}
    with_card = analyst_room.picture_text({"parts": [{**part, "hook_text": "Bed 7 khaali nahi"}]})
    assert with_card.startswith("Hook card (on screen from frame 0): Bed 7 khaali nahi")
    assert not analyst_room.picture_text({"parts": [part]}).startswith("Hook card")


# 11
def test_own_settings_craft_on():
    assert stories.own_settings({"craft_on": True}, {"settings": {"craft_on": False}})["craft_on"] is False


# ---------------------------------------------------------------------------------------------- phase 2: story beats

def _words(beats):
    return {"speakers": [{"id": "narrator", "name": "Narrator"}],
            "lines": [{"speaker": "narrator", "text": f"line {i}", "beat": b} for i, b in enumerate(beats, 1)]}


def test_intensify_problems():
    assert writer.intensify_problems(_words(["hook", "", "intensify", "", "punchline"])["lines"]) == []
    assert writer.intensify_problems(_words(["hook", "", "", "punchline"])["lines"]) == []
    two = writer.intensify_problems(_words(["hook", "intensify", "intensify", "punchline"])["lines"])
    assert any("at most one" in e for e in two)
    edge = writer.intensify_problems(_words(["hook", "", "", "intensify"])["lines"])
    assert any("first or the last" in e for e in edge)
    assert "intensify" in writer.BEATS


def test_intensify_directs_as_a_turn():
    from reelgen.room import direct
    assert direct.BEAT_MAP["intensify"] == "turn"


def test_ending_rule_graded_by_the_ending_analyst():
    assert craft.analyst_of("craft.ending-not-obvious") == "cta"
    assert craft.analyst_of("craft.story-intensifier") == "script"


class _FakeLLM:
    def __init__(self, same):
        self.calls, self.same = [], same

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables))
        if name == "room_guess":
            return {"guess": "the old man was dead all along", "sure": "maybe"}
        return {"same": self.same, "why": "w"}


def test_guess_ending_reads_only_the_first_half(monkeypatch):
    from reelgen.room import common, judges
    fake = _FakeLLM(True)
    monkeypatch.setattr(common, "llm", lambda cfg, story: fake)
    monkeypatch.setattr(common, "audience", lambda cfg, inp=None: "a viewer.")
    w = _words(["hook", "", "turn", "", "", "", "rehook", "punchline"])
    g = judges.guess_ending("s", {"model_default": "m", "room_model_judge": "m"}, {}, w)
    assert g["same"] is True and g["upto"] == 4
    guess_vars = fake.calls[0][1]["lines"]
    assert "line 4" in guess_vars and "line 5" not in guess_vars and "line 8" not in guess_vars
    assert "line 8" in fake.calls[1][1]["ending"]
    assert judges.guess_ending("s", {"model_default": "m"}, {}, _words(["hook", "", "punchline"])) is None


def test_notes_carry_the_teachers_reads():
    from reelgen.room import judges
    view = {"score": 7, "swiped_at": None, "confusing": [], "not_spoken": [], "biggest_fix": "",
            "lines": [{"tag": "watching", "note": "ok"}, {"tag": "losing", "note": "no new question"}]}
    judged = {"viewer": [view], "mean": 7, "winner": {}, "chain": True,
              "guess": {"upto": 3, "guess": "he was dead", "sure": "sure", "same": True, "why": "w"}}
    text = judges.notes(judged)
    assert "line 2: no new question" in text and "guessed the ending" in text
    plain = judges.notes({**judged, "chain": False, "guess": {**judged["guess"], "same": False}})
    assert "no new question" not in plain and "guessed the ending" not in plain


def test_craft_reads_never_decide_passing():
    from reelgen.room import judges
    out = {"passed": True}
    judges._craft_reads(out, {"same": True, "guess": "g", "upto": 2}, True)
    assert out["passed"] is True and out["guess"]["same"] and out["chain"]


def test_guess_test_only_for_stories():
    book = rulebook.draft()
    story = rulebook.kind_of("story", "animation", "hinglish", "horror", writer="template")
    explainer = rulebook.kind_of("explainer", "animation", "english", "tech", writer="room")
    assert "craft.ending-not-obvious" in scriptgen.strengths_of({"rulebook": book}, story)
    assert "craft.ending-not-obvious" not in scriptgen.strengths_of({"rulebook": book}, explainer)
    assert "craft.story-novelty" not in scriptgen.strengths_of({"rulebook": book}, explainer)


def test_word_count_problem_reminds_whole_sentences():
    assert "fragments" in writer._WHOLE_SENTENCES


def test_the_cast_slots_render_empty_without_a_rule():
    """Phase 4's cast rule was dropped after its blind test (0 of 3); its slots stay and render nothing."""
    book = rulebook.draft()
    kind = rulebook.kind_of("story", "animation", "hinglish", "horror", writer="room")
    for name in ("room_cast", "s4_bible"):
        text = rulebook.expand((ROOT / "prompts" / f"{name}.md").read_text(), book, kind, {})
        assert "{{rules:" not in text and "A want you can see" not in text, name


@pytest.mark.parametrize("language", ["hinglish", "english", "hindi"])
@pytest.mark.parametrize("kind", ["hook", "script", "cta", "composition"])
def test_grading_prompt_renders_with_every_craft_rule(language, kind, tmp_path):
    """The analyst_grade prompt renders with the real rules' K: block: a writer placeholder ({{turn_words}}) is filled
    from the story's language, never left for the grading prompt (it broke template stories on v38)."""
    for book in (rulebook.current(), rulebook.draft()):
        cfg = {"rulebook": book, "reel_kind": rulebook.kind_of("story", "animation", language, "horror", writer="template")}
        block = craft.grader_text(kind, cfg)
        llm = LLM.__new__(LLM)
        llm.cfg = cfg
        out = llm.render_prompt("analyst_grade", {"kind": kind, "kind_brief": "x", "analysis": "a", "learnings": "l",
                                                  "craft": block, "story": "s", "draft": "d", "length": "30 s"})
        assert "{{" not in out
        if kind == "script":
            assert ("lekin" in block) == (language == "hinglish")
