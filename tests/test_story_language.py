"""A story's language: chosen at creation, changed later (marking the script and what follows out of date), passed to
the script writer, and used for the narrator default and voice descriptions (no network)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen.studio import server, stories, story_audio, story_steps


def test_created_with_a_language(env):  # noqa: F811
    s = new_story(language="english")
    assert s.language == "english" and stories.load_raw(s.id)["language"] == "english"
    assert new_story().language == "hinglish"
    assert {x.id: x.language for x in stories.list_stories()}[s.id] == "english"


def test_changing_the_language(env):  # noqa: F811
    s = new_story()
    assert stories.set_language(s.id, "hindi").language == "hindi"
    raw = stories.load_raw(s.id)
    assert raw["steps"]["script"]["status"] == "not_started"        # nothing written yet: nothing goes stale
    for name in ("bible", "script", "hooks", "cast"):
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    stories.set_language(s.id, "english")
    raw = stories.load_raw(s.id)
    assert raw["steps"]["script"]["status"] == "stale" and raw["steps"]["hooks"]["status"] == "stale"
    assert raw["steps"]["bible"]["status"] == "approved" and raw["steps"]["cast"]["status"] == "approved"
    raw["steps"]["voices"]["status"] = "running"
    stories.save_raw(raw)
    with pytest.raises(stories.Conflict):
        stories.set_language(s.id, "hinglish")


def test_route(env):  # noqa: F811
    s = new_story()
    client = TestClient(server.app)
    r = client.put(f"/api/stories/{s.id}/language", json={"language": "english"})
    assert r.status_code == 200 and r.json()["language"] == "english"
    assert client.put(f"/api/stories/{s.id}/language", json={"language": "french"}).status_code == 422
    r = client.post("/api/stories", json={"title": "X", "look": "dark_storybook", "parts": 1, "language": "hindi",
                                          "source": {"kind": "transcript", "transcript": "input/talk.srt"}})
    assert r.status_code == 200 and r.json()["language"] == "hindi"


def test_the_script_step_gets_the_language(env, monkeypatch):  # noqa: F811
    s = new_story(language="english")
    seen = {}

    def make(transcript, bible, story, cfg, parts, note=None, previous=None, language="hinglish"):
        seen["script"] = language

    def hooks(story, bible, cfg, note=None, previous=None, language=None):
        seen["hooks"] = language
    monkeypatch.setattr(story_steps, "make_script", make)
    monkeypatch.setattr(story_steps, "punch_up", hooks)
    raw = stories.load_raw(s.id)
    story_steps._run_script(raw, {}, None)
    story_steps._run_hooks(raw, {}, None)
    assert seen == {"script": "english", "hooks": "english"}


def test_narrator_default_and_voice_notes(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(story_audio, "_library_voices", lambda: [])
    cfg = {"narrator_voice_id": "bunty", "narrator_voice_by_language": {"english": "eng-voice"}}
    assert story_audio._narrator_ref({}, cfg, "english").voice_id == "eng-voice"
    assert story_audio._narrator_ref({}, cfg, "hindi").voice_id == "bunty"
    assert "Indian English" in story_audio._describe({"name": "Arjun"}, "arjun", "english")
    assert "Hinglish" in story_audio._describe({"name": "Arjun"}, "arjun")
