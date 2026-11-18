"""Reels hook / CTA cards: script punch-up -> plan cards -> composer markup."""
from reelgen import composer
from reelgen.scriptgen import apply_hooks
from reelgen.stages.s5_plan import plan_cards


def _ln(t):
    return {"speaker": "narrator", "hinglish": t, "devanagari": "क", "delivery": "", "picture": ""}


def test_apply_hooks_splices_opening_and_appends_cta():
    script = {"parts": [{"part": 1, "hook": "old", "scenes": [
        {"id": "a", "lines": [_ln("one"), _ln("two"), _ln("three")], "sfx": [{"line": 0, "sound": "x"}, {"line": 2, "sound": "y"}]},
        {"id": "b", "lines": [_ln("four")], "sfx": []}]}]}
    hooks = {"parts": [{"part": 1, "replace_first": 2, "opening": [_ln("new")], "hook_text": "BIG HOOK",
                        "cta": _ln("follow karo"), "cta_text": "FOLLOW → PART 2", "why": ""}]}
    p = apply_hooks(script, hooks)["parts"][0]
    assert [ln["hinglish"] for ln in p["scenes"][0]["lines"]] == ["new", "three"]
    assert p["scenes"][0]["sfx"] == [{"line": 0, "sound": "x"}, {"line": 1, "sound": "y"}]
    assert p["scenes"][-1]["lines"][-1]["hinglish"] == "follow karo"
    assert (p["hook"], p["hook_text"], p["cta_text"]) == ("new", "BIG HOOK", "FOLLOW → PART 2")
    assert script["parts"][0]["scenes"][0]["lines"][0]["hinglish"] == "one"      # the input is not changed


def test_plan_cards_time_hook_and_cta():
    lines = [{"start": 0.3, "end": 1.4}, {"start": 1.6, "end": 5.0}, {"start": 48.0, "end": 51.0}]
    cards = plan_cards({"hook_text": "H", "cta_text": "C"}, lines, 52.0)
    assert cards == [{"kind": "hook", "text": "H", "start": 0.0, "end": 2.0},
                     {"kind": "cta", "text": "C", "start": 48.0, "end": 52.0}]
    assert plan_cards({}, lines, 52.0) == []


def test_cards_markup_is_escaped():
    html = composer._cards_html({"cards": [{"kind": "cta", "text": "A <b>", "start": 1, "end": 2}]})
    assert 'id="card-cta"' in html and "A &lt;b&gt;" in html and "<i>+</i>" in html
