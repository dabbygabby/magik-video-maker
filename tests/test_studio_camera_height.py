"""Studio side of camera height (decision 0041): the storyboard frames, the kit's cards and redraws, the plan schema."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_studio_stories import env, fake_script, new_story  # noqa: F401 - env is a fixture

from reelgen import camera_height as ch
from reelgen import design, job as jobmod, poses
from reelgen.job import Job
from reelgen.llm import LLM
from reelgen.stages import series_part
from reelgen.studio import stories, story_design, story_storyboard as sb
from reelgen.studio.schemas import DrawingRef

N = ch.numbers({})
LOW_ACTOR = {"svg": "characters/ravi_low.svg", "viewbox": [600, 900], "ground": [300, 880]}
BIBLE = {
    "characters": [{"id": "ravi", "name": "Ravi", "svg": "characters/ravi.svg", "heights": {"low": {"front": LOW_ACTOR}}},
                   {"id": "mina", "name": "Mina", "svg": "characters/mina.svg"}],
    "settings": [{"id": "shop", "name": "Shop", "angles": {"wide": {
        "svg": "sets/shop_wide.svg", "heights": {"low": {"svg": "sets/shop_wide_low.svg"}}}}}],
    "props": {"lamp": {"svg": "props/lamp.svg", "viewbox": [80, 200], "ground": [40, 200]}},
}


def shot(height=None, flip="right"):
    s = {"id": "a", "start": 0.0, "end": 3.0, "scene": "p1s1", "setting": "shop", "angle": "wide", "framing": "wide",
         "camera": {"type": "static", "from": 1.0, "to": 1.0},
         "characters": [{"id": "ravi", "x": 0.3, "y": 0.8, "scale": 1.0, "facing": flip},
                        {"id": "mina", "x": 0.6, "y": 0.6, "scale": 0.5, "facing": "right"}],
         "props": [{"id": "lamp", "x": 0.2, "y": 0.9, "scale": 2.0}]}
    if height:
        s["camera_height"] = height
    return s


@pytest.fixture()
def board(env, monkeypatch):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    monkeypatch.setattr(series_part, "WORK", work)
    s = new_story()
    pdir = work / f"{s.id}-p1"
    pdir.mkdir(parents=True)
    (pdir / "bible.json").write_text(json.dumps(BIBLE))
    Job(id=f"{s.id}-p1").save()
    for rel in ("sets/shop_wide.svg", "sets/shop_wide_low.svg", "characters/ravi_low.svg"):
        (pdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (pdir / rel).write_text("<svg/>")
    return SimpleNamespace(id=f"{s.id}-p1", pdir=pdir)


def view(b, s):
    return sb._shot_view(b.id, s, BIBLE, [])


def test_eye_level_shot_is_unchanged(board):
    v = view(board, shot())
    assert v.camera_height == "eye" and "shop_wide.svg" in v.set
    assert all(a.tilt is None and a.tilt_origin is None for a in v.actors) and v.props[0].tilt is None


def test_low_shot_uses_the_low_set_and_tilts_only_actors_without_a_drawing(board):
    v = view(board, shot("low"))
    assert v.camera_height == "low" and "shop_wide_low.svg" in v.set
    ravi, mina = next(a for a in v.actors if a.id == "ravi"), next(a for a in v.actors if a.id == "mina")
    assert "ravi_low.svg" in ravi.src and ravi.tilt is None          # drawn from below: no tilt
    assert mina.tilt == ch.tilt_css("low", N, 0.5) and mina.tilt_origin == "150.0px 440.0px"
    assert v.props[0].tilt == ch.tilt_css("low", N, 1.0) and v.props[0].tilt_origin == "80.0px 400.0px"


def test_a_height_whose_drawing_file_is_missing_falls_back(board):
    (board.pdir / "sets/shop_wide_low.svg").unlink()
    (board.pdir / "characters/ravi_low.svg").unlink()
    v = view(board, shot("high"))                                    # nothing drawn from above at all
    assert "shop_wide.svg" in v.set and all(a.tilt for a in v.actors)
    v = view(board, shot("low"))
    assert "shop_wide.svg" in v.set and next(a for a in v.actors if a.id == "ravi").tilt


# ------------------------------------------------------------------------------------------------ the kit
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"/></svg>'
LONG = "x" * 450


def angle(**kw):
    return {"setting": "shop", "name": "wide", "description": "d", "brief": LONG, "ground_y": 1300, **kw}


def kit_plan(**kw):
    p = {"angles": [angle()], "props": [], "poses": [], "views": []}
    p.update(kw)
    return p


def test_plan_schema_with_and_without_heights():
    off, on = story_design.plan_schema(False), story_design.plan_schema(True)
    assert story_design.PLAN_SCHEMA == off
    item_off = off["properties"]["angles"]["items"]
    item_on = on["properties"]["angles"]["items"]
    assert "heights" not in item_off["properties"] and "heights" not in item_off["required"]
    assert item_on["properties"]["heights"] == {"type": "array", "items": {"type": "string", "enum": ["low", "high"]}}
    assert "heights" in item_on["required"]


def test_plan_validator_checks_heights_only_when_present():
    bible = {"characters": [{"id": "ravi"}], "settings": [{"id": "shop"}]}
    check = story_design.plan_validator(bible)
    check(kit_plan())
    check(kit_plan(angles=[angle(heights=["low", "high"])]))
    check(kit_plan(angles=[angle(heights=[])]))
    with pytest.raises(ValueError, match="repeats"):
        check(kit_plan(angles=[angle(heights=["low", "low"])]))
    with pytest.raises(ValueError, match="heights must be"):
        check(kit_plan(angles=[angle(heights=["eye"])]))


def test_to_spec_carries_heights_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(stories, "rel_path", lambda p: str(p))
    assert "heights" not in story_design._to_spec(kit_plan(), tmp_path)["angles"]["shop"]["wide"]
    spec = story_design._to_spec(kit_plan(angles=[angle(heights=["low"])]), tmp_path)
    assert spec["angles"]["shop"]["wide"]["heights"] == ["low"]


@pytest.fixture()
def story(env, monkeypatch):  # noqa: F811
    s = new_story()
    bdir = env / "work" / f"{s.id}-design"
    (bdir / "sets").mkdir(parents=True)
    (bdir / "characters").mkdir()
    bible = {"story": {"mood": "warm"}, "style": {"direction": "dark_storybook"},
             "characters": [{"id": "ravi", "name": "Ravi", "role": "shopkeeper", "palette": {"skin": "#aaa"},
                             "svg": "characters/ravi.svg",
                             "heights": {"low": {"front": {"svg": "characters/ravi_front_low.svg", "viewbox": [600, 900],
                                                           "ground": [300, 880], "hose": {"file": "x.json"},
                                                           "hose_report": {"ok": True}}}},
                             "hose": {"file": "h.json"}}],
             "settings": [{"id": "shop", "name": "Shop", "description": "small", "angles": {
                 "wide": {"svg": "sets/shop_wide.svg", "heights_planned": ["low", "high"],
                          "heights": {"low": {"svg": "sets/shop_wide_low.svg"}}}}}]}
    for rel in ("characters/ravi.svg", "characters/ravi_front_low.svg", "sets/shop_wide.svg", "sets/shop_wide_low.svg"):
        (bdir / rel).write_text(SVG)
    (bdir / "bible.json").write_text(json.dumps(bible))
    (env / "work" / s.id / "script.json").parent.mkdir(exist_ok=True)
    (env / "work" / s.id / "script.json").write_text(json.dumps(fake_script()))
    raw = stories.load_raw(s.id)
    raw["bible"] = stories.rel_path(bdir / "bible.json")
    stories.save_raw(raw)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    return SimpleNamespace(id=s.id, bdir=bdir, bp=bdir / "bible.json")


def test_design_view_lists_height_cards_drawn_and_planned(story):
    d = story_design.design_view(story.id)
    angles = d.sets[0].angles
    assert [a.label for a in angles] == ["Wide", "Wide · From below", "Wide · From above"]
    low, high = angles[1], angles[2]
    assert low.ref == DrawingRef(kind="angle", id="wide", setting="shop", height="low") and low.src and low.brief is None
    assert high.ref.height == "high" and high.src is None and "Drawn when a shot uses it" in high.brief
    extra = d.characters[0].extras[0]
    assert extra.ref == DrawingRef(kind="height", id="ravi", view="front", height="low")
    assert extra.label == "Front · From below" and extra.src and extra.joints == "Walks with joints"


def test_redraw_routes_to_the_height_functions(story, monkeypatch):
    calls = []
    monkeypatch.setattr(design, "ensure_set_heights", lambda *a, **k: calls.append(("set", a[2], k)) or {"failed": {}})
    monkeypatch.setattr(design, "ensure_height_views", lambda *a, **k: calls.append(("view", a[2], k)) or {"failed": {}})
    spec = {"angles": {}}
    story_design._redraw_one(story.bp, {}, spec, "darker", {"kind": "angle", "setting": "shop", "id": "wide", "height": "high"})
    story_design._redraw_one(story.bp, {}, spec, None, {"kind": "height", "id": "ravi", "view": "side", "height": "low"})
    assert calls[0] == ("set", {("shop", "wide"): ["high"]}, {"force": True, "notes": {"shop/wide/high": "darker"}})
    assert calls[1] == ("view", {"ravi": [("side", "low")]}, {"force": True, "notes": None})
    for bad in ({"kind": "angle", "setting": "shop", "id": "wide", "height": "eye"},
                {"kind": "height", "id": "ravi", "view": "front", "height": "sideways"}):
        with pytest.raises(ValueError, match="Unknown camera height"):
            story_design._redraw_one(story.bp, {}, spec, None, bad)
    monkeypatch.setattr(design, "ensure_set_heights", lambda *a, **k: {"failed": {"shop/wide/low": "bad\nhorizon"}})
    with pytest.raises(Exception, match="shop/wide/low: bad horizon"):
        story_design._redraw_one(story.bp, {}, spec, None, {"kind": "angle", "setting": "shop", "id": "wide", "height": "low"})


def test_a_changed_height_suggestion_does_not_redraw_the_eye_angle(story, monkeypatch):
    monkeypatch.setattr(design, "measure_svgs", lambda cfg, svgs, vbs=None: {k: {"bbox": [0, 0, 1, 1], "parts": {}} for k in svgs})
    seen = {}
    spec_old = {"angles": {"shop": {"wide": {"brief": "b", "heights": ["low"]}}}}
    (story.bdir / story_design.SPEC_FILE).write_text(json.dumps(spec_old))
    monkeypatch.setattr(story_design, "_plan_kit", lambda *a, **k: kit_plan(angles=[angle(brief=LONG, heights=["low", "high"])]))
    monkeypatch.setattr(story_design, "_to_spec", lambda plan, bp: {
        "bible": "b", "rig": [], "views": [], "poses": {}, "pose_briefs_by_char": {}, "props": {},
        "angles": {"shop": {"wide": {"brief": "b", "heights": ["low", "high"]}}}})
    monkeypatch.setattr(design, "ensure_set_angles", lambda *a, **k: seen.setdefault("angles", a) or {"failed": {}, "done": {}})
    story_design.run_kit(stories.load_raw(story.id), {"model_compose": "m"}, None, None, lambda t: None)
    assert "angles" not in seen


def test_picture_labels():
    assert stories.picture_label({"kind": "height", "id": "ravi", "view": "side", "height": "high"}) == "ravi side from above"
    assert stories.picture_label({"kind": "angle", "setting": "shop", "id": "wide", "height": "low"}) == "the shop wide angle from below"
    assert stories.picture_label({"kind": "angle", "setting": "shop", "id": "wide"}) == "the shop wide angle"


def test_a_new_front_drops_the_drawings_from_other_heights(story, monkeypatch):
    monkeypatch.setattr(design, "_draw", lambda *a, **k: (SVG, 1, {"bbox": [0, 0, 1, 1], "parts": {"head": [0, 0, 1, 1]}}, "n"))
    monkeypatch.setattr(design, "measure_svgs", lambda cfg, svgs, vbs=None: {k: {"bbox": [0, 0, 1, 1], "parts": {}} for k in svgs})
    monkeypatch.setattr(design, "char_rig", lambda svg, m: {"bbox": m["bbox"]})
    monkeypatch.setattr(story_design, "_cast_views", lambda *a, **k: None)
    story_design.run_cast(stories.load_raw(story.id), {"model_compose": "m"}, "again",
                          {"kind": "character", "id": "ravi"}, lambda t: None)
    assert "heights" not in json.loads(story.bp.read_text())["characters"][0]
