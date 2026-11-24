"""Decision 0023: scripts speak like winning reels (whole sentences, no invented numbers, planned retention), the
story sets its length, and the send line comes mid-part. Each new check runs only while its rule is in force."""
from __future__ import annotations

import copy

import pytest

from reelgen import rulebook
from reelgen.config import load_config
from reelgen.llm import LLM
from reelgen.scriptgen import (apply_hooks, check_story_rules, digit_groups, hooks_validator, script_limits,
                               speech_problems)
from reelgen.stages.s5_plan import plan_cards

NEW = {r: "must" for r in ("script.whole-sentences", "script.numbers-sparing", "script.retention-plan",
                           "script.length-from-story", "hooks.send-mid-video")}
NEW.update({"script.real-turns": "should", "script.rehooks": "should", "script.proof-early": "should"})
OLD = {"script.turn-chain": "should", "script.proof-early": "should", "hooks.cta": "must"}
LIMITS = {"seconds": 40, "fragment_max": 0.2, "numbers_max": 4, "source_numbers": ["800"], "rehook_from_s": 35}


def ln(t, beat="", speaker="narrator"):
    return {"speaker": speaker, "hinglish": t, "devanagari": "क ख", "delivery": "", "picture": "", "beat": beat}


WHOLE = [ln("Rekha ghar se ladies tailoring karti hai aur din bhar chhote kaam karti hai.", "proof"),
         ln("Phir ek din uski sabse purani customer ka phone aaya.", "turn"),
         ln("Usne kaha ki ab woh shaadi ke blouse boutique se silwa legi.", "rehook"),
         ln("Usi raat beti ne poocha ki aaj kitna kamaya, aur jawab tha sirf 800.", "turn"),
         ln("Agar wahi din blouse silti, toh kamai seedha dogni ho jaati.", "reveal")]


def part(lines=None, **over):
    p = {"part": 1, "title": "T", "seconds": 40, "seconds_why": "w",
         "plan": {"promise": "p", "value": "v", "pull": "u", "rehooks": ["r"]},
         "send_to": "us dost ko jo roz overtime karta hai", "send_reason": "so_you", "takeaway": "",
         "hud": {"label": "", "total": 0},
         "scenes": [{"id": "s0", "place": "a", "characters": [], "sfx": [{"line": 3, "sound": "bell"}],
                     "lines": copy.deepcopy(lines or WHOLE)}]}
    p.update(over)
    return p


def rules(errs):
    return sorted({getattr(e, "rule", None) for e in errs})


def test_whole_sentences_pass_and_fragments_fail():
    assert speech_problems(part(), LIMITS, NEW) == []
    chopped = [ln("Raat 3 baje.", "proof"), ln("Isliye poocha, error kyun?", "turn"), ln("Lekin lamba kash, dimaag free.", "turn"),
               ln("Bhai, semicolon?"), ln("Line 58 ka semicolon ab bhi missing tha, aur sab hans pade.", "reveal")]
    errs = speech_problems(part(chopped), LIMITS, NEW)
    assert "script.whole-sentences" in rules(errs) and "Bhai, semicolon?" in str(errs)


def test_invented_numbers_count_but_the_sources_do_not():
    many = [ln("Usne 58 line likhi, 1,206 line padhi aur 3 baje tak 47 tabs khole rakhe.", "proof"),
            ln("Phir 2,847 students ne 7 baje app khola aur 75 percent ne use kiya.", "reveal")]
    short = dict(LIMITS, seconds=30)                                                # no re-hook needed at 30 s
    errs = speech_problems(part(many), short, NEW)
    assert rules(errs) == ["script.numbers-sparing"] and "1,206" in str(errs)
    sourced = dict(short, source_numbers=digit_groups("58 1206 3 47 2847 7 75"))
    assert speech_problems(part(many), sourced, NEW) == []
    assert digit_groups("₹1,600. aur 10-12") == ["1600", "10", "12"]


def test_rehook_and_plan_are_checked_only_while_their_rules_are_on():
    no_rehook = [dict(x, beat="" if x["beat"] == "rehook" else x["beat"]) for x in WHOLE]
    assert rules(speech_problems(part(no_rehook), LIMITS, NEW)) == ["script.rehooks"]
    assert speech_problems(part(no_rehook), dict(LIMITS, seconds=30), NEW) == []          # short parts need none
    assert rules(speech_problems(part(plan={"promise": "", "value": "v", "pull": ""}), LIMITS, NEW)) == ["script.retention-plan"]
    assert speech_problems(part(no_rehook, plan={}), LIMITS, OLD) == []                   # the published rules: none of it


def test_turn_chain_only_while_in_force_and_chains_of_aur_phir_after():
    long_gap = [ln("Rekha ghar se tailoring karti hai aur din bhar chhote chhote kaam karti rehti hai har roz.", "proof"),
                ln("Uski purani customer ab boutique jaati hai aur Rekha ko yeh baat bahut chubhti hai.", "reveal")]
    assert any("with no turn" in e for e in check_story_rules(part(long_gap), 22, 20, strengths=OLD))
    assert not any("with no turn" in e for e in check_story_rules(part(long_gap), 22, 20, strengths=NEW))
    one = [ln("Aur phir Rekha ne ek faisla kiya jo sab badal gaya.", "proof"), ln("Usne blouse silna shuru kiya.", "reveal")]
    assert not any("aur phir" in e.lower() for e in check_story_rules(part(one), 22, 20, strengths=NEW))
    assert any("aur phir" in e for e in check_story_rules(part(one), 22, 20, strengths=OLD))
    two = [ln("Aur phir Rekha ne ek faisla kiya jo sab badal gaya.", "proof"),
           ln("Aur phir usne blouse silna shuru kiya, din bhar.", "reveal")]
    errs = check_story_rules(part(two), 22, 20, strengths=NEW)
    assert "script.real-turns" in rules(errs)


