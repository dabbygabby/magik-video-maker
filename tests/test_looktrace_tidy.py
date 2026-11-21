"""looktrace.tidy: bases that run under the parts above, sides, gradients, halftone, paper, and the presenter fixture."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from reelgen.looktrace import svgpath as sp
from reelgen.looktrace import tidy

FIXTURE = Path(__file__).parent / "fixtures" / "looktrace" / "presenter"
PAPER = (236, 234, 230)
SKIN = (232, 186, 146)


# ------------------------------------------------------------------ helpers
class Subject:
    """A small drawn subject: every primitive goes into the picture and into the label map with the same call."""

    def __init__(self, w: int = 320, h: int = 320, paper=PAPER) -> None:
        self.img = Image.new("RGB", (w, h), paper)
        self.lab = Image.new("L", (w, h), 0)
        self.parts: list[dict] = []

    def part(self, pid: str, kind: str, thin: bool = False) -> int:
        self.parts.append({"id": pid, "name": pid, "kind": kind, "thin": thin})
        return len(self.parts)

    def rect(self, label: int, box, colour) -> None:
        ImageDraw.Draw(self.img).rectangle(box, fill=colour)
        ImageDraw.Draw(self.lab).rectangle(box, fill=label)

    def oval(self, label: int, box, colour) -> None:
        ImageDraw.Draw(self.img).ellipse(box, fill=colour)
        ImageDraw.Draw(self.lab).ellipse(box, fill=label)

    def save(self, tmp: Path, figure: np.ndarray | None = None) -> tuple[Path, Path, Path]:
        tmp.mkdir(parents=True, exist_ok=True)
        self.img.save(tmp / "crop.png")
        self.lab.save(tmp / "labels.png")
        fig = np.asarray(self.lab) > 0 if figure is None else figure
        Image.fromarray((fig * 255).astype(np.uint8)).save(tmp / "figure.png")
        return tmp / "crop.png", tmp / "labels.png", tmp / "figure.png"

    def model(self, tmp: Path, **kw) -> dict:
        return tidy.build_model(*self.save(tmp), self.parts, **kw)


def shapes_of(model: dict, pid: str, role: str | None = None) -> list[dict]:
    return [s for s in model["shapes"] if s["part"] == pid and (role is None or s["role"] == role)]


def mask_of(model: dict, shapes: list[dict]) -> np.ndarray:
    w, h = model["viewBox"][2:]
    out = np.zeros((h, w), dtype=bool)
    for s in shapes:
        out |= sp.raster({"d": s["d"]}, (w, h))
    return out


def lightness(hex_colour: str) -> float:
    return sum(sp.hex_rgb(hex_colour)) / 3


def body_and_head() -> Subject:
    s = Subject()
    body = s.part("body", "torso")
    patch = s.part("patch", "accessory")
    head = s.part("head", "head")
    s.rect(body, (60, 120, 260, 300), (58, 88, 66))
    s.oval(patch, (140, 210, 180, 250), (214, 120, 90))
    s.oval(head, (100, 30, 220, 170), SKIN)
    return s


# ------------------------------------------------------------------ the model's shape
def test_model_follows_the_contract(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    assert set(m) == {"viewBox", "paper", "parts", "shapes", "gradients", "dots", "stats"}
    assert m["viewBox"] == [0, 0, 320, 320]
    assert [(p["id"], p["kind"], p["z"]) for p in m["parts"]] == [("body", "torso", 0), ("patch", "accessory", 1), ("head", "head", 2)]
    for s in m["shapes"]:
        assert set(s) == {"part", "role", "side", "d", "fill", "area"}
        assert s["role"] in ("base", "tone", "feature") and s["side"] in (None, "l", "r")
        assert s["fill"].startswith("#") or s["fill"].startswith("url(#")
        assert s["area"] > 0 and sp.parse_d(s["d"])
    assert m["stats"]["paths"] == len(m["shapes"])
    assert m["stats"]["points"] == sum(sp.points({"d": s["d"]}) for s in m["shapes"])
    assert json.loads(json.dumps(m)) == m                      # plain data: it is saved as model.json


def test_shapes_come_in_drawing_order_base_first(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    order = [s["part"] for s in m["shapes"]]
    assert order == sorted(order, key=["body", "patch", "head"].index)
    for pid in ("body", "patch", "head"):
        assert shapes_of(m, pid)[0]["role"] == "base"


def test_flat_parts_keep_their_colours(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    for pid, colour in (("body", (58, 88, 66)), ("head", SKIN)):
        got = sp.hex_rgb(shapes_of(m, pid, "base")[0]["fill"])
        assert max(abs(a - b) for a, b in zip(got, colour)) <= 3


# ------------------------------------------------------------------ completion: a base runs under what covers it
def test_lower_base_runs_under_the_part_above(tmp_path: Path) -> None:
    s = body_and_head()
    m = s.model(tmp_path)
    lab = np.asarray(s.lab)
    base = mask_of(m, shapes_of(m, "body", "base"))
    under_head = base & (lab == 3)
    assert under_head.sum() >= 150                             # a margin of the body hides under the head
    assert base[165, 160]                                      # 5 px inside the head's lower edge
    assert not base[60, 160]                                   # but it does not fill the whole head
    assert (base & (lab == 1)).sum() >= 0.98 * (lab == 1).sum()


def test_enclosed_part_leaves_no_hole_in_its_carrier(tmp_path: Path) -> None:
    s = body_and_head()
    m = s.model(tmp_path)
    base = mask_of(m, shapes_of(m, "body", "base"))
    patch = np.asarray(s.lab) == 2
    assert (base & patch).sum() >= 0.97 * patch.sum()          # the patch can be moved or deleted: the body is whole


def test_bases_cover_the_figure(tmp_path: Path) -> None:
    s = body_and_head()
    m = s.model(tmp_path)
    covered = mask_of(m, [x for x in m["shapes"] if x["role"] == "base"])
    fig = np.asarray(s.lab) > 0
    assert (covered & fig).sum() >= 0.985 * fig.sum()


def test_unlabelled_figure_pixels_go_to_a_neighbour(tmp_path: Path) -> None:
    s = Subject()
    body = s.part("body", "torso")
    s.rect(body, (60, 60, 260, 260), (58, 88, 66))
    ImageDraw.Draw(s.lab).rectangle((150, 60, 170, 260), fill=0)          # a strip the labeller missed
    fig = np.zeros((320, 320), dtype=bool)
    fig[60:261, 60:261] = True
    m = tidy.build_model(*s.save(tmp_path, fig), s.parts)
    base = mask_of(m, shapes_of(m, "body", "base"))
    assert base[160, 160] and (base & fig).sum() >= 0.98 * fig.sum()


def test_part_without_pixels_has_no_shapes_but_keeps_its_group(tmp_path: Path) -> None:
    s = body_and_head()
    s.part("ghost", "prop")
    m = s.model(tmp_path)
    assert shapes_of(m, "ghost") == [] and m["parts"][-1]["id"] == "ghost"
    assert '<g id="part-ghost"></g>' in tidy.compose_svg(m)


# ------------------------------------------------------------------ sides
def face_with_eyes(two: bool = True) -> Subject:
    s = Subject()
    face = s.part("face", "skin")
    eyes = s.part("eyes", "eyes", thin=True)
    s.oval(face, (50, 40, 270, 290), SKIN)
    for cx in ((120, 200) if two else (160,)):
        s.oval(eyes, (cx - 22, 138, cx + 22, 162), (248, 246, 240))
        s.oval(eyes, (cx - 8, 142, cx + 8, 158), (40, 34, 30))
    return s


def test_a_pair_of_eyes_gets_sides(tmp_path: Path) -> None:
    m = face_with_eyes().model(tmp_path)
    eyes = shapes_of(m, "eyes")
    assert {s["side"] for s in eyes} == {"l", "r"}
    left = [s for s in eyes if s["side"] == "l"]
    right = [s for s in eyes if s["side"] == "r"]
    assert left[0]["role"] == "base" and right[0]["role"] == "base"
    assert sp.measure({"d": left[0]["d"]})["centre"][0] < 160 < sp.measure({"d": right[0]["d"]})["centre"][0]
    assert all(s["side"] is None for s in shapes_of(m, "face"))
    svg = tidy.compose_svg(m)
    assert svg.index('<g id="part-eyes">') < svg.index('<g id="part-eyes-l">') < svg.index('<g id="part-eyes-r">')


def test_eye_keeps_its_pupil_as_a_feature(tmp_path: Path) -> None:
    m = face_with_eyes().model(tmp_path)
    left = [s for s in shapes_of(m, "eyes") if s["side"] == "l"]
    assert lightness(left[0]["fill"]) > 220                    # the base is the white of the eye
    dark = [s for s in left if s["role"] == "feature" and lightness(s["fill"]) < 90]
    assert dark and abs(sp.measure({"d": dark[0]["d"]})["centre"][0] - 120) < 3


def test_single_piece_of_a_paired_kind_has_no_side(tmp_path: Path) -> None:
    m = face_with_eyes(two=False).model(tmp_path)
    assert {s["side"] for s in shapes_of(m, "eyes")} == {None}
    assert 'id="part-eyes-l"' not in tidy.compose_svg(m)


def test_face_base_is_whole_under_the_eyes(tmp_path: Path) -> None:
    s = face_with_eyes()
    m = s.model(tmp_path)
    base = mask_of(m, shapes_of(m, "face", "base"))
    eyes = np.asarray(s.lab) == 2
    assert (base & eyes).sum() >= 0.97 * eyes.sum()


# ------------------------------------------------------------------ gradients
def ramp_subject() -> Subject:
    s = Subject()
    ramp = s.part("ramp", "clothing")
    flat = s.part("flat", "clothing")
    s.rect(ramp, (30, 40, 170, 280), (0, 0, 0))
    s.rect(flat, (190, 40, 300, 280), (70, 60, 110))
    a = np.asarray(s.img).copy()
    t = np.linspace(0, 1, 241)[:, None, None]
    a[40:281, 30:171] = (np.array([210, 130, 100]) * (1 - t) + np.array([130, 70, 50]) * t).astype(np.uint8)
    s.img = Image.fromarray(a)
    return s


def test_smooth_ramp_becomes_a_two_stop_gradient(tmp_path: Path) -> None:
    m = ramp_subject().model(tmp_path)
    assert list(m["gradients"]) == ["grad-ramp"]
    base = shapes_of(m, "ramp", "base")[0]
    assert base["fill"] == "url(#grad-ramp)"
    g = m["gradients"]["grad-ramp"]
    top, bottom = sorted([(g["y1"], g["stops"][0]), (g["y2"], g["stops"][1])])
    assert bottom[0] - top[0] > 200 and abs(g["x1"] - g["x2"]) < 20        # the ramp runs down the part
    assert lightness(top[1]) - lightness(bottom[1]) > 45
    assert len(shapes_of(m, "ramp")) == 1                      # no bands
    assert shapes_of(m, "flat", "base")[0]["fill"].startswith("#")
    svg = tidy.compose_svg(m)
    assert '<linearGradient id="grad-ramp" gradientUnits="userSpaceOnUse"' in svg and svg.count("<stop ") == 2


def test_dark_line_on_a_ramp_stays_a_shape(tmp_path: Path) -> None:
    s = ramp_subject()
    ImageDraw.Draw(s.img).rectangle((96, 60, 104, 260), fill=(60, 30, 22))
    m = s.model(tmp_path)
    tones = shapes_of(m, "ramp", "tone")
    assert shapes_of(m, "ramp", "base")[0]["fill"] == "url(#grad-ramp)" and len(tones) == 1
    box = sp.measure({"d": tones[0]["d"]})["bbox"]
    assert 92 <= box[0] <= 100 and 100 <= box[2] <= 108 and lightness(tones[0]["fill"]) < 60


# ------------------------------------------------------------------ halftone
def dotted_subject(period: int = 8, label_only_dots: bool = False) -> Subject:
    s = Subject()
    shade = s.part("shade", "shadow")
    disc = s.part("disc", "prop")
    band = (150, 40, 290, 280)
    if not label_only_dots:
        ImageDraw.Draw(s.lab).rectangle(band, fill=shade)
    for y in range(band[1] + 5, band[3], period):
        for x in range(band[0] + 3, band[2], period):
            box = (x - 2.5, y - 2.5, x + 2.5, y + 2.5)
            ImageDraw.Draw(s.img).ellipse(box, fill=(20, 18, 16))
            if label_only_dots:
                ImageDraw.Draw(s.lab).ellipse(box, fill=shade)
    s.oval(disc, (40, 60, 200, 260), (214, 120, 90))
    return s


@pytest.mark.parametrize("only_dots", [False, True])
def test_dot_grid_is_measured_and_drawn_as_a_pattern(tmp_path: Path, only_dots: bool) -> None:
    m = dotted_subject(8, only_dots).model(tmp_path)
    d = m["dots"]
    assert d is not None and abs(d["period"] - 8) < 0.4
    for got, true in ((d["x"], 153), (d["y"], 45)):            # a dot centre, whichever one, sits on the drawn grid
        off = (got - true) % 8
        assert min(off, 8 - off) < 1.2
    assert 1.5 < d["r_far"] <= d["r_near"] < 3.6 and lightness(d["fill"]) < 60
    base = shapes_of(m, "shade", "base")[0]
    assert base["fill"] == "url(#dots-far)"
    region = mask_of(m, [base])
    assert region[160, 250] and region[60, 280]                # the screen's region, gaps between dots included
    svg = tidy.compose_svg(m)
    assert '<pattern id="dots-far"' in svg and 'patternUnits="userSpaceOnUse"' in svg


def test_other_periods_are_found_too(tmp_path: Path) -> None:
    assert abs(dotted_subject(11).model(tmp_path)["dots"]["period"] - 11) < 0.5


def test_no_dots_no_pattern(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    assert m["dots"] is None and "<pattern" not in tidy.compose_svg(m)


def test_screen_runs_a_little_under_the_solid_part(tmp_path: Path) -> None:
    s = dotted_subject()
    m = s.model(tmp_path)
    region = mask_of(m, shapes_of(m, "shade", "base"))
    assert (region & (np.asarray(s.lab) == 2)).sum() > 100     # no paper seam between the dots and the disc


# ------------------------------------------------------------------ paper
def test_paper_defaults_to_the_dominant_colour_outside(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    assert max(abs(a - b) for a, b in zip(sp.hex_rgb(m["paper"]), PAPER)) <= 2


def test_paper_estimate_survives_a_soft_vignette(tmp_path: Path) -> None:
    s = body_and_head()
    a = np.asarray(s.img).astype(np.int16)
    shade = np.linspace(0, 28, 320)[:, None, None].astype(np.int16)        # the paper darkens down the picture
    out = np.where((np.asarray(s.lab) == 0)[..., None], a - shade, a).astype(np.uint8)
    s.img = Image.fromarray(out)
    got = sp.hex_rgb(s.model(tmp_path)["paper"])
    assert 215 <= got[0] <= 232                                # somewhere in the middle of the ramp, not its lightest end


def test_given_paper_is_kept(tmp_path: Path) -> None:
    assert body_and_head().model(tmp_path, paper="#123456")["paper"] == "#123456"


# ------------------------------------------------------------------ compose
def test_compose_groups_parts_back_to_front(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    svg = tidy.compose_svg(m)
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 320"')
    assert svg.index('id="part-body"') < svg.index('id="part-patch"') < svg.index('id="part-head"')
    assert f'<rect x="0" y="0" width="320" height="320" fill="{m["paper"]}"/>' in svg
    assert svg.count("<path ") == len(m["shapes"])
    assert len(sp.read_shapes(svg)) == len(m["shapes"])


def test_compose_only_and_without_paper(tmp_path: Path) -> None:
    m = body_and_head().model(tmp_path)
    svg = tidy.compose_svg(m, only=["head"], paper=False)
    assert 'id="part-head"' in svg and 'id="part-body"' not in svg and "<rect" not in svg
    assert svg.count("<path ") == len(shapes_of(m, "head"))


# ------------------------------------------------------------------ settings by kind, thin flag and size
def test_settings_follow_kind_thin_and_size() -> None:
    big, small = tidy._settings("skin", False, 250000), tidy._settings("skin", False, 4000)
    assert big["speck"] > small["speck"] and big["simplify"] > small["simplify"] and big["blur"] > small["blur"]
    assert tidy._settings("glasses", True, 20000)["simplify"] < tidy._settings("clothing", False, 20000)["simplify"]
    assert tidy._settings("glasses", True, 250000)["speck"] <= 5
    assert tidy._settings("accessory", False, 300)["tones"] == 1          # a speck of a part is one colour
    assert tidy._settings("eyes", True, 2400)["tones"] == 5 and tidy._settings("text", False, 90000)["tones"] == 2
    assert tidy._settings("made-up-kind", False, 90000)["tones"] == tidy.DEFAULT_TONES


def test_no_fixture_part_names_in_the_code() -> None:
    """Nothing may be keyed on the presenter's parts: the words that name them (and are not part kinds or everyday
    words such as "face") must not appear in the module at all, comments included."""
    source = Path(tidy.__file__).read_text().lower()
    ids = {p["id"] for p in json.loads((FIXTURE / "parts.json").read_text())}
    assert {"cap", "cap-brim", "cap-badge", "beard", "jacket", "t-shirt", "earring"} <= ids
    for name in ("cap", "cap-brim", "cap-badge", "brim", "badge", "beard", "jacket", "t-shirt", "tshirt", "collar", "earring",
                 "presenter", "loki"):
        assert not re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", source), name
    for part in json.loads((FIXTURE / "parts.json").read_text()):         # and no string compares an id or a name
        for quoted in (f'"{part["id"]}"', f"'{part['id']}'", f'"{part["name"]}"'):
            if part["id"] not in tidy.PAIRED | tidy.FACE_FEATURES | tidy.CARRIERS | set(tidy.MAX_TONES):
                assert quoted not in source, quoted


# ------------------------------------------------------------------ the presenter fixture (acceptance)
def presenter_inputs(tmp: Path) -> tuple[Path, Path, Path, list[dict]]:
    """What label_parts would hand over: the fixture's clean crop enlarged x2, its label map, figure and parts."""
    clean = Image.open(FIXTURE / "clean.png").convert("RGB")
    clean.resize((clean.width * 2, clean.height * 2), Image.LANCZOS).save(tmp / "crop.png")
    return tmp / "crop.png", FIXTURE / "labels.png", FIXTURE / "figure.png", json.loads((FIXTURE / "parts.json").read_text())


