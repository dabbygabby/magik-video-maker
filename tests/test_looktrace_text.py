"""looktrace.text: finding lettering by code, repainting it, reading the type as a record. Claude, Jev, the browser
and the network are all faked; pictures are synthetic flat art drawn with Pillow."""
import json
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from reelgen.config import ROOT
from reelgen.looktrace import jev, text

POPPINS = ROOT / "assets" / "fonts" / "Poppins-ExtraBold.ttf"
BALOO = ROOT / "assets" / "fonts" / "Baloo2-ExtraBold.ttf"
CAVEAT = ROOT / "assets" / "fonts" / "Caveat.ttf"
LEFT, RIGHT, DARK_GROUND = (236, 170, 120), (120, 170, 200), (24, 8, 30)
WHITE, BLACK, PINK = (255, 255, 255), (0, 0, 0), (250, 40, 120)
CIRCLE = (650, 330, 45)          # cx, cy, r: a white look-alike that is not lettering
FILES = {"Poppins": POPPINS, "Baloo 2": BALOO, "Caveat": CAVEAT}


def make_scene(w=740, h=420, ground=None):
    """Flat art: two areas with a hard vertical edge (or one dark ground), a white disc and a dark blob."""
    im = Image.new("RGB", (w, h), ground or LEFT)
    d = ImageDraw.Draw(im)
    if ground is None:
        d.rectangle((int(w * 0.55), 0, w, h), fill=RIGHT)
    cx, cy, r = CIRCLE
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)
    d.ellipse((30, 300, 110, 380), fill=(60, 20, 70) if ground else (50, 30, 40))
    return im


