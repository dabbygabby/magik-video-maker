"""looktrace.kit: measuring how an illustrator builds a head, and building new characters from those numbers.

The test data is a literal measured FACE; a synthetic "clean redraw" is drawn from it by the maker itself, so measuring
it again must give the numbers back. No library files, no network, no real LLM. Tests marked [browser] need headless
Chrome and node and are skipped without them.
"""
from __future__ import annotations

import copy
import json
import math
import re
import shutil
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reelgen import svgkit
from reelgen.config import load_config
from reelgen.looktrace import adapt, body, kit
from reelgen.looktrace import svgpath as sp

CANVAS = (600, 900)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a, **k):
        raise OSError("no network in tests")
    monkeypatch.setattr(urllib.request, "urlopen", deny)


def _browser():
    try:
        from reelgen.looktrace.render import _browser as b
        p = b()
        return p if p and Path(p).exists() else None
    except Exception:  # noqa: BLE001
        return None


needs_render = pytest.mark.skipif(not (shutil.which("node") and _browser()), reason="needs node and headless Chrome")


# ------------------------------------------------------------------ the measured face (a real character's numbers)
_BROW = kit.rrect(-0.248, -0.14, 0.18, 0.06, 0.03, "#7D3F15", rot=-8)
_BROW_L = kit.subs_of(_BROW)[0].tolist()
_BROW_R = kit.subs_of(kit.mirrored(_BROW))[0].tolist()
_NOSE = kit.subs_of(kit.rrect(0.0, 0.05, 0.05, 0.13, 0.025, "#E6A378", rot=12))[0].tolist()

FACE = {
    "subject": "girl", "unit_px": 824.0, "axis_px": 750.0, "eye_line_px": 908.0, "usual_edge": 0.0056, "skin": "#FFCA9E",
    "eye": {"dx": 0.248, "r": 0.0927, "fill": "#816E40"},
    "face": {"cy": -0.022},
    "ear": {"dx": 0.4831, "dy": 0.0359, "r": 0.1458, "shade_side": "left", "tint": [0.898, 0.802, 0.741]},
    "cheek": {"dx": 0.3222, "dy": 0.1095, "w": 0.2024, "h": 0.1337, "r": 0.0669, "rot": 6.31, "tint": [0.961, 0.886, 0.842], "soft": 0.0079},
    "mouth": {"dx": -0.0136, "dy": 0.202, "r": 0.1377, "fill": "#A34234",
              "teeth": {"chord": -0.129, "gap": 0.109, "corner": 0.6, "fill": "#FEFEFD"},
              "tongue": {"top": 0.253, "flat": 0.538, "side": 0.365, "fill": "#CD7D59"}},
    "brow": {"subs": [_BROW_L], "subs_r": [_BROW_R], "tint_of_hair": [0.88, 0.863, 0.656], "fill": "#7D3F15"},
    "nose": [{"subs": [_NOSE], "tint": [0.902, 0.807, 0.759]}],
    "hair": {"fill": "#8E4920", "dome": {"cy": -0.2754, "r": 0.6733}, "fringe": {"x0": -0.0617, "y0": -0.2095, "r": 2.325},
             "notch": {"xa": -0.268, "xb": -0.164, "x": -0.1748, "y": -0.5251}, "end_y": -0.02},
    "pigtail": {"dx": 0.6533, "dy": 0.3351, "r": 0.1565, "root": 0.0793, "tint_of_hair": [0.831, 0.808, 0.719]},
}

GOOD_RECIPE = {
    "id": "a", "idea": "a test girl", "skin": "#E8B88A", "hair": "#2B2B3A", "eyes": "#2A1F18", "top": "dome", "fringe": "arc", "notch_at": -0.19,
    "sides": "ear", "volume": 1.0, "extras": [], "eye_size": 1.0, "eye_gap": 1.0, "brow_tilt": 0.0, "brow_lift": 0.0, "mouth_size": 1.0,
    "facial_hair": "none", "facial_hair_colour": "", "glasses": False, "bindi": "", "cap": "",
    "outfit": {"top": {"colour": "#3A5F8A", "length": "hip", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""},
               "bottom": {"kind": "trousers", "colour": "#7A5230"}, "shoes": {"colour": "#2B2422"}, "collar": {"style": "none", "colour": ""}},
    "build": {"body_width": 1.0, "limb_length": 1.0},
}


def recipe(**kw) -> dict:
    r = copy.deepcopy(GOOD_RECIPE)
    r.update(kw)
    return r


