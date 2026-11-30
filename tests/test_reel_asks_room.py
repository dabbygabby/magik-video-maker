"""The creator's asks in the writers' room (reelgen/asks.py): the writer's checks, the director's cards and caption,
the hooks round trip and the storyboard's cards (no real LLM)."""
from __future__ import annotations

import copy

import pytest

from reelgen import asks as reel_asks
from reelgen.room import direct, writer
from reelgen.scriptgen import apply_hooks
from reelgen.stages.s5_plan import plan_cards

KW = {"kind": "keyword", "at": "end", "offer": "sheet", "keyword": "PHYSICS", "gives": "the formula sheet"}
SEND = {"kind": "send", "at": "middle"}
CFG = {"model_default": "m", "model_compose": "mc", "script_words_min": 10, "part_words_max": 200, "part_seconds": 40}
KNOWN = "a story about 5 friends and 100 rupees"
STRONG = {"room.ask-outside-scenes": "must"}


def words(mid=True, end=True) -> dict:
    lines = [
        {"speaker": "narrator", "text": "Arjun ne raat ko code likha aur sab kuch toot gaya.", "beat": "hook"},
        {"speaker": "arjun", "text": "Ye kaise hua yaar?", "beat": ""},
        {"speaker": "narrator", "text": "Phir usne dekha ki AI ne purani file badal di thi.", "beat": "turn"},
        {"speaker": "narrator", "text": "Isliye har baar pehle backup lena zaroori hai.", "beat": "point"},
        {"speaker": "narrator", "text": "Aur agle din usne sab theek kar diya.", "beat": "punchline"},
    ]
    if mid:
        lines.insert(3, {"speaker": "narrator", "text": "Ye reel us dost ko bhejo jo kabhi backup nahi leta.",
                         "beat": "ask"})
    if end:
        lines.append({"speaker": "narrator", "text": "Comment karo PHYSICS aur main tumhe formula sheet bhejunga.",
                      "beat": "ask"})
    return {"title": "T", "seconds": 30, "seconds_why": "w", "speakers": [{"id": "arjun", "name": "Arjun", "who": "x"}],
            "lines": lines,
            "openings": [{"angle": a, "line": lines[0]["text"], "card": "Code toot gaya raat ko"} for a in writer.ANGLES],
            "end_card": "Backup lo", "send_to": "us dost ko jo code karta hai"}


def check(w, chosen):
    writer.validate_words(w, {"arjun"}, CFG, 30, KNOWN, STRONG, "hinglish", chosen)


def fails(w, chosen, text):
    with pytest.raises(ValueError) as e:
        check(w, chosen)
    assert text in str(e.value)


# ------------------------------------------------------------------------------------------------ the writer


def test_the_writer_follows_the_chosen_asks():
    check(words(), [SEND, KW])                          # a middle send ask and an end keyword ask
    check(words(mid=False), [KW])
    check(words(end=False), [SEND])                     # no end ask: the story ends on its punchline
    check(words(mid=False, end=False), [])              # the creator chose no ask


def test_the_writer_is_told_to_ask_again_when_an_ask_is_wrong():
    fails(words(mid=False), [SEND, KW], "exactly 2 line(s) with beat 'ask'")
    w = words(mid=False)
    w["lines"][-1]["text"] = "Comment karo FORMULA aur main tumhe sheet bhejunga abhi."
    fails(w, [KW], "must say the keyword PHYSICS")
    w = words(mid=False)
    w["lines"][-1], w["lines"][-2] = w["lines"][-2], w["lines"][-1]   # the ask before the punchline
    fails(w, [KW], "must be the last line")
    w = words(end=False)
    w["lines"][3]["speaker"] = "arjun"
    fails(w, [SEND], "must be said by the narrator")


def test_without_chosen_asks_the_old_checks_stay():
    w = words()                                          # two ask lines: the rules allow at most one
    with pytest.raises(ValueError) as e:
        writer.validate_words(w, {"arjun"}, CFG, 30, KNOWN, STRONG, "hinglish")
    assert "at most one 'ask' line" in str(e.value)


def test_the_prompt_text_names_the_keyword_and_replaces_the_ask_rules():
    t = reel_asks.writer_text([SEND, KW])
    assert "PHYSICS" in t and "the formula sheet" in t and "replace every rule above" in t
    assert reel_asks.writer_text(None) == ""


def test_a_chosen_ask_replaces_the_template_s_own():
    t = {"id": "x", "ask": {"kind": "spoken_vote"}}
    assert writer.wave_template(t, {"asks": [KW]})["ask"]["kind"] == "none"
    assert writer.wave_template(t, {"asks": None})["ask"]["kind"] == "spoken_vote"