def draw_text(im, xy, text_, font_path, size, fill, outline=None, outline_width=0):
    """Draws on `im`; returns (truth mask, truth bbox [x0, y0, x1, y1]) from the pixels that changed."""
    before = np.asarray(im).astype(int)
    d = ImageDraw.Draw(im)
    font = text._font(font_path, size)
    d.text(xy, text_, font=font, fill=fill, stroke_width=outline_width, stroke_fill=outline)
    truth = (np.abs(np.asarray(im).astype(int) - before) > 12).any(axis=2)
    ys, xs = np.nonzero(truth)
    return truth, [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def grown(box, n=3):
    return [box[0] - n, box[1] - n, box[2] + n, box[3] + n]


def subject(box, parts=1, sid="caption"):
    return {"id": sid, "kind": "type", "box": box, "parts": [{"id": f"p{i}", "kind": "text"} for i in range(parts)]}


def place(ink, shape):
    full = np.zeros(shape, bool)
    x, y = ink["origin"]
    m = ink["mask"]
    full[y:y + m.shape[0], x:x + m.shape[1]] = m
    return full


def recall(found, truth):
    return float((found & truth).sum() / truth.sum())


def near(rgb, want, tol):
    return all(abs(int(a) - int(b)) <= tol for a, b in zip(rgb, want))


def outlined_scene():
    im = make_scene()
    truth, box = draw_text(im, (190, 150), "Hello Edge", POPPINS, 60, WHITE, BLACK, 4)
    return im, truth, box


# ---- find_ink / text_mask ----------------------------------------------------------------------------------------------
def test_find_ink_outlined_caption_across_an_edge():
    im, truth, box = outlined_scene()
    assert box[0] < 407 < box[2]
    pic = np.asarray(im)
    ink = text.find_ink(pic, subject(grown(box)))
    assert ink is not None
    assert all(c >= 235 for c in ink["fills"][0]["rgb"])
    assert ink["outline"] is not None
    assert all(c <= 60 for c in ink["outline"]["rgb"])
    assert 2 <= ink["outline"]["width"] <= 7
    full = place(ink, pic.shape[:2])
    assert recall(full, truth) >= 0.98
    assert full.sum() <= 2.2 * truth.sum()
    assert full.sum() < 0.95 * (box[2] - box[0]) * (box[3] - box[1])
    bx0, by0, bx1, by1 = ink["box"]
    assert bx0 <= box[0] and by0 <= box[1] and bx1 >= box[2] and by1 >= box[3]
    cx, cy, r = CIRCLE
    assert not full[cy - r:cy + r + 1, cx - r:cx + r + 1].any()


def test_find_ink_plain_dark_text_has_no_outline():
    im = make_scene()
    ink_rgb = (20, 60, 30)
    truth, box = draw_text(im, (60, 60), "Small label", BALOO, 40, ink_rgb)
    pic = np.asarray(im)
    ink = text.find_ink(pic, subject(grown(box)))
    assert ink is not None
    assert ink["outline"] is None
    assert near(ink["fills"][0]["rgb"], ink_rgb, 30)
    assert recall(place(ink, pic.shape[:2]), truth) >= 0.97


def test_find_ink_two_colour_text_on_dark_ground():
    im = make_scene(ground=DARK_GROUND)
    font = text._font(POPPINS, 60)
    x = 150
    t1, b1 = draw_text(im, (x, 150), "Silent ", POPPINS, 60, WHITE)
    t2, b2 = draw_text(im, (x + font.getlength("Silent "), 150), "Killer", POPPINS, 60, PINK)
    truth = t1 | t2
    box = [min(b1[0], b2[0]), min(b1[1], b2[1]), max(b1[2], b2[2]), max(b1[3], b2[3])]
    pic = np.asarray(im)
    ink = text.find_ink(pic, subject(grown(box), parts=2))
    assert ink is not None
    assert ink["outline"] is None
    assert len(ink["fills"]) == 2
    assert any(near(f["rgb"], WHITE, 30) for f in ink["fills"])
    assert any(near(f["rgb"], PINK, 30) for f in ink["fills"])
    assert sum(f["share"] for f in ink["fills"]) == pytest.approx(1.0, abs=0.02)
    assert recall(place(ink, pic.shape[:2]), truth) >= 0.97


def test_the_box_is_only_a_pointer():
    im = make_scene()
    t1, b1 = draw_text(im, (150, 120), "Laughing Gas", POPPINS, 56, WHITE, BLACK, 4)
    t2, b2 = draw_text(im, (150, 120 + 56 + 10), "Feels So", POPPINS, 56, WHITE, BLACK, 4)
    truth = t1 | t2
    assert b2[1] < b1[3] + 10                                       # the lines nearly touch
    first = [b1[0] - 3, b1[1] - 3, b1[0] + int(0.7 * (b1[2] - b1[0])), b1[3] + 3]
    pic = np.asarray(im)
    ink = text.find_ink(pic, subject(first))
    assert ink is not None
    assert recall(place(ink, pic.shape[:2]), truth) >= 0.95
    assert ink["rounds"] >= 2


def test_nothing_letter_like_gives_none():
    im = make_scene()
    pic = np.asarray(im)
    sub = subject([200, 40, 330, 90])                               # flat empty ground
    assert text.find_ink(pic, sub) is None
    assert not text.text_mask(pic, [sub]).any()


def test_text_mask_two_subjects_report_and_path(tmp_path):
    im, t1, b1 = outlined_scene()
    t2, b2 = draw_text(im, (40, 40), "Label", BALOO, 36, (20, 60, 30))
    pic = np.asarray(im)
    subs = [subject(grown(b1), sid="caption"), subject(grown(b2), sid="label")]
    report = []
    mask = text.text_mask(pic, subs, report=report)
    assert recall(mask, t1) >= 0.97 and recall(mask, t2) >= 0.97
    assert [r["id"] for r in report] == ["caption", "label"]
    assert all(set(r) == {"id", "found", "box", "pixels", "fills", "outline"} and r["found"] for r in report)
    ghost = subject([200, 250, 330, 300], sid="ghost")
    report2 = []
    again = text.text_mask(pic, [*subs, ghost], report=report2)
    assert np.array_equal(again, mask)
    assert len(report2) == 3 and report2[2]["id"] == "ghost" and report2[2]["found"] is False and report2[2]["pixels"] == 0
    png = tmp_path / "scene.png"
    im.save(png)
    assert np.array_equal(text.text_mask(png, subs), mask)


# ---- fill_from_around / remove_text ------------------------------------------------------------------------------------
def two_colour(w=300, h=200, edge=150):
    a = np.zeros((h, w, 3), np.uint8)
    a[:, :edge] = LEFT
    a[:, edge:] = RIGHT
    return a


def test_fill_from_around_keeps_a_hard_edge():
    truth = two_colour()
    a = truth.copy()
    hole = np.zeros(a.shape[:2], bool)
    hole[70:130, 90:210] = True
    a[hole] = (255, 255, 255)
    out = text.fill_from_around(a, hole)
    assert np.array_equal(out[~hole], a[~hole])
    err = np.abs(out.astype(int) - truth.astype(int)).max(axis=2)
    assert (err[hole] <= 10).mean() >= 0.97
    ys, xs = np.nonzero(hole)
    on_colour = np.array([near(p, LEFT, 14) or near(p, RIGHT, 14) for p in out[ys, xs]])
    close_to_edge = np.abs(xs - 150) <= 3
    assert (on_colour | close_to_edge).all()


def test_fill_from_around_follows_a_gradient():
    h, w = 160, 300
    a = np.zeros((h, w, 3), np.uint8)
    a[..., 0] = np.round(np.linspace(60, 200, w))[None, :]
    a[..., 1], a[..., 2] = 90, 120
    hole = np.zeros((h, w), bool)
    hole[60:110, 100:200] = True
    dirty = a.copy()
    dirty[hole] = (0, 0, 0)
    out = text.fill_from_around(dirty, hole)
    err = np.abs(out.astype(int) - a.astype(int)).max(axis=2)[hole]
    assert err.max() <= 12 and err.mean() <= 4


def test_fill_from_around_empty_hole_returns_a_copy():
    a = two_colour()
    out = text.fill_from_around(a, np.zeros(a.shape[:2], bool))
    assert np.array_equal(out, a) and out is not a


def test_remove_text(tmp_path):
    im, truth, box = outlined_scene()
    pic = np.asarray(im)
    mask = text.text_mask(pic, [subject(grown(box))])
    dest = tmp_path / "new" / "textfree.png"
    info = text.remove_text(pic, mask, dest)
    assert dest.is_file()
    assert info == {"picture": dest, "repainted": pytest.approx(mask.mean(), abs=1e-4)}
    out = np.asarray(Image.open(dest).convert("RGB"))
    x0, y0, x1, y1 = box
    inside = out[y0:y1, x0:x1].reshape(-1, 3)
    assert not (inside.min(axis=1) >= 235).any()
    assert not (inside.max(axis=1) <= 40).any()
    assert np.array_equal(out[~mask], pic[~mask])
    mask_png = tmp_path / "mask.png"
    Image.fromarray(mask.astype(np.uint8) * 255).save(mask_png)
    other = text.remove_text(pic, mask_png, tmp_path / "other.png")
    assert np.array_equal(np.asarray(Image.open(other["picture"]).convert("RGB")), out)
    with pytest.raises(ValueError):
        text.remove_text(pic, np.zeros((10, 10), bool), tmp_path / "bad.png")


def test_check_removed_asks_once_per_subject_and_keeps_pictures_narrow(tmp_path):
    calls = []

    def ask(state, questions):
        calls.append(state)
        return {"answers": {"left": {"type": "noul", "noul": 0.9}}, "usage": {}}

    pic = np.asarray(make_scene(w=900, h=300))
    subs = [subject([20, 100, 80, 130], sid="small"), subject([100, 120, 700, 150], sid="wide")]
    rows = text.check_removed(pic, subs, ask=ask)
    assert len(calls) == 2
    assert [r["id"] for r in rows] == ["small", "wide"]
    assert all(r["left"] == 0.9 and len(r["box"]) == 4 for r in rows)
    img = calls[1]["pic"]
    assert isinstance(img, jev.IMG)
    w, h = img.size
    assert w <= 4.2 * h


# ---- set_text / fit_run / pick_font ------------------------------------------------------------------------------------
def test_set_text_and_fit_run():
    mask, dx, dy = text.set_text(text._font(POPPINS, 64), "Laughing Gas", 1.0)
    fit = text.fit_run(mask, "Laughing Gas", POPPINS)
    assert fit["iou"] >= 0.85
    assert abs(fit["size"] - 64) <= 0.06 * 64
    assert text.fit_run(mask, "   ", POPPINS) is None


def sample(path, words="Laughing Gas", size=64):
    return text.set_text(text._font(path, size), words, 0.0)[0]


def load_local(family, weight, italic):
    return FILES.get(family)


def test_pick_font_ranks_the_true_family_first():
    cands = [{"family": "Baloo 2", "weight": 800, "italic": False}, {"family": "Poppins", "weight": 800, "italic": False},
             {"family": "Caveat", "weight": 700, "italic": False}, {"family": "Nowhere Sans", "weight": 400, "italic": False},
             {"family": "poppins", "weight": 800, "italic": False}]
    rows = text.pick_font([(sample(POPPINS), "Laughing Gas")], cands, load=load_local)
    assert [r["family"] for r in rows].count("Poppins") == 1 and len(rows) == 4
    assert rows[0]["family"] == "Poppins" and rows[0]["score"] >= 0.85
    assert rows[0]["score"] - rows[1]["score"] >= 0.1
    assert rows[-1]["family"] == "Nowhere Sans" and rows[-1]["score"] == 0 and "error" in rows[-1]
    rows = text.pick_font([(sample(BALOO), "Laughing Gas")], cands, load=load_local)
    assert rows[0]["family"] == "Baloo 2"


# ---- check_type --------------------------------------------------------------------------------------------------------
def good_reading(fonts=None):
    fonts = fonts or [{"family": "Poppins", "weight": 800, "italic": False}, {"family": "Baloo 2", "weight": 800, "italic": False},
                      {"family": "Caveat", "weight": 700, "italic": False}]
    return {"lines": ["Silent Killer", "On The Moon!"],
            "styles": [{"look": "x", "fonts": [dict(f) for f in fonts]}, {"look": "y", "fonts": [dict(f) for f in fonts]}],
            "runs": [{"text": "Silent ", "style": 0}, {"text": "Killer", "style": 1}, {"text": "On The Moon!", "style": 0}]}


def test_check_type_accepts_a_good_reading_and_rejects_bad_ones():
    text.check_type(good_reading())
    bad = good_reading()
    bad["runs"][1]["text"] = "Killers"
    with pytest.raises(ValueError):
        text.check_type(bad)
    bad = good_reading()
    bad["runs"][0]["style"] = 5
    with pytest.raises(ValueError):
        text.check_type(bad)
    bad = good_reading()
    bad["styles"][0]["fonts"][0]["family"] = "Comic; DROP"
    with pytest.raises(ValueError):
        text.check_type(bad)
    bad = good_reading()
    bad["styles"][0]["fonts"][0]["weight"] = 50
    with pytest.raises(ValueError):
        text.check_type(bad)
    bad = good_reading()
    bad["lines"] = []
    with pytest.raises(ValueError):
        text.check_type(bad)


# ---- read_type ---------------------------------------------------------------------------------------------------------
class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables, kw))
        return self.answer