# ------------------------------------------------------------------ a synthetic clean redraw, drawn by the maker itself
def _entry(sh: dict, part: str, kind_of_part: str, role: str = "base", side=None, fill=None) -> dict:
    px = kit.moved(sh, FACE["unit_px"], FACE["axis_px"], FACE["eye_line_px"])
    area = int(kit._mask([px], (1500, 1700), 1.0, 0.0, 0.0).sum())
    k = px["kind"]
    if k == "circle":
        shape = {"kind": "circle", "cx": px["cx"], "cy": px["cy"], "r": px["r"]}
    elif k == "rect":
        shape = {"kind": "rect", "cx": px["cx"], "cy": px["cy"], "w": px["w"], "h": px["h"], "r": px["r"], "rot": px["rot"],
                 "soft": float(px.get("soft") or 0.0)}
    else:
        shape = {"kind": "path", "d": sp.to_d(kit.subs_of(px), 2)}
    return {"part": part, "kind_of_part": kind_of_part, "role": role, "side": side, "how": "measured", "paired": False, "area": area,
            "fill": fill or sh["fill"], "blur": 0.0, "shape": shape}


def synthetic_clean() -> dict:
    built = kit.head(FACE, kit.own_style(FACE))
    shapes = []
    for p in built["parts"]:
        g = p["group"]
        if g == "back":
            shapes += [_entry(sh, "pigtails", "hair") for sh in p["shapes"]]
        elif g == "ears":
            shapes += [_entry(sh, "ears", "ears") for sh in p["shapes"]]
        elif g == "skull":
            shapes += [_entry(sh, "face", "skin") for sh in p["shapes"]]
        elif g == "cheeks":
            shapes += [_entry(sh, "cheeks", "skin") for sh in p["shapes"]]
        elif g == "mouth-open":
            for i, sh in enumerate(p["shapes"]):
                shapes.append(_entry(sh, "mouth", "mouth", role="tone" if i == 1 else "base", fill="#FEFEFD" if i >= 2 else None))
        elif g == "nose":
            shapes += [_entry(sh, "nose", "nose") for sh in p["shapes"]]
        elif g in ("eye-l", "eye-r"):
            shapes += [_entry(sh, "eyes", "eyes", side=g[-1]) for sh in p["shapes"]]
        elif g == "brows":
            shapes += [_entry(sh, "brows", "brows", side=s) for sh, s in zip(p["shapes"], "lr")]
        elif g == "hair":
            shapes += [_entry(sh, "hair", "hair") for sh in p["shapes"]]
    return {"subject": "girl", "size": [1500, 1700], "paper": "#5E3526", "axis_x": 750.0, "usual_edge_px": 4.6, "parts": [], "gradients": {},
            "shapes": shapes}


@pytest.fixture(scope="module")
def clean():
    return synthetic_clean()


@pytest.fixture(scope="module")
def measured(clean):
    return kit.measure_face(clean)


def tag(el):
    return el.tag.rsplit("}", 1)[-1]


def find(svg, gid):
    root = ET.fromstring(svg) if isinstance(svg, (str, bytes)) else svg
    return next((e for e in root.iter() if e.get("id") == gid), None)


def finite_closed(shape) -> bool:
    for s in kit.subs_of(shape):
        if not (np.isfinite(s).all() and s.ndim == 2 and s.shape[1] == 2 and (len(s) - 1) % 3 == 0 and np.allclose(s[0], s[-1], atol=1e-6)):
            return False
    return True


class FakeLLM:
    def __init__(self, answer=None):
        self.answer, self.calls, self.validate = answer, [], None

    def ask(self, name, variables, *, schema=None, images=None, model=None, effort=None, max_tokens=None, validate=None, retries=1, **kw):
        self.calls.append({"name": name, "variables": variables, "images": images, "model": model})
        self.validate = validate
        return self.answer


# ================================================================== 1. shapes
@pytest.mark.parametrize("shape", [
    kit.circ(1, 2, 3, "#000000"), kit.oval(1, 2, 3, 2, "#000000", rot=20), kit.rrect(0, 0, 4, 2, 0.5, "#000000", rot=30),
    kit.path([kit.subs_of(kit.circ(0, 0, 1, "#000000"))[0]], "#000000")], ids=["circle", "oval", "rrect", "path"])
def test_subs_of_are_closed_cubics(shape):
    subs = kit.subs_of(shape)
    assert subs and all(s.shape[1] == 2 and (len(s) - 1) % 3 == 0 and len(s) >= 4 and np.allclose(s[0], s[-1]) for s in subs)


