"""A story's length: the numbers that follow it, R6 scaled, create / change / old stories, redo notes (no network)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import story_length as sl
from reelgen.studio import server, stories, story_steps, tasks

BASE = {"part_seconds": 40, "script_words_min": 60, "script_words_max": 76, "part_words_max": 100,
        "script_scenes_min": 3, "script_scenes_max": 5}


def test_scale_60():
    c = sl.scale(BASE, 60)
    assert (c["script_words_min"], c["script_words_max"], c["part_words_max"]) == (90, 114, 150)
    assert (c["script_scenes_min"], c["script_scenes_max"]) == (5, 8)
    assert (c["part_seconds"], c["length_s"], c["base_part_seconds"]) == (60, 60, 40)
    assert sl.scale(c, 60) == c                                   # scaling again changes nothing
    s = sl.scale(BASE, 30)
    assert (s["script_words_min"], s["script_scenes_min"], s["script_scenes_max"]) == (45, 2, 4)
    assert sl.scale(BASE, 40)["script_words_max"] == 76


def test_scale_retention_r6():
    rules = {"rules": [{"id": "R6", "kind": "length_range", "params": {"min_s": 30, "max_s": 36}},
                       {"id": "R1", "kind": "other", "params": {"max_s": 5}}]}
    out = sl.scale_retention(rules, sl.scale(BASE, 60))
    assert out["rules"][0]["params"] == {"min_s": 45, "max_s": 54} and out["rules"][1]["params"] == {"max_s": 5}
    same = {"rules": [{"id": "R6", "kind": "length_range", "params": {"min_s": 30, "max_s": 36}}]}
    assert sl.scale_retention(same, {}) == same                    # no length: untouched


@pytest.mark.parametrize("note,want", [
    ("a longer scene like something in the 60 second range", 60), ("make it 60s", 60), ("60 sec please", 60),
    ("1 minute", 60), ("about 1.5 min", 90), ("90 seconds range", 90), ("ek minute ka", 60), ("47 seconds", 45),
    ("make it 5 minutes", 180),
    ("use 2 characters", None), ("fix line 58", None), ("5 scenes would be better", None), ("hook in 3 seconds", None),
    ("proof in the first 20 seconds", None), ("2.5 words a second", None), ("", None), (None, None)])
def test_length_from_note(note, want):
    assert sl.length_from_note(note) == want


def test_create_and_old_stories(env):  # noqa: F811
    auto = new_story()                                   # no length: Claude decides (decision 0023)
    assert auto.length_s is None and auto.length_chosen is None
    s = new_story(title="Long", length_s=60)
    assert s.length_s == 60 and stories.list_stories()[0].length_s in (None, 60)
    raw = stories.load_raw(s.id)
    del raw["length_s"]
    stories.save_raw(raw)
    assert stories.get_story(s.id).length_s == stories.story_length(raw)     # the rulebook's part_seconds
    r = TestClient(server.app).post("/api/stories", json={"title": "X", "look": "dark_storybook", "parts": 1, "length_s": 5,
                                                           "source": {"kind": "transcript", "transcript": "input/talk.srt"}})
    assert r.status_code == 422


def test_changing_the_length(env):  # noqa: F811
    s = new_story()
    raw = stories.load_raw(s.id)
    for name in ("bible", "script", "hooks", "cast"):
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    stories.set_length(s.id, None)                                   # unchanged (Claude decides): nothing goes stale
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "approved"
    assert stories.set_length(s.id, 60).length_s == 60
    raw = stories.load_raw(s.id)
    assert raw["steps"]["script"]["status"] == "stale" and raw["steps"]["hooks"]["status"] == "stale"
    assert raw["steps"]["bible"]["status"] == "approved" and raw["steps"]["cast"]["status"] == "approved"
    raw["steps"]["voices"]["status"] = "running"
    stories.save_raw(raw)
    r = TestClient(server.app).put(f"/api/stories/{s.id}/length", json={"length_s": 90})
    assert r.status_code == 409
    assert TestClient(server.app).put(f"/api/stories/{s.id}/length", json={"length_s": 5}).status_code == 422


def test_claude_decides_the_length_until_the_creator_sets_one(env):  # noqa: F811
    s = new_story()
    raw = stories.load_raw(s.id)
    cfg = stories.story_cfg({"part_seconds": 40, "script_words_min": 60, "script_words_max": 76}, raw)
    assert cfg["length_auto"] and "length_s" not in cfg and cfg["script_words_min"] == 60   # before the script
    stories.write_json(stories.story_dir(s.id) / "script.json", {"parts": [{"part": 1, "seconds": 80}]})
    assert stories.get_story(s.id).length_chosen == 80 and stories.get_story(s.id).length_s is None
    cfg = stories.story_cfg({"part_seconds": 40, "script_words_min": 60, "script_words_max": 76}, raw)
    assert cfg["length_auto"] and cfg["length_s"] == 80 and cfg["script_words_min"] == 120
    assert stories.set_length(s.id, 45).length_s == 45
    raw = stories.load_raw(s.id)
    assert raw["length_auto"] is False and not stories.story_cfg({"part_seconds": 40}, raw).get("length_auto")
    assert stories.set_length(s.id, None).length_s is None and stories.load_raw(s.id)["length_auto"] is True
    assert TestClient(server.app).put(f"/api/stories/{s.id}/length", json={"length_s": None}).status_code == 200


def test_story_cfg_follows_the_length(env):  # noqa: F811
    s = new_story(length_s=60)
    cfg = stories.story_cfg({"part_seconds": 40}, stories.load_raw(s.id))
    assert cfg["length_s"] == 60 and cfg["part_seconds"] == 60 and cfg["base_part_seconds"] == 40


def test_a_redo_note_sets_the_length(env, monkeypatch):  # noqa: F811
    s = new_story()
    raw = stories.load_raw(s.id)
    for name in ("bible", "hooks"):
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    seen = {}
    monkeypatch.setitem(story_steps.RUNNERS, "story_script", lambda raw, cfg, note: seen.update(cfg=cfg))
    stories.run_step(s.id, "script", "a longer scene, in the 60 second range")
    tid = stories.load_raw(s.id)["steps"]["script"]["task_id"]
    story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m", "part_seconds": 40}, lambda x: None)
    assert seen["cfg"]["length_s"] == 60
    raw = stories.load_raw(s.id)
    assert raw["length_s"] == 60 and raw["steps"]["script"]["status"] == "review"
    assert raw["steps"]["hooks"]["status"] == "stale"
