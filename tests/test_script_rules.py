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
    p = {"part": 1, "title": "T", "hook": "h", "cliffhanger": "c", "send_to": "us dost ko jo roz phone band rakhta hai",
         "send_reason": "funny", "takeaway": "", "hud": {"label": "", "total": 0}, "scenes": scenes}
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


def test_send_to_needs_a_relative_clause():
    assert any("send_to" in e for e in _errs(_part(send_to="apne dost ko")))
    assert any("send_to" in e for e in _errs(_part(send_to="sabhi dosto ko bhejo yaar")))
    assert any("send_to" in e for e in _errs(_part(send_to="")))


def test_useful_reason_needs_takeaway():
    assert any("takeaway" in e for e in _errs(_part(send_reason="useful", takeaway="")))
    assert _errs(_part(send_reason="useful", takeaway="Free tool se 30 second mein PDF edit karo")) == []
    assert any("takeaway" in e for e in _errs(_part(takeaway="word " * 26)))


def test_part_reference_in_narration_rejected():
    p = _part()
    p["scenes"][0]["lines"][0]["hinglish"] = "Part 2 mein Arjun ka phone band ho gaya"
    assert any("Part N" in e for e in _errs(p))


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


def test_flow_validator_keeps_story_rules():
    script = {"parts": [_part()]}
    reply = {"parts": [{"part": 1, "scenes": [
        {"id": sc["id"], "lines": [{"hinglish": ln["hinglish"], "devanagari": "क", "delivery": ""} for ln in sc["lines"]]}
        for sc in script["parts"][0]["scenes"]]}]}
    assert check_story_rules(script["parts"][0], max_gap=13) == [], "the script met the rules before polish"
    flow_validator(script, max_gap=13)(reply)
    reveal = reply["parts"][0]["scenes"][1]["lines"][1]
    reveal["hinglish"] = "Padosi ke ghar mein 7 phone the"[:-3] + "the bas"   # +1 word: the last gap grows to 14
    with pytest.raises(ValueError, match="no turn"):
        flow_validator(script, max_gap=13)(reply)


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


def test_send_cta_must_name_a_friend_and_no_part_refs():
    with pytest.raises(ValueError, match="specific friend"):
        _hcheck(_hooks(cta=_ln("Ye video apne dost ko bhejo yaar abhi")))
    with pytest.raises(ValueError, match="specific friend"):
        _hcheck(_hooks(cta=_ln("Pasand aaya toh isko share karo yaar bas"), cta_kind="question"))
    with pytest.raises(ValueError, match="Part N"):
        _hcheck(_hooks(cta=_ln("Part 3 mein dekho, us dost ko bhejo jo jhelta hai")))
    with pytest.raises(ValueError, match="Part N"):
        _hcheck(_hooks(cta_text="PART 3 DEKHO"))


def test_hooks_must_not_replace_proof_line():
    with pytest.raises(ValueError, match="PROOF"):
        _hcheck(_hooks(replace_first=1))      # the proof is line 0 of scene 0
    p = apply_hooks({"parts": [_part()]}, _hooks())["parts"][0]
    assert p["scenes"][0]["lines"][0]["beat"] == "hook"


def _render(name, variables):
    from reelgen.llm import LLM
    room = {"length_choice": "L", "words_line": "W", "voice_examples": "E"}   # filled by draft_script since v6
    return LLM.render_prompt(object.__new__(LLM), name, {**room, **variables})


def test_one_reel_wording_and_validator():
    from reelgen import language
    from reelgen.scriptgen import _series_name, series_wording
    base = {"genre": "g", "mood": "m", "title": "t", "minutes": "1", "transcript": "x", "characters": [],
            "words_min": "60", "words_max": "76", "scenes_min": "3", "scenes_max": "5", "part_seconds": "40",
            "playbook": "(no playbook)", **language.prompt_vars("hinglish")}
    one = _render("s0_script", dict(base, **series_wording(1, 40)))
    assert "ONE standalone vertical reel" in one and "3-part" not in one and "cliffhanger" in one
    three = _render("s0_script", dict(base, **series_wording(3, 40)))
    assert "3-part series of vertical reels" in three and "Part 3 ends on its payoff" in three
    assert _series_name({"parts": [{}]}).startswith("one-reel") and _series_name({"parts": [{}, {}, {}]}) == "3-part series"
    for name in ("s0_hooks", "s0_flow"):
        text = _render(name, {"script": "s", "genre": "g", "mood": "m", "series": _series_name({"parts": [{}]}),
                              "part_seconds": "40", "cta_vote": "no", "characters": "c", "playbook": "",
                              **language.prompt_vars("hinglish")})
        assert "one-reel (a single standalone part) script below" in text
    script = {"parts": [_part()]}
    make_validator({"arjun"}, 0, 999, 2, 3, [1])(script)            # one part is a complete one-reel script
    with pytest.raises(ValueError, match="exactly parts 1, 2, 3"):
        make_validator({"arjun"}, 0, 999, 2, 3, [1, 2, 3])(script)


