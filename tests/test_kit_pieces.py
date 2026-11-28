"""The kit step in pieces (plan, sets and props, one character's extras), the cast drawn from the bible alone,
drawing only what a plan uses, the bible lock across threads and processes, and the repairs made in code instead
of a redraw. No Claude, no Chrome."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_studio_design import SVG, Kit, bible, drawn_cast, kit, load, plan, story  # noqa: F401 - fixtures
from test_studio_stories import env  # noqa: F401 - a fixture

from reelgen import design, svgkit
from reelgen.studio import stories, story_design

ROOT = Path(__file__).resolve().parents[1]
CFG = {"model_compose": "m"}


def _raw(s):
    return stories.load_raw(s.id)


def _kit_state(s) -> dict:
    b = load(s)
    files = sorted(str(p.relative_to(s.bdir)) for p in s.bdir.rglob("*.svg"))
    spec = json.loads((s.bdir / "design_spec.json").read_text())
    return {"bible": {k: b.get(k) for k in ("characters", "settings", "props")}, "files": files, "spec": spec}


def _reset_kit(s, cast_bible: dict) -> None:
    s.bp.write_text(json.dumps(cast_bible))
    for name in ("design_spec.json", "design_plan.json", "design_todo.json"):
        (s.bdir / name).unlink(missing_ok=True)
    for sub in ("sets", "props"):
        for p in (s.bdir / sub).glob("*.svg"):
            p.unlink()
    for p in (s.bdir / "characters").glob("*_*.svg"):
        p.unlink()


# ------------------------------------------------------------------------------- the split kit step


def test_the_pieces_make_the_same_kit_as_run_kit(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    cast_bible = load(story)
    k = Kit(story, monkeypatch, plan())
    kit(story)
    whole = _kit_state(story)
    calls = dict(k.calls)

    _reset_kit(story, cast_bible)
    k.calls.clear()
    raw = _raw(story)
    spec = story_design.plan_kit(raw, CFG, None, lambda t: None)
    assert spec == whole["spec"]
    story_design.draw_sets_props(raw, CFG, lambda t: None)
    assert set(k.calls) == {"props", "angles:shop", "angles:home"}
    for c in cast_bible["characters"]:
        story_design.draw_character_extras(raw, CFG, c["id"], lambda t: None)
    assert _kit_state(story) == whole and set(k.calls) == set(calls)
    assert json.loads((story.bdir / "design_todo.json").read_text()) == {"angles": {}, "props": [], "views": [], "poses": {}}


def test_sets_and_props_need_no_cast_and_extras_need_only_their_front(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    b = load(story)
    b["characters"][1].pop("svg")           # mina not drawn
    story.bp.write_text(json.dumps(b))
    k = Kit(story, monkeypatch, plan(poses=[{"character": "ravi", "pose": "sitting", "brief": "on a stool"},
                                            {"character": "mina", "pose": "lying", "brief": "asleep"}]))
    raw = _raw(story)
    story_design.plan_kit(raw, CFG, None, lambda t: None)
    story_design.draw_sets_props(raw, CFG, lambda t: None, only=("sets",))
    assert set(k.calls) == {"angles:shop", "angles:home"}
    story_design.draw_sets_props(raw, CFG, lambda t: None)
    assert set(k.calls) == {"angles:shop", "angles:home", "props"} and k.calls["props"]["props"].keys() == {"coin"}
    story_design.draw_character_extras(raw, CFG, "ravi", lambda t: None)
    assert k.calls["pose:ravi"]["poses"] == ("sitting",)
    with pytest.raises(ValueError, match="Draw Mina first"):
        story_design.draw_character_extras(raw, CFG, "mina", lambda t: None)
    # nothing is drawn twice once drawn
    k.calls.clear()
    story_design.draw_sets_props(raw, CFG, lambda t: None)
    story_design.draw_character_extras(raw, CFG, "ravi", lambda t: None)
    assert k.calls == {}


def test_a_failed_redraw_stays_to_do_until_it_is_drawn(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    k = Kit(story, monkeypatch, plan())
    kit(story)
    k.plan = plan(angles=[{**plan()["angles"][0], "brief": "y" * 450}, plan()["angles"][1]])
    k.fail["angles:shop"] = {"wide": "too bright"}
    with pytest.raises(Exception, match="too bright"):
        kit(story)
    k.fail.clear()
    k.calls.clear()
    kit(story)                       # the same plan again: the angle that failed its redraw is drawn now
    assert set(k.calls) == {"angles:shop"}
    k.calls.clear()
    kit(story)
    assert k.calls == {}


def test_two_pieces_at_once_lose_no_bible_update(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    raw = _raw(story)
    Kit(story, monkeypatch, plan())
    story_design.plan_kit(raw, CFG, None, lambda t: None)
    real_update = design._update

    def slow_update(bp, fn):          # read, wait, write: two writers without a lock would overwrite each other
        def slow(b):
            time.sleep(0.02)
            fn(b)
        real_update(bp, slow)

    monkeypatch.setattr(design, "_update", slow_update)

    def many(key):
        def fake(bp, cfg, *a, **kw):
            for i in range(15):
                design._update(bp, lambda b, i=i: b.setdefault("marks", {}).__setitem__(f"{key}{a[:1]}{i}", i))
            return {"done": {}, "failed": {}, "skipped": []}
        return fake

    monkeypatch.setattr(design, "ensure_set_angles", many("set"))
    monkeypatch.setattr(design, "ensure_props", many("prop"))
    monkeypatch.setattr(design, "ensure_views", many("view"))
    monkeypatch.setattr(design, "ensure_pose_drawings", many("pose"))
    ts = [threading.Thread(target=story_design.draw_sets_props, args=(raw, CFG, lambda t: None)),
          threading.Thread(target=story_design.draw_character_extras, args=(raw, CFG, "ravi", lambda t: None))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    marks = load(story)["marks"]
    assert len(marks) == 15 * 5          # two set jobs, props, the view and the poses
    assert "ravi" in [c["id"] for c in load(story)["characters"]]


WRITER = """
import json, sys
sys.path.insert(0, sys.argv[1])
from reelgen import design
bp, tag = sys.argv[2], sys.argv[3]
for i in range(40):
    design._update(bp, lambda b, i=i: b.setdefault("marks", {}).__setitem__(f"{tag}{i}", i))
