"""looktrace.adapt: donors, recipes, running a recipe on a synthetic look, the character check, the recipe writer."""
from __future__ import annotations

import json
import math
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reelgen import svgkit
from reelgen.llm import LLMError
from reelgen.looktrace import adapt
from reelgen.looktrace import svgpath as sp

ROOT = Path(__file__).resolve().parent.parent
K = 0.5522847498
SKIN, TONE, TORSO = "#E8BA92", "#C99A72", "#3A5F8A"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a, **k):
        raise OSError("no network in tests")
    monkeypatch.setattr(urllib.request, "urlopen", deny)


# ------------------------------------------------------------------ a synthetic look
def rect_d(x0, y0, x1, y1) -> str:
    return f"M{x0} {y0}L{x1} {y0}L{x1} {y1}L{x0} {y1}Z"


def oval_d(cx, cy, rx, ry) -> str:
    kx, ky = K * rx, K * ry
    return (f"M{cx + rx} {cy}C{cx + rx} {cy + ky} {cx + kx} {cy + ry} {cx} {cy + ry}"
            f"C{cx - kx} {cy + ry} {cx - rx} {cy + ky} {cx - rx} {cy}"
            f"C{cx - rx} {cy - ky} {cx - kx} {cy - ry} {cx} {cy - ry}"
            f"C{cx + kx} {cy - ry} {cx + rx} {cy - ky} {cx + rx} {cy}Z")


class Model:
    def __init__(self, w: int, h: int) -> None:
        self.w, self.h, self.parts, self.shapes = w, h, [], []

    def part(self, pid: str, kind: str, *shapes) -> "Model":
        self.parts.append({"id": pid, "name": pid, "kind": kind, "z": len(self.parts)})
        for d, fill, *rest in shapes:
            self.shapes.append({"part": pid, "role": rest[0] if rest else "base", "side": rest[1] if len(rest) > 1 else None,
                                "d": d, "fill": fill, "area": 1.0})
        return self

    def json(self) -> dict:
        return {"viewBox": [0, 0, self.w, self.h], "paper": "#EEEEEE", "parts": self.parts, "shapes": self.shapes,
                "gradients": {}, "dots": None, "stats": {"paths": len(self.shapes), "points": 0}}


def man_model() -> Model:
    return (Model(400, 600)
            .part("torso", "clothing", (rect_d(100, 380, 300, 600), TORSO))
            .part("neck", "neck", (rect_d(180, 330, 220, 400), SKIN))
            .part("ears", "ears", (oval_d(108, 260, 14, 24), SKIN, "base", "l"), (oval_d(292, 260, 14, 24), SKIN, "base", "r"))
            .part("face", "skin", (oval_d(200, 250, 90, 110), SKIN), (oval_d(200, 300, 50, 40), TONE, "tone"))
            .part("beard", "facial-hair", (oval_d(200, 310, 70, 50), "#4A3020"))
            .part("mouth", "mouth", (rect_d(170, 296, 230, 308), "#7A2E2E"))
            .part("nose", "nose", (oval_d(200, 265, 12, 20), "#D9A27C"))
            .part("eyes", "eyes", (oval_d(165, 235, 14, 8), "#222222", "base", "l"), (oval_d(235, 235, 14, 8), "#222222", "base", "r"))
            .part("brows", "brows", (rect_d(148, 212, 182, 218), "#222222", "base", "l"), (rect_d(218, 212, 252, 218), "#222222", "base", "r"))
            .part("glasses", "glasses", (rect_d(140, 230, 260, 236), "#111111"))
            .part("hat", "headwear", (oval_d(200, 150, 100, 40), "#884422")))


