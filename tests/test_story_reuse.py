"""A story that starts from an earlier story's cast and sets (decision 0025): New story checks, the takes, the
bible step (copy, rewrite the story's own text, keep the drawings) and its redo."""
from __future__ import annotations

import json

import pytest
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen.llm import LLM
from reelgen.room import takes
from reelgen.studio import stories, story_reuse, story_room, story_steps

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'


def earlier_bible() -> dict:
    return {"story": {"title": "Lift Mein Wajan", "logline": "a scale in a lift"}, "style": {"direction": "dark_storybook"},
            "characters": [
                {"id": "sir", "name": "Dabral Sir", "age": "48", "role": "weighs a student in a lift", "look": "round head",
                 "outfit": "blue shirt", "palette": {"skin": "#aaa"}, "personality": "playful", "acting_notes": "points at the scale",
                 "svg": "characters/sir.svg", "hose": "characters/sir_hose.json"},
                {"id": "kid", "name": "Aarav", "age": "17", "role": "stands on the scale", "look": "spiky hair",
                 "outfit": "hoodie", "palette": {"skin": "#bbb"}, "personality": "cocky", "acting_notes": "shrugs",
                 "svg": "characters/kid.svg"}],
            "settings": [
                {"id": "class", "name": "Classroom", "description": "board with N - mg = ma", "lighting": "warm",
                 "background": ["wall"], "midground": ["board with N = m(g+a)"], "foreground": [],
                 "angles": {"wide": {"svg": "sets/class_wide.svg", "description": "used for the lift maths"}}},
                {"id": "lift", "name": "Lift", "description": "a scale on the floor", "lighting": "cool",
                 "background": [], "midground": [], "foreground": [],
                 "angles": {"wide": {"svg": "sets/lift_wide.svg", "description": "the lift"}}}],
            "props": {"chalk": {"svg": "props/chalk.svg"}}}


def answer(**kw) -> dict:
    a = {"story": {"title": "Loop Ka Hisaab", "logline": "Kirchhoff's loop rule", "genre": "explainer", "mood": "playful",
                   "part_summary": "Sir draws a loop on the board"},
         "characters": [{"id": "sir", "role": "teaches the loop rule", "acting_notes": "taps the board"},
                        {"id": "kid", "role": "guesses wrong", "acting_notes": "scratches his head"}],
         "settings": [{"id": "class", "keep": True, "name": "Classroom", "description": "a blank board",
                       "lighting": "warm", "background": ["wall"], "midground": ["the board"], "foreground": [],
                       "angles": [{"name": "wide", "description": "the board, for the loop"}]},
                      {"id": "lift", "keep": False, "name": "", "description": "", "lighting": "", "background": [],
                       "midground": [], "foreground": [], "angles": []}]}
    a.update(kw)
    return a


@pytest.fixture()
def earlier(env):  # noqa: F811
    s = new_story(title="Lift", writer="room", parts=1)
    bdir = env / "work" / f"{s.id}-design"
    for rel in ("characters/sir.svg", "characters/kid.svg", "characters/sir_hose.json", "sets/class_wide.svg",
                "sets/lift_wide.svg", "props/chalk.svg"):
        (bdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (bdir / rel).write_text(SVG)
    (bdir / "bible.json").write_text(json.dumps(earlier_bible()))
    return s.id


def test_new_story_checks_the_cast_it_starts_from(earlier, env):  # noqa: F811
    with pytest.raises(ValueError, match="no story"):
        new_story(cast_from="nope")
    with pytest.raises(ValueError, match="look"):
        new_story(cast_from=earlier, look="in_a_nutshell")
    (env / "work" / f"{earlier}-design" / "characters" / "kid.svg").unlink()
    with pytest.raises(ValueError, match="Draw the cast"):
        new_story(cast_from=earlier)


def test_new_story_records_where_its_cast_comes_from(earlier):
    s = new_story(title="Loop", writer="room", parts=1, cast_from=earlier)
    assert s.cast_from == earlier and stories.load_raw(s.id)["cast_from"] == earlier
    assert new_story(title="Fresh").cast_from is None


def test_takes_are_written_for_the_cast_that_comes_back(earlier, monkeypatch):
    s = new_story(title="Loop", writer="room", parts=1, cast_from=earlier)
    inp = story_room.room_input(stories.load_raw(s.id))
    assert "Dabral Sir" in inp["cast"] and "Classroom" in inp["cast"] and "add no new characters" in inp["cast"]
    assert story_room.room_input(stories.load_raw(new_story(title="Fresh", writer="room", parts=1).id))["cast"] == ""
    seen = {}
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(LLM, "ask", lambda self, name, variables, **kw: seen.update(variables) or {
        "takes": [], "recommended": 0, "why": ""})
    takes.run(s.id, {"model_compose": "m", "model_default": "m"}, {**inp, "cast": ""}, {}, {})
    assert seen["cast"] == takes.NO_CAST


def test_bible_step_copies_the_drawings_and_rewrites_only_the_story(earlier, env, monkeypatch):  # noqa: F811
    s = new_story(title="", writer="room", parts=1, cast_from=earlier)
    asked = []
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)

    def ask(self, name, variables, **kw):
        asked.append((name, variables, kw))
        kw["validate"](answer())
        return answer()

    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(story_steps.story_room, "bible_source", lambda sid, text: "Kirchhoff take")
    monkeypatch.setattr(story_steps.story_room, "chosen_take", lambda sid: {"story": "Kirchhoff take"})
    raw = stories.load_raw(s.id)
    story_steps._run_bible(raw, {"model_compose": "m"}, None)
    assert asked[0][0] == "studio_bible_reuse" and asked[0][1]["story"] == "Kirchhoff take"
    assert "N - mg = ma" in asked[0][1]["earlier"]
    bdir = env / "work" / f"{s.id}-design"
    b = json.loads((bdir / "bible.json").read_text())
    sir = b["characters"][0]
    assert sir["role"] == "teaches the loop rule" and sir["look"] == "round head" and sir["svg"] == "characters/sir.svg"
    assert sir["hose"] == "characters/sir_hose.json" and (bdir / "characters" / "sir_hose.json").is_file()
    assert [st["id"] for st in b["settings"]] == ["class"]
    assert b["settings"][0]["angles"]["wide"] == {"svg": "sets/class_wide.svg", "description": "the board, for the loop"}
    assert b["settings"][0]["midground"] == ["the board"] and b["props"] == {"chalk": {"svg": "props/chalk.svg"}}
    assert b["story"]["title"] == "Loop Ka Hisaab" and b["reused_from"] == {"story": earlier, "title": "Lift Mein Wajan"}
    assert (bdir / "sets" / "class_wide.svg").is_file() and stories.load_raw(s.id)["title"] == "Loop Ka Hisaab"
    # the earlier story is untouched
    assert json.loads((env / "work" / f"{earlier}-design" / "bible.json").read_text()) == earlier_bible()
    # a redo with a note starts from this story's bible: a picture redrawn here is not copied over again
    (bdir / "characters" / "sir.svg").write_text("<svg>redrawn</svg>")
    story_steps._run_bible(stories.load_raw(s.id), {"model_compose": "m"}, "funnier")
    assert (bdir / "characters" / "sir.svg").read_text() == "<svg>redrawn</svg>"
    assert asked[1][2]["note"] == "funnier" and "a scale on the floor" in asked[1][1]["earlier"]   # the lift is offered again
    assert "a blank board" in asked[1][1]["earlier"] and "used for the lift maths" not in asked[1][1]["earlier"]