def test_moved_scales_and_shifts():
    c = kit.moved(kit.circ(1, 2, 3, "#fff", soft=0.1), 10, 5, -5)
    assert (c["cx"], c["cy"], c["r"]) == (15, 15, 30) and c["soft"] == pytest.approx(1.0)
    r = kit.moved(kit.rrect(1, 2, 4, 2, 0.5, "#fff", rot=7), 2, 1, 1)
    assert (r["cx"], r["cy"], r["w"], r["h"], r["r"], r["rot"]) == (3, 5, 8, 4, 1.0, 7)
    o = kit.moved(kit.oval(1, 2, 3, 2, "#fff"), 2, 0, 0)
    assert (o["rx"], o["ry"]) == (6, 4)
    p0 = kit.path([kit.subs_of(kit.circ(0, 0, 1, "#fff"))[0]], "#fff")
    p = kit.moved(p0, 3, 10, 20)
    assert np.allclose(p["subs"][0], p0["subs"][0] * 3 + np.array([10, 20]))


def test_mirrored_flips_x_and_rotation():
    assert kit.mirrored(kit.circ(0.3, 1, 0.1, "#fff"))["cx"] == -0.3
    r = kit.mirrored(kit.rrect(0.3, 1, 0.2, 0.1, 0.02, "#fff", rot=12))
    assert r["cx"] == -0.3 and r["rot"] == -12
    p0 = kit.path([kit.subs_of(kit.rrect(0.3, 1, 0.2, 0.1, 0.02, "#fff", rot=12))[0]], "#fff")
    m = kit.mirrored(p0)["subs"][0]
    assert np.allclose(sorted(map(tuple, np.round(m, 6))), sorted(map(tuple, np.round(p0["subs"][0] * np.array([-1, 1]), 6))))


def test_shape_svg_elements_and_no_style_or_filter():
    outs = {"circle": kit.shape_svg(kit.circ(5, 5, 3, "#112233")), "ellipse": kit.shape_svg(kit.oval(5, 5, 3, 2, "#112233")),
            "rect": kit.shape_svg(kit.rrect(5, 5, 6, 4, 1, "#112233")),
            "rrect_rot": kit.shape_svg(kit.rrect(5, 5, 6, 4, 1, "#112233", rot=15)),
            "path": kit.shape_svg(kit.path([kit.subs_of(kit.circ(0, 0, 1, "#fff"))[0]], "#112233"))}
    assert outs["circle"].startswith("<circle") and outs["ellipse"].startswith("<ellipse") and outs["rect"].startswith("<rect")
    assert outs["rrect_rot"].startswith("<path") and outs["path"].startswith("<path")
    soft = kit.shape_svg(kit.rrect(5, 5, 20, 10, 4, "#112233", soft=4.0))
    assert soft.count("<rect") == 4 and soft.count("opacity=") == 3
    for out in list(outs.values()) + [soft]:
        assert "style=" not in out and "class=" not in out and "filter" not in out


def test_arc_ends_at_the_requested_angle():
    c = np.array([3.0, -2.0])
    for a0, a1 in ((0.0, math.pi / 2), (0.3, 2.9), (math.pi, 2 * math.pi), (-1.0, 4.0)):
        pieces = kit._arc(c, 2.0, a0, a1)
        end = pieces[-1][-1]
        assert np.allclose(end, c + 2.0 * np.array([math.cos(a1), math.sin(a1)]), atol=1e-6)


def test_two_circles_meet_on_both_or_nowhere():
    hit = kit._two_circles((0, 0), 1.0, (1.0, 0), 1.0)
    assert hit is not None
    for q in hit:
        assert np.hypot(*q) == pytest.approx(1.0) and np.hypot(q[0] - 1.0, q[1]) == pytest.approx(1.0)
    assert kit._two_circles((0, 0), 1.0, (5, 0), 1.0) is None


def test_teardrop_covers_both_circles():
    c0, r0, c1, r1 = (1.0, 1.0), 0.3, (2.4, 2.2), 0.7
    tear = kit.path([kit._teardrop(c0, r0, c1, r1)], "#000000")
    got = kit._mask([tear], (400, 400), 100.0, 0.0, 0.0)
    for c, r in ((c0, r0), (c1, r1)):
        disc = kit._mask([kit.circ(c[0], c[1], r, "#000000")], (400, 400), 100.0, 0.0, 0.0)
        assert (disc & got).sum() / disc.sum() > 0.98


def test_tinted_keeps_grey_grey_only_with_a_reference():
    ratios = [0.88, 0.86, 0.66]
    grey = adapt._rgb(kit.tinted("#9A9A9A", ratios, "#8E4920"))
    assert grey.max() - grey.min() < 6
    plain = adapt._rgb(kit.tinted("#9A9A9A", ratios))
    assert plain.max() - plain.min() >= 6