@pytest.fixture(scope="module")
def presenter(tmp_path_factory) -> tuple[dict, Path]:
    tmp = tmp_path_factory.mktemp("presenter")
    crop, labels, figure, parts = presenter_inputs(tmp)
    return tidy.build_model(crop, labels, figure, parts), tmp


def test_presenter_model_is_small_and_complete(presenter) -> None:
    model, _ = presenter
    assert model["stats"]["paths"] <= 80 and model["stats"]["points"] <= 30000
    drawn = {s["part"] for s in model["shapes"]}
    assert drawn == {p["id"] for p in model["parts"]}          # every part of the fixture has pixels
    for part in model["parts"]:
        assert shapes_of(model, part["id"])[0]["role"] == "base"
    paired = [p["id"] for p in model["parts"] if p["kind"] in tidy.PAIRED]
    assert paired and all({s["side"] for s in shapes_of(model, pid)} == {"l", "r"} for pid in paired)


def test_presenter_measurements(presenter) -> None:
    model, _ = presenter
    d = model["dots"]
    assert d is not None and abs(d["period"] - 12) < 0.5 and d["r_near"] > d["r_far"] * 1.3
    screens = [s for s in model["shapes"] if s["fill"].startswith("url(#dots-")]
    assert {s["part"] for s in screens} == {p["id"] for p in model["parts"] if p["kind"] == "shadow"}
    assert 1 <= len(model["gradients"]) <= 4
    for g in model["gradients"].values():                      # both are lit from above: the ramp runs vertically
        assert abs(g["y1"] - g["y2"]) > 5 * abs(g["x1"] - g["x2"])
    assert max(abs(a - b) for a, b in zip(sp.hex_rgb(model["paper"]), (236, 234, 230))) <= 8