# ------------------------------------------------------------------------------------------------ the director


def _l(i):
    return {"i": i, "devanagari": "एक दो", "delivery": "flat", "picture": "pic"}


def answer(n: int) -> dict:
    return {"scenes": [{"id": "x", "place": "room", "characters": ["arjun"], "transition_in": "cut", "ambience": "hum",
                        "sfx": [], "lines": [_l(i) for i in range(1, 4)]},
                       {"id": "y", "place": "room", "characters": ["arjun"], "transition_in": "cut", "ambience": "hum",
                        "sfx": [], "lines": [_l(i) for i in range(4, n + 1)]}],
            "openings": [_l(i) for i in range(1, 6)], "send_reason": "useful", "takeaway": "backup", "promise": "p",
            "pull": "q", "hud": {"label": "", "total": 0}}


INP = {"story": "s", "kind": {"format": "story", "production": "animation", "language": "hinglish"},
       "asks": [SEND, KW]}
TAKE = {"title": "Take", "point": "pt", "value": "val"}


def test_the_director_keeps_both_asks_their_cards_and_the_caption():
    w = words()
    w["caption"] = "Backup liya kya?\ncode, backup"
    script, hooks, before = direct.build(w, answer(7), TAKE, INP, "hinglish")
    p = script["parts"][0]
    assert [a["card"] for a in p["asks"]] == ["Backup lo", "Comment karo PHYSICS"]
    assert p["cta_text"] == "" and hooks["parts"][0]["cta_text"] == ""
    assert p["caption"].startswith("💬 Comment PHYSICS → the formula sheet\nBackup liya kya?")
    assert p["pinned_comment"] == "💬 Comment PHYSICS → the formula sheet"
    flat = [ln["beat"] for sc in p["scenes"] for ln in sc["lines"]]
    assert flat.count("cta") == 2 and flat[-1] == "cta" and flat[-2] == "reveal"
    # the hooks step rebuilds the same script: both asks where the writer put them, the asks kept
    again = apply_hooks(before, hooks)["parts"][0]
    assert [ln["hinglish"] for sc in again["scenes"] for ln in sc["lines"]] == \
        [ln["hinglish"] for sc in p["scenes"] for ln in sc["lines"]]
    assert again["asks"] == p["asks"] and again["cta_text"] == ""


def test_without_chosen_asks_the_director_is_unchanged():
    w = words(mid=False, end=False)
    w["lines"].append({"speaker": "narrator", "text": "Bhejo us dost ko", "beat": "ask"})
    script, hooks, _ = direct.build(w, answer(6), TAKE, {**INP, "asks": None}, "hinglish")
    p = script["parts"][0]
    assert "asks" not in p and p["cta_text"] == "Backup lo" and hooks["parts"][0]["cta_text"] == "Backup lo"


# ------------------------------------------------------------------------------------------------ the cards


def test_the_storyboard_draws_a_card_over_each_ask():
    w = words()
    script, hooks, before = direct.build(w, answer(7), TAKE, INP, "hinglish")
    part = apply_hooks(before, hooks)["parts"][0]
    times = [(0.0, 2.0), (2.2, 3.4), (3.6, 6.0), (6.2, 9.0), (9.2, 12.0), (12.2, 15.0), (15.2, 19.0)]
    lines, k = [], 0
    for sc in part["scenes"]:
        for i, _ in enumerate(sc["lines"]):
            lines.append({"scene": sc["id"], "i": i, "start": times[k][0], "end": times[k][1]})
            k += 1
    cards = plan_cards(part, lines, 20.0)
    ask_cards = [c for c in cards if c["kind"] == "cta"]
    assert [(c["text"], c["icon"]) for c in ask_cards] == [("Backup lo", "➤"), ("Comment karo PHYSICS", "💬")]
    mid, end = ask_cards
    assert mid["start"] == 6.2 and mid["end"] <= 6.2 + reel_asks.MID_CARD_MAX_S
    assert end["start"] == 15.2 and end["end"] == 20.0
    assert not any(c["kind"] == "cta" and c["text"] == "" for c in cards)


def test_a_reel_with_no_ask_has_no_ask_card():
    w = words(mid=False, end=False)
    script, hooks, before = direct.build(w, answer(5), TAKE, {**INP, "asks": []}, "hinglish")
    part = apply_hooks(before, hooks)["parts"][0]
    lines = [{"scene": sc["id"], "i": i, "start": float(n), "end": n + 0.8}
             for n, (sc, i) in enumerate((sc, i) for sc in part["scenes"] for i in range(len(sc["lines"])))]
    assert [c["kind"] for c in plan_cards(part, lines, 6.0)] == ["hook"]
