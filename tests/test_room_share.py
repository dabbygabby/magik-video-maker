"""Share moments and mechanics in the writers' room (rule room.share-moments; no real LLM)."""
from __future__ import annotations

import copy

import pytest

from reelgen import rulebook
from reelgen.llm import LLM
from reelgen.room import common, direct, writer
from reelgen.stages.s5_plan import plan_cards
from tests.test_room_direct import BIBLE, INP, TAKE, _answer, _words
from tests.test_room_write import CAST, KNOWN, good

ON = {"room.share-moments": "must"}
CFG = {"script_words_min": 10, "part_words_max": 200, "part_seconds": 40}


def share(w=None) -> dict:
    w = copy.deepcopy(w or good())
    w.update({"twist_card": "Tumhare gaon mein bhi aisa hua?", "twist_at": 3,
              "end_question": "Kya Arjun ko backup ke bina jaana chahiye?",
              "caption": "Tumhare gaon mein bhi aisa hua?\ncode, backup, AI, student\n#coding",
              "pinned_comment": "Aap hote toh kya karte?"})
    return w


def check(w, strengths=ON):
    writer.validate_words(w, {"arjun"}, CFG, 30, KNOWN, strengths, "hinglish")


def bad(mut, match):
    w = share()
    mut(w)
    with pytest.raises(ValueError, match=match):
        check(w)


def test_off_does_not_require_or_validate():
    check(good(), {})
    assert "twist_card" not in writer.schema_for({})["required"]
    assert writer.schema_for({}) is writer.SCHEMA
    check(share(), {})


def test_on_requires_fields():
    w = good()
    for k in writer.SHARE_FIELDS:
        w.pop(k)
    with pytest.raises(ValueError, match="twist_card"):
        check(w)
    s = writer.schema_for(ON)
    assert set(writer.SHARE_FIELDS) <= set(s["required"]) and set(writer.SHARE_FIELDS) <= set(s["properties"])
    assert "twist_card" not in writer.SCHEMA["properties"]


def test_valid_share():
    check(share())


def test_share_failures():
    bad(lambda w: w.update(twist_card="Kya hua?"), "twist_card")
    bad(lambda w: w.update(twist_at=1), "twist_at")
    bad(lambda w: w.update(twist_at=9), "twist_at")
    bad(lambda w: w.update(end_question="Kya hua?"), "end_question")
    bad(lambda w: w.update(caption="Ek line"), "caption")
    bad(lambda w: w.update(caption="Q?\nek, do"), "search words")
    bad(lambda w: w.update(caption="Q?\na, b, c\n#a #b #c"), "hashtags")
    bad(lambda w: w.update(caption="Q?\na, b, c " + "x" * 300), "300")
    bad(lambda w: w.update(pinned_comment="x" * 151), "pinned_comment")
    bad(lambda w: w.update(pinned_comment=""), "pinned_comment")
    bad(lambda w: w.update(caption="प्रश्न?\nएक, दो, तीन"), "Roman letters")


def _cast_direct(w):
    return direct.build(w, _answer(), TAKE, INP, "hinglish")[0]["parts"][0]


def test_build_maps_twist_to_scene_line():
    part = _cast_direct(share(_words()))   # _answer: scene x has lines 1-3, scene y lines 4-6
    assert part["twist"] == {"scene": "p1s1", "line": 2, "text": "Tumhare gaon mein bhi aisa hua?"}
    w = share(_words())
    w["twist_at"] = 5
    assert _cast_direct(w)["twist"]["scene"] == "p1s2" and _cast_direct(w)["twist"]["line"] == 1
    assert part["end_question"] and part["caption"] and part["pinned_comment"] and part["mechanic"] == "none"
    p0 = _cast_direct(_words())
    assert "twist" not in p0 and "caption" not in p0


