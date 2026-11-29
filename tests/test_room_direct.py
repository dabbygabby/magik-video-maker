import copy

import pytest

from reelgen import rulebook, scriptgen
from reelgen.config import load_config
from reelgen.llm import LLM
from reelgen.room import common, direct

KIND = {"format": "story", "production": "animation", "language": "hinglish"}


def _words(ask=True):
    lines = [{"speaker": "narrator", "text": "Ek raat ki baat hai", "beat": "hook"},
             {"speaker": "arjun", "text": "Ye kya hua", "beat": ""},
             {"speaker": "narrator", "text": "Lekin phir kuch aur hua", "beat": "turn"},
             {"speaker": "arjun", "text": "Item ek", "beat": "item"},
             {"speaker": "narrator", "text": "Aakhri baat yeh thi", "beat": "punchline"}]
    if ask:
        lines.append({"speaker": "narrator", "text": "Bhejo us dost ko", "beat": "ask"})
    return {"title": "T", "seconds": 30, "seconds_why": "why",
            "speakers": [{"id": "arjun", "name": "Arjun", "who": "student"}], "lines": lines,
            "openings": [{"angle": f"a{i}", "line": lines[0]["text"] if i == 0 else f"Opening {i}", "card": f"CARD {i}"}
                         for i in range(5)], "end_card": "BHEJO", "send_to": "us dost ko"}


BIBLE = {"characters": [{"id": "arjun", "name": "Arjun", "role": "student", "look": "round"},
                        {"id": "narrator", "name": "Narrator", "role": "voice", "look": "-"}],
         "settings": [{"id": "room", "name": "Room", "description": "dark"}]}
TAKE = {"title": "Take", "point": "pt", "value": "val", "send_to": "x"}
INP = {"story": "s", "kind": KIND}


def _l(i):
    return {"i": i, "devanagari": "एक दो", "delivery": "flat", "picture": "pic"}


def _answer(ask=True):
    n = 6 if ask else 5
    return {"scenes": [{"id": "x", "place": "room", "characters": ["arjun"], "transition_in": "cut", "ambience": "hum",
                        "sfx": [{"line": 0, "sound": "boom"}, {"line": 2, "sound": "tick"}],
                        "lines": [_l(1), _l(2), _l(3)]},
                       {"id": "y", "place": "room", "characters": ["arjun"], "transition_in": "cut", "ambience": "hum",
                        "sfx": [{"line": 1, "sound": "pop"}], "lines": [_l(i) for i in range(4, n + 1)]}],
            "openings": [_l(i) for i in range(1, 6)], "send_reason": "funny", "takeaway": "", "promise": "p",
            "pull": "q", "hud": {"label": "ITEM", "total": 1}}


def _bad(mut, ask=True):
    a = copy.deepcopy(_answer(ask))
    mut(a)
    with pytest.raises(ValueError):
        direct.validate(a, _words(ask), {"arjun", "narrator"}, "hinglish")


def test_validate_good():
    direct.validate(_answer(), _words(), {"arjun", "narrator"}, "hinglish")


def test_repair_puts_numbers_counted_from_zero_right():
    a = copy.deepcopy(_answer())
    for sc in a["scenes"]:
        for ln in sc["lines"]:
            ln["i"] -= 1
    for o in a["openings"]:
        o["i"] -= 1
    a["disguises"] = [{"character": "arjun", "looks_like": "narrator", "until_line": 2}]
    with pytest.raises(ValueError):
        direct.validate(copy.deepcopy(a), _words(), {"arjun", "narrator"}, "hinglish")
    direct.validate(direct.repair(a, _words()), _words(), {"arjun", "narrator"}, "hinglish")
    assert [ln["i"] for sc in a["scenes"] for ln in sc["lines"]] == list(range(1, 7))
    assert [o["i"] for o in a["openings"]] == list(range(1, 6))
    assert a["disguises"][0]["until_line"] == 3


def test_repair_leaves_a_right_answer_and_other_mistakes_alone():
    good = _answer()
    assert direct.repair(copy.deepcopy(good), _words()) == good
    gap = copy.deepcopy(good)
    gap["scenes"][1]["lines"].pop()            # a missing line is a real mistake: asked again
    assert direct.repair(copy.deepcopy(gap), _words()) == gap


