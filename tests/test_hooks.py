"""Hook rules from the SpeakEZ stats: one claim, no vague numbers, proof kept early, one-ask CTA, short parts."""
import pytest

from reelgen.scriptgen import apply_hooks, flow_validator, hooks_validator, make_validator, part_words


def _ln(t, **kw):
    return dict({"speaker": "narrator", "hinglish": t, "devanagari": "क ख", "delivery": "", "picture": "", "beat": ""}, **kw)


EIGHT = "ek do teen chaar paanch chhe saat aath"


def _script():
    return {"parts": [{"part": 1, "title": "T", "hook": "old", "scenes": [
        {"id": f"s{i}", "place": "p", "characters": ["arjun"], "sfx": [{"line": 2, "sound": "x"}],
         "lines": [_ln(EIGHT), _ln(EIGHT, beat="proof" if i == 0 else ""), _ln(EIGHT)]} for i in range(3)]}]}


def _hooks(**over):
    h = {"part": 1, "replace_first": 1, "opening": [_ln("PDF padhne ke liye login maanga yaar")],
         "hook_text": "PDF KE LIYE LOGIN?!",
         "cta": _ln("Ye video us dost ko bhejo jo roz yehi jhelta hai"), "cta_kind": "send",
         "cta_text": "BHEJO US DOST KO", "why": ""}
    h.update(over)
    return {"parts": [h]}


_REHOOK = {"scene": 1, "before_line": 1, "line": _ln("Lekin asli jhatka toh abhi aaya")}


def _check(hooks, max_words=None, allow_vote=False):
    hooks_validator(_script(), {"arjun"}, max_words, allow_vote)(hooks)


def test_valid_hooks_pass():
    _check(_hooks(), max_words=120)


def test_card_numbers_must_be_said_by_the_voice():
    clash = _hooks(opening=[_ln("Teen mahine ka kaam, ek din mein kachra")], hook_text="2 DIN KA KAAM: 30 SEC")
    with pytest.raises(ValueError, match="hook_text says 2"):
        _check(clash)
    _check(_hooks(opening=[_ln("2 din ka kaam... AI ne 30 second mein")], hook_text="2 DIN → 30 SEC"))
    _check(_hooks(opening=[_ln("15000 ka software, 10 dollar mein")], hook_text="SOFTWARE ₹15,000 → $10"))
    with pytest.raises(ValueError, match="3 numbers"):
        _check(_hooks(opening=[_ln("1 2 3 karo bhai sab log")], hook_text="1 2 3 KARO GO NOW"))


def test_vague_quantity_in_first_line_or_card_is_rejected():
    with pytest.raises(ValueError, match="hazaaron"):
        _check(_hooks(opening=[_ln("Hazaaron ka design software ab bilkul free")]))
    with pytest.raises(ValueError, match="bahut saare"):
        _check(_hooks(hook_text="BAHUT SAARE APPS FREE"))


def test_part_over_the_word_cap_is_rejected():
    with pytest.raises(ValueError, match="over 60"):
        _check(_hooks(), max_words=60)


def test_send_cta_without_named_friend_or_generic_share_or_part_ref():
    with pytest.raises(ValueError, match="specific friend"):
        _check(_hooks(cta=_ln("Ye video apne dost ko bhejo yaar abhi")))
    with pytest.raises(ValueError, match="specific friend"):
        _check(_hooks(cta=_ln("Pasand aaya toh isko share karo yaar bas"), cta_kind="question"))
    with pytest.raises(ValueError, match="Part N"):
        _check(_hooks(cta=_ln("Part 3 mein dekho, us dost ko bhejo jo jhelta hai")))
    with pytest.raises(ValueError, match="Part N"):
        _check(_hooks(cta_text="PART 3 DEKHO"))


def test_apply_hooks_marks_beats_and_cta_kind():
    p = apply_hooks(_script(), _hooks())["parts"][0]
    s0 = p["scenes"][0]
    assert [ln.get("beat") for ln in s0["lines"]] == ["hook", "proof", ""]
    assert s0["sfx"] == [{"line": 2, "sound": "x"}]                       # 1 replaced by 1: unchanged
    assert p["scenes"][-1]["lines"][-1]["beat"] == "cta" and p["cta_kind"] == "send"
    assert not any(ln.get("beat") == "rehook" for sc in p["scenes"] for ln in sc["lines"])


