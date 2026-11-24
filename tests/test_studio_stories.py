"""Studio stories: records, step state machine, worker steps, bible/script views, sources and routes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelgen import scriptgen, styles
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.studio import library, server, stories, story_steps, story_views, tasks, worker
from reelgen.studio.schemas import CreateStoryRequest, LineEdit, UploadTranscriptRequest

SRT = "1\n00:00:00,000 --> 00:00:05,000\nHello there friend.\n\n2\n00:00:05,000 --> 00:00:09,000\nSecond line here.\n"
BRIEF = "A shopkeeper finds a strange coin in his till. " * 4
BIBLE = {"story": {"title": "The Coin", "logline": "l", "genre": "drama", "mood": "warm"}, "style": {},
         "characters": [{"id": "ravi", "name": "Ravi", "role": "shopkeeper", "age": "40", "look": "round", "outfit": "kurta",
                         "palette": {"skin": "#aaa", "hair": "#111"}, "personality": "kind"}],
         "settings": [{"id": "shop", "name": "Shop", "description": "small"}]}


class FakeProc:
    pid = 0


def line(text: str, beat: str = "") -> dict:
    return {"speaker": "narrator", "hinglish": text, "devanagari": "हिंदी", "delivery": "calm", "picture": "pic",
            "beat": beat}


def fake_script(hook: str = "Ek sikka mila bas") -> dict:
    return {"title": "The Coin", "logline": "l", "source": {}, "parts": [{
        "part": 1, "title": "Part one", "hook": hook, "cliffhanger": "c", "send_to": "x", "send_reason": "funny",
        "takeaway": "", "hud": {"label": "", "total": 0},
        "scenes": [{"id": "p1s1", "place": "shop", "characters": ["ravi"], "transition_in": "cut", "ambience": "a",
                    "sfx": [], "lines": [line(hook, "hook"), line("Lekin phir kuch ajeeb hua yahan", "turn")]}]}]}


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    work, inp, lib = tmp_path / "work", tmp_path / "input", tmp_path / "library"
    for d in (work, inp, lib):
        d.mkdir()
    monkeypatch.setattr(stories, "ROOT", tmp_path)
    monkeypatch.setattr(stories, "WORK", work)
    monkeypatch.setattr(stories, "INPUT", inp)
    monkeypatch.setattr(scriptgen, "WORK", work)
    monkeypatch.setattr(library, "LIB", lib)
    monkeypatch.setattr(styles, "LIB_LOOKS", lib / "looks")
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: FakeProc())
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    (inp / "talk.srt").write_text(SRT)
    (inp / "talk.App.mp4").write_bytes(b"x")
    return tmp_path


def new_story(**kw) -> stories.Story:
    req = {"title": "My Coin", "look": "dark_storybook", "parts": 1, "writer": "classic",   # room stories: test_story_room
           "source": {"kind": "transcript", "transcript": "input/talk.srt"}, **kw}
    return stories.create_story(CreateStoryRequest(**req))


def finish_task(story_id: str, step: str, fake_make) -> None:
    raw = stories.load_raw(story_id)
    tid = raw["steps"][step]["task_id"]
    story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m"}, lambda s: None)
    tasks.update(tid, status="done")


@pytest.fixture()
def fakes(env, monkeypatch: pytest.MonkeyPatch):
    work = env / "work"

    seen: dict[str, object] = {}

    def make(transcript, bible, story, cfg, parts, note=None, previous=None, language="hinglish"):
        seen["script"] = previous
        (work / story).mkdir(exist_ok=True)
        (work / story / "script.json").write_text(json.dumps(fake_script()))
        return work / story / "script.json"

    def hooks(story, bible, cfg, note=None, previous=None, language=None):
        seen["hooks"] = previous
        path, before = work / story / "script.json", work / story / "script_before_hooks.json"
        data = json.loads((before if before.exists() else path).read_text())   # a redo starts from the original
        before.write_text(json.dumps(data))
        data["parts"][0]["cta_text"] = "SEND"
        path.write_text(json.dumps(data))
        (work / story / "hooks.json").write_text(json.dumps({"parts": [{"part": 1, "hook_text": "H"}]}))

    def polish(story, bible, cfg, note=None, previous=None):
        seen["polish"] = previous
        path = work / story / "script.json"
        data = json.loads(path.read_text())
        (work / story / "script_before_flow.json").write_text(json.dumps(data))
        data["parts"][0]["scenes"][0]["lines"][1]["hinglish"] = "Magar phir kuch ajeeb hua yahan"
        path.write_text(json.dumps(data))

    def ask(self, name, variables, **kw):
        assert name == "s4_bible" and kw["validate"] is not None
        seen["bible"] = kw.get("previous")
        # with a previous version, Claude "keeps everything": return it unchanged
        return json.loads(json.dumps(kw.get("previous") or BIBLE))

    monkeypatch.setattr(story_steps, "make_script", make)
    monkeypatch.setattr(story_steps, "punch_up", hooks)
    monkeypatch.setattr(story_steps, "polish_flow", polish)
    monkeypatch.setattr(LLM, "ask", ask)
    return seen


def run_and_finish(story_id: str, step: str, note: str | None = None) -> None:
    stories.run_step(story_id, step, note)
    finish_task(story_id, step, None)


def advance(story_id: str, *steps: str) -> None:
    for s in steps:
        run_and_finish(story_id, s)
        stories.approve_step(story_id, s)


def test_create_from_transcript_and_unique_ids(env):
    s = new_story()
    assert s.id == "my-coin" and s.steps[0].status == "approved" and s.current == "bible"
    assert s.source.words == 6 and s.source.transcript == "input/talk.srt"
    (env / "work" / "my-coin-design").mkdir()
    assert new_story().id == "my-coin-2"
    assert new_story(title="").id == "talk"
    assert new_story(title="").id == "talk-2"
    long = new_story(title="x" * 80)
    assert len(long.id) <= 40


def test_create_validation(env):
    with pytest.raises(ValueError):
        new_story(look="nope")
    with pytest.raises(ValueError):
        new_story(source={"kind": "transcript", "transcript": "input/missing.srt"})
    with pytest.raises(ValueError):
        new_story(source={"kind": "brief", "brief": "too short"})
    (env / "elsewhere.srt").write_text(SRT)
    with pytest.raises(ValueError):
        new_story(source={"kind": "transcript", "transcript": "elsewhere.srt"})


def test_create_from_brief_writes_segments(env):
    s = new_story(title="", source={"kind": "brief", "brief": BRIEF})
    assert s.id == "a-shopkeeper-finds-a-strange" and s.source.kind == "brief" and s.source.brief == BRIEF.strip()
    data = json.loads((env / "work" / s.id / "source.json").read_text())
    segs = data["segments"]
    assert segs[0]["start"] == 0 and segs[1]["start"] == pytest.approx(segs[0]["duration"], abs=0.02)
    n = len(segs[0]["text"].split())
    assert segs[0]["duration"] == pytest.approx(n / 2.5, abs=0.01)
    assert s.source.transcript == f"work/{s.id}/source.json" and s.source.words == len(BRIEF.split())


def test_terminal_story_listed_and_adopted(env, fakes):
    folder = env / "work" / "old"
    folder.mkdir()
    (env / "work" / "old-design").mkdir()
    script = fake_script()
    script["source"] = {"transcript": "input/talk.srt", "bible": "work/old-design/bible.json"}
    (folder / "script.json").write_text(json.dumps(script))
    (env / "work" / "old-design" / "bible.json").write_text(json.dumps({**BIBLE, "style": {"direction": "cartoon_stage"}}))
    (env / "work" / "old-p1").mkdir()
    (env / "work" / "old-p1" / "script.json").write_text("{}")
    listed = {s.id: s for s in stories.list_stories()}
    assert set(listed) == {"old"}
    t = listed["old"]
    assert t.origin == "terminal" and t.look == "cartoon_stage" and t.title == "The Coin" and t.parts == 1
    assert [x.status for x in t.steps] == ["approved"] * 4 + ["not_started"] * (len(stories.STEPS) - 4), \
        "no hooks, nothing drawn or voiced yet"
    assert t.current == "hooks"
    assert not (folder / "story.json").exists()
    stories.run_step("old", "hooks", None)
    assert (folder / "story.json").exists()
    assert stories.get_story("old").steps[4].status == "running"


def test_run_step_rules(env, fakes):
    s = new_story()
    with pytest.raises(stories.Conflict):
        stories.run_step(s.id, "source", None)
    with pytest.raises(stories.Conflict):
        stories.run_step(s.id, "script", None)
    task = stories.run_step(s.id, "bible", "darker")
    assert task.action == "story_bible" and task.label == "Story bible · My Coin"
    assert tasks.read_raw(task.id)["params"] == {"story": s.id, "note": "darker"}
    cur = stories.get_story(s.id)
    assert cur.steps[1].status == "running" and cur.steps[1].task_id == task.id and cur.steps[1].note == "darker"
    with pytest.raises(stories.Conflict):
        stories.run_step(s.id, "bible", None)
    with pytest.raises(stories.Conflict):
        stories.approve_step(s.id, "bible")
    with pytest.raises(KeyError):
        stories.get_story("../etc")


def test_worker_path_review_approve_and_stale(env, fakes):
    s = new_story(title="")
    advance(s.id, "bible", "script", "hooks")
    got = stories.get_story(s.id)
    assert got.title == "The Coin" and got.current == "retention" and all(x.status == "approved" for x in got.steps[:5])
    assert (env / "work" / f"{s.id}-design" / "bible.json").is_file()
    assert json.loads((env / "work" / f"{s.id}-design" / "bible.json").read_text())["style"]["direction"] == "dark_storybook"
    run_and_finish(s.id, "script", "again")
    got = stories.get_story(s.id)
    assert got.steps[3].status == "review" and got.steps[4].status == "stale" and \
        all(x.status == "not_started" for x in got.steps[5:])
    assert not (env / "work" / s.id / "hooks.json").exists()
    with pytest.raises(stories.Conflict):
        stories.run_step(s.id, "hooks", None)


def test_worker_main_runs_story_task(env, fakes, monkeypatch):
    s = new_story()
    advance(s.id, "bible")
    task = stories.run_step(s.id, "script", None)
    monkeypatch.setattr(worker, "load_env", lambda: None)
    monkeypatch.setattr(worker, "load_config", lambda: {"model_compose": "m"})
    worker.main(task.id)
    assert tasks.get(task.id).result.model_dump() == {"kind": "story", "id": s.id, "step": "script"}
    assert stories.get_story(s.id).steps[3].status == "review"


def test_failing_step_and_reconcile(env, fakes, monkeypatch):
    s = new_story()
    monkeypatch.setattr(LLM, "ask", lambda self, *a, **k: (_ for _ in ()).throw(StageError("Claude said no\nreally")))
    stories.run_step(s.id, "bible", None)
    tid = stories.load_raw(s.id)["steps"]["bible"]["task_id"]
    with pytest.raises(StageError):
        story_steps.run_story_step(tasks.read_raw(tid), {"model_compose": "m"}, lambda t: None)
    st = stories.get_story(s.id).steps[1]
    assert st.status == "failed" and st.error == "Claude said no really"
    stories.run_step(s.id, "bible", None)
    tid = stories.load_raw(s.id)["steps"]["bible"]["task_id"]
    monkeypatch.setattr(tasks, "_alive", lambda pid: False)
    st = stories.get_story(s.id).steps[1]
    assert st.status == "failed" and st.error == tasks.DEAD_MESSAGE
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    stories.run_step(s.id, "bible", None)
    tid = stories.load_raw(s.id)["steps"]["bible"]["task_id"]
    tasks.update(tid, status="done")
    assert stories.get_story(s.id).steps[1].status == "review"


def put_cast(env, item_id: str, look: str, spec: bool = True) -> None:
    folder = env / "library" / "cast" / item_id
    folder.mkdir(parents=True)
    (folder / "item.json").write_text(json.dumps({
        "kind": "cast", "id": item_id, "name": "Riya", "look": look, "preview": f"/files/library/cast/{item_id}/a.svg",
        "source": "studio"}))
    if spec:
        (folder / "spec.json").write_text(json.dumps({
            "name": "Riya", "role": "student", "age": "22", "look": "bob", "outfit": "blue", "accessories": ["lanyard"],
            "palette": {"skin": "#c68642", "hair": "#222"}, "personality": "curious", "acting_notes": "fidgets",
            "gestures": ["wave"]}))


def test_bible_view_and_swap(env, fakes):
    s = new_story()
    with pytest.raises(KeyError):
        story_views.get_bible(s.id)
    advance(s.id, "bible", "script")
    bible = story_views.get_bible(s.id)
    assert bible.title == "The Coin" and bible.characters[0].palette == ["#aaa", "#111"]
    assert bible.characters[0].library_id is None and bible.settings[0].id == "shop"
    put_cast(env, "riya", "cartoon_stage")
    put_cast(env, "riya2", "dark_storybook")
    put_cast(env, "nospec", "dark_storybook", spec=False)
    with pytest.raises(ValueError):
        story_views.swap_character(s.id, "ravi", "riya")
    with pytest.raises(ValueError):
        story_views.swap_character(s.id, "ravi", "nospec")
    with pytest.raises(KeyError):
        story_views.swap_character(s.id, "nobody", "riya2")
    out = story_views.swap_character(s.id, "ravi", "riya2")
    c = out.characters[0]
    assert (c.id, c.name, c.library_id, c.palette) == ("ravi", "Riya", "riya2", ["#c68642", "#222"])
    assert c.role == "shopkeeper", "the story keeps the character's part in the plot"
    assert c.preview == "/files/library/cast/riya2/a.svg"
    assert [x.status for x in stories.get_story(s.id).steps[3:6]] == ["stale", "not_started", "not_started"]


def test_redo_with_note_sends_previous_version_and_keeps_swaps(env, fakes):
    s = new_story()
    advance(s.id, "bible")
    assert fakes["bible"] is None, "a first run has no previous version"
    put_cast(env, "riya2", "dark_storybook")
    story_views.swap_character(s.id, "ravi", "riya2")
    run_and_finish(s.id, "bible", "darker mood")
    prev = fakes["bible"]
    assert prev["characters"][0]["name"] == "Riya" and "library_id" not in prev["characters"][0]
    assert story_views.get_bible(s.id).characters[0].library_id == "riya2", "kept as they were, so the swap stays"
    run_and_finish(s.id, "bible")
    assert fakes["bible"] is None and story_views.get_bible(s.id).characters[0].library_id is None, \
        "a fresh version without a note replaces the swap"

    stories.approve_step(s.id, "bible")
    run_and_finish(s.id, "script", "shorter")
    assert fakes["script"] is None, "no earlier script yet"
    stories.approve_step(s.id, "script")
    advance(s.id, "hooks")
    edited = json.loads((env / "work" / s.id / "script_before_hooks.json").read_text())
    run_and_finish(s.id, "hooks", "punchier")
    assert fakes["hooks"] == {"parts": [{"part": 1, "hook_text": "H"}]}
    stories.approve_step(s.id, "hooks")
    run_and_finish(s.id, "script", "redo")
    assert fakes["script"] == edited, "the script step's own version, from before hooks were added"


def test_script_view_checks_before_and_edit(env, fakes):
    s = new_story()
    advance(s.id, "bible", "script")
    with pytest.raises(KeyError):
        story_views.get_script(new_story(title="other").id)
    part = story_views.get_script(s.id).parts[0]
    assert part.words == 10 and part.seconds == 4 and part.hud is None
    assert any(c.startswith("Too short: 10 words, about 4 s; aim for") for c in part.checks)
    assert all(ln.before is None for ln in part.scenes[0].lines) and part.scenes[0].lines[1].index == 1
    advance(s.id, "hooks")
    part = story_views.get_script(s.id).parts[0]
    assert part.cta_text == "SEND" and all(ln.before is None for ln in part.scenes[0].lines)
    # a story polished before Polish left the flow still shows the wording it replaced
    story_steps.polish_flow(s.id, None, {})
    raw = stories.load_raw(s.id)
    raw["steps"]["polish"] = dict(raw["steps"]["hooks"])
    stories.save_raw(raw)
    part = story_views.get_script(s.id).parts[0]
    assert part.scenes[0].lines[1].before == "Lekin phir kuch ajeeb hua yahan"
    assert part.scenes[0].lines[0].before is None
    out = story_views.edit_line(s.id, LineEdit(part=1, scene="p1s1", line=0, hinglish="  Naya hook  ",
                                               devanagari=" नया ", delivery="loud", beat="hook"))
    ln = out.parts[0].scenes[0].lines[0]
    assert (ln.hinglish, ln.delivery) == ("Naya hook", "loud")
    on_disk = json.loads((env / "work" / s.id / "script.json").read_text())
    assert on_disk["parts"][0]["hook"] == "Naya hook" and "Naya hook" in (env / "work" / s.id / "script.md").read_text()
    with pytest.raises(ValueError):
        story_views.edit_line(s.id, LineEdit(part=1, scene="p1s1", line=0, hinglish=" ", devanagari="x"))
    with pytest.raises(KeyError):
        story_views.edit_line(s.id, LineEdit(part=1, scene="p1s1", line=9, hinglish="a", devanagari="b"))


def test_sources_list_and_upload(env):
    got = story_views.list_sources()
    assert [f.path for f in got] == ["input/talk.srt"] and got[0].video == "input/talk.App.mp4"
    up = story_views.upload_source(UploadTranscriptRequest(filename="../evil/talk.srt", content=SRT))
    assert up.path == "input/talk-2.srt" and up.video is None
    assert (env / "input" / "talk.srt").read_text() == SRT
    with pytest.raises(ValueError, match="isn't a transcript we can read"):
        story_views.upload_source(UploadTranscriptRequest(filename="bad.json", content="not json"))
    with pytest.raises(ValueError):
        story_views.upload_source(UploadTranscriptRequest(filename="a.txt", content=SRT))
    with pytest.raises(ValueError):
        story_views.upload_source(UploadTranscriptRequest(filename="big.srt", content="x" * (2 * 1024 * 1024 + 1)))
    assert not (env / "input" / "bad.json").exists()


def test_routes(env, fakes):
    c = TestClient(server.app)
    assert c.get("/api/sources").json()[0]["name"] == "talk.srt"
    assert c.post("/api/sources", json={"filename": "n.srt", "content": SRT}).json()["path"] == "input/n.srt"
    assert c.post("/api/sources", json={"filename": "n.srt", "content": ""}).status_code == 400
    body = {"title": "Route Story", "look": "dark_storybook", "parts": 3,
            "source": {"kind": "transcript", "transcript": "input/talk.srt"}}
    story = c.post("/api/stories", json=body).json()
    assert story["id"] == "route-story" and len(story["steps"]) == len(stories.STEPS)
    assert c.post("/api/stories", json={**body, "parts": 2}).status_code == 422
    assert c.post("/api/stories", json={**body, "look": "zz"}).status_code == 400
    assert [s["id"] for s in c.get("/api/stories").json()] == ["route-story"]
    assert c.get("/api/stories/nope").status_code == 404
    assert c.get("/api/stories/route-story/bible").status_code == 404
    assert c.post("/api/stories/route-story/steps/script/run", json={}).status_code == 409
    assert c.post("/api/stories/route-story/steps/bogus/run", json={}).status_code == 422
    task = c.post("/api/stories/route-story/steps/bible/run", json={"note": "x"})
    assert task.status_code == 200 and task.json()["action"] == "story_bible"
    assert c.post("/api/stories/route-story/steps/bible/run").status_code == 409
    finish_task("route-story", "bible", None)
    tasks.update(task.json()["id"], status="done")
    assert c.post("/api/stories/route-story/steps/bible/approve").json()["current"] == "script"
    assert c.get("/api/stories/route-story/bible").json()["title"] == "The Coin"
    run_and_finish("route-story", "script")
    assert c.get("/api/stories/route-story/script").json()["parts"][0]["words"] == 10
    edit = {"part": 1, "scene": "p1s1", "line": 1, "hinglish": "Naya", "devanagari": "नया"}
    assert c.patch("/api/stories/route-story/script/lines", json=edit).json()["parts"][0]["scenes"][0]["lines"][1]["hinglish"] == "Naya"
    assert c.patch("/api/stories/route-story/script/lines", json={**edit, "line": 7}).status_code == 404
    put_cast(env, "riya2", "dark_storybook")
    sw = c.post("/api/stories/route-story/bible/characters/ravi/swap", json={"library_id": "riya2"})
    assert sw.json()["characters"][0]["library_id"] == "riya2"
    assert c.get(f"/api/tasks/{task.json()['id']}").json()["status"] == "done"
