"""Edits that change a story's record do it on the record as it is now (stories.update_raw), so a change saved by
someone else meanwhile is never overwritten (finishing change A1 of the 27 Nov step-runner plan)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from reelgen.studio import library, stories, story_hooks, story_outline, story_room, story_steps, story_views


def _story(work: Path, **extra) -> None:
    steps = {n: {"status": "approved", "task_id": None, "error": None, "note": None, "updated_at": None,
                 "approved_at": None} for n in stories.STEPS}
    design = work / "s-design"
    stories.write_json(design / "bible.json", {"story": {"title": "From the bible"},
                                               "characters": [{"id": "a", "name": "A", "look": "x"}]})
    stories.write_json(work / "s" / "story.json", {
        "id": "s", "title": "T", "look": "dark_storybook", "parts": 1, "origin": "studio", "length_s": 30,
        "length_auto": False, "bible": str(design / "bible.json"), "created_at": "x", "updated_at": "x",
        "source": {"kind": "brief", "transcript": None, "brief": "x"}, "steps": steps, **extra})


@pytest.fixture()
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    w = tmp_path / "work"
    w.mkdir()
    monkeypatch.setattr(stories, "WORK", w)
    monkeypatch.setattr(library, "LIB", tmp_path / "library")
    _story(w)
    return w


def _raw() -> dict:
    return json.loads((stories.WORK / "s" / "story.json").read_text())


def _someone_else() -> None:
    stories.update_raw("s", lambda r: r.__setitem__("telling", "saved meanwhile"))


def test_a_length_in_a_note_keeps_newer_changes(work):
    old = stories.load_raw("s")           # what the worker loaded when the step started
    _someone_else()
    fresh = story_steps._apply_note_length(old, "script", "make it 60 seconds")
    raw = _raw()
    assert raw["telling"] == "saved meanwhile" and raw["length_s"] == 60 and fresh["length_s"] == 60
    assert raw["steps"]["voices"]["status"] == "stale" and raw["steps"]["script"]["status"] == "approved"
    assert story_steps._apply_note_length(fresh, "script", "no length here") is fresh


def test_naming_a_story_keeps_newer_changes(work):
    stories.update_raw("s", lambda r: r.__setitem__("title", ""))
    old = stories.load_raw("s")
    _someone_else()
    story_steps._name_story(old)
    assert _raw()["title"] == "From the bible" and _raw()["telling"] == "saved meanwhile"
    stories.update_raw("s", lambda r: r.__setitem__("title", "Named by hand"))
    story_steps._name_story(old)                 # named meanwhile: kept
    assert _raw()["title"] == "Named by hand"


def test_new_hooks_mark_later_steps_on_the_newest_record(work, monkeypatch):
    monkeypatch.setattr(story_hooks, "write_hooks", lambda *a, **k: _someone_else())
    monkeypatch.setattr(story_hooks, "load_config", lambda: {})
    monkeypatch.setattr(stories, "story_cfg", lambda cfg, raw: {})
    old = stories.load_raw("s")
    check = lambda hooks: None   # noqa: E731
    check.advice = []
    monkeypatch.setattr(story_hooks, "hooks_check", lambda *a, **k: check)
    story_hooks._reapply(old, {"parts": []}, {"parts": []}, work / "s")
    raw = _raw()
    assert raw["telling"] == "saved meanwhile"
    assert raw["steps"]["cast"]["status"] == "stale" and raw["steps"]["hooks"]["status"] == "approved"


def test_choosing_a_take_keeps_newer_changes(work, monkeypatch):
    stories.update_raw("s", lambda r: r.__setitem__("writer", "room"))
    monkeypatch.setattr(story_room.common, "read", lambda story, name: {"takes": [{}, {}], "chosen": 0})
    monkeypatch.setattr(story_room.room_takes, "choose", lambda *a: _someone_else())
    monkeypatch.setattr(story_room, "room_view", lambda story_id: "view")
    assert story_room.choose_take("s", SimpleNamespace(chosen=1, edited=None)) == "view"
    raw = _raw()
    assert raw["telling"] == "saved meanwhile" and raw["steps"]["bible"]["status"] == "stale"
    assert raw["steps"]["outline"]["status"] == "approved"


def test_choosing_an_outline_keeps_newer_changes(work, monkeypatch):
    angle = {k: "x" for k in story_outline.ANGLE_FIELDS} | {"turns": ["a", "b"]}
    stories.write_json(work / "s" / story_outline.FILE, {"angles": [angle] * 3, "chosen": 0, "recommended": 0})
    real = stories.write_json

    def write(path, data):
        real(path, data)
        if Path(path).name == story_outline.FILE:
            _someone_else()
    monkeypatch.setattr(stories, "write_json", write)
    story_outline.choose("s", SimpleNamespace(chosen=2, edited=None))
    raw = _raw()
    assert raw["telling"] == "saved meanwhile" and raw["steps"]["script"]["status"] == "stale"
    assert raw["steps"]["bible"]["status"] == "approved"


def test_swapping_a_character_keeps_newer_changes(work, monkeypatch):
    lib = library.LIB / "cast" / "lib1"
    stories.write_json(lib / "spec.json", {"name": "B", "look": "y"})
    monkeypatch.setattr(library, "get_item", lambda kind, iid: SimpleNamespace(look="dark_storybook", name="B"))
    monkeypatch.setattr(story_views, "_bible_view", lambda bible, folder: "view")
    real = stories.write_json

    def write(path, data):
        real(path, data)
        if Path(path).name == "bible.json":
            _someone_else()
    monkeypatch.setattr(stories, "write_json", write)
    assert story_views.swap_character("s", "a", "lib1") == "view"
    raw = _raw()
    assert raw["telling"] == "saved meanwhile" and raw["steps"]["hooks"]["status"] == "stale"
    assert raw["steps"]["cast"]["status"] == "approved"
