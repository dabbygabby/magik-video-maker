"""The writers' room end to end with a fake Claude: the rewrite loop, keeping the best round, direction; and the
wrapper's web switch (only research may search the web)."""
from __future__ import annotations

import copy
import json

from reelgen import llm as llm_mod
from reelgen.room import common, run, writer

KIND = {"format": "story", "production": "animation", "language": "hinglish"}
CFG = {"model_default": "m", "model_compose": "mc", "room_rounds": 2, "room_viewer_reads": 2, "room_pass_score": 7,
       "room_punchup_options": 2}
LINES = [("kabir", "Claude, abhi balcony pe life ka best idea aaya.", "hook"),
         ("claude", "Arre wah, batao batao.", ""),
         ("kabir", "Haan toh woh... ruk. Andar aate hi gaya.", "turn"),
         ("claude", "Idea chaar baar aaya. Commit ek baar bhi nahi.", "point"),
         ("claude", "Paanchvi baar.", "punchline")]


def words(title="Chaar Baar"):
    return {"title": title, "seconds": 45, "seconds_why": "w",
            "speakers": [{"id": "kabir", "name": "Kabir", "who": "coder"}, {"id": "claude", "name": "Claude", "who": "AI"}],
            "lines": [{"speaker": s, "text": t, "beat": b} for s, t, b in LINES],
            "openings": [{"angle": a, "line": LINES[0][1] if i == 0 else f"Opening {a} line here", "card": "BALCONY PE BEST IDEA"}
                         for i, a in enumerate(writer.ANGLES)],
            "end_card": "BHEJO US DOST KO", "send_to": "us dost ko jo bas paanch minute bolta hai",
            "twist_card": "Tumhare saath bhi aisa hua hai?", "twist_at": 2,
            "end_question": "Kya backup ke bina kaam karna chahiye?",
            "caption": "Tumhare saath bhi aisa hua hai?\ncode, backup, AI, student",
            "pinned_comment": "Aap hote toh kya karte?"}


def viewer(score, swiped=None):
    return {"lines": [{"tag": "watching", "note": "ok"} for _ in LINES], "swiped_at": swiped, "confusing": [],
            "not_spoken": [], "send": {"yes": True, "to": "wingmate", "why": "so him"}, "remember": "Paanchvi baar.",
            "score": score, "biggest_fix": "sharper opening"}


def winner(hold):
    return {"verdict": "v", "hold_up": hold, "beats": [], "drag": [], "missing": ["a fake ending"],
            "scores": dict(hook=3, clarity=4, laughs=3, pace=3, point=3, ending=4), "fixes": ["add a fake ending"]}


def direct_answer():
    return {"scenes": [{"id": "a", "place": "room", "characters": ["kabir", "claude"], "transition_in": "cut",
                        "ambience": "night", "sfx": [],
                        "lines": [{"i": i, "devanagari": "कबीर", "delivery": "flat", "picture": "Kabir at the desk"}
                                  for i in range(1, len(LINES) + 1)]}],
            "openings": [{"i": i, "devanagari": "कबीर", "delivery": "d", "picture": "p"} for i in range(1, 6)],
            "send_reason": "so_you", "takeaway": "", "promise": "p", "pull": "u", "hud": {"label": "", "total": 0}}


# the teacher's guess-the-ending read (craft.ending-not-obvious, rulebook v37) runs while that rule is published
GUESS = {"guess": "it was all a dream", "sure": "maybe"}
MATCH = {"same": False, "why": "w"}


class Seq:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables, kw))
        out = copy.deepcopy(self.answers[name].pop(0))
        if kw.get("validate"):
            kw["validate"](out)
        return out


