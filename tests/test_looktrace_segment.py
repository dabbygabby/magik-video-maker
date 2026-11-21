"""Looks v3 segment.py: the region splitter, the numbered sheet, find_subjects and label_parts (Claude and Jev faked)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reelgen.looktrace import PART_KINDS, SUBJECT_KINDS, segment as sg

ROOT = Path(__file__).resolve().parent.parent
RED, BLUE, GREEN, WHITE = (200, 40, 40), (40, 60, 200), (40, 180, 60), (255, 255, 255)


# ---- helpers -------------------------------------------------------------------------------------------------------
def canvas(h, w, colour=WHITE):
    return np.full((h, w, 3), colour, dtype=np.uint8)


def fill(arr, x0, y0, x1, y1, colour):
    arr[y0:y1, x0:x1] = colour


class FakeLLM:
    """Stands in for reelgen.llm.LLM: records calls, answers from a queue, honours `validate` like the real one."""

    def __init__(self, *answers):
        self.queue = list(answers)
        self.calls: list[dict] = []

    def ask(self, name, variables, *, schema=None, images=(), model=None, effort=None, max_tokens=None,
            validate=None, retries=0):
        for p in images:
            assert Path(p).exists(), f"image {p} is gone at call time"
        self.calls.append({"name": name, "variables": variables, "schema": schema, "images": list(images),
                           "model": model, "validate": validate})
        answer = self.queue.pop(0)
        data = answer(name, variables) if callable(answer) else answer
        if validate is not None:
            validate(data)
        return data


class FakeAsk:
    """Stands in for jev.ask: `answers` is a list of (left, top, right, bottom, confidence) or None per question."""

    def __init__(self, answers=(), raises=False):
        self.answers, self.raises, self.calls = list(answers), raises, []

    def __call__(self, state, questions):
        self.calls.append(questions)
        if self.raises:
            raise RuntimeError("jev is down")
        out = {}
        for i, q in enumerate(sorted(questions, key=lambda k: int(k[1:]))):
            a = self.answers[i] if i < len(self.answers) else None
            if a is not None:
                left, top, right, bottom, conf = a
                out[q] = {"box": {"top": top, "bottom": bottom, "left": left, "right": right}, "confidence": conf}
        return {"answers": out}


def region_colours(variables) -> dict[int, tuple[int, int, int]]:
    """n -> rgb, read from the `regions` lines of the prompt (that is all a fake llm can see of the picture)."""
    out = {}
    for line in variables["regions"].splitlines():
        m = re.match(r"(\d+) \| .*? #([0-9a-f]{6}) \|", line)
        out[int(m.group(1))] = tuple(bytes.fromhex(m.group(2)))
    return out


def hue(rgb) -> str:
    r, g, b = rgb
    if r > 150 and g < 120 and b < 120:
        return "red"
    if b > 150 and r < 120:
        return "blue"
    if g > 140 and r < 120 and b < 120:
        return "green"
    return "other"


def by_colour(rules: dict[str, str], second: dict[str, str] | None = None):
    """A fake llm answer that looks at the colours: `rules` maps red/blue/green/other to a part id (or background).
    In a second-look call (`review` filled) only the reviewed regions are answered, from `second`."""
    def answer(name, variables):
        cols = region_colours(variables)
        rule = rules
        if variables["review"]:
            wanted = {int(n) for n in re.findall(r"region (\d+) \(", variables["review"])}
            cols = {n: c for n, c in cols.items() if n in wanted}
            rule = {**rules, **(second or {})}
        return {"regions": [{"n": n, "part": rule[hue(c)]} for n, c in sorted(cols.items())]}
    return answer


def frac(box, size):
    """A part's box in picture px as (left, top, right, bottom) fractions of the crop around SUBJECT_BOX."""
    cx0, cy0, cx1, cy1 = sg.crop_box(SUBJECT_BOX, size)
    return ((box[0] - cx0) / (cx1 - cx0), (box[1] - cy0) / (cy1 - cy0), (box[2] - cx0) / (cx1 - cx0),
            (box[3] - cy0) / (cy1 - cy0))