# ================================================================== 2. measure_face round trip
ROUND_TRIP = [
    ("eye dx", ("eye", "dx"), 0.003), ("eye r", ("eye", "r"), 0.003), ("face cy", ("face", "cy"), 0.006),
    ("ear dx", ("ear", "dx"), 0.006), ("ear dy", ("ear", "dy"), 0.006), ("ear r", ("ear", "r"), 0.006),
    ("cheek dx", ("cheek", "dx"), 0.006), ("cheek dy", ("cheek", "dy"), 0.006), ("cheek w", ("cheek", "w"), 0.006),
    ("cheek h", ("cheek", "h"), 0.006), ("cheek rot", ("cheek", "rot"), 0.5),
    ("mouth dy", ("mouth", "dy"), 0.004), ("mouth r", ("mouth", "r"), 0.004),
    ("dome cy", ("hair", "dome", "cy"), 0.008), ("dome r", ("hair", "dome", "r"), 0.008),
    ("fringe x0", ("hair", "fringe", "x0"), 0.02), ("fringe y0", ("hair", "fringe", "y0"), 0.02),
    ("notch x", ("hair", "notch", "x"), 0.02), ("notch y", ("hair", "notch", "y"), 0.02)]


def _dig(d, path):
    for k in path:
        d = d[k]
    return d


@pytest.mark.parametrize("name,path,tol", ROUND_TRIP, ids=[r[0] for r in ROUND_TRIP])
def test_measure_face_round_trip(measured, name, path, tol):
    want, got = _dig(FACE, path), _dig(measured, path)
    print(f"{name}: want {want} got {got}")
    assert abs(got - want) <= tol, (name, want, got)


def test_measure_face_finds_every_feature(measured):
    print(json.dumps({k: v for k, v in measured.items() if k not in ("brow", "nose")}, indent=None))
    for key in ("ear", "cheek", "brow", "nose", "hair", "pigtail"):
        assert key in measured, key
    assert measured["mouth"].get("teeth") and measured["mouth"].get("tongue")
    assert measured["unit_px"] == pytest.approx(FACE["unit_px"], rel=0.01)


def test_measure_face_raises_when_the_eyes_are_not_circles(clean):
    c = copy.deepcopy(clean)
    for e in c["shapes"]:
        if e["kind_of_part"] == "eyes":
            s = e["shape"]
            e["shape"] = {"kind": "ellipse", "cx": s["cx"], "cy": s["cy"], "rx": s["r"] * 1.3, "ry": s["r"], "rot": 0.0}
    with pytest.raises(kit.KitError):
        kit.measure_face(c)


def test_measure_face_raises_with_one_eye(clean):
    c = copy.deepcopy(clean)
    c["shapes"] = [e for e in c["shapes"] if not (e["kind_of_part"] == "eyes" and e["side"] == "r")]
    with pytest.raises(kit.KitError):
        kit.measure_face(c)


def test_measure_face_raises_without_the_mouth_circle(clean):
    c = copy.deepcopy(clean)
    c["shapes"] = [e for e in c["shapes"] if not (e["kind_of_part"] == "mouth" and e["shape"]["kind"] == "circle")]
    with pytest.raises(kit.KitError):
        kit.measure_face(c)


# ================================================================== 3. styles
def test_normalise_style_falls_back_clamps_and_filters():
    s = kit.normalise_style({"top": "mohawk", "fringe": "zz", "sides": "??", "facial_hair": "bushy", "eye_size": 5, "eye_gap": -3, "brow_tilt": 99,
                             "brow_lift": "x", "volume": 1.5, "mouth_size": 0.1, "notch_at": 9, "extras": ["bun", "wig", "braid", "pigtails"],
                             "skin": "red", "hair": "#abcdef", "eyes": 12, "bindi": "pink", "cap": "#112233", "facial_hair_colour": "nope"}, FACE)
    base = kit.own_style(FACE)
    assert s["top"] == base["top"] and s["fringe"] == kit.STYLE["fringe"] and s["sides"] == kit.STYLE["sides"] and s["facial_hair"] == "none"
    for key, (lo, hi) in kit.LIMITS.items():
        assert lo <= s[key] <= hi, key
    assert s["eye_size"] == 1.1 and s["eye_gap"] == 0.95 and s["brow_tilt"] == 8.0 and s["brow_lift"] == kit.STYLE["brow_lift"]
    assert s["extras"] == ["bun", "braid"]
    assert s["skin"] == FACE["skin"] and s["hair"] == "#ABCDEF" and s["eyes"] == FACE["eye"]["fill"]
    assert s["bindi"] == "" and s["cap"] == "#112233" and s["facial_hair_colour"] == ""
    assert s["own"] is False


