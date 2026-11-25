"""Floppy parts on existing casts (animation principle: drag): design.ensure_drag_parts, the Cast step item "drag",
the design view and the appeal check. No Claude, no Chrome (the drawing LLM, the measurements, the pixel diff and the
side view's rig conversion are stubbed; the checks on the SVG text are the real ones)."""
from __future__ import annotations

import json

import pytest
from test_design import BASE, CFG, UP, FakeLLM, make_bible, stub  # noqa: F401 - stub is a fixture
from test_studio_design import cast, load, story  # noqa: F401 - story is a fixture
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import design, scriptgen
from reelgen.job import StageError
from reelgen.studio import story_design
from reelgen.svgkit import drag_parts

HAIR = '<path d="M185 190 Q190 85 300 80 Q410 85 415 190 Q380 130 300 125 Q220 130 185 190 Z" fill="#e8e1d6"/>'
assert HAIR in UP


def wrapped(svg: str = UP, attrs: str = 'id="hair-back" data-drag="0.6" data-pivot="300 100"') -> str:
    """The drawing with its hair shape wrapped in a floppy group: nothing else changed."""
    return svg.replace(HAIR, f"<g {attrs}>{HAIR}</g>")


def setup_char(tmp_path, views=("three_quarter", "side")):
    bp = make_bible(tmp_path, ("mohit",))
    (tmp_path / "characters" / "mohit.svg").write_text(UP)
    b = json.loads(bp.read_text())
    c = b["characters"][0]
    c["views"] = {"front": {"svg": "characters/mohit.svg"}}
    for v in views:
        (tmp_path / "characters" / f"mohit_{v}.svg").write_text(UP)
        c["views"][v] = {"svg": f"characters/mohit_{v}.svg", "viewbox": [600, 900]}
    bp.write_text(json.dumps(b))
    return bp


@pytest.fixture()
def rigs(monkeypatch):
    seen = []
    monkeypatch.setattr(design, "rig_view", lambda bp, cfg, cid, view, force=False: seen.append((cid, view, force)))
    return seen


def test_marks_the_front_and_views_without_changing_the_look(tmp_path, stub, rigs):
    bp = setup_char(tmp_path)
    FakeLLM.reply = lambda n, v, a: wrapped()
    re_rigged = []
    res = design.ensure_drag_parts(bp, CFG, "mohit", rig_front=re_rigged.append)
    assert res["failed"] == {} and set(res["done"]) == {"front", "three_quarter", "side"}
    assert res["done"]["front"]["parts"] == ["hair-back"] and res["done"]["front"]["attempts"] == 1
    # the front was backed up once, rewritten, and re-rigged from the new drawing
    assert (tmp_path / "characters" / "mohit.pre-drag.svg").read_text() == UP
    assert drag_parts((tmp_path / "characters" / "mohit.svg").read_text())[0]["id"] == "hair-back"
    assert re_rigged == [wrapped()]
    # each call: s4_drag_parts with the labels the prompt needs
    calls = {c["vars"]["view_label"]: c["vars"] for c in FakeLLM.calls}
    assert all(c["name"] == "s4_drag_parts" for c in FakeLLM.calls)
    assert calls["front view"]["front_parts"] == "none yet"
    assert calls["side view (a profile)"]["front_parts"] == "hair-back (0.6)" and "three-quarter view" in calls
    b = json.loads(bp.read_text())["characters"][0]
    assert b["drag"]["parts"] == ["hair-back"] and b["drag"]["views"] == {"three_quarter": ["hair-back"], "side": ["hair-back"]}
    assert b["drag"]["failed"] == {} and b["views"]["front"]["rig"]["drag"][0]["id"] == "hair-back"
    assert b["views"]["side"]["rig"]["drag"][0]["drag"] == 0.6
    assert ("mohit", "side", True) in rigs and all(v == "side" for _, v, _f in rigs)   # only the side view carries joints


def test_rejects_a_changed_look_and_a_broken_contract(tmp_path, stub, rigs, monkeypatch):
    bp = setup_char(tmp_path, views=())
    # a colour changed: the picture no longer matches
    monkeypatch.setattr(design, "image_diff", lambda cfg, a, b, vb=None, **k: {"diff": 0.0 if "#e8e1d6" in b else 0.3})
    FakeLLM.reply = lambda n, v, a: wrapped().replace("#e8e1d6", "#ff0000")
    with pytest.raises(StageError, match="no longer looks like"):
        design.ensure_drag_parts(bp, CFG, "mohit")
    assert (tmp_path / "characters" / "mohit.svg").read_text() == UP and not (tmp_path / "characters" / "mohit.pre-drag.svg").exists()
    assert "no longer" in json.loads(bp.read_text())["characters"][0]["drag"]["failed"]["front"]
    # a floppy part that breaks the contract (data-drag out of range) is sent back with the reason
    FakeLLM.reply = lambda n, v, a: wrapped(attrs='id="hair-back" data-drag="7" data-pivot="300 100"')
    with pytest.raises(StageError, match="data-drag"):
        design.ensure_drag_parts(bp, CFG, "mohit")
    # ... and a retry that fixes it is accepted
    FakeLLM.reply = lambda n, v, a: wrapped(attrs='id="hair-back" data-drag="7" data-pivot="300 100"') if a == 0 else wrapped()
    assert design.ensure_drag_parts(bp, CFG, "mohit")["done"]["front"]["attempts"] == 2
    # a moved pivot is caught too
    FakeLLM.reply = lambda n, v, a: wrapped().replace('data-pivot="215 365"', 'data-pivot="250 365"')
    with pytest.raises(StageError, match="arm-l data-pivot changed"):
        design.ensure_drag_parts(bp, CFG, "mohit")


