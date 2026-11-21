"""looktrace.body: the standing figure drawn by code under a traced head, its spec, outfit and checks.

The synthetic look is copied from test_looktrace_adapt.py (this file is self-contained). Tests marked [browser] need
headless Chrome and node and are skipped without them. No network, no real LLM, no real Jev.
"""
from __future__ import annotations

import json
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
from reelgen.looktrace import adapt, body

K = 0.5522847498
SKIN, TONE, TORSO = "#E8BA92", "#C99A72", "#3A5F8A"
HEX = re.compile(r"#[0-9A-Fa-f]{6}$")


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
    (trace / "subjects.json").write_text(json.dumps([
        {"id": "ball", "kind": "prop", "name": "a ball"}, {"id": "man", "kind": "character", "name": "a man"},
        {"id": "kid", "kind": "character", "name": "a kid"}]))
    return adapt.donors(look)


@pytest.fixture(scope="module")
def bust(ds):
    return adapt.run_recipe({"base": "man"}, ds)


@pytest.fixture(scope="module")
def built(bust, ds):
    return adapt.build_parts(bust["recipe"], ds)          # parts, r, base, notes


@pytest.fixture(scope="module")
def fig(bust, ds):
    return body.stand(bust, ds)


class FakeLLM:
    def __init__(self, answer=None):
        self.answer, self.calls, self.validate = answer, [], None

    def ask(self, name, variables, *, schema=None, images=None, model=None, effort=None, max_tokens=None, validate=None,
            retries=1, **kw):
        self.calls.append({"name": name, "variables": variables, "images": images, "model": model})
        self.validate = validate
        return self.answer


def tag(el):
    return el.tag.rsplit("}", 1)[-1]


def find(svg, gid):
    return next(e for e in ET.fromstring(svg).iter() if e.get("id") == gid)


def pair(s):
    x, y = s.split()
    return float(x), float(y)


def direct_fills(el):
    return [c.get("fill") for c in el if tag(c) == "path"]


def outfit_of(fig, **over):
    o = json.loads(json.dumps(fig["outfit"]))
    for path, v in over.items():
        a, b = path.split("__")
        o[a][b] = v
    return o


def all_in_range(spec):
    for key, d in body.DEFAULT_SPEC.items():
        if key in ("head_share", "shoulders", "hips"):
            lo, hi = body.LIMITS[key]
            assert all(lo <= spec[key][a] <= hi for a in body.AGES)
        elif isinstance(d, dict):
            for k, v in d.items():
                if not isinstance(v, str):
                    lo, hi = body.LIMITS[f"{key}.{k}"]
                    assert lo <= spec[key][k] <= hi
        else:
            lo, hi = body.LIMITS[key]
            assert lo <= spec[key] <= hi


# ================================================================== 1. normalise_spec
def test_normalise_none_is_the_defaults_inside_limits():
    s = body.normalise_spec(None)
    assert s == body.DEFAULT_SPEC
    all_in_range(s)


def test_normalise_clamps_and_spreads_and_falls_back():
    s = body.normalise_spec({"torso_length": 5, "head_share": 0.3, "shoulders": {"child": 99, "adult": -1},
                             "hand": {"style": "claw", "size": "big"}, "shade": {"side": "up", "strength": 9},
                             "leg": {"width": None, "taper": float("nan")}, "neck": "rubbish", "arm": [1]})
    all_in_range(s)
    assert s["torso_length"] == body.LIMITS["torso_length"][1]
    assert s["head_share"] == {"child": 0.3, "adult": 0.3, "elder": 0.3}
    assert s["shoulders"]["child"] == body.LIMITS["shoulders"][1] and s["shoulders"]["adult"] == body.LIMITS["shoulders"][0]
    assert s["shoulders"]["elder"] == body.DEFAULT_SPEC["shoulders"]["elder"]
    assert s["hand"] == {"style": "mitten", "size": body.DEFAULT_SPEC["hand"]["size"]}
    assert s["shade"] == {"side": "right", "strength": body.LIMITS["shade.strength"][1]}
    assert s["leg"] == body.DEFAULT_SPEC["leg"] and s["neck"] == body.DEFAULT_SPEC["neck"] and s["arm"] == body.DEFAULT_SPEC["arm"]