def kid_model() -> Model:
    return (Model(800, 1600)
            .part("legs", "legs", (rect_d(300, 1100, 390, 1450), "#334455", "base", "l"), (rect_d(410, 1100, 500, 1450), "#334455", "base", "r"))
            .part("feet", "feet", (oval_d(345, 1490, 60, 40), "#222222", "base", "l"), (oval_d(455, 1490, 60, 40), "#222222", "base", "r"))
            .part("shirt", "clothing", (rect_d(280, 700, 520, 1100), "#AA3322"))
            .part("arms", "arm", (rect_d(230, 710, 290, 1050), "#AA3322", "base", "l"), (rect_d(510, 710, 570, 1050), "#AA3322", "base", "r"))
            .part("hands", "hand", (oval_d(260, 1080, 40, 45), SKIN, "base", "l"), (oval_d(540, 1080, 40, 45), SKIN, "base", "r"))
            .part("face", "skin", (oval_d(400, 450, 180, 200), SKIN))
            .part("mouth", "mouth", (rect_d(350, 540, 450, 620), "#7A2E2E"))
            .part("eyes", "eyes", (oval_d(340, 430, 28, 34), "#222222", "base", "l"), (oval_d(460, 430, 28, 34), "#222222", "base", "r"))
            .part("brows", "brows", (rect_d(300, 370, 380, 385), "#222222", "base", "l"), (rect_d(420, 370, 500, 385), "#222222", "base", "r"))
            .part("hair", "hair", (oval_d(400, 270, 200, 80), "#221108")))


def write_subject(trace: Path, sid: str, model: Model | None, pictures: bool = True) -> None:
    folder = trace / sid
    folder.mkdir(parents=True)
    if model is not None:
        (folder / "model.json").write_text(json.dumps(model.json()))
    if pictures:
        for name in ("crop.png", "tidy.png"):
            Image.new("RGB", (64, 96), (200, 190, 180)).save(folder / name)


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    look = tmp_path_factory.mktemp("look")
    trace = look / "trace"
    write_subject(trace, "man", man_model())
    write_subject(trace, "kid", kid_model())
    write_subject(trace, "ball", Model(300, 300).part("sphere", "surface", (oval_d(100, 100, 100, 100), "#CC3333")))
    write_subject(trace, "title", Model(100, 100).part("t", "text", (rect_d(0, 0, 90, 30), "#000000")))
    write_subject(trace, "ghost", None)
    (trace / "subjects.json").write_text(json.dumps([
        {"id": "ball", "kind": "prop", "name": "a ball"}, {"id": "man", "kind": "character", "name": "a man"},
        {"id": "kid", "kind": "character", "name": "a kid"}, {"id": "title", "kind": "type", "name": "title"},
        {"id": "ghost", "kind": "character", "name": "no model"}]))
    return adapt.donors(look)


def by(ds, did):
    return next(d for d in ds if d["id"] == did)


def box(svg: str, gid: str):
    return adapt._group_box(adapt._leaves(svg)[0], gid)


def width(svg, gid):
    b = box(svg, gid)
    return b[2] - b[0]


def cx(svg, gid):
    return adapt._mid(box(svg, gid))[0]


def fills(svg: str, gid: str) -> list[str]:
    root = ET.fromstring(svg)
    el = next(e for e in root.iter() if e.get("id") == gid)
    return [p.get("fill") for p in el.iter() if p.tag.endswith("path")]


def lum(h: str) -> float:
    return adapt._lum(adapt._rgb(h))


@pytest.fixture(scope="module")
def plain(ds):
    return adapt.run_recipe({"base": "man"}, ds)


@pytest.fixture(scope="module")
def plain_kid(ds):
    return adapt.run_recipe({"base": "kid"}, ds)


def run(ds, **recipe):
    return adapt.run_recipe({"base": "man", **recipe}, ds)


# ------------------------------------------------------------------ donors and catalogue
def test_characters_come_before_props_and_unusable_subjects_are_skipped(ds):
    assert [d["id"] for d in ds] == ["kid", "man", "ball"]
    assert [d["kind"] for d in ds] == ["character", "character", "prop"]


def test_head_frame_is_the_skin_box_and_bust_is_told_from_figure(ds):
    man = by(ds, "man")
    skin = next(p for p in man["parts"] if p["kind"] == "skin")
    assert man["frames"]["head"] == skin["box"]
    assert man["frames"]["hw"] == pytest.approx(180, abs=1)
    assert man["bust"] is True and by(ds, "kid")["bust"] is False
    assert by(ds, "kid")["frames"]["hw"] == pytest.approx(360, abs=1)


