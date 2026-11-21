"""A story's kind of reel: chosen at creation, changed later (marking the script and what follows out of date),
suggested from the source, and handed to the steps (no network)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen.llm import LLM
from reelgen.studio import server, stories, story_steps, tasks


def test_created_with_a_format(env):  # noqa: F811
    s = new_story(format="list")
    assert (s.format, s.production) == ("list", "animation")
    assert stories.load_raw(s.id)["kind"] == {"format": "list", "production": "animation"}
    assert {x.id: x.format for x in stories.list_stories()}[s.id] == "list"
    d = new_story(title="Other")
    assert (d.format, d.production) == ("story", "animation")


def test_other_productions_are_refused(env):  # noqa: F811
    client = TestClient(server.app)
    r = client.post("/api/stories", json={"title": "X", "look": "dark_storybook", "parts": 1, "production": "talking_head",
                                          "source": {"kind": "transcript", "transcript": "input/talk.srt"}})
    assert r.status_code == 400
    s = new_story()
    assert client.put(f"/api/stories/{s.id}/kind", json={"format": "list", "production": "mixed"}).status_code == 400


def test_changing_the_kind(env):  # noqa: F811
    s = new_story()
    assert stories.set_kind(s.id, "list", "animation").format == "list"
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "not_started"
    raw = stories.load_raw(s.id)
    for name in ("bible", "script", "hooks", "cast"):
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    stories.set_kind(s.id, "list", "animation")                      # unchanged: nothing goes stale
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "approved"
    stories.set_kind(s.id, "explainer", "animation")
    raw = stories.load_raw(s.id)
    assert raw["steps"]["script"]["status"] == "stale" and raw["steps"]["hooks"]["status"] == "stale"
    assert raw["steps"]["bible"]["status"] == "approved" and raw["steps"]["cast"]["status"] == "approved"
    raw["steps"]["voices"]["status"] = "running"
    stories.save_raw(raw)
    with pytest.raises(stories.Conflict):
        stories.set_kind(s.id, "news", "animation")
    r = TestClient(server.app).put(f"/api/stories/{s.id}/kind", json={"format": "news", "production": "animation"})
    assert r.status_code == 409


def test_old_story_without_a_kind(env):  # noqa: F811
    s = new_story()
    raw = stories.load_raw(s.id)
    del raw["kind"]
    stories.save_raw(raw)
    got = stories.get_story(s.id)
    assert (got.format, got.production) == ("story", "animation")


def test_suggest_kind(env, monkeypatch):  # noqa: F811
    seen = {}

    def ask(self, name, variables, **kw):
        seen.update(name=name, variables=variables, schema=kw["schema"])
        return {"format": "list", "length_s": 30, "why": "It is a set of tips."}
    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(server, "load_config", lambda: {"model_default": "m"})
    client = TestClient(server.app)
    r = client.post("/api/stories/suggest-kind", json={"source": {"kind": "brief", "brief": "Five tips for saving money."}})
    assert r.status_code == 200 and r.json() == {"format": "list", "length_s": 30, "why": "It is a set of tips."}
    assert seen["name"] == "studio_kind_suggest" and "Five tips" in seen["variables"]["source"]
    assert "story" in seen["schema"]["properties"]["format"]["enum"]
    r = client.post("/api/stories/suggest-kind", json={"source": {"kind": "transcript", "transcript": "input/talk.srt"}})
    assert r.status_code == 200 and "Hello there friend" in seen["variables"]["source"]
    assert client.post("/api/stories/suggest-kind", json={"source": {"kind": "brief", "brief": "   "}}).status_code == 400


def test_steps_get_the_kind(env, monkeypatch):  # noqa: F811
    s = new_story(format="explainer")
    seen = {}
    raw = stories.load_raw(s.id)
    raw["steps"]["bible"]["status"] = "approved"
    stories.save_raw(raw)
    monkeypatch.setitem(story_steps.RUNNERS, "story_script", lambda raw, cfg, note: seen.update(kind=cfg["reel_kind"]))
    stories.run_step(s.id, "script", None)
    tid = stories.load_raw(s.id)["steps"]["script"]["task_id"]
    story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m"}, lambda x: None)
    assert seen["kind"] == stories.reel_kind(stories.load_raw(s.id))
    assert seen["kind"]["format"] == "explainer" and seen["kind"]["production"] == "animation"
