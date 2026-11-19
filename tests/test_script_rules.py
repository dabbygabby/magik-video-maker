"""Story rules: turns every 5-8 s, early proof, reveal last, tracked lists, one-ask CTAs."""
import copy

import pytest

from reelgen.scriptgen import (apply_hooks, check_story_rules, flow_validator, hooks_validator, make_validator,
                               starts_banned, starts_with_turn)


def _ln(t, beat="", **kw):
    return dict({"speaker": "narrator", "hinglish": t, "devanagari": "क ख", "delivery": "", "picture": "", "beat": beat}, **kw)


# 6-word lines
def _part(**over):
    scenes = [{"id": "s0", "place": "p", "characters": ["arjun"], "sfx": [], "lines": [
        _ln("Arjun ka phone bilkul band ho gaya", "proof"),
        _ln("Lekin ghar mein koi bhi nahi tha", "turn"),
        _ln("Isliye usne padosi ka darwaza khatkhataya", "turn")]},
        {"id": "s1", "place": "q", "characters": ["arjun"], "sfx": [], "lines": [
            _ln("Tabhi andar se ajeeb awaaz aayi", "turn"),
            _ln("Padosi ke ghar mein 7 phone the", "reveal")]}]
    p = {"part": 1, "title": "T", "hook": "h", "cliffhanger": "c", "hud": {"label": "", "total": 0}, "scenes": scenes}
    p.update(over)
    return p


def _errs(p, **kw):
    return check_story_rules(p, **kw)


def test_good_part_passes():
    assert _errs(_part()) == []


def test_helpers():
    assert starts_with_turn("...Lekin tabhi kuch hua") and starts_with_turn('"Toh phir"') and not starts_with_turn("Tohfa mila")
    assert starts_banned("Aur phir sab shant") == "aur phir" and starts_banned("Lekin aur phir") is None


def test_aur_phir_start_rejected():
    p = _part()
    p["scenes"][0]["lines"][2]["hinglish"] = "Aur phir usne darwaza khatkhataya"
    assert any("aur phir" in e for e in _errs(p))


def test_missing_and_late_proof():
    p = _part()
    p["scenes"][0]["lines"][0]["beat"] = ""
    assert any("no line has beat 'proof'" in e for e in _errs(p))
    p = _part()
    p["scenes"][0]["lines"][0]["beat"] = ""
    p["scenes"][1]["lines"][0]["beat"] = "proof"
    assert any("first proof line" in e for e in _errs(p))


def test_turn_gap_too_long():
    p = _part()
    p["scenes"][1]["lines"][0] = _ln("Tabhi andar se ajeeb awaaz aayi " + "bahut zor se " * 6, "turn")
    assert any("with no turn" in e for e in _errs(p))


def test_last_line_must_be_reveal():
    p = _part()
    p["scenes"][1]["lines"][-1]["beat"] = ""
    assert any("'reveal'" in e for e in _errs(p))


def test_turn_line_must_open_with_turn_word():
    p = _part()
    p["scenes"][0]["lines"][1]["hinglish"] = "Ghar mein koi bhi nahi tha"
    assert any("turn word" in e for e in _errs(p))


def test_items_need_matching_hud():
    p = _part()
    p["scenes"][0]["lines"][0]["beat"] = "proof"
    for ln in p["scenes"][1]["lines"]:
        ln["beat"] = "item"
    p["scenes"][1]["lines"][-1]["beat"] = "reveal"
    assert any("hud.total" in e or "only 1" in e for e in _errs(p))
    p["scenes"][0]["lines"][2]["beat"] = "item"
    p["scenes"][1]["lines"][0]["beat"] = "item"
    p["hud"] = {"label": "LOOT", "total": 2}
    assert not any("hud" in e for e in _errs(p, max_gap=99))
    p["hud"] = {"label": "", "total": 2}
    assert any("hud.label" in e for e in _errs(p, max_gap=99))
    q = _part(hud={"label": "X", "total": 2})
    assert any("no line has beat 'item'" in e for e in _errs(q))


def test_recap_rejected():
    p = _part()
    p["scenes"][0]["lines"][0]["hinglish"] = "Pichhle part mein Arjun ka phone band hua"
    assert any("pichhle" in e for e in _errs(p))


def test_validator_runs_rules_only_when_max_gap_given():
    p = _part()
    p["scenes"][1]["lines"][-1]["beat"] = ""
    script = {"parts": [p]}
    make_validator({"arjun"}, 0, 999, 2, 3, [1])(script)
    with pytest.raises(ValueError, match="reveal"):
        make_validator({"arjun"}, 0, 999, 2, 3, [1], max_gap=22, proof_by=12)(script)


def test_flow_validator_keeps_turn_words():
    script = {"parts": [_part()]}
    reply = {"parts": [{"part": 1, "scenes": [
        {"id": sc["id"], "lines": [{"hinglish": ln["hinglish"], "devanagari": "क", "delivery": ""} for ln in sc["lines"]]}
        for sc in script["parts"][0]["scenes"]]}]}
    flow_validator(script)(reply)
    bad = copy.deepcopy(reply)
    bad["parts"][0]["scenes"][0]["lines"][1]["hinglish"] = "Ghar mein koi bhi nahi tha yaar"
    with pytest.raises(ValueError, match="TURN"):
        flow_validator(script)(bad)
    bad = copy.deepcopy(reply)
    bad["parts"][0]["scenes"][1]["lines"][1]["hinglish"] = "Aur phir padosi ke ghar 7 phone the"
    with pytest.raises(ValueError, match="aur phir"):
        flow_validator(script)(bad)


def _hooks(**over):
    h = {"part": 1, "replace_first": 0, "opening": [_ln("PDF padhne ke liye login maanga yaar")], "hook_text": "PDF KE LIYE LOGIN?!",
         "cta": _ln("Ye video us dost ko bhejo jo roz yehi jhelta hai"), "cta_kind": "send", "cta_text": "BHEJO US DOST KO", "why": ""}
    for ln in (h["opening"][0], h["cta"]):
        ln.pop("beat")
    h.update(over)
    return {"parts": [h]}


def _hcheck(hooks, allow_vote=False):
    hooks_validator({"parts": [_part()]}, {"arjun"}, None, allow_vote)(hooks)


def test_hooks_valid_and_rules():
    _hcheck(_hooks())
    with pytest.raises(ValueError, match="engagement bait"):
        _hcheck(_hooks(cta_text="COMMENT: BILL"))
    with pytest.raises(ValueError, match="ONE thing"):
        _hcheck(_hooks(cta=_ln("Dost ko bhejo aur hume follow karo bhai")))
    vote = _hooks(cta=_ln("Arjun sahi tha ya galat, batao na?"), cta_kind="vote", cta_text="SAHI YA GALAT?")
    with pytest.raises(ValueError, match="not allowed"):
        _hcheck(vote)
    _hcheck(vote, allow_vote=True)
    with pytest.raises(ValueError, match="must be a question"):
        _hcheck(_hooks(cta=_ln("Aap kya karte ho is baat par yaar"), cta_kind="question", cta_text="AAP KYA KARTE?"))


def test_hooks_must_not_replace_proof_line():
    with pytest.raises(ValueError, match="PROOF"):
        _hcheck(_hooks(replace_first=1))      # the proof is line 0 of scene 0
    p = apply_hooks({"parts": [_part()]}, _hooks())["parts"][0]
    assert p["scenes"][0]["lines"][0]["beat"] == "hook"
