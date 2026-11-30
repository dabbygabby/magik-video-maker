import sys
import types

import pytest

import reelgen
from reelgen import rulebook
from reelgen.room import common, direct, judges, model_reel, takes, writer
from reelgen.studio import stories

KIND = {"format": "story", "production": "animation", "language": "english"}


def _t(tid="t1", ask="none", dur=30, pace=2.0, card=""):
    return {"id": tid, "name": f"Name {tid}", "account": "acc", "stats": {"likes": 1, "comments": 2, "views": 3},
            "duration_s": dur, "told_by": "narrator", "pace_wps": pace,
            "hook": {"type": "claim", "shape": "a claim", "first_picture": "a face", "card": card},
            "premise": "p", "want": "w", "beats": [{"t0": 0, "t1": 3, "role": "hook", "shape": "s", "on_screen": "a face"}],
            "open_loops": [], "climax": "c", "ending": {"type": "twist", "shape": "s"},
            "ask": {"kind": ask, "shape": "", "text": ""}, "on_screen": [{"device": "caption", "use": "emphasis"}],
            "humour": "", "lessons": [], "transcript": "words"}


@pytest.fixture
def fake_templates(monkeypatch):
    db = {i: _t(i) for i in ("t1", "t2", "t3", "t4")}
    mod = types.ModuleType("reelgen.templates")
    mod.load = lambda tid: db[tid]
    mod.for_story = lambda channel, genre: list(db.values())
    mod.skeleton_text = lambda t, words=False: f"SKELETON {t['id']}{' WORDS' if words else ''}"
    monkeypatch.setitem(sys.modules, "reelgen.templates", mod)
    monkeypatch.setattr(reelgen, "templates", mod, raising=False)
    mod.db = db
    return mod


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables, kw))
        a = self.answers[name]
        if kw.get("validate"):
            kw["validate"](a)
        return a


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path / "work")
    holder = {}
    monkeypatch.setattr(common, "llm", lambda cfg, story: holder["f"])
    return holder


CFG = {"model_default": "m", "model_compose": "mc"}
INP = {"story": "s", "source": "a source", "source_kind": "brief", "telling": "", "kind": KIND, "audience": None,
       "length_s": None, "exclude_reels": [], "templates": ["t1", "t2", "t3", "t4"], "template": None}


# ------------------------------------------------------------------ model pick

def test_template_mode():
    assert common.template_mode(INP)
    assert common.template_mode({"template": "x"})
    assert not common.template_mode({"templates": [], "template": None})


def test_pick_forced_skips_llm(work, fake_templates):
    work["f"] = Fake({})
    out = model_reel.run("st", CFG, {**INP, "template": "t2"}, None)
    assert out == {"mode": "template", "templates": ["t2"] * 3, "why": "chosen by the creator", "fit": []}
    assert work["f"].calls == []
    assert common.read("st", "model.json")["mode"] == "template"


def test_pick_calls_llm(work, fake_templates):
    ans = {"templates": ["t1", "t3", "t4"], "why": "w", "fit": [{"id": "t1", "why": "x"}]}
    work["f"] = Fake({"room_t_pick": ans})
    out = model_reel.run("st", CFG, INP, None)
    name, v, kw = work["f"].calls[0]
    assert out["templates"] == ["t1", "t3", "t4"] and out["fit"][0]["id"] == "t1"
    assert "### t1: Name t1 (@acc)" in v["templates"]


def test_pick_validator():
    v = model_reel._pick_validator({"a", "b", "c", "d"})
    v({"templates": ["a", "b", "c"]})
    with pytest.raises(ValueError, match="unknown"):
        v({"templates": ["a", "b", "z"]})
    with pytest.raises(ValueError, match="different"):
        v({"templates": ["a", "a", "b"]})
    with pytest.raises(ValueError, match="exactly 3"):
        v({"templates": ["a", "b"]})
    model_reel._pick_validator({"a"})({"templates": ["a", "a", "a"]})   # fewer than 3 candidates: repeats allowed


# ------------------------------------------------------------------ takes

def _take(i, tid):
    return {"title": f"T{i}", "angle": "a", "tone": "t", "story": "s", "point": "p", "value": "v", "send_to": "x",
            "uses": ["u"], "shape": "sh", "template": tid, "map": "m"}


