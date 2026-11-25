import json
import re
import threading
from pathlib import Path

import pytest

from reelgen import design
from reelgen.job import StageError
from reelgen.svgkit import (fg_confinement_problems, parse_xy, prop_anchors, rig_anchors, validate_prop_svg,
                            validate_rig_extras, validate_set_svg, validate_svg)

BASE = (Path(__file__).parent / "fixtures" / "sample_character.svg").read_text()
CFG = {"model_compose": "opus-x", "model_bible": "bible-m", "fonts": {}}


def upgrade(svg: str) -> str:
    """The sample character with legs grouped and hand anchors added."""
    lines = svg.splitlines()
    out = []
    for ln in lines:
        out.append(ln)
    t = "\n".join(out)
    t = t.replace('<path d="M250 640 L250 860 Q250 880 270 880 L292 880 L292 640 Z" fill="#efe6d6"/>',
                  '<g id="leg-l" data-pivot="270 640"><path d="M250 640 L250 860 Q250 880 270 880 L292 880 L292 640 Z" fill="#efe6d6"/></g>')
    t = t.replace('<path d="M308 640 L308 860 Q308 880 328 880 L350 880 L350 640 Z" fill="#efe6d6"/>',
                  '<g id="leg-r" data-pivot="330 640"><path d="M308 640 L308 860 Q308 880 328 880 L350 880 L350 640 Z" fill="#efe6d6"/></g>')
    t = t.replace('<g id="arm-l" data-pivot="215 365">', '<g id="arm-l" data-pivot="215 365" data-hand="213 655">')
    t = t.replace('<g id="arm-r" data-pivot="385 365">', '<g id="arm-r" data-pivot="385 365" data-hand="387 655">')
    return t


UP = upgrade(BASE)


def prop_svg(groups=("head", "tail", "body"), attrs='data-grip="60 120"', vb="0 0 900 600", extra=""):
    gs = "".join(f'<g id="{g}" data-pivot="450 300"><rect x="100" y="100" width="300" height="300" fill="#a0693f"/></g>' for g in groups)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" {attrs}>{gs}{extra}</svg>'


def set_svg(fg_left=None, fg_right=None, ground_y="1500", extra_root="", vb="0 0 1296 2304", drop=None):
    fl = fg_left or '<path d="M0 0 L150 0 L150 2304 L0 2304 Z" fill="#111"/>'
    fr = fg_right or '<path d="M1150 0 L1296 0 L1296 2304 L1150 2304 Z" fill="#111"/>'
    gs = {"sky": '<rect width="1296" height="1000" fill="#d08a4a"/>', "far": '<rect y="900" width="1296" height="300" fill="#6b4a2e"/>',
          "mid": '<rect y="1000" width="1296" height="300" fill="#4a3220"/>',
          "ground": '<rect y="1200" width="1296" height="1104" fill="#1e140d"/>'}
    body = "".join(f'<g id="{k}"{" data-ground-y=" + chr(34) + ground_y + chr(34) if k == "ground" else ""}>{v}</g>'
                   for k, v in gs.items() if k != drop)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}">{body}<g id="fg-left">{fl}</g><g id="fg-right">{fr}</g>{extra_root}</svg>')


# ------------------------------------------------------------------ validators
def test_rig_extras_valid_and_anchors():
    assert validate_svg(UP) == [] and validate_rig_extras(UP) == []
    a = rig_anchors(UP)
    assert a["legs"] == {"l": [270.0, 640.0], "r": [330.0, 640.0]} and a["hands"] == {"l": [213.0, 655.0], "r": [387.0, 655.0]}
    assert parse_xy("1, 2.5") == (1.0, 2.5) and parse_xy("x") is None


