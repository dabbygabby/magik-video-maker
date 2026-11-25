"""Studio editing: patches, studio items vs harvest, tasks and worker, drawing, voices, Freesound, routes."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelgen import design, sound
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.studio import drawing, freesound, library, server, tasks, voices, worker
from reelgen.studio.schemas import ItemPatch
from tests.test_studio_library import env, make_job  # noqa: F401  (fixture re-used)

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><circle r="4"/></svg>'
SPEC = {"name": "Riya", "role": "A student.", "age": "22", "look": "round face", "outfit": "blue kurta",
        "personality": "curious", "acting_notes": "fidgets", "accessories": ["lanyard"], "gestures": ["wave"],
        "palette": {"skin": "#c68642", "hair": "#222222", "outfit": "#2244aa", "outfit_accent": "#ffffff",
                    "detail": "#333333"}}


class FakeProc:
    pid = 0


@pytest.fixture()
def lib(env, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    library.harvest()
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: FakeProc())
    return env[2]


@pytest.fixture()
def fake_draw(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    seen: list[dict] = []
    monkeypatch.setattr(LLM, "ask", lambda self, name, variables, **kw: SPEC)

    def draw(llm, cfg, name, variables, check):
        seen.append(variables)
        return SVG, 1, None, "notes"

    monkeypatch.setattr(design, "_draw", draw)
    return seen


def run_task(action: str, params: dict) -> tasks.Task:
    t = tasks.create(action, "x", params)
    worker.main(t.id)
    return tasks.get(t.id)


def test_patch_and_retire(lib: Path) -> None:
    item = library.patch_item("cast", "hero", ItemPatch(name=" Zed ", tags=["a", " ", " b "]))
    assert item.name == "Zed" and item.tags == ["a", "b"]
    with pytest.raises(ValueError):
        library.patch_item("cast", "hero", ItemPatch(name="  "))
    with pytest.raises(KeyError):
        library.patch_item("cast", "nope", ItemPatch(name="x"))
    library.patch_item("cast", "hero", ItemPatch(retired=True))
    assert "hero" not in {i.id for i in library.list_items("cast")}
    assert "hero" in {i.id for i in library.list_items("cast", include_retired=True)}
    library.harvest()
    assert library.get_item("cast", "hero").retired


def test_studio_items_survive_harvest(lib: Path) -> None:
    assert library.new_item_id("cast", "Hero Two!") == "hero_two"
    assert library.new_item_id("cast", "hero") == "hero-2"
    library.write_studio_item("cast", {"id": "hero-2", "name": "Mine"})
    assert library.new_item_id("cast", "hero") == "hero-3"
    library.write_studio_item("cast", {"id": "other", "name": "Other"})
    library.harvest()
    assert library.get_item("cast", "hero-2").name == "Mine"
    assert library.get_item("cast", "hero-2").source == "studio"
    assert (lib / "cast/hero/spec.json").exists() and "svg" not in json.loads((lib / "cast/hero/spec.json").read_text())
    assert json.loads((lib / "looks/cartoon_stage/style.json").read_text())["style"]["ground"] == "#112233"


def test_harvest_avoids_studio_ids(env, monkeypatch: pytest.MonkeyPatch) -> None:
    lib_dir = env[2]
    library.write_studio_item("cast", {"id": "hero", "name": "Mine"})
    library.harvest()
    assert library.get_item("cast", "hero").name == "Mine"
    story = {i.id for i in library.list_items("cast") if i.source == "story"}
    assert story and "hero" not in story
    assert (lib_dir / "cast/hero/item.json").exists()


def test_draw_task(lib: Path, fake_draw: list[dict]) -> None:
    t = run_task("draw_character", {"name": "Riya", "look": "cartoon_stage", "brief": "a college student"})
    assert t.status == "done", t.error
    assert t.result and t.result.kind == "cast"
    item = library.get_item("cast", t.result.id)
    assert item.source == "studio" and item.name == "Riya" and item.palette[0] == "#c68642"
    assert (lib / "cast" / item.id / f"{item.id}.svg").read_text() == SVG
    assert fake_draw[0]["character"]["rig_requirements"].startswith("Rig requirements")


def test_task_failure_and_dead_pid(lib: Path, fake_draw: list[dict]) -> None:
    t = run_task("draw_character", {"name": "Riya", "look": "no_such_look", "brief": "a college student"})
    assert t.status == "failed" and "Refresh the library first" in t.error
    t2 = tasks.create("draw_character", "x", {})
    tasks.update(t2.id, status="running", pid=2 ** 22 + 12345)
    assert tasks.get(t2.id).status == "failed"
    assert tasks.get(t2.id).error == tasks.DEAD_MESSAGE
    t3 = tasks.create("draw_character", "x", {})
    tasks.update(t3.id, status="running", pid=os.getpid())
    assert tasks.get(t3.id).status == "running"
    assert [x.id for x in tasks.list_tasks()][0] >= [x.id for x in tasks.list_tasks()][-1]
    with pytest.raises(KeyError):
        tasks.get("missing")


def test_task_stage_error_message(lib: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise StageError("Claude said no")

    monkeypatch.setattr(LLM, "ask", boom)
    t = run_task("draw_character", {"name": "Riya", "look": "cartoon_stage", "brief": "a college student"})
    assert t.error == "Claude said no"


def test_redraw(lib: Path, fake_draw: list[dict]) -> None:
    t = run_task("redraw_character", {"item_id": "hero", "note": "older", "look": "dark_storybook"})
    assert t.status == "done", t.error
    item = library.get_item("cast", t.result.id)
    assert item.derived_from == "hero" and item.name == "Hero" and item.look == "dark_storybook"
    assert fake_draw[0]["character"]["change_request"] == "older"
    assert "redraw_in_new_look" in fake_draw[0]["character"]
    spec = json.loads((lib / "cast" / item.id / "spec.json").read_text())
    assert spec["history"] == ["older"]


def fake_tts(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    calls: list[tuple] = []

    def tts(voice_id, model, text, prev, nxt, speed=1.0):
        calls.append((voice_id, model, text))
        return {"audio_base64": base64.b64encode(b"mp3").decode()}

    monkeypatch.setattr(voices.voice, "_tts_request", tts)
    return calls


def test_voices(lib: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_tts(monkeypatch)
    monkeypatch.setattr(voices, "_fetch_voice", lambda vid: {
        "name": "Asha", "labels": {"language": "hindi", "gender": "female"}, "description": ""})
    item = voices.add_voice("A" * 20)
    assert item.source == "studio" and item.id == "asha" and item.audio and "?v=" in item.audio
    assert item.summary == "hindi · female" and calls[0][2] == voices.DEFAULT_SAMPLE
    with pytest.raises(ValueError, match="Already in the library as Asha"):
        voices.add_voice("A" * 20)
    updated = voices.voice_sample("asha", "namaste dosto")
    assert "sample-studio.mp3" in updated.audio and calls[-1][2] == "namaste dosto"
    bunty = voices.voice_sample("bunty", "hello there")
    assert "sample-studio.mp3" in bunty.audio
    library.harvest()
    assert "sample-studio.mp3" in library.get_item("voices", "bunty").audio


def test_a_shared_library_voice_is_added_to_the_account_first(lib: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_tts(monkeypatch)
    in_account: set[str] = set()
    posted: list[tuple[str, dict]] = []

    def fetch(vid):
        if vid not in in_account:
            raise ValueError("ElevenLabs has no voice with that ID")
        return {"name": "Laila", "labels": {"gender": "female"}, "description": "soft"}

    def eleven(url, body=None):
        if body is None:   # the shared library search
            return {"voices": [{"voice_id": "other"}, {"voice_id": "L" * 20, "public_owner_id": "own1", "name": "Laila"}]}
        posted.append((url, body))
        in_account.add("L" * 20)
        return {"voice_id": "L" * 20}

    monkeypatch.setattr(voices, "_fetch_voice", fetch)
    monkeypatch.setattr(voices, "_eleven_json", eleven)
    item = voices.add_voice("L" * 20)
    assert item.name == "Laila" and voices.elevenlabs_id(item) == "L" * 20
    assert posted == [(voices.ADD_SHARED_URL.format(owner="own1", voice_id="L" * 20), {"new_name": "Laila"})]
    monkeypatch.setattr(voices, "_eleven_json", lambda url, body=None: {"voices": []})
    with pytest.raises(ValueError, match="no voice with that ID"):
        voices.add_voice("Z" * 20)


def hit(i: int, preview: bool = True) -> dict:
    return {"id": i, "name": f"s{i}.wav", "username": "u", "license": "http://creativecommons.org/publicdomain/zero/1.0/",
            "duration": 1.5, "tags": list("abcdefghij"),
            "previews": {"preview-hq-mp3": f"http://x/{i}.mp3"} if preview else {}}


def test_freesound(lib: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freesound, "_get_json", lambda url: (
        {"count": 3, "results": [hit(179779), hit(2), hit(3, preview=False)]} if "search" in url else hit(5)))
    res = freesound.search("whoosh")
    assert res.count == 3 and [h.id for h in res.results] == [179779, 2]
    assert res.results[0].in_library and not res.results[1].in_library
    assert res.results[0].license == "CC0" and len(res.results[0].tags) == 8
    monkeypatch.setattr(sound, "_download", lambda url, dest: dest.write_bytes(b"x"))
    item = freesound.add_sound(5, query="boom", role="sfx")
    assert item.source == "studio" and item.name == "s5" and item.tags == ["sfx", "boom"]
    assert item.audio == "/files/library/sounds/5/5.mp3"
    again = freesound.add_sound(5, query="bang")
    assert again.tags == ["sfx", "boom", "bang"]


def test_routes(lib: Path, fake_draw: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    c = TestClient(server.app)
    r = c.patch("/api/library/cast/hero", json={"name": "Z", "retired": True})
    assert r.status_code == 200 and r.json()["retired"]
    assert "hero" not in {i["id"] for i in c.get("/api/library/cast").json()}
    assert "hero" in {i["id"] for i in c.get("/api/library/cast?include_retired=true").json()}
    assert c.patch("/api/library/cast/nope", json={"name": "Z"}).status_code == 404
    assert c.patch("/api/library/cast/hero", json={"name": " "}).status_code == 400
    body = {"name": "Riya", "look": "cartoon_stage", "brief": "a college student"}
    t = c.post("/api/library/cast/draw", json=body)
    assert t.status_code == 200 and t.json()["status"] == "queued" and "pid" not in t.json()
    assert c.post("/api/library/cast/draw", json={**body, "look": "zzz"}).status_code == 422
    assert c.post("/api/library/cast/draw", json={**body, "brief": "short"}).status_code == 422
    assert c.get(f"/api/tasks/{t.json()['id']}").json()["id"] == t.json()["id"]
    assert c.get("/api/tasks/nope").status_code == 404
    assert len(c.get("/api/tasks").json()) >= 1
    assert c.post("/api/library/cast/nope/redraw", json={"note": "older", "look": "cartoon_stage"}).status_code == 404
    assert c.post("/api/library/cast/hero/redraw", json={"note": "older", "look": "cartoon_stage"}).status_code == 200

    fake_tts(monkeypatch)
    monkeypatch.setattr(voices, "_fetch_voice", lambda vid: (_ for _ in ()).throw(ValueError("ElevenLabs has no voice with that ID")))
    monkeypatch.setattr(voices, "_shared_voice", lambda vid: None)
    r = c.post("/api/library/voices", json={"voice_id": "B" * 20})
    assert r.status_code == 400 and r.json()["detail"] == "ElevenLabs has no voice with that ID"
    assert c.post("/api/library/voices", json={"voice_id": "bad id!"}).status_code == 422

    def missing(url):
        raise StageError("FREESOUND_API_KEY is not set (add it to .env)")

    monkeypatch.setattr(freesound, "_get_json", missing)
    r = c.get("/api/freesound/search?q=whoosh")
    assert r.status_code == 502 and "FREESOUND_API_KEY" in r.json()["detail"]
    assert c.post("/api/library/sounds", json={"freesound_id": 9}).status_code == 502