def test_apply_hooks_still_reads_legacy_rehook():
    p = apply_hooks(_script(), _hooks(rehook=_REHOOK))["parts"][0]
    s1 = p["scenes"][1]
    assert [ln.get("beat") for ln in s1["lines"]] == ["", "rehook", "", ""]
    assert s1["sfx"] == [{"line": 3, "sound": "x"}]                       # shifted past the re-hook
    s0 = apply_hooks(_script(), _hooks(rehook={"scene": 0, "before_line": 2, "line": _REHOOK["line"]}))["parts"][0]["scenes"][0]
    assert [ln.get("beat") for ln in s0["lines"]] == ["hook", "proof", "rehook", ""]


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


def test_flow_keeps_legacy_rehook_short_and_part_from_growing():
    script = apply_hooks(_script(), _hooks(rehook=_REHOOK))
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


# --------------------------------------------------------------------------- five hooks per part
ANGLES = ("pain", "number", "question", "surprise", "claim")


def _variant(angle, **over):
    v = {"angle": angle, "replace_first": 1, "opening": [_ln("PDF padhne ke liye login maanga yaar")],
         "hook_text": "PDF KE LIYE LOGIN?!", "why": f"{angle} works"}
    v.update(over)
    return v


def _five(main=1, **over_by_angle):
    h = {"part": 1, "variants": [_variant(a, **over_by_angle.get(a, {})) for a in ANGLES], "main": main,
         "cta": _ln("Ye video us dost ko bhejo jo roz yehi jhelta hai"), "cta_kind": "send", "cta_text": "BHEJO US DOST KO"}
    return {"parts": [h]}


def _checker(strengths=None, max_words=None):
    return hooks_validator(_script(), {"arjun"}, max_words, False, strengths=strengths)


def test_five_variants_pass_and_schema_asks_for_them():
    from reelgen.scriptgen import HOOKS_SCHEMA
    _checker()(_five())
    part = HOOKS_SCHEMA["properties"]["parts"]["items"]
    assert {"variants", "main", "cta"} <= set(part["required"]) and "opening" not in part["required"]
    v = part["properties"]["variants"]["items"]["properties"]["angle"]
    assert v["enum"] == list(ANGLES)
    assert all("description" in part["properties"][k] for k in ("variants", "main"))


def test_part_without_a_spoken_ask_passes():
    """The writers' room writes `cta: None` when the part has no ask line (it ends on the outro card)."""
    h = _five()
    h["parts"][0].update(cta=None, cta_after=None)
    _checker()(h)
    _checker(max_words=120)(h)     # the word cap counts the opening and the lines, and no ask


def test_every_variant_is_checked_and_must_failures_are_sent_back():
    bad = _five(surprise={"hook_text": "BAHUT SAARE APPS FREE"})
    with pytest.raises(ValueError, match=r"Part 1 \(surprise hook\).*bahut saare"):
        _checker()(bad)
    with pytest.raises(ValueError, match="exactly 5 variants"):
        _checker()({"parts": [dict(_five()["parts"][0], variants=_five()["parts"][0]["variants"][:4])]})
    dup = _five()
    dup["parts"][0]["variants"][4]["angle"] = "pain"
    with pytest.raises(ValueError, match="one per angle"):
        _checker()(dup)
    with pytest.raises(ValueError, match="main"):
        _checker()(_five(main=7))


def test_should_failures_become_advice_per_variant():
    check = _checker(strengths={"hooks.numbers-specific": "should"})
    check(_five(number={"hook_text": "BAHUT SAARE APPS FREE"}))
    assert [(a["variant"], a["rule"]) for a in check.advice] == [(1, "hooks.numbers-specific")]
    assert "number hook" in check.advice[0]["problem"]


def test_select_main_copies_main_variant_and_old_files_work():
    from reelgen.scriptgen import select_main, variants_of
    h = select_main(dict(_five(main=2, question={"hook_text": "LOGIN KYUN MAANGA?!"})["parts"][0]))
    assert h["hook_text"] == "LOGIN KYUN MAANGA?!" and h["why"] == "question works" and h["replace_first"] == 1
    assert apply_hooks(_script(), {"parts": [h]})["parts"][0]["hook_text"] == "LOGIN KYUN MAANGA?!"
    old = _hooks()["parts"][0]
    assert select_main(dict(old)) == old and len(variants_of(old)) == 1
    assert apply_hooks(_script(), _hooks())["parts"][0]["hook_text"] == "PDF KE LIYE LOGIN?!"