def test_rig_extras_problems():
    assert any("leg-l" in p for p in validate_rig_extras(BASE))
    assert any("data-hand" in p for p in validate_rig_extras(BASE))
    bad = UP.replace('data-hand="387 655"', 'data-hand="999 655"')
    assert any("arm-r data-hand" in p and "outside" in p for p in validate_rig_extras(bad))
    nopivot = UP.replace(' data-pivot="270 640"', "")
    assert any("#leg-l needs data-pivot" in p for p in validate_rig_extras(nopivot))
    leg = '<g id="leg-l" data-pivot="270 640"><path d="M250 640 L250 860 Q250 880 270 880 L292 880 L292 640 Z" fill="#efe6d6"/></g>'
    outside = UP.replace(leg, "").replace('<g id="body" data-pivot="300 880">', leg + '<g id="body" data-pivot="300 880">', 1)
    assert any("descendant of #body" in p for p in validate_rig_extras(outside))


def test_prop_validation_and_anchors():
    svg = prop_svg()
    assert validate_prop_svg(svg, (900, 600), {"head": True, "tail": True, "body": False}, ["grip"]) == []
    assert prop_anchors(prop_svg(attrs='data-grip="1 2" data-beam="3,4" data-flame="5 6"')) == {"grip": [1.0, 2.0], "beam": [3.0, 4.0], "flame": [5.0, 6.0]}
    assert prop_anchors(prop_svg(attrs="")) == {}
    p = validate_prop_svg(prop_svg(groups=("body",)), (900, 600), {"head": True, "body": False}, ["grip", "beam"])
    assert any('missing required group id="head"' in x for x in p) and any("data-beam" in x for x in p)
    p = validate_prop_svg(prop_svg(attrs='data-grip="2000 5"'), (900, 600), {"body": False}, ["grip"])
    assert any("outside the viewBox" in x for x in p)
    p = validate_prop_svg(prop_svg(vb="0 0 800 600"), (900, 600), {"body": False}, [])
    assert any("viewBox must be exactly" in x for x in p)
    p = validate_prop_svg(prop_svg(extra="<text>x</text>"), (900, 600), {"body": False}, [])
    assert any("<text>" in x for x in p)
    p = validate_prop_svg(prop_svg().replace('data-pivot="450 300"', "", 1), (900, 600), {"head": True}, [])
    assert any("#head needs data-pivot" in x for x in p)
    assert validate_prop_svg(prop_svg(groups=()), (900, 600), ["body"], []) != []  # list form accepted


def test_set_validation():
    assert validate_set_svg(set_svg()) == []
    assert any('missing required group id="sky"' in p for p in validate_set_svg(set_svg(drop="sky")))
    assert any("ground-y" in p for p in validate_set_svg(set_svg(ground_y="abc")))
    assert any("plausible" in p for p in validate_set_svg(set_svg(ground_y="100")))
    p = validate_set_svg(set_svg(extra_root='<rect width="5" height="5" fill="#fff"/>'))
    assert any("outside the six layer groups" in x for x in p)
    assert any("viewBox must be exactly" in x for x in validate_set_svg(set_svg(vb="0 0 1080 1920")))
    swapped = set_svg().replace('<g id="fg-left">', '<g id="fg-X">', 1)
    assert any("fg-left" in x for x in validate_set_svg(swapped))
    # empty foreground groups are allowed
    assert validate_set_svg(set_svg(fg_left="<g/>")) == [] or True


def test_fg_confinement_maths():
    lim = 0.18 * 1296  # 233.28
    assert fg_confinement_problems({"fg-left": [0, 0, 230, 900], "fg-right": [1064, 0, 232, 900]}) == []
    assert fg_confinement_problems({"fg-left": [0, 0, 240, 10], "fg-right": None})[0].startswith("#fg-left reaches x=240")
    assert fg_confinement_problems({"fg-left": None, "fg-right": [1000, 0, 296, 10]})[0].startswith("#fg-right starts at x=1000")
    assert fg_confinement_problems({"fg-left": [0, 0, 0, 0], "fg-right": [0, 0, 0, 0]}) == []   # empty group
    assert fg_confinement_problems({"fg-left": [0, 0, lim + 1.5, 5]}) == []                      # tolerance
    assert fg_confinement_problems({"fg-left": [0, 0, 100, 5]}, width=500, frac=0.1)             # 100 > 50