def test_a_failing_view_keeps_its_old_drawing_and_says_why(tmp_path, stub, rigs):
    bp = setup_char(tmp_path, views=("side",))
    FakeLLM.reply = lambda n, v, a: (wrapped(attrs='id="hair-back" data-drag="9" data-pivot="300 100"')
                                     if v["view_label"].startswith("side") else wrapped())
    res = design.ensure_drag_parts(bp, CFG, "mohit")
    assert "side" in res["failed"] and "data-drag" in res["failed"]["side"] and res["done"]["front"]
    assert (tmp_path / "characters" / "mohit_side.svg").read_text() == UP
    d = json.loads(bp.read_text())["characters"][0]["drag"]
    assert d["parts"] == ["hair-back"] and d["failed"]["side"] and "side" not in d["views"]
    assert rigs == []                      # a view that failed is not re-rigged


def test_nothing_floppy_leaves_the_drawing_alone(tmp_path, stub, rigs):
    bp = setup_char(tmp_path, views=())
    FakeLLM.reply = lambda n, v, a: UP
    res = design.ensure_drag_parts(bp, CFG, "mohit", rig_front=lambda svg: pytest.fail("no change, no re-rig"))
    assert res["done"]["front"]["parts"] == [] and not (tmp_path / "characters" / "mohit.pre-drag.svg").exists()
    assert json.loads(bp.read_text())["characters"][0]["drag"]["parts"] == []


def test_the_creators_note_reaches_the_prompt_and_the_backup_is_kept(tmp_path, stub, rigs):
    bp = setup_char(tmp_path, views=())
    FakeLLM.reply = lambda n, v, a: wrapped()
    design.ensure_drag_parts(bp, CFG, "mohit", note="only the hair")
    assert FakeLLM.calls[0]["vars"]["character"]["change_request"] == "only the hair"
    FakeLLM.reply = lambda n, v, a: wrapped(attrs='id="hair-back" data-drag="0.3" data-pivot="300 100"')
    design.ensure_drag_parts(bp, CFG, "mohit")           # again: the very first drawing stays the backup
    assert (tmp_path / "characters" / "mohit.pre-drag.svg").read_text() == UP


def test_char_rig_records_floppy_parts():
    assert design.char_rig(UP, {"bbox": [0, 0, 1, 1]})["drag"] == []
    assert design.char_rig(wrapped(), {"bbox": [0, 0, 1, 1]})["drag"][0]["id"] == "hair-back"


def test_turned_view_and_new_drawing_checks_include_floppy_parts():
    from reelgen.studio import drawing
    bad = wrapped(attrs='id="hair-back" data-drag="0.6"')       # no pivot
    assert any("data-pivot" in p for p in design.drag_problems(bad))
    assert design.drag_problems(wrapped()) == []


# ------------------------------------------------------------------------------------------ the Cast step
def test_cast_step_drag_item_runs_the_redraw_and_re_rigs(story, monkeypatch):    # noqa: F811
    (story.bdir / "characters").mkdir()
    b = load(story)
    for c in b["characters"]:
        c["svg"] = f"characters/{c['id']}.svg"
        (story.bdir / c["svg"]).write_text(UP)
    story.bp.write_text(json.dumps(b))
    calls, rigged = [], []

    def fake(bp, cfg, cid, note=None, rig_front=None):
        calls.append((cid, note))
        rig_front("<svg/>")
        return {"done": {"front": {"parts": ["hair-back"]}}, "failed": {}}

    monkeypatch.setattr(design, "ensure_drag_parts", fake)
    monkeypatch.setattr(story_design, "_rig_again", lambda bp, cfg, cid, svg: rigged.append(cid))
    steps = []
    story_design.run_cast(__import__("reelgen.studio.stories", fromlist=["x"]).load_raw(story.id), {"model_compose": "m"},
                          "n", {"kind": "drag", "id": "ravi"}, steps.append)
    assert calls == [("ravi", "n")] and rigged == ["ravi"] and steps == ["Marking Ravi's floppy parts"]
    calls.clear()
    cast(story, None, {"kind": "drag", "id": "all"})
    assert [c for c, _ in calls] == ["ravi", "mina"]
    with pytest.raises(KeyError):
        cast(story, None, {"kind": "drag", "id": "nobody"})
    # a failed view is reported, not hidden
    monkeypatch.setattr(design, "ensure_drag_parts",
                        lambda *a, **k: {"done": {}, "failed": {"side": "the look changed"}})
    with pytest.raises(StageError, match="side: the look changed"):
        cast(story, None, {"kind": "drag", "id": "ravi"})


