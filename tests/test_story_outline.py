"""The outline step (brief sources only) and the story editor's verdict in the script view."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from reelgen.llm import LLM
from reelgen.studio import server, stories, story_outline, story_steps, story_views
from reelgen.studio.schemas import OutlineChoice
from tests.test_studio_stories import BRIEF, env, fake_script, fakes, new_story  # noqa: F401 - fixtures

ANGLE = {"title": "T", "logline": "L", "who": "w", "want": "x", "what_goes_wrong": "g", "turns": ["a", "b"],
         "payoff": "p", "ending": "e"}


@pytest.fixture()
def outline_llm(monkeypatch):
    seen: list[dict] = []

    def ask(self, name, variables, **kw):
        if name != "studio_story_outline":
            return json.loads(json.dumps(kw.get("previous") or __import__("tests.test_studio_stories", fromlist=["BIBLE"]).BIBLE))
        seen.append({"variables": variables, **kw})
        out = {"angles": [{**ANGLE, "title": f"Angle {i}"} for i in range(3)], "recommended": 1, "why": "y"}
        kw["validate"](out)
        return out

    monkeypatch.setattr(LLM, "ask", ask)
    return seen


def brief_story():
    return new_story(title="", source={"kind": "brief", "brief": BRIEF})


def run(story_id, step, note=None):
    stories.run_step(story_id, step, note)
    tid = stories.load_raw(story_id)["steps"][step]["task_id"]
    from reelgen.studio import tasks
    story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m", "part_seconds": 40}, lambda s: None)
    tasks.update(tid, status="done")


def test_outline_skipped_for_transcripts_and_runs_for_briefs(env, fakes, outline_llm):
    t = new_story()
    st = {s.name: s for s in t.steps}
    assert st["outline"].status == "approved" and st["outline"].note == "Skipped"
    with pytest.raises(stories.Conflict):   # the skipped outline doesn't let the script past an unapproved bible
        stories.run_step(t.id, "script", None)
    run(t.id, "bible")
    stories.approve_step(t.id, "bible")
    assert stories.get_story(t.id).current == "script"
    stories.run_step(t.id, "script", None)   # allowed: no outline step in the way
    assert stories.load_raw(t.id)["steps"]["outline"]["status"] == "approved"
    assert story_outline.outline_text(t.id) is None

    b = brief_story()
    assert {s.name: s for s in b.steps}["outline"].status == "not_started"
    run(b.id, "bible")
    stories.approve_step(b.id, "bible")
    with pytest.raises(stories.Conflict):
        stories.run_step(b.id, "script", None)
    run(b.id, "outline")
    assert outline_llm[0]["variables"]["brief"].startswith("A shopkeeper")
    assert outline_llm[0]["variables"]["length"].startswith("as long as the story needs")   # Claude decides
    out = story_outline.get_outline(b.id)
    assert [a.title for a in out.angles] == ["Angle 0", "Angle 1", "Angle 2"] and out.chosen == 1 == out.recommended
    stories.approve_step(b.id, "outline")
    assert stories.get_story(b.id).current == "script"


def test_choose_marks_script_stale_only_when_changed(env, fakes, outline_llm):
    b = brief_story()
    run(b.id, "bible")
    stories.approve_step(b.id, "bible")
    run(b.id, "outline")
    stories.approve_step(b.id, "outline")
    run(b.id, "script")
    stories.approve_step(b.id, "script")
    story_outline.choose(b.id, OutlineChoice(chosen=1))   # same pick
    assert stories.load_raw(b.id)["steps"]["script"]["status"] == "approved"
    out = story_outline.choose(b.id, OutlineChoice(chosen=2, edited="  My own version  "))
    assert out.chosen == 2 and out.edited == "My own version"
    steps = stories.load_raw(b.id)["steps"]
    assert steps["script"]["status"] == "stale" and steps["outline"]["status"] == "approved"
    with pytest.raises(ValueError):
        story_outline.choose(b.id, OutlineChoice(chosen=5))
    # a redo with a note rewrites the angles and resets the pick
    run(b.id, "outline", "make it funnier")
    assert story_outline.get_outline(b.id).edited is None


def test_outline_text(env, fakes, outline_llm):
    b = brief_story()
    run(b.id, "bible")
    stories.approve_step(b.id, "bible")
    run(b.id, "outline")
    text = story_outline.outline_text(b.id)
    assert text.startswith("Angle 1: L") and "Turns: a; b" in text and "Payoff: p" in text
    story_outline.choose(b.id, OutlineChoice(chosen=0, edited="Free text"))
    assert story_outline.outline_text(b.id) == "Free text"


def test_outline_routes(env, fakes, outline_llm):
    b = brief_story()
    run(b.id, "bible")
    stories.approve_step(b.id, "bible")
    run(b.id, "outline")
    c = TestClient(server.app)
    assert c.get(f"/api/stories/{b.id}/outline").json()["recommended"] == 1
    r = c.put(f"/api/stories/{b.id}/outline", json={"chosen": 0, "edited": "x"})
    assert r.status_code == 200 and r.json()["edited"] == "x"
    assert c.put(f"/api/stories/{b.id}/outline", json={"chosen": 9}).status_code == 400
    assert c.get("/api/stories/nope/outline").status_code == 404


def test_script_view_carries_editor_and_advice(env, fakes):
    s = new_story()
    script = fake_script()
    script["editor"] = {"passed": False, "rounds": 3, "verdict": {"scores": {"makes_sense": 2}, "problems": [],
                                                                 "summary": "s"}, "history": []}
    script["advice"] = [{"title": "Keep numbers few", "problem": "Part 1 has 6 numbers"}]
    (env / "work" / s.id).mkdir(exist_ok=True)
    (env / "work" / s.id / "script.json").write_text(json.dumps(script))
    view = story_views.get_script(s.id)
    assert view.editor["rounds"] == 3 and view.advice[0]["title"] == "Keep numbers few"
    (env / "work" / s.id / "script.json").write_text(json.dumps(fake_script()))
    view = story_views.get_script(s.id)
    assert view.editor is None and view.advice is None