def test_takes_validation_per_position():
    model = {"templates": ["t1", "t2", "t3"]}
    good = {"takes": [_take(1, "t1"), _take(2, "t2"), _take(3, "t3")], "recommended": 0, "why": "x"}
    takes.validate_templates(model)(good)
    bad = {**good, "takes": [_take(1, "t2"), _take(2, "t2"), _take(3, "t3")]}
    with pytest.raises(ValueError, match="take 1: template must be 't1'"):
        takes.validate_templates(model)(bad)
    nomap = {**good, "takes": [dict(_take(1, "t1"), map=" "), _take(2, "t2"), _take(3, "t3")]}
    with pytest.raises(ValueError, match="map is empty"):
        takes.validate_templates(model)(nomap)


def test_takes_run_uses_templates(work, fake_templates):
    model = {"mode": "template", "templates": ["t1", "t1", "t2"]}
    ans = {"takes": [_take(1, "t1"), _take(2, "t1"), _take(3, "t2")], "recommended": 1, "why": "x"}
    work["f"] = Fake({"room_t_takes": ans})
    takes.run("st", CFG, INP, {"topic": "t"}, model)
    name, v, kw = work["f"].calls[0]
    assert "model" not in v
    assert v["templates"].count("## Template") == 3 and "## Template 2 (t1)\nSKELETON t1" in v["templates"]


def test_take_text_and_chosen():
    tk = {"takes": [_take(1, "t1")], "recommended": 0}
    t = common.chosen_take(tk)
    assert t["template"] == "t1" and t["map"] == "m"
    assert common.take_text(t).endswith("The skeleton it follows: m")


# ------------------------------------------------------------------ words

LINES = ("Did you know one wrong prompt can cost you your whole entire week of work right now. "
         "It happened to me last month and I was so very upset. "
         "Then I tried a new way of asking and everything changed for me. "
         "Because the model needs context before it can help you out. "
         "So now I always start with the goal and the limits first.").split(". ")


def _words(ask="none", n_words=None, **over):
    texts = [s.rstrip(".") + "." for s in LINES]
    w = {"title": "T", "seconds": 15, "seconds_why": "w", "speakers": [{"id": "narrator", "name": "N", "who": "x"}],
         "lines": [{"speaker": "narrator", "text": t, "beat": b}
                   for t, b in zip(texts, ["hook", "turn", "turn", "item", "punchline"])],
         "openings": [{"angle": a, "line": texts[0], "card": ""} for a in writer.T_ANGLES],
         "send_line": "", "vote": None, "caption": "Title hook\nprompts, ai, tips"}
    if ask == "send_text_after":
        w["send_line"] = "Send this to the friend who always rushes his prompts"
    if ask == "spoken_vote":
        w["lines"].append({"speaker": "narrator", "text": "Should he try again? Comment yes or no, most votes win.",
                           "beat": "ask"})
        w["vote"] = {"question": "Try again?", "yes": "Yes", "no": "No"}
    if ask == "text_vote":
        w["vote"] = {"question": "Try again?", "yes": "Yes", "no": "No"}
    w.update(over)
    return w


def _check(w, t=None, length_s=None, cfg=None):
    writer.validate_template_words(w, set(), cfg or CFG, length_s, t or _t(dur=15), "english", "")


def _fit(t):   # pace so the words fit: total words / 15 s
    return dict(t, pace_wps=sum(len(x.split()) for x in LINES) / 15)


def test_words_good_per_ask():
    for ask in ("none", "send_text_after", "spoken_vote", "text_vote"):
        t = _fit(_t(ask=ask, dur=15))
        w = _words(ask)
        if ask == "spoken_vote":
            t["pace_wps"] *= 1.1
        _check(w, t)