def test_claude_chooses_the_length_within_bounds_and_the_words_follow():
    cfg = {"part_seconds": 40, "script_words_min": 60, "script_words_max": 76, "script_scenes_min": 3,
           "script_scenes_max": 5, "length_auto": True, "length_auto_min_s": 20, "length_auto_max_s": 120,
           "rulebook": {"rules": [{"id": r, "status": "active", "strength": s} for r, s in NEW.items()],
                        "version": 99}}
    lim = script_limits(cfg)
    assert lim.auto and lim(part(seconds=80))["wmin"] == 120 and "length_error" not in lim(part(seconds=80))
    assert "length_error" in lim(part(seconds=300)) and lim(part(seconds=300))["seconds"] == 120
    fixed = script_limits(dict(cfg, length_auto=False, length_s=60))
    assert not fixed.auto and fixed(part(seconds=80))["seconds"] == 60
    old = script_limits(dict(cfg, rulebook={"rules": [{"id": "script.turn-chain", "status": "active"}], "version": 5}))
    assert not old.auto                                     # the published rules don't let Claude choose yet


def _hooks(after):
    v = {"angle": "pain", "replace_first": 1, "opening": [{"speaker": "narrator", "hinglish": "Sabse tez kaam hi kamai kha raha tha",
                                                          "devanagari": "क", "delivery": "", "picture": ""}],
         "hook_text": "SABSE TEZ KAAM, SABSE BADA GHAATA", "why": "w"}
    return {"parts": [dict(v, part=1, cta={"speaker": "narrator", "hinglish": "Yeh us dost ko bhejo jo din bhar overtime karta hai",
                                           "devanagari": "क", "delivery": "", "picture": ""},
                           cta_after=after, cta_kind="send", cta_text="BHEJO US DOST KO")]}


def _where(after, strengths=NEW):
    script = {"parts": [part([ln("Aaj ki kahani Rekha ki hai, jo ghar se kaam karti hai.")] + WHOLE)]}
    try:
        hooks_validator(script, set(), None, strengths=strengths)(_hooks(after))
        return ""
    except ValueError as e:
        return str(e)


def test_send_line_goes_mid_part_while_the_rule_is_in_force():
    assert _where({"scene": 0, "line": 3}) == ""                                    # about half way: fine
    assert "before the [REVEAL]" in _where({"scene": 0, "line": 5})
    assert "an opening replaces" in _where({"scene": 0, "line": 0})
    assert "not a line of the script" in _where({"scene": 3, "line": 0})
    assert _where({"scene": 0, "line": 5}, OLD) == ""                                  # published rules: the end


def test_apply_hooks_places_the_send_line_and_keeps_sfx_on_their_lines():
    script = {"parts": [part()]}
    out = apply_hooks(script, _hooks({"scene": 0, "line": 2}))
    lines = out["parts"][0]["scenes"][0]["lines"]
    assert [x["beat"] for x in lines] == ["hook", "turn", "rehook", "cta", "turn", "reveal"]
    assert out["parts"][0]["scenes"][0]["sfx"] == [{"line": 4, "sound": "bell"}]      # still on "Usi raat..."
    end = apply_hooks(script, _hooks(None))["parts"][0]["scenes"][0]["lines"]
    assert end[-1]["beat"] == "cta"


def test_the_end_card_is_silent_when_the_ask_was_said_mid_part():
    p = apply_hooks({"parts": [part()]}, _hooks({"scene": 0, "line": 2}))["parts"][0]
    lines = [{"scene": "s0", "i": i, "start": float(i * 4), "end": float(i * 4 + 3.5)} for i in range(6)]
    cta = next(c for c in plan_cards(p, lines, 24.0) if c["kind"] == "cta")
    assert cta["start"] == 22.0 and cta["end"] == 24.0                              # the last 1.5 s of the reveal
    last = apply_hooks({"parts": [part()]}, _hooks(None))["parts"][0]
    cta = next(c for c in plan_cards(last, lines, 24.0) if c["kind"] == "cta")
    assert cta["start"] == 20.0                                                       # from the CTA line, as before


def test_the_draft_writer_prompt_shows_winning_reels_and_the_published_one_does_not():
    cfg = rulebook.for_kind(load_config(), {"format": "story", "production": "animation", "language": "hinglish"},
                            rulebook.draft())
    llm = object.__new__(LLM)
    llm.cfg = cfg
    from reelgen import language, scriptgen
    lim = scriptgen.script_limits(dict(cfg, length_auto=True))
    v = {"title": "T", "minutes": "1", "transcript": "x", "characters": [], "words_min": "1", "words_max": "2",
         "scenes_min": "3", "scenes_max": "5", "part_seconds": "40", "genre": "g", "mood": "m",
         **scriptgen.length_vars(cfg, lim), **scriptgen.voice_vars(cfg), **language.prompt_vars("hinglish"),
         **scriptgen.series_wording(1, None)}
    text = llm.render_prompt("s0_script", v)
    assert "## How winning reels of this kind talk" in text and "### Example 1: a story reel" in text
    assert "Decide how long each part needs, from 20 to 120 seconds" in text and "A chain of turns" not in text
    llm.cfg = rulebook.for_kind(load_config(), {"format": "story", "production": "animation", "language": "hinglish"},
                                rulebook.published(5))
    old = llm.render_prompt("s0_script", v)
    assert "How winning reels of this kind talk" not in old and "A chain of turns" in old