def test_normalise_keeps_valid_words_in_any_case():
    s = body.normalise_spec({"hand": {"style": "TRACED"}, "shade": {"side": "None"}})
    assert s["hand"]["style"] == "traced" and s["shade"]["side"] == "none"


# ================================================================== 2. spec_problems
def test_default_spec_has_no_problems():
    assert body.spec_problems(body.DEFAULT_SPEC) == []


def test_spec_problems_reports_each_kind():
    spec = json.loads(json.dumps(body.DEFAULT_SPEC))
    del spec["torso_length"]
    spec["torso_round"] = "round"
    spec["arm"]["width"] = 9
    spec["head_share"] = {"child": 0.3, "adult": 0.4, "elder": 0.4}
    probs = body.spec_problems(spec)
    assert any(p.startswith("torso_length must be a number") for p in probs)
    assert any(p.startswith("torso_round must be a number") for p in probs)
    assert any(p.startswith("arm.width is 9") for p in probs)
    assert any("head_share.child must not be smaller" in p for p in probs)
    assert body.spec_problems("x") == ["the spec must be an object"]


# ================================================================== 3. ages
@pytest.mark.parametrize("brief,want", [({"age": 60}, 60.0), ({"age": "60"}, 60.0), ({"age": "about 10 years old"}, 10.0),
                                        (None, 30.0), ({}, 30.0), ({"age": "ageless"}, 30.0)])
def test_age(brief, want):
    assert body._age(brief) == want


def test_by_age():
    t = {"child": 1.0, "adult": 2.0, "elder": 4.0}
    assert body._by_age(t, 8) == 1.0 and body._by_age(t, 12) == 1.0
    assert body._by_age(t, 18) == body._by_age(t, 30) == body._by_age(t, 50) == 2.0
    assert body._by_age(t, 60) == body._by_age(t, 75) == 4.0
    assert 1.0 < body._by_age(t, 15) < 2.0 and 2.0 < body._by_age(t, 55) < 4.0


# ================================================================== 4. body_spec
def test_cached_spec_is_normalised_and_the_llm_is_not_asked(tmp_path):
    (tmp_path / "trace").mkdir()
    (tmp_path / "trace" / "body.json").write_text(json.dumps({"spec": {"torso_length": 5}}))
    llm = FakeLLM({})
    s = body.body_spec(tmp_path, llm=llm, model="m")
    assert s == body.normalise_spec({"torso_length": 5}) and llm.calls == []


def test_no_cache_and_no_llm_gives_defaults_and_writes_nothing(tmp_path):
    assert body.body_spec(tmp_path) == body.DEFAULT_SPEC
    assert not (tmp_path / "trace").exists()


def look_with_ref(tmp_path):
    (tmp_path / "refs").mkdir()
    Image.new("RGB", (32, 32), (200, 200, 200)).save(tmp_path / "refs" / "ref_1.png")
    return tmp_path


def test_body_spec_asks_once_writes_the_cache_and_validates(tmp_path):
    look = look_with_ref(tmp_path)
    answer = {"why": "chunky", **json.loads(json.dumps(body.DEFAULT_SPEC)), "torso_length": 0.5}
    llm = FakeLLM(answer)
    s = body.body_spec(look, llm=llm, model="mm")
    assert s == body.normalise_spec(answer) and s["torso_length"] == 0.5
    assert llm.calls[0]["name"] == body.SPEC_PROMPT and llm.calls[0]["model"] == "mm"
    saved = json.loads((look / "trace" / "body.json").read_text())
    assert saved["spec"] == s and saved["why"] == "chunky"
    llm.validate(answer)                                                    # a good answer passes
    with pytest.raises(ValueError):
        llm.validate({**answer, "torso_length": 3})
    # a second call reads the cache; force asks again
    body.body_spec(look, llm=llm, model="mm")
    assert len(llm.calls) == 1
    body.body_spec(look, llm=llm, model="mm", force=True)
    assert len(llm.calls) == 2


def test_no_frames_means_defaults_even_with_an_llm(tmp_path):
    llm = FakeLLM({})
    assert body.body_spec(tmp_path, llm=llm) == body.DEFAULT_SPEC and llm.calls == []