def test_normalise_style_keeps_only_known_extras_and_two():
    assert kit.normalise_style({"extras": ["wig", "hat"]}, FACE)["extras"] == []
    assert len(kit.normalise_style({"extras": list(kit.EXTRAS)}, FACE)["extras"]) == 2
    assert kit.normalise_style(None, FACE)["top"] == "dome"


def test_own_style_is_the_measured_character():
    s = kit.own_style(FACE)
    assert s["own"] is True and s["notch_at"] == FACE["hair"]["notch"]["x"] and s["fringe"] == "notch" and s["extras"] == ["pigtails"]
    assert s["skin"] == FACE["skin"] and s["mouth_dx"] == FACE["mouth"]["dx"]


# ================================================================== 4. head
OWN_ORDER = ["back", "ears", "skull", "cheeks", "mouth-closed", "mouth-half", "mouth-open", "nose", "eye-l", "eye-r", "brows", "hair"]


def groups_of(h) -> list[str]:
    out = []
    for p in h["parts"]:
        if p["group"] not in out:
            out.append(p["group"])
    return out


def ids_of(h) -> list[str]:
    return [p["id"] for p in h["parts"]]


def test_head_groups_in_paint_order_and_geometry():
    h = kit.head(FACE, kit.own_style(FACE))
    assert groups_of(h) == OWN_ORDER
    assert h["chin"] == pytest.approx(FACE["face"]["cy"] + 0.5) and h["crown"] < 0
    assert h["top"] <= h["crown"] + 1e-9 and h["half"] > 0.5
    for p in h["parts"]:
        for sh in p["shapes"]:
            assert finite_closed(sh), (p["id"], sh["kind"])


def _style(**kw):
    return {**kit.own_style(FACE), **kw}


def test_head_top_options():
    h = kit.head(FACE, _style(top="horseshoe"))
    assert "hair-sides" in ids_of(h) and "hair" not in groups_of(h)
    b = kit.head(FACE, _style(top="bald"))
    assert "hair-sides" not in ids_of(b) and "hair" not in groups_of(b)


@pytest.mark.parametrize("extra,pid", [("bun", "bun"), ("side_buns", "side-buns"), ("braid", "braid"), ("pigtails", "pigtails")])
def test_head_extras(extra, pid):
    h = kit.head(FACE, _style(extras=[extra]))
    assert pid in ids_of(h)
    assert all(finite_closed(sh) for p in h["parts"] for sh in p["shapes"])


def test_head_without_pigtails_has_none():
    assert "pigtails" not in ids_of(kit.head(FACE, _style(extras=[])))


@pytest.mark.parametrize("fh,want", [("moustache", {"moustache"}), ("beard", {"beard"}), ("both", {"moustache", "beard"})])
def test_head_facial_hair(fh, want):
    h = kit.head(FACE, _style(facial_hair=fh))
    assert want <= set(ids_of(h))
    assert all(finite_closed(sh) for p in h["parts"] for sh in p["shapes"])


def test_head_glasses_bindi_cap():
    assert "glasses" in ids_of(kit.head(FACE, _style(glasses=True)))
    assert "bindi" in ids_of(kit.head(FACE, _style(bindi="#CC2244")))
    assert "cap" in ids_of(kit.head(FACE, _style(cap="#2244CC")))
    for kw in ({"glasses": True}, {"bindi": "#CC2244"}, {"cap": "#2244CC"}):
        assert all(finite_closed(sh) for p in kit.head(FACE, _style(**kw))["parts"] for sh in p["shapes"])


@pytest.mark.parametrize("fringe", kit.FRINGES)
@pytest.mark.parametrize("sides", kit.SIDES)
def test_head_fringes_and_sides_build_a_hair_path(fringe, sides):
    h = kit.head(FACE, _style(fringe=fringe, sides=sides))
    hair = next(p for p in h["parts"] if p["group"] == "hair")
    assert hair["shapes"][0]["kind"] == "path" and finite_closed(hair["shapes"][0])