"""


def test_bible_updates_from_other_processes_are_not_lost(tmp_path):
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps(bible()))
    procs = [subprocess.Popen([sys.executable, "-c", WRITER, str(ROOT), str(bp), tag]) for tag in "abc"]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    marks = json.loads(bp.read_text())["marks"]
    assert len(marks) == 120 and not list(tmp_path.glob("*.tmp"))


# ------------------------------------------------------------------------------- the cast from the bible alone


def test_the_cast_is_drawn_from_the_bible_alone(story, monkeypatch):
    from test_studio_design import draw_fake
    (story.bdir.parent / story.id / "script.json").unlink()           # no words yet
    calls, seen = [], []
    draw_fake(monkeypatch, calls)
    views_called = []
    monkeypatch.setattr(story_design, "_cast_views", lambda *a, **kw: views_called.append(kw))
    story_design.draw_cast(_raw(story), CFG, lambda t: None, on_drawn=seen.append)
    assert sorted(seen) == ["mina", "ravi"] and len(calls) == 2 and views_called == []
    assert all((story.bdir / c["svg"]).is_file() for c in load(story)["characters"])
    story_design.draw_cast(_raw(story), CFG, lambda t: None)
    assert len(calls) == 2                                              # nothing drawn twice


# ------------------------------------------------------------------------------- drawing only what a plan uses


def test_ensure_for_plan_draws_only_what_is_missing(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    k = Kit(story, monkeypatch, plan(poses=[], views=[]))
    raw = _raw(story)
    story_design.plan_kit(raw, CFG, None, lambda t: None)
    story_design.draw_sets_props(raw, CFG, lambda t: None, only=("props",))
    b = load(story)
    b["characters"][0]["views"]["three_quarter"] = {"svg": "characters/ravi_three_quarter.svg"}
    story.bp.write_text(json.dumps(b))
    (story.bdir / "characters/ravi_three_quarter.svg").write_text(SVG)
    k.calls.clear()
    needs = {"characters": [("ravi", "standing", "front"), ("ravi", "standing", "three_quarter"),
                            ("ravi", "standing", "side"), ("mina", "kneeling", "front"), ("mina", "kneeling", "front")],
             "props": ["coin", "lamp"], "sets": [("shop", "wide"), ("shop", "nope")]}
    out = story_design.ensure_for_plan(raw, CFG, needs, lambda t: None)
    assert set(k.calls) == {"views", "pose:mina", "angles:shop"}
    assert k.calls["views"]["characters"] == ["ravi"] and k.calls["views"]["views"] == ("side",)
    assert k.calls["pose:mina"]["poses"] == ("kneeling",) and list(k.calls["angles:shop"]["angles"]) == ["wide"]
    assert sorted(out["drawn"]) == ["mina kneeling", "ravi side", "the shop wide angle"]
    assert set(out["failed"]) == {"prop lamp", "the shop nope angle"} and "prop coin" in out["had"]
    spec = json.loads((story.bdir / "design_spec.json").read_text())
    assert spec["poses"]["mina"] == ["kneeling"] and spec["pose_briefs_by_char"]["mina"]["kneeling"]
    k.calls.clear()
    out = story_design.ensure_for_plan(raw, CFG, {"characters": [("mina", "kneeling", "front")],
                                                  "sets": [("shop", "wide")]}, lambda t: None)
    assert k.calls == {} and out["drawn"] == [] and len(out["had"]) == 2


def test_ensure_for_plan_reports_a_failure_and_goes_on(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    k = Kit(story, monkeypatch, plan(poses=[], views=[]))
    raw = _raw(story)
    story_design.plan_kit(raw, CFG, None, lambda t: None)
    k.fail["angles:home"] = {"room": "too bright"}
    out = story_design.ensure_for_plan(raw, CFG, {"sets": [("home", "room"), ("shop", "wide")]}, lambda t: None)
    assert out["failed"] == {"the home room angle": "too bright"} and out["drawn"] == ["the shop wide angle"]


# ------------------------------------------------------------------------------- repairs instead of redraws

ARMS = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">'
        '<g id="body" data-pivot="300 600"><g id="arm-l" data-pivot="240 380"><path d="M240 380 L226 600"/>'
        '<circle cx="226" cy="612" r="18"/><circle cx="238" cy="390" r="10"/></g>'
        '<g id="arm-r" data-pivot="360 380" transform="translate(10 0)"><path d="M360 380 L370 600"/>'
        '<ellipse cx="370" cy="612" rx="16" ry="20"/><g id="phone"><circle cx="380" cy="700" r="5"/></g></g>'
        '<g id="arm-x"/></g></svg>')


def test_a_missing_data_hand_is_set_at_the_hand():
    assert svgkit.validate_rig_extras(ARMS) == [p for p in svgkit.validate_rig_extras(ARMS) if "leg" in p] + [
        '#arm-l needs data-hand="x y" (the palm centre; got None)',
        '#arm-r needs data-hand="x y" (the palm centre; got None)']
    fixed, notes = svgkit.add_missing_hands(ARMS)
    assert not [p for p in svgkit.validate_rig_extras(fixed) if "data-hand" in p] and len(notes) == 2
    hands = svgkit.rig_anchors(fixed)["hands"]
    assert hands == {"l": [226.0, 612.0], "r": [380.0, 612.0]}      # the held phone is not the hand; transforms apply
    assert svgkit.add_missing_hands(fixed) == (fixed, [])            # an arm that has one keeps it
    assert fixed.replace(' data-hand="226 612"', "").replace(' data-hand="380 612"', "") == ARMS


def test_draw_repairs_hands_and_passes_the_repaired_svg_on(monkeypatch):
    class FakeLLM:
        def ask(self, name, variables, **kw):
            self.kw = kw
            data = {"svg": ARMS, "notes": ""}
            kw["validate"](data)
            return data

    llm = FakeLLM()
    seen = []
    svg, n, _, _ = design._draw(llm, CFG, "s4_character_svg", {},
                                lambda s: (seen.append(s) or [p for p in svgkit.validate_rig_extras(s) if "hand" in p], None))
    assert 'data-hand="226 612"' in svg and seen == [svg] and n == 1
    assert llm.kw["effort"] == "high" and llm.kw["model"] == "m" and llm.kw["max_tokens"] == 32000
    svg, _, _, _ = design._draw(llm, CFG, "s4_prop_svg", {}, lambda s: ([], None))
    assert svg == ARMS                                              # other kinds are not touched


def _set_svg(fg_left: str, fg_right: str = "") -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304"><g id="sky"><rect width="9" height="9"/></g>'
            f'<g id="fg-left">{fg_left}</g><g id="fg-right">{fg_right}</g></svg>')


def test_a_foreground_edge_a_little_too_wide_is_narrowed_to_fit():
    svg = _set_svg('<g><path d="M0 0 L238 0 L238 900 Z"/></g><rect x="0" y="0" width="10" height="10"/>',
                   '<path d="M1050 0 L1296 0 L1296 900 Z"/>')
    boxes = {"fg-left": [0, 0, 238, 900], "fg-right": [1050, 0, 246, 900]}
    assert len(svgkit.fg_confinement_problems(boxes)) == 2
    fixed, new, notes = svgkit.fit_fg(svg, boxes)
    assert svgkit.fg_confinement_problems(new) == [] and len(notes) == 2
    assert new["fg-left"][0] == 0 and new["fg-left"][0] + new["fg-left"][2] <= 233.28
    assert new["fg-right"][0] + new["fg-right"][2] == pytest.approx(1296)
    assert svgkit.validate_set_svg(fixed) == svgkit.validate_set_svg(svg)
    assert '<g id="fg-left"><g transform="matrix(0.98 0 0 1 0 0)"><g><path' in fixed
    assert fixed.count("<g") == fixed.count("</g>")
    k = float(fixed.split('id="fg-right"><g transform="matrix(')[1].split(" ")[0])
    assert 1296 - k * 246 >= 1296 - 233.28 - 1e-6
    # too far over: left for the model
    far = {"fg-left": [0, 0, 300, 900]}
    assert svgkit.fit_fg(svg, far)[0] == svg


def test_set_check_uses_the_narrowed_drawing(tmp_path, monkeypatch):
    """ensure_set_angles' check: a recorded failure ("#fg-left reaches x=238") now passes with the narrowed svg."""
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps(bible()))
    svg = _set_svg('<path d="M0 0 L238 0 L238 900 Z"/>').replace('<g id="fg-left">', '<g id="far"><rect width="1" height="1"/></g>'
                                                                 '<g id="mid"><rect width="1" height="1"/></g>'
                                                                 '<g id="ground" data-ground-y="1300"><rect width="1" height="1"/></g>'
                                                                 '<g id="fg-left">')
    assert svgkit.validate_set_svg(svg) == []
    monkeypatch.setattr(design, "measure_groups", lambda cfg, items: {k: {"groups": {"fg-left": [0, 0, 238, 900]}}
                                                                      for k in items})
    monkeypatch.setattr(design, "band_luma", lambda *a: 0.1)
    monkeypatch.setattr(design.styles, "render_tokens", lambda b: {"caption_band_dark": True})
    monkeypatch.setattr(design.styles, "section", lambda *a: "")
    monkeypatch.setattr(design.styles, "direction", lambda b: None)
    monkeypatch.setattr(design, "LLM", lambda cfg, d: object())
    got = {}

    def fake_draw(llm, cfg, name, variables, check):
        out = check(svg)
        got["out"] = out
        return out[2], 1, out[1], ""

    monkeypatch.setattr(design, "_draw", fake_draw)
    res = design.ensure_set_angles(bp, CFG, "shop", angles={"wide": {"brief": "b", "ground_y": 1300}})
    assert res["failed"] == {} and got["out"][0] == [] and "matrix(" in (tmp_path / "sets/shop_wide.svg").read_text()


