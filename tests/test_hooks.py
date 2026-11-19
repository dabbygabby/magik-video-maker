"""Hook rules from the SpeakEZ stats: one claim, no vague numbers, a re-hook in the middle, short parts."""
import pytest

from reelgen.scriptgen import apply_hooks, flow_validator, hooks_validator, make_validator, part_words


def _ln(t, **kw):
    return dict({"speaker": "narrator", "hinglish": t, "devanagari": "क ख", "delivery": "", "picture": ""}, **kw)


EIGHT = "ek do teen chaar paanch chhe saat aath"


def _script():
    return {"parts": [{"part": 1, "title": "T", "hook": "old", "scenes": [
        {"id": f"s{i}", "place": "p", "characters": ["arjun"], "sfx": [{"line": 2, "sound": "x"}],
         "lines": [_ln(EIGHT), _ln(EIGHT), _ln(EIGHT)]} for i in range(3)]}]}


def _hooks(**over):
    h = {"part": 1, "replace_first": 1, "opening": [_ln("PDF padhne ke liye login maanga yaar")],
         "hook_text": "PDF KE LIYE LOGIN?!", "rehook": {"scene": 1, "before_line": 1, "line": _ln("Lekin asli jhatka toh abhi aaya")},
         "cta": _ln("Part 2 ke liye follow kar lijiye abhi"), "cta_text": "FOLLOW → PART 2", "why": ""}
    h.update(over)
    return {"parts": [h]}


def _check(hooks, max_words=None):
    hooks_validator(_script(), {"arjun"}, max_words)(hooks)


def test_valid_hooks_pass():
    _check(_hooks(), max_words=120)


def test_card_numbers_must_be_said_by_the_voice():
    clash = _hooks(opening=[_ln("Teen mahine ka kaam, ek din mein kachra")], hook_text="2 DIN KA KAAM: 30 SEC")
    with pytest.raises(ValueError, match="hook_text says 2"):
        _check(clash)
    _check(_hooks(opening=[_ln("2 din ka kaam... AI ne 30 second mein")], hook_text="2 DIN → 30 SEC"))
    _check(_hooks(opening=[_ln("15000 ka software, 10 dollar mein")], hook_text="₹15,000 → $10"))
    with pytest.raises(ValueError, match="3 numbers"):
        _check(_hooks(opening=[_ln("1 2 3 karo bhai sab log")], hook_text="1 2 3 KARO GO NOW"))


def test_vague_quantity_in_first_line_or_card_is_rejected():
    with pytest.raises(ValueError, match="hazaaron"):
        _check(_hooks(opening=[_ln("Hazaaron ka design software ab bilkul free")]))
    with pytest.raises(ValueError, match="bahut saare"):
        _check(_hooks(hook_text="BAHUT SAARE APPS FREE"))


def test_rehook_must_sit_in_the_middle():
    with pytest.raises(ValueError, match="rehook comes after"):
        _check(_hooks(rehook={"scene": 0, "before_line": 1, "line": _ln("Lekin asli jhatka toh abhi aaya")}))
    with pytest.raises(ValueError, match="not a place"):      # inside the lines the opening replaces
        _check(_hooks(rehook={"scene": 0, "before_line": 0, "line": _ln("Lekin asli jhatka toh abhi aaya")}))
    with pytest.raises(ValueError, match="rehook line must be 4-12"):
        _check(_hooks(rehook={"scene": 1, "before_line": 1, "line": _ln(EIGHT + " " + EIGHT)}))


def test_part_over_the_word_cap_is_rejected():
    with pytest.raises(ValueError, match="over 60"):
        _check(_hooks(), max_words=60)


def test_apply_hooks_inserts_rehook_and_marks_beats():
    p = apply_hooks(_script(), _hooks())["parts"][0]
    s0, s1 = p["scenes"][0], p["scenes"][1]
    assert s0["lines"][0]["beat"] == "hook" and len(s0["lines"]) == 3
    assert s0["sfx"] == [{"line": 2, "sound": "x"}]                       # 1 replaced by 1: unchanged
    assert [ln.get("beat") for ln in s1["lines"]] == [None, "rehook", None, None]
    assert s1["sfx"] == [{"line": 3, "sound": "x"}]                       # shifted past the re-hook
    assert p["scenes"][-1]["lines"][-1]["beat"] == "cta"


def test_apply_hooks_rehook_in_first_scene_uses_original_numbering():
    hooks = _hooks(rehook={"scene": 0, "before_line": 2, "line": _ln("Lekin asli jhatka toh abhi aaya")})
    s0 = apply_hooks(_script(), hooks)["parts"][0]["scenes"][0]
    assert [ln.get("beat") for ln in s0["lines"]] == ["hook", None, "rehook", None]
    assert s0["sfx"] == [{"line": 3, "sound": "x"}]


def test_apply_hooks_still_reads_old_hooks_without_rehook():
    old = _hooks()
    del old["parts"][0]["rehook"]
    p = apply_hooks(_script(), old)["parts"][0]
    assert not any(ln.get("beat") == "rehook" for sc in p["scenes"] for ln in sc["lines"])


def test_script_scene_range_comes_from_config():
    one = _script()["parts"][0]
    script = {"parts": [dict(one, part=n) for n in (1, 2, 3)]}
    make_validator({"arjun"}, 0, 999, 3, 5)(script)
    with pytest.raises(ValueError, match="use 4-6"):
        make_validator({"arjun"}, 0, 999)(script)


def _flow_reply(script, edit=None):
    reply = {"parts": [{"part": p["part"], "scenes": [
        {"id": sc["id"], "lines": [{"hinglish": ln["hinglish"], "devanagari": "क", "delivery": ""} for ln in sc["lines"]]}
        for sc in p["scenes"]]} for p in script["parts"]]}
    if edit:
        edit(reply["parts"][0]["scenes"])
    return reply


def test_flow_keeps_rehook_short_and_part_from_growing():
    script = apply_hooks(_script(), _hooks())
    check = flow_validator(script)
    check(_flow_reply(script))

    def long_rehook(scenes):
        scenes[1]["lines"][1]["hinglish"] = EIGHT + " " + "nau das gyaarah baarah teren"
    with pytest.raises(ValueError, match="RE-HOOK"):
        check(_flow_reply(script, long_rehook))

    def grow(scenes):
        scenes[2]["lines"][0]["hinglish"] = EIGHT + " aur aur aur aur aur aur"
    assert part_words(script["parts"][0]) * 1.05 < part_words(script["parts"][0]) + 6
    with pytest.raises(ValueError, match="must stay short"):
        check(_flow_reply(script, grow))
