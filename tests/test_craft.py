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