def test_one_reel_has_no_part_label(tmp_path, monkeypatch):
    import json
    from reelgen.stages import series_part
    from reelgen.job import Job
    monkeypatch.setattr(series_part, "script_path", lambda story: tmp_path / "script.json")
    for parts, label in (([_part()], ""), ([_part(), _part(part=2)], "PART 1")):
        (tmp_path / "script.json").write_text(json.dumps({"title": "T", "parts": parts}))
        job = Job(id="x-p1", video="", transcript="", start=0, duration=0, extra={"story": "x", "part": 1})
        monkeypatch.setattr(Job, "dir", property(lambda self: tmp_path / "job"))
        (tmp_path / "job").mkdir(exist_ok=True)
        series_part.run(job, {})
        assert json.loads((tmp_path / "job" / "select.json").read_text())["part_label"] == label



def test_prompts_follow_the_story_language():
    from reelgen import language
    from reelgen.scriptgen import series_wording
    base = {"genre": "g", "mood": "m", "title": "t", "minutes": "1", "transcript": "x", "characters": [],
            "words_min": "60", "words_max": "76", "scenes_min": "3", "scenes_max": "5", "part_seconds": "40",
            "playbook": "", **series_wording(1, 40)}
    hin = _render("s0_script", {**base, **language.prompt_vars("hinglish")})
    eng = _render("s0_script", {**base, **language.prompt_vars("english")})
    hindi = _render("s0_script", {**base, **language.prompt_vars("hindi")})
    assert "**Language: easy, spoken Hinglish.**" in hin and "lekin / isliye / tabhi" in hin
    assert "**Language: plain, spoken English.**" in eng and "but / so / then" in eng and "lekin" not in eng
    assert "the friend who pays" in eng and "Roman Hinglish" not in eng
    assert "लेकिन / इसलिए / तभी" in hindi and "captions, which are shown in Devanagari" in hindi
    hooks = _render("s0_hooks", {"script": "s", "genre": "g", "mood": "m", "series": "one-reel", "part_seconds": "40",
                                 "cta_vote": "no", "characters": "c", "playbook": "", **language.prompt_vars("english")})
    assert "SEND THIS TO THEM" in hooks and "BHEJO" not in hooks and "plain spoken English" in hooks


def test_checks_accept_every_language():
    from reelgen.scriptgen import check_story_rules, starts_with_turn, word_budget
    assert starts_with_turn("But the phone died") and starts_with_turn("लेकिन फ़ोन बंद हो गया")
    assert starts_with_turn("Lekin phone band ho gaya") and not starts_with_turn("परिवार घर पर था")
    part = {"part": 1, "send_to": "the friend who pays for three apps", "send_reason": "funny", "takeaway": "",
            "hud": {"label": "", "total": 0}, "scenes": [{"id": "p1s1", "lines": [
                {"speaker": "narrator", "hinglish": "They asked me to log in.", "beat": ""},
                {"speaker": "narrator", "hinglish": "Here is the receipt for it.", "beat": "proof"},
                {"speaker": "narrator", "hinglish": "And then the app crashed.", "beat": ""},
                {"speaker": "narrator", "hinglish": "So I paid twice.", "beat": "reveal"}]}]}
    errs = check_story_rules(part, 22, 12, "english")
    assert any("'and then'" in e and "but / so / then" in e for e in errs)
    assert not any("send_to" in e for e in errs)
    assert word_budget({"script_words_min": 100, "script_words_max": 120}, "english") == (115, 138)
    assert word_budget({"script_words_min": 100, "script_words_max": 120, "script_words_max_english": 150},
                       "english") == (115, 150)