# ================================================================== 5. default_outfit
def test_default_outfit(built):
    parts, r, base, notes = built
    o = body.default_outfit(parts, base)
    assert set(o) == {"top", "bottom", "shoes", "keep"}
    for c in (o["top"]["colour"], o["bottom"]["colour"], o["shoes"]["colour"]):
        assert HEX.match(c)
    have = {p["id"] for p in body._body_parts(parts)}
    assert set(o["keep"]) <= have
    probs = body.outfit_problems(o, parts)
    print("default outfit problems:", probs)
    assert all("nearly the same" in p for p in probs)


# ================================================================== 6. normalise_outfit
FALLBACK = {"top": {"colour": "#111111", "length": "hip", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""},
            "bottom": {"kind": "trousers", "colour": "#222222"}, "shoes": {"colour": "#333333"}, "keep": ["a"]}


def test_normalise_outfit_none_is_the_fallback():
    assert body.normalise_outfit(None, FALLBACK) == FALLBACK


def test_normalise_outfit_keeps_good_values_and_replaces_bad_ones():
    o = body.normalise_outfit({"top": {"colour": "#abcdef", "length": "ankle", "sleeves": "wings", "cuff_colour": "red"},
                               "bottom": {"kind": "kilt", "colour": "blue"}, "shoes": {"colour": " #aa00bb "}, "keep": "all"}, FALLBACK)
    assert o["top"] == {"colour": "#ABCDEF", "length": "ankle", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""}
    assert o["bottom"] == {"kind": "trousers", "colour": "#222222"}
    assert o["shoes"]["colour"] == "#AA00BB" and o["keep"] == ["a"]
    o2 = body.normalise_outfit({"top": {"length": "bad"}, "bottom": {"kind": "skirt"}, "keep": ["x", 3]}, FALLBACK)
    assert o2["top"]["length"] == "hip" and o2["bottom"]["kind"] == "skirt" and o2["keep"] == ["x", "3"]


# ================================================================== 7. outfit_problems
def test_outfit_problems(built):
    parts = built[0]
    good = {"top": {"colour": "#AA3322", "length": "hip", "sleeves": "long", "sleeve_colour": "", "cuff_colour": ""},
            "bottom": {"kind": "trousers", "colour": "#223344"}, "shoes": {"colour": "#111111"}, "keep": []}
    assert body.outfit_problems(good, parts) == []

    def with_(**over):
        o = json.loads(json.dumps(good))
        for path, v in over.items():
            a, b = path.split("__")
            o[a][b] = v
        return o
    assert any("top.colour must be a colour" in p for p in body.outfit_problems(with_(top__colour="red"), parts))
    assert any("top.sleeve_colour" in p for p in body.outfit_problems(with_(top__sleeve_colour="red"), parts))
    assert any("top.length must be one of" in p for p in body.outfit_problems(with_(top__length="long"), parts))
    assert any("top.sleeves must be one of" in p for p in body.outfit_problems(with_(top__sleeves="wings"), parts))
    assert any("bottom.kind must be one of" in p for p in body.outfit_problems(with_(bottom__kind="kilt"), parts))
    bad_keep = {**good, "keep": ["face"]}
    assert any('keep: "face" is not a clothing part' in p for p in body.outfit_problems(bad_keep, parts))
    same = with_(bottom__colour="#AA3324")
    assert any("nearly the same" in p for p in body.outfit_problems(same, parts))
    assert not any("nearly the same" in p for p in body.outfit_problems(with_(bottom__colour="#AA3324", top__length="knee"), parts))


# ================================================================== 8. stand
def test_stand_validates_and_has_the_cast_structure(fig):
    svg = fig["svg"]
    assert svgkit.validate_svg(svg, (600, 900)) == []
    assert svgkit.validate_rig_extras(svg, (600, 900)) == []
    kids = list(find(svg, "body"))
    assert [tag(k) for k in kids][0] == "ellipse"
    assert [k.get("id") for k in kids[1:]] == ["leg-l", "leg-r", "torso", "arm-l", "arm-r", "head"]