def fake_install(family, weight, italic):
    return {"family": family, "weight": weight, "italic": italic, "file": "assets/fonts/x.ttf", "source": "test"}


def two_line_scene():
    im = make_scene(ground=DARK_GROUND)
    size = 56
    font = text._font(POPPINS, size)
    w1 = font.getlength("Silent Killer")
    x1 = (740 - w1) / 2
    t1a, b1a = draw_text(im, (x1, 100), "Silent ", POPPINS, size, WHITE)
    t1b, b1b = draw_text(im, (x1 + font.getlength("Silent "), 100), "Killer", POPPINS, size, PINK)
    x2 = (740 - font.getlength("On The Moon!")) / 2
    draw_text(im, (x2, 172), "On The Moon!", POPPINS, size, WHITE)
    box = [min(b1a[0], b1b[0]), min(b1a[1], b1b[1]), max(b1a[2], b1b[2]), max(b1a[3], b1b[3])]
    return np.asarray(im), grown(box), size


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def test_read_type_end_to_end(tmp_path):
    pic, box, size = two_line_scene()
    llm = FakeLLM(good_reading())
    out = text.read_type(pic, subject(box, parts=2), tmp_path / "t", llm=llm, load=load_local, install=fake_install,
                         browser=False)
    assert len(llm.calls) == 1
    name, _, kw = llm.calls[0]
    assert name == "studio_trace_type" and kw["schema"]
    assert len(kw["images"]) == 1 and kw["images"][0].exists()
    assert out["found"] is True
    assert out["lines"] == ["Silent Killer", "On The Moon!"]
    assert out["case"] == "title" and out["align"] == "center" and out["outline"] is None
    assert len(out["styles"]) == 2
    assert all(s["font"]["family"] == "Poppins" for s in out["styles"])
    assert near(hexrgb(out["styles"][0]["fill"]), WHITE, 30)
    assert near(hexrgb(out["styles"][1]["fill"]), PINK, 30)
    assert out["font"]["match"] in ("good", "fair")
    assert len(out["runs"]) == 3
    for r in out["runs"]:
        assert set(r) == {"line", "style", "text", "fill", "box", "size", "tracking", "x", "baseline"}
    cap = text.set_text(text._font(POPPINS, size), "H")[0].shape[0]
    assert abs(out["letter_height"] - cap) <= 0.15 * cap
    assert out["drawn_by"] == "pillow"
    rec = json.loads((tmp_path / "t" / "type.json").read_text(encoding="utf-8"))
    assert "json" not in rec and "compare" not in rec and "reading" in rec
    crop = Image.open(tmp_path / "t" / "type_crop.png")
    assert Image.open(tmp_path / "t" / "compare.png").width == 2 * crop.width + 12
    assert 0 <= out["diff"] <= 0.12
    assert out["svg"].count("<text") == 3
    assert 'font-family="&apos;Poppins&apos;"' in out["svg"]