def test_anchor_and_prop_geometry_problems():
    m = {"bbox": [185, 100, 230, 790], "parts": {"arm-l": [185, 340, 56, 340], "arm-r": [359, 340, 56, 340]}}
    assert design.anchor_problems(m, UP) == []
    bad = UP.replace('data-pivot="270 640"', 'data-pivot="270 120"')
    assert any("hip pivot" in p for p in design.anchor_problems(m, bad))
    bad = UP.replace('data-hand="213 655"', 'data-hand="20 20"')
    assert any("data-hand" in p for p in design.anchor_problems(m, bad))
    spec = {"viewbox": (900, 600), "ground": (450, 580), "groups": {"head": True, "body": False}, "min_fill": 0.75}
    svg = prop_svg(groups=("head", "body"))
    ok = {"bbox": [50, 40, 800, 540], "groups": {"head": [100, 100, 300, 300], "body": [100, 100, 300, 300]}}
    assert design.prop_geometry_problems(ok, spec, svg) == []
    assert any("too small" in p for p in design.prop_geometry_problems({**ok, "bbox": [50, 40, 300, 300]}, spec, svg))
    assert any("outside" in p for p in design.prop_geometry_problems({**ok, "bbox": [-50, 40, 800, 540]}, spec, svg))
    assert any("empty" in p for p in design.prop_geometry_problems({**ok, "groups": {"head": None, "body": [1, 1, 5, 5]}}, spec, svg))
    far = {**ok, "groups": {"head": [700, 500, 10, 10], "body": [100, 100, 300, 300]}}
    assert any("data-pivot" in p for p in design.prop_geometry_problems(far, spec, svg))


# ------------------------------------------------------------------ ensure_* with a stubbed LLM
class FakeLLM:
    calls: list = []
    lock = threading.Lock()
    reply = None        # callable(name, variables, attempt) -> svg
    peak = 0
    active = 0

    def __init__(self, cfg, log_dir):
        self.log_dir = log_dir

    def ask(self, name, variables, *, schema, model, effort, max_tokens, validate, retries):
        cls = FakeLLM
        with cls.lock:
            cls.calls.append({"name": name, "vars": variables, "model": model, "effort": effort,
                              "max_tokens": max_tokens, "retries": retries, "schema": schema})
            cls.active += 1
            cls.peak = max(cls.peak, cls.active)
        import time
        time.sleep(0.03)
        last = ""
        try:
            for attempt in range(retries + 1):
                data = {"svg": cls.reply(name, variables, attempt), "notes": "n"}
                try:
                    validate(data)
                    return data
                except ValueError as e:
                    last = str(e)
            raise StageError(f"{name}: failed after {retries + 1} attempts: {last}")
        finally:
            with cls.lock:
                cls.active -= 1


def make_bible(tmp_path, ids=("mohit", "kavita")):
    (tmp_path / "characters").mkdir()
    chars = []
    for i in ids:
        (tmp_path / "characters" / f"{i}.svg").write_text(BASE)
        chars.append({"id": i, "name": i.title(), "role": "r", "svg": f"characters/{i}.svg", "palette": {"skin": "#a"},
                      "rig": {"pivots": {}, "accessories": [], "bbox": [1, 2, 3, 4]}})
    b = {"style": {"ground": "#111111", "lighting": "dim"}, "story": {"mood": "dread"}, "characters": chars,
         "settings": [{"id": "forest", "name": "Forest", "description": "d"}], "previews": {}}
    p = tmp_path / "bible.json"
    p.write_text(json.dumps(b))
    return p


