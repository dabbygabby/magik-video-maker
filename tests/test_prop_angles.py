"""Prop angles (decision 0034): which side of a prop a shot shows, which drawings a storyboard still needs, drawing
and checking them, and the composer, storyboard preview and kit page using them. No Claude calls, no render."""
import copy
import json
import re
from pathlib import Path
from unittest import mock

import pytest

from reelgen import composer, design
from reelgen import prop_angles as pa
from reelgen.config import load_config

TAXI = {"svg": "props/taxi.svg", "viewbox": [900, 520], "ground": [450, 500], "drawn_from": "side", "drawn_facing": "right",
        "same_all_round": False}
PHONE = {"svg": "props/phone.svg", "viewbox": [120, 220], "ground": [60, 220], "grip": [60, 132], "drawn_from": "front",
         "drawn_facing": "none", "same_all_round": False}
GLASS = {"svg": "props/glass.svg", "viewbox": [100, 140], "ground": [50, 140], "drawn_from": "front",
         "drawn_facing": "none", "same_all_round": True}


# ------------------------------------------------------------------------------------------------ the angles
def test_what_turns_and_how_it_is_drawn():
    assert pa.turns(TAXI) and pa.turns(PHONE) and not pa.turns(GLASS)
    assert not pa.known({"svg": "x"}) and not pa.turns({"svg": "x"})
    assert not pa.turns({**PHONE, "drawn_from": "top"})                    # a sheet seen from above stays a sheet
    assert pa.drawn_deg(TAXI) == 90 and pa.drawn_deg({**TAXI, "drawn_facing": "left"}) == -90
    assert "heading right keeps it as drawn" in pa.drawn_text(TAXI)
    assert pa.drawn_text(GLASS) == "looks the same from every side"


@pytest.mark.parametrize("heading,camera,expect", [
    (None, "front", ("side", "right")),             # parked as drawn
    ("camera", "front", ("front", None)),           # drives towards the camera
    (None, "side", ("front", None)),                # the side camera sees a car parked across the frame head-on
    (None, "reverse", ("side", "left")),            # from behind the place the profile faces the other way
    ("away", "front", ("back", None)),
    (None, "three_quarter", ("three_quarter", "right")),
])
def test_a_free_prop_is_seen_from_its_heading_and_the_camera(heading, camera, expect):
    assert pa.free_view(TAXI, heading, camera) == expect


def test_a_held_prop_turns_with_its_holder():
    assert pa.held_view(PHONE, "front") == ("front", None)
    assert pa.held_view(PHONE, "three_quarter") == ("three_quarter", "right")
    assert pa.held_view(PHONE, "side") == ("side", "right") and pa.held_view(PHONE, "back") == ("back", None)


def test_pick_uses_the_own_drawing_its_mirror_or_a_drawn_view():
    taxi = {**TAXI, "views": {"front": {"svg": "props/taxi_front.svg"}}}
    assert pa.pick(taxi, "side", "right") == (None, False)
    assert pa.pick(taxi, "side", "left") == (None, True)                   # the profile, mirrored
    assert pa.pick(taxi, "front", None) == ("front", False)
    assert pa.pick(taxi, "back", None) == (None, False)                    # not drawn (yet): its own drawing
    assert pa.pick(PHONE, "three_quarter", "left") == (None, False)
    assert pa.pick({**PHONE, "views": {"three_quarter": {"svg": "x"}}}, "three_quarter", "left") == ("three_quarter", True)
    assert pa.pick(GLASS, "side", "left") == (None, True)                  # an older plan's mirror still works
    assert pa.pick(None, None, "left") == (None, True)


def _shots():
    return [
        {"id": "a", "camera_angle": "front", "characters": [{"id": "ravi", "view": "three_quarter", "actions": [
            {"kind": "turn", "t": 1.0, "view": "side"}]}],
         "props": [{"id": "phone", "held_by": "ravi"}, {"id": "taxi"}, {"id": "glass"}]},
        {"id": "b", "camera_angle": "side", "characters": [], "props": [{"id": "taxi"}]},
        {"id": "c", "camera_angle": "front", "characters": [], "props": [{"id": "taxi", "heading": "away"}]},
    ]