def test_read_type_from_a_given_reading_needs_no_llm(tmp_path):
    pic, box, _ = two_line_scene()
    out = text.read_type(pic, subject(box, parts=2), tmp_path / "a", llm=None, reading=good_reading(), load=load_local,
                         install=fake_install, browser=False)
    assert out["lines"] == ["Silent Killer", "On The Moon!"]
    only_others = [{"family": "Baloo 2", "weight": 800, "italic": False}, {"family": "Caveat", "weight": 700, "italic": False},
                   {"family": "Baloo 2", "weight": 700, "italic": False}]
    out = text.read_type(pic, subject(box, parts=2), tmp_path / "b", llm=None, reading=good_reading(only_others),
                         more_fonts=[{"family": "Poppins", "weight": 800, "italic": False}], load=load_local,
                         install=fake_install, browser=False)
    assert out["styles"][0]["font"]["family"] == "Poppins"


def test_read_type_without_lettering(tmp_path):
    pic = np.asarray(make_scene())
    llm = FakeLLM(good_reading())
    out = text.read_type(pic, subject([200, 40, 330, 90]), tmp_path / "n", llm=llm, load=load_local, install=fake_install,
                         browser=False)
    assert out["found"] is False and out["compare"] is None
    assert json.loads((tmp_path / "n" / "type.json").read_text())["found"] is False
    assert llm.calls == []


