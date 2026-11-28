"""Channels: validation, files, genre in the rulebook's kinds, stories on a channel, the API (no network)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import channels, rulebook
from reelgen.studio import server, stories, story_audio


@pytest.fixture()
def chans(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(channels, "_known_voice", lambda v: v in ("minku", "other"))
    return env


def mk(**kw):
    return {"id": "theredriverr", "name": "The Red Riverr", "genre": "horror", **kw}


def test_validate_defaults_and_errors(chans):
    c = channels.validate(mk())
    assert c["language"] == "hinglish" and c["defaults"]["parts"] == 1 and c["defaults"]["production"] == "animation"
    assert c["endings"] == {"instagram": "follow", "youtube": "follow"} and c["finder"]["weekly_cap"] == 10
    assert c["accounts"] == {"instagram": "", "youtube": ""} and c["topics"] == []
    for bad in (mk(id="X"), mk(id="a"), mk(name=""), mk(language="french"), mk(genre="Bad Genre"),
                mk(defaults={"production": "talking_head"}), mk(defaults={"parts": 2}), mk(defaults={"length_s": 5}),
                mk(defaults={"look": "nope"}), mk(defaults={"narrator": "nobody"}), mk(defaults={"writer": "x"}),
                mk(endings={"instagram": "buy"}), mk(finder={"weekly_cap": 99}), mk(topics=["x"] * 13),
                mk(audience="x" * 401), mk(defaults={"format": "poem"})):
        with pytest.raises(ValueError):
            channels.validate(bad)
    ok = channels.validate(mk(defaults={"look": "dark_storybook", "narrator": "minku", "length_s": 60}))
    assert ok["defaults"]["narrator"] == "minku"


def test_crud(chans):
    assert channels.list_channels() == []
    a = channels.create_channel(mk())
    channels.create_channel({"id": "speakez", "name": "SpeakEZ", "genre": "tech", "language": "english"})
    assert [c["id"] for c in channels.list_channels()] == ["speakez", "theredriverr"]   # by name
    with pytest.raises(ValueError):
        channels.create_channel(mk())
    u = channels.update_channel("theredriverr", {**mk(), "id": "ignored", "name": "Red"})
    assert u["id"] == "theredriverr" and u["name"] == "Red" and u["created_at"] == a["created_at"]
    with pytest.raises(KeyError):
        channels.get_channel("missing")
    channels.delete_channel("speakez")
    with pytest.raises(KeyError):
        channels.delete_channel("speakez")


def test_genre_in_rulebook(chans):
    assert rulebook.genres() == rulebook.GENRES
    channels.create_channel(mk(id="cooking", name="Cook", genre="food"))
    assert "food" in rulebook.genres() and "food" in rulebook.vocab()["genre"]
    assert rulebook.genres().count("horror") == 1
    k = rulebook.kind_of("story", "animation", "hinglish")
    assert k["genre"] is None and rulebook.kind_of("story", None, None, "horror")["genre"] == "horror"
    horror = {"kinds": {"genre": ["horror"]}}
    assert rulebook.applies(horror, rulebook.kind_of(None, None, None, "horror"))
    assert not rulebook.applies(horror, k) and not rulebook.applies(horror, rulebook.kind_of(None, None, None, "tech"))
    free = {"kinds": {"language": ["hinglish"]}}
    assert rulebook.applies(free, k) and rulebook.applies({}, k)
    assert rulebook.specificity(horror) == 1
    rulebook.validate(rulebook.draft())


def test_story_on_channel(chans, monkeypatch):
    channels.create_channel(mk(defaults={"narrator": "minku"}))
    s = new_story(channel="theredriverr")
    raw = stories.load_raw(s.id)
    assert raw["channel"] == "theredriverr" and stories.reel_kind(raw)["genre"] == "horror"
    assert story_audio._vstate(s.id)["narrator"] == "minku"
    assert s.channel == "theredriverr" and s.genre == "horror"
    assert stories.list_stories()[0].genre == "horror"
    with pytest.raises(ValueError):
        new_story(channel="nope")
    plain = new_story(title="Plain")
    assert plain.channel is None and plain.genre is None
    with pytest.raises(ValueError):
        channels.delete_channel("theredriverr")
    assert channels.stories_using("theredriverr") == [s.id]


def test_set_channel(chans):
    channels.create_channel(mk(defaults={"narrator": "minku"}))
    s = new_story()
    raw = stories.load_raw(s.id)
    for name in ("bible", "script", "hooks"):
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    assert stories.set_channel(s.id, None).channel is None
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "approved"      # unchanged: no-op
    out = stories.set_channel(s.id, "theredriverr")
    assert out.channel == "theredriverr" and out.genre == "horror"
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "stale"
    assert story_audio._vstate(s.id)["narrator"] == "minku"
    with pytest.raises(ValueError):
        stories.set_channel(s.id, "nope")
    assert stories.set_channel(s.id, None).channel is None
    assert "channel" not in stories.load_raw(s.id)


def test_api(chans):
    c = TestClient(server.app)
    assert c.get("/api/channels").json() == []
    r = c.post("/api/channels", json={"id": "theredriverr", "name": "The Red Riverr", "genre": "horror"})
    assert r.status_code == 200 and r.json()["stories"] == [] and r.json()["defaults"]["parts"] == 1
    assert c.post("/api/channels", json={"id": "theredriverr", "name": "x"}).status_code == 400
    assert c.get("/api/channels/options").json()["genres"][0] == "horror"
    assert c.get("/api/channels/theredriverr").json()["name"] == "The Red Riverr"
    assert c.get("/api/channels/nope").status_code == 404
    r = c.put("/api/channels/theredriverr", json={"name": "Red", "genre": "mystery", "language": "hindi"})
    assert r.json()["name"] == "Red" and r.json()["language"] == "hindi"
    s = new_story(channel="theredriverr")
    assert c.get("/api/channels/theredriverr").json()["stories"] == [s.id]
    assert c.delete("/api/channels/theredriverr").status_code == 400
    assert c.put(f"/api/stories/{s.id}/channel", json={"channel": None}).json()["channel"] is None
    assert c.delete("/api/channels/theredriverr").json() == {"ok": True}


def test_a_channels_story_numbers_reach_its_new_stories(chans):
    nums = {"opening_seconds": 20, "opening_picture_max": 3.5}
    channels.create_channel(mk(defaults={"narrator": "minku", "settings": nums}))
    assert channels.get_channel("theredriverr")["defaults"]["settings"] == nums
    s = new_story(channel="theredriverr")
    assert stories.load_raw(s.id)["settings"] == nums
    # the studio's form sends no numbers: saving it keeps them
    u = channels.update_channel("theredriverr", mk(defaults={"narrator": "minku"}))
    assert u["defaults"]["settings"] == nums
    u = channels.update_channel("theredriverr", mk(defaults={"narrator": "minku", "settings": None}))   # as the API sends
    assert u["defaults"]["settings"] == nums
    assert channels.update_channel("theredriverr", mk(defaults={"settings": {}}))["defaults"]["settings"] == {}
    with pytest.raises(ValueError):
        channels.validate(mk(defaults={"settings": {"opening_seconds": "soon"}}), "x")
    assert "settings" not in stories.load_raw(new_story(title="Plain").id)
