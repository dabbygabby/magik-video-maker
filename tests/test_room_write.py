"""Writers' room: the writer, the punch-up and the judges (no real LLM)."""
from __future__ import annotations

import copy
import json

import pytest

from reelgen import rulebook
from reelgen.config import load_config
from reelgen.llm import LLM
from reelgen.room import common, judges, writer

CFG = {"model_default": "m", "model_compose": "mc", "script_words_min": 10, "part_words_max": 200,
       "part_seconds": 40, "room_punchup_options": 2, "room_viewer_reads": 2}
KNOWN = "a story about 5 friends and 100 rupees"
CAST = [{"id": "arjun", "name": "Arjun", "role": "student", "look": "round glasses"}]
INP = {"story": "s", "source": KNOWN, "telling": "", "length_s": 30, "audience": "students",
       "kind": {"format": "story", "production": "animation", "language": "hinglish"}}
TAKE = {"title": "T", "story": "S", "point": "P", "value": "V", "send_to": "dost"}


def good() -> dict:
    return {
        "title": "T", "seconds": 30, "seconds_why": "w",
        "speakers": [{"id": "arjun", "name": "Arjun", "who": "student"}],
        "lines": [
            {"speaker": "narrator", "text": "Arjun ne raat ko code likha aur sab kuch toot gaya.", "beat": "hook"},
            {"speaker": "arjun", "text": "Ye kaise hua yaar?", "beat": ""},
            {"speaker": "narrator", "text": "Phir usne dekha ki AI ne purani file badal di thi.", "beat": "turn"},
            {"speaker": "narrator", "text": "Isliye har baar pehle backup lena zaroori hai.", "beat": "point"},
            {"speaker": "narrator", "text": "Aur agle din usne sab theek kar diya.", "beat": "punchline"},
        ],
        "openings": [{"angle": a, "line": "Arjun ne raat ko code likha aur sab kuch toot gaya.",
                      "card": "Code toot gaya raat ko"} for a in writer.ANGLES],
        "end_card": "Backup lo", "send_to": "us dost ko jo code karta hai",
        # the share moments (rule room.share-moments): ignored while the rule is off
        "twist_card": "Tumhare saath bhi aisa hua hai?", "twist_at": 3,
        "end_question": "Kya backup ke bina kaam karna chahiye?",
        "caption": "Tumhare saath bhi aisa hua hai?\ncode, backup, AI, student",
        "pinned_comment": "Aap hote toh kya karte?",
    }


def check(w, length_s=30, known=KNOWN, cfg=CFG):
    writer.validate_words(w, {"arjun"}, cfg, length_s, known, {"room.ask-outside-scenes": "must"})


def fails(w, text, **kw):
    with pytest.raises(ValueError) as e:
        check(w, **kw)
    assert text in str(e.value)


def test_good_passes():
    check(good())


def test_failures():
    w = good(); w["lines"][1]["speaker"] = "ghost"; fails(w, "ghost")
    w = good(); w["lines"][-1]["beat"] = ""; fails(w, "punchline")
    w = good(); w["lines"][1]["beat"] = "point"; fails(w, "exactly one")
    w = good(); w["openings"][0]["line"] = "kuch aur"; fails(w, "openings[0]")
    w = good(); w["openings"] = w["openings"][:4]; fails(w, "exactly 5")
    w = good(); w["lines"][2]["speaker"] = "arjun"; w["lines"][2]["beat"] = "ask"; fails(w, "narrator")
    w = good(); w["end_card"] = "x"; fails(w, "end_card")


def test_too_long_says_what_to_cut_when_the_creator_set_the_length():
    short = {**CFG, "part_words_max": 20}          # 15 words fit 30 s here; the good script has more
    fails(good(), "The creator set the length, so cut at least", cfg=short)
    w = good()                                      # Claude's length: fitted to the words in code instead
    check(w, cfg=short, length_s=None)
    assert "Set to" in w["seconds_why"]


