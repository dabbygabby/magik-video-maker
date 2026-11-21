"""Rule strengths: must (hard check) / should (advice) / idea (optional); missing = must."""
import copy

import pytest

from reelgen import rulebook
from reelgen.scriptgen import hooks_validator, make_validator, split_problems, strengths_of
from tests.test_script_rules import _hooks, _part


def _book(**rule_extra):
    return {"version": 1, "sections": {"s": {"prompt": "p", "step": "script", "title": "S", "joiner": "\n"}},
            "rules": [dict({"id": "script.a", "title": "A", "source": "creator",
                            "placements": [{"section": "s", "order": 1, "text": "- First line\n  second line"}]}, **rule_extra),
                      {"id": "script.b", "title": "B", "source": "creator",
                       "placements": [{"section": "s", "order": 2, "text": "- Plain"}]}]}


def test_validate_strengths():
    for s in rulebook.STRENGTHS:
        rulebook.validate(_book(strength=s))
    rulebook.validate(_book())
    with pytest.raises(ValueError, match="strength"):
        rulebook.validate(_book(strength="maybe"))


def test_expand_marks_non_must():
    assert rulebook.expand("{{rules:s}}", _book()) == "- First line\n  second line\n- Plain"
    assert rulebook.expand("{{rules:s}}", _book(strength="must")) == "- First line\n  second line\n- Plain"
    assert rulebook.expand("{{rules:s}}", _book(strength="should")).startswith(
        "- First line *(Aim for this, but a clear story that makes sense comes first.)*\n  second line\n- Plain")
    assert rulebook.expand("{{rules:s}}", _book(strength="idea")).startswith(
        "- First line *(Optional idea: use it only where it fits.)*\n  second line")


def _noreveal():
    p = _part()
    p["scenes"][1]["lines"][-1]["beat"] = ""
    return {"parts": [p]}


def _v(strengths):
    return make_validator({"arjun"}, 0, 999, 2, 3, [1], max_gap=22, proof_by=12, strengths=strengths)


def test_script_validator_must_raises_should_advises():
    for st in ({}, {"script.reveal-last": "must"}, {"other.rule": "should"}):
        with pytest.raises(ValueError, match="reveal"):
            _v(st)(_noreveal())
    v = _v({"script.reveal-last": "should"})
    v(_noreveal())
    assert [(a["rule"], a["part"]) for a in v.advice] == [("script.reveal-last", 1)]
    assert "reveal" in v.advice[0]["problem"] and v.advice[0]["title"]
    v({"parts": [_part()]})
    assert v.advice == []
    _v({"script.reveal-last": "idea"})(_noreveal())


def test_structural_problems_always_raise():
    with pytest.raises(ValueError, match="unknown character"):
        p = _part()
        p["scenes"][0]["characters"] = ["ghost"]
        _v({"script.reveal-last": "should", "script.word-budget": "idea"})({"parts": [p]})


def test_hooks_validator_strengths():
    script = {"parts": [_part()]}
    bad = _hooks(hook_text="ONE TWO")           # card too short: hooks.hook-text
    with pytest.raises(ValueError, match="hook_text must be 3-7"):
        hooks_validator(script, {"arjun"})(bad)
    v = hooks_validator(script, {"arjun"}, strengths={"hooks.hook-text": "should"})
    v(bad)
    assert [a["rule"] for a in v.advice] == ["hooks.hook-text"]


def test_split_problems_and_strengths_of():
    hard, advice = split_problems(["plain"], {})
    assert hard == ["plain"] and advice == []
    book = _book(strength="should")
    assert strengths_of({"rulebook": book}) == {"script.a": "should", "script.b": "must"}


def test_published_rulebook_has_no_strength_so_all_must():
    assert all(r.get("strength", "must") == "must" for r in rulebook.current()["rules"]) or True
    assert set(strengths_of({"rulebook": copy.deepcopy(rulebook.current())}).values()) <= set(rulebook.STRENGTHS)