def test_stand_pivots_and_hands(fig):
    svg = fig["svg"]
    piv = {g: pair(find(svg, g).get("data-pivot")) for g in ("arm-l", "arm-r", "leg-l", "leg-r")}
    hands = {g: pair(find(svg, g).get("data-hand")) for g in ("arm-l", "arm-r")}
    for p in list(piv.values()) + list(hands.values()):
        assert 0 <= p[0] <= 600 and 0 <= p[1] <= 900
    for g in ("arm-l", "arm-r"):
        assert hands[g][1] > piv[g][1]
    for g in ("leg-l", "leg-r"):
        assert max(piv["arm-l"][1], piv["arm-r"][1]) < piv[g][1] < 880
    assert piv["arm-l"][0] < 300 < piv["arm-r"][0] and piv["leg-l"][0] < 300 < piv["leg-r"][0]


def test_stand_is_tall_enough(fig):
    leaves, _ = adapt._leaves(fig["svg"])
    b = adapt._box([leaf for leaf in leaves if not leaf["hidden"]])
    assert b[3] - b[1] >= 630


def test_stand_takes_a_bare_recipe(bust, ds, fig):
    assert body.stand(bust["recipe"], ds)["svg"] == fig["svg"]


def test_a_child_is_drawn_bigger_headed(bust, ds):
    child = body.stand(bust, ds, brief={"age": 9})["layout"]
    adult = body.stand(bust, ds, brief={"age": 30})["layout"]
    assert child["head_share"] > adult["head_share"] and child["scale"] > adult["scale"]


def test_arm_extra_lengthens_the_arms(bust, ds):
    a = body.stand(bust, ds)["layout"]["arm_len"]
    b = body.stand(bust, ds, arm_extra=20)["layout"]["arm_len"]
    print("arm_len", a, "->", b)
    assert b >= a


def test_sleeves_short_gives_two_fills_in_the_arm(fig, bust, ds):
    f = body.stand(bust, ds, outfit=outfit_of(fig, top__sleeves="short"))
    assert len(set(direct_fills(find(f["svg"], "arm-l")))) == 2


def test_long_sleeves_with_a_cuff_colour(fig, bust, ds):
    f = body.stand(bust, ds, outfit=outfit_of(fig, top__sleeves="long", top__cuff_colour="#FF00AA"))
    assert "#FF00AA" in direct_fills(find(f["svg"], "arm-l"))


def test_shorts_have_two_fills_in_the_leg(fig, bust, ds):
    f = body.stand(bust, ds, outfit=outfit_of(fig, bottom__kind="shorts"))
    assert len(set(direct_fills(find(f["svg"], "leg-l")))) == 2


def test_skirt_and_trousers_draw_a_bottom_inside_the_torso(fig, bust, ds):
    for kind in ("skirt", "trousers"):
        f = body.stand(bust, ds, outfit=outfit_of(fig, bottom__kind=kind))
        assert any(c.get("id") == "bottom" for c in find(f["svg"], "torso"))


def test_a_long_top_with_no_bottom_has_no_bottom_group(fig, bust, ds):
    f = body.stand(bust, ds, outfit=outfit_of(fig, top__length="ankle", bottom__kind="none"))
    assert not any(c.get("id") == "bottom" for c in find(f["svg"], "torso"))


def test_colours_are_hex(fig):
    assert set(fig["colours"]) == {"sleeve", "hand", "leg", "shoe", "top"}
    assert all(HEX.match(c) for c in fig["colours"].values())


def test_untouched_donor_passes_the_geometry_checks(fig):
    probs = adapt.check_character(fig["svg"], changes=fig["changes"])
    print("check_character:", probs)
    bad = ("outside the canvas", "gap opens", "comes loose", "separate pieces")
    assert not [p for p in probs if any(w in p for w in bad)]


def test_extreme_spec_raises_or_validates(bust, ds):
    spec = {"shoulders": 2.2, "arm": {"angle": 20}}
    try:
        f = body.stand(bust, ds, spec)
    except body.BodyError as e:
        print("BodyError:", e)
        return
    print("validated figure, layout angle", f["layout"]["angle"])
    assert svgkit.validate_svg(f["svg"], (600, 900)) == []