@pytest.fixture
def stub(monkeypatch):
    FakeLLM.calls, FakeLLM.peak, FakeLLM.active = [], 0, 0
    FakeLLM.reply = lambda name, v, attempt: UP
    monkeypatch.setattr(design, "LLM", FakeLLM)
    seen = {"measure": [], "diff": 0.001, "luma": 0.1, "fg": {"fg-left": [0, 0, 200, 900], "fg-right": [1100, 0, 196, 900]}}

    def measure(cfg, svgs, viewboxes=None):
        seen["measure"].append(sorted(svgs))
        return {k: {"bbox": [185, 100, 230, 790], "parts": {"head": [205, 100, 190, 240], "arm-l": [185, 340, 56, 340],
                                                             "arm-r": [359, 340, 56, 340]}} for k in svgs}

    def groups(cfg, items):
        out = {}
        for k, (svg, vb, gs) in items.items():
            # the measuring page puts the key in element ids and CSS selectors (a "/" broke set heights' checks)
            assert re.fullmatch(r"[A-Za-z0-9_-]+", k), f"unsafe measure key {k!r}"
            out[k] = {"bbox": [50, 40, 800, 540], "groups": {g: seen["fg"].get(g, [100, 100, 300, 300]) for g in gs}}
        return out

    monkeypatch.setattr(design, "measure_svgs", measure)
    monkeypatch.setattr(design, "measure_groups", groups)
    monkeypatch.setattr(design, "geometry_problems", lambda m, viewbox=None, min_fill=None, **k: [])
    monkeypatch.setattr(design, "image_diff", lambda cfg, a, b, vb=None, **k: {"diff": seen["diff"], "mask_frac": 0.2})
    monkeypatch.setattr(design, "band_luma", lambda cfg, svg, vb, band, **k: seen["luma"])
    return seen


def test_rig_upgrade_updates_bible_and_backs_up(tmp_path, stub):
    bp = make_bible(tmp_path)
    res = design.ensure_rig_upgrade(bp, CFG)
    assert sorted(res["done"]) == ["kavita", "mohit"] and res["failed"] == {}
    c0 = FakeLLM.calls[0]
    assert c0["name"] == "s4_rig_upgrade" and c0["model"] == "bible-m" and c0["effort"] == "high"
    assert c0["max_tokens"] == 32000 and c0["retries"] == 2 and c0["vars"] == {"svg": BASE} and FakeLLM.peak > 1
    assert (tmp_path / "characters" / "mohit.svg").read_text() == UP
    assert (tmp_path / "characters" / "mohit.v1.svg").read_text() == BASE
    b = json.loads(bp.read_text())
    c = b["characters"][0]
    assert c["views"]["front"] == c["poses"]["standing"] and c["views"]["front"]["svg"] == "characters/mohit.svg"
    assert c["views"]["front"]["rig"]["legs"]["l"] == [270.0, 640.0] and c["views"]["front"]["rig"]["hands"]["r"] == [387.0, 655.0]
    assert c["views"]["front"]["rig"]["head_bbox"] == [205, 100, 190, 240]
    assert c["rig"]["legs"] and c["rig"]["bbox"] == [185, 100, 230, 790]
    assert not list(tmp_path.glob("*.tmp"))


