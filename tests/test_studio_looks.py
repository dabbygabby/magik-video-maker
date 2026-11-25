"""Studio looks: create (screenshots + draft), make_look (faked LLM / drawing / render), approve, redo, delete, routes."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelgen import design, preview, styles
from reelgen.llm import LLM
from reelgen.studio import drawing, library, looks, server, tasks
from reelgen.studio.schemas import LookImage, NewLookRequest

from test_studio_stories import env, new_story  # noqa: F401  (fixtures)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40


def img(name: str, data: bytes) -> LookImage:
    return LookImage(filename=name, content_base64=base64.b64encode(data).decode())


def req(images=None, name: str = "Chalk Board") -> NewLookRequest:
    return NewLookRequest(name=name, description="Chalky blackboard doodles with pastel lines.",
                          images=[img("a.png", PNG)] if images is None else images)


ANSWER = {
    "summary": "Chalk doodles on a blackboard.",
    "house_style": "- Flat chalk shapes on `#1c2b2a`.\n- Characters are round.",
    "sets": "- A classroom wall.\n- Caption band plain.",
    "motion": "- Gentle pops.",
    "style": {"ground": "#1c2b2a", "ink": "#f4f1e8", "accent": "#f2c14e", "shadow": "#0f1a19",
              "lighting": "Soft.", "texture": "Chalk dust.", "motion": "Slow.", "mood_rules": "Calm."},
    "palette": ["#1c2b2a", "#f4f1e8", "#f2c14e", "#e07a5f", "#81b29a"],
    "render": {"grain": False, "vignette": True, "dust": True, "caption": "scrim", "caption_band_dark": True,
               "texture": {"kind": "paper", "strength": 0.3, "scale": 1.0, "blend": "multiply"}},
    "sample": {"character_name": "Meena", "character_brief": "A teacher in a green saree with a chalk stub.",
               "setting_name": "Classroom", "setting_description": "A small classroom with a blackboard.",
               "caption": "Ek sikka mila", "sticker": "Rs 500"},
}


@pytest.fixture()
def fakes(env, monkeypatch):  # noqa: F811
    seen: dict = {"asks": []}

    def ask(self, name, variables, **kw):
        seen["asks"].append((name, variables, kw))
        if name == "studio_look":
            if kw.get("validate"):
                kw["validate"](ANSWER)
            return ANSWER
        return {"name": "Meena", "role": "teacher", "age": "40", "look": "round", "outfit": "saree",
                "accessories": [], "gestures": [], "personality": "kind", "acting_notes": "calm",
                "palette": {"skin": "#a66", "hair": "#111", "outfit": "#2a6", "outfit_accent": "#fa0", "detail": "#222"}}

    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(drawing, "_draw_svg", lambda cfg, task, character, look, step: ("<svg viewBox='0 0 600 900'/>", "n"))

    def angles(bible_path, cfg, sid, angles=None, force=False):
        bible = json.loads(Path(bible_path).read_text())
        d = Path(bible_path).parent
        (d / "sets").mkdir(exist_ok=True)
        (d / "sets/sample_set_wide.svg").write_text("<svg viewBox='0 0 1296 2304'/>")
        bible["settings"][0]["angles"] = {"wide": {"svg": "sets/sample_set_wide.svg", "ground_y": 1500}}
        Path(bible_path).write_text(json.dumps(bible))
        seen["angles"] = (angles, force)
        return {"failed": {}}

    monkeypatch.setattr(design, "ensure_set_angles", angles)

    def sheets(cfg, bible, pages, out_dir, extra_css=""):
        seen["pages"] = pages
        out = {}
        for n in pages:
            p = Path(out_dir) / f"{n}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(PNG)
            out[n] = p
        return out

    monkeypatch.setattr(preview, "render_html_sheets", sheets)
    return seen


def task_for(t) -> dict:
    return tasks.read_raw(t.id)


def draft(fakes) -> str:
    t = looks.create_look(req())
    lid = task_for(t)["params"]["look_id"]
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    return lid


def test_create_writes_refs_and_draft_item(env) -> None:
    t = looks.create_look(req([img("a.png", PNG), img("b.jpg", JPG)]))
    lid = task_for(t)["params"]["look_id"]
    d = env / "library/looks" / lid
    assert (d / "refs/ref_1.png").read_bytes() == PNG and (d / "refs/ref_2.jpg").read_bytes() == JPG
    meta = json.loads((d / "look.json").read_text())
    assert meta["status"] == "draft" and meta["refs"] == ["refs/ref_1.png", "refs/ref_2.jpg"]
    assert not (d / "look.md").exists()
    item = library.get_item("looks", lid)
    assert item.status == "draft" and item.summary == "Drafting…" and item.preview.endswith("/refs/ref_1.png")
    assert t.action == "make_look" and task_for(t)["params"]["then_trace"] is True   # written first, then traced
    assert lid not in styles.names(include_drafts=True)   # nothing to pick until its files are written


def test_create_rejects_non_images_and_writes_nothing(env) -> None:
    with pytest.raises(ValueError, match="only PNG"):
        looks.create_look(req([img("a.png", PNG), img("x.png", b"GIF89a....")]))
    with pytest.raises(ValueError, match="base64"):
        looks.create_look(req([LookImage(filename="a.png", content_base64="!!!notbase64!!!")]))
    with pytest.raises(ValueError, match="5 MB"):
        looks.create_look(req([img("big.png", PNG + b"0" * (5 * 1024 * 1024))]))
    assert not list((env / "library/looks").glob("*"))


def test_id_never_collides_with_builtins(env) -> None:
    t = looks.create_look(req(name="Cartoon Stage"))
    assert task_for(t)["params"]["look_id"] not in styles.names()


def test_make_look_writes_files_and_draft_item(env, fakes) -> None:
    lid = draft(fakes)
    d = env / "library/looks" / lid
    assert "## House style" in (d / "look.md").read_text()
    assert json.loads((d / "style.json").read_text())["style"]["direction"] == lid
    assert json.loads((d / "render.json").read_text())["caption"] == "scrim"
    for f in ("sample/frame.png", "sample/sheet.png", "sample/characters/sample.svg", "sample/bible.json"):
        assert (d / f).is_file(), f
    assert not (env / "library/cast").exists()
    item = library.get_item("looks", lid)
    assert item.status == "draft" and item.preview.endswith("/sample/frame.png")
    assert [g.label for g in item.gallery][:3] == ["Sample frame", "Look sheet", "Reference 1"]
    facts = {f.label: f.value for f in item.facts}
    assert facts["Texture"] == "paper, 30% multiply" and facts["Captions"] == "scrim"
    assert {"House style", "Sets", "Motion"} <= set(facts)
    assert item.palette == ANSWER["palette"]
    angles, force = fakes["angles"]
    assert force and angles["wide"]["ground_y"] == 1500
    assert set(fakes["pages"]) == {"frame", "sheet"}
    assert "Ek sikka mila" in fakes["pages"]["frame"] or "Ek" in fakes["pages"]["frame"]


def test_visibility_in_styles_and_approve(env, fakes) -> None:
    lid = draft(fakes)
    # a written draft can be picked at once (decision 0027); approving only marks it reviewed
    assert lid in styles.names() and lid in styles.names(include_drafts=True)
    assert styles.section(lid, "Sets").startswith("- A classroom")
    assert styles.look_tokens(lid)["texture"]["kind"] == "paper"
    ref = next(r for r in library.summary().looks if r.id == lid)
    assert ref.status == "draft"
    assert next(r for r in library.summary().looks if r.id == "dark_storybook").status is None
    item = looks.approve_look(lid)
    assert item.status == "ready" and lid in styles.names()
    assert next(r for r in library.summary().looks if r.id == lid).status == "ready"
    meta = json.loads((env / "library/looks" / lid / "look.json").read_text())
    assert meta["status"] == "ready" and meta["approved_at"]
    ref = next(r for r in library.summary().looks if r.id == lid)
    assert ref.name == "Chalk Board"
    with pytest.raises(ValueError):
        looks.approve_look(lid)   # no longer a draft


def test_approve_needs_a_sample(env) -> None:
    t = looks.create_look(req())
    with pytest.raises(ValueError, match="sample"):
        looks.approve_look(task_for(t)["params"]["look_id"])


def test_redo_passes_note_and_previous_draft(env, fakes) -> None:
    lid = draft(fakes)
    t = looks.redo_look(lid, "make it warmer")
    assert task_for(t)["params"] == {"look_id": lid, "note": "make it warmer"}
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    name, _, kw = [a for a in fakes["asks"] if a[0] == "studio_look"][-1]
    assert kw["note"] == "make it warmer"
    prev = kw["previous"]
    assert prev["style"]["ground"] == "#1c2b2a" and prev["render"]["caption"] == "scrim"
    assert "classroom wall" in prev["sets"] and prev["sample"]["sticker"] == "Rs 500"
    assert json.loads((env / "library/looks" / lid / "look.json").read_text())["notes"] == ["make it warmer"]


def test_delete_only_drafts(env, fakes) -> None:
    lid = draft(fakes)
    looks.delete_look(lid)
    assert not (env / "library/looks" / lid).exists()
    lid2 = draft(fakes)
    looks.approve_look(lid2)
    with pytest.raises(ValueError):
        looks.delete_look(lid2)
    with pytest.raises(ValueError):
        looks.redo_look(lid2, "again")
    with pytest.raises(KeyError):
        looks.delete_look("dark_storybook")


def test_bad_llm_output_is_rejected() -> None:
    bad = json.loads(json.dumps(ANSWER))
    looks.validate_look(bad)
    bad["style"]["accent"] = "gold"
    with pytest.raises(ValueError, match="style.accent"):
        looks.validate_look(bad)
    bad = json.loads(json.dumps(ANSWER))
    bad["palette"][2] = "#12"
    with pytest.raises(ValueError, match="palette"):
        looks.validate_look(bad)
    bad = json.loads(json.dumps(ANSWER))
    bad["render"]["texture"]["strength"] = 0.9
    with pytest.raises(ValueError, match="strength"):
        looks.validate_look(bad)
    bad = json.loads(json.dumps(ANSWER))
    bad["render"]["caption"] = "banner"
    with pytest.raises(ValueError, match="caption"):
        looks.validate_look(bad)


def test_harvest_leaves_a_studio_look_intact(env, fakes, monkeypatch) -> None:
    monkeypatch.setattr(library, "WORK", env / "work")
    monkeypatch.setattr(library, "OUT", env / "out")
    lid = draft(fakes)
    looks.approve_look(lid)
    d = env / "library/looks" / lid
    before = {f: (d / f).read_bytes() for f in ("look.md", "style.json", "render.json", "look.json")}
    item_before = library.get_item("looks", lid)
    job = env / "work" / "story-design"
    (job / "final_frames").mkdir(parents=True)
    (job / "final_frames/f02.png").write_bytes(PNG)
    (job / "bible.json").write_text(json.dumps({"style": {"direction": lid, "ground": "#000000"}, "characters": [],
                                                "settings": []}))
    library.harvest()
    assert before == {f: (d / f).read_bytes() for f in before}
    after = library.get_item("looks", lid)
    assert after.status == "ready" and after.summary == item_before.summary and after.palette == item_before.palette
    assert after.preview == item_before.preview and after.facts == item_before.facts
    labels = [g.label for g in after.gallery]
    assert labels[:3] == ["Sample frame", "Look sheet", "Reference 1"] and labels[-1] == "story-design"
    assert after.uses == 1
    library.harvest()   # idempotent
    assert [g.label for g in library.get_item("looks", lid).gallery] == labels


def test_routes(env, fakes) -> None:
    c = TestClient(server.app)
    body = {"name": "Chalk Board", "description": "Chalky blackboard doodles.",
            "images": [{"filename": "a.png", "content_base64": base64.b64encode(PNG).decode()}]}
    r = c.post("/api/library/looks", json=body)
    assert r.status_code == 200 and r.json()["action"] == "make_look"
    lid = task_for(type("T", (), {"id": r.json()["id"]}))["params"]["look_id"]
    assert c.post("/api/library/looks", json={**body, "images": [
        {"filename": "x.gif", "content_base64": base64.b64encode(b"GIF89a" + b"0" * 20).decode()}]}).status_code == 400
    assert c.post(f"/api/library/looks/{lid}/approve").status_code == 400   # no sample yet
    looks.make_look(tasks.read_raw(r.json()["id"]), {"model_default": "m"}, lambda s: None)
    rr = c.post(f"/api/library/looks/{lid}/redo", json={"note": "bolder"})
    assert rr.status_code == 200 and tasks.read_raw(rr.json()["id"])["params"]["note"] == "bolder"
    assert c.get(f"/api/library/looks/{lid}").json()["status"] == "draft"
    assert c.post(f"/api/library/looks/{lid}/approve").json()["status"] == "ready"
    assert c.delete(f"/api/library/looks/{lid}").status_code == 400   # ready looks are retired, not deleted
    lid2 = draft(fakes)
    assert c.delete(f"/api/library/looks/{lid2}").json() == {"ok": True}
    assert c.delete("/api/library/looks/nope").status_code == 404


def test_sample_caption_styles_survive_the_style_attribute():
    """A double quote inside style="..." ends the attribute and drops the caption's size and card (seen in a render)."""
    from html.parser import HTMLParser

    from reelgen.studio import looks

    styles_seen = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            styles_seen.extend(v for k, v in attrs if k == "style")

    style = {"ink": "#1f2a44", "accent": "#ef6f5e"}
    for cap in ("card", "scrim"):
        styles_seen.clear()
        P().feed(looks._caption("Ek rupaya diya", style, {"caption": cap}))
        assert any("font-size:" in s and "ReelCaption" in s for s in styles_seen), cap