def _browser_ready() -> bool:
    try:
        from reelgen.looktrace import render
        return Path(render._browser()).exists()
    except Exception:
        return False


def test_presenter_render_stays_close_to_the_crop(presenter) -> None:
    if not _browser_ready():
        pytest.skip("no browser to render with")
    from reelgen.looktrace.render import svg_to_png
    from reelgen.studio import look_measure as lm
    model, tmp = presenter
    w, h = model["viewBox"][2:]
    svg_to_png(tidy.compose_svg(model), tmp / "tidy.png", w, h)
    size = (lm.CANVAS_W, round(lm.CANVAS_W * h / w))          # diff_map wants both at the studio's canvas width
    Image.open(tmp / "crop.png").convert("RGB").resize(size, Image.LANCZOS).save(tmp / "ref.png")
    Image.open(tmp / "tidy.png").convert("RGB").resize(size, Image.LANCZOS).save(tmp / "ours.png")
    diff = lm.diff_map(tmp / "ref.png", tmp / "ours.png", [], tmp / "diff.png")
    assert diff["mean"] <= 0.035, diff
    tidy.parts_sheet(model, tmp / "parts_sheet.png")
    sheet = Image.open(tmp / "parts_sheet.png")
    assert sheet.width == 6 * 285 and sheet.height > 600
