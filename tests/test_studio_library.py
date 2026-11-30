"""Studio library: harvest dedup, usages, idempotence, user overrides and the HTTP routes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelgen.studio import library, server

SVG_A = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>'
SVG_B = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="4" height="4"/></svg>'


def make_job(work: Path, name: str, svg: str, *, look: str = "cartoon_stage", sounds: bool = False,
             voice: bool = False) -> None:
    d = work / name
    (d / "characters").mkdir(parents=True)
    (d / "sets").mkdir()
    (d / "props").mkdir()
    (d / "characters/hero.svg").write_text(svg)
    (d / "characters/hero_sitting.svg").write_text(svg.replace("circle", "ellipse"))
    (d / "sets/room_wide.svg").write_text(SVG_A)
    (d / "props/mic.svg").write_text(SVG_B)
    bible = {
        "style": {"direction": look, "ground": "#112233"},
        "characters": [{
            "id": "hero", "name": "Hero", "role": "the lead " * 40, "palette": {"skin": "#aabbcc"},
            "svg": "characters/hero.svg", "gestures": ["wave", "nod"],
            "poses": {"standing": {"svg": "characters/hero.svg"}, "sitting": {"svg": "characters/hero_sitting.svg"}},
        }],
        "settings": [{"id": "room", "name": "Room", "description": "A room.", "palette": ["#010203"],
                      "angles": {"wide": {"svg": "sets/room_wide.svg"}}}],
        "props": {"chai_cup": {"svg": "props/mic.svg", "viewbox": [80, 260]}},
    }
    (d / "bible.json").write_text(json.dumps(bible))
    if sounds:
        (d / "sound").mkdir()
        (d / "sound/179779.mp3").write_bytes(b"mp3data")
        (d / "sound.json").write_text(json.dumps([{
            "role": "sfx", "query": "whoosh", "freesound_id": 179779, "name": "wipe2.wav", "username": "Sclolex",
            "license": "CC0", "url": "https://freesound.org/s/179779/", "file": "sound/179779.mp3", "duration": 1.003,
        }]))
    if voice:
        (d / "voice").mkdir()
        (d / "voice/take_01.mp3").write_bytes(b"voice")
        (d / "voice/take_01.json").write_text(json.dumps({"voice_id": "ibbx9zDYGvLgtYzRbqqG", "model": "eleven_v4"}))


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    work, out, lib = tmp_path / "work", tmp_path / "out", tmp_path / "library"
    out.mkdir()
    make_job(work, "demo-design", SVG_A, sounds=True, voice=True)
    make_job(work, "demo-p1", SVG_A)
    make_job(work, "other-design", SVG_B)
    make_job(work, "noir-design", SVG_A, look="dark_storybook")
    (out / "demo-p1.mp4").write_bytes(b"x")
    monkeypatch.setattr(library, "WORK", work)
    monkeypatch.setattr(library, "OUT", out)
    monkeypatch.setattr(library, "LIB", lib)
    return work, out, lib


def test_dedup_and_usage(env: tuple[Path, Path, Path]) -> None:
    library.harvest()
    cast = {i.id: i for i in library.list_items("cast")}
    assert set(cast) == {"hero", "hero-noir"}, "a redraw merges in; another look is its own item"
    hero = cast["hero"]
    assert hero.origin == "demo"
    assert {u.job for u in hero.used_in} == {"demo-design", "demo-p1", "other-design"}
    assert {u.job: u.part for u in hero.used_in}["demo-p1"] == 1
    assert hero.uses == 3 and hero.last_used
    assert {f.label: f.value for f in hero.facts}["Versions"].startswith("2 drawings")
    assert cast["hero-noir"].look == "dark_storybook"
    assert hero.preview and hero.preview.startswith("/files/library/cast/hero/")
    assert [g.label for g in hero.gallery] == ["Sitting"]
    assert hero.summary.endswith("…") and len(hero.summary) <= 141
    assert hero.palette == ["#aabbcc"] and "sitting" in hero.tags
    props = library.list_items("props")
    assert props[0].name == "Chai cup" and props[0].facts[0].value == "80 x 260"
    assert library.list_items("sets")[0].preview.endswith("room_wide.svg")


def test_sounds_voices_looks(env: tuple[Path, Path, Path]) -> None:
    s = library.harvest()
    assert {k.kind: k.count for k in s.kinds}["sounds"] == 1
    snd = library.get_item("sounds", "179779")
    assert snd.name == "wipe2" and snd.audio and snd.summary == "by Sclolex · CC0"
    assert snd.tags == ["sfx", "whoosh"]
    voice = library.get_item("voices", "bunty")
    assert voice.audio.endswith("sample.mp3") and voice.facts[0].value == "ibbx9zDYGvLgtYzRbqqG"
    look = library.get_item("looks", "cartoon_stage")
    assert look.uses == 3 and look.palette == ["#112233"]


def test_idempotent_and_user_override(env: tuple[Path, Path, Path]) -> None:
    _, _, lib = env
    library.harvest()
    before = {p: p.stat().st_size for p in lib.rglob("*") if p.is_file() and p.name != "index.json"}
    (lib / "cast/hero/user.json").write_text(json.dumps({"name": "Renamed"}))
    library.harvest()
    after = {p: p.stat().st_size for p in lib.rglob("*") if p.is_file() and p.name != "index.json"}
    assert set(after) == set(before) | {lib / "cast/hero/user.json"}
    assert library.get_item("cast", "hero").name == "Renamed"
    assert [i.name for i in library.list_items("cast")].count("Renamed") == 1


def test_routes(env: tuple[Path, Path, Path]) -> None:
    c = TestClient(server.app)
    assert c.get("/api/health").json() == {"ok": True}
    assert c.post("/api/library/harvest").json()["harvested_at"]
    summ = c.get("/api/library").json()
    assert [k["kind"] for k in summ["kinds"]] == ["cast", "sets", "props", "looks", "voices", "sounds"]
    assert {i["id"] for i in c.get("/api/library/cast").json()} == {"hero", "hero-noir"}
    assert c.get("/api/library/cast/hero").json()["name"] == "Hero"
    assert c.get("/api/library/cast/nope").status_code == 404
    assert c.get("/api/library/bogus").status_code == 422


def test_prune_keeps_user_edited_items(env: tuple[Path, Path, Path]) -> None:
    work, _, lib = env
    library.harvest()
    (lib / "props/chai_cup/user.json").write_text(json.dumps({"tags": ["kept"]}))
    for job in ("demo-design", "demo-p1", "other-design"):
        bible = json.loads((work / job / "bible.json").read_text())
        bible["props"] = {}
        (work / job / "bible.json").write_text(json.dumps(bible))
    import shutil
    shutil.rmtree(work / "noir-design")
    library.harvest()
    assert {i.id for i in library.list_items("cast")} == {"hero"}
    assert not (lib / "cast/hero-noir").exists()
    assert (lib / "props/chai_cup/user.json").exists(), "an item with user edits is never removed"


def test_studio_character_records_the_stories_using_it(env: tuple[Path, Path, Path]) -> None:
    work, _, lib = env
    library.write_studio_item("cast", {"id": "riya", "name": "Riya", "look": "cartoon_stage"}, lib=lib)
    make_job(work, "scam-design", SVG_B.replace("rect", "ellipse"))
    bible = json.loads((work / "scam-design/bible.json").read_text())
    bible["characters"][0].update(id="aarav", name="Riya", library_id="riya")
    (work / "scam-design/bible.json").write_text(json.dumps(bible))
    library.harvest()
    riya = library.get_item("cast", "riya")
    assert [u.job for u in riya.used_in] == ["scam-design"] and riya.uses == 1 and riya.source == "studio"
    assert not any(i.origin == "scam" for i in library.list_items("cast")), "no harvested copy of the studio character"
    mtime = (lib / "cast/riya/item.json").stat().st_mtime_ns
    library.harvest()
    assert (lib / "cast/riya/item.json").stat().st_mtime_ns == mtime, "an unchanged usage list isn't rewritten"


def test_studio_voice_records_the_stories_using_it(env: tuple[Path, Path, Path]) -> None:
    _, _, lib = env
    library.write_studio_item("voices", {"id": "rakesh-voice", "name": "Rakesh", "facts": [
        {"label": "ElevenLabs voice ID", "value": "ibbx9zDYGvLgtYzRbqqG"}]}, lib=lib)
    library.harvest()
    item = library.get_item("voices", "rakesh-voice")
    assert [u.job for u in item.used_in] == ["demo-design"] and item.source == "studio"
    assert [i.id for i in library.list_items("voices") if "chatterbox" not in i.tags] == ["rakesh-voice"], \
        "no harvested copy of the same voice"
