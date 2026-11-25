"""The writers' room in the studio (decision 0024): which stories it writes, its step order, the Story step and the
take, the bible from the take, the Script step, Hooks without a call, Retention not used, the creator's rating."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen.room import common, run as room_run
from reelgen.studio import server, stories, story_room, story_steps, tasks
from reelgen.studio.schemas import RatingRequest, TakeChoice

TAKES = {"takes": [{"title": f"Take {i}", "angle": "a", "tone": "t", "story": f"Story {i}", "point": "p", "value": "v",
                    "send_to": "d", "uses": ["f"], "shape": "s"} for i in range(3)],
         "recommended": 1, "why": "w", "chosen": None, "edited": None}


@pytest.fixture()
def room(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(common, "WORK", env / "work")
    calls = {"plan": [], "write": [], "bible": []}

    def plan(story, cfg, inp, step):
        calls["plan"].append(inp)
        common.write(story, "research.json", {"facts": [{"fact": "f", "source": "https://x", "use": "u"}],
                                              "situations": [{"situation": "s", "source": ""}], "terms": [], "risks": []})
        common.write(story, "model.json", {"reel": "reel-013", "why": "close", "views": 5, "beats": []})
        common.write(story, "takes.json", TAKES)

    def write(story, cfg, inp, bible, step, note=None):
        calls["write"].append((inp, bible, note))
        common.write(story, "room.json", {"best": 0, "rounds": [{"round": 0, "mean": 8.5, "swiped": False,
                                                                 "passed": True, "hold_up": "almost"}]})
        common.write(story, "judged_r0.json", {"viewer": [{"score": 8, "swiped_at": None, "remember": "r",
                                                           "send": {"yes": True, "to": "wingmate"},
                                                           "biggest_fix": "b", "confusing": []}],
                                               "winner": {"verdict": "v", "hold_up": "almost", "fixes": ["x"]}})
        common.write(story, "words.json", {"title": "Chaar Baar"})
        stories.write_json(stories.story_dir(story) / "hooks.json", {"parts": []})
    monkeypatch.setattr(room_run, "plan_story", plan)
    monkeypatch.setattr(room_run, "write_script", write)

    def bible_ask(self, name, variables, **kw):
        calls["bible"].append(variables)
        return {"story": {"title": "T"}, "characters": [{"id": "kabir", "name": "Kabir"}], "settings": []}
    monkeypatch.setattr(story_steps.LLM, "ask", bible_ask)
    monkeypatch.setattr(story_steps, "validate_bible", lambda b: None)
    return calls


def run(story_id, step, note=None):
    stories.run_step(story_id, step, note)
    tid = stories.load_raw(story_id)["steps"][step]["task_id"]
    story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m", "part_seconds": 40}, lambda s: None)
    tasks.update(tid, status="done")


def room_story(**kw):
    return new_story(writer=None, **kw)


def test_one_part_stories_use_the_room_series_keep_the_classic_writer(room):
    s = room_story(telling="he forgets at the door")
    raw = stories.load_raw(s.id)
    assert s.writer == "room" and s.telling == "he forgets at the door"
    assert [st.name for st in s.steps][:4] == ["source", "outline", "bible", "script"]
    assert raw["steps"]["outline"]["status"] == "not_started"                     # a transcript gets takes too
    assert raw["steps"]["retention"]["note"] == stories.NOT_USED
    series = new_story(writer=None, parts=3, title="Series")
    assert series.writer == "classic" and [st.name for st in series.steps][1] == "bible"
    with pytest.raises(ValueError):
        new_story(writer="room", parts=3, title="Nope")


def test_story_step_then_take_then_bible_from_the_take(room):
    s = room_story()
    with pytest.raises(stories.Conflict):
        stories.run_step(s.id, "bible")                                             # the story comes first
    run(s.id, "outline")
    assert room["plan"][0]["source_kind"] == "transcript" and "Hello there" in room["plan"][0]["source"]
    view = story_room.room_view(s.id)
    assert len(view.takes) == 3 and view.recommended == 1 and view.model.reel == "reel-013" and view.facts[0].source
    stories.approve_step(s.id, "outline")
    story_room.choose_take(s.id, TakeChoice(chosen=2, edited="My own telling of take 3"))
    run(s.id, "bible")
    assert "My own telling of take 3" in room["bible"][0]["transcript"]
    assert room["bible"][0]["part_text"] == "My own telling of take 3"


def test_changing_the_take_marks_the_bible_and_later_steps_stale(room):
    s = room_story()
    run(s.id, "outline")
    stories.approve_step(s.id, "outline")
    run(s.id, "bible")
    story_room.choose_take(s.id, TakeChoice(chosen=1))                              # unchanged? chosen was None
    raw = stories.load_raw(s.id)
    assert raw["steps"]["bible"]["status"] == "stale"
    assert raw["steps"]["retention"]["status"] == "approved"                         # never stale: not used


def test_script_step_runs_the_room_and_the_hooks_are_ready(room):
    s = room_story()
    run(s.id, "outline")
    stories.approve_step(s.id, "outline")
    run(s.id, "bible")
    stories.approve_step(s.id, "bible")
    run(s.id, "script", note="funnier ending")
    inp, bible, note = room["write"][0]
    assert bible["characters"][0]["id"] == "kabir" and note == "funnier ending" and inp["length_s"] is None
    raw = stories.load_raw(s.id)
    assert raw["steps"]["hooks"]["status"] == "review"
    stories.approve_step(s.id, "script")
    run(s.id, "hooks")                                                               # no call: picks only
    stories.approve_step(s.id, "hooks")
    assert stories.gate_step(stories.load_raw(s.id), "cast") == "hooks"             # retention is passed over


def test_rating_and_routes(room):
    s = room_story()
    run(s.id, "outline")
    c = TestClient(server.app)
    assert c.get(f"/api/stories/{s.id}/room").json()["recommended"] == 1
    assert c.put(f"/api/stories/{s.id}/room/take", json={"chosen": 0}).json()["chosen"] == 0
    assert c.put(f"/api/stories/{s.id}/room/take", json={"chosen": 7}).status_code == 400
    stories.approve_step(s.id, "outline")
    run(s.id, "bible")
    stories.approve_step(s.id, "bible")
    run(s.id, "script")
    r = c.post(f"/api/stories/{s.id}/room/rating", json={"rating": "meh", "why": "predictable"}).json()
    assert r["ratings"][0]["rating"] == "meh" and r["ratings"][0]["title"] == "Chaar Baar" and r["rounds"][0]["mean"] == 8.5
    assert r["viewers"][0]["send_to"] == "wingmate" and r["hold_up"] == "almost"
    assert c.post(f"/api/stories/{s.id}/room/rating", json={"rating": "great"}).status_code == 422
    story_room.rate(s.id, RatingRequest(rating="keep"))
    assert len(story_room.room_view(s.id).ratings) == 2
