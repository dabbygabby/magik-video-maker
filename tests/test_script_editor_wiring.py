"""The script step runs every script through the story editor and writes a brief's story from its chosen outline
(decision 0022, script quality pass; no network, no Claude)."""
from __future__ import annotations

import json

from reelgen import scriptgen, story_editor


def test_make_script_goes_through_the_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(scriptgen, "WORK", tmp_path)
    bible = tmp_path / "bible.json"
    bible.write_text(json.dumps({"story": {"title": "T", "genre": "g", "mood": "m"},
                                 "characters": [{"id": "a", "name": "A", "role": "r", "look": "x"}]}))
    src = tmp_path / "src.json"
    src.write_text(json.dumps({"segments": [{"start": 0, "duration": 5, "text": "a brief story"}]}))
    calls = []

    def draft(transcript, bible_path, cfg, parts, llm_dir, note=None, previous=None, language="hinglish"):
        calls.append((note, previous))
        return {"title": "T", "logline": "L", "parts": [{"part": 1, "title": "P", "hook": "h", "cliffhanger": "c", "scenes": []}]}
    monkeypatch.setattr(scriptgen, "draft_script", draft)

    def checked(write, ctx, cfg, llm_dir, rounds=2):
        assert ctx["title"] == "T" and ctx["source"] == "a brief story" and ctx["length"] == 60 and rounds == 2
        first = write(None, None)
        again = write("1. fix the contradiction", first)
        again["editor"] = {"passed": True, "rounds": 2, "verdict": {}, "history": []}
        return again
    monkeypatch.setattr(story_editor, "write_checked", checked)
    out = scriptgen.make_script(src, bible, "s", {"length_s": 60}, 1, note="make it longer")
    data = json.loads(out.read_text())
    assert data["editor"]["passed"] and calls[0] == ("make it longer", None)
    assert calls[1][0] == "make it longer\n\n1. fix the contradiction" and calls[1][1]["parts"]
    calls.clear()
    scriptgen.make_script(src, bible, "s", {"story_editor": False}, 1)
    assert calls == [(None, None)]                     # the editor can be switched off


def test_the_script_step_writes_from_the_chosen_outline(monkeypatch, tmp_path):
    from reelgen.studio import stories, story_outline, story_steps
    seen = {}
    monkeypatch.setattr(story_outline, "outline_text", lambda sid: "Kabir builds an attendance app in one night.")
    monkeypatch.setattr(stories, "story_dir", lambda sid: tmp_path)
    monkeypatch.setattr(story_steps, "_remove", lambda *a, **k: None)
    monkeypatch.setattr(story_steps, "_bible_path", lambda raw: tmp_path / "bible.json")
    monkeypatch.setattr(story_steps, "_rel", lambda p: p)
    monkeypatch.setattr(story_steps, "make_script", lambda source, *a, **k: seen.update(source=source))
    story_steps._run_script({"id": "s", "parts": 1, "source": {"kind": "brief", "transcript": "x.json"}}, {}, None)
    assert seen["source"] == tmp_path / "outline_source.json"
    assert "attendance app" in json.loads(seen["source"].read_text())["segments"][0]["text"]