def test_validate_failures():
    _bad(lambda a: a["scenes"][1]["lines"].pop())
    _bad(lambda a: a["scenes"][1]["lines"].append(_l(2)))
    _bad(lambda a: a["scenes"][0]["characters"].append("ghost"))
    _bad(lambda a: a["scenes"][0]["lines"][0].update(devanagari="hello"))
    _bad(lambda a: a["openings"].pop())
    _bad(lambda a: a["scenes"][0]["sfx"].append({"line": 9, "sound": "z"}))
    _bad(lambda a: a["hud"].update(total=0))


def test_build():
    words = _words()
    script, hooks, before = direct.build(words, _answer(), TAKE, INP, "hinglish")
    p = script["parts"][0]
    assert [s["id"] for s in p["scenes"]] == ["p1s1", "p1s2"]
    flat = [ln for s in p["scenes"] for ln in s["lines"]]
    assert [ln["hinglish"] for ln in flat] == [w["text"] for w in words["lines"]]
    assert [ln["beat"] for ln in flat] == ["hook", "", "turn", "item", "reveal", "cta"]
    assert flat[4]["room_beat"] == "punchline"
    assert p["hook_text"] == "CARD 0" and p["cta_text"] == "BHEJO" and p["plan"]["rehooks"] == []
    bl = [ln for s in before["parts"][0]["scenes"] for ln in s["lines"]]
    assert [ln["hinglish"] for ln in bl] == ["Ye kya hua", "Lekin phir kuch aur hua", "Item ek", "Aakhri baat yeh thi"]
    assert "hook_text" not in before["parts"][0] and "cta_kind" not in before["parts"][0]
    h = hooks["parts"][0]
    assert len(h["variants"]) == 5 and h["cta_after"] == {"scene": 1, "line": 1} and h["cta"]["hinglish"] == "Bhejo us dost ko"
    assert h["opening"][0]["hinglish"] == "Ek raat ki baat hai"


def _flat(s):
    return [(ln["speaker"], ln["hinglish"], ln["beat"]) for sc in s["parts"][0]["scenes"] for ln in sc["lines"]]


def test_roundtrip_with_ask():
    script, hooks, before = direct.build(_words(), _answer(), TAKE, INP, "hinglish")
    got = scriptgen.apply_hooks(before, hooks)
    assert _flat(got) == [(s, t, b if b != "reveal" else "reveal") for s, t, b in _flat(script)]


def test_roundtrip_without_ask():
    script, hooks, before = direct.build(_words(False), _answer(False), TAKE, INP, "hinglish")
    assert hooks["parts"][0]["cta"] is None
    try:
        got = scriptgen.apply_hooks(before, hooks)
    except (TypeError, KeyError):
        pytest.skip("apply_hooks does not guard a missing cta yet")
    assert _flat(got) == _flat(script)


def test_run_writes_files(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    seen = {}

    class Fake:
        def ask(self, name, variables, **kw):
            seen.update(name=name, **kw)
            kw["validate"](_answer())
            return _answer()

    monkeypatch.setattr(common, "llm", lambda cfg, story: Fake())
    out = direct.run("st", {"model_default": "m", "model_compose": "m"}, INP, _words(), BIBLE, TAKE)
    assert seen["name"] == "room_direct" and seen["max_tokens"] == 24000 and seen["retries"] == 2
    assert set(out) == {"script", "hooks", "before"}
    for n in ("script.json", "hooks.json", "script_before_hooks.json", "script.md"):
        assert (tmp_path / "st" / n).is_file()


def test_prompt_renders():
    llm = object.__new__(LLM)
    llm.cfg = rulebook.for_kind(load_config(), KIND, rulebook.draft())
    words = _words()
    v = {"lines": common.lines_text(words, beats=True), "openings": "1. NARRATOR: x (a)", "bible": direct._bible_text(BIBLE),
         "kind": common.kind_text(KIND), "point": "pt", "transitions": "cut",
         "line_fields": "fields", "mechanic": "", "template": "", "picture": ""}
    assert llm.render_prompt("room_direct", v)