def test_words_ask_rules():
    t = _fit(_t(dur=15))
    w = _words()
    w["lines"][2]["beat"] = "ask"
    with pytest.raises(ValueError, match="no line may have beat 'ask'"):
        _check(w, t)
    tv = _fit(_t(ask="spoken_vote", dur=15))
    tv["pace_wps"] *= 1.1
    w = _words("spoken_vote")
    w["lines"][-1]["speaker"] = "narrator"
    w["lines"][-2]["beat"] = "turn"
    with pytest.raises(ValueError, match="punchline"):
        _check(w, tv)
    w = _words("spoken_vote")
    w["vote"] = None
    with pytest.raises(ValueError, match="vote is required"):
        _check(w, tv)
    w = _words("none", vote={"question": "q", "yes": "y", "no": "n"})
    with pytest.raises(ValueError, match="vote must be null"):
        _check(w, t)


def test_words_send_line():
    t = _fit(_t(ask="send_text_after", dur=15))
    with pytest.raises(ValueError, match="send_line has 2 words"):
        _check(_words("send_text_after", send_line="Send it"), t)
    with pytest.raises(ValueError, match='send_line must be ""'):
        _check(_words("none", send_line="Send this to the friend who rushes"), _fit(_t(dur=15)))


def test_words_openings_and_cards():
    t = _fit(_t(dur=15))
    w = _words()
    w["openings"][1]["angle"] = "pain"
    with pytest.raises(ValueError, match="exactly 3"):
        _check(w, t)
    w = _words()
    w["openings"][0]["line"] = "something else"
    with pytest.raises(ValueError, match="openings\\[0\\].line"):
        _check(w, t)
    w = _words()
    w["openings"][0]["card"] = "two words"
    with pytest.raises(ValueError, match="needs 3 to 7"):
        _check(w, t)
    w = _words()
    w["openings"][0]["card"] = "three whole words"
    _check(w, t)
    with pytest.raises(ValueError, match="needs a card|every opening needs a card"):
        _check(_words(), _fit(_t(dur=15, card="BIG")))


def test_words_caption_and_point():
    t = _fit(_t(dur=15))
    with pytest.raises(ValueError, match="caption is 0"):
        _check(_words(caption=""), t)
    with pytest.raises(ValueError, match="hashtags"):
        _check(_words(caption="x\ny\n#a #b #c"), t)
    w = _words()
    w["lines"][1]["beat"] = w["lines"][2]["beat"] = "point"
    with pytest.raises(ValueError, match="at most one line with beat 'point'"):
        _check(w, t)
    w = _words()
    w["lines"][1]["beat"] = "point"
    _check(w, t)          # 0 or 1 point is fine


def test_words_length_and_pace_window():
    t = _fit(_t(dur=15))
    # the creator's length: only the lines can change, so a misfit is sent back
    with pytest.raises(ValueError, match="needs .* to .*Cut at least"):
        _check(_words(), dict(t, pace_wps=t["pace_wps"] / 2), length_s=15)
    with pytest.raises(ValueError, match="Add at least"):
        _check(_words(), dict(t, pace_wps=t["pace_wps"] * 2), length_s=15)
    _check(_words(seconds=15), t, length_s=15)           # creator's length: no seconds window


def test_claudes_length_is_fitted_to_the_words_in_code():
    """When Claude sets the length, seconds outside the template's window or too short for the words are set in code
    to the nearest length the words fit (30 Nov 2026: three asks kept the same seconds and words, and failed)."""
    t = _fit(_t(dur=15))
    w = _words(seconds=40)                                # outside 0.6-1.4x the template's 15 s
    _check(w, t)
    lo, hi = writer.template_seconds_range(CFG, t)
    assert lo <= w["seconds"] <= hi and "Set to" in w["seconds_why"]
    w = _words()
    _check(w, dict(t, pace_wps=t["pace_wps"] / 1.25))    # a slower pace: the words need a little longer
    assert 15 < w["seconds"] <= writer.template_seconds_range(CFG, t)[1]
    w = _words()
    with pytest.raises(ValueError, match="Cut at least"):  # no length in the window holds that many words
        _check(w, dict(t, pace_wps=t["pace_wps"] / 2))
    w = _words()
    with pytest.raises(ValueError, match="Add at least"):  # no length in the window holds so few words
        _check(w, dict(t, pace_wps=t["pace_wps"] * 4))