def test_rig_again_keeps_a_hand_made_rigs_stances(story, monkeypatch):    # noqa: F811
    from reelgen import rig as rigmod
    (story.bdir / "characters").mkdir()
    b = load(story)
    ravi = b["characters"][0]
    ravi["svg"] = "characters/ravi.svg"
    (story.bdir / ravi["svg"]).write_text(UP)
    from pathlib import Path
    base = json.loads((Path(__file__).parent / "fixtures/rig/arjun_rig.json").read_text())
    base.pop("stances", None)
    old = {**base, "stances": {"sitting": {"pose": {"body_x": 0, "body_y": 40}}}}
    (story.bdir / "characters/ravi_hose.json").write_text(json.dumps(old))
    ravi["hose"] = {"file": "characters/ravi_hose.json", "stances": ["sitting"]}
    story.bp.write_text(json.dumps(b))
    new = dict(base)                                          # what a conversion makes: standing only

    def fake_rig(bp, cfg, cid, svg):
        (bp.parent / "characters/ravi_hose.json").write_text(json.dumps(new))
        story_design._set_hose(bp, cid, "characters/ravi_hose.json", new, {"ok": True, "problems": [], "notes": []})

    monkeypatch.setattr(story_design, "_rig_drawn", fake_rig)
    story_design._rig_again(story.bp, {}, "ravi", UP)
    assert "sitting" in rigmod.load(story.bdir / "characters/ravi_hose.json")["stances"]
    assert load(story)["characters"][0]["hose"]["stances"] == ["sitting"]
    # no rig before: nothing is rigged
    monkeypatch.setattr(story_design, "_rig_drawn", lambda *a: pytest.fail("had no joints"))
    story_design._rig_again(story.bp, {}, "mina", UP)


def test_design_view_reports_floppy_parts(story):    # noqa: F811
    b = load(story)
    b["characters"][0]["drag"] = {"parts": ["hair-back", "dupatta"], "views": {"side": ["hair-back", "tail"]},
                                  "failed": {"back": "the look changed\nsecond line"}, "notes": []}
    b["characters"][1]["views"] = {"front": {"rig": {"drag": [{"id": "ponytail", "drag": 0.6}]}}}
    story.bp.write_text(json.dumps(b))
    d = story_design.design_view(story.id)
    ravi, mina = d.characters
    assert ravi.drag_parts == ["hair-back", "dupatta", "tail"] and ravi.drag_checked and ravi.drag_note == "the look changed second line"
    assert mina.drag_parts == ["ponytail"] and not mina.drag_checked and mina.drag_note is None and d.alike == []
    b["cast_check"] = {"alike": [{"a": "ravi", "b": "mina", "overlap": 0.9, "text": "Ravi and Mina look alike"}]}
    story.bp.write_text(json.dumps(b))
    assert story_design.design_view(story.id).alike == ["Ravi and Mina look alike"]


# ------------------------------------------------------------------------------------------- appeal check
def test_cast_check_is_stored_only_when_the_rule_is_published(story, monkeypatch):    # noqa: F811
    from reelgen import appeal
    (story.bdir / "characters").mkdir()
    b = load(story)
    for c in b["characters"]:
        c["svg"] = f"characters/{c['id']}.svg"
        (story.bdir / c["svg"]).write_text(UP)
    story.bp.write_text(json.dumps(b))
    seen = {}

    def fake(svgs, cfg=None, names=None):
        seen.update(svgs=sorted(svgs), names=names)
        return {"limit": 0.85, "pairs": [], "alike": [{"a": "ravi", "b": "mina", "overlap": 0.9, "text": "alike"}]}

    monkeypatch.setattr(appeal, "cast_overlaps", fake)
    monkeypatch.setattr(scriptgen, "strengths_of", lambda cfg, kind=None: {"cast.distinct-silhouettes": "should"})
    monkeypatch.setattr(scriptgen, "rule_on", lambda s, rid: False)
    story_design._check_cast(story.bp, {})
    assert "cast_check" not in load(story) and seen == {}
    monkeypatch.setattr(scriptgen, "rule_on", lambda s, rid: rid in s)
    story_design._check_cast(story.bp, {})
    cc = load(story)["cast_check"]
    assert cc["alike"][0]["text"] == "alike" and cc["at"] and seen["names"] == {"ravi": "Ravi", "mina": "Mina"}
    # a check that blows up never fails the step; it records why
    monkeypatch.setattr(appeal, "cast_overlaps", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no browser")))
    story_design._check_cast(story.bp, {})
    assert load(story)["cast_check"]["error"] == "no browser"
