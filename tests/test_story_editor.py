"""The story editor: scoring, the pass rule, the rewrite note and the write-review-rewrite loop (LLM.ask faked)."""
from __future__ import annotations

from pathlib import Path

import pytest

from reelgen import story_editor as ed
from reelgen.llm import LLM

CTX = {"title": "T", "genre": "drama", "mood": "tense", "kind": "story", "length": "40 s", "source": "a brief",
       "characters": [{"id": "ravi", "name": "Ravi", "role": "dev"}]}
CFG = {"model_compose": "m"}


def verdict(**over) -> dict:
    scores = {k: 4 for k in ed.SCORES} | over
    return {"scores": scores, "problems": [], "summary": "ok"}


def script(tag: str = "a") -> dict:
    return {"parts": [{"part": 1, "title": tag, "scenes": [{"id": "p1s1", "place": "x", "lines": [
        {"speaker": "narrator", "hinglish": f"line {tag}", "beat": "hook"}]}]}]}


@pytest.fixture()
def asks(monkeypatch):
    seen: list[dict] = []

    def fake(self, name, variables, **kw):
        seen.append({"name": name, "variables": variables, **kw})
        out = seen_answers.pop(0)
        kw["validate"](out)
        return out

    seen_answers: list[dict] = []
    monkeypatch.setattr(LLM, "ask", fake)
    return seen, seen_answers


def test_review_parses_scores_and_problems(asks, tmp_path):
    seen, answers = asks
    answers.append({**verdict(makes_sense=2), "problems": [
        {"part": 1, "scene": "p1s1", "line": 0, "what": "bad", "fix": "do x"}]})
    v = ed.review(script(), CTX, CFG, tmp_path)
    assert v["scores"]["makes_sense"] == 2 and v["problems"][0]["fix"] == "do x" and v["summary"] == "ok"
    call = seen[0]
    assert call["name"] == "studio_story_editor" and call["effort"] == "high" and call["model"] == "m"
    assert "line a" in call["variables"]["script"] and "p1s1" in call["variables"]["script"]


def test_review_rejects_bad_scores(asks, tmp_path):
    _, answers = asks
    answers.append(verdict(makes_sense=9))
    with pytest.raises(ValueError):
        ed.review(script(), CTX, CFG, tmp_path)


def test_prompt_renders_with_its_variables(tmp_path):
    llm = LLM({"model_default": "m"}, tmp_path)
    text = llm.render_prompt("studio_story_editor", {
        "title": "T", "kind": "story", "genre": "g", "mood": "m", "length": "40 s", "characters": [], "source": "s",
        "script": "SCRIPT", "voice_examples": "EXAMPLES"})
    assert "SCRIPT" in text and "{{" not in text


def test_passed_rule():
    assert ed.passed(verdict())
    assert ed.passed(verdict(one_arc=3, would_post=3))
    assert not ed.passed(verdict(makes_sense=3))
    assert not ed.passed(verdict(no_contradictions=3))
    assert not ed.passed(verdict(would_post=2))


def test_editor_note_numbers_problems():
    v = verdict(makes_sense=2) | {"problems": [
        {"part": 1, "scene": "p1s2", "line": 3, "what": "He finds it, then asks why.", "fix": "Make him lose it."},
        {"part": 2, "scene": "", "line": -1, "what": "No payoff.", "fix": "End on the reveal."}]}
    note = ed.editor_note(v)
    assert "1. (part 1, scene p1s2, line 3) He finds it, then asks why. Fix: Make him lose it." in note
    assert "2. (part 2) No payoff. Fix: End on the reveal." in note


def test_write_checked_passes_first_try(asks, tmp_path):
    _, answers = asks
    answers.append(verdict())
    calls = []
    out = ed.write_checked(lambda note, prev: calls.append((note, prev)) or script(), CTX, CFG, tmp_path)
    assert calls == [(None, None)]
    assert out["editor"]["passed"] and out["editor"]["rounds"] == 1
    assert out["editor"]["history"] == [{"round": 1, "scores": verdict()["scores"], "passed": True}]


def test_write_checked_rewrites_from_the_note(asks, tmp_path):
    _, answers = asks
    bad = verdict(makes_sense=2) | {"problems": [{"part": 1, "scene": "p1s1", "line": 0, "what": "w", "fix": "FIXME"}]}
    answers += [bad, verdict()]
    calls = []

    def write(note, prev):
        calls.append((note, prev))
        return script("a" if note is None else "b")

    out = ed.write_checked(write, CTX, CFG, tmp_path)
    assert len(calls) == 2 and "FIXME" in calls[1][0] and calls[1][1]["parts"][0]["title"] == "a"
    assert out["parts"][0]["title"] == "b" and out["editor"]["passed"] and out["editor"]["rounds"] == 2


def test_write_checked_never_passes_keeps_best(asks, tmp_path):
    _, answers = asks
    answers += [verdict(makes_sense=2), verdict(makes_sense=3), verdict(makes_sense=1)]
    n = iter("abc")
    out = ed.write_checked(lambda note, prev: script(next(n)), CTX, CFG, tmp_path)
    assert out["parts"][0]["title"] == "b", "the version with the highest score sum"
    assert not out["editor"]["passed"] and out["editor"]["rounds"] == 3 and len(out["editor"]["history"]) == 3
    assert out["editor"]["verdict"]["scores"]["makes_sense"] == 3