def test_head_eye_size_and_fixed_centres():
    plain = kit.head(FACE, kit.normalise_style({}, FACE))
    big = kit.head(FACE, kit.normalise_style({"eye_size": 1.1}, FACE))
    e0 = next(p for p in plain["parts"] if p["group"] == "eye-l")["shapes"][0]
    e1 = next(p for p in big["parts"] if p["group"] == "eye-l")["shapes"][0]
    assert e0["r"] == pytest.approx(FACE["eye"]["r"]) and e1["r"] == pytest.approx(1.1 * FACE["eye"]["r"])
    assert e0["cy"] == 0.0 and e1["cy"] == 0.0 and e0["cx"] == e1["cx"] == pytest.approx(-FACE["eye"]["dx"])
    m = next(p for p in plain["parts"] if p["group"] == "mouth-open")["shapes"][0]
    assert m["cy"] == pytest.approx(FACE["mouth"]["dy"]) and m["cx"] == 0.0
    gap = kit.head(FACE, kit.normalise_style({"eye_gap": 1.05}, FACE))
    eg = next(p for p in gap["parts"] if p["group"] == "eye-l")["shapes"][0]
    assert eg["cy"] == 0.0 and eg["cx"] == pytest.approx(-FACE["eye"]["dx"] * 1.05)


# ================================================================== 5. reconstruct
def test_reconstruct_covers_the_artists_own_parts(clean, monkeypatch, tmp_path):
    monkeypatch.setattr(kit, "clean_subject", lambda folder: clean)
    rec = kit.reconstruct({"base": "girl", "faces": {"girl": FACE}}, tmp_path, scale=0.5)
    print("overlap:", rec["overlap"])
    for g in kit.GROUPS:
        assert rec["overlap"][g] >= kit.OVERLAP_MIN, (g, rec["overlap"])
    assert rec["ok"] is True


# ================================================================== 6. build_kit
def _look(tmp_path, ids=("good", "bad")):
    look = tmp_path / "look"
    (look / "trace").mkdir(parents=True)
    (look / "trace" / "subjects.json").write_text(json.dumps([{"id": i, "kind": "character"} for i in ids] + [{"id": "prop", "kind": "prop"}]))
    for i in list(ids) + ["prop"]:
        (look / "trace" / i).mkdir()
        (look / "trace" / i / "model.json").write_text("{}")
    return look


def test_build_kit_writes_caches_and_skips(clean, monkeypatch, tmp_path):
    look, calls = _look(tmp_path), []

    def fake(folder):
        calls.append(Path(folder).name)
        if Path(folder).name == "bad":
            raise kit.KitError("no two round eyes")
        return clean
    monkeypatch.setattr(kit, "clean_subject", fake)
    k = kit.build_kit(look)
    assert (look / "trace" / "kit.json").is_file() and k["base"] == "good" and "good" in k["faces"]
    assert k["skipped"] == {"bad": "no two round eyes"} and "prop" not in calls
    n = len(calls)
    assert kit.build_kit(look)["base"] == "good" and len(calls) == n
    kit.build_kit(look, force=True)
    assert len(calls) == 2 * n


def test_build_kit_raises_when_nothing_can_be_rebuilt(monkeypatch, tmp_path):
    look = _look(tmp_path)

    def fake(folder):
        raise kit.KitError("no two round eyes")
    monkeypatch.setattr(kit, "clean_subject", fake)
    with pytest.raises(kit.KitError):
        kit.build_kit(look)


# ================================================================== 7. figure
@pytest.fixture(scope="module")
def fig():
    return kit.figure(FACE, kit.own_style(FACE), None)


def kids(el):
    return [(tag(c), c.get("id")) for c in el]


def test_figure_is_valid_and_structured(fig):
    svg = fig["svg"]
    assert svgkit.validate_svg(svg, CANVAS) == [] and svgkit.validate_rig_extras(svg, CANVAS) == []
    assert kids(find(svg, "body")) == [("ellipse", None), ("g", "leg-l"), ("g", "leg-r"), ("g", "torso"), ("g", "arm-l"), ("g", "arm-r"), ("g", "head")]
    face = find(find(svg, "head"), "face")
    ids = [c.get("id") for c in face]
    for want in ("brows", "eyes", "mouth-closed", "mouth-half", "mouth-open"):
        assert want in ids, want
    assert [c.get("id") for c in find(face, "eyes")] == ["eye-l", "eye-r"]
    assert find(face, "mouth-half").get("opacity") == "0" and find(face, "mouth-open").get("opacity") == "0"
    for a in ("arm-l", "arm-r"):
        assert find(svg, a).get("data-pivot") and find(svg, a).get("data-hand")
    for leg in ("leg-l", "leg-r"):
        assert find(svg, leg).get("data-pivot")
    assert fig["bytes"] < 15000 and "style=" not in svg and "filter" not in svg


def _fills(el, which="path"):
    return [c.get("fill") for c in el if tag(c) == which]