# ---- A. the region splitter ----------------------------------------------------------------------------------------
def test_components_are_four_connected_and_numbered_in_reading_order():
    q = np.array([[1, 2, 2],
                  [2, 1, 1]])
    ids = sg.components(q)
    assert ids.tolist() == [[0, 1, 1],
                            [2, 3, 3]]                      # the two 1s and the two 2s touch only diagonally


def test_components_join_across_rows():
    q = np.array([[5, 5, 7],
                  [5, 7, 7],
                  [5, 5, 5]])
    ids = sg.components(q)
    assert ids.tolist() == [[0, 0, 1], [0, 1, 1], [0, 0, 0]]


def test_one_region_per_flat_colour_and_the_largest_is_zero():
    rgb = canvas(60, 60)
    fill(rgb, 5, 5, 25, 25, RED)
    fill(rgb, 35, 5, 55, 25, BLUE)
    fill(rgb, 10, 35, 50, 55, GREEN)
    rmap = sg.split_regions(rgb, smooth=0)
    assert rmap.max() + 1 == 4
    assert rmap[0, 0] == 0                                  # the white ground is the largest
    ids = {int(rmap[15, 15]), int(rmap[15, 45]), int(rmap[45, 30])}
    assert len(ids) == 3 and 0 not in ids
    for (x0, y0, x1, y1), want in (((5, 5, 25, 25), rmap[15, 15]), ((35, 5, 55, 25), rmap[15, 45]),
                                   ((10, 35, 50, 55), rmap[45, 30])):
        assert (rmap[y0:y1, x0:x1] == want).all()


def test_specks_merge_into_the_region_around_them_unless_speck_is_1():
    rgb = canvas(60, 60)
    fill(rgb, 10, 10, 50, 50, RED)
    for x, y in ((15, 15), (30, 40), (44, 20)):
        fill(rgb, x, y, x + 2, y + 2, (20, 20, 20))          # 4 px dots, far under speck=36
    merged = sg.split_regions(rgb, smooth=0)
    assert merged.max() + 1 == 2
    assert merged[16, 16] == merged[30, 30]
    kept = sg.split_regions(rgb, smooth=0, speck=1)
    assert kept.max() + 1 == 5
    assert kept[16, 16] != kept[30, 30]