def test_words_narration_fragments_are_rejected_dialogue_replies_are_fine():
    """The narration is told like to a friend (creator, 28 Nov 2026): notes and fragments are sent back; short replies
    in dialogue are how people talk."""
    t = dict(_fit(_t(dur=15)))
    w = _words()
    for ln in w["lines"]:
        ln["text"] = "Short bit"
    for o in w["openings"]:
        o["line"] = "Short bit"
    t["pace_wps"] = 10 / 15
    t["duration_s"] = 15
    with pytest.raises(ValueError, match="fragments"):
        _check(w, t, length_s=15)
    w["speakers"].append({"id": "ravi", "name": "Ravi", "who": "x"})
    for ln in w["lines"]:
        ln["speaker"] = "ravi"
    writer.validate_template_words(w, {"ravi"}, CFG, 15, t, "english", "")


def test_effective_ask():
    assert writer.effective_ask({"ask": {"kind": "spoken_follow"}}) == "none"
    assert writer.effective_ask({"ask": {"kind": "spoken_send"}}) == "send_text_after"
    assert writer.effective_ask({"ask": {"kind": "wat"}}) == "none"
    assert writer.effective_ask({"ask": {"kind": "spoken_vote"}}) == "spoken_vote"


def test_write_calls_template_prompt(work, fake_templates):
    t = fake_templates.db["t1"]
    t.update(_fit(_t(dur=15)))
    work["f"] = Fake({"room_t_write": _words()})
    out = writer.write("st", CFG, INP, _take(1, "t1"), None, t, [], round_no=0)
    name, v, kw = work["f"].calls[0]
    assert name == "room_t_write" and v["template"] == "SKELETON t1" and "like the template" in v["length"]
    assert "no ask" in v["ask"] and out["title"] == "T"


def test_moments_without_point_and_ask():
    w = _words("spoken_vote")
    assert writer.moments(w) == [0, 4]


# ------------------------------------------------------------------ judges

def test_judges_notes_copied_and_viewer(work, fake_templates):
    j = {"viewer": [{"score": 8, "swiped_at": None}], "mean": 8, "winner": {"hold_up": "yes", "verdict": "ok",
                                                                             "copied": ["the line about X"]}}
    assert "Copied from the template (must be rewritten as your own):\n- the line about X" in judges.notes(j)
    j["winner"]["copied"] = []
    assert "Copied from" not in judges.notes(j)


def test_vs_winner_and_viewer_template(work, fake_templates):
    w = _words()
    win = {"verdict": "v", "hold_up": "yes", "beats": [], "drag": [], "missing": [], "copied": [],
           "scores": {k: 3 for k in judges._S}, "fixes": []}
    work["f"] = Fake({"room_t_vs_template": win})
    judges.vs_winner("st", CFG, INP, w, fake_templates.db["t1"])
    name, v, kw = work["f"].calls[0]
    assert name == "room_t_vs_template" and v["template"] == "SKELETON t1 WORDS"
    assert "copied" in kw["schema"]["required"]
    view = {"lines": [{"tag": "watching", "note": "n"}] * 5, "swiped_at": None, "confusing": [], "not_spoken": [],
            "send": {"yes": False, "to": "", "why": ""}, "remember": "r", "score": 7, "biggest_fix": "f"}
    work["f"] = Fake({"room_viewer": view})
    judges.viewer("st", CFG, INP, w)
    assert work["f"].calls[0][1]["card"] == "(no card)"


# ------------------------------------------------------------------ direct

def _answer(words):
    ln = lambda i: {"i": i, "devanagari": "x", "delivery": "d", "picture": "p"}
    n = len(words["lines"])
    return {"scenes": [{"id": "a", "place": "room", "characters": [], "transition_in": "cut", "ambience": "", "sfx": [],
                        "lines": [ln(i) for i in range(1, n + 1)]}],
            "openings": [ln(i) for i in (1, 2, 3)], "send_reason": "funny", "takeaway": "", "promise": "p",
            "pull": "q", "hud": {"label": "", "total": 1}, "disguises": []}


@pytest.mark.parametrize("ask,kind,silent,cta_text", [
    ("none", "send", True, ""),
    ("send_text_after", "send", True, "Send this to the friend who always rushes his prompts"),
    ("spoken_vote", "vote", False, "Try again?"),
    ("text_vote", "vote", True, "Try again?")])