def test_figure_bottoms(fig):
    shorts = kit.figure(FACE, kit.own_style(FACE), None, {"bottom": {"kind": "shorts", "colour": "#7A5230"}, "top": {"length": "waist"}})
    assert len(set(_fills(find(shorts["svg"], "leg-l")))) == 2
    assert len(set(_fills(find(fig["svg"], "leg-l")))) == 1
    skirt = kit.figure(FACE, kit.own_style(FACE), None, {"bottom": {"kind": "skirt", "colour": "#7A5230"}})
    assert find(skirt["svg"], "bottom") is not None


@pytest.mark.parametrize("style", ["round", "v"])
def test_figure_collars(style):
    f = kit.figure(FACE, kit.own_style(FACE), None, {"collar": {"style": style, "colour": ""}})
    assert find(f["svg"], "collar") is not None
    assert svgkit.validate_svg(f["svg"], CANVAS) == []


def test_figure_sleeves_and_cuffs():
    short = kit.figure(FACE, kit.own_style(FACE), None, {"top": {"colour": "#3A5F8A", "length": "hip", "sleeves": "short"}})
    assert len(set(_fills(find(short["svg"], "arm-l")))) == 2
    cuff = kit.figure(FACE, kit.own_style(FACE), None, {"top": {"colour": "#3A5F8A", "length": "hip", "sleeves": "long", "cuff_colour": "#FFEE00"}})
    assert "#FFEE00" in _fills(find(cuff["svg"], "arm-l"))


def test_figure_age_and_shoulders():
    child = kit.figure(FACE, kit.own_style(FACE), body.DEFAULT_SPEC, age=9)["layout"]
    adult = kit.figure(FACE, kit.own_style(FACE), body.DEFAULT_SPEC, age=30)["layout"]
    assert child["head_share"] > adult["head_share"]
    narrow = kit.figure(FACE, kit.own_style(FACE), None, shoulders=0.8)["layout"]
    wide = kit.figure(FACE, kit.own_style(FACE), None)["layout"]
    assert narrow["shoulder_half"] < wide["shoulder_half"]


def test_figure_hand_is_a_hair_darker_than_the_skull(fig):
    hand = next(c for c in find(fig["svg"], "mitt-l") if tag(c) == "circle")
    assert int(hand.get("fill")[1:3], 16) <= 0xFB
    skull = find(find(fig["svg"], "head"), "skull")
    assert next(iter(skull)).get("fill").upper() == "#FFCA9E"


def test_figure_passes_the_cast_check(fig):
    probs = adapt.check_character(fig["svg"])
    print("check_character:", probs)
    bad = [p for p in probs if re.search(r"canvas|gap|loose|separate piece", p, re.I)]
    assert not bad, bad


# ================================================================== 8. recipes
def test_recipe_schema_keys_are_in_the_good_recipe():
    assert set(kit.RECIPE_SCHEMA["properties"]) == set(GOOD_RECIPE)


def test_normalise_recipe_fills_everything():
    r = kit.normalise_recipe({}, FACE)
    assert r["id"] == "a" and r["outfit"]["collar"]["style"] == "none" and r["build"] == {"body_width": 1.0, "limb_length": 1.0}
    assert r["outfit"]["top"]["colour"] and "keep" not in r["outfit"]
    r2 = kit.normalise_recipe({"id": "z", "build": {"body_width": 9, "limb_length": 0}}, FACE)
    assert r2["id"] == "z" and r2["build"] == {"body_width": 1.3, "limb_length": 0.85}
    assert kit.normalise_recipe(None, FACE)["top"] == "dome"


def test_recipe_problems_good_is_empty():
    assert kit.recipe_problems(GOOD_RECIPE) == []


@pytest.mark.parametrize("bad,word", [
    (recipe(skin="red"), "skin"), (recipe(top="mohawk"), "top"), (recipe(extras=["wig"]), "extras"), (recipe(eye_size=3.0), "eye_size"),
    (recipe(hair="#E8B890"), "nearly the same colour"),
    (recipe(outfit={**GOOD_RECIPE["outfit"], "bottom": {"kind": "trousers", "colour": "#3A5F8C"}}), "nearly the same"),
    (recipe(outfit={**GOOD_RECIPE["outfit"], "collar": {"style": "frilly", "colour": ""}}), "collar")])
def test_recipe_problems_reports(bad, word):
    probs = kit.recipe_problems(bad)
    print(probs)
    assert any(word in p for p in probs), probs


# ================================================================== 9. write_recipes
KIT = {"look": "t", "base": "girl", "faces": {"girl": FACE}, "skipped": {}, "tones": {}}


