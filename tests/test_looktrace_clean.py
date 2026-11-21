"""clean_reference: art area, interface repainting, no-interface passthrough, request cap. Jev is faked."""
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from reelgen.looktrace import clean

W, H, ART_H = 600, 1300, 1170
TEAL, ORANGE, DARK, NEAR_WHITE, WHITE = (40, 120, 130), (230, 120, 30), (30, 30, 36), (240, 238, 230), (255, 255, 255)


def make_screenshot(path, *, ui=True, bar=True):
    """A 600 x 1300 screenshot; returns {id: [x0, y0, x1, y1]} of the app's interface in screenshot pixels."""
    im = Image.new("RGB", (W, H), (12, 16, 20))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W - 1, ART_H - 1), fill=TEAL)
    d.ellipse((240, 450, 360, 570), fill=ORANGE)
    d.rectangle((100, 300, 200, 420), fill=DARK)
    d.rectangle((540, 662, 570, 692), fill=NEAR_WHITE)           # art in the icon column, between two icons
    if bar:
        d.rounded_rectangle((30, 1200, 570, 1270), radius=30, fill=(25, 28, 31))
        for x in (60, 120, 190):
            d.rectangle((x, 1228, x + 40, 1240), fill=(190, 190, 190))
    truth: dict[str, list[int]] = {}
    if ui:
        d.rectangle((20, 25, 80, 45), fill=WHITE)
        d.rectangle((520, 25, 575, 45), fill=WHITE)
        truth.update(clock=[20, 25, 80, 45], status_icons=[520, 25, 575, 45], status_bar=[20, 25, 575, 45])
        d.line((55, 95, 35, 110), fill=WHITE, width=5)
        d.line((35, 110, 55, 125), fill=WHITE, width=5)
        truth["back_arrow"] = [30, 90, 60, 130]
        d.line((545, 110, 575, 110), fill=WHITE, width=5)
        d.line((560, 95, 560, 125), fill=WHITE, width=5)
        truth["plus_icon"] = [540, 90, 580, 130]
        # right column: icon, count under it. Digits are thin strokes, as in a real screenshot: the module takes
        # white areas thicker than a stroke for art (a cloud, a snow bank), not for a glyph
        d.ellipse((535, 580, 575, 620), outline=WHITE, width=5)
        for x in (540, 552, 564):
            d.rectangle((x, 632, x + 3, 644), fill=WHITE)
        truth.update(like=[530, 575, 580, 622], like_count=[538, 630, 574, 646])
        d.polygon([(535, 700), (575, 700), (575, 735), (555, 745), (535, 735)], outline=WHITE, width=5)
        for x in (545, 557):
            d.rectangle((x, 752, x + 3, 764), fill=WHITE)
        truth.update(comment=[530, 695, 580, 748], comment_count=[540, 750, 572, 766])
        d.polygon([(540, 820), (570, 820), (570, 860), (555, 848), (540, 860)], outline=WHITE, width=5)
        truth["save"] = [535, 815, 575, 865]
        # bottom left
        d.ellipse((20, 1070, 70, 1120), fill=(120, 50, 160))
        for x in range(82, 160, 14):
            d.rectangle((x, 1078, x + 9, 1096), fill=WHITE)
        d.rectangle((82, 1100, 150, 1112), fill=WHITE)
        d.rectangle((300, 1075, 380, 1110), outline=WHITE, width=3)
        for x in range(25, 400, 12):
            d.rectangle((x, 1140, x + 3, 1155), fill=WHITE)
        truth.update(avatar=[20, 1070, 70, 1120], account_name=[82, 1078, 160, 1112], account_text=[82, 1078, 160, 1112],
                     follow_button=[298, 1073, 382, 1112], post_caption=[25, 1138, 400, 1157])
    im.save(path)
    return truth


class FakeJev:
    """Answers the way Jev should: presence and a box for every truth id the request's region contains."""

    def __init__(self, truth, absent=(), overrides=None):
        self.truth = {**truth, **(overrides or {})}
        self.absent = set(absent)
        self.overrides = dict(overrides or {})
        self.calls = 0
        self.regions: list[list[int]] = []

    def _known(self, key):
        return key in self.truth and (key not in self.absent or key in self.overrides)

    def __call__(self, state, questions):
        self.calls += 1
        l, t, r, b = state["region"]
        self.regions.append(list(state["region"]))
        answers = {}
        for key, q in questions.items():
            if q["type"] == "noul":
                k = key[4:]
                ok = False
                if self._known(k):
                    x0, y0, x1, y1 = self.truth[k]
                    ok = x0 < r and x1 > l and y0 < b and y1 > t
                answers[key] = {"type": "noul", "noul": 0.95 if ok else 0.03}
            else:
                if self._known(key):
                    x0, y0, x1, y1 = self.truth[key]
                    x0, x1, y0, y1 = max(x0, l), min(x1, r), max(y0, t), min(y1, b)
                    if x1 > x0 and y1 > y0:
                        box = {"left": (x0 - l) / (r - l), "top": (y0 - t) / (b - t),
                               "right": (x1 - l) / (r - l), "bottom": (y1 - t) / (b - t)}
                        answers[key] = {"type": "box", "box": box, "confidence": 0.9}
                        continue
                answers[key] = {"type": "box", "box": {"left": 0.5, "top": 0.5, "right": 0.52, "bottom": 0.52},
                                "confidence": 0.1}
        return {"answers": answers, "usage": {"input_tokens": 1000, "output_tokens": 50}}