def test_pieces_are_numbered_from_one_biggest_first(ds):
    for d in ds:
        for p in d["parts"]:
            assert [q["n"] for q in p["pieces"]] == list(range(1, len(p["pieces"]) + 1))
            areas = [q["area"] for q in p["pieces"]]
            assert areas == sorted(areas, reverse=True)
    assert len(next(p for p in by(ds, "man")["parts"] if p["id"] == "eyes")["pieces"]) == 2


def test_catalogue_names_every_part_with_its_kind_and_the_bust(ds):
    text = adapt.catalogue(ds)
    for d in ds:
        if d["kind"] == "character":
            for p in d["parts"]:
                assert f"`{p['id']}` [{p['kind']}]" in text
    assert "a bust" in text and "(prop)" in text


# ------------------------------------------------------------------ recipes: reading and checking
def test_normalise_fills_in_every_key():
    r = adapt.normalise({"base": "man"})
    assert set(r) >= {"id", "idea", "base", "drop", "use", "edits", "recolour", "mouths", "handles", "shadow"}
    assert set(r["mouths"]) == {"closed", "half", "open"}
    assert r["handles"] == {h: 1.0 for h in adapt.HANDLES}
    assert r["shadow"] is True and r["drop"] == [] and r["use"] == []


@pytest.mark.parametrize("recipe,needle", [
    ({"base": "nobody"}, '"base" must be'),
    ({"base": "ball"}, '"base" must be'),
    ({"base": "man", "drop": ["wings"]}, 'no part "wings"'),
    ({"base": "man", "use": [{"from": "nobody/hair", "as": "x"}]}, "names no donor"),
    ({"base": "man", "use": [{"from": "kid/wings", "as": "x"}]}, 'no part "wings"'),
    ({"base": "man", "use": [{"from": "kid/hair#9", "as": "x"}]}, "pieces 1 to"),
    ({"base": "man", "recolour": [{"part": "torso", "to": "red"}]}, "#rrggbb"),
    ({"base": "man", "handles": {"head_size": 3}}, "head_size"),
    ({"base": "man", "use": [{"from": "kid/hair", "as": "x", "keep": [0.5, 0, 0.2, 1]}]}, "keep"),
    ({"base": "man", "drop": ["eyes"]}, "no eyes"),
])
def test_recipe_problems_reports(ds, recipe, needle):
    probs = adapt.recipe_problems(recipe, ds)
    assert any(needle in p for p in probs), probs


def test_a_valid_recipe_has_no_problems(ds):
    r = {"base": "man", "drop": ["hat"], "use": [{"from": "kid/hair", "as": "hair", "kind": "hair"}],
         "recolour": [{"part": "torso", "to": "#c02020"}], "handles": {"head_size": 1.1}}
    assert adapt.recipe_problems(r, ds) == []


def test_run_recipe_raises_for_a_recipe_with_problems(ds):
    with pytest.raises(adapt.RecipeError, match="no part"):
        adapt.run_recipe({"base": "man", "drop": ["wings"]}, ds)


# ------------------------------------------------------------------ run_recipe
def test_unchanged_base_is_kit_valid(plain):
    svg = plain["svg"]
    assert svgkit.validate_svg(svg, (600, 900)) == []
    ids = {e.get("id") for e in ET.fromstring(svg).iter()}
    assert set(svgkit.REQUIRED_PARTS) <= ids and "face" in ids
    for g in ("mouth-half", "mouth-open"):
        assert next(e for e in ET.fromstring(svg).iter() if e.get("id") == g).get("opacity") == "0"
    assert len(svg.encode()) <= svgkit.MAX_BYTES


def test_bust_gets_arms_cut_from_the_torso(plain):
    notes = " ".join(plain["notes"])
    assert "arm-l" in notes and "arm-r" in notes and "shoulder" in notes
    assert plain["rig"]["arms"]["l"]["joint"] == "shoulder" and plain["rig"]["arms"]["r"]["joint"] == "shoulder"
    assert plain["rig"]["bust"] is True