def test_the_rewrite_must_cover_the_same_cast_places_and_angles():
    check = story_reuse.validator(earlier_bible())
    check(answer())
    with pytest.raises(ValueError, match="every character"):
        check(answer(characters=answer()["characters"][:1]))
    with pytest.raises(ValueError, match="keep at least one place"):
        check(answer(settings=[{**st, "keep": False} for st in answer()["settings"]]))
    bad = answer()
    bad["settings"][0]["angles"] = [{"name": "closeup", "description": "x"}]
    with pytest.raises(ValueError, match="by name: wide"):
        check(bad)


def test_the_reused_cast_keeps_its_voices(earlier, env, monkeypatch):  # noqa: F811
    (stories.story_dir(earlier) / "voices.json").write_text(json.dumps({
        "narrator": "minku", "characters": {"sir": "v-sir", "ghost": "v-x"}, "designs": {"a": 1}, "scenes": {"1:a": {}}}))
    s = new_story(title="", writer="room", parts=1, cast_from=earlier)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(LLM, "ask", lambda self, name, variables, **kw: answer())
    monkeypatch.setattr(story_steps.story_room, "bible_source", lambda sid, text: "t")
    monkeypatch.setattr(story_steps.story_room, "chosen_take", lambda sid: {"story": "t"})
    story_steps._run_bible(stories.load_raw(s.id), {"model_compose": "m"}, None)
    got = json.loads((stories.story_dir(s.id) / "voices.json").read_text())
    assert got == {"narrator": "minku", "characters": {"sir": "v-sir"}, "designs": {}, "scenes": {}}


def test_a_story_from_a_ready_world_is_quick(earlier):
    plain = new_story(title="Plain", writer="room", parts=1, cast_from=earlier)
    raw = stories.load_raw(plain.id)
    assert "quick" not in raw and plain.quick is False
    cfg = {"part_seconds": 40, "shot_touches": "model"}
    assert stories.story_cfg(cfg, raw) == stories.story_cfg(cfg, dict(raw, quick=False))
    assert stories.story_cfg(cfg, raw)["shot_touches"] == "model" and "run_quick" not in stories.story_cfg(cfg, raw)
    stories.update_raw(earlier, lambda r: r.update(world=True))
    fast = new_story(title="Fast", writer="room", parts=1, cast_from=earlier)
    raw = stories.load_raw(fast.id)
    assert raw["quick"] is True and fast.quick is True and raw["cast_from"] == earlier
    out = stories.story_cfg(cfg, raw)
    assert out["shot_touches"] == "set" and out["run_quick"] is True
    off = stories.story_cfg(cfg, dict(raw, quick=False))       # the story's own `quick: false` switches it back
    assert off["shot_touches"] == "model" and "run_quick" not in off
    assert {k: v for k, v in out.items() if k not in stories.QUICK} == {k: v for k, v in off.items() if k not in stories.QUICK}
    assert "quick" not in stories.load_raw(new_story(title="Own").id)     # a new cast: never quick