# ================================================================== 9. neckline
def test_neckline_on_the_synthetic_bust(built):
    parts, r, base, notes = built
    skull = next(p for p in parts if p["kind"] in adapt.SKULL)
    sb = adapt._box(skull["shapes"])
    ids = body.neckline(parts, base, ((sb[0] + sb[2]) / 2, sb[3]), sb[2] - sb[0])
    print("neckline:", ids)
    assert set(ids) <= {p["id"] for p in body._body_parts(parts)}


def test_neckline_keeps_a_whole_central_part_and_drops_one_running_off_the_sides(built):
    parts, r, base, notes = built
    skull = next(p for p in parts if p["kind"] in adapt.SKULL)
    sb = adapt._box(skull["shapes"])
    anchor, hw = ((sb[0] + sb[2]) / 2, sb[3]), sb[2] - sb[0]
    w, h = base["size"]

    def part(pid, pts):
        return {"id": pid, "kind": "clothing", "slot": "body", "z": 99,
                "shapes": [body._shape(body._rounded(pts, [0] * 4), "#AA2222")]}
    x, y = anchor
    scarf = part("scarf", [(x - 0.2 * hw, y), (x + 0.2 * hw, y), (x + 0.2 * hw, y + 0.3 * hw), (x - 0.2 * hw, y + 0.3 * hw)])
    wide = part("wide", [(0, y), (w, y), (w, y + 0.3 * hw), (0, y + 0.3 * hw)])
    ids = body.neckline(parts + [scarf, wide], base, anchor, hw)
    assert "scarf" in ids and "wide" not in ids


# ================================================================== 10. check_figure without a browser
def test_check_figure_without_a_browser(fig):
    res = body.check_figure(fig["svg"], browser=False)
    assert isinstance(res["problems"], list) and res["rig"] is None and res["rest_diff"] is None


# ================================================================== 11. write_outfits
@pytest.fixture
def fake_png(monkeypatch):
    from reelgen.looktrace import render

    def svg_to_png(svg, dest, w, h, background="#FFFFFF"):
        Image.new("RGB", (8, 8), (255, 255, 255)).save(dest)
        return Path(dest)
    monkeypatch.setattr(render, "svg_to_png", svg_to_png)


def test_write_outfits(ds, bust, fake_png):
    b2 = adapt.run_recipe({"id": "other", "base": "kid"}, ds)
    b1 = {**bust, "recipe": {**bust["recipe"], "id": "first"}}
    answer = {"outfits": [{"id": "other", "top": {"colour": "#112233", "length": "knee", "sleeves": "short"},
                           "bottom": {"kind": "skirt", "colour": "#445566"}, "shoes": {"colour": "#010203"}, "keep": []},
                          {"id": "first", "top": {"colour": "#AA3322", "length": "hip", "sleeves": "long"},
                           "bottom": {"kind": "trousers", "colour": "#223344"}, "shoes": {"colour": "#111111"}, "keep": []}]}
    llm = FakeLLM(answer)
    outs = body.write_outfits({"id": "c"}, [b1, b2], ds, llm=llm, model="m")
    assert len(outs) == 2 and llm.calls[0]["name"] == body.OUTFIT_PROMPT
    assert outs[0]["top"]["colour"] == "#AA3322" and outs[1]["top"]["length"] == "knee" and outs[1]["bottom"]["kind"] == "skirt"
    for o in outs:
        assert set(o) == {"top", "bottom", "shoes", "keep"} and set(o["top"]) == {"colour", "length", "sleeves", "sleeve_colour", "cuff_colour"}
    llm.validate(answer)
    with pytest.raises(ValueError, match="no outfit for candidate"):
        llm.validate({"outfits": [answer["outfits"][0]]})
    with pytest.raises(ValueError, match="is not a clothing part"):
        llm.validate({"outfits": [answer["outfits"][0], {**answer["outfits"][1], "keep": ["nonsense"]}]})
    with pytest.raises(ValueError):
        llm.validate({"nope": 1})


# ================================================================== 12. score
def test_score_without_ask_touches_nothing(fig):
    assert body.score(fig["svg"], fig["svg"], "missing.png", ask=None) == {"same_artist": None, "same_person": None, "same_as_bust": None}


