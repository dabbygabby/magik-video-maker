"""Phase 5, piece 1: a story's reel marked posted from its story page links or creates the scoreboard post
(docs/kallaway-methods.md). Archived stories (library/archive/stories/) count as stories too."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from reelgen.scoreboard import board, store
from reelgen.studio import server


def _story(root, sid, title, channel="theredriverr", archived=False, template=None):
    base = root / ("library/archive/stories" if archived else "work") / sid
    base.mkdir(parents=True, exist_ok=True)
    (base / "story.json").write_text(json.dumps({"title": title, "channel": channel}))
    if template:
        (base / "script.json").write_text(json.dumps({"parts": [{}], "room": {"template": template}}))


@pytest.fixture()
def root(tmp_path, monkeypatch):
    r = tmp_path / "root"
    (r / "library" / "channels").mkdir(parents=True)
    for cid, name in (("theredriverr", "The Red Riverr"), ("speakez", "SpeakEZ")):
        (r / "library" / "channels" / f"{cid}.json").write_text(json.dumps({"id": cid, "name": name}))
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(r))
    return r


@pytest.fixture()
def client(root):
    return TestClient(server.app)


def test_archived_stories_are_stories(root):
    _story(root, "do-maa", "Do Maa", template="yt-ubuSQhgGz-E")
    _story(root, "chalawa", "Chalawa", archived=True)
    _story(root, "do-maa", "Old copy", archived=True)          # work/ wins over the archive
    assert store.story("chalawa")["archived"] is True
    assert store.story("do-maa") == {**store.story("do-maa"), "title": "Do Maa", "archived": False,
                                     "template": "yt-ubuSQhgGz-E"}
    assert {s["id"]: s["archived"] for s in store.stories("theredriverr")} == {"do-maa": False, "chalawa": True}
    assert store.story("../etc") is None and store.story("nope") is None


def test_board_shows_an_archived_story(root):
    _story(root, "chalawa", "Chalawa", archived=True)
    store.create_post("theredriverr", {"title": "Chalawa", "story": "chalawa"})
    row = board.board("theredriverr")["posts"][0]
    assert row["story"] == {"id": "chalawa", "title": "Chalawa"}


def test_mark_posted_creates_then_updates(root):
    _story(root, "do-maa", "Do Maa")
    p = store.mark_posted("do-maa", youtube="https://youtube.com/shorts/B7Vpv_hPfok", posted_at="2026-11-29")
    assert (p["channel"], p["id"], p["story"], p["posted_at"]) == ("theredriverr", "do-maa", "do-maa", "2026-11-29")
    assert p["youtube"]["id"] == "B7Vpv_hPfok"
    p = store.mark_posted("do-maa", instagram_url="https://www.instagram.com/reel/DfAbc123/?igsh=x")
    assert p["id"] == "do-maa" and p["instagram"]["code"] == "DfAbc123" and p["youtube"]["id"] == "B7Vpv_hPfok"
    assert len(store.posts("theredriverr")) == 1
    assert len(p["posted_at"]) == 10                           # today, when no date is given


def test_mark_posted_links_the_post_with_the_same_link(root):
    _story(root, "jawab", "Jawab Mat Dena", archived=True)
    store.create_post("theredriverr", {"title": "Jawab mat dena (from YouTube)", "youtube": {"id": "LlFHvTkC-vg"}})
    p = store.mark_posted("jawab", youtube="LlFHvTkC-vg", posted_at="2026-11-26")
    assert p["id"] == "jawab-mat-dena-from-youtube" and p["story"] == "jawab"
    assert p["title"] == "Jawab mat dena (from YouTube)"       # the post keeps its own title


def test_mark_posted_picks_a_chosen_post_and_refuses_clashes(root):
    _story(root, "a", "Alpha")
    _story(root, "b", "Beta")
    store.create_post("theredriverr", {"title": "Alpha reel"})
    store.mark_posted("b", youtube="B7Vpv_hPfok")
    p = store.mark_posted("a", post="alpha-reel", instagram_url="https://www.instagram.com/reel/DfAbc123/")
    assert p["story"] == "a"
    with pytest.raises(ValueError, match="already linked to the story"):
        store.mark_posted("a", post="beta")
    with pytest.raises(ValueError, match="already on the post"):
        store.mark_posted("a", youtube="B7Vpv_hPfok")
    with pytest.raises(KeyError):
        store.mark_posted("a", post="nope")


def test_mark_posted_needs_a_channel_a_link_and_a_date(root):
    _story(root, "x", "X", channel=None)
    with pytest.raises(ValueError, match="channel"):
        store.mark_posted("x", youtube="B7Vpv_hPfok")
    assert store.mark_posted("x", channel="speakez", youtube="B7Vpv_hPfok")["channel"] == "speakez"
    _story(root, "y", "Y")
    with pytest.raises(ValueError, match="Paste the Instagram or YouTube link"):
        store.mark_posted("y")
    with pytest.raises(ValueError, match="Instagram reel link"):
        store.mark_posted("y", instagram_url="https://example.com/x")
    with pytest.raises(ValueError, match="date"):
        store.mark_posted("y", youtube="LlFHvTkC-vg", posted_at="30/11/2026")


def test_candidates_put_the_closest_title_first(root):
    _story(root, "nani-ne-mera-naam-liya", "Nani ne mera naam liya", archived=True)
    _story(root, "other", "Other")
    store.create_post("theredriverr", {"title": "Chalawa"})
    store.create_post("theredriverr", {"title": "Nani ne mera naam liya"})
    store.create_post("theredriverr", {"title": "Taken", "story": "other"})
    rows = store.link_candidates("nani-ne-mera-naam-liya", "theredriverr")
    assert [r["id"] for r in rows] == ["nani-ne-mera-naam-liya", "chalawa"]
    assert rows[0]["score"] == 1.0


def test_api(client, root):
    _story(root, "do-maa", "Do Maa")
    assert client.get("/api/scoreboard/story/nope").status_code == 404
    v = client.get("/api/scoreboard/story/do-maa").json()
    assert v["story"]["id"] == "do-maa" and v["posts"] == [] and {c["id"] for c in v["channels"]} == {"theredriverr", "speakez"}
    r = client.post("/api/scoreboard/story/do-maa/posted", json={"youtube": "B7Vpv_hPfok", "posted_at": "2026-11-29"})
    assert r.status_code == 200 and r.json()["posts"][0]["youtube"]["id"] == "B7Vpv_hPfok"
    r = client.post("/api/scoreboard/story/do-maa/posted", json={"instagram_url": "nope"})
    assert r.status_code == 400 and "Instagram" in r.json()["detail"]
    # unlinking goes through the post itself
    assert client.put("/api/scoreboard/theredriverr/posts/do-maa", json={"story": None}).json()["story"] is None
