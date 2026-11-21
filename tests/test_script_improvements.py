"""The playbook in ReelGen: export merge, Claude's marks, publishing, the prompt section, number checks, trials and
the Script improvements routes (no network, no Claude)."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import playbook, scriptgen
from reelgen.llm import LLM
from reelgen.studio import script_improvements as si, server, stories, story_retention, tasks


def row(median, low, high, n=10):
    return {"median": median, "low": low, "high": high, "min": low, "max": high, "n": n}


def export(text_p01="Speak on the first frame."):
    return {"exported_at": "2026-11-21T15:00:00+05:30", "playbook_version": 6, "rulebook_version": 48, "reels": 38,
            "formats": {"list": 17, "story": 4}, "languages": {"eng": 35, "hin": 3}, "number_languages": ["english"],
            "items": [
                {"id": "E10", "kind": "proven", "aspect": "", "applies_to": "all", "text": "Turns change the picture.",
                 "target": "", "evidence": "88 wins against 61 losses on 25 creators"},
                {"id": "P01", "kind": "pattern", "aspect": "hook", "applies_to": "all", "text": text_p01,
                 "target": "first word by 0.5 s", "evidence": "nearly all: 15 of 16 reels"},
                {"id": "P04", "kind": "pattern", "aspect": "on_screen_text", "applies_to": "list",
                 "text": "Counter per item.", "target": "", "evidence": "nearly all: 6 of 6 reels"},
                {"id": "N03", "kind": "number", "aspect": "", "applies_to": "all", "text": "First proof at", "unit": "s",
                 "target": "middle half 4 s to 11 s", "evidence": "median 5 s on 38 reels", "all": row(5, 4, 11, 38),
                 "by_format": {}, "by_language": {"english": row(6, 4, 10, 35)}},
                {"id": "N04", "kind": "number", "aspect": "", "applies_to": "all", "text": "Words a second", "unit": "",
                 "target": "", "evidence": "", "all": row(3.4, 3.1, 3.7, 38), "by_format": {},
                 "by_language": {"english": row(3.4, 3.1, 3.7, 35)}},
                {"id": "N06", "kind": "number", "aspect": "", "applies_to": "all", "text": "Turns a minute", "unit": "",
                 "target": "", "evidence": "", "all": row(5.2, 4.2, 6.0, 38), "by_format": {}, "by_language": {}},
                {"id": "N11", "kind": "number", "aspect": "", "applies_to": "all", "text": "Payoff at", "unit": "%",
                 "target": "", "evidence": "", "all": row(0.83, 0.77, 0.9, 38), "by_format": {}, "by_language": {}},
                {"id": "E28", "kind": "technique", "aspect": "", "applies_to": "list", "text": "Show a template.",
                 "target": "", "evidence": "seen in reel-006"}]}


@pytest.fixture()
def book(env, monkeypatch):  # noqa: F811
    pub = env / "rules" / "playbook"
    monkeypatch.setattr(playbook, "PUBLISHED", pub)
    monkeypatch.setattr(playbook, "fetch", lambda source=None: export())
    return pub


def marks_answer(ids, mark="fits"):
    return {"items": [{"id": i, "mark": mark, "reason": f"because {i}"} for i in ids]}


def fake_ask(monkeypatch, answer, seen=None, validate=True):
    def ask(self, name, variables, **kw):
        if seen is not None:
            seen.append((name, variables))
        if validate and kw.get("validate"):
            kw["validate"](answer)
        return json.loads(json.dumps(answer))
    monkeypatch.setattr(LLM, "ask", ask)


# ------------------------------------------------------------------------------------------ draft, marks, publish

def test_refresh_keeps_marks_of_unchanged_items(book, monkeypatch):
    d = si.refresh()
    assert [i["id"] for i in d["items"]][:3] == ["E10", "P01", "P04"] and not any(i["on"] for i in d["items"])
    si.set_item("P01", on=True, mark="fits")
    si.set_item("E10", on=True)
    monkeypatch.setattr(playbook, "fetch", lambda source=None: export("Speak at once, with the hook on screen."))
    d = si.refresh()
    by = {i["id"]: i for i in d["items"]}
    assert by["E10"]["on"] and by["E10"]["on_by"] == "you"                 # unchanged: kept
    assert by["P01"]["on"] is False and by["P01"]["mark"] is None and by["P01"]["changed"]   # changed: back to review
    with pytest.raises(ValueError):
        si.set_item("E10", mark="great")
    with pytest.raises(KeyError):
        si.set_item("E99", on=True)


def test_claude_marks_but_never_overrides_the_creator(book, monkeypatch):
    si.refresh()
    si.set_item("P04", mark="not_applicable")
    si.set_item("E28", on=True)
    ids = [i["id"] for i in si.load_draft()["items"]]
    seen = []
    ans = marks_answer(ids)
    ans["items"][ids.index("E10")]["mark"] = "covered"
    fake_ask(monkeypatch, ans, seen)
    assert si.run_marks({"id": "t"}, {"model_default": "m"}, lambda s: None) == {"kind": "playbook", "id": "marks"}
    by = {i["id"]: i for i in si.load_draft()["items"]}
    assert by["P01"]["mark"] == "fits" and by["P01"]["on"] and by["P01"]["marked_by"] == "claude"
    assert by["E10"]["mark"] == "covered" and not by["E10"]["on"]
    assert by["P04"]["mark"] == "not_applicable" and by["P04"]["marked_by"] == "you" and by["P04"]["reason"]
    assert by["E28"]["on"] and by["E28"]["on_by"] == "you"
    name, variables = seen[0]
    assert name == "studio_playbook_marks" and "{{" not in variables["rules"]
    assert "- P01 (pattern; nearly all: 15 of 16 reels) Speak on the first frame. Target: first word by 0.5 s." in variables["items"]
    with pytest.raises(ValueError, match="missing: E10"):
        si._marks_validator(ids)({"items": marks_answer(ids[1:])["items"]})


def test_publish_and_prompt_text(book):
    si.refresh()
    with pytest.raises(ValueError, match="Switch on"):
        si.publish()
    for i in ("E10", "P01", "N03", "N04", "E28"):
        si.set_item(i, on=True)
    rec = si.publish("first")
    assert rec["version"] == 1 and [i["id"] for i in rec["items"]] == ["E10", "P01", "N03", "N04", "E28"]
    assert rec["decisions"]["P04"] == {"on": False, "mark": None, "by": None}
    assert playbook.versions()[0]["items_on"] == 5 and playbook.published()["note"] == "first"
    text, v = playbook.prompt_text("english", "script")
    assert v == 1 and "## What winning reels do (playbook v1, learnt from 38 reels" in text
    assert "- Speak on the first frame. Target: first word by 0.5 s." in text
    assert "- First proof at: middle half 4 s to 10 s (median 6 s, 35 english reels)" in text
    assert "- Words a second: middle half 3.1 to 3.7 (median 3.4, 35 english reels)" in text
    assert "- Show a template. [list]" in text
    hin, _ = playbook.prompt_text("hinglish", "script")
    assert "Words a second" not in hin and "First proof at: middle half 4 s to 11 s (median 5 s, 38 reels)" in hin
    hooks, _ = playbook.prompt_text("english", "hooks")
    assert "Speak on the first frame" in hooks and "Show a template" not in hooks and "Words a second" not in hooks


def test_no_playbook_yet(book):
    text, v = playbook.prompt_text()
    assert v is None and "No playbook is published yet" in text
    assert playbook.checks([{"start": 0, "end": 3, "beat": "proof", "hinglish": "a b"}], 30.0) == []


def test_checks(book):
    si.refresh()
    for i in ("N03", "N04", "N06", "N11"):
        si.set_item(i, on=True)
    si.publish()
    lines = [{"start": 0.0, "end": 3.0, "beat": "", "hinglish": " ".join(["w"] * 10)},
             {"start": 12.0, "end": 15.0, "beat": "proof", "hinglish": " ".join(["w"] * 10)},
             {"start": 15.0, "end": 20.0, "beat": "turn", "hinglish": " ".join(["w"] * 10)},
             {"start": 28.5, "end": 30.0, "beat": "reveal", "hinglish": " ".join(["w"] * 10)}]
    got = {c["id"]: c for c in playbook.checks(lines, 30.0, "english")}
    assert got["playbook-N03"]["status"] == "warn" and "12.0 s" in got["playbook-N03"]["detail"]
    assert got["playbook-N04"]["status"] == "warn" and "1.33 words a second" in got["playbook-N04"]["detail"]
    assert got["playbook-N06"]["status"] == "warn" and got["playbook-N11"]["status"] == "warn"
    assert "Advice, not a rule" in got["playbook-N03"]["why"]
    assert "playbook-N04" not in {c["id"] for c in playbook.checks(lines, 30.0, "hinglish")}


# ------------------------------------------------------------------------------------------ the script and retention steps

def test_the_script_prompt_gets_the_playbook(book, monkeypatch):
    si.refresh()
    si.set_item("P01", on=True)
    si.publish()
    seen = []
    fake_ask(monkeypatch, {"title": "T", "logline": "L", "parts": []}, seen, validate=False)
    s = new_story()
    data = scriptgen.draft_script(stories.abs_path("input/talk.srt"), _bible(s.id), {"model_compose": "m"}, 1,
                                  stories.story_dir(s.id) / "llm")
    assert data["playbook_version"] == 1 and "Speak on the first frame" in seen[0][1]["playbook"]
    data = scriptgen.draft_script(stories.abs_path("input/talk.srt"), _bible(s.id), {"model_compose": "m"}, 1,
                                  stories.story_dir(s.id) / "llm", use_playbook=False)
    assert data["playbook_version"] is None and "No playbook for this version" in seen[1][1]["playbook"]


def _bible(story_id):
    p = stories.story_dir(story_id) / "bible.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"story": {"title": "T", "genre": "tech"}, "characters": [
        {"id": "a", "name": "A", "role": "lead", "look": "round"}]}))
    return p


def test_trial_needs_a_published_playbook_and_writes_both_sides(book, monkeypatch):
    s = new_story()
    with pytest.raises(ValueError, match="Publish"):
        si.start_trial(s.id)
    si.refresh()
    si.set_item("N03", on=True)
    si.publish()
    with pytest.raises(ValueError, match="bible"):
        si.start_trial(s.id)
    _bible(s.id)
    task = si.start_trial(s.id)
    part = {"part": 1, "title": "One", "hook": "h", "scenes": [{"id": "p1s1", "lines": [
        {"speaker": "narrator", "hinglish": "hook line here", "devanagari": "x", "beat": ""},
        {"speaker": "narrator", "hinglish": "proof line here now", "devanagari": "x", "beat": "proof"},
        {"speaker": "narrator", "hinglish": "the reveal", "devanagari": "x", "beat": "reveal"}]}]}
    calls = []

    def fake_draft(transcript, bible, cfg, parts, llm_dir, note=None, previous=None, language="hinglish",
                   use_playbook=True):
        calls.append((parts, use_playbook, language))
        return {"parts": [part], "playbook_version": 1 if use_playbook else None}
    monkeypatch.setattr(scriptgen, "draft_script", fake_draft)
    res = si.run_trial(tasks.read_raw(task.id), {"voice_wps": 2.65}, lambda s: None)
    assert res == {"kind": "playbook", "id": task.id} and sorted(calls) == [(1, False, "hinglish"), (1, True, "hinglish")]
    t = si.trial(task.id)
    assert t["playbook_version"] == 1 and t["with_playbook"]["playbook_checks"][0]["id"] == "playbook-N03"
    assert si.trials()[0]["id"] == task.id


def test_retention_shows_playbook_advice(book, monkeypatch):
    from test_studio_retention import fake_ask as retention_ask, label, script
    si.refresh()
    si.set_item("N06", on=True)
    si.publish()
    s = new_story()
    (stories.story_dir(s.id) / "script.json").write_text(json.dumps(script()))
    retention_ask(monkeypatch, label())
    story_retention.run_retention(stories.load_raw(s.id), {"model_default": "m"}, None, None, lambda t: None)
    saved = json.loads((stories.story_dir(s.id) / "retention.json").read_text())
    ids = [c["id"] for c in saved["parts"][0]["checks"]]
    assert "playbook-N06" in ids and saved["playbook_version"] == 1


# ------------------------------------------------------------------------------------------ routes

def test_routes(book, monkeypatch):
    client = TestClient(server.app)
    r = client.post("/api/script-improvements/refresh")
    assert r.status_code == 200 and r.json()["counts"]["unmarked"] == 8 and r.json()["source"]["reels"] == 38
    r = client.patch("/api/script-improvements/items/P01", json={"on": True, "mark": "fits"})
    assert r.status_code == 200 and r.json()["counts"]["on"] == 1 and r.json()["counts"]["fits"] == 1
    assert client.patch("/api/script-improvements/items/P01", json={"mark": "maybe"}).status_code == 422
    r = client.post("/api/script-improvements/publish", json={"note": "v1"})
    assert r.status_code == 200 and r.json()["current"] == 1 and r.json()["versions"][0]["items_on"] == 1
    r = client.get("/api/script-improvements/versions/1")
    assert r.status_code == 200 and r.json()["items"][0]["id"] == "P01"
    assert client.get("/api/script-improvements/versions/9").status_code == 404
    r = client.post("/api/script-improvements/marks")
    assert r.status_code == 200 and r.json()["action"] == "playbook_marks"
    assert client.get("/api/script-improvements").json()["running"]["action"] == "playbook_marks"
    assert client.get("/api/script-improvements/trials/nope").status_code == 404