# ---- tryout_font -------------------------------------------------------------------------------------------------------
CSS = b"@font-face{src: url(https://fonts.gstatic.com/s/x/v1/abc.ttf) format('truetype');}"


def test_tryout_font_fetches_once_and_remembers(tmp_path, monkeypatch):
    monkeypatch.setattr(text, "TRYOUTS", tmp_path / "tryouts")
    monkeypatch.setattr("reelgen.fonts.installed", lambda *a, **k: None)
    data = POPPINS.read_bytes()
    seen = []

    def fetch(url):
        seen.append(url)
        return CSS if "googleapis" in url else data

    path = text.tryout_font("Poppins", 800, False, fetch=fetch)
    assert path is not None and path.exists() and tmp_path / "tryouts" in path.parents
    assert path.read_bytes() == data
    n = len(seen)
    assert text.tryout_font("Poppins", 800, False, fetch=fetch) == path
    assert len(seen) == n


def test_tryout_font_no_truetype_style_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(text, "TRYOUTS", tmp_path / "tryouts")
    monkeypatch.setattr("reelgen.fonts.installed", lambda *a, **k: None)
    seen = []

    def fetch(url):
        seen.append(url)
        return b"@font-face{src: url(https://fonts.gstatic.com/s/x.woff2) format('woff2');}"

    assert text.tryout_font("Nowhere Sans", 400, False, fetch=fetch) is None
    n = len(seen)
    assert n >= 1
    assert text.tryout_font("Nowhere Sans", 400, False, fetch=fetch) is None
    assert len(seen) == n
    assert list((tmp_path / "tryouts").glob("*.none"))


def test_tryout_font_bad_name_never_fetches(tmp_path, monkeypatch):
    monkeypatch.setattr(text, "TRYOUTS", tmp_path / "tryouts")
    monkeypatch.setattr("reelgen.fonts.installed", lambda *a, **k: None)

    def fetch(url):
        raise AssertionError("fetched")

    assert text.tryout_font("../etc", 400, False, fetch=fetch) is None


