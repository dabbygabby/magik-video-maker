"""Camera height drawings (decision 0041): set angles from a low or high camera and characters seen from them."""
import json

import pytest

from reelgen import camera_height as ch, design, rig_convert
from tests.test_design import BASE, CFG, FakeLLM, UP, make_bible, set_svg, stub  # noqa: F401 (stub is a fixture)

EYE_SET = set_svg(ground_y="1500")


def hset(ground_y="1500", horizon="500"):
    return set_svg(ground_y=ground_y).replace('<g id="ground" data-ground-y="%s">' % ground_y,
                                              '<g id="ground" data-ground-y="%s" data-horizon-y="%s">' % (ground_y, horizon))


def with_angle(tmp_path, ids=("mohit",)):
    bp = make_bible(tmp_path, ids)
    (tmp_path / "sets").mkdir()
    (tmp_path / "sets" / "forest_wide.svg").write_text(EYE_SET)
    b = json.loads(bp.read_text())
    b["settings"][0]["angles"] = {"wide": {"svg": "sets/forest_wide.svg", "viewbox": [1296, 2304], "ground_y": 1500.0,
                                           "description": "wide"}}
    bp.write_text(json.dumps(b))
    return bp


def spec(h):
    return ch.set_spec({"ground_y": 1500.0}, h, ch.numbers(CFG))


def test_set_height_drawn_and_stored(tmp_path, stub):
    bp = with_angle(tmp_path)
    s = spec("low")
    FakeLLM.reply = lambda n, v, a: hset(f"{s['ground_y']:g}", f"{s['horizon_y']:g}")
    res = design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["low"]})
    assert list(res["done"]) == ["forest/wide/low"] and res["failed"] == {}
    v = FakeLLM.calls[0]["vars"]
    assert FakeLLM.calls[0]["name"] == "s4_set_height" and v["eye_svg"] == EYE_SET and v["change_request"] == ""
    assert v["ground_y"] == f"{s['ground_y']:g}" and "angles" not in v["setting"]
    e = json.loads(bp.read_text())["settings"][0]["angles"]["wide"]["heights"]["low"]
    assert e["svg"] == "sets/forest_wide_low.svg" and e["ground_y"] == pytest.approx(s["ground_y"], abs=1)
    assert e["horizon_y"] == pytest.approx(s["horizon_y"], abs=1) and len(e["from"]) == 12
    assert (tmp_path / "sets" / "forest_wide_low.svg").exists()
    FakeLLM.calls.clear()
    assert design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["low"]})["skipped"] == ["forest/wide/low"]
    assert FakeLLM.calls == []
    design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["low"]}, force=True, notes={"forest/wide/low": "darker"})
    assert "darker" in FakeLLM.calls[0]["vars"]["change_request"]


def test_set_height_high_horizon_note(tmp_path, stub):
    bp = with_angle(tmp_path)
    s = spec("high")
    FakeLLM.reply = lambda n, v, a: hset(f"{s['ground_y']:g}", f"{s['horizon_y']:g}")
    design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["high"]})
    assert ("above the top" in FakeLLM.calls[0]["vars"]["horizon_note"]) == (s["horizon_y"] < 0)


def test_set_height_rejections(tmp_path, stub):
    bp = with_angle(tmp_path)
    s = spec("low")
    FakeLLM.reply = lambda n, v, a: hset(f"{s['ground_y']:g}", "5")        # horizon far off: retried, then fails
    res = design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["low"]})
    assert "data-horizon-y must be" in res["failed"]["forest/wide/low"] and len(FakeLLM.calls) == 1
    assert "heights" not in json.loads(bp.read_text())["settings"][0]["angles"]["wide"]
    FakeLLM.reply = lambda n, v, a: hset(f"{s['ground_y']:g}", f"{s['horizon_y']:g}").replace("#d08a4a", "#00ffff") \
        .replace("#6b4a2e", "#ff00ff").replace("#4a3220", "#00ff00").replace("#1e140d", "#ffff00")
    res = design.ensure_set_heights(bp, CFG, {("forest", "wide"): ["low"]})
    assert "colours are the eye-level angle's" in res["failed"]["forest/wide/low"]
    res = design.ensure_set_heights(bp, CFG, {("forest", "nowhere"): ["low"]})
    assert "no drawing at eye level" in res["failed"]["forest/nowhere/low"]


def with_head(h):
    """measure_svgs stub: a height drawing (marked HEIGHTVIEW) has a head `h` times the source's, nothing else changes."""
    def measure(cfg, svgs, viewboxes=None):
        out = {}
        for k, svg in svgs.items():
            f = h if "HEIGHTVIEW" in svg else 1.0
            out[k] = {"bbox": [185, 100, 230, 790], "parts": {"head": [205, 100, 190 * f, 240 * f], "arm-l": [185, 340, 56, 340],
                                                              "arm-r": [359, 340, 56, 340]}}
        return out
    return measure