@pytest.mark.parametrize("name", ["plain", "plain_kid"])
def test_figure_stands_on_the_ground_line_inside_the_canvas(name, request):
    svg = request.getfixturevalue(name)["svg"]
    leaves, _ = adapt._leaves(svg)
    b = adapt._box(leaves)
    assert b[3] == pytest.approx(880, abs=2)
    assert b[0] >= -0.5 and b[1] >= -0.5 and b[2] <= 600.5 and b[3] <= 900.5


def test_changes_flag_the_donors_own_hair_hat_glasses_and_clothes(ds, plain):
    for label in ("hair", "headwear", "glasses", "clothes"):
        assert plain["changes"][label].startswith("same"), plain["changes"]
    probs = adapt.check_character(plain["svg"], changes=plain["changes"])
    for label in ("hair", "headwear", "glasses", "clothes"):
        assert any(f"the {label} are the donor's own" in p for p in probs), probs


def test_changes_after_dropping_and_recolouring(ds):
    built = run(ds, drop=["hat", "glasses", "beard"], recolour=[{"part": "torso", "to": "#C02020"}])
    assert built["changes"]["headwear"] == built["changes"]["glasses"] == built["changes"]["hair"] == "removed"
    assert built["changes"]["clothes"] == "changed"
    assert not any("donor's own" in p for p in adapt.check_character(built["svg"], changes=built["changes"]))


def test_drop_removes_the_group(ds, plain):
    assert 'id="glasses"' in plain["svg"]
    assert 'id="glasses"' not in run(ds, drop=["glasses"])["svg"]


def test_use_scales_a_donors_hair_by_the_ratio_of_head_widths(ds):
    svg = run(ds, use=[{"from": "kid/hair", "as": "hair", "kind": "hair"}])["svg"]
    assert 'id="hair"' in svg
    assert cx(svg, "hair") == pytest.approx(cx(svg, "head"), abs=8)
    kid = by(ds, "kid")
    hair = next(p for p in kid["parts"] if p["id"] == "hair")["box"]
    kid_ratio = (hair[2] - hair[0]) / kid["frames"]["hw"]
    assert width(svg, "hair") / width(svg, "p-face") == pytest.approx(kid_ratio, rel=0.15)


def test_use_replace_puts_new_eyes_where_the_old_ones_were(ds, plain):
    svg = run(ds, use=[{"from": "kid/eyes", "as": "eyes", "kind": "eyes", "replace": "eyes"}])["svg"]
    a, b = adapt._mid(box(svg, "eyes")), adapt._mid(box(plain["svg"], "eyes"))
    assert a[0] == pytest.approx(b[0], abs=3) and a[1] == pytest.approx(b[1], abs=3)


def test_use_of_a_prop_puts_it_inside_the_arm(ds):
    svg = run(ds, use=[{"from": "ball", "on": "arm-r", "as": "ball"}])["svg"]
    root = ET.fromstring(svg)
    arm = next(e for e in root.iter() if e.get("id") == "arm-r")
    assert any(e.get("id") == "ball" for e in arm.iter())
    assert svgkit.validate_svg(svg, (600, 900)) == []


def test_keep_cuts_a_moustache_out_of_the_beard(ds, plain):
    built = run(ds, use=[{"from": "man/beard", "as": "moustache", "kind": "facial-hair", "replace": "beard",
                          "keep": [0.1, 0.0, 0.9, 0.4]}])
    b, m = box(plain["svg"], "beard"), box(built["svg"], "moustache")
    assert 'id="beard"' not in built["svg"]
    assert (m[3] - m[1]) < 0.6 * (b[3] - b[1])


def test_recolour_a_part_and_the_skin(ds, plain):
    assert set(fills(run(ds, recolour=[{"part": "torso", "to": "#C02020"}])["svg"], "torso")) == {"#C02020"}
    svg = run(ds, recolour=[{"part": "skin", "to": "#804020"}])["svg"]
    for gid in ("p-face", "neck", "ears"):
        assert plain["svg"] != svg and not set(fills(svg, gid)) & {SKIN.upper(), TONE.upper()}, gid
    base_fill, tone_fill = fills(svg, "p-face")[0], fills(svg, "p-face")[1]
    assert lum(tone_fill) < lum(base_fill)
    assert abs(lum(base_fill) - lum("#804020")) < 12