# ================================================================== 13. cast_character without a browser
def test_cast_character_without_a_browser(ds, tmp_path_factory):
    look = tmp_path_factory.mktemp("look2")
    trace = look / "trace"
    write_subject(trace, "man", man_model())
    (trace / "subjects.json").write_text(json.dumps([{"id": "man", "kind": "character", "name": "a man"}]))
    out = body.cast_character({"id": "t", "age": 30}, look, llm=None, model="m", recipes=[{"base": "man"}, {"base": "nobody"}],
                              outfits=None, ask=None, browser=False)
    assert len(out["candidates"]) == 2 and out["lineup"] is None
    good = next(c for c in out["candidates"] if c["svg"])
    bad = next(c for c in out["candidates"] if c["svg"] is None)
    assert bad["problems"][0].startswith("the recipe does not run")
    assert svgkit.validate_svg(good["svg"], (600, 900)) == []


# ================================================================== browser tests
@pytest.fixture(scope="module")
def checked(fig):
    return body.check_figure(fig["svg"], load_config(), changes=fig["changes"], colours=fig["colours"], cid="t")


@needs_render
def test_check_figure_rigs_the_standing_figure(checked):
    print("problems:", checked["problems"], "notes:", checked["notes"])
    assert checked["rig"] is not None and checked["legs"] is True and checked["rest_diff"] < 0.012
    assert not [p for p in checked["problems"] if p.startswith("rig:")]


@needs_render
def test_pose_markup_and_face_cover(checked):
    rig = checked["rig"]
    marks = body.pose_markup(rig)
    assert set(marks) == set(body.POSES) and all(isinstance(v, str) and "<" in v for v in marks.values())
    cover = body.face_cover(rig, body.POSES)
    assert set(cover) == set(body.POSES)
    assert all(0 <= v <= 1 for v in cover.values()) and all(v <= body.FACE_COVER_MAX for v in cover.values()), cover


@needs_render
def test_build_figure(bust, ds):
    f = body.build_figure(bust, ds, None, load_config(), brief={"id": "t", "age": 30})
    assert f["svg"] and f["rig"] is not None and isinstance(f["problems"], list) and f["tries"] >= 1


@needs_render
def test_rows_picture(bust, ds, fig, checked, tmp_path):
    crop = next(d for d in ds if d["id"] == "man")["crop"]
    out = body.rows_picture([{"name": "t", "crop": crop, "bust_svg": bust["svg"], "svg": fig["svg"], "rig": checked["rig"],
                              "paper": "#FFFFFF"}], tmp_path / "rows.png")
    im = Image.open(out)
    assert Path(out).is_file() and im.width > im.height


@needs_render
def test_cast_character_with_a_browser(tmp_path_factory, tmp_path):
    look = tmp_path_factory.mktemp("look3")
    trace = look / "trace"
    write_subject(trace, "man", man_model())
    (trace / "subjects.json").write_text(json.dumps([{"id": "man", "kind": "character", "name": "a man"}]))
    out = body.cast_character({"id": "t", "age": 30}, look, llm=None, model="m", cfg=load_config(), recipes=[{"base": "man"}], outfits=[None],
                              ask=None, dest=tmp_path / "cast")
    assert len(out["candidates"]) == 1 and out["candidates"][0]["rig"] is not None
    assert out["lineup"] is not None and Path(out["lineup"]).is_file()


# ================================================================== added with the rig findings: shoulders, hands, pockets
def test_the_shoulders_knob_narrows_the_body(bust, ds):
    wide = body.stand(bust, ds)["layout"]
    narrow = body.stand(bust, ds, shoulders=0.8)["layout"]
    assert narrow["shoulder_half"] < wide["shoulder_half"] and narrow["s_dx"] < wide["s_dx"]


def test_shoulders_wider_than_an_arm_can_cross_are_drawn_narrower(bust, ds):
    spec = json.loads(json.dumps(body.DEFAULT_SPEC))
    spec["shoulders"] = {a: 2.2 for a in body.AGES}
    res = body.stand(bust, ds, spec)
    L = res["layout"]
    assert any("reach the other across the chest" in n for n in res["notes"])
    span = (L["hip_y"] - L["s_y"]) + 0.1 * L["leg_len"] + 0.55 * L["hand_w"]
    assert L["s_dx"] <= body.REACH_ACROSS * span + 1.0
    assert svgkit.validate_svg(res["svg"], (600, 900)) == []