def test_needed_lists_only_the_sides_shots_show_that_are_not_drawn():
    lib = {"phone": PHONE, "taxi": {**TAXI, "views": {"back": {"svg": "props/taxi_back.svg"}}}, "glass": GLASS}
    assert pa.candidates(_shots(), lib) == ["phone", "taxi"]
    assert pa.needed(_shots(), lib) == {"phone": ["three_quarter", "side"], "taxi": ["front"]}
    shots = pa.apply(_shots(), lib)
    a, b, c = shots
    assert (a["props"][0]["view"], a["props"][0]["facing"]) == ("three_quarter", "right")     # at the shot's start
    assert a["props"][1]["view"] == "side" and "view" not in a["props"][2]                      # the glass never turns
    assert b["props"][0]["view"] == "front" and c["props"][0]["view"] == "back"


def test_nothing_is_needed_when_every_shot_shows_the_drawn_side():
    shots = [{"id": "a", "camera_angle": "front", "characters": [{"id": "r", "view": "front"}],
              "props": [{"id": "phone", "held_by": "r"}, {"id": "taxi"}]}]
    assert pa.candidates(shots, {"phone": PHONE, "taxi": TAXI}) == []
    assert pa.needed(shots, {"phone": PHONE, "taxi": TAXI}) == {}


# ------------------------------------------------------------------------------------------------ the storyboard
class FakeJob:
    def __init__(self, root: Path, kit: Path | None):
        self.dir, self.bible = root, (str(kit) if kit else None)

    def path(self, rel):
        return self.dir / rel

    def read_json(self, rel):
        return json.loads((self.dir / rel).read_text())

    def write_json(self, rel, d):
        (self.dir / rel).write_text(json.dumps(d))


def _kit(tmp_path) -> tuple[FakeJob, Path]:
    kit, part = tmp_path / "kit", tmp_path / "part"
    for d in (kit / "props", part / "props"):
        d.mkdir(parents=True)
    lib = {"phone": {k: v for k, v in PHONE.items() if not k.startswith(("drawn", "same"))}, "taxi": dict(TAXI)}
    for pid in lib:
        (kit / f"props/{pid}.svg").write_text("<svg/>")
    (kit / "bible.json").write_text(json.dumps({"characters": [], "props": lib}))
    (part / "bible.json").write_text(json.dumps({"characters": [], "props": copy.deepcopy(lib)}))
    return FakeJob(part, kit / "bible.json"), kit / "bible.json"


def test_ensure_looks_at_unknown_props_draws_the_missing_sides_and_brings_them_to_the_part(tmp_path, monkeypatch):
    job, kit = _kit(tmp_path)
    calls = []

    def classify(bp, cfg, pids):
        calls.append(("look", sorted(pids)))
        design._update(bp, lambda b: b["props"]["phone"].update(drawn_from="front", drawn_facing="none", same_all_round=False))
        return {"done": {p: {} for p in pids}, "failed": {}, "skipped": []}

    def draw(bp, cfg, need, force=False, notes=None):
        calls.append(("draw", need))
        for pid, vs in need.items():
            for v in vs:
                (Path(bp).parent / f"props/{pid}_{v}.svg").write_text("<svg/>")
                design._update(bp, lambda b, pid=pid, v=v: b["props"][pid].setdefault("views", {}).update(
                    {v: {"svg": f"props/{pid}_{v}.svg"}}))
        return {"done": {f"{p}/{v}": {} for p, vs in need.items() for v in vs}, "failed": {}, "skipped": []}

    monkeypatch.setattr(design, "classify_props", classify)
    monkeypatch.setattr(design, "ensure_prop_views", draw)
    shots = _shots()
    out = pa.ensure(job, {}, shots, say=lambda m: None)
    assert calls == [("look", ["phone"]), ("draw", {"phone": ["three_quarter", "side"], "taxi": ["front", "back"]})]
    assert out["drawn"] == ["phone/side", "phone/three_quarter", "taxi/back", "taxi/front"] and not out["failed"]
    assert shots[1]["props"][0]["view"] == "front"
    part = job.read_json("bible.json")["props"]
    assert part["taxi"]["views"]["front"]["svg"] == "props/taxi_front.svg" and (job.dir / "props/taxi_front.svg").is_file()
    calls.clear()
    pa.ensure(job, {}, _shots(), say=lambda m: None)                     # all drawn now: nothing to ask
    assert calls == []


def test_ensure_never_fails_the_storyboard(tmp_path, monkeypatch):
    job, _ = _kit(tmp_path)
    monkeypatch.setattr(design, "classify_props", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(design, "ensure_prop_views", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    out = pa.ensure(job, {}, _shots(), say=lambda m: None)
    assert "could not look at it" in out["failed"]["phone"] and "offline" in out["failed"]["taxi/front"]


# ------------------------------------------------------------------------------------------------ drawing a side
MAIN = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 220" data-grip="60 132">'
        '<rect x="20" y="10" width="80" height="210" rx="10" fill="#2a1810"/><rect x="28" y="24" width="64" height="170" fill="#34413f"/></svg>')
EDGE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 220" data-grip="60 132">'
        '<rect x="48" y="10" width="24" height="210" rx="6" fill="#2a1810"/><rect x="52" y="24" width="10" height="170" fill="#34413f"/></svg>')