def test_fragments_and_numbers():
    w = good()
    for ln in w["lines"]:
        if ln["speaker"] == "narrator":
            ln["text"] = "Phir sab toot gaya. Bas. Kuch nahi. Ruko."
    w["openings"][0]["line"] = w["lines"][0]["text"]
    fails(w, "fragments")
    w = good(); w["lines"][1]["text"] = "Mere 77 aur 88 aur 99 bug hain."
    fails(w, "not in the story", known="nothing")


def test_write_sets_seconds(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    rec = {}

    class Fake:
        def ask(self, name, variables, **kw):
            rec["name"], rec["vars"], rec["kw"] = name, variables, kw
            out = good(); out["seconds"] = 22
            kw["validate"](out)
            return out
    monkeypatch.setattr(common, "llm", lambda cfg, story: Fake())
    out = writer.write("st", CFG, INP, TAKE, None, None, CAST, round_no=1)
    assert out["seconds"] == 30 and rec["name"] == "room_write" and rec["kw"]["retries"] == 2
    assert (tmp_path / "st" / "room" / "words_r1.json").is_file()


def test_moments():
    assert writer.moments(good()) == [0, 3, 4]
    w = good(); w["lines"][0]["beat"] = "point"; w["lines"][3]["beat"] = ""
    assert writer.moments(w) == [0, 4]


class Seq:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables))
        out = copy.deepcopy(self.answers[name].pop(0))
        if kw.get("validate"):
            kw["validate"](out)
        return out