def test_blend_sliver_joins_a_side_but_a_dark_line_stays():
    a, b = (200, 60, 60), (60, 60, 200)
    mix = tuple((np.array(a) + np.array(b)) // 2)
    rgb = canvas(40, 40, a)
    fill(rgb, 20, 0, 40, 40, b)
    fill(rgb, 19, 0, 21, 40, mix)                           # 2 px anti-aliasing strip between the two flats
    assert sg.split_regions(rgb, smooth=0).max() + 1 == 2

    line = canvas(40, 40, a)
    fill(line, 18, 0, 22, 40, (20, 20, 20))                 # 4 px dark line with the same colour on both sides
    rmap = sg.split_regions(line, smooth=0)
    assert rmap.max() + 1 == 3
    assert rmap[20, 20] not in (rmap[20, 5], rmap[20, 35])
    assert (rmap[:, 18:22] == rmap[20, 20]).all()


def test_split_regions_and_regions_of_are_deterministic():
    rng = np.random.default_rng(0)
    rgb = canvas(80, 80)
    fill(rgb, 10, 10, 50, 40, RED)
    fill(rgb, 40, 30, 75, 75, BLUE)
    noisy = np.clip(rgb.astype(np.int16) + rng.normal(0, 6, rgb.shape), 0, 255).astype(np.uint8)
    assert np.array_equal(sg.split_regions(noisy), sg.split_regions(noisy))
    n1, r1, f1, rad1 = sg.regions_of(noisy)
    n2, r2, f2, rad2 = sg.regions_of(noisy)
    assert np.array_equal(n1, n2) and r1 == r2 and f1 == f2 and rad1 == rad2


def test_a_field_of_dots_becomes_one_region_with_texture_on():
    rgb = canvas(220, 220)
    fill(rgb, 170, 10, 210, 50, RED)                        # a flat rectangle beside the field
    dots = []
    for y in range(40, 190, 12):
        for x in range(10, 160, 12):
            fill(rgb, x, y, x + 6, y + 6, (20, 20, 20))
            dots.append((x + 3, y + 3))
    off = sg.split_regions(rgb, smooth=0, speck=9, texture=0)
    on = sg.split_regions(rgb, smooth=0, speck=9, texture=6)
    assert off.max() + 1 > 100
    assert on.max() + 1 < 10
    assert len({int(on[y, x]) for x, y in dots}) == 1
    field = int(on[dots[0][1], dots[0][0]])
    assert field != int(on[30, 190]) and field != int(on[5, 5])       # not the flat rectangle, not the ground
    assert len(np.unique(on[10:50, 170:210])) == 1                    # the rectangle keeps its own single id


def test_number_regions_folds_small_regions_and_describes_the_rest():
    rgb = canvas(80, 100)
    fill(rgb, 10, 10, 60, 60, RED)
    fill(rgb, 65, 20, 95, 70, BLUE)
    fill(rgb, 30, 65, 35, 70, GREEN)                        # 25 px: under smallest
    rmap = sg.split_regions(rgb, smooth=0, speck=1)
    assert rmap.max() + 1 == 4
    nmap, regions, folded = sg.number_regions(rmap, rgb, smallest=88)
    assert nmap.min() >= 1 and nmap.max() == len(regions) == 3
    assert folded == pytest.approx(25 / (80 * 100))
    areas = [r["area"] for r in regions]
    assert areas == sorted(areas, reverse=True)
    assert [r["n"] for r in regions] == [1, 2, 3]
    by_n = {r["n"]: r for r in regions}
    assert sum(areas) == 80 * 100 and sum(r["share"] for r in regions) == pytest.approx(1.0)
    for r in regions:
        assert {"n", "area", "share", "rgb", "box", "centre", "pole", "touches"} <= set(r)
        assert nmap[r["pole"][1], r["pole"][0]] == r["n"]
        x0, y0, x1, y1 = r["box"]
        assert x0 <= r["centre"][0] < x1 and y0 <= r["centre"][1] < y1
        for t in r["touches"]:
            assert r["n"] in by_n[t]["touches"]
    assert by_n[2]["rgb"] == list(RED)                      # the green square was folded into the red one around it


def test_inner_distance_is_zero_on_the_border_and_largest_in_the_middle():
    d = sg.inner_distance(np.zeros((9, 9), dtype=np.int32))
    assert (d[0] == 0).all() and (d[-1] == 0).all() and (d[:, 0] == 0).all() and (d[:, -1] == 0).all()
    assert d[4, 4] == d.max() == 4


# ---- B. the sheet --------------------------------------------------------------------------------------------------
def test_draw_sheets_on_a_simple_picture():
    rgb = canvas(100, 120)
    fill(rgb, 10, 10, 50, 60, RED)
    fill(rgb, 70, 30, 110, 90, BLUE)
    nmap, regions, _, _ = sg.regions_of(rgb, scale=1)
    sheets = sg.draw_sheets(rgb, nmap, regions)
    assert sheets["grid"] == 1 and len(sheets["pictures"]) == 1
    assert {t["n"] for t in sheets["tags"]} == {r["n"] for r in regions}
    for t in sheets["tags"]:
        x, y = t["at"]
        assert nmap[y, x] == t["n"] and t["sheet"] == 0
    for pic in sheets["pictures"]:
        assert max(pic.size) <= sg.SHEET_SIDE
    assert sg.contact_sheet(sheets["pictures"], 1) is sheets["pictures"][0]


def test_draw_sheets_cuts_a_crowded_picture_into_tiles():
    cells, side = 30, 4
    yy, xx = np.mgrid[0:cells * side, 0:cells * side]
    nmap = ((yy // side) * cells + xx // side + 1).astype(np.int32)
    palette = np.random.default_rng(1).integers(0, 256, (cells * cells + 1, 3)).astype(np.uint8)
    rgb = palette[nmap]
    regions = sg.describe_regions(nmap, rgb)
    sheets = sg.draw_sheets(rgb, nmap, regions)
    assert sheets["grid"] > 1
    assert len(sheets["pictures"]) == sheets["grid"] ** 2
    assert {t["n"] for t in sheets["tags"]} == {r["n"] for r in regions}
    for t in sheets["tags"]:
        x, y = t["at"]
        assert nmap[y, x] == t["n"]
    one = sg.contact_sheet(sheets["pictures"], sheets["grid"])
    assert isinstance(one, Image.Image) and one.width >= sheets["pictures"][0].width


def test_tile_name():
    assert sg.tile_name(1, 0) == "the whole crop"
    assert sg.tile_name(2, 3) == "the bottom-right quarter"
    assert "row 2, column 3" in sg.tile_name(3, 5)


# ---- C. find_subjects ----------------------------------------------------------------------------------------------
def subjects_answer(hero_box=(0.1, 0.1, 0.6, 0.9)):
    """What Claude returns: short names and describing phrases, no ids (the module makes those from the names)."""
    return {"subjects": [
        {"name": "the hero person", "describe": "the tall hero in a red coat", "kind": "character",
         "box": dict(zip(("x0", "y0", "x1", "y1"), hero_box)),
         "parts": [{"name": "Body part", "describe": "the red coat", "kind": "torso", "thin": False},
                   {"name": "head", "describe": "the round blue head", "kind": "head", "thin": True}]},
        {"name": "Wall", "describe": "the plain white wall", "kind": "background",
         "box": {"x0": 0, "y0": 0, "x1": 1, "y1": 1},
         "parts": [{"name": "Plaster", "describe": "the white plaster", "kind": "surface", "thin": False}]}]}


@pytest.fixture
def picture(tmp_path):
    p = tmp_path / "clean.png"
    Image.fromarray(canvas(100, 200)).save(p)
    return p


def test_find_subjects_takes_jevs_box_when_it_is_sure_and_overlaps(picture):
    llm, ask = FakeLLM(subjects_answer()), FakeAsk([(0.12, 0.1, 0.58, 0.88, 0.9)])
    out = sg.find_subjects(picture, llm=llm, model="m", ask=ask)
    assert [s["id"] for s in out] == ["hero-person", "wall"]
    hero, wall = out
    assert set(hero) == {"id", "name", "describe", "kind", "ref", "box", "confidence", "parts"}
    assert hero["ref"] is None and hero["box"] == [24, 10, 116, 88] and hero["confidence"] == 0.9
    assert [p["id"] for p in hero["parts"]] == ["body-part", "head"]
    assert all(isinstance(p["thin"], bool) for p in hero["parts"]) and hero["parts"][1]["thin"] is True
    assert wall["box"] == [0, 0, 200, 100]                  # the background keeps Claude's box, and was not asked about
    assert len(ask.calls) == 1 and list(ask.calls[0]) == ["q0"]
    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert call["name"] == "studio_trace_subjects" and call["schema"] and call["validate"] and len(call["images"]) == 1


def test_names_are_short_labels_and_the_phrase_goes_to_jev(picture):
    llm, ask = FakeLLM(subjects_answer()), FakeAsk([(0.12, 0.1, 0.58, 0.88, 0.9)])
    hero, wall = sg.find_subjects(picture, llm=llm, model="m", ask=ask)
    assert hero["name"] == "Hero person" and hero["describe"] == "the tall hero in a red coat"   # article dropped, capital
    assert [(p["name"], p["describe"]) for p in hero["parts"]] == [("Body part", "the red coat"),
                                                                 ("Head", "the round blue head")]
    assert set(hero["parts"][0]) == {"id", "name", "describe", "kind", "thin"}
    asked = ask.calls[0]["q0"]["instructions"]
    assert "the tall hero in a red coat" in asked and "Hero person" not in asked   # Jev finds the phrase, not the label
    assert "id" not in sg.SUBJECTS_SCHEMA["properties"]["subjects"]["items"]["properties"]


def test_ids_come_from_the_names_and_never_collide(picture):
    data = subjects_answer()
    twin = json.loads(json.dumps(data["subjects"][0]))
    twin["parts"] = [{"name": "Background", "describe": "the grey card", "kind": "surface", "thin": False},
                     {"name": "Strap", "describe": "the left strap", "kind": "accessory", "thin": True},
                     {"name": "Strap", "describe": "the right strap", "kind": "accessory", "thin": True}]
    data["subjects"].append(twin)
    out = sg.find_subjects(picture, llm=FakeLLM(data), model="m", ask=FakeAsk())
    assert [s["id"] for s in out] == ["hero-person", "wall", "hero-person-2"]
    # `background` is an answer of its own in the labelling step, so a part may not take it as its id
    assert [p["id"] for p in out[2]["parts"]] == ["background-2", "strap", "strap-2"]


def test_a_photo_is_classified_and_gets_no_parts(picture):
    assert "photo" in SUBJECT_KINDS
    data = subjects_answer()
    data["subjects"].append({"name": "Video inset", "describe": "the rounded video frame of a man talking",
                             "kind": "photo", "box": {"x0": 0.6, "y0": 0.5, "x1": 0.95, "y1": 0.95},
                             "parts": [{"name": "Face", "describe": "the face", "kind": "skin", "thin": False}]})
    sg.check_subjects(data)
    ask = FakeAsk([(0.12, 0.1, 0.58, 0.88, 0.9), (0.6, 0.5, 0.95, 0.95, 0.8)])
    out = sg.find_subjects(picture, llm=FakeLLM(data), model="m", ask=ask)
    photo = out[2]
    assert photo["id"] == "video-inset" and photo["kind"] == "photo" and photo["parts"] == []
    assert photo["box"] == [120, 50, 190, 95] and photo["confidence"] == 0.8      # it is boxed like any subject
    data["subjects"][2]["parts"] = []                                             # and Claude may give none at all
    sg.check_subjects(data)
    with pytest.raises(ValueError, match="a subject needs parts"):                # label_parts is not for photos
        sg.label_parts(picture, photo, picture.parent / "o", llm=FakeLLM(), model="m", ask=FakeAsk())


def test_find_subjects_falls_back_to_claudes_box(picture):
    claude = [20, 10, 120, 90]
    unsure = sg.find_subjects(picture, llm=FakeLLM(subjects_answer()), model="m",
                              ask=FakeAsk([(0.12, 0.1, 0.58, 0.88, 0.3)]))
    assert unsure[0]["box"] == claude and unsure[0]["confidence"] < 0.5
    elsewhere = sg.find_subjects(picture, llm=FakeLLM(subjects_answer()), model="m",
                                 ask=FakeAsk([(0.7, 0.1, 0.95, 0.9, 0.9)]))
    assert elsewhere[0]["box"] == claude and elsewhere[0]["confidence"] < 0.5
    down = sg.find_subjects(picture, llm=FakeLLM(subjects_answer()), model="m", ask=FakeAsk(raises=True))
    assert [s["box"] for s in down] == [claude, [0, 0, 200, 100]] and down[0]["confidence"] < 0.5


def test_check_subjects_rejects_bad_answers_and_accepts_a_good_one():
    sg.check_subjects(subjects_answer())

    def broken(change, match=None):
        data = subjects_answer()
        change(data["subjects"])
        with pytest.raises(ValueError, match=match):
            sg.check_subjects(data)

    broken(lambda s: s[0].update(kind="monster"))
    broken(lambda s: s[0].update(box={"x0": 0.6, "y0": 0.1, "x1": 0.6, "y1": 0.9}))
    broken(lambda s: s[0].update(parts=[]), "at least one part")
    broken(lambda s: s[0]["parts"][0].update(kind="tentacle"))
    # the long phrase belongs in `describe`: a name is what the creator reads on a card
    broken(lambda s: s[0].update(name="the bearded man in a cream cap and glasses"), "short label")
    broken(lambda s: s[0]["parts"][0].update(name="the black halftone outline shadow"), "short label")
    broken(lambda s: s[0].update(name="  "), "needs a name")
    broken(lambda s: s[0].update(describe=""), "`describe` is empty")
    broken(lambda s: s[0]["parts"][1].update(describe=" "), "`describe` is empty")
    with pytest.raises(ValueError):
        sg.check_subjects({"subjects": []})


def placeholders(prompt: str) -> set[str]:
    return set(re.findall(r"\{\{(\w+)\}\}", (ROOT / "prompts" / f"{prompt}.md").read_text(encoding="utf-8")))


def test_prompt_variables_match_what_the_module_passes(picture, tmp_path):
    llm = FakeLLM(subjects_answer())
    sg.find_subjects(picture, llm=llm, model="m", ask=FakeAsk())
    assert set(llm.calls[0]["variables"]) == placeholders("studio_trace_subjects")

    labels_llm, _ = run_labels(tmp_path)
    assert set(labels_llm.calls[0]["variables"]) == placeholders("studio_trace_labels")


# ---- D. label_parts ------------------------------------------------------------------------------------------------
BODY_BOX, HEAD_BOX, SQUARE = (20, 60, 100, 130), (50, 10, 100, 50), (150, 100, 165, 115)
SUBJECT_BOX = [10, 5, 175, 135]


def two_part_picture(tmp_path, *, square=False):
    rgb = canvas(140, 200)
    fill(rgb, *BODY_BOX, RED)
    fill(rgb, *HEAD_BOX, BLUE)
    if square:
        fill(rgb, *SQUARE, GREEN)
    p = tmp_path / "clean.png"
    Image.fromarray(rgb).save(p)
    return p


def subject():
    """The body carries find_subjects' `describe`; the head does not, like a subject read from an older subjects.json."""
    return {"id": "hero", "name": "Hero", "describe": "the hero in red and blue", "kind": "character",
            "box": list(SUBJECT_BOX),
            "parts": [{"id": "body", "name": "Body", "describe": "the red body block", "kind": "torso"},
                      {"id": "head", "name": "Head", "kind": "head"}]}


def hints_for(conf_body=0.9, conf_head=0.9):
    size = (200, 140)
    return [(*frac(BODY_BOX, size), conf_body), (*frac(HEAD_BOX, size), conf_head)]


def run_labels(tmp_path, *answers, square=False, ask=None, scale=2):
    clean = two_part_picture(tmp_path, square=square)
    llm = FakeLLM(*(answers or (by_colour({"red": "body", "blue": "head", "green": "other-subject",
                                           "other": "background"}),)))
    out = sg.label_parts(clean, subject(), tmp_path / "out", llm=llm, model="m", ask=ask or FakeAsk(), scale=scale)
    return llm, out


def loaded(path) -> Image.Image:
    with Image.open(path) as im:                         # closed at once: no file is left open behind the test
        return im.copy()


def at(out, x, y, key="labels"):
    arr = np.asarray(loaded(out[key]))
    ox, oy = out["origin"]
    return int(arr[round((y - oy) * out["scale"]), round((x - ox) * out["scale"])])


def test_label_parts_happy_path(tmp_path):
    llm, out = run_labels(tmp_path, ask=FakeAsk(hints_for()))
    d = tmp_path / "out"
    for name in ("crop.png", "labels.png", "figure.png", "sheet.png", "labels.json"):
        assert (d / name).exists()
    x0, y0, x1, y1 = sg.crop_box(SUBJECT_BOX, (200, 140))
    crop, labels, figure = (loaded(out[k]) for k in ("crop", "labels", "figure"))
    assert crop.size == ((x1 - x0) * 2, (y1 - y0) * 2)
    assert labels.mode == "L" and labels.size == crop.size
    arr = np.asarray(labels)
    assert set(np.unique(arr).tolist()) <= {0, 1, 2}
    assert at(out, 60, 100) == 1 and at(out, 75, 30) == 2 and at(out, 140, 20) == 0
    assert np.array_equal(np.asarray(figure) == 255, arr > 0)
    assert out["origin"] == [x0, y0] and out["scale"] == 2
    assert [p["id"] for p in out["parts"]] == ["body", "head"]
    assert 0 <= out["unlabelled"] <= 1
    assert all(isinstance(out[k], Path) for k in ("crop", "labels", "figure"))
    saved = json.loads((d / "labels.json").read_text(encoding="utf-8"))
    assert saved == {k: v for k, v in json.loads(json.dumps({**out, "crop": 0, "labels": 0, "figure": 0})).items()
                     if k not in ("crop", "labels", "figure")}
    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert call["name"] == "studio_trace_labels"
    assert call["images"][0].name == "crop.png" and len(call["images"]) == 2
    assert call["images"][1] == d / "sheet.png"
    assert out["calls"] == {"claude": 1, "jev": 1} and out["flagged"] == [] and out["changed"] == 0


def test_label_parts_other_subject_is_not_part_of_the_figure(tmp_path):
    _, out = run_labels(tmp_path, square=True)
    assert at(out, 157, 107) == 0
    assert at(out, 157, 107, key="figure") == 0
    assert at(out, 60, 100, key="figure") == 255
    # other.png keeps where the something-else was: complete.py reads it to find what stood in front
    seen = {**out, "other": tmp_path / "out" / "other.png"}
    assert at(seen, 157, 107, key="other") == 255 and at(seen, 60, 100, key="other") == 0 and at(seen, 140, 20, key="other") == 0


def square_n(llm):
    return next(n for n, c in region_colours(llm.calls[0]["variables"]).items() if hue(c) == "green")


def reask(tmp_path, second):
    rules = {"red": "body", "blue": "head", "green": "head", "other": "background"}
    return run_labels(tmp_path, by_colour(rules), by_colour(rules, second), square=True, ask=FakeAsk(hints_for()))


def test_an_impossible_answer_is_asked_again_and_can_change(tmp_path):
    llm, out = reask(tmp_path, {"green": "background"})
    n = square_n(llm)
    assert len(llm.calls) == 2 and llm.calls[0]["variables"]["review"] == ""
    review = llm.calls[1]["variables"]["review"]
    assert review and re.findall(r"region (\d+) \(", review) == [str(n)]
    assert at(out, 157, 107) == 0
    assert out["flagged"] == [n] and out["changed"] == 1 and out["calls"]["claude"] == 2
    assert out["answers"][str(n)] == "background"


def test_an_impossible_answer_repeated_keeps_its_label(tmp_path):
    llm, out = reask(tmp_path, {})
    assert len(llm.calls) == 2
    assert at(out, 157, 107) == 2
    assert out["flagged"] == [square_n(llm)] and out["changed"] == 0 and out["calls"]["claude"] == 2


def test_label_parts_describes_parts_by_their_phrase(tmp_path):
    ask = FakeAsk(hints_for())
    llm, out = run_labels(tmp_path, ask=ask)
    asked = [ask.calls[0][q]["instructions"] for q in ("q0", "q1")]
    assert "the red body block" in asked[0] and "Head" in asked[1]              # no phrase: the name stands in
    variables = llm.calls[0]["variables"]
    assert variables["subject_name"] == "the hero in red and blue"
    assert "`body`: the red body block" in variables["parts"] and "`head`: Head" in variables["parts"]
    assert [(p["id"], p["name"], p["describe"]) for p in out["parts"]] == [("body", "Body", "the red body block"),
                                                                          ("head", "Head", "Head")]


# ---- bad answers ---------------------------------------------------------------------------------------------------
def test_check_labels_validator():
    check = sg.check_labels([1, 2, 3], ["a", "b"])
    check({"regions": [{"n": 1, "part": "a"}, {"n": 2, "part": "background"}, {"n": 3, "part": "other-subject"},
                       {"n": 99, "part": "nonsense"}]})                 # 99 was not asked about: ignored
    with pytest.raises(ValueError, match="`zzz`"):
        check({"regions": [{"n": 1, "part": "zzz"}, {"n": 2, "part": "a"}, {"n": 3, "part": "b"}]})
    with pytest.raises(ValueError, match="region 3"):
        check({"regions": [{"n": 1, "part": "a"}, {"n": 2, "part": "b"}]})
    with pytest.raises(ValueError, match="region 2 is answered twice"):
        check({"regions": [{"n": 1, "part": "a"}, {"n": 2, "part": "a"}, {"n": 2, "part": "b"}, {"n": 3, "part": "b"}]})


def test_label_parts_rejects_an_answer_that_skips_a_region(tmp_path):
    full = by_colour({"red": "body", "blue": "head", "green": "other-subject", "other": "background"})

    def short(name, variables):
        return {"regions": full(name, variables)["regions"][:-1]}

    with pytest.raises(ValueError, match="no answer for region"):
        run_labels(tmp_path, short)


def test_label_parts_needs_parts(tmp_path):
    clean = two_part_picture(tmp_path)
    with pytest.raises(ValueError):
        sg.label_parts(clean, {**subject(), "parts": []}, tmp_path / "o", llm=FakeLLM(), model="m", ask=FakeAsk())


# ---- impossible() and smooth_labels --------------------------------------------------------------------------------
PARTS = [{"id": "head"}, {"id": "body"}]
SIZE = (200, 200)
HINT = {"head": {"box": [0.1, 0.1, 0.3, 0.3], "confidence": 0.9}}


def region(n, area, centre):
    return {"n": n, "area": area, "centre": centre}


def test_impossible_flags_a_far_region():
    regions = [region(1, 1000, (40, 40)), region(2, 100, (180, 180))]
    flags = sg.impossible(regions, {1: "head", 2: "head"}, PARTS, HINT, SIZE)
    assert [f["n"] for f in flags] == [2] and flags[0]["part"] == "head" and flags[0]["hint"] == HINT["head"]["box"]


def test_impossible_lets_a_second_piece_through():
    regions = [region(1, 1000, (40, 40)), region(2, int(sg.SECOND_PIECE * 1000), (180, 180))]
    assert sg.impossible(regions, {1: "head", 2: "head"}, PARTS, HINT, SIZE) == []


def test_impossible_flags_everything_when_nothing_is_near():
    regions = [region(1, 1000, (150, 150)), region(2, 1000, (180, 180))]
    assert [f["n"] for f in sg.impossible(regions, {1: "head", 2: "head"}, PARTS, HINT, SIZE)] == [1, 2]


def test_impossible_ignores_unsure_hints_and_background():
    regions = [region(1, 1000, (40, 40)), region(2, 100, (180, 180))]
    unsure = {"head": {"box": HINT["head"]["box"], "confidence": sg.JEV_SURE - 0.01}}
    assert sg.impossible(regions, {1: "head", 2: "head"}, PARTS, unsure, SIZE) == []
    assert sg.impossible(regions, {1: "head", 2: "background"}, PARTS, HINT, SIZE) == []
    assert sg.impossible(regions, {1: "head", 2: "other-subject"}, PARTS, HINT, SIZE) == []


def test_smooth_labels_removes_a_thin_line_unless_its_label_is_thin():
    labels = np.ones((20, 20), dtype=np.uint8)
    labels[:, 10] = 2
    assert (sg.smooth_labels(labels, set(), 1) == 1).all()
    assert np.array_equal(sg.smooth_labels(labels, {2}, 1), labels)


# ---- crop_box and colour_name --------------------------------------------------------------------------------------
def test_crop_box_adds_a_margin_and_stays_inside_the_picture():
    assert sg.crop_box((10, 10, 110, 110), (200, 200)) == (4, 4, 116, 116)
    assert sg.crop_box((0, 0, 200, 200), (200, 200)) == (0, 0, 200, 200)
    x0, y0, x1, y1 = sg.crop_box((190, 190, 199, 199), (200, 200))
    assert 0 <= x0 < x1 <= 200 and 0 <= y0 < y1 <= 200


def test_colour_name_on_obvious_colours():
    assert sg.colour_name((0, 0, 0)) == "black"
    assert sg.colour_name((255, 255, 255)) == "white"
    dark_green = sg.colour_name((55, 76, 58))
    assert "green" in dark_green and "grey" not in dark_green
    assert sg.colour_name((220, 30, 30)) == "red"