def test_a_side_is_drawn_from_the_props_own_drawing_and_checked(tmp_path, monkeypatch):
    (tmp_path / "props").mkdir()
    (tmp_path / "props/phone.svg").write_text(MAIN)
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps({"characters": [], "style": "flat", "props": {"phone": dict(PHONE)}}))
    seen = {}

    class LLM:
        def __init__(self, *a, **k):
            pass

        def ask(self, name, variables, validate=None, **k):
            seen.update(name=name, vars=variables)
            for svg in (EDGE.replace("#2a1810", "#00ff7f"), EDGE.replace('height="210"', 'height="80"'), EDGE):
                try:
                    validate({"svg": svg})
                    return {"svg": svg, "notes": ""}
                except ValueError as e:
                    seen.setdefault("errors", []).append(str(e))
            raise AssertionError("no answer passed")

    monkeypatch.setattr(design, "LLM", LLM)
    monkeypatch.setattr(design, "measure_groups", lambda cfg, d: {k: {"bbox": _bbox(v[0]), "groups": {}} for k, v in d.items()})
    res = design.ensure_prop_views(bp, {"model_compose": "m"}, {"phone": ["side", "front"]})
    assert res["done"] == {"phone/side": {"attempts": 3, "kb": pytest.approx(0.2, abs=0.2)}}     # front is its own
    assert seen["name"] == "s4_prop_view_svg" and seen["vars"]["drawn_label"] == "from the front"
    assert seen["vars"]["view_label"] == "from the side, facing right" and "data-grip" in seen["vars"]["anchors"]
    assert "colours" in seen["errors"][0] and "same ground" in seen["errors"][1]
    e = json.loads(bp.read_text())["props"]["phone"]["views"]["side"]
    assert e["svg"] == "props/phone_side.svg" and e["grip"] == [60.0, 132.0]


def _bbox(svg: str) -> list[float]:
    rects = [tuple(float(v) for v in m) for m in re.findall(r'x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg)]
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    return [x0, y0, max(r[0] + r[2] for r in rects) - x0, max(r[1] + r[3] for r in rects) - y0]


def test_classify_saves_what_the_look_said(tmp_path, monkeypatch):
    (tmp_path / "props").mkdir()
    (tmp_path / "props/taxi.svg").write_text(MAIN)
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps({"characters": [], "props": {"taxi": {"svg": "props/taxi.svg", "viewbox": [900, 520]}}}))

    class LLM:
        def __init__(self, *a, **k):
            pass

        def ask(self, name, variables, images=None, **k):
            assert name == "s4_prop_side" and images and Path(images[0]).is_file()
            return {"drawn_from": "side", "drawn_facing": "right", "same_all_round": False, "why": "a car in profile"}

    monkeypatch.setattr(design, "LLM", LLM)
    monkeypatch.setattr("reelgen.looktrace.render.svg_to_png", lambda svg, out, w, h, background="": Path(out).write_bytes(b"png") and Path(out))
    res = design.classify_props(bp, {"model_default": "m"}, ["taxi", "nothing"])
    assert list(res["done"]) == ["taxi"]
    e = json.loads(bp.read_text())["props"]["taxi"]
    assert (e["drawn_from"], e["drawn_facing"], e["same_all_round"]) == ("side", "right", False)


# ------------------------------------------------------------------------------------------------ studio
def test_the_kit_page_lists_each_drawn_side_and_redraws_one(tmp_path, monkeypatch):
    from reelgen.studio import story_design as sd
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps({"characters": [], "props": {"taxi": {**TAXI, "views": {"front": {"svg": "props/taxi_front.svg"}}}}}))
    got = []
    monkeypatch.setattr(design, "ensure_prop_views", lambda bp_, cfg, need, force=False, notes=None:
                        got.append((need, force, notes)) or {"done": {}, "failed": {}, "skipped": []})
    sd._redraw_one(bp, {}, {}, "rounder headlights", {"kind": "prop", "id": "taxi", "view": "front"})
    assert got == [({"taxi": ["front"]}, True, {"taxi/front": "rounder headlights"})]
    with pytest.raises(KeyError):
        sd._redraw_one(bp, {}, {}, None, {"kind": "prop", "id": "bus", "view": "front"})