def run(tmp_path, *, ui=True, bar=True, fake=None, **kw):
    src = tmp_path / "ref.png"
    truth = make_screenshot(src, ui=ui, bar=bar)
    fake = fake(truth) if callable(fake) else (fake or FakeJev(truth))
    info = clean.clean_reference(src, tmp_path / "out", name="r", ask=fake, **kw)
    return truth, fake, info, np.asarray(Image.open(src).convert("RGB"))


def has_white(arr, box):
    x0, y0, x1, y1 = box
    return bool((arr[y0:y1, x0:x1].min(axis=2) >= clean.WHITE).any())


GLYPHS = ["clock", "status_icons", "back_arrow", "plus_icon", "like", "like_count", "comment", "comment_count", "save",
          "account_name", "follow_button", "post_caption"]


def test_cleans_the_interface(tmp_path):
    truth, fake, info, src = run(tmp_path)
    out = tmp_path / "out"
    assert (out / "r_clean.png").exists() and (out / "r_ui_mask.png").exists() and (out / "r_ui.json").exists()
    assert {"clean", "mask", "art_box", "repainted", "boxes", "requests", "tokens"} <= set(info)
    x0, y0, x1, y1 = info["art_box"]
    assert (x0, y0, x1) == (0, 0, W) and 1164 <= y1 <= ART_H
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert res.shape[:2] == (y1, x1)
    for key in GLYPHS:
        assert not has_white(res, truth[key]), key
    ax0, ay0, ax1, ay1 = truth["avatar"]
    disc = res[ay0 + 15:ay1 - 15, ax0 + 15:ax1 - 15].astype(int)
    assert np.abs(disc - np.array(TEAL)).max() < 40            # the purple photo is gone
    for box in ((240, 450, 360, 570), (100, 300, 200, 420)):    # the art is untouched
        l, t, r, b = box
        assert np.array_equal(res[t:b, l:r], src[t:b, l:r])
    mask = np.asarray(Image.open(info["mask"]))
    assert mask.shape == res.shape[:2] and set(np.unique(mask)) <= {0, 255}
    changed = (res != src[:y1, :x1]).any(axis=2)
    assert (mask[changed] == 255).all()
    assert info["repainted"] == pytest.approx((mask == 255).mean(), abs=1e-3)
    assert 0.01 < info["repainted"] < 0.35
    assert info["requests"] == 4 and info["tokens"] == 4 * 1050 and fake.calls == 4
    saved = json.loads((out / "r_ui.json").read_text())
    assert {"art_box", "boxes", "repainted", "missed"} <= set(saved)


def test_count_is_removed_even_when_jev_did_not_box_it(tmp_path):
    truth, _, info, _ = run(tmp_path, fake=lambda t: FakeJev(t, absent={"like_count", "comment_count"}))
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert not has_white(res, truth["like_count"])
    assert not has_white(res, truth["comment_count"])


def test_near_white_art_is_kept(tmp_path):
    _, _, info, src = run(tmp_path)
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert np.array_equal(res[664:690, 542:568], src[664:690, 542:568])


def test_no_interface_leaves_the_picture_unchanged(tmp_path):
    _, fake, info, src = run(tmp_path, ui=False, bar=False)
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert np.array_equal(res, src)
    assert info["repainted"] == 0 and not np.asarray(Image.open(info["mask"])).any()
    assert info["art_box"] == [0, 0, W, H] and info["requests"] == 1


def test_flat_band_is_only_cut_when_an_interface_is_found(tmp_path):
    _, _, info, src = run(tmp_path, ui=False, bar=True)
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert res.shape == src.shape and np.array_equal(res, src)
    assert info["art_box"] == [0, 0, W, H] and info["requests"] == 1


def test_look_alike_in_the_art_is_not_touched(tmp_path):
    _, _, info, src = run(tmp_path, ui=False, bar=False,
                          fake=lambda t: FakeJev(t, overrides={"like": [280, 600, 320, 640]}))
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert np.array_equal(res, src) and info["repainted"] == 0
    assert any(m["id"] == "like" for m in info["missed"])


def test_request_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(clean, "MAX_REQUESTS", 2)
    truth, fake, info, _ = run(tmp_path)
    assert info["requests"] == 2 and fake.calls == 2
    assert (tmp_path / "out" / "r_clean.png").exists() and (tmp_path / "out" / "r_ui.json").exists()
    assert any("cap" in m["why"] for m in info["missed"])
    res = np.asarray(Image.open(info["clean"]).convert("RGB"))
    assert not has_white(res, truth["clock"]) and not has_white(res, truth["status_icons"])


def test_default_cap_is_respected(tmp_path):
    _, _, info, _ = run(tmp_path)
    assert info["requests"] <= 10


def test_find_art_box():
    a = np.zeros((H, W, 3), np.uint8)
    a[:ART_H] = TEAL
    a[ART_H:] = (12, 16, 20)
    x0, y0, x1, y1 = clean.find_art_box(a)
    assert (x0, y0, x1) == (0, 0, W) and ART_H - 6 <= y1 <= ART_H
    a[ART_H:] = TEAL
    assert clean.find_art_box(a) == [0, 0, W, H]
    a[H - 20:] = (12, 16, 20)                                   # 20 px = under 3 % of the height
    assert clean.find_art_box(a) == [0, 0, W, H]


def test_cli_without_arguments_prints_usage():
    assert clean.main([]) == 2


def test_find_art_box_keeps_calm_two_tone_art_at_the_bottom():
    # 60 % one colour, 40 % another, all the way down: calm, but not a bar (a bar is one colour across the width)
    a = np.zeros((1300, 600, 3), dtype=np.uint8)
    a[:, :] = (200, 60, 40)
    a[1100:, :360] = (57, 79, 60)
    a[1100:, 360:] = (230, 228, 222)
    assert clean.find_art_box(a) == [0, 0, 600, 1300]