MARKED = UP.replace("<svg ", "<svg data-x='HEIGHTVIEW' ", 1)


def test_height_view_drawn_and_head_check(tmp_path, stub, monkeypatch):
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.calls.clear()
    FakeLLM.reply = lambda n, v, a: MARKED
    monkeypatch.setattr(design, "measure_svgs", with_head(0.85))
    res = design.ensure_height_views(bp, CFG, {"mohit": [("front", "low")]})
    assert list(res["done"]) == ["mohit/front@low"]
    v = FakeLLM.calls[0]["vars"]
    assert FakeLLM.calls[0]["name"] == "s4_height_svg" and v["source_svg"] == UP and v["view_label"] == "front view"
    assert v["character"]["id"] == "mohit" and not ({"svg", "rig", "poses", "views", "heights"} & set(v["character"]))
    e = json.loads(bp.read_text())["characters"][0]["heights"]["low"]["front"]
    assert e["svg"] == "characters/mohit_front_low.svg" and e["viewbox"] == [600, 900] and "legs" in e["rig"]
    assert (tmp_path / "characters" / "mohit_front_low.svg").exists()
    # from below a bigger head is rejected; from above it is wanted
    monkeypatch.setattr(design, "measure_svgs", with_head(1.1))
    res = design.ensure_height_views(bp, CFG, {"mohit": [("front", "high"), ("front", "low")]}, force=True)
    assert "should look smaller" in res["failed"]["mohit/front@low"] and "mohit/front@high" in res["done"]
    assert design.ensure_height_views(bp, CFG, {"mohit": [("side", "low")]})["failed"]["mohit/side@low"].startswith("no side")


def test_height_view_joints(tmp_path, stub, monkeypatch):
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    b = json.loads(bp.read_text())
    (tmp_path / "characters" / "mohit_hose.json").write_text("{}")
    b["characters"][0]["hose"] = {"file": "characters/mohit_hose.json"}
    bp.write_text(json.dumps(b))
    FakeLLM.reply = lambda n, v, a: MARKED
    monkeypatch.setattr(design, "measure_svgs", with_head(0.85))
    monkeypatch.setattr(rig_convert, "convert", lambda svg, cfg, cid=None, view="front":
                        {"ok": True, "rig": {"parts": {}}, "legs": True, "problems": [], "notes": ["n"]})
    design.ensure_height_views(bp, CFG, {"mohit": [("front", "low")]})
    e = json.loads(bp.read_text())["characters"][0]["heights"]["low"]["front"]
    assert e["hose"] == {"file": "characters/mohit_front_low_hose.json"} and e["hose_report"]["ok"]
    assert json.loads((tmp_path / "characters" / "mohit_front_low_hose.json").read_text())["drawing_sha1"]
    monkeypatch.setattr(rig_convert, "convert", lambda svg, cfg, cid=None, view="front":
                        {"ok": False, "rig": None, "legs": False, "problems": ["arm broke"], "notes": []})
    design.ensure_height_views(bp, CFG, {"mohit": [("front", "low")]}, force=True)
    e = json.loads(bp.read_text())["characters"][0]["heights"]["low"]["front"]
    assert "hose" not in e and e["hose_report"] == {"ok": False, "problems": ["arm broke"], "notes": []}
    assert not (tmp_path / "characters" / "mohit_front_low_hose.json").exists()


def test_redrawing_a_view_drops_it_from_heights(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    b = json.loads(bp.read_text())
    b["characters"][0]["heights"] = {"low": {"three_quarter": {"svg": "x.svg"}, "side": {"svg": "y.svg"}}}
    bp.write_text(json.dumps(b))
    design.ensure_views(bp, CFG, characters=["mohit"], force=True)
    assert json.loads(bp.read_text())["characters"][0]["heights"]["low"] == {"side": {"svg": "y.svg"}}


def test_heights_planned_and_cost_names(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    FakeLLM.reply = lambda n, v, a: set_svg(ground_y="1500")
    design.ensure_set_angles(bp, CFG, "forest", {"wide": {"brief": "w", "ground_y": 1500, "heights": ["low"]}})
    assert json.loads(bp.read_text())["settings"][0]["angles"]["wide"]["heights_planned"] == ["low"]
    import inspect
    names = inspect.signature(design.llm_cost).parameters["names"].default
    assert {"s4_set_height", "s4_height_svg"} <= set(names)