def test_the_composer_shows_the_side_the_camera_sees(tmp_path):
    from reelgen.job import Job
    from tests.test_composer import PLAN2, _reel, creative2, v2_bible
    job_ = Job.load("lucknow-p1")
    bible = copy.deepcopy(v2_bible(job_))
    pid = next(iter(bible.get("props") or {}), None)
    if pid is None:
        pytest.skip("the fixture bible has no library prop")
    plan = copy.deepcopy(PLAN2)
    shot = next((s for s in plan["shots"] if any(p.get("id") == pid and not p.get("held_by") for p in s.get("props") or [])), None)
    if shot is None:
        pytest.skip("the fixture plan has no free-standing library prop")
    entry = bible["props"][pid]
    entry.update(drawn_from="side", drawn_facing="right", same_all_round=False,
                 views={"front": {"svg": entry["svg"], "viewbox": entry.get("viewbox"), "ground": entry.get("ground")}})
    p = next(p for p in shot["props"] if p.get("id") == pid)
    p.update(view="side", facing="left")
    composer.assemble(job_, load_config(), plan, bible, creative2(plan), tmp_path / "c1")
    html = (tmp_path / "c1/index.html").read_text()
    assert re.search(rf'id="{shot["id"]}-prop-{pid}"[^>]*>\s*<div class="flip left"', html)     # the profile, mirrored
    p.update(view="front", facing=None)
    composer.assemble(job_, load_config(), plan, bible, creative2(plan), tmp_path / "c2")
    html = (tmp_path / "c2/index.html").read_text()
    assert re.search(rf'id="{shot["id"]}-prop-{pid}"[^>]*>\s*<div class="flip">', html)


# ------------------------------------------------------------------------------------------------ orbit shots (0035)
def _orbit_shot(**kw):
    s = {"id": "o", "start": 0.0, "end": 4.0, "camera_angle": "front", "camera": {"type": "orbit_right"},
         "orbit": {"dir": 1, "deg": 90.0, "from_camera": 0.0, "to_camera": 90.0, "to_angle": "side"},
         "characters": [], "props": [{"id": "taxi", "heading": "camera"}, {"id": "glass"}]}
    s.update(kw)
    return s


def test_a_free_turning_prop_gets_orbit_views_as_the_camera_circles_it():
    lib = {"taxi": TAXI, "glass": GLASS}
    (s,) = pa.apply([_orbit_shot()], lib)
    taxi, glass = s["props"]
    assert (taxi["view"], taxi["facing"]) == ("front", None)
    assert [(v["view"], v["facing"]) for v in taxi["orbit_views"]] == [("three_quarter", "left"), ("side", "left")]
    ts = [v["t"] for v in taxi["orbit_views"]]
    assert ts[0] == pytest.approx(4 * 0.35355, abs=0.02) and ts[1] == pytest.approx(4 * 0.64645, abs=0.02)
    assert "orbit_views" not in glass and "view" not in glass                 # a glass never turns


def test_a_prop_without_a_change_gets_no_orbit_views_and_a_later_apply_clears_stale_ones():
    lib = {"taxi": TAXI}
    s = _orbit_shot(orbit={"dir": 1, "deg": 10.0, "from_camera": 0.0, "to_camera": 10.0, "to_angle": None})
    s["props"] = [{"id": "taxi", "heading": "camera", "orbit_views": [{"t": 1, "view": "side", "facing": "left"}]}]
    (out,) = pa.apply([s], lib)
    assert "orbit_views" not in out["props"][0]


def test_the_start_view_follows_the_camera_after_an_orbit():
    s = _orbit_shot(camera={"type": "static"}, camera_deg=90.0)
    del s["orbit"]
    (out,) = pa.apply([s], {"taxi": TAXI})
    assert (out["props"][0]["view"], out["props"][0]["facing"]) == ("side", "left")
    assert "orbit_views" not in out["props"][0]


def test_needed_and_candidates_include_orbit_views():
    lib = {"taxi": TAXI, "glass": GLASS}
    s = _orbit_shot()
    s["props"] = [{"id": "taxi", "heading": "camera"}]
    assert pa.candidates([s], lib) == ["taxi"]
    assert pa.needed([s], lib) == {"taxi": ["front", "three_quarter"]}       # the side is its own drawing
    pa.apply([s], lib)
    assert pa.needed([s], lib) == {"taxi": ["front", "three_quarter"]}
    only_static = _orbit_shot(camera_angle="front")
    del only_static["orbit"]
    only_static["props"] = [{"id": "taxi"}]
    assert pa.candidates([only_static], lib) == []