def test_a_screenshot_look_is_written_then_traced(env, fakes) -> None:
    """New look with screenshots: make_look writes the files (pickable at once), then starts the trace."""
    t = looks.create_look(req())
    lid = task_for(t)["params"]["look_id"]
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    assert lid in styles.names() and lid in [r.id for r in library.summary().looks]
    started = [x for x in tasks.list_tasks() if x.action == "trace_look"]
    assert len(started) == 1 and tasks.read_raw(started[0].id)["params"] == {"look_id": lid, "fresh": False}


def test_a_look_without_screenshots_is_not_traced(env, fakes) -> None:
    t = looks.create_look(req(images=[]))
    assert task_for(t)["params"]["then_trace"] is False
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    assert not [x for x in tasks.list_tasks() if x.action == "trace_look"]


def test_rewriting_a_look_keeps_its_traced_drawings(env, fakes) -> None:
    lid = draft(fakes)
    d = env / "library/looks" / lid
    item = json.loads((d / "item.json").read_text())
    shot = {"label": "Hero", "src": f"/files/library/looks/{lid}/trace/r1-hero/compare.png"}
    (d / "item.json").write_text(json.dumps({**item, "gallery": [shot, *item["gallery"]]}))
    looks.make_look({"id": "t2", "params": {"look_id": lid, "note": "bolder"}}, {"model_default": "m"}, lambda s: None)
    gallery = [g.src for g in library.get_item("looks", lid).gallery]
    assert gallery[0].endswith("/sample/frame.png") and shot["src"] in gallery