def test_handle_head_width_widens_the_head(ds, plain):
    svg = run(ds, handles={"head_width": 1.2})["svg"]
    assert width(svg, "head") / width(plain["svg"], "head") == pytest.approx(1.2, rel=0.06)


def test_handle_eye_distance_moves_the_eyes_apart(ds, plain):
    def gap(s):
        return cx(s, "eye-r") - cx(s, "eye-l")
    assert gap(run(ds, handles={"eye_distance": 1.2})["svg"]) > 1.1 * gap(plain["svg"])


def test_handle_body_width_widens_the_torso(ds, plain):
    svg = run(ds, handles={"body_width": 1.2})["svg"]
    assert width(svg, "torso") / width(plain["svg"], "torso") == pytest.approx(1.2, rel=0.08)


def test_edit_move_y_is_a_percent_of_the_head_width(ds, plain):
    built = run(ds, edits=[{"part": "hat", "move_y": -10}])

    def rise(b):                       # the hat's centre above the face's, in the donor's own units
        return (adapt._mid(box(b["svg"], "hat"))[1] - adapt._mid(box(b["svg"], "p-face"))[1]) / b["rig"]["scale"]
    assert rise(built) - rise(plain) == pytest.approx(-0.10 * by(ds, "man")["frames"]["hw"], abs=3)


def test_the_three_mouths_share_a_top_edge_and_centre(plain):
    boxes = [box(plain["svg"], f"mouth-{s}") for s in adapt.MOUTH_STATES]
    for b in boxes[1:]:
        assert b[1] == pytest.approx(boxes[0][1], abs=2)
        assert adapt._mid(b)[0] == pytest.approx(adapt._mid(boxes[0])[0], abs=2)


def test_an_open_mouth_gets_squashed_states_unless_a_closed_one_is_given(ds, plain_kid):
    notes = " ".join(plain_kid["notes"])
    assert "mouth-closed is" in notes and "mouth-half is" in notes and "squashed" in notes
    given = adapt.run_recipe({"base": "kid", "mouths": {"closed": "man/mouth"}}, ds)
    assert not any(n.startswith("mouth-closed is") for n in given["notes"])


def test_full_figure_has_legs_shoes_hands_and_joints(ds, plain_kid):
    svg = plain_kid["svg"]
    ids = {e.get("id") for e in ET.fromstring(svg).iter()}
    assert {"leg-l", "leg-r", "shoe-l", "shoe-r", "hand-l", "hand-r"} <= ids
    arm = next(e for e in ET.fromstring(svg).iter() if e.get("id") == "arm-l")
    assert all(arm.get(a) for a in ("data-shoulder", "data-elbow", "data-wrist", "data-hand"))
    leg = next(e for e in ET.fromstring(svg).iter() if e.get("id") == "leg-l")
    assert leg.get("data-pivot") and leg.get("data-ankle")
    assert svgkit.validate_rig_extras(svg, (600, 900)) == []
    assert plain_kid["rig"]["bust"] is False
    probs = adapt.check_character(svg)
    assert not any("gap opens" in p or "comes loose" in p for p in probs), probs


# ------------------------------------------------------------------ check_character on hand-written drawings
def drawing(arm_l='<rect x="190" y="400" width="60" height="300" fill="#335"/>', arm_l_pivot="235 420", extra="",
            mouth_open_y=340) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">