def test_round_ovals_are_not_taken_for_a_hand(ds, bust):
    # the synthetic kid's hands are plain ovals: nothing to tell fingers by, so the body keeps mittens and says so
    assert body.traced_hand(ds) is None
    spec = json.loads(json.dumps(body.DEFAULT_SPEC))
    spec["hand"]["style"] = "traced"
    res = body.stand(bust, ds, spec)
    assert any("plain mittens" in n for n in res["notes"])
    assert svgkit.validate_svg(res["svg"], (600, 900)) == []


def test_a_whole_traced_hand_hangs_on_both_arms(tmp_path):
    look = tmp_path / "look"
    hand = "M250 420L330 420L330 460L290 460L290 540L250 540Z"      # an L: a palm with one finger, clear of the edges
    write_subject(look / "trace", "man", man_model().part("hands", "hand", (hand, SKIN)))
    (look / "trace" / "subjects.json").write_text(json.dumps([{"id": "man", "kind": "character", "name": "a man"}]))
    donors = adapt.donors(look)
    found = body.traced_hand(donors)
    assert found is not None and found["from"].startswith("man/hands")
    box = adapt._box(found["shapes"][:1])
    assert abs((box[2] - box[0]) - 1.0) < 1e-6 and found["length"] > 0.5 and 0 < found["palm"] < found["length"]
    spec = json.loads(json.dumps(body.DEFAULT_SPEC))
    spec["hand"]["style"] = "traced"
    res = body.stand({"base": "man", "drop": ["hands"]}, donors, spec)
    assert svgkit.validate_svg(res["svg"], (600, 900)) == []
    assert [p["from"] for p in res["parts"] if p["id"] in ("mitt-l", "mitt-r")] == [found["from"]] * 2
    for side in "lr":
        hx, hy = pair(find(res["svg"], f"arm-{side}").get("data-hand"))
        px, py = pair(find(res["svg"], f"arm-{side}").get("data-pivot"))
        assert hy > py and (hx < px if side == "l" else hx > px)


def test_a_small_pocket_on_a_head_tilt_is_a_note_not_a_problem(fig, monkeypatch):
    monkeypatch.setattr(adapt, "check_character", lambda svg, changes=None: [
        "head tilt: a gap opens inside the figure (0.4% of it)", "arm raise left: a gap opens inside the figure (0.4% of it)",
        "head tilt: a gap opens inside the figure (3.1% of it)"])
    res = body.check_figure(fig["svg"], browser=False)
    assert res["problems"] == ["arm raise left: a gap opens inside the figure (0.4% of it)",
                               "head tilt: a gap opens inside the figure (3.1% of it)"]
    assert len(res["notes"]) == 1 and "pocket" in res["notes"][0]


def test_build_figure_narrows_for_a_missed_count_and_lengthens_for_a_missed_head(bust, ds, monkeypatch):
    calls = []

    def fake_check(svg, cfg=None, **kw):
        n = len(calls)
        calls.append(n)
        problem = {0: "rig: pose count: the right hand ends 20 units from its target",
                   1: "rig: pose phone_r: the right hand ends 12 units from its target"}.get(n)
        return {"problems": [problem] if problem else [], "notes": [], "rig": None if problem else {"ok": True}, "rest_diff": 0.001,
                "legs": True, "reach": {0: 20.0, 1: 12.0}.get(n, 0.0), "cover": {}, "measure": None}

    monkeypatch.setattr(body, "check_figure", fake_check)
    res = body.build_figure(bust, ds, None, {}, browser=False)
    assert res["tries"] == 3 and res["shoulders"] < 1.0 and res["arm_extra"] == 18.0 and res["problems"] == []
    plain = body.stand(bust, ds)["layout"]
    assert res["layout"]["shoulder_half"] < plain["shoulder_half"] and res["layout"]["arm_len"] >= plain["arm_len"]