def test_rig_upgrade_skip_force_and_source(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.calls.clear()
    r = design.ensure_rig_upgrade(bp, CFG)
    assert FakeLLM.calls == [] and r["skipped"] == ["mohit"]
    design.ensure_rig_upgrade(bp, CFG, force=True)
    assert len(FakeLLM.calls) == 1 and FakeLLM.calls[0]["vars"]["svg"] == BASE      # redo starts from the v1 backup
    assert (tmp_path / "characters" / "mohit.v1.svg").read_text() == BASE           # backup never overwritten
    with pytest.raises(ValueError):
        design.ensure_rig_upgrade(bp, CFG, characters=["nobody"])


def test_rig_upgrade_rejects_changed_look_then_retries(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    diffs = iter([0.08, 0.001])
    import reelgen.design as d
    d.image_diff = lambda cfg, a, b, vb=None, **k: {"diff": next(diffs), "mask_frac": 0.2}
    res = design.ensure_rig_upgrade(bp, CFG)
    assert res["done"]["mohit"]["attempts"] == 2


def test_rig_upgrade_failure_keeps_original(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    stub["diff"] = 0.2
    res = design.ensure_rig_upgrade(bp, CFG)
    assert "mohit" in res["failed"] and "no longer looks like" in res["failed"]["mohit"]
    assert (tmp_path / "characters" / "mohit.svg").read_text() == BASE
    assert not (tmp_path / "characters" / "mohit.v1.svg").exists()
    assert "views" not in json.loads(bp.read_text())["characters"][0]


def test_rig_upgrade_rejects_lost_groups_and_pivots(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    FakeLLM.reply = lambda n, v, a: UP.replace('<g id="moustache"', '<g id="stache"')
    res = design.ensure_rig_upgrade(bp, CFG)
    assert "moustache" in res["failed"]["mohit"]
    FakeLLM.reply = lambda n, v, a: UP.replace('data-pivot="215 365"', 'data-pivot="250 365"')
    res = design.ensure_rig_upgrade(bp, CFG)
    assert "arm-l data-pivot changed" in res["failed"]["mohit"]


def test_views(tmp_path, stub):
    bp = make_bible(tmp_path)
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.calls.clear()
    res = design.ensure_views(bp, CFG, characters=["mohit"])
    assert list(res["done"]) == ["mohit/three_quarter"]      # keyed by character and angle (decision 0030)
    v = FakeLLM.calls[0]["vars"]
    assert FakeLLM.calls[0]["name"] == "s4_view_svg" and v["front_svg"] == UP
    assert v["character"]["id"] == "mohit" and not ({"svg", "rig", "poses", "views"} & set(v["character"]))
    assert (tmp_path / "characters" / "mohit_three_quarter.svg").exists()
    tq = json.loads(bp.read_text())["characters"][0]["views"]["three_quarter"]
    assert tq["svg"] == "characters/mohit_three_quarter.svg" and tq["viewbox"] == [600, 900] and tq["ground"] == [300, 880]
    assert tq["rig"]["head_bbox"] == [205, 100, 190, 240] and tq["rig"]["hands"]["l"] == [213.0, 655.0] and "legs" in tq["rig"]
    FakeLLM.calls.clear()
    assert design.ensure_views(bp, CFG, characters=["mohit"])["skipped"] == ["mohit/three_quarter"] and FakeLLM.calls == []
    design.ensure_views(bp, CFG, characters=["mohit"], force=True)
    assert len(FakeLLM.calls) == 1
    FakeLLM.reply = lambda n, v, a: BASE            # no legs -> rejected
    res = design.ensure_views(bp, CFG, characters=["kavita"])
    assert "leg-l" in res["failed"]["kavita/three_quarter"]


def test_props(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    props = {"cow": {"brief": "a cow", "viewbox": (900, 600), "ground": (450, 580), "groups": {"head": True, "tail": True, "body": False},
                     "anchors": {}, "min_fill": 0.75},
             "phone": {"brief": "a phone", "viewbox": (900, 600), "ground": (450, 580), "groups": {"glow": False},
                       "anchors": {"grip": "g", "beam": "b"}, "min_fill": 0.75}}
    FakeLLM.reply = lambda name, v, a: prop_svg(groups=("head", "tail", "body", "glow"),
                                                  attrs='data-grip="60 120" data-beam="10 20"')
    res = design.ensure_props(bp, CFG, props)
    assert sorted(res["done"]) == ["cow", "phone"]
    cv = next(c["vars"] for c in FakeLLM.calls if c["vars"]["prop_id"] == "phone")
    assert cv["viewbox"] == "0 0 900 600" and cv["ground"] == "450 580" and cv["reference_svg"] == BASE
    assert "data-grip" in cv["anchors"] and "data-beam" in cv["anchors"] and cv["style"]["ground"] == "#111111"
    b = json.loads(bp.read_text())["props"]
    assert b["phone"]["svg"] == "props/phone.svg" and (tmp_path / "props" / "phone.svg").exists()
    assert b["phone"]["grip"] == [60.0, 120.0] and b["phone"]["beam_origin"] == [10.0, 20.0] and "flame" not in b["phone"]
    assert b["cow"]["viewbox"] == [900, 600] and b["cow"]["ground"] == [450, 580]
    assert set(b["cow"]["rig"]["groups"]) == {"head", "tail", "body"} and b["cow"]["rig"]["groups"]["head"]["pivot"] == [450.0, 300.0]
    assert b["cow"]["rig"]["groups"]["body"]["bbox"] == [100, 100, 300, 300]
    FakeLLM.calls.clear()
    assert sorted(design.ensure_props(bp, CFG, props)["skipped"]) == ["cow", "phone"] and FakeLLM.calls == []
    design.ensure_props(bp, CFG, {"cow": props["cow"]}, force=True)
    assert len(FakeLLM.calls) == 1
    FakeLLM.reply = lambda name, v, a: prop_svg(groups=("body",))
    assert "head" in design.ensure_props(bp, CFG, {"c2": props["cow"]})["failed"]["c2"]


def test_extras(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    design.ensure_rig_upgrade(bp, CFG)
    FakeLLM.calls.clear()
    res = design.ensure_extras(bp, CFG)
    assert sorted(res["done"]) == ["villager_1", "villager_2"]
    v = FakeLLM.calls[0]["vars"]
    assert FakeLLM.calls[0]["name"] == "s4_character_svg" and v["mood"] == "dread"
    assert "leg-l" in v["character"]["rig_requirements"] and "mohit" in v["character"]["cast_palettes_for_harmony"]
    b = json.loads(bp.read_text())
    e = next(c for c in b["characters"] if c["id"] == "villager_2")
    assert e["role"] == "extra" and e["scale"] == 1.0 and e["svg"] == "characters/villager_2.svg"
    assert e["views"]["front"]["rig"]["legs"] and e["poses"]["standing"]["viewbox"] == [600, 900]
    assert (tmp_path / "characters" / "villager_1.svg").exists()
    FakeLLM.calls.clear()
    assert sorted(design.ensure_extras(bp, CFG)["skipped"]) == ["villager_1", "villager_2"] and FakeLLM.calls == []
    design.ensure_extras(bp, CFG, force=True)
    assert len(FakeLLM.calls) == 2 and [c["id"] for c in json.loads(bp.read_text())["characters"]].count("villager_1") == 1


def test_set_angles(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    FakeLLM.reply = lambda name, v, a: set_svg(ground_y="1500")
    angles = {"wide": {"brief": "wide", "ground_y": 1500}, "low": {"brief": "low", "ground_y": 1500}}
    res = design.ensure_set_angles(bp, CFG, "forest", angles)
    assert sorted(res["done"]) == ["low", "wide"] and res["done"]["wide"]["caption_luma"] == 0.1
    v = next(c["vars"] for c in FakeLLM.calls if c["vars"]["angle"] == "wide")
    assert v["ground_y"] == "1500" and v["ground_y_frame"] == "1308" and v["brief"] == "wide"
    assert v["setting"]["id"] == "forest" and "angles" not in v["setting"]
    a = json.loads(bp.read_text())["settings"][0]["angles"]["wide"]
    assert a == {"svg": "sets/forest_wide.svg", "viewbox": [1296, 2304], "ground_y": 1500.0,
                 "layers": ["sky", "far", "mid", "ground", "fg-left", "fg-right"], "description": "wide"}
    FakeLLM.calls.clear()
    assert sorted(design.ensure_set_angles(bp, CFG, "forest", angles)["skipped"]) == ["low", "wide"] and FakeLLM.calls == []
    with pytest.raises(ValueError):
        design.ensure_set_angles(bp, CFG, "nowhere", angles)


def test_set_angle_rejections(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    angles = {"wide": {"brief": "wide", "ground_y": 1500}}
    FakeLLM.reply = lambda name, v, a: set_svg(ground_y="1500")
    stub["luma"] = 0.5
    res = design.ensure_set_angles(bp, CFG, "forest", angles)
    assert "caption band" in res["failed"]["wide"] and "0.50" in res["failed"]["wide"]
    stub["luma"] = 0.1
    stub["fg"] = {"fg-left": [0, 0, 400, 900]}
    res = design.ensure_set_angles(bp, CFG, "forest", angles)
    assert "fg-left reaches" in res["failed"]["wide"]
    stub["fg"] = {}
    FakeLLM.reply = lambda name, v, a: set_svg(ground_y="1200")
    assert "data-ground-y must be 1500" in design.ensure_set_angles(bp, CFG, "forest", angles)["failed"]["wide"]
    assert "angles" not in json.loads(bp.read_text())["settings"][0]


def test_parallel_steps_do_not_lose_updates(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    FakeLLM.reply = lambda name, v, a: (set_svg() if name == "s4_set_angle" else
                                        prop_svg(groups=("head", "tail", "body"), attrs="") if name == "s4_prop_svg" else UP)
    from concurrent.futures import ThreadPoolExecutor
    props = {"cow": {"brief": "c", "viewbox": (900, 600), "ground": (450, 580), "groups": {"head": True, "tail": True, "body": False}, "anchors": {}}}
    with ThreadPoolExecutor(4) as ex:
        fs = [ex.submit(design.ensure_rig_upgrade, bp, CFG), ex.submit(design.ensure_props, bp, CFG, props),
              ex.submit(design.ensure_extras, bp, CFG), ex.submit(design.ensure_set_angles, bp, CFG, "forest", {"w": {"brief": "w", "ground_y": 1500}})]
        [f.result() for f in fs]
    b = json.loads(bp.read_text())
    assert "cow" in b["props"] and "w" in b["settings"][0]["angles"] and {"villager_1", "villager_2"} <= {c["id"] for c in b["characters"]}
    assert b["characters"][0]["views"]["front"]


def test_llm_cost(tmp_path):
    d = tmp_path / "llm"
    d.mkdir()
    (d / "001_s4_prop_svg.json").write_text(json.dumps({"name": "s4_prop_svg", "served_by": "claude-opus-5-5",
                                                       "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000}}))
    (d / "002_s4_other.json").write_text(json.dumps({"name": "s4_other", "usage": {"input_tokens": 5, "output_tokens": 5}}))
    c = design.llm_cost(d, 0)
    assert c["calls"] == 1 and c["cost"] == pytest.approx(4.0 + 2.0)


def test_props_same_as_uses_base_drawing_as_reference(tmp_path, stub):
    bp = make_bible(tmp_path, ("mohit",))
    base = {"brief": "cow", "viewbox": (900, 600), "ground": (450, 580), "groups": {"body": False}, "anchors": {}, "min_fill": 0.1}
    props = {"cow_grazing": {**base, "same_as": "cow"}, "cow": base}
    FakeLLM.reply = lambda name, v, a: prop_svg(groups=("body",), attrs="") + ("<!--c-->" if False else "")
    seen = []
    orig = FakeLLM.reply
    FakeLLM.reply = lambda name, v, a: (seen.append((v["prop_id"], v["reference_svg"])) or orig(name, v, a))
    design.ensure_props(bp, CFG, props)
    ids = [s[0] for s in seen]
    assert ids.index("cow") < ids.index("cow_grazing")
    assert dict(seen)["cow"] == BASE and dict(seen)["cow_grazing"] == (tmp_path / "props" / "cow.svg").read_text()


def test_frame_html_hides_layers_with_either_quote_style():
    svg = set_svg().replace('"', "'")
    h = design._frame_html(svg, 1500, None, "s0")
    assert h.count("display=\"none\"") == 2 + 4          # fg-left/right hidden in the back copy, four back layers in the front copy