<g id="body" data-pivot="300 880">
<rect x="220" y="380" width="160" height="340" fill="#335"/>
<g id="head" data-pivot="300 390">
<ellipse cx="300" cy="300" rx="80" ry="100" fill="#eb9"/>
<g id="brows"><rect x="250" y="260" width="30" height="6" fill="#222"/><rect x="320" y="260" width="30" height="6" fill="#222"/></g>
<g id="eyes"><g id="eye-l"><ellipse cx="265" cy="290" rx="12" ry="8" fill="#222"/></g>
<g id="eye-r"><ellipse cx="335" cy="290" rx="12" ry="8" fill="#222"/></g></g>
<g id="mouth-closed"><rect x="275" y="340" width="50" height="8" fill="#722"/></g>
<g id="mouth-half" opacity="0"><rect x="275" y="340" width="50" height="16" fill="#722"/></g>
<g id="mouth-open" opacity="0"><rect x="275" y="{mouth_open_y}" width="50" height="30" fill="#722"/></g>
</g>
<g id="arm-l" data-pivot="{arm_l_pivot}">{arm_l}</g>
<g id="arm-r" data-pivot="365 420"><rect x="350" y="400" width="60" height="300" fill="#335"/></g>
{extra}</g></svg>"""


def test_a_sound_drawing_has_no_problems():
    assert adapt.check_character(drawing()) == []


def test_an_arm_that_touches_the_body_only_at_a_corner_comes_loose():
    svg = drawing(arm_l='<rect x="190" y="700" width="33" height="150" fill="#335"/>', arm_l_pivot="200 710")
    assert any(p.startswith("arm raise left") and "a part comes loose" in p for p in adapt.check_character(svg))


def test_a_shape_outside_the_canvas_is_reported():
    svg = drawing(extra='<rect x="560" y="500" width="90" height="40" fill="#335"/>')
    assert any("outside the canvas" in p for p in adapt.check_character(svg))


def test_a_misplaced_open_mouth_is_reported():
    assert any("#mouth-open is not where #mouth-closed is" in p for p in adapt.check_character(drawing(mouth_open_y=540)))


# ------------------------------------------------------------------ smaller pieces
def circle_sub(r=100.0, c=(150.0, 150.0), n=200) -> np.ndarray:
    ang = np.linspace(0, 2 * math.pi, n + 1)
    h = 4 / 3 * math.tan((ang[1] - ang[0]) / 4) * r
    pts = [np.array([c[0] + r, c[1]])]
    for a, b in zip(ang[:-1], ang[1:]):
        p0 = np.array([c[0] + r * math.cos(a), c[1] + r * math.sin(a)])
        p1 = np.array([c[0] + r * math.cos(b), c[1] + r * math.sin(b)])
        t0 = np.array([-math.sin(a), math.cos(a)])
        t1 = np.array([-math.sin(b), math.cos(b)])
        pts += [p0 + t0 * h, p1 - t1 * h, p1]
    return np.array(pts)


def test_refit_circle_has_fewer_points_and_stays_round():
    sub = circle_sub()
    out = adapt._refit(sub, 0.5, 1.0)
    assert len(out) < len(sub) / 4
    r = np.linalg.norm(sp.flatten(out, 8) - np.array([150.0, 150.0]), axis=1)
    assert np.abs(r - 100).max() < 1.0


def test_refit_keeps_the_corners_of_a_square():
    pts = [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)]
    sub = [np.array(pts[0], float)]
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = np.array(a, float), np.array(b, float)
        sub += [a + (b - a) / 3, a + 2 * (b - a) / 3, b]
    out = adapt._refit(np.array(sub), 0.5, 1.0)
    flat = sp.flatten(out, 8)
    assert flat.min(axis=0) == pytest.approx([0, 0], abs=1.0) and flat.max(axis=0) == pytest.approx([100, 100], abs=1.0)


def test_path_data_round_trips_through_parse_d():
    sub = np.array([[10.25, -3.5], [14.7, -9.12], [30.33, -8.9], [40.05, 2.4], [41.5, 12.66], [20.1, 20.9], [5.5, 14.25],
                    [0.5, 10.1], [-2.35, 6.8], [10.25, -3.5]])
    got = sp.parse_d(adapt._d([sub], 1))
    assert len(got) == 1 and got[0].shape == sub.shape
    assert np.abs(got[0] - sub).max() <= 0.06


# ------------------------------------------------------------------ write_recipes with a fake LLM
GOOD_A = {"id": "a", "base": "man", "drop": ["hat", "glasses", "beard"], "recolour": [{"part": "torso", "to": "#C02020"}]}
GOOD_B = {"id": "b", "base": "man", "drop": ["hat", "glasses", "beard"], "recolour": [{"part": "torso", "to": "#2040C0"}]}


class FakeLLM:
    def __init__(self, answers, then_fail=False) -> None:
        self.answers, self.then_fail = list(answers), then_fail
        self.calls, self.rejected, self.images_exist = [], [], []

    def ask(self, name, variables, *, schema=None, images=None, model=None, effort=None, max_tokens=None, validate=None,
            retries=1, **kw):
        self.calls.append({"name": name, "variables": variables, "schema": schema, "images": images, "model": model})
        self.images_exist = [Path(p).is_file() for p in images or []]
        for data in self.answers:
            try:
                if validate:
                    validate(data)
                return data
            except ValueError as e:
                self.rejected.append(str(e))
        raise LLMError("gave up")


def test_write_recipes_asks_the_prompt_with_its_variables(ds):
    llm = FakeLLM([{"recipes": [GOOD_A, GOOD_B]}])
    out = adapt.write_recipes({"id": "c1", "name": "Old Baker"}, ds, llm=llm, model="m", n=2)
    call = llm.calls[0]
    assert call["name"] == adapt.PROMPT and call["schema"] is adapt.RECIPES_SCHEMA and call["model"] == "m"
    assert set(call["variables"]) == {"n", "brief", "catalogue", "pictures", "part_kinds", "handles"}
    assert "Old Baker" in call["variables"]["brief"]
    assert len(call["images"]) == 2 and llm.images_exist == [True, True]
    assert [r["id"] for r in out] == ["a", "b"] and out[0] == adapt.normalise(GOOD_A)
    assert llm.rejected == []


def test_a_recipe_that_keeps_the_donor_is_sent_back(ds):
    llm = FakeLLM([{"recipes": [{"id": "a", "base": "man"}]}, {"recipes": [GOOD_A]}])
    out = adapt.write_recipes({"id": "c1"}, ds, llm=llm, model="m", n=1)
    assert len(llm.rejected) == 1 and "donor's own" in llm.rejected[0]
    assert [r["id"] for r in out] == ["a"]


def test_an_llm_error_after_seeing_recipes_returns_those_that_run(ds):
    llm = FakeLLM([{"recipes": [GOOD_A, {"id": "z", "base": "nobody"}]}])
    out = adapt.write_recipes({"id": "c1"}, ds, llm=llm, model="m", n=2)
    assert [r["id"] for r in out] == ["a"]


def test_an_llm_error_with_nothing_seen_propagates(ds):
    with pytest.raises(LLMError):
        adapt.write_recipes({"id": "c1"}, ds, llm=FakeLLM([]), model="m", n=1)


def test_the_prompt_file_has_every_variable():
    text = (ROOT / "prompts" / f"{adapt.PROMPT}.md").read_text(encoding="utf-8")
    for var in ("n", "brief", "catalogue", "pictures", "part_kinds", "handles"):
        assert "{{" + var + "}}" in text


# ------------------------------------------------------------------ pictures (need a browser)
def _browser_ready() -> bool:
    try:
        from reelgen.looktrace import render
        return Path(render._browser()).exists()
    except Exception:
        return False


def test_acting_sheet_writes_a_wide_png(plain, tmp_path):
    if not _browser_ready():
        pytest.skip("no browser to render with")
    out = adapt.acting_sheet(plain["svg"], tmp_path / "a.png", paper="#EEEEEE")
    assert Path(out).is_file() and Image.open(out).width >= 1000


def test_lineup_scores_and_writes_the_picture(plain, ds, tmp_path):
    if not _browser_ready():
        pytest.skip("no browser to render with")
    crop = by(ds, "man")["crop"]
    seen = []

    def ask(state, questions):
        seen.append((set(state), set(questions)))
        return {"answers": {"artist": {"noul": 0.8}, "person": {"noul": 0.1}, "logo": {"noul": 0.0}}}
    scores = adapt.lineup([{"name": "a", "svg": plain["svg"]}], crop, tmp_path / "l.png", ask=ask)
    assert len(scores) == 1 and {"name": "a", "same_artist": 0.8, "same_person": 0.1, "logo": 0.0}.items() <= scores[0].items()
    assert (tmp_path / "l.png").is_file() and seen[0] == ({"a", "b"}, {"artist", "person", "logo"})
    blank = adapt.lineup([{"name": "a", "svg": plain["svg"]}], crop, tmp_path / "m.png", ask=None)
    assert blank[0]["same_artist"] is None and blank[0]["same_person"] is None and blank[0]["logo"] is None


# ------------------------------------------------------------------ whole heads, faces in view, nothing floating
def capped_look(tmp_path, diff=None):
    """A man whose skull stops where his cap begins (the tracer never saw the top of his head)."""
    m = (Model(400, 600)
         .part("torso", "clothing", (rect_d(100, 380, 300, 600), TORSO))
         .part("face", "skin", (rect_d(120, 200, 280, 400), SKIN))
         .part("mouth", "mouth", (rect_d(170, 340, 230, 352), "#7A2E2E"))
         .part("eyes", "eyes", (oval_d(165, 260, 14, 8), "#222222", "base", "l"), (oval_d(235, 260, 14, 8), "#222222", "base", "r"))
         .part("cap", "headwear", (rect_d(110, 120, 290, 206), "#884422")))
    trace = tmp_path / "look" / "trace"
    write_subject(trace, "capped", m)
    (trace / "subjects.json").write_text(json.dumps([{"id": "capped", "kind": "character", "name": "a man in a cap", "diff": diff}]))
    return adapt.donors(tmp_path / "look")


def test_a_head_that_stops_at_its_hat_must_stay_covered(tmp_path, ds):
    capped = capped_look(tmp_path)
    cap = next(p for p in capped[0]["parts"] if p["id"] == "cap")
    assert cap.get("hides_head") and "NOT DRAWN UNDER IT" in adapt.catalogue(capped)
    assert not any(p.get("hides_head") for p in by(ds, "man")["parts"])          # his head is drawn under the hat
    kept = adapt.run_recipe({"base": "capped"}, capped)
    bare = adapt.run_recipe({"base": "capped", "drop": ["cap"]}, capped)
    assert kept["changes"]["head_top"] == "covered" and bare["changes"]["head_top"] == "cut"
    assert any("straight cut" in p for p in adapt.check_character(bare["svg"], changes=bare["changes"]))
    assert not any("straight cut" in p for p in adapt.check_character(kept["svg"], changes=kept["changes"]))


def test_catalogue_says_how_well_a_donor_was_traced(tmp_path):
    assert "BADLY TRACED" in adapt.catalogue(capped_look(tmp_path / "a", diff=0.2))
    assert "Traced cleanly" in adapt.catalogue(capped_look(tmp_path / "b", diff=0.03))


def test_eyes_behind_another_part_are_reported(ds, plain):
    b = run(ds, use=[{"from": "ball", "as": "blob", "on": "head", "move_y": 40}])
    assert any("eyes" in h for h in b["changes"]["hidden"])
    assert any("behind blob" in p for p in adapt.check_character(b["svg"], changes=b["changes"]))
    assert "hidden" not in plain["changes"]


def test_a_part_floating_free_of_the_figure_is_reported(ds, plain):
    b = run(ds, use=[{"from": "ball", "as": "balloon", "on": "head", "scale": 0.5, "move_y": -120}])
    assert any("separate pieces" in p for p in adapt.check_character(b["svg"]))
    assert not any("separate pieces" in p for p in adapt.check_character(plain["svg"]))


def test_dropping_a_part_takes_the_shading_under_it_along(ds, plain):
    assert len(fills(plain["svg"], "p-face")) == 2                                # base and the tone under the beard
    assert fills(run(ds, drop=["beard"])["svg"], "p-face") == [SKIN]


def test_recolour_by_a_name_that_is_also_a_kind_paints_both(ds):
    b = adapt.run_recipe({"base": "kid", "use": [{"from": "man/beard", "as": "braid", "kind": "hair", "move_x": 60}],
                          "recolour": [{"part": "hair", "to": "#101010"}]}, ds)
    assert fills(b["svg"], "hair") == ["#101010"] and fills(b["svg"], "braid") == ["#101010"]