def test_rewrites_from_the_judges_notes_keeps_the_best_round_and_directs(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    story = "trial"
    common.write(story, "research.json", {"facts": [{"fact": "f", "source": "https://x", "use": "u"}]})
    common.write(story, "model.json", {"reel": "reel-013", "transcript": "t", "beats": []})
    common.write(story, "takes.json", {"takes": [{"title": "Chaar Baar", "story": "s", "point": "p", "value": "v",
                                                  "send_to": "d"}], "recommended": 0, "chosen": None, "edited": None})
    pick = {"picks": [{"line": n, "choice": -1, "why": "keep"} for n in (1, 4, 5)]}
    punch = {"moments": [{"line": n, "options": ["o1", "o2"]} for n in (1, 4, 5)]}
    fake = Seq({
        "room_cast": [{"characters": [{"id": "kabir", "name": "Kabir", "role": "coder", "look": "hoodie"},
                                      {"id": "claude", "name": "Claude", "role": "AI", "look": "screen"}]}],
        "room_write": [words("v0"), words("v1")],
        "room_punchup": [punch, punch], "room_pick": [pick, pick],
        "room_viewer": [viewer(5, swiped=3), viewer(6), viewer(8), viewer(8)],
        "room_vs_winner": [winner("no"), winner("almost")],
        "room_direct": [direct_answer()], "room_guess": [GUESS] * 3, "room_guess_match": [MATCH] * 3})
    monkeypatch.setattr(common, "llm", lambda cfg, s: fake)
    inp = run.room_input(story, "a guy who codes with Claude", "brief", KIND)
    out = run.write_script(story, CFG, inp, None, lambda m: None)

    names = [c[0] for c in fake.calls]
    assert names.count("room_write") == 2 and names.count("room_viewer") == 4 and names[-1] == "room_direct"
    second = [c for c in fake.calls if c[0] == "room_write"][1][2]
    assert "swiped away at line 3" in second["note"] and second["previous"]["title"] == "v0"
    assert out["summary"]["best"] == 1 and [r["passed"] for r in out["summary"]["rounds"]] == [False, True]
    script = json.loads((tmp_path / story / "script.json").read_text())
    part = script["parts"][0]
    assert script["title"] == "v1" and part["cta_silent"] and script["room"]["model"] == "reel-013"
    assert [ln["hinglish"] for ln in part["scenes"][0]["lines"]] == [t for _, t, _ in LINES]
    assert (tmp_path / story / "hooks.json").is_file() and (tmp_path / story / "room" / "words.json").is_file()


def test_stops_after_a_passing_first_round(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK", tmp_path)
    story = "s2"
    for name, data in (("research.json", {"facts": []}), ("model.json", {"reel": "r"}),
                       ("takes.json", {"takes": [{"title": "T", "story": "s", "point": "p"}], "recommended": 0})):
        common.write(story, name, data)
    pick = {"picks": [{"line": n, "choice": -1, "why": "keep"} for n in (1, 4, 5)]}
    fake = Seq({"room_write": [words()], "room_punchup": [{"moments": [{"line": n, "options": ["a", "b"]}
                                                                        for n in (1, 4, 5)]}],
                "room_pick": [pick], "room_viewer": [viewer(8), viewer(9)], "room_vs_winner": [winner("yes")],
                "room_direct": [direct_answer()], "room_guess": [GUESS] * 3, "room_guess_match": [MATCH] * 3})
    monkeypatch.setattr(common, "llm", lambda cfg, s: fake)
    bible = {"characters": [{"id": "kabir", "name": "Kabir"}, {"id": "claude", "name": "Claude"}]}
    out = run.write_script(story, CFG, run.room_input(story, "b", "brief", KIND), bible, lambda m: None)
    assert [c[0] for c in fake.calls].count("room_write") == 1 and out["summary"]["best"] == 0


def _cc_args(tmp_path, monkeypatch, web):
    seen = {}

    def fake_run(args, stdin, cwd, env, **kw):
        seen["args"] = args
        ev = {"type": "result", "subtype": "success", "is_error": False, "result": "{}", "structured_output": {"a": 1}}
        return [ev], "", 0, None
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: "tok")
    monkeypatch.setattr(llm_mod, "_run_cli", fake_run)
    obj = object.__new__(llm_mod.LLM)
    obj.cfg = {}
    obj._call_cc("m", None, {"type": "object"}, 100, None, [{"type": "text", "text": "hi"}], web=web)
    return seen["args"]


def test_only_a_web_call_may_search(tmp_path, monkeypatch):
    on = _cc_args(tmp_path, monkeypatch, True)
    assert on[on.index("--tools") + 1] == "WebSearch,WebFetch" and on[on.index("--allowedTools") + 1] == "WebSearch,WebFetch"
    off = _cc_args(tmp_path, monkeypatch, False)
    assert off[off.index("--tools") + 1] == "" and "--allowedTools" not in off