def test_tryout_font_offline_is_not_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(text, "TRYOUTS", tmp_path / "tryouts")
    monkeypatch.setattr("reelgen.fonts.installed", lambda *a, **k: None)
    seen = []

    def fetch(url):
        seen.append(url)
        raise OSError("offline")

    assert text.tryout_font("Poppins", 800, False, fetch=fetch) is None
    assert not list((tmp_path / "tryouts").glob("*.none")) if (tmp_path / "tryouts").exists() else True
    assert text.tryout_font("Poppins", 800, False, fetch=fetch) is None
    assert len(seen) == 2


# ---- small pure helpers ------------------------------------------------------------------------------------------------
def test_case():
    assert text._case("MISSION: INFECT EVERYONE") == "upper"
    assert text._case("teeth?") == "lower"
    assert text._case("Silent Killer On The Moon!") == "title"
    assert text._case("Hey Claude, I've got to run") == "sentence"
    assert text._case("you aRe") == "mixed"
    assert text._case("// 01") == "none"


def test_grade():
    assert text.grade(0.8, 0.1) == "good"
    assert text.grade(0.8, 0.01) == "fair"
    assert text.grade(0.45, 0.3) == "poor"


def test_align():
    assert text._align([[100, 0, 300, 20], [100, 30, 250, 50], [100, 60, 400, 80]], 740) == "left"
    assert text._align([[100, 0, 300, 20], [150, 30, 250, 50], [50, 60, 350, 80]], 740) == "center"
    assert text._align([[270, 0, 470, 20]], 740) == "center"
    assert text._align([[500, 0, 700, 20]], 740) == "right"


def test_slant():
    upright = text.set_text(text._font(POPPINS, 80), "HILL LIFT", 0.0)[0]
    assert text._slant(upright) == 0.0
    ys, xs = np.nonzero(upright)
    yc = ys.mean()
    shift = np.round((yc - ys) * math.tan(math.radians(12))).astype(int)
    nx = xs + shift
    leaning = np.zeros((upright.shape[0], upright.shape[1] + 2 * abs(shift).max() + 2), bool)
    leaning[ys, nx - nx.min()] = True
    assert 8 <= text._slant(leaning) <= 16


def test_line_bands():
    f = np.zeros((100, 80), bool)
    f[10:30, 5:70] = True
    f[55:80, 5:60] = True
    a, b = text._line_bands(f, 2)
    assert a[1] <= b[0]
    assert a[0] <= 10 and a[1] >= 30 and b[0] <= 55 and b[1] >= 80


def test_grow_distance():
    m = np.zeros((21, 21), bool)
    m[10, 10] = True
    d = text.grow_distance(m, 4)
    assert d[10, 10] == 0
    assert all(d[y, x] == 1 for y, x in ((9, 10), (11, 10), (10, 9), (10, 11)))
    assert d[0, 0] == 5


def test_nearest_seed():
    seed = np.zeros((10, 30), bool)
    seed[5, 3] = seed[5, 26] = True
    idx = text.nearest_seed(seed)
    a, b = 5 * 30 + 3, 5 * 30 + 26
    assert idx[5, 4] == a and idx[2, 3] == a and idx[5, 25] == b and idx[8, 27] == b
    assert idx[0, 10] == a and idx[0, 20] == b


def test_remove_text_takes_another_fill(tmp_path):
    from reelgen.looktrace import clean
    pic = np.zeros((60, 90, 3), dtype=np.uint8)
    pic[:, :45], pic[:, 45:] = (200, 60, 40), (40, 120, 200)
    hole = np.zeros((60, 90), dtype=bool)
    hole[20:40, 30:60] = True
    seen = []

    def blend(rgb, mask):
        seen.append(mask.sum())
        return clean.directional_fill(rgb, mask)                 # returns floats: remove_text must still write a PNG
    info = text.remove_text(pic, hole, tmp_path / "out.png", fill=blend)
    out = np.asarray(Image.open(info["picture"]).convert("RGB"))
    assert seen == [hole.sum()] and out.dtype == np.uint8
    assert np.array_equal(out[~hole], pic[~hole])