def test_punch_up(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    fake = Seq({
        "room_punchup": [{"moments": [{"line": 1, "options": ["Naya hook?", "Doosra hook"]},
                                      {"line": 4, "options": ["a", "b"]}, {"line": 5, "options": ["c", "d"]}]}],
        "room_pick": [{"picks": [{"line": 1, "choice": 1, "why": "x"}, {"line": 4, "choice": -1, "why": "y"},
                                 {"line": 5, "choice": 0, "why": "z"}]}]})
    monkeypatch.setattr(common, "llm", lambda cfg, story: fake)
    w = good()
    new, rec = writer.punch_up("st", CFG, INP, w, TAKE, round_no=0)
    assert new["lines"][0]["text"] == "Doosra hook" and new["openings"][0]["line"] == "Doosra hook"
    assert new["lines"][3]["text"] == w["lines"][3]["text"] and new["lines"][4]["text"] == "c"
    assert w["lines"][0]["text"].startswith("Arjun")
    assert (tmp_path / "st" / "room" / "punchup_r0.json").is_file() and "picks" in rec


def test_punch_up_keeps_the_creator_s_own_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    w = good()
    telling = "Phir usne kaha: “Aur agle din usne sab theek kar diya!” Bas."     # the last line, word for word
    fake = Seq({
        "room_punchup": [{"moments": [{"line": 1, "options": ["h1", "h2"]}, {"line": 4, "options": ["a", "b"]}]}],
        "room_pick": [{"picks": [{"line": 1, "choice": 0, "why": "x"}, {"line": 4, "choice": 1, "why": "y"}]}]})
    monkeypatch.setattr(common, "llm", lambda cfg, story: fake)
    new, rec = writer.punch_up("st", CFG, {**INP, "telling": telling}, w, TAKE)
    assert new["lines"][4]["text"] == w["lines"][4]["text"] and rec["locked"] == [5]
    assert new["lines"][0]["text"] == "h1" and new["lines"][3]["text"] == "b"
    assert "Line 5" not in fake.calls[0][1]["moments"]
    every = " ".join(f"“{w['lines'][i]['text']}”" for i in writer.moments(w))
    same, rec = writer.punch_up("st", CFG, {**INP, "telling": every}, w, TAKE)
    assert same == w and rec["locked"] == [1, 4, 5] and len(fake.calls) == 2     # nothing left to punch up
    assert not writer.creators_line("Bas.", telling)


def vread(score, swiped=None, n=5):
    return {"lines": [{"tag": "watching", "note": f"n{i}"} for i in range(n)], "swiped_at": swiped,
            "confusing": ["huh"], "not_spoken": [], "send": {"yes": True, "to": "x", "why": "y"},
            "remember": "r", "score": score, "biggest_fix": "fix hook"}


# the teacher's guess-the-ending read (craft.ending-not-obvious, rulebook v37) runs while that rule is published
GUESS = {"guess": "it was all a dream", "sure": "maybe"}
MATCH = {"same": False, "why": "w"}


def winner(hold="yes"):
    return {"verdict": "ok", "hold_up": hold, "beats": [], "drag": [{"line": 2, "why": "slow"}], "missing": ["a twist"],
            "scores": dict(hook=4, clarity=4, laughs=3, pace=4, point=4, ending=4), "fixes": ["cut line 2"]}


def test_judge_round_and_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    fake = Seq({"room_viewer": [vread(8), vread(9)], "room_vs_winner": [winner()], "room_guess": [GUESS] * 3, "room_guess_match": [MATCH] * 3})
    monkeypatch.setattr(common, "llm", lambda cfg, story: fake)
    j = judges.judge_round("st", CFG, INP, good(), None, 0)
    assert j["mean"] == 8.5 and not j["swiped"] and j["passed"]
    assert json.loads((tmp_path / "st" / "room" / "judged_r0.json").read_text())["round"] == 0
    fake = Seq({"room_viewer": [vread(8, swiped=3), vread(9)], "room_vs_winner": [winner("almost")], "room_guess": [GUESS] * 3, "room_guess_match": [MATCH] * 3})
    j2 = judges.judge_round("st", CFG, INP, good(), None, 1)
    assert j2["swiped"] and not j2["passed"]
    t = judges.notes(j2)
    assert "swiped away at line 3" in t and "1. cut line 2" in t and "Return the whole script" in t


def test_best():
    def j(mean, swiped=False, hold="yes"):
        return ({}, {"mean": mean, "swiped": swiped, "winner": {"hold_up": hold}})
    assert judges.best([j(6), j(8, swiped=True), j(7)]) == 2
    assert judges.best([j(7, hold="no"), j(7, hold="yes"), j(7, hold="yes")]) == 1
    assert judges.best([j(7), j(7)]) == 0


def test_real_prompts_render(tmp_path, monkeypatch):
    """Every prompt renders with exactly the variables the code passes (an unfilled {{var}} raises)."""
    monkeypatch.setattr(common, "WORK", tmp_path)
    real = object.__new__(LLM)
    real.cfg = rulebook.for_kind(load_config(), {"format": "story", "production": "animation", "language": "hinglish"},
                                 rulebook.draft())

    class Render(Seq):
        def ask(self, name, variables, **kw):
            real.render_prompt(name, variables)
            return super().ask(name, variables, **kw)
    fake = Render({
        "room_write": [good()],
        "room_punchup": [{"moments": [{"line": n, "options": ["x1", "x2"]} for n in (1, 4, 5)]}],
        "room_pick": [{"picks": [{"line": n, "choice": -1, "why": "ok"} for n in (1, 4, 5)]}],
        "room_viewer": [vread(8), vread(9)], "room_vs_winner": [winner()], "room_guess": [GUESS] * 3, "room_guess_match": [MATCH] * 3})
    monkeypatch.setattr(common, "llm", lambda cfg, story: fake)
    w = writer.write("st", CFG, INP, TAKE, {"facts": [{"fact": "f", "source": "https://x", "use": "u"}]}, None, CAST)
    w, _ = writer.punch_up("st", CFG, INP, w, TAKE)
    judges.judge_round("st", CFG, INP, w, {"reel": "r", "transcript": "t", "beats": []}, 0)
    assert sorted({c[0] for c in fake.calls}) == ["room_guess", "room_guess_match", "room_pick", "room_punchup",
                                                  "room_viewer", "room_vs_winner", "room_write"]


def test_the_words_are_in_the_story_s_caption_script():
    w = good()
    assert writer.script_problems(w, "hinglish") == []
    dev = copy.deepcopy(w)
    for ln in dev["lines"]:
        ln["text"] = "राघव ने कहा ये किसने लिखा"
    for o in dev["openings"]:
        o["line"] = "राघव ने कहा ये किसने लिखा"
    assert "Roman letters" in writer.script_problems(dev, "hinglish")[0]
    assert writer.script_problems(dev, "hindi") == [] and "Devanagari" in writer.script_problems(w, "hindi")[0]
    assert "Roman letters" in writer.script_problems(dev, "english")[0]
