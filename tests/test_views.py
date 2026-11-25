"""Character turnarounds (decision 0030): the angles, the checks that a view is the same character as the front, the
drawing of all three angles, and the Cast step's single-angle redraw and "draw the other angles"."""
from __future__ import annotations

import json
import re

import pytest
from test_design import CFG, UP, FakeLLM, make_bible, stub  # noqa: F401 - stub is a fixture
from test_studio_design import REAL_CAST_VIEWS, cast, draw_fake, load, story  # noqa: F401 - story is a fixture
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import design, views
from reelgen.studio import story_design
from reelgen.svgkit import validate_svg

FRONT_M = {"bbox": [185, 100, 230, 780], "parts": {"head": [205, 100, 190, 240]}}


def _m(w=230.0, h=780.0, y=100.0, head=240.0) -> dict:
    return {"bbox": [300 - w / 2, y, w, h], "parts": {"head": [205, y, 190, head]}}


# ------------------------------------------------------------------------------------------------ the checks


def test_a_view_that_matches_the_front_passes():
    assert views.match_problems("side", FRONT_M, _m(w=140), UP, UP) == []
    assert views.match_problems("back", FRONT_M, _m(), UP, UP) == []


def test_height_ground_head_and_width_must_match_the_front():
    probs = " | ".join(views.match_problems("three_quarter", FRONT_M, _m(h=650, y=230), UP, UP))
    assert "tall" in probs and "ground line" not in probs                   # shorter, feet still on the ground
    assert "ground line" in " ".join(views.match_problems("back", FRONT_M, _m(y=60), UP, UP))
    assert "head" in " ".join(views.match_problems("side", FRONT_M, _m(w=140, head=320), UP, UP))
    assert "wide" in " ".join(views.match_problems("side", FRONT_M, _m(w=300), UP, UP))     # a profile is narrower
    assert "wide" in " ".join(views.match_problems("back", FRONT_M, _m(w=120), UP, UP))     # a back is not


def test_colours_must_be_the_fronts():
    odd = re.sub(r"#[0-9a-fA-F]{6}", "#00ff7f", UP)
    assert views.colour_share(UP, UP) == 1.0 and views.colour_share(UP, odd) < views.COLOUR_SHARE
    assert "colours" in " ".join(views.match_problems("side", FRONT_M, _m(w=140), UP, odd))


def test_hidden_parts_may_be_empty_only_where_the_turn_hides_them():
    back = re.sub(r'(<g id="(?:eye-l|eye-r|brows|mouth-closed|mouth-half|mouth-open)"[^>]*>).*?(</g>)', r"\1\2", UP,
                  flags=re.S)
    plain = validate_svg(back)
    assert any("contains no drawn shape" in p for p in plain)
    assert not [p for p in validate_svg(back, empty_ok=set(views.SPECS["back"]["empty"])) if "no drawn shape" in p]
    assert views.SPECS["side"]["empty"] == ("eye-l",) and views.SPECS["three_quarter"]["empty"] == ()


# ------------------------------------------------------------------------------------------------ drawing


def test_every_angle_is_drawn_from_the_front_and_kept(tmp_path, stub):  # noqa: F811
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.calls.clear()
    res = design.ensure_views(bp, CFG, characters=["mohit"], views=views.VIEWS)
    assert sorted(res["done"]) == ["mohit/back", "mohit/side", "mohit/three_quarter"] and not res["failed"]
    labels = {c["vars"]["view_label"] for c in FakeLLM.calls}
    assert labels == {s["label"] for s in views.SPECS.values()}
    assert all(c["name"] == "s4_view_svg" and c["vars"]["front_svg"] == UP for c in FakeLLM.calls)
    got = json.loads(bp.read_text())["characters"][0]["views"]
    for v in views.VIEWS:
        assert got[v]["svg"] == f"characters/mohit_{v}.svg" and (tmp_path / got[v]["svg"]).is_file()
    FakeLLM.calls.clear()
    res = design.ensure_views(bp, CFG, characters=["mohit"], views=views.VIEWS)       # all drawn: nothing to do
    assert FakeLLM.calls == [] and len(res["skipped"]) == 3


def test_a_view_in_other_colours_is_rejected(tmp_path, stub):  # noqa: F811
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.reply = lambda name, v, attempt: re.sub(r"#[0-9a-fA-F]{6}", "#00ff7f", UP)
    res = design.ensure_views(bp, CFG, characters=["mohit"], views=("side",))
    assert "colours" in res["failed"]["mohit/side"]


# ------------------------------------------------------------------------------------------------ the cast step


def test_cast_redraws_one_angle_or_draws_the_missing_ones(story, monkeypatch):  # noqa: F811
    draw_fake(monkeypatch, [])
    cast(story)                                    # fronts only (the fixture leaves the angles out)
    seen: list = []
    monkeypatch.setattr(design, "ensure_views", lambda bp, cfg, characters=None, force=False, notes=None,
                        views=("three_quarter",): seen.append((characters, force, views, notes))
                        or {"done": {}, "failed": {}, "skipped": []})
    monkeypatch.setattr(story_design, "_cast_views", REAL_CAST_VIEWS)
    cast(story, "bigger nose", {"kind": "view", "id": "ravi", "view": "side"})
    assert seen[-1] == (["ravi"], True, ("side",), {"ravi": "bigger nose"})
    cast(story, None, {"kind": "view", "id": "ravi", "view": "all"})
    assert seen[-1] == (["ravi"], False, views.VIEWS, None)
    cast(story)                                    # every front drawn: the missing angles of every character
    assert sorted(seen[-1][0]) == ["mina", "ravi"] and seen[-1][2] == views.VIEWS
    with pytest.raises(ValueError, match="Unknown angle"):
        cast(story, None, {"kind": "view", "id": "ravi", "view": "upside_down"})
    with pytest.raises(KeyError):
        cast(story, None, {"kind": "view", "id": "nobody", "view": "side"})


def test_a_failed_angle_names_the_character_and_the_angle(story, monkeypatch):  # noqa: F811
    draw_fake(monkeypatch, [])
    cast(story)
    monkeypatch.setattr(design, "ensure_views", lambda *a, **k: {"done": {}, "skipped": [],
                                                                  "failed": {"ravi/back": "it would not draw"}})
    monkeypatch.setattr(story_design, "_cast_views", REAL_CAST_VIEWS)
    with pytest.raises(Exception, match="ravi back: it would not draw"):
        cast(story, None, {"kind": "view", "id": "ravi", "view": "back"})


def test_the_design_view_lists_every_drawn_angle(story, monkeypatch):  # noqa: F811
    draw_fake(monkeypatch, [])
    cast(story)
    b = load(story)
    for v in views.VIEWS:
        (story.bdir / f"characters/ravi_{v}.svg").write_text(UP)
        b["characters"][0].setdefault("views", {})[v] = {"svg": f"characters/ravi_{v}.svg"}
    story.bp.write_text(json.dumps(b))
    extras = story_design.design_view(story.id).characters[0].extras
    got = [(e.label, e.ref.view) for e in extras if e.ref.kind == "view"]
    assert got == [("Three-quarter", "three_quarter"), ("Side", "side"), ("Back", "back")]
    assert all(e.src for e in extras if e.ref.kind == "view")