def test_build_part_fields(ask, kind, silent, cta_text):
    w = _words(ask)
    w["openings"][0]["card"] = "three whole words"
    script, hooks, before = direct.build(w, _answer(w), {"title": "x"}, {"kind": KIND}, "english", _t(ask=ask))
    part = script["parts"][0]
    assert part["template"] == "t1" and part["ask"]["kind"] == ask
    assert part["cta_kind"] == kind and part["cta_silent"] is silent and part["cta_text"] == cta_text
    assert part["hook_text"] == "three whole words" and part["send_to"] == ""
    assert part["caption"] and not {"twist", "end_question", "pinned_comment"} & set(part)
    assert len(hooks["parts"][0]["variants"]) == 3
    assert [v["angle"] for v in hooks["parts"][0]["variants"]] == writer.T_ANGLES
    assert hooks["parts"][0]["variants"][1]["hook_text"] == ""
    assert (hooks["parts"][0]["cta"] is not None) == (ask == "spoken_vote")


def test_template_text():
    assert direct.template_text(None) == ""
    txt = direct.template_text(_t())
    assert "Its first picture: a face" in txt and "- 0-3 s [hook] a face" in txt and "caption: emphasis" in txt


# ------------------------------------------------------------------ kinds

def test_kind_writer_and_applies():
    assert rulebook.kind_of("story", "animation", "hinglish")["writer"] == "room"
    assert rulebook.kind_of("story", "animation", "hinglish", None, "template")["writer"] == "template"
    assert rulebook.kind_of("story", "animation", "hinglish", None, "weird")["writer"] == "room"
    rule = {"kinds": {"writer": ["room", "classic"]}}
    assert rulebook.applies(rule, {"format": "story", "writer": "room"})
    assert rulebook.applies(rule, {"format": "story"})           # no writer counts as room
    assert not rulebook.applies(rule, {"writer": "template"})
    assert rulebook.applies({"kinds": {"writer": ["template"]}}, {"writer": "template"})
    assert "writer" in rulebook.KIND_DIMS and "writer" in rulebook.VOCAB


def test_reel_kind_writer():
    base = {"kind": {"format": "story", "production": "animation"}, "language": "english"}
    assert stories.reel_kind({**base, "writer": "room", "from_templates": True})["writer"] == "template"
    assert stories.reel_kind({**base, "writer": "room"})["writer"] == "room"
    assert stories.reel_kind({**base, "writer": "classic", "from_templates": True})["writer"] == "classic"


def test_words_reject_a_numbered_rule_list():
    """No rule lists, even when the skeleton has one (creator, 28 Nov 2026)."""
    t = _fit(_t(dur=15))
    w = _words()
    w["lines"][1]["text"] = "Pehla. Raat ko khidki mat dekhna."
    with pytest.raises(ValueError, match="list of rules"):
        _check(w, t)


def test_chosen_asks_replace_the_template_s_ask():
    """The creator's asks (reelgen/asks.py) replace a template's own: its vote or send line is not asked for, the
    chosen ask lines are checked instead (the end one last, the keyword said)."""
    kw = {"kind": "keyword", "at": "end", "offer": "o", "keyword": "PROMPTS", "gives": "the prompt pack"}
    t = _fit(_t(ask="spoken_vote", dur=15))
    t["pace_wps"] *= 1.15
    w = _words()
    w["lines"].append({"speaker": "narrator", "text": "Comment PROMPTS and I will send you the prompt pack.",
                       "beat": "ask"})
    writer.validate_template_words(w, set(), CFG, None, t, "english", "", [kw])
    bad = _words(vote={"question": "Try again?", "yes": "Yes", "no": "No"})
    bad["lines"].append(dict(w["lines"][-1]))
    with pytest.raises(ValueError) as e:
        writer.validate_template_words(bad, set(), CFG, None, t, "english", "", [kw])
    assert "vote must be null" in str(e.value)
    with pytest.raises(ValueError) as e:                 # the ask line is missing
        writer.validate_template_words(_words(), set(), CFG, None, t, "english", "", [kw])
    assert "exactly 1 line(s) with beat 'ask'" in str(e.value)