def test_a_prop_too_small_in_the_plan_is_clamped():
    p = plan(props=[{"id": "chalk", "name": "Chalk", "brief": "y" * 130, "width": 200, "height": 30, "grip": ""},
                    {"id": "nail_cutter", "name": "N", "brief": "y" * 130, "width": 120, "height": 50, "grip": ""}])
    with pytest.raises(ValueError, match="height 30 must be between 60 and 700"):
        story_design.plan_validator(bible())(json.loads(json.dumps(p)))
    notes = story_design.repair_plan(p)
    story_design.plan_validator(bible())(p)
    assert [x["height"] for x in p["props"]] == [60, 60] and len(notes) == 2


# ------------------------------------------------------------------------------- effort and model per kind


def test_draw_call_settings_default_to_today():
    assert design.draw_call({"model_compose": "opus"}, "s4_set_angle") == {"model": "opus", "effort": "high",
                                                                            "max_tokens": 32000}
    assert design.draw_call({"model_compose": "opus"}, "s4_pose_svg")["max_tokens"] == 64000
    cfg = {"model_compose": "opus", "draw_effort": {"prop_svg": "medium", "default": "high"},
           "draw_model": {"view_svg": "sonnet"}}
    assert design.draw_call(cfg, "s4_prop_svg")["effort"] == "medium"
    assert design.draw_call(cfg, "s4_set_angle")["effort"] == "high"
    assert design.draw_call(cfg, "s4_view_svg")["model"] == "sonnet"
    assert design.draw_call(cfg, "s4_prop_svg")["model"] == "opus"