def test_write_recipes_with_a_fake_llm():
    recs = [recipe(id="a"), recipe(id="b", hair="#1A1A1A"), recipe(id="c", hair="#552200")]
    llm = FakeLLM({"recipes": recs})
    out = kit.write_recipes({"id": "t", "age": 30}, KIT, llm=llm, model="m", n=3)
    assert len(out) == 3 and [r["id"] for r in out] == ["a", "b", "c"] and llm.calls[0]["name"] == kit.PROMPT
    assert all("outfit" in r and "build" in r for r in out)
    with pytest.raises(ValueError):
        llm.validate({"recipes": [recipe(id="a"), recipe(id="a"), recipe(id="c")]})
    with pytest.raises(ValueError):
        llm.validate({"recipes": [recipe(id="a"), recipe(id="b", skin="red"), recipe(id="c")]})
    with pytest.raises(ValueError):
        llm.validate({"recipes": [recipe(id="a")]})
    llm.validate({"recipes": recs})


# ================================================================== 10, 11. build and make_character without a browser
def test_build_without_a_browser():
    out = kit.build(FACE, GOOD_RECIPE, None, browser=False)
    assert out["svg"] and isinstance(out["problems"], list) and out["rig"] is None and out["tries"] >= 1
    assert out["recipe"] == kit.normalise_recipe(GOOD_RECIPE, FACE)


def _look_with_kit(tmp_path):
    look = tmp_path / "look"
    (look / "trace").mkdir(parents=True)
    (look / "trace" / "kit.json").write_text(json.dumps(KIT))
    return look


def test_make_character_without_a_browser(tmp_path):
    out = kit.make_character({"id": "t", "age": 30}, _look_with_kit(tmp_path), llm=None, model="m", recipes=[GOOD_RECIPE], browser=False)
    assert len(out["candidates"]) == 1 and out["lineup"] is None
    c = out["candidates"][0]
    assert c["id"] == "a" and svgkit.validate_svg(c["svg"], CANVAS) == []


# ================================================================== browser tests
@pytest.fixture(scope="module")
def built():
    return kit.build(FACE, GOOD_RECIPE, None, load_config(), brief={"id": "t", "age": 30})


@needs_render
def test_build_rigs_the_figure(built):
    print("problems:", built["problems"], "notes:", built["checks_notes"] + built["notes"], "rest_diff:", built["rest_diff"])
    assert built["rig"] is not None and built["rest_diff"] < 0.012
    assert not [p for p in built["problems"] if p.startswith("rig:")]


@needs_render
def test_rows_picture(built, tmp_path):
    out = kit.rows_picture([{"name": "t", "svg": built["svg"], "face_box": built["face_box"], "rig": built["rig"], "paper": "#5E3526"}],
                           tmp_path / "rows.png")
    im = Image.open(out)
    assert Path(out).is_file() and im.width > im.height


# ================================================================== added: the mouth's numbers mean what the maker draws
@pytest.mark.parametrize("part,key", [("teeth", "chord"), ("teeth", "gap"), ("teeth", "corner"), ("tongue", "top"), ("tongue", "flat"),
                                      ("tongue", "side")])
def test_mouth_numbers_come_back_from_a_mouth_drawn_with_them(measured, part, key):
    # the numbers are the ones whose drawing covers the measured shape best, so a mouth drawn from them gives them back
    assert measured["mouth"][part][key] == pytest.approx(FACE["mouth"][part][key], abs=0.05)


def test_best_cover_finds_the_numbers_a_shape_was_drawn_with():
    want = [0.25, 0.5, 0.4]
    target = [sp.flatten(kit._tongue(*want), 24)]
    got = kit._best_cover(target, lambda v: [kit._tongue(*v)], [0.3, 0.3, 0.6], ((-0.5, 0.8), (0.05, 0.85), (-0.3, 0.9)))
    assert got == pytest.approx(want, abs=0.05)


def test_pigtails_may_be_a_leaning_oval():
    face = {**FACE, "pigtail": {**FACE["pigtail"], "egg": {"dx": 0.62, "dy": 0.29, "rx": 0.23, "ry": 0.16, "rot": 53.0}}}
    part = next(p for p in kit.head(face, {**kit.own_style(face), "extras": ["pigtails"]})["parts"] if p["id"] == "pigtails")
    assert [s["kind"] for s in part["shapes"]] == ["ellipse", "ellipse"]
    assert part["shapes"][0]["cx"] == -part["shapes"][1]["cx"] and part["shapes"][0]["rot"] == -part["shapes"][1]["rot"]