def _lines():
    return [{"scene": "a", "i": 0, "start": 0.0, "end": 4.0, "speaker": "n", "hinglish": "x"},
            {"scene": "a", "i": 1, "start": 4.0, "end": 10.0, "speaker": "n", "hinglish": "x"},
            {"scene": "b", "i": 0, "start": 10.0, "end": 20.0, "speaker": "n", "hinglish": "x"}]


def _part(**kw):
    return {"hook_text": "H", "cta_text": "C", "scenes": [], "twist": {"scene": "a", "line": 1, "text": "Tumhare gaon mein bhi aisa hua?"}, **kw}


def test_plan_cards_twist_timing_and_order():
    cards = plan_cards(_part(outro_text="Follow"), _lines(), 20.0)
    kinds = [c["kind"] for c in cards]
    assert kinds == ["hook", "twist", "outro"] or kinds == ["hook", "twist", "cta", "outro"]
    tw = next(c for c in cards if c["kind"] == "twist")
    hook = cards[0]
    assert tw["start"] == 4.0 and tw["end"] == 6.5 and tw["start"] >= hook["end"]


def test_plan_cards_twist_after_hook_and_before_outro():
    lines = _lines()
    p = _part(twist={"scene": "a", "line": 0, "text": "Tumhare gaon mein bhi aisa hua?"})
    cards = plan_cards(p, lines, 20.0)
    hook, tw = cards[0], cards[1]
    assert tw["start"] >= hook["end"]
    cards = plan_cards(_part(twist={"scene": "b", "line": 0, "text": "Tumhare gaon mein bhi aisa hua?"}, outro_text="F"),
                       lines, 20.0)
    tw = next(c for c in cards if c["kind"] == "twist")
    outro = next(c for c in cards if c["kind"] == "outro")
    assert tw["end"] <= outro["start"] and tw["end"] <= 20.0 and tw["end"] - tw["start"] >= 1.0


def test_plan_cards_twist_missing_line_or_none():
    assert not [c for c in plan_cards(_part(twist={"scene": "z", "line": 9, "text": "t"}), _lines(), 20.0)
                if c["kind"] == "twist"]
    assert not [c for c in plan_cards({"hook_text": "H", "cta_text": "C", "scenes": []}, _lines(), 20.0)
                if c["kind"] == "twist"]


def test_mechanic_text_by_mechanic():
    cfg = {"rulebook": rulebook.current()}
    assert common.mechanic_text(cfg, {"mechanic": "none"}, "room_write.mechanic") == ""
    assert common.mechanic_text(cfg, {}, "room_write.mechanic") == ""
    seen = set()
    for m in common.MECHANICS[1:]:
        for sec in ("room_write.mechanic", "room_direct.mechanic"):
            t = common.mechanic_text(cfg, {"mechanic": m}, sec)
            assert t.strip(), (m, sec)
            seen.add(t)
    assert len(seen) == 8
    assert "spot it" in common.mechanic_text(cfg, {"mechanic": "spot_it"}, "room_direct.mechanic").lower()


def test_rulebook_published_with_share_rule():
    book = rulebook.current()
    rulebook.validate(book)
    ids = {r["id"] for r in book["rules"]}
    assert "room.share-moments" in ids and "room.mechanic-guess" in ids


def test_prompts_render_with_mechanic(tmp_path):
    cfg = {"rulebook": rulebook.current()}
    llm = LLM.__new__(LLM)
    llm.cfg = cfg
    wvars = {k: "x" for k in ("take", "speakers", "research", "model", "audience", "kind", "length",
                              "language_rules", "send_to_example", "caption_script",
                              "turn_words", "asks")}   # the writer passes every language placeholder; a rule may use one
    wvars["mechanic"] = "MECH-TEXT"
    out = llm.render_prompt("room_write", wvars)
    assert "MECH-TEXT" in out and "twist_card" in out and "Share moments" in out
    dvars = {k: "x" for k in ("lines", "openings", "bible", "kind", "point", "transitions", "line_fields", "template", "picture")}
    dvars["mechanic"] = ""
    assert "{{" not in llm.render_prompt("room_direct", dvars)
